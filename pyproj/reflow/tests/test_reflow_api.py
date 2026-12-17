import json
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from reflow.models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ProbePass, ReflowProfile, ReflowProfilePoint, ReflowRun,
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
OVEN, SETTINGS, VERIFY = '/api/v1/reflow/oven/', '/api/v1/reflow/settings/', '/api/v1/auth/verify/'


def api_get(key, url, **extra):
    """Through the real URLs, so that the auth of each route is the one in use."""
    return Client().get(url, headers={'X-API-Key': key}, **extra)


def make_user(email, **kwargs):
    user = get_user_model().objects.create_user(email=email, password='correct-horse', **kwargs)
    user.regenerate_api_key()
    return user


@pytest.fixture
def staff():
    return make_user('staff@example.com', is_staff=True, full_name='Sam Staff')


@pytest.fixture
def r350():
    return OvenType.objects.get(name='Torch R350')


@pytest.fixture
def small():
    return OvenType.objects.create(
        name='Small', zone_count=1, sv_max=250, belt_hz_min=1, belt_hz_max=15,
        zone_layout=[{'zone': 1, 'label': 'T1', 'row': 'top', 'column': 1, 'span': 1}])


@pytest.fixture
def oven(r350):
    oven = Oven.objects.create(name='Reflow 1', oven_type=r350)
    oven.regenerate_api_key()
    return oven


@pytest.fixture
def profile_v1():
    profile = ReflowProfile.objects.create(name='AIM M8 SAC305', paste='AIM M8 no-clean',
                                           alloy='SAC305', liquidus_c=217)
    draft = profile.get_or_create_draft(**WINDOW)
    for order, (phase, time_s, temp_c) in enumerate(CURVE):
        ReflowProfilePoint.objects.create(version=draft, order=order, phase=phase, time_s=time_s, temp_c=temp_c)
    draft.save_version()
    return draft


def make_settings(profile_version, oven_type, name, svs, user=None, saved=True):
    oven_settings = OvenSettings.objects.create(profile=profile_version.profile, oven_type=oven_type, name=name)
    version = oven_settings.get_or_create_draft(
        user=user, profile_version=profile_version, zone_svs=svs, belt_hz=Decimal('5.44'))
    if saved:
        version.save_version('First')
    return version


@pytest.fixture
def v1(profile_v1, r350, staff):
    return make_settings(profile_v1, r350, 'Trial 1', SVS, user=staff)


# --- keys

def test_oven_key_is_accepted_only_on_the_oven_routes(oven):
    import conf.urls  # noqa: F401 — registers every app's routes
    from api.app import api
    accepted = set()
    for prefix, router in api._routers:
        for path, view in router.path_operations.items():
            for operation in view.operations:
                for auth in operation.auth_callbacks:
                    if getattr(auth, 'device_model', None) is Oven:
                        accepted.add((*operation.methods, path))
    assert accepted == {('POST', 'auth/verify/'), ('GET', 'reflow/oven/'), ('GET', 'reflow/settings/'),
                        ('GET', 'reflow/settings/{version_id}/'), ('POST', 'reflow/settings/'),
                        ('POST', 'reflow/runs/'), ('POST', 'reflow/runs/{run_uuid}/passes/')}
    for path in ('clients/', 'designs/', 'test-suites/', 'test-endpoint/'):
        response = api_get(oven.api_key, f'/api/v1/{path}')
        assert response.status_code == 401, path


def test_bad_keys(oven, v1):
    Oven.objects.create(name='No key', oven_type=oven.oven_type)
    old = oven.api_key
    oven.regenerate_api_key()
    for key in ('', 'None', 'wrong', old):
        for url in (OVEN, SETTINGS, f'{SETTINGS}{v1.pk}/'):
            assert api_get(key, url).status_code == 401
    assert Client().get(SETTINGS).status_code == 401


def test_oven_key_from_another_network_is_refused(oven):
    assert api_get(oven.api_key, OVEN, REMOTE_ADDR='203.0.113.9').status_code == 401


def test_customer_key_has_no_access(v1):
    customer = make_user('customer@example.com')
    for url in (OVEN, SETTINGS, f'{SETTINGS}{v1.pk}/'):
        assert api_get(customer.api_key, url).status_code == 403


# --- operator login

