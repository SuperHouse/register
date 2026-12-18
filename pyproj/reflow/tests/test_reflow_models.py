import datetime
import io
import json
import uuid
from decimal import Decimal
from importlib import import_module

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
    ReflowSession,
)

pytestmark = pytest.mark.django_db

SVS = [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 260]
# AIM M8 no-clean, SAC305
CURVE = dict(heat_c=150, heat_s=90, soak_c=200, soak_s=160, spike_c=240, spike_s=225, cool_c=100, cool_s=300)


@pytest.fixture
def r350():
    return OvenType.objects.get(name='Torch R350')


@pytest.fixture
def oven(r350):
    return Oven.objects.create(name='Reflow 1', oven_type=r350)


@pytest.fixture
def profile():
    return ReflowProfile.objects.create(name='AIM M8 SAC305', paste='AIM M8 no-clean',
                                        alloy='SAC305', liquidus_c=217, **CURVE)


@pytest.fixture
def settings_set(profile, r350):
    return OvenSettings.objects.create(profile=profile, oven_type=r350, name='Trial 1')


@pytest.fixture
def settings_v1(settings_set, profile):
    draft = settings_set.get_or_create_draft(zone_svs=SVS,
                                             belt_hz=Decimal('6.0'))
    draft.save_version()
    return draft


