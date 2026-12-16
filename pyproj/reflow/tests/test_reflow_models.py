import datetime
import io
import json
import uuid
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core import management, serializers
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.urls import reverse
from django.utils import timezone

from device.management.commands.import_data import _flush_app_data, _upgrade_legacy_records
from reflow.models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ProbePass, ReflowProfile,
    ReflowProfilePoint, ReflowProfileVersion, ReflowRun,
)

pytestmark = pytest.mark.django_db

SVS = [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 260]
# AIM M8 no-clean, SAC305
WINDOW = dict(
    ramp_avg_min=1, ramp_avg_max=3, ramp_max=3, soak_min_c=150, soak_max_c=200, soak_min_s=30,
    soak_max_s=90, tal_min_s=30, tal_max_s=90, peak_min_c=230, peak_max_c=250,
    t40_to_peak_min_s=180, t40_to_peak_max_s=270, cool_max=4,
)
CURVE = [('HEAT', 0, 25), ('HEAT', 90, 150), ('SOAK', 160, 200), ('SPIKE', 225, 240), ('COOL', 300, 100)]


def add_points(version, curve=CURVE):
    for order, (phase, time_s, temp_c) in enumerate(curve):
        ReflowProfilePoint.objects.create(version=version, order=order, phase=phase,
                                          time_s=time_s, temp_c=temp_c)


@pytest.fixture
def r350():
    return OvenType.objects.get(name='Torch R350')


@pytest.fixture
def oven(r350):
    return Oven.objects.create(name='Reflow 1', oven_type=r350)


@pytest.fixture
def profile():
    return ReflowProfile.objects.create(name='AIM M8 SAC305', paste='AIM M8 no-clean',
                                        alloy='SAC305', liquidus_c=217)


@pytest.fixture
def profile_v1(profile):
    draft = profile.get_or_create_draft(**WINDOW)
    add_points(draft)
    draft.save_version('From the datasheet')
    return draft


@pytest.fixture
def settings_set(profile, r350):
    return OvenSettings.objects.create(profile=profile, oven_type=r350, name='Trial 1')


@pytest.fixture
def settings_v1(settings_set, profile_v1):
    draft = settings_set.get_or_create_draft(profile_version=profile_v1, zone_svs=SVS,
                                             belt_hz=Decimal('6.0'))
    draft.save_version()
    return draft