def verify(key, password='correct-horse', email='staff@example.com'):
    return Client().post(VERIFY, {'email': email, 'password': password}, content_type='application/json',
                         headers={'X-API-Key': key})


def test_operator_login_with_oven_key(oven, staff):
    response = verify(oven.api_key)
    assert response.status_code == 200
    assert response.json()['email'] == 'staff@example.com'
    assert verify(oven.api_key, password='wrong').status_code == 401
    make_user('customer@example.com')
    assert verify(oven.api_key, email='customer@example.com').status_code == 403
    assert verify('wrong').status_code == 401


# --- reflow/oven/

def test_oven_gets_itself(oven, r350):
    other = Oven.objects.create(name='Reflow 2', oven_type=r350)
    expected = {
        'id': oven.pk, 'name': 'Reflow 1', 'oven_type': {
            'id': r350.pk, 'name': 'Torch R350', 'zone_count': 12, 'zone_layout': r350.zone_layout,
            'sv_max': 280, 'belt_hz_min': 1.0, 'belt_hz_max': 15.0}}
    assert api_get(oven.api_key, OVEN).json() == expected
    assert api_get(oven.api_key, f'{OVEN}?oven_id={other.pk}').json() == expected


def test_staff_key_names_the_oven(oven, staff):
    assert api_get(staff.api_key, OVEN).status_code == 400
    assert api_get(staff.api_key, f'{OVEN}?oven_id={oven.pk}').json()['name'] == 'Reflow 1'
    assert api_get(staff.api_key, f'{OVEN}?oven_id=99999').status_code == 404


# --- reflow/settings/

def test_settings_in_full(oven, v1, profile_v1):
    entry, = api_get(oven.api_key, SETTINGS).json()
    assert entry == api_get(oven.api_key, f'{SETTINGS}{v1.pk}/').json()
    assert entry.pop('created_dt') and entry['profile_version'].pop('created_dt')
    assert entry == {
        'id': v1.pk, 'settings_id': v1.settings_id, 'name': 'Trial 1', 'oven_type_id': oven.oven_type_id,
        'version': 1, 'notes': 'First', 'source': 'REGISTER', 'created_by': 'Sam Staff', 'operator_email': '', 'based_on_id': None,
        'zone_svs': SVS, 'belt_hz': 5.44,
        'profile_version': {
            'id': profile_v1.pk, 'version': 1, 'notes': '',
            'profile': {'id': profile_v1.profile_id, 'name': 'AIM M8 SAC305', 'paste': 'AIM M8 no-clean',
                        'alloy': 'SAC305', 'liquidus_c': 217, 'notes': ''},
            'window': WINDOW,
            'points': [{'phase': p, 'time_s': t, 'temp_c': c} for p, t, c in CURVE],
        },
    }


def test_profile_without_a_soak(oven, v1, profile_v1):
    type(profile_v1).objects.filter(pk=profile_v1.pk).update(**dict.fromkeys(profile_v1.SOAK_FIELDS))
    window = api_get(oven.api_key, SETTINGS).json()[0]['profile_version']['window']
    assert window['soak_min_c'] is None and window['peak_max_c'] == 250


def test_drafts_are_never_returned(oven, staff, v1, profile_v1, r350):
    unsaved = make_settings(profile_v1, r350, 'Trial 2', SVS, saved=False)
    v2 = v1.settings.get_or_create_draft()
    for key in (oven.api_key, staff.api_key):
        assert [e['id'] for e in api_get(key, SETTINGS).json()] == [v1.pk]
        for draft in (unsaved, v2):
            assert api_get(key, f'{SETTINGS}{draft.pk}/').status_code == 403


def test_list_has_the_latest_saved_version_of_each_set(oven, v1, profile_v1, r350):
    other = make_settings(profile_v1, r350, 'Production', SVS)
    v2 = v1.settings.get_or_create_draft()
    v2.save_version()
    assert [e['id'] for e in api_get(oven.api_key, SETTINGS).json()] == [other.pk, v2.pk]
    assert api_get(oven.api_key, f'{SETTINGS}{v1.pk}/').json()['version'] == 1


