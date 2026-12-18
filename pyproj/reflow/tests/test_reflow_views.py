import io
import re
import json
import uuid
from datetime import datetime, timedelta
from datetime import timezone as tz
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from reflow.models import Oven, OvenSettings, OvenType, ReflowProfile, ReflowSession
from reflow.sessionlog import read_log
from reflow.urls import urlpatterns

pytestmark = pytest.mark.django_db

SVS = [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 260]
# AIM M8 no-clean, SAC305
CURVE = dict(heat_c=150, heat_s=90, soak_c=200, soak_s=160, spike_c=240, spike_s=225, cool_c=100, cool_s=300)
PROFILE = {'name': 'M8', 'paste': 'AIM M8', 'alloy': 'SAC305', 'liquidus_c': 217, 'notes': ''}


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
                                        alloy='SAC305', liquidus_c=217, **CURVE)


@pytest.fixture
def settings_set(profile, r350):
    return OvenSettings.objects.create(profile=profile, oven_type=r350, name='Trial 1')


@pytest.fixture
def settings_v1(settings_set, profile):
    draft = settings_set.get_or_create_draft(zone_svs=SVS, belt_hz=Decimal('6.0'))
    draft.save_version()
    return draft


LOG = """time,elapsed_s,state,device,pv,out,sv,note
20:38:58.800,2.0,idle,Z1,77,100,100,
20:38:58.800,2.0,idle,T1,1370,0,,open
20:39:07.871,60.0,event,,,,,"HEAT ON: Z1, Z2"
20:39:08.000,62.0,heating,Z1,78,100,180,
20:39:08.000,62.0,heating,T1,25,100,,
20:39:08.500,62.5,heating,Z2,,,,miss: no reply
20:39:09.000,63.0,heating,Z2,,,,no reply
20:39:09.000,63.0,heating,VFD,,,,running
20:39:10.000,122.0,heating,Z2,80.4,100,180,
20:39:10.0
"""
HEAT_ON = datetime(2026, 12, 16, 9, 39, 7, tzinfo=tz.utc)


@pytest.fixture
def make_session(settings, tmp_path, r350):
    settings.MEDIA_ROOT = str(tmp_path)

    def make(log=LOG, oven=None, **values):
        oven = oven or Oven.objects.get_or_create(name='Reflow 1', oven_type=r350)[0]
        return ReflowSession.objects.create(**{
            'oven': oven, 'session_uuid': uuid.uuid4(), 'started_from': 'KIOSK', 'end_reason': 'STOPPED',
            'settings_snapshot': {'name': 'M8 draft', 'draft': True, 'zone_svs': SVS, 'belt_hz': 5.44, 'revisions': []},
            'heat_on_dt': HEAT_ON, 'ready_dt': HEAT_ON + timedelta(minutes=12),
            'heat_off_dt': HEAT_ON + timedelta(minutes=45), 'log_file': ContentFile(log.encode(), name='x.csv'),
            **values})
    return make


def settings_data(svs=SVS, belt_hz='6.0'):
    return {'belt_hz': belt_hz,
            **{f'zone_{zone}': sv for zone, sv in enumerate(svs, 1)}}


def messages_of(response):
    return ' '.join(str(m) for m in response.context['messages'])


# --- access

def test_every_page_is_staff_only(client, r350, profile, settings_v1, make_session):
    oven = make_session().oven
    ids = {'oven_id': oven.pk, 'oven_type_id': r350.pk, 'profile_id': profile.pk,
           'settings_id': settings_v1.settings_id, 'version': 1, 'session_id': oven.sessions.get().pk}
    client.force_login(get_user_model().objects.create_user('user@example.com', password='x'))
    for pattern in urlpatterns:
        kwargs = {k: ids[k] for k in pattern.pattern.converters}
        response = client.get(reverse(f'reflow:{pattern.name}', kwargs=kwargs))
        assert response.status_code == 302 and 'login' in response.url, pattern.name