@pytest.fixture
def session(oven, settings_v1, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    now = timezone.now()
    return ReflowSession.objects.create(
        oven=oven, session_uuid=uuid.uuid4(), settings_version=settings_v1,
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

@pytest.mark.parametrize('changes, field', [
    ({'heat_s': 0}, 'heat_s'),
    ({'soak_s': 90}, 'soak_s'),                           # no later than the heat
    ({'cool_s': 200}, 'cool_s'),
    ({'heat_c': 25}, 'heat_c'),
    ({'spike_c': 200}, 'spike_c'),                        # no higher than the soak
    ({'cool_c': 240}, 'spike_c'),
    ({'spike_c': 401}, 'spike_c'),
    ({'cool_s': 3601}, 'cool_s'),
    ({'soak_c': None}, 'soak_c'),
])
def test_bad_curve(changes, field):
    assert errors_of(ReflowProfile(name='x', paste='x', alloy='x', liquidus_c=217, **(CURVE | changes))) == {field}


def targets(**changes):
    profile = ReflowProfile(name='x', paste='x', alloy='x', liquidus_c=217, **(CURVE | changes))
    profile.full_clean()
    return profile.targets()


def test_targets_of_the_curve():
    # 40 °C at 10.8 s, above 217 °C from 187.6 s to 237.3 s
    assert targets() == {
        'peak_c': 240, 'tal_s': 50, 't40_to_peak_s': 214, 'soak_s': 70, 'ramp_avg': 1.39, 'ramp_max': 1.39,
        'cool_max': 1.87}


def test_targets_of_unusual_curves():
    assert targets(spike_c=210)['tal_s'] is None                 # never molten
    assert targets(cool_c=220)['tal_s'] == 112                   # still molten at the end
    assert targets(soak_c=150)['soak_s'] is None                 # level: no rise to time
    assert targets(soak_c=140)['t40_to_peak_s'] == 214
    low = targets(heat_c=35)
    assert low['ramp_avg'] is None and low['t40_to_peak_s'] == 133        # 40 °C at 92.1 s


# --- migration 0004, from a list of points to four phases

@pytest.mark.parametrize('points, expected', [
    ([('HEAT', 0, 25), ('HEAT', 90, 150), ('SOAK', 160, 200), ('SPIKE', 225, 240), ('COOL', 300, 100)],
     [(90, 150), (160, 200), (225, 240), (300, 100)]),
    ([('HEAT', 0, 25), ('HEAT', 50, 100), ('HEAT', 90, 150), ('SPIKE', 190, 250), ('COOL', 300, 100)],
     [(90, 150), (140, 200), (190, 250), (300, 100)]),                  # two heat points, no soak
    ([('HEAT', 0, 25)], [(60, 26), (120, 27), (180, 28), (240, 14)]),   # a draft that was just started
    ([], [(60, 26), (120, 27), (180, 28), (240, 14)]),
    ([('HEAT', 0, 25), ('SPIKE', 90, 240), ('SOAK', 200, 200)], [(100, 112), (200, 200), (201, 240), (261, 120)]),
])
def test_migration_to_four_phases(points, expected):
    four_phases = import_module('reflow.migrations.0004_four_phase_curve').four_phases
    ends = four_phases(points)
    assert [ends[p] for p in ReflowProfile.PHASES] == expected
    ReflowProfile(name='x', paste='x', alloy='x', liquidus_c=217, **{f'{p}_{u}': ends[p][i] for p in ends for i, u in enumerate('sc')}).full_clean()


# --- oven settings

def test_settings_draft_and_save(settings_set, settings_v1):
    user = get_user_model().objects.create_user(email='tuner@example.com', password='x')
    draft = settings_set.get_or_create_draft(user=user)
    assert (draft.version, draft.status, draft.source) == (2, 'DRAFT', 'REGISTER')
    assert (draft.based_on, draft.created_by_user) == (settings_v1, user)
    assert draft.zone_svs == SVS
    draft.zone_svs[10] = 250
    draft.save_version('Z11 down')
    settings_v1.refresh_from_db()
    assert settings_v1.zone_svs[10] == 255
    assert settings_set.current_version == draft
    with pytest.raises(ValidationError):
        draft.save_version()                              # only once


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


def test_settings_have_one_creator(settings_v1, oven):
    settings_v1.created_by_oven = oven
    settings_v1.full_clean()
    settings_v1.created_by_user = get_user_model().objects.create_user(email='a@example.com', password='x')
    with pytest.raises(ValidationError):
        settings_v1.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        settings_v1.save()


def test_settings_database_constraints(settings_set, settings_v1, profile, r350):
    settings_set.get_or_create_draft()
    for version, status in [(3, 'DRAFT'), (1, 'SAVED')]:
        with pytest.raises(IntegrityError), transaction.atomic():
            OvenSettingsVersion.objects.create(settings=settings_set, version=version, status=status,
                                               zone_svs=SVS, belt_hz=6)
    with pytest.raises(IntegrityError), transaction.atomic():
        OvenSettings.objects.create(profile=settings_set.profile, oven_type=r350, name='Trial 1')


# --- sessions

def test_session_log_path_and_unique_uuid(session, oven, r350):
    assert session.log_file.name == f'reflow_sessions/{oven.pk}/{session.session_uuid}.csv'
    copy = dict(session_uuid=session.session_uuid, settings_snapshot={}, started_from='CLI',
                heat_on_dt=session.heat_on_dt, heat_off_dt=session.heat_off_dt, end_reason='FAULT')
    with pytest.raises(IntegrityError), transaction.atomic():
        ReflowSession.objects.create(oven=oven, **copy)
    ReflowSession.objects.create(oven=Oven.objects.create(name='Reflow 2', oven_type=r350), **copy)


def test_session_log_is_for_staff_only(session, client):
    make = get_user_model().objects.create_user
    url = f'/media/{session.log_file.name}'
    client.force_login(make(email='customer@example.com', password='x'))
    assert client.get(url).status_code == 404
    client.force_login(make(email='staff@example.com', password='x', is_staff=True))
    assert client.get(url).status_code == 200


def test_records_behind_a_session_are_protected(session, oven, settings_v1):
    for obj in (oven, settings_v1, settings_v1.settings, settings_v1.settings.profile,
                oven.oven_type):
        with pytest.raises(ProtectedError), transaction.atomic():
            obj.delete()


def test_probe_pass_checks(session):
    good = dict(session=session, order=1, start_s=900, end_s=1300, peak_c=243)
    ProbePass(**good).full_clean()
    assert errors_of(ProbePass(**good | {'end_s': 900})) == {'end_s'}


# --- admin

def test_admin_pages(session, client):
    ProbePass.objects.create(session=session, order=1, start_s=1, end_s=2)
    client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
    for model in (OvenType, Oven, ReflowProfile,
                  OvenSettings, OvenSettingsVersion, ReflowSession, ProbePass):
        name = f'admin:reflow_{model._meta.model_name}'
        for url in (reverse(f'{name}_changelist'), reverse(f'{name}_add'),
                    reverse(f'{name}_change', args=[model.objects.first().pk])):
            assert client.get(url).status_code == 200, url


# --- export and import

def test_export_import_round_trip(session, settings_set, settings, tmp_path, tmp_path_factory):
    assert settings.MEDIA_ROOT == str(tmp_path)           # import_data empties MEDIA_ROOT
    settings_set.get_or_create_draft()
    ProbePass.objects.create(session=session, order=1, start_s=1, end_s=2)
    models = (OvenType, Oven, ReflowProfile,
              OvenSettings, OvenSettingsVersion, ReflowSession, ProbePass)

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
    session.log_file.delete(save=False)
    management.call_command('import_data', archive, yes=True, stdout=io.StringIO())
    assert rows() == before
    assert ReflowSession.objects.get().log_file.read() == b'time,elapsed_s\n'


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


def test_old_archive_with_a_run(session):
    """An export from before reflow 0006 has a ReflowRun and its probe pass."""
    ProbePass.objects.create(session=session, order=1, start_s=1, end_s=2)
    data = json.loads(serializers.serialize('json', [session, *session.passes.all()]))
    for obj in data:
        if obj['model'] == 'reflow.reflowsession':
            obj['model'] = 'reflow.reflowrun'
            obj['fields']['run_uuid'] = obj['fields'].pop('session_uuid')
        else:
            obj['fields']['run'] = obj['fields'].pop('session')
    ProbePass.objects.all().delete()
    ReflowSession.objects.all().delete()
    _upgrade_legacy_records(data)
    for obj in serializers.deserialize('json', json.dumps([o for o in data if o['model'] != 'reflow.oventype'])):
        obj.save()
    assert ReflowSession.objects.get().passes.count() == 1