@pytest.fixture
def run(oven, settings_v1, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    now = timezone.now()
    return ReflowRun.objects.create(
        oven=oven, run_uuid=uuid.uuid4(), settings_version=settings_v1,
        settings_snapshot={'setpoints': SVS, 'belt_hz': 6.0}, operator_email='op@example.com',
        started_from='KIOSK', heat_on_dt=now, heat_off_dt=now + datetime.timedelta(minutes=40),
        end_reason='STOPPED', log_file=ContentFile(b'time,elapsed_s\n', name='whatever.csv'))


def errors_of(obj):
    with pytest.raises(ValidationError) as e:
        obj.full_clean()
    return set(e.value.message_dict)


# --- oven types and ovens

def test_r350_was_created_by_the_migration(r350):
    r350.full_clean()
    assert (r350.zone_count, r350.sv_max) == (12, 280)
    rows = {row: [z['zone'] for z in sorted(r350.zone_layout, key=lambda z: z['column'])
                  if z['row'] == row] for row in ('top', 'bottom')}
    assert rows == {'top': [1, 3, 5, 7, 9], 'bottom': [2, 4, 6, 8, 10, 11, 12]}
    zone9 = r350.zone_layout[8]
    assert (zone9['zone'], zone9['column'], zone9['span']) == (9, 5, 3)


@pytest.mark.parametrize('change', [
    lambda layout: layout.pop(),
    lambda layout: layout[0].update(zone=2),
    lambda layout: layout[0].update(zone=True),
    lambda layout: layout[0].update(zone='1'),
    lambda layout: layout[0].update(row='middle'),
    lambda layout: layout[0].update(span=0),
    lambda layout: layout[0].update(column=None),
    lambda layout: layout[0].update(label=''),
    lambda layout: layout[0].update(span=2),          # over zone 3
    lambda layout: layout.append('zone 13'),
])
def test_oven_type_rejects_a_bad_layout(r350, change):
    change(r350.zone_layout)
    assert errors_of(r350) == {'zone_layout'}


def test_oven_type_rejects_reversed_belt_range(r350):
    r350.belt_hz_min = 20
    assert errors_of(r350) == {'belt_hz_max'}


def test_oven_api_key(oven, r350):
    assert oven.api_key is None
    first = oven.regenerate_api_key()
    oven.refresh_from_db()
    assert oven.api_key == first
    assert oven.regenerate_api_key() != first
    Oven.objects.create(name='No key yet', oven_type=r350)
    with pytest.raises(IntegrityError):
        Oven.objects.create(name='Copy', oven_type=r350, api_key=oven.api_key)


# --- paste profiles

def test_first_draft_then_save(profile):
    assert profile.latest_version is None and profile.current_version is None
    draft = profile.get_or_create_draft(**WINDOW)
    assert (draft.version, draft.status) == (1, 'DRAFT')
    assert profile.draft == draft and profile.current_version is None
    assert profile.get_or_create_draft() == draft         # not a second draft
    add_points(draft)
    draft.save_version('From the datasheet')
    draft.refresh_from_db()
    assert (draft.status, draft.notes) == ('SAVED', 'From the datasheet')
    assert profile.draft is None and profile.current_version == draft
    with pytest.raises(ValidationError):
        draft.save_version()


def test_next_draft_is_a_copy_and_leaves_the_saved_version_alone(profile, profile_v1):
    draft = profile.get_or_create_draft()
    assert (draft.version, draft.status, draft.notes) == (2, 'DRAFT', '')
    assert [(p.phase, p.time_s, p.temp_c) for p in draft.points.all()] == CURVE
    for field, value in WINDOW.items():
        assert getattr(draft, field) == value, field
    draft.points.filter(order=3).update(temp_c=245)
    assert profile_v1.points.get(order=3).temp_c == 240
    assert profile.current_version == profile_v1          # an oven still gets v1
    draft.save_version()
    assert profile.current_version == draft


def test_discarded_draft_frees_its_number(profile, profile_v1):
    profile.get_or_create_draft().delete()
    assert profile.latest_version == profile_v1
    assert profile.get_or_create_draft().version == 2


def test_database_allows_one_draft_and_one_row_per_version(profile, profile_v1):
    profile.get_or_create_draft()
    for version, status in [(3, 'DRAFT'), (1, 'SAVED')]:
        with pytest.raises(IntegrityError), transaction.atomic():
            ReflowProfileVersion.objects.create(profile=profile, version=version, status=status,
                                                **WINDOW)


@pytest.mark.parametrize('curve', [
    [],
    [('HEAT', 0, 25)],
    [('HEAT', 5, 25), ('SPIKE', 200, 240)],               # not from 0 s
    [('HEAT', 0, 25), ('HEAT', 90, 150), ('SOAK', 90, 200)],
    [('HEAT', 0, 25), ('HEAT', 90, 150), ('SOAK', 80, 200)],
])
def test_profile_with_a_bad_curve_cannot_be_saved(profile, curve):
    draft = profile.get_or_create_draft(**WINDOW)
    add_points(draft, curve)
    with pytest.raises(ValidationError):
        draft.save_version()
    draft.refresh_from_db()
    assert draft.is_draft()


def test_profile_window_checks(profile):
    def version(**changes):
        return ReflowProfileVersion(profile=profile, **(WINDOW | changes))
    version().full_clean()
    no_soak = dict.fromkeys(ReflowProfileVersion.SOAK_FIELDS)
    version(**no_soak).full_clean()
    assert errors_of(version(peak_min_c=260)) == {'peak_max_c'}
    assert errors_of(version(soak_max_s=None)) == {'soak_max_s'}
    assert errors_of(version(cool_max=-1)) == {'cool_max'}


# --- oven settings

def test_settings_draft_and_save(settings_set, settings_v1, profile_v1):
    user = get_user_model().objects.create_user(email='tuner@example.com', password='x')
    draft = settings_set.get_or_create_draft(user=user)
    assert (draft.version, draft.status, draft.source) == (2, 'DRAFT', 'REGISTER')
    assert (draft.based_on, draft.created_by_user) == (settings_v1, user)
    assert (draft.zone_svs, draft.profile_version) == (SVS, profile_v1)
    draft.zone_svs[10] = 250
    draft.save_version('Z11 down')
    settings_v1.refresh_from_db()
    assert settings_v1.zone_svs[10] == 255
    assert settings_set.current_version == draft


def test_settings_keep_their_target_when_the_profile_changes(profile, settings_v1, profile_v1):
    profile.get_or_create_draft().save_version()
    settings_v1.refresh_from_db()
    assert settings_v1.profile_version == profile_v1
    with pytest.raises(ProtectedError):
        profile_v1.delete()


@pytest.mark.parametrize('svs', [
    SVS[:11], SVS + [0], [281] + SVS[1:], [-1] + SVS[1:], [180.5] + SVS[1:], ['180'] + SVS[1:],
    [True] + SVS[1:], [None] + SVS[1:], {'1': 180}, 180,
])
def test_settings_reject_bad_setpoints(settings_v1, svs):
    settings_v1.zone_svs = svs
    assert errors_of(settings_v1) == {'zone_svs'}


def test_settings_setpoint_limits_are_allowed(settings_v1):
    settings_v1.zone_svs = [0, 280] + SVS[2:]
    settings_v1.full_clean()


@pytest.mark.parametrize('hz, ok', [('1', True), ('15', True), ('0.99', False), ('15.01', False)])
def test_settings_belt_range(settings_v1, hz, ok):
    settings_v1.belt_hz = Decimal(hz)
    if ok:
        settings_v1.full_clean()
    else:
        assert errors_of(settings_v1) == {'belt_hz'}


def test_settings_need_a_saved_version_of_their_own_profile(profile, settings_v1):
    draft = profile.get_or_create_draft()
    settings_v1.profile_version = draft
    assert errors_of(settings_v1) == {'profile_version'}
    other = ReflowProfile.objects.create(name='Other', paste='x', alloy='SnPb', liquidus_c=183)
    settings_v1.profile_version = ReflowProfileVersion.objects.create(profile=other, **WINDOW)
    assert errors_of(settings_v1) == {'profile_version'}


def test_settings_have_one_creator(settings_v1, oven):
    settings_v1.created_by_oven = oven
    settings_v1.full_clean()
    settings_v1.created_by_user = get_user_model().objects.create_user(email='a@example.com', password='x')
    with pytest.raises(ValidationError):
        settings_v1.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        settings_v1.save()


def test_settings_database_constraints(settings_set, settings_v1, profile_v1, r350):
    settings_set.get_or_create_draft()
    for version, status in [(3, 'DRAFT'), (1, 'SAVED')]:
        with pytest.raises(IntegrityError), transaction.atomic():
            OvenSettingsVersion.objects.create(settings=settings_set, version=version, status=status,
                                               profile_version=profile_v1, zone_svs=SVS, belt_hz=6)
    with pytest.raises(IntegrityError), transaction.atomic():
        OvenSettings.objects.create(profile=settings_set.profile, oven_type=r350, name='Trial 1')


# --- runs

def test_run_log_path_and_unique_uuid(run, oven, r350):
    assert run.log_file.name == f'reflow_runs/{oven.pk}/{run.run_uuid}.csv'
    copy = dict(run_uuid=run.run_uuid, settings_snapshot={}, started_from='CLI',
                heat_on_dt=run.heat_on_dt, heat_off_dt=run.heat_off_dt, end_reason='FAULT')
    with pytest.raises(IntegrityError), transaction.atomic():
        ReflowRun.objects.create(oven=oven, **copy)
    ReflowRun.objects.create(oven=Oven.objects.create(name='Reflow 2', oven_type=r350), **copy)


def test_run_log_is_for_staff_only(run, client):
    make = get_user_model().objects.create_user
    url = f'/media/{run.log_file.name}'
    client.force_login(make(email='customer@example.com', password='x'))
    assert client.get(url).status_code == 404
    client.force_login(make(email='staff@example.com', password='x', is_staff=True))
    assert client.get(url).status_code == 200


def test_records_behind_a_run_are_protected(run, oven, settings_v1):
    for obj in (oven, settings_v1, settings_v1.settings, settings_v1.settings.profile,
                oven.oven_type):
        with pytest.raises(ProtectedError), transaction.atomic():
            obj.delete()


def test_probe_pass_checks(run):
    good = dict(run=run, order=1, start_s=900, end_s=1300, peak_c=243, in_window=5, checks=6)
    ProbePass(**good).full_clean()
    assert errors_of(ProbePass(**good | {'end_s': 900})) == {'end_s'}
    assert errors_of(ProbePass(**good | {'in_window': 7})) == {'in_window'}


# --- admin

def test_admin_pages(run, client):
    ProbePass.objects.create(run=run, order=1, start_s=1, end_s=2, in_window=1, checks=1)
    client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
    for model in (OvenType, Oven, ReflowProfile, ReflowProfileVersion, ReflowProfilePoint,
                  OvenSettings, OvenSettingsVersion, ReflowRun, ProbePass):
        name = f'admin:reflow_{model._meta.model_name}'
        for url in (reverse(f'{name}_changelist'), reverse(f'{name}_add'),
                    reverse(f'{name}_change', args=[model.objects.first().pk])):
            assert client.get(url).status_code == 200, url


# --- export and import

def test_export_import_round_trip(run, settings_set, settings, tmp_path, tmp_path_factory):
    assert settings.MEDIA_ROOT == str(tmp_path)           # import_data empties MEDIA_ROOT
    settings_set.get_or_create_draft()
    ProbePass.objects.create(run=run, order=1, start_s=1, end_s=2, in_window=1, checks=1)
    models = (OvenType, Oven, ReflowProfile, ReflowProfileVersion, ReflowProfilePoint,
              OvenSettings, OvenSettingsVersion, ReflowRun, ProbePass)

    def rows():
        # an export keeps times to the millisecond
        return {m: [{k: v.replace(microsecond=0) if isinstance(v, datetime.datetime) else v
                     for k, v in row.items()} for row in m.objects.order_by('pk').values()]
                for m in models}
    before = rows()
    archive = str(tmp_path_factory.mktemp('export') / 'export.zip')
    management.call_command('export_data', archive, stdout=io.StringIO())
    _flush_app_data()
    assert not any(m.objects.exists() for m in models)
    run.log_file.delete(save=False)
    management.call_command('import_data', archive, yes=True, stdout=io.StringIO())
    assert rows() == before
    assert ReflowRun.objects.get().log_file.read() == b'time,elapsed_s\n'


def test_old_archive_gets_the_r350():
    data = []
    _upgrade_legacy_records(data)
    assert [(o['model'], o['fields']['name']) for o in data] == [('reflow.oventype', 'Torch R350')]
    _flush_app_data()
    for obj in serializers.deserialize('json', json.dumps(data)):
        obj.save()
    OvenType.objects.get(name='Torch R350').full_clean()
    _upgrade_legacy_records(data)
    assert len(data) == 1                                 # not added twice