def test_oven_does_not_see_another_types_settings(oven, staff, v1, profile_v1, small):
    other = make_settings(profile_v1, small, 'Trial 1', [200])
    for url in (SETTINGS, f'{SETTINGS}?oven_type_id={small.pk}'):
        assert other.pk not in [e['id'] for e in api_get(oven.api_key, url).json()]
    assert api_get(oven.api_key, f'{SETTINGS}{other.pk}/').status_code == 404
    draft = other.settings.get_or_create_draft()
    assert api_get(oven.api_key, f'{SETTINGS}{draft.pk}/').status_code == 404

    assert {e['id'] for e in api_get(staff.api_key, SETTINGS).json()} == {v1.pk, other.pk}
    assert [e['id'] for e in api_get(staff.api_key, f'{SETTINGS}?oven_type_id={small.pk}').json()] == [other.pk]


def test_list_query_count_does_not_grow(oven, v1, profile_v1, r350, django_assert_max_num_queries):
    for i in range(5):
        make_settings(profile_v1, r350, f'Set {i}', SVS)
    with django_assert_max_num_queries(6):
        assert len(api_get(oven.api_key, SETTINGS).json()) == 6


# --- POST reflow/settings/

NEW_SVS = SVS[:-1] + [265]


def post_json(key, url, data):
    return Client().post(url, data, content_type='application/json', headers={'X-API-Key': key})


def settings_upload(profile_version, **changes):
    return {'profile_version_id': profile_version.pk, 'zone_svs': NEW_SVS, 'belt_hz': 5.8,
            'notes': 'Zone 12 up', 'operator_email': 'staff@example.com', **changes}


def test_upload_next_version(oven, v1, profile_v1):
    data = settings_upload(profile_v1, settings_id=v1.settings_id, based_on_id=v1.pk)
    response = post_json(oven.api_key, SETTINGS, data)
    assert response.status_code == 201
    v2 = v1.settings.current_version
    assert response.json() == api_get(oven.api_key, f'{SETTINGS}{v2.pk}/').json()
    assert (v2.version, v2.status, v2.source, v2.zone_svs, v2.belt_hz) == (
        2, 'SAVED', 'OVEN', NEW_SVS, Decimal('5.8'))
    assert (v2.based_on, v2.created_by_oven, v2.created_by_user) == (v1, oven, None)
    assert v2.creator == 'Reflow 1 (staff@example.com)'


@pytest.mark.parametrize('with_based_on', [True, False])
def test_upload_new_set(oven, v1, profile_v1, with_based_on):
    response = post_json(oven.api_key, SETTINGS, settings_upload(
        profile_v1, name='Trial 1 (oven, 14 Dec)', based_on_id=v1.pk if with_based_on else None))
    assert response.status_code == 201
    new = OvenSettings.objects.get(name='Trial 1 (oven, 14 Dec)')
    assert (new.profile, new.oven_type) == (profile_v1.profile, oven.oven_type)
    assert new.current_version.version == 1
    assert new.current_version.based_on == (v1 if with_based_on else None)


@pytest.mark.parametrize('new_set', [True, False])
def test_repeated_settings_upload_changes_nothing(oven, v1, profile_v1, new_set):
    data = settings_upload(profile_v1, based_on_id=v1.pk,
                           **({'name': 'Trial 2'} if new_set else {'settings_id': v1.settings_id}))
    first = post_json(oven.api_key, SETTINGS, data).json()
    made = OvenSettingsVersion.objects.get(pk=first['id'])
    made.settings.get_or_create_draft().save_version()      # staff went on with it
    count = OvenSettingsVersion.objects.count()
    repeat = post_json(oven.api_key, SETTINGS, data)
    assert (repeat.status_code, repeat.json()) == (200, first)
    assert OvenSettingsVersion.objects.count() == count
    # Other values are not a repeat.
    assert post_json(oven.api_key, SETTINGS, {**data, 'belt_hz': 5.9}).status_code == 409


def test_conflict_with_a_newer_version(oven, v1, profile_v1):
    v1.settings.get_or_create_draft().save_version()
    for based_on in (v1.pk, None, 99999):
        data = settings_upload(profile_v1, settings_id=v1.settings_id, based_on_id=based_on)
        assert post_json(oven.api_key, SETTINGS, data).status_code == 409
    assert v1.settings.versions.count() == 2


def test_conflict_with_a_draft(oven, v1, profile_v1):
    v1.settings.get_or_create_draft()
    data = settings_upload(profile_v1, settings_id=v1.settings_id, based_on_id=v1.pk)
    response = post_json(oven.api_key, SETTINGS, data)
    assert response.status_code == 409 and 'draft' in response.json()['message']


