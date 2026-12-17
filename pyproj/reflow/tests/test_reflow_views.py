import json
import uuid
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from reflow.models import Oven, OvenSettings, OvenType, ReflowProfile, ReflowProfilePoint, ReflowRun
from reflow.urls import urlpatterns

pytestmark = pytest.mark.django_db

SVS = [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 260]
# AIM M8 no-clean, SAC305
WINDOW = dict(
    ramp_avg_min=1, ramp_avg_max=3, ramp_max=3, soak_min_c=150, soak_max_c=200, soak_min_s=30,
    soak_max_s=90, tal_min_s=30, tal_max_s=90, peak_min_c=230, peak_max_c=250,
    t40_to_peak_min_s=180, t40_to_peak_max_s=270, cool_max=4,
)
CURVE = [('HEAT', 0, 25), ('HEAT', 90, 150), ('SOAK', 160, 200), ('SPIKE', 225, 240), ('COOL', 300, 100)]


@pytest.fixture
def user():
    return get_user_model().objects.create_user('staff@example.com', password='x', is_staff=True)


@pytest.fixture
def staff(client, user):
    client.force_login(user)
    return client


@pytest.fixture
def r350():
    return OvenType.objects.get(name='Torch R350')


@pytest.fixture
def profile():
    return ReflowProfile.objects.create(name='AIM M8 SAC305', paste='AIM M8 no-clean',
                                        alloy='SAC305', liquidus_c=217)


@pytest.fixture
def profile_v1(profile):
    draft = profile.get_or_create_draft(**WINDOW)
    for order, (phase, time_s, temp_c) in enumerate(CURVE):
        ReflowProfilePoint.objects.create(version=draft, order=order, phase=phase, time_s=time_s, temp_c=temp_c)
    draft.save_version()
    return draft


@pytest.fixture
def settings_set(profile, r350):
    return OvenSettings.objects.create(profile=profile, oven_type=r350, name='Trial 1')


@pytest.fixture
def settings_v1(settings_set, profile_v1):
    draft = settings_set.get_or_create_draft(profile_version=profile_v1, zone_svs=SVS, belt_hz=Decimal('6.0'))
    draft.save_version()
    return draft


def curve_data(points=CURVE, delete=(), **window):
    data = {**WINDOW, **window, 'points-TOTAL_FORMS': len(points), 'points-INITIAL_FORMS': 0}
    for i, (phase, time_s, temp_c) in enumerate(points):
        data.update({f'points-{i}-phase': phase, f'points-{i}-time_s': time_s, f'points-{i}-temp_c': temp_c})
        if i in delete:
            data[f'points-{i}-DELETE'] = 'on'
    return data


def settings_data(version, svs=SVS, belt_hz='6.0'):
    return {'profile_version': version.pk, 'belt_hz': belt_hz,
            **{f'zone_{zone}': sv for zone, sv in enumerate(svs, 1)}}


def points_of(version):
    return list(version.points.values_list('phase', 'time_s', 'temp_c'))


def messages_of(response):
    return ' '.join(str(m) for m in response.context['messages'])


# --- access

def test_every_page_is_staff_only(client, r350, profile, settings_v1):
    oven = Oven.objects.create(name='Reflow 1', oven_type=r350)
    ids = {'oven_id': oven.pk, 'oven_type_id': r350.pk, 'profile_id': profile.pk,
           'settings_id': settings_v1.settings_id, 'version': 1}
    client.force_login(get_user_model().objects.create_user('user@example.com', password='x'))
    for pattern in urlpatterns:
        kwargs = {k: ids[k] for k in pattern.pattern.converters}
        response = client.get(reverse(f'reflow:{pattern.name}', kwargs=kwargs))
        assert response.status_code == 302 and 'login' in response.url, pattern.name


def test_navigation_links(staff):
    page = staff.get(reverse('erp:settings_index')).content.decode()
    for name in ('oven_list', 'profile_list', 'oven_type_list'):
        assert reverse(f'reflow:{name}') in page


# --- ovens and oven types

