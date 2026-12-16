from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from reflow.models import Oven, OvenSettings, OvenType, ReflowProfile, ReflowProfilePoint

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
    from api.app import api
    accepted = set()
    for prefix, router in api._routers:
        for path, view in router.path_operations.items():
            for operation in view.operations:
                for auth in operation.auth_callbacks:
                    if getattr(auth, 'device_model', None) is Oven:
                        accepted.add((*operation.methods, path))
    assert accepted == {('POST', 'auth/verify/'), ('GET', 'reflow/oven/'), ('GET', 'reflow/settings/'),
                        ('GET', 'reflow/settings/{version_id}/')}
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
        'version': 1, 'notes': 'First', 'source': 'REGISTER', 'created_by': 'Sam Staff', 'based_on_id': None,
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