def test_conflict_with_a_name(oven, v1, profile_v1):
    assert post_json(oven.api_key, SETTINGS, settings_upload(profile_v1, name=' Trial 1 ')).status_code == 409


@pytest.mark.parametrize('changes, field', [
    ({'zone_svs': [281] + SVS[1:]}, 'zone_svs'),
    ({'zone_svs': [-1] + SVS[1:]}, 'zone_svs'),
    ({'zone_svs': SVS[1:]}, 'zone_svs'),
    ({'belt_hz': 15.1}, 'belt_hz'),
    ({'belt_hz': 5.444}, 'belt_hz'),
    ({'belt_hz': 1e12}, 'belt_hz'),
    ({'operator_email': 'nobody'}, 'operator_email'),
    ({'profile_version_id': 99999}, 'profile_version'),
    ({'based_on_id': 99999}, 'based_on'),
    ({'name': ' '}, 'name'),
    ({'name': 'x' * 101}, 'name'),
    ({'name': None}, 'settings_id'),
    ({'settings_id': 1}, 'settings_id'),
])
def test_bad_settings_make_nothing(oven, profile_v1, changes, field):
    response = post_json(oven.api_key, SETTINGS, settings_upload(profile_v1, **{'name': 'Trial 2', **changes}))
    assert response.status_code == 400 and field in response.json()['message']
    assert not OvenSettings.objects.exists()


def test_settings_for_a_draft_or_another_profile(oven, v1, profile_v1):
    draft = profile_v1.profile.get_or_create_draft()
    assert post_json(oven.api_key, SETTINGS, settings_upload(draft, name='Trial 2')).status_code == 400
    other = ReflowProfile.objects.create(name='Other', paste='x', alloy='x', liquidus_c=217)
    other_v1 = other.get_or_create_draft(**WINDOW)
    type(other_v1).objects.filter(pk=other_v1.pk).update(status='SAVED')
    data = settings_upload(other_v1, settings_id=v1.settings_id, based_on_id=v1.pk)
    assert post_json(oven.api_key, SETTINGS, data).status_code == 400
    assert OvenSettingsVersion.objects.count() == 1


def test_oven_cannot_upload_to_another_types_settings(oven, staff, profile_v1, small):
    other = make_settings(profile_v1, small, 'Trial 1', [200])
    data = settings_upload(profile_v1, settings_id=other.settings_id, based_on_id=other.pk)
    assert post_json(oven.api_key, SETTINGS, data).status_code == 404
    data = settings_upload(profile_v1, name='Trial 2', based_on_id=other.pk)
    assert post_json(oven.api_key, SETTINGS, data).status_code == 400


# --- POST reflow/runs/

RUNS = '/api/v1/reflow/runs/'
LOG = b'time,elapsed_s,state,device,pv,out,sv,note\n20:38:58.800,2.7,idle,Z1,77,100,100,\n'
PASS = {'start_s': 1200.4, 'end_s': 1610.7, 'ramp_avg': 1.8333333, 'ramp_max': 2.4, 'soak_s': 84.6,
        'tal_s': 61.2, 'peak_c': 243.0, 't40_to_peak_s': 244.5001, 'cool_max': None, 'in_window': 5, 'checks': 6}


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


def files_in(media):
    return sorted(str(p.relative_to(media)) for p in Path(media).rglob('*') if p.is_file())


def run_upload(**changes):
    return {
        'run_uuid': '6f1c2f0e-7d0a-4c43-9b51-0d2f4f0c8a11', 'operator_email': 'Staff@example.com',
        'started_from': 'KIOSK', 'heat_on_dt': '2026-12-16T20:39:07+11:00', 'ready_dt': '2026-12-16T20:46:00+11:00',
        'heat_off_dt': '2026-12-16T20:59:09+11:00', 'end_reason': 'STOPPED', 'bus_misses': 5,
        'settings_snapshot': {'name': 'Trial 1', 'zone_svs': SVS, 'belt_hz': 5.44}, **changes}


def post_run(key, data, log=LOG, url=RUNS):
    body = {'data': json.dumps(data)}
    if log is not None:
        body['log_file'] = SimpleUploadedFile('../run.csv', log)
    return Client().post(url, body, headers={'X-API-Key': key})