def test_add_edit_and_delete_oven(staff, r350):
    response = staff.post(reverse('reflow:oven_add'), {'oven-name': 'Reflow 1', 'oven-oven_type': r350.pk}, follow=True)
    oven = Oven.objects.get()
    assert 'Generate Key' in response.content.decode()
    staff.post(reverse('reflow:oven_edit', args=[oven.pk]), {'name': 'Line 1', 'oven_type': r350.pk})
    oven.refresh_from_db()
    assert oven.name == 'Line 1'
    assert 'Line 1' in staff.get(reverse('reflow:oven_list')).content.decode()
    staff.post(reverse('reflow:oven_delete', args=[oven.pk]))
    assert not Oven.objects.exists()


def test_regenerate_key_needs_post(staff, r350):
    oven = Oven.objects.create(name='Reflow 1', oven_type=r350)
    old = oven.api_key
    url = reverse('reflow:oven_regenerate_key', args=[oven.pk])
    assert staff.get(url).status_code == 405
    staff.post(url)
    oven.refresh_from_db()
    assert oven.api_key and oven.api_key != old
    assert str(oven.api_key) in staff.get(reverse('reflow:oven_edit', args=[oven.pk])).content.decode()


def type_data(oven_type, **changes):
    return {'name': oven_type.name, 'zone_count': oven_type.zone_count, 'sv_max': oven_type.sv_max,
            'belt_hz_min': oven_type.belt_hz_min, 'belt_hz_max': oven_type.belt_hz_max,
            'zone_layout': json.dumps(oven_type.zone_layout), 'notes': '', **changes}


def test_add_and_edit_oven_type(staff, r350):
    staff.post(reverse('reflow:oven_type_add'), type_data(
        r350, name='Small', zone_count=1,
        zone_layout='[{"zone": 1, "label": "T1", "row": "top", "column": 1, "span": 1}]'))
    small = OvenType.objects.get(name='Small')
    staff.post(reverse('reflow:oven_type_edit', args=[small.pk]), type_data(small, sv_max=250))
    small.refresh_from_db()
    assert small.sv_max == 250
    staff.post(reverse('reflow:oven_type_delete', args=[small.pk]))
    assert not OvenType.objects.filter(name='Small').exists()


def test_bad_zone_layout_is_shown(staff, r350):
    response = staff.post(reverse('reflow:oven_type_edit', args=[r350.pk]), type_data(r350, zone_layout='[]'))
    assert response.status_code == 200
    assert response.context['form'].errors['zone_layout']


def test_oven_type_in_use(staff, r350, settings_v1):
    response = staff.post(reverse('reflow:oven_type_delete', args=[r350.pk]), follow=True)
    assert 'Delete those first' in messages_of(response)
    response = staff.post(reverse('reflow:oven_type_edit', args=[r350.pk]), type_data(
        r350, zone_count=1, zone_layout='[{"zone": 1, "label": "T1", "row": "top", "column": 1, "span": 1}]'))
    assert response.context['form'].errors['zone_count']


# --- the whole job, through the pages alone

def test_profile_and_settings_through_the_pages(staff, user, r350):
    staff.post(reverse('reflow:profile_add'), {
        'name': 'AIM M8 SAC305', 'paste': 'AIM M8 no-clean', 'alloy': 'SAC305', 'liquidus_c': 217, 'notes': ''})
    profile = ReflowProfile.objects.get()
    pk = [profile.pk]
    assert staff.get(reverse('reflow:profile_draft_edit', args=pk)).status_code == 200
    staff.post(reverse('reflow:profile_draft_edit', args=pk), curve_data())
    assert profile.draft.version == 1
    staff.post(reverse('reflow:profile_draft_save', args=pk), {'notes': 'From the datasheet'})
    v1 = profile.current_version
    assert (v1.version, v1.notes, points_of(v1)) == (1, 'From the datasheet', CURVE)

    staff.post(reverse('reflow:settings_add', args=pk), {'name': 'Trial 1', 'oven_type': r350.pk})
    trial = profile.oven_settings.get()
    pk = [trial.pk]
    staff.post(reverse('reflow:settings_draft_edit', args=pk), settings_data(v1))
    staff.post(reverse('reflow:settings_draft_save', args=pk), {'notes': ''})
    first = trial.current_version
    assert (first.version, first.zone_svs, first.belt_hz) == (1, SVS, Decimal('6'))
    assert first.created_by_user == user

    staff.post(reverse('reflow:settings_draft_edit', args=pk), settings_data(v1, [0] + SVS[1:], '5.8'))
    staff.post(reverse('reflow:settings_draft_save', args=pk), {'notes': 'Zone 1 off'})
    second = trial.current_version
    assert (second.version, second.zone_svs[0], second.based_on) == (2, 0, first)
    first.refresh_from_db()
    assert first.zone_svs == SVS
    page = staff.get(reverse('reflow:profile_detail', args=[profile.pk])).content.decode()
    assert 'Trial 1' in page and '5.80 Hz' in page and 'Zone 1 off' in page