def test_navigation_links(staff):
    page = staff.get(reverse('erp:settings_index')).content.decode()
    assert reverse('reflow:profile_list') in page and reverse('reflow:oven_type_list') in page    # sidebar, Settings
    assert len(re.findall(r'</i>\s*(Reflow|Ovens|Reflow Profiles|Reflow Sessions)\s*</a>', page)) == 1   # one sidebar item
    for name in ('profile_list', 'session_list', 'oven_list'):
        page = staff.get(reverse(f'reflow:{name}')).content.decode()
        assert all(reverse(f'reflow:{tab}') in page for tab in ('profile_list', 'session_list', 'oven_list')), name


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
        'name': 'AIM M8 SAC305', 'paste': 'AIM M8 no-clean', 'alloy': 'SAC305', 'liquidus_c': 217, **CURVE,
        'notes': 'From the datasheet'})
    profile = ReflowProfile.objects.get()
    assert {field: getattr(profile, field) for field in CURVE} == CURVE

    staff.post(reverse('reflow:settings_add', args=[profile.pk]), {'name': 'Trial 1', 'oven_type': r350.pk})
    trial = profile.oven_settings.get()
    pk = [trial.pk]
    staff.post(reverse('reflow:settings_draft_edit', args=pk), settings_data())
    staff.post(reverse('reflow:settings_draft_save', args=pk), {'notes': ''})
    first = trial.current_version
    assert (first.version, first.zone_svs, first.belt_hz) == (1, SVS, Decimal('6'))
    assert first.created_by_user == user

    staff.post(reverse('reflow:settings_draft_edit', args=pk), settings_data([0] + SVS[1:], '5.8'))
    staff.post(reverse('reflow:settings_draft_save', args=pk), {'notes': 'Zone 1 off'})
    second = trial.current_version
    assert (second.version, second.zone_svs[0], second.based_on) == (2, 0, first)
    first.refresh_from_db()
    assert first.zone_svs == SVS
    page = staff.get(reverse('reflow:profile_detail', args=[profile.pk])).content.decode()
    assert 'Trial 1' in page and '5.80 Hz' in page and 'Zone 1 off' in page


# --- profiles and drafts

def test_opening_the_editor_makes_no_draft(staff, profile, settings_v1):
    staff.get(reverse('reflow:settings_draft_edit', args=[settings_v1.settings_id]))
    assert settings_v1.settings.draft is None


def test_unchanged_values_make_no_draft(staff, profile, settings_v1):
    response = staff.post(reverse('reflow:settings_draft_edit', args=[settings_v1.settings_id]), settings_data(), follow=True)
    assert 'Nothing was changed' in messages_of(response)
    assert settings_v1.settings.draft is None


@pytest.mark.parametrize('changes, field', [
    ({'soak_s': 90}, 'soak_s'), ({'spike_c': 190}, 'spike_c'), ({'cool_c': ''}, 'cool_c'), ({'heat_s': -5}, 'heat_s')])
def test_bad_curve_changes_nothing(staff, profile, changes, field):
    response = staff.post(reverse('reflow:profile_edit', args=[profile.pk]), {**PROFILE, **CURVE, **changes})
    assert set(response.context['form'].errors) == {field}
    profile.refresh_from_db()
    assert {name: getattr(profile, name) for name in CURVE} == CURVE


def test_profile_is_one_form(staff, profile):
    response = staff.get(reverse('reflow:profile_edit', args=[profile.pk]))
    page = response.content.decode()
    for name in response.context['form'].fields:
        assert page.count(f'name="{name}"') == 1, name
    assert [(name, temp.value(), time.value()) for name, temp, time in response.context['form'].curve_rows()] == [
        ('Heat', 150, 90), ('Soak', 200, 160), ('Spike', 240, 225), ('Cool', 100, 300)]


def test_edit_and_delete_profile(staff, profile, settings_v1):
    staff.post(reverse('reflow:profile_edit', args=[profile.pk]), {**PROFILE, **CURVE, 'spike_c': 245})
    profile.refresh_from_db()
    assert (profile.name, profile.spike_c) == ('M8', 245)
    url = reverse('reflow:profile_delete', args=[profile.pk])
    assert 'Delete the settings first' in messages_of(staff.post(url, follow=True))
    staff.post(reverse('reflow:settings_delete', args=[settings_v1.settings_id]))
    staff.post(url)
    assert not ReflowProfile.objects.exists()


# --- oven settings

def test_settings_name_is_unique_per_profile_and_type(staff, profile, settings_set, r350):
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
def test_bad_settings_are_shown_at_the_field(staff, profile, settings_set, svs, belt_hz, field):
    response = staff.post(reverse('reflow:settings_draft_edit', args=[settings_set.pk]),
                          settings_data(svs, belt_hz))
    assert list(response.context['form'].errors) == [field]
    assert settings_set.latest_version is None