def test_upload_run(media, oven, staff, v1, profile_v1):
    late = {**PASS, 'start_s': 2000, 'end_s': 2400}
    response = post_run(oven.api_key, run_upload(settings_version_id=v1.pk, passes=[late, PASS]))
    assert response.status_code == 201
    run = ReflowRun.objects.get()
    assert response.json()['id'] == run.pk and response.json()['settings_version_id'] == v1.pk
    assert (run.oven, run.settings_version, run.profile_version, run.operator) == (oven, v1, profile_v1, staff)
    assert run.heat_on_dt.isoformat() == '2026-12-16T09:39:07+00:00'
    assert run.settings_snapshot == {
        'name': 'Trial 1', 'draft': False, 'zone_svs': SVS, 'belt_hz': 5.44, 'revisions': []}
    assert run.log_file.read() == LOG
    assert files_in(media) == [f'reflow_runs/{oven.pk}/{run.run_uuid}.csv']
    first, second = run.passes.all()
    assert (first.order, first.start_s, second.order, second.start_s) == (1, 1200, 2, 2000)
    assert (first.ramp_avg, first.soak_s, first.peak_c, first.cool_max) == (Decimal('1.83'), 85, 243, None)


def test_upload_draft_run(media, oven, profile_v1):
    revision = {'revision': 2, 'at_s': 950.2, 'zone_svs': NEW_SVS, 'belt_hz': 5.8}
    data = run_upload(profile_version_id=profile_v1.pk, operator_email='gone@example.com', settings_snapshot={
        'name': 'M8 draft', 'draft': True, 'zone_svs': SVS, 'belt_hz': 5.44, 'revisions': [revision]})
    assert post_run(oven.api_key, data).status_code == 201
    run = ReflowRun.objects.get()
    assert (run.settings_version, run.profile_version, run.operator) == (None, profile_v1, None)
    assert run.operator_email == 'gone@example.com'
    assert run.settings_snapshot['revisions'] == [revision]


def test_repeated_run_changes_nothing(media, oven, v1):
    first = post_run(oven.api_key, run_upload(settings_version_id=v1.pk, passes=[PASS])).json()
    repeat = post_run(oven.api_key, run_upload(end_reason='FAULT'), log=LOG + b'more')
    assert (repeat.status_code, repeat.json()) == (200, first)
    run = ReflowRun.objects.get()
    assert run.end_reason == 'STOPPED' and run.log_file.read() == LOG and run.passes.count() == 1
    assert len(files_in(media)) == 1


def test_run_uploaded_twice_at_once(media, oven, monkeypatch):
    """The second request looks for the run before the first has saved it."""
    from reflow import api
    build = api._build_run

    def build_while_another_saves(*args):
        run = build(*args)
        other = build(*args)
        other.save()
        return run
    monkeypatch.setattr(api, '_build_run', build_while_another_saves)
    assert post_run(oven.api_key, run_upload()).status_code == 200
    assert ReflowRun.objects.count() == 1
    assert files_in(media) == [f'reflow_runs/{oven.pk}/{ReflowRun.objects.get().run_uuid}.csv']


def test_run_belongs_to_the_calling_oven(media, oven, r350, staff):
    other = Oven.objects.create(name='Reflow 2', oven_type=r350)
    other.regenerate_api_key()
    assert post_run(oven.api_key, run_upload(), url=f'{RUNS}?oven_id={other.pk}').status_code == 201
    assert ReflowRun.objects.get().oven == oven
    run_passes = f"{RUNS}{run_upload()['run_uuid']}/passes/"
    assert post_json(other.api_key, run_passes, PASS).status_code == 404
    assert post_run(other.api_key, run_upload()).status_code == 201     # its own run, by chance the same id
    assert post_run(staff.api_key, run_upload()).status_code == 400
    assert post_run(staff.api_key, run_upload(run_uuid=str(uuid.uuid4())),
                    url=f'{RUNS}?oven_id={other.pk}').status_code == 201
    assert other.runs.count() == 2 and oven.runs.count() == 1