# --- profile drafts

def test_opening_the_editor_makes_no_draft(staff, profile, profile_v1, settings_v1):
    staff.get(reverse('reflow:profile_draft_edit', args=[profile.pk]))
    staff.get(reverse('reflow:settings_draft_edit', args=[settings_v1.settings_id]))
    assert profile.draft is None and settings_v1.settings.draft is None


def test_unchanged_values_make_no_draft(staff, profile, profile_v1, settings_v1):
    response = staff.post(reverse('reflow:profile_draft_edit', args=[profile.pk]), curve_data(), follow=True)
    assert 'Nothing was changed' in messages_of(response)
    staff.post(reverse('reflow:settings_draft_edit', args=[settings_v1.settings_id]), settings_data(profile_v1))
    assert profile.draft is None and settings_v1.settings.draft is None


def test_edit_forks_the_saved_version(staff, profile, profile_v1):
    url = reverse('reflow:profile_draft_edit', args=[profile.pk])
    staff.post(url, curve_data(peak_max_c=245))
    assert profile.draft.version == 2
    assert profile.draft.peak_max_c == 245
    staff.post(url, curve_data(peak_max_c=240))
    assert (profile.draft.version, profile.draft.peak_max_c) == (2, 240)
    profile_v1.refresh_from_db()
    assert profile_v1.peak_max_c == 250 and points_of(profile_v1) == CURVE


def test_points_are_sorted_and_removed_rows_dropped(staff, profile):
    points = [CURVE[4], CURVE[0], ('SOAK', 100, 170), *CURVE[1:4]]
    staff.post(reverse('reflow:profile_draft_edit', args=[profile.pk]), curve_data(points, delete=[2]))
    assert points_of(profile.draft) == CURVE


def test_removed_and_empty_rows_need_no_values(staff, profile):
    points = [*CURVE, ('HEAT', '', ''), ('HEAT', 50, '')]
    staff.post(reverse('reflow:profile_draft_edit', args=[profile.pk]), curve_data(points, delete=[6]))
    assert points_of(profile.draft) == CURVE


@pytest.mark.parametrize('data', [
    curve_data([*CURVE, ('COOL', 300, 90)]),        # two points at the same time
    curve_data([*CURVE, ('COOL', 400, '')]),        # half a point
    curve_data(peak_min_c=260),                     # limits the wrong way round
    curve_data(soak_min_s=''),                      # part of a soak
])
def test_bad_curve_changes_nothing(staff, profile, profile_v1, data):
    response = staff.post(reverse('reflow:profile_draft_edit', args=[profile.pk]), data)
    assert response.status_code == 200
    assert profile.draft is None


def test_incomplete_draft_can_be_kept_but_not_saved(staff, profile):
    staff.post(reverse('reflow:profile_draft_edit', args=[profile.pk]), curve_data(CURVE[:1]))
    page = staff.get(reverse('reflow:profile_detail', args=[profile.pk]))
    assert page.context['problems']
    assert reverse('reflow:profile_draft_save', args=[profile.pk]) not in page.content.decode()
    staff.post(reverse('reflow:profile_draft_save', args=[profile.pk]), {'notes': ''})
    assert profile.current_version is None and profile.draft


def test_discard_draft(staff, profile, profile_v1):
    staff.post(reverse('reflow:profile_draft_edit', args=[profile.pk]), curve_data(peak_max_c=245))
    url = reverse('reflow:profile_draft_discard', args=[profile.pk])
    staff.get(url)
    assert profile.draft
    staff.post(url)
    assert profile.draft is None and profile.latest_version == profile_v1


def test_old_version_page(staff, profile, profile_v1):
    assert staff.get(reverse('reflow:profile_version_detail', args=[profile.pk, 1])).status_code == 200
    assert staff.get(reverse('reflow:profile_version_detail', args=[profile.pk, 2])).status_code == 404