def test_settings_version_page_and_discard(staff, profile, settings_v1):
    pk = settings_v1.settings_id
    assert staff.get(reverse('reflow:settings_version_detail', args=[pk, 1])).status_code == 200
    staff.post(reverse('reflow:settings_draft_edit', args=[pk]), settings_data(belt_hz='5'))
    staff.post(reverse('reflow:settings_draft_discard', args=[pk]))
    assert settings_v1.settings.latest_version == settings_v1


def test_draft_with_sessions_is_not_discarded(staff, r350, profile, settings_set):
    draft = settings_set.get_or_create_draft(zone_svs=SVS, belt_hz=Decimal('6.0'))
    now = timezone.now()
    ReflowSession.objects.create(
        oven=Oven.objects.create(name='Reflow 1', oven_type=r350), session_uuid=uuid.uuid4(), settings_version=draft,
        settings_snapshot={}, started_from='KIOSK', heat_on_dt=now, heat_off_dt=now, end_reason='STOPPED')
    response = staff.post(reverse('reflow:settings_draft_discard', args=[settings_set.pk]), follow=True)
    assert 'has uploaded sessions' in messages_of(response)
    assert settings_set.draft == draft


# --- sessions

def test_read_log():
    log = read_log(io.BytesIO(LOG.encode()), 2)
    assert log == {
        'heat_on_s': 60, 'zones': {'Z1': [[2, 77], [62, 78]], 'Z2': [[63, None], [122, 80]]},
        'probe': [[2, None], [62, 25]], 'events': [(60, 'HEAT ON: Z1, Z2')]}
    # No heat-on event: the first reading while heating. No probe: no line.
    lines = [line for line in LOG.splitlines() if 'HEAT ON' not in line and ',T1,25' not in line]
    log = read_log(io.BytesIO('\n'.join(lines).encode()), 2)
    assert log['heat_on_s'] == 62 and log['probe'] == []


def test_long_log_is_thinned_but_not_the_probe():
    rows = [f'x,{i},heating,{device},100,0,180,' for i in range(5000) for device in ('Z1', 'T1')]
    log = read_log(io.BytesIO('\n'.join([LOG.splitlines()[0], *rows]).encode()), 1)
    assert 500 < len(log['zones']['Z1']) <= 600 and len(log['probe']) == 5000


def test_session_list_shows_and_filters(staff, r350, make_session, settings_v1, profile):
    other = Oven.objects.create(name='Reflow 2', oven_type=r350)
    draft_session = make_session()
    session = make_session(oven=other, end_reason='FAULT', ready_dt=None, settings_version=settings_v1,
                   profile=profile, heat_on_dt=HEAT_ON + timedelta(minutes=5))
    session.passes.create(start_s=100, end_s=400)
    session.passes.create(start_s=500, end_s=800)
    url = reverse('reflow:session_list')
    response = staff.get(url)
    assert list(response.context['page_obj']) == [session, draft_session]       # newest first
    assert response.context['page_obj'][0].pass_count == 2
    page = response.content.decode()
    assert 'M8 draft' in page and 'Trial 1 v1' in page and '45 min' in page and '12 min' in page

    for query, expected in [
            (f'oven={other.pk}', [session]), (f'profile={profile.pk}', [session]), ('end_reason=STOPPED', [draft_session]),
            (f'settings_version={settings_v1.pk}', [session]), (f'oven={other.pk}&end_reason=STOPPED', []),
            ('oven=99999&end_reason=x', [session, draft_session])]:
        assert list(staff.get(f'{url}?{query}').context['page_obj']) == expected, query


def test_session_list_pages_keep_the_filter(staff, make_session):
    first = make_session()
    ReflowSession.objects.bulk_create(
        ReflowSession(oven=first.oven, session_uuid=uuid.uuid4(), settings_snapshot={}, started_from='CLI', heat_on_dt=HEAT_ON,
                  heat_off_dt=HEAT_ON, end_reason='STOPPED', log_file='x.csv') for _ in range(50))
    page = staff.get(reverse('reflow:session_list') + '?end_reason=STOPPED').content.decode()
    assert '?end_reason=STOPPED&amp;page=2' in page
    assert len(staff.get(reverse('reflow:session_list') + '?end_reason=STOPPED&page=2').context['page_obj']) == 1