@pytest.mark.parametrize('changes, field', [
    ({'end_reason': 'BORED'}, 'end_reason'),
    ({'started_from': 'MOON'}, 'started_from'),
    ({'bus_misses': -1}, 'bus_misses'),
    ({'heat_off_dt': '2026-12-16T20:00:00+11:00'}, 'heat_off_dt'),
    ({'ready_dt': '2026-12-16T22:00:00+11:00'}, 'ready_dt'),
    ({'operator_email': 'nobody'}, 'operator_email'),
    ({'settings_snapshot': {'zone_svs': [180], 'belt_hz': 5}}, 'settings_snapshot'),
    ({'passes': [{**PASS, 'end_s': 3}]}, 'end_s'),
    ({'passes': [{**PASS, 'in_window': 7}]}, 'in_window'),
    ({'passes': [{**PASS, 'peak_c': -5}]}, 'peak_c'),
])
def test_bad_run_stores_nothing(media, oven, changes, field):
    response = post_run(oven.api_key, run_upload(**changes))
    assert response.status_code == 400 and field in response.json()['message']
    assert not ReflowRun.objects.exists() and not files_in(media)


@pytest.mark.parametrize('changes', [
    {'heat_on_dt': '2026-12-16T20:39:07'},                                         # no time zone
    {'settings_snapshot': {'zone_svs': SVS, 'belt_hz': float('nan')}},
    {'passes': [{**PASS, 'tal_s': float('inf')}]},
    {'run_uuid': 'x'},
])
def test_malformed_run(media, oven, changes):
    assert post_run(oven.api_key, run_upload(**changes)).status_code == 422
    assert not ReflowRun.objects.exists()


def test_run_needs_an_opentorch_log(media, oven, monkeypatch):
    assert post_run(oven.api_key, run_upload(), log=None).status_code == 422
    assert post_run(oven.api_key, run_upload(), log=b'<html>').status_code == 400
    monkeypatch.setattr('reflow.api.LOG_MAX_BYTES', 10)
    assert post_run(oven.api_key, run_upload()).status_code == 400
    assert not files_in(media)


def test_run_settings_version(media, oven, v1, profile_v1, small):
    draft = v1.settings.get_or_create_draft()
    other = make_settings(profile_v1, small, 'Trial 1', [200])
    for version in (draft, other):
        assert post_run(oven.api_key, run_upload(settings_version_id=version.pk)).status_code == 400
    # Deleted in Register before the oven could upload: the run is still kept.
    response = post_run(oven.api_key, run_upload(settings_version_id=99999, profile_version_id=profile_v1.pk))
    assert response.status_code == 201
    assert ReflowRun.objects.get().settings_version is None
    assert ReflowRun.objects.get().profile_version == profile_v1


def test_long_fault_reason_is_cut(media, oven):
    assert post_run(oven.api_key, run_upload(end_reason='FAULT', fault_reason='x' * 300)).status_code == 201
    assert len(ReflowRun.objects.get().fault_reason) == 255


# --- POST reflow/runs/{run_uuid}/passes/

def test_add_pass_later(media, oven):
    data = run_upload(passes=[PASS])
    post_run(oven.api_key, data)
    url = f"{RUNS}{data['run_uuid']}/passes/"
    later = {**PASS, 'start_s': 1800, 'end_s': 2200, 'revision': 3}
    response = post_json(oven.api_key, url, later)
    assert response.status_code == 201
    assert (response.json()['order'], response.json()['revision']) == (2, 3)
    repeat = post_json(oven.api_key, url, later)
    assert (repeat.status_code, repeat.json()) == (200, response.json())
    assert post_json(oven.api_key, url, PASS).status_code == 200      # came with the run
    assert post_json(oven.api_key, url, {**later, 'end_s': 1}).status_code == 400
    assert ProbePass.objects.count() == 2
    assert post_json(oven.api_key, f'{RUNS}{uuid.uuid4()}/passes/', PASS).status_code == 404


def test_customer_key_cannot_upload(media, v1, profile_v1):
    key = make_user('customer@example.com').api_key
    assert post_json(key, SETTINGS, settings_upload(profile_v1, name='Trial 2')).status_code == 403
    assert post_run(key, run_upload()).status_code == 403
    assert post_json(key, f'{RUNS}{uuid.uuid4()}/passes/', PASS).status_code == 403


def test_uploaded_log_is_for_staff_only(media, oven, staff):
    post_run(oven.api_key, run_upload())
    url = f'/media/{ReflowRun.objects.get().log_file.name}'
    client = Client()
    assert client.get(url).status_code == 302
    client.force_login(make_user('customer@example.com'))
    assert client.get(url).status_code == 404
    client.force_login(staff)
    assert client.get(url).status_code == 200