def test_edit_and_delete_profile(staff, profile, settings_v1):
    staff.post(reverse('reflow:profile_edit', args=[profile.pk]), {
        'name': 'M8', 'paste': 'AIM M8', 'alloy': 'SAC305', 'liquidus_c': 217, 'notes': ''})
    profile.refresh_from_db()
    assert profile.name == 'M8'
    url = reverse('reflow:profile_delete', args=[profile.pk])
    assert 'Delete the settings first' in messages_of(staff.post(url, follow=True))
    staff.post(reverse('reflow:settings_delete', args=[settings_v1.settings_id]))
    staff.post(url)
    assert not ReflowProfile.objects.exists()


# --- oven settings

def test_settings_need_a_saved_profile_version(staff, profile, settings_set, r350):
    staff.post(reverse('reflow:settings_add', args=[profile.pk]), {'name': 'Trial 2', 'oven_type': r350.pk})
    assert OvenSettings.objects.count() == 1
    assert staff.get(reverse('reflow:settings_draft_edit', args=[settings_set.pk])).status_code == 302


def test_settings_name_is_unique_per_profile_and_type(staff, profile, profile_v1, settings_set, r350):
    response = staff.post(reverse('reflow:settings_add', args=[profile.pk]), {'name': 'Trial 1', 'oven_type': r350.pk})
    assert response.context['form'].errors['name']
    other = OvenSettings.objects.create(profile=profile, oven_type=r350, name='Trial 2')
    url = reverse('reflow:settings_rename', args=[other.pk])
    assert staff.post(url, {'name': 'Trial 1'}).context['form'].errors['name']
    staff.post(url, {'name': 'Production'})
    other.refresh_from_db()
    assert other.name == 'Production'


@pytest.mark.parametrize('svs, belt_hz, field', [
    ([281] + SVS[1:], '6', 'zone_1'),
    ([''] + SVS[1:], '6', 'zone_1'),
    ([-1] + SVS[1:], '6', 'zone_1'),
    (SVS, '61', 'belt_hz'),
    (SVS, '', 'belt_hz'),
])
def test_bad_settings_are_shown_at_the_field(staff, profile_v1, settings_set, svs, belt_hz, field):
    response = staff.post(reverse('reflow:settings_draft_edit', args=[settings_set.pk]),
                          settings_data(profile_v1, svs, belt_hz))
    assert list(response.context['form'].errors) == [field]
    assert settings_set.latest_version is None


def test_settings_keep_their_target_until_changed(staff, profile, profile_v1, settings_v1):
    draft = profile.get_or_create_draft()
    url = reverse('reflow:settings_draft_edit', args=[settings_v1.settings_id])
    assert list(staff.get(url).context['form'].fields['profile_version'].queryset) == [profile_v1]
    draft.save_version()
    assert staff.get(url).context['form'].initial['profile_version'] == profile_v1.pk
    staff.post(url, settings_data(draft))
    assert settings_v1.settings.draft.profile_version == draft


def test_settings_version_page_and_discard(staff, profile_v1, settings_v1):
    pk = settings_v1.settings_id
    assert staff.get(reverse('reflow:settings_version_detail', args=[pk, 1])).status_code == 200
    staff.post(reverse('reflow:settings_draft_edit', args=[pk]), settings_data(profile_v1, belt_hz='5'))
    staff.post(reverse('reflow:settings_draft_discard', args=[pk]))
    assert settings_v1.settings.latest_version == settings_v1


def test_draft_with_runs_is_not_discarded(staff, r350, profile_v1, settings_set):
    draft = settings_set.get_or_create_draft(profile_version=profile_v1, zone_svs=SVS, belt_hz=Decimal('6.0'))
    now = timezone.now()
    ReflowRun.objects.create(
        oven=Oven.objects.create(name='Reflow 1', oven_type=r350), run_uuid=uuid.uuid4(), settings_version=draft,
        settings_snapshot={}, started_from='KIOSK', heat_on_dt=now, heat_off_dt=now, end_reason='STOPPED')
    response = staff.post(reverse('reflow:settings_draft_discard', args=[settings_set.pk]), follow=True)
    assert 'has uploaded runs' in messages_of(response)
    assert settings_set.draft == draft