def test_session_detail(staff, make_session, settings_v1, profile):
    session = make_session(settings_version=settings_v1, profile=profile, end_reason='FAULT',
                   fault_reason='Z3 over temperature', operator_email='op@example.com', bus_misses=7,
                   settings_snapshot={'name': 'M8 draft', 'draft': True, 'zone_svs': SVS, 'belt_hz': 5.44,
                                      'revisions': [{'revision': 2, 'at_s': 660, 'zone_svs': SVS, 'belt_hz': 5.8}]})
    session.passes.create(order=1, start_s=1260, end_s=1560, ramp_avg='1.80', ramp_max='3.10',
                      soak_s=84, tal_s=20, peak_c=243, t40_to_peak_s=None, cool_max='2.00')
    session.passes.create(order=2, start_s=660, end_s=960)       # uploaded late
    response = staff.get(reverse('reflow:session_detail', args=[session.pk]))
    page = response.content.decode()
    for text in ('Z3 over temperature', 'op@example.com', 'Trial 1 v1', '5.80 Hz', session.log_file.url):
        assert text in page, text
    chart = response.context['chart']
    assert [(m['x'], m['text']) for m in chart['markers']] == [(0, 'Heat on'), (12, 'Ready'), (10, 'Rev 2'), (45, 'Fault')]
    assert chart['passes'] == [{'from': 10, 'to': 15, 'text': 'Pass 1'}, {'from': 20, 'to': 25, 'text': 'Pass 2'}]
    assert chart['zones']['Z1'] == [[-0.967, 77], [0.033, 78]]
    table = {row['label']: (row['target'], *row['cells'][1]) for row in response.context['pass_table']}
    assert table == {
        'Peak': (240, 243, 3), 'Time above liquidus': (50, 20, -30), '40 °C to peak': (214, None, None),
        'Soak time': (70, 84, 14), 'Average ramp, 40 °C to soak': (1.39, Decimal('1.80'), 0.41),
        'Steepest ramp': (1.39, Decimal('3.10'), 1.71), 'Steepest cooling': (1.87, Decimal('2.00'), 0.13)}
    assert response.context['pass_chart'] is None           # the log has no such pass


def test_passes_are_drawn_against_the_curve(staff, make_session, profile):
    rows = [(100, 25), (110, 35), (120, 45), (200, 150), (300, ''), (310, 243), (380, 100), (390, 90)]
    log = LOG + '\n' + ''.join(f'x,{s},heating,T1,{pv},100,,\n' for s, pv in rows)
    session = make_session(log=log, profile=profile)
    session.passes.create(start_s=110, end_s=390)
    session.passes.create(start_s=1000, end_s=1100)             # not in the log
    response = staff.get(reverse('reflow:session_detail', args=[session.pk]))
    chart = response.context['pass_chart']
    assert chart['curve'] == [(0, 25), (90, 150), (160, 200), (225, 240), (300, 100)] and chart['liquidus'] == 217
    # 40 °C at 115 s in the log and at 10.8 s on the curve. It ends at 100 °C, where the curve does.
    assert chart['passes'] == [{'text': 'Pass 1', 'points': [
        [5.8, 35], [15.8, 45], [95.8, 150], [205.8, 243], [275.8, 100]]}]
    assert 'id="pass-chart"' in response.content.decode()


def test_session_detail_without_log_profile_or_ready(staff, make_session):
    session = make_session(ready_dt=None)
    session.passes.create(start_s=100, end_s=400, peak_c=243)
    session.log_file.storage.delete(session.log_file.name)
    response = staff.get(reverse('reflow:session_detail', args=[session.pk]))
    assert response.status_code == 200
    assert 'cannot be read' in response.content.decode() and 'Never' in response.content.decode()


def test_session_of_an_oven_that_changed_type(staff, make_session):
    session = make_session()
    session.oven.oven_type = OvenType.objects.create(
        name='Small', zone_count=1, sv_max=250, belt_hz_min=1, belt_hz_max=15,
        zone_layout=[{'zone': 1, 'label': 'T1', 'row': 'top', 'column': 1, 'span': 1}])
    session.oven.save()
    page = staff.get(reverse('reflow:session_detail', args=[session.pk])).content.decode()
    assert '180, 180, 175' in page


def test_oven_and_settings_pages_list_their_sessions(staff, make_session, settings_v1, profile):
    other = make_session()
    sessions = [make_session(settings_version=settings_v1, profile=profile) for _ in range(11)]
    response = staff.get(reverse('reflow:settings_version_detail', args=[settings_v1.settings_id, 1]))
    assert len(response.context['sessions']) == 10 and other not in response.context['sessions']
    assert f'?settings_version={settings_v1.pk}">Show all {len(sessions)} sessions' in response.content.decode()
    response = staff.get(reverse('reflow:oven_edit', args=[other.oven_id]))
    assert 'Show all 12 sessions' in response.content.decode()
