# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import csv

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import (
    OvenForm, OvenSettingsForm, OvenTypeForm, ReflowProfileForm, SessionFilterForm,
    SaveVersionForm, SettingsVersionForm,
)
from .models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ProbePass, ReflowProfile, ReflowSession,
)
from .sessionlog import read_log

FORM_ERRORS = 'Some field values have errors. Please review, and amend as required.'
SESSIONS_SHOWN = 10     # on the page of an oven or a settings version


def _form_page(request, form, title, back, submit='Save Changes', intro=''):
    return render(request, 'reflow/form_page.html', {
        'form': form, 'title': title, 'back': back, 'submit': submit, 'intro': intro})


def _delete_page(request, obj, title, text, back, done, blocked):
    """Ask, then delete. `done`: where to go afterwards. `blocked`: the message if other records
    still need this one (PROTECT)."""
    if request.method == 'POST':
        try:
            obj.delete()
        except ProtectedError:
            messages.error(request, blocked)
            return redirect(back)
        messages.success(request, f'{title.removeprefix("Delete ")} deleted.')
        return redirect(done)
    return render(request, 'reflow/confirm_page.html', {
        'title': title, 'text': text, 'back': back, 'submit': 'Delete'})


# --- ovens

@staff_member_required
def oven_list(request):
    return render(request, 'reflow/oven_list.html', {
        'ovens': Oven.objects.select_related('oven_type'), 'form': OvenForm(prefix='oven')})


@staff_member_required
@require_POST
def oven_add(request):
    form = OvenForm(request.POST, prefix='oven')
    if not form.is_valid():
        messages.warning(request, FORM_ERRORS)
        return redirect('reflow:oven_list')
    oven = form.save()
    messages.success(request, 'Oven added.')
    return redirect('reflow:oven_edit', oven.pk)


@staff_member_required
def oven_edit(request, oven_id):
    oven = get_object_or_404(Oven, pk=oven_id)
    form = OvenForm(request.POST or None, instance=oven)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Oven updated.')
            return redirect('reflow:oven_list')
        messages.warning(request, FORM_ERRORS)
    return render(request, 'reflow/oven_edit.html', {
        'form': form, 'oven': oven, **_sessions_card(oven.sessions, f'oven={oven.pk}')})


@staff_member_required
@require_POST
def oven_regenerate_key(request, oven_id):
    oven = get_object_or_404(Oven, pk=oven_id)
    oven.regenerate_api_key()
    messages.success(request, "The oven's API key has been regenerated.")
    return redirect('reflow:oven_edit', oven.pk)


@staff_member_required
def oven_delete(request, oven_id):
    oven = get_object_or_404(Oven, pk=oven_id)
    return _delete_page(
        request, oven, 'Delete Oven', f'Delete the oven "{oven}"? Its API key stops working.',
        back=reverse('reflow:oven_list'), done=reverse('reflow:oven_list'),
        blocked='This oven has uploaded sessions, so it cannot be deleted.')


# --- oven types (Settings hub)

@staff_member_required
def oven_type_list(request):
    return render(request, 'reflow/oven_type_list.html', {'oven_types': OvenType.objects.prefetch_related('ovens')})


@staff_member_required
def oven_type_add(request):
    form = OvenTypeForm(request.POST or None)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Oven type added.')
            return redirect('reflow:oven_type_list')
        messages.warning(request, FORM_ERRORS)
    return render(request, 'reflow/oven_type_edit.html', {'form': form})


@staff_member_required
def oven_type_edit(request, oven_type_id):
    oven_type = get_object_or_404(OvenType, pk=oven_type_id)
    # Drawn from the saved row, before the form puts unchecked values on its instance.
    grid = oven_type.zone_grid([None] * oven_type.zone_count)
    form = OvenTypeForm(request.POST or None, instance=oven_type)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Oven type updated.')
            return redirect('reflow:oven_type_edit', oven_type.pk)
        messages.warning(request, FORM_ERRORS)
    return render(request, 'reflow/oven_type_edit.html', {'form': form, 'oven_type': oven_type, 'grid': grid})


@staff_member_required
def oven_type_delete(request, oven_type_id):
    oven_type = get_object_or_404(OvenType, pk=oven_type_id)
    back = reverse('reflow:oven_type_list')
    return _delete_page(
        request, oven_type, 'Delete Oven Type', f'Delete the oven type "{oven_type}"?', back=back, done=back,
        blocked='This oven type has ovens or oven settings. Delete those first.')


# --- paste profiles

def _problems(draft):
    """Why this draft can't be saved as a version yet: a list of messages."""
    try:
        draft.check_complete()
    except ValidationError as e:
        return e.messages
    return []


@staff_member_required
def profile_list(request):
    profiles = list(ReflowProfile.objects.prefetch_related('oven_settings__oven_type'))
    return render(request, 'reflow/profile_list.html', {'profiles': profiles})


def _profile_form(request, profile, title, submit, back, done_text):
    """One form for the whole profile: the paste and its target curve."""
    form = ReflowProfileForm(request.POST or None, instance=profile)
    if request.method == 'POST':
        if form.is_valid():
            profile = form.save()
            messages.success(request, done_text)
            return redirect('reflow:profile_detail', profile.pk)
        messages.warning(request, FORM_ERRORS)
    return render(request, 'reflow/profile_form.html', {
        'form': form, 'title': title, 'submit': submit, 'back': back, 'start_c': ReflowProfile.START_C})


@staff_member_required
def profile_add(request):
    return _profile_form(request, None, 'Add Reflow Profile', 'Add Profile', reverse('reflow:profile_list'),
                         'Profile added.')


@staff_member_required
def profile_detail(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    sets = []
    for s in profile.oven_settings.select_related('oven_type').prefetch_related(
            'versions__created_by_user', 'versions__created_by_oven'):
        versions = list(s.versions.all())
        for v in versions:
            v.settings = s      # with its oven type, so that zone_grid() makes no query
        latest = versions[0] if versions else None
        current = next((v for v in versions if not v.is_draft()), None)
        sets.append({'settings': s, 'versions': versions, 'latest': latest, 'current': current,
                     'problems': _problems(latest) if latest and latest.is_draft() else []})
    return render(request, 'reflow/profile_detail.html', {
        'profile': profile, 'sets': sets, 'curve': {    # for partial-curve-js.html
            'points': [{'x': p['time_s'], 'y': p['temp_c'], 'phase': p['phase'].lower()} for p in profile.points],
            'liquidus': profile.liquidus_c},
    })


@staff_member_required
def profile_edit(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    return _profile_form(request, profile, 'Edit Reflow Profile', 'Save Changes',
                         reverse('reflow:profile_detail', args=[profile.pk]), 'Profile updated.')


@staff_member_required
def profile_delete(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    return _delete_page(
        request, profile, 'Delete Reflow Profile', f'Delete the profile "{profile}"?',
        back=reverse('reflow:profile_detail', args=[profile.pk]), done=reverse('reflow:profile_list'),
        blocked='This profile has oven settings or uploaded sessions. Delete the settings first. A profile with sessions cannot be deleted.')


def _save_page(request, draft, back, what):
    if draft is None:
        messages.info(request, 'There are no unsaved changes to save.')
        return redirect(back)
    form = SaveVersionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            draft.save_version(form.cleaned_data['notes'])
        except ValidationError as e:
            for message in e.messages:
                messages.error(request, message)
        else:
            messages.success(request, f'Version {draft.version} saved.')
        return redirect(back)
    return _form_page(request, form, 'Save as New Version', back, submit=f'Save Version {draft.version}', intro=(
        f'Marks draft version {draft.version} of {what} as the current version. A saved version never changes: '
        'the next edit starts a new draft.'))


def _discard_page(request, draft, back):
    if draft is None:
        messages.info(request, 'There is no draft to discard.')
        return redirect(back)
    if request.method == 'POST':
        version = draft.version
        try:
            draft.delete()
        except ProtectedError:
            messages.error(request, f'Draft version {version} has uploaded sessions, so it cannot be discarded.')
            return redirect(back)
        messages.success(request, f'Draft version {version} discarded.')
        return redirect(back)
    return render(request, 'reflow/confirm_page.html', {
        'title': 'Discard Draft', 'back': back, 'submit': 'Discard Draft',
        'text': f'Discard draft version {draft.version}? Everything changed since the last saved version will be '
                'lost. This cannot be undone.'})


# --- oven settings

def _settings_url(oven_settings):
    """The set's card on its profile's page."""
    return reverse('reflow:profile_detail', args=[oven_settings.profile_id]) + f'#settings-{oven_settings.pk}'


@staff_member_required
def settings_add(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    back = reverse('reflow:profile_detail', args=[profile.pk]) + '#oven-settings'
    form = OvenSettingsForm(request.POST or None, instance=OvenSettings(profile=profile))
    if request.method == 'POST':
        if form.is_valid():
            oven_settings = form.save()
            messages.success(request, 'Oven settings added. Now enter the setpoints and the belt speed.')
            return redirect('reflow:settings_draft_edit', oven_settings.pk)
        messages.warning(request, FORM_ERRORS)
    return _form_page(request, form, 'Add Oven Settings', back, submit='Add Settings', intro=(
        f'A named set of zone setpoints and belt speed that gives the target curve of "{profile}" on one type of '
        'oven. A profile can have several sets, so that a known-good one stays available while you tune another.'))


@staff_member_required
def settings_rename(request, settings_id):
    oven_settings = get_object_or_404(OvenSettings, pk=settings_id)
    back = _settings_url(oven_settings)
    form = OvenSettingsForm(request.POST or None, instance=oven_settings)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Oven settings renamed.')
            return redirect(back)
        messages.warning(request, FORM_ERRORS)
    return _form_page(request, form, 'Rename Oven Settings', back, submit='Rename')


@staff_member_required
def settings_delete(request, settings_id):
    oven_settings = get_object_or_404(OvenSettings, pk=settings_id)
    return _delete_page(
        request, oven_settings, 'Delete Oven Settings',
        f'Delete the oven settings "{oven_settings.name}" ({oven_settings.oven_type}) with all versions?',
        back=_settings_url(oven_settings),
        done=reverse('reflow:profile_detail', args=[oven_settings.profile_id]) + '#oven-settings',
        blocked='These settings have sessions, so they cannot be deleted.')


@staff_member_required
def settings_draft_edit(request, settings_id):
    """Edit the draft, or, if the latest version is SAVED, what would become the next draft: the
    draft is made when a change is submitted, not when the page is opened. The form works on a
    scratch instance, so a SAVED version can't be changed by it."""
    oven_settings = get_object_or_404(OvenSettings.objects.select_related('profile', 'oven_type'), pk=settings_id)
    latest = oven_settings.latest_version
    back = _settings_url(oven_settings)
    values = {'zone_svs': latest.zone_svs, 'belt_hz': latest.belt_hz} if latest else {}
    form = SettingsVersionForm(request.POST or None, instance=OvenSettingsVersion(settings=oven_settings, **values))
    if request.method == 'POST':
        if form.is_valid():
            new_values = {f: getattr(form.instance, f) for f in ('zone_svs', 'belt_hz')}
            if new_values == values:
                messages.info(request, 'Nothing was changed.')
                return redirect(back)
            with transaction.atomic():
                draft = oven_settings.get_or_create_draft(user=request.user, **new_values)
                for field, value in new_values.items():
                    setattr(draft, field, value)
                draft.save()
            messages.success(request, f'Draft version {draft.version} updated.')
            return redirect(back)
        messages.warning(request, FORM_ERRORS)
    return render(request, 'reflow/settings_draft_edit.html', {
        'oven_settings': oven_settings, 'latest': latest, 'form': form, 'back': back})


@staff_member_required
def settings_draft_save(request, settings_id):
    oven_settings = get_object_or_404(OvenSettings, pk=settings_id)
    return _save_page(request, oven_settings.draft, _settings_url(oven_settings), f'"{oven_settings.name}"')


@staff_member_required
def settings_draft_discard(request, settings_id):
    oven_settings = get_object_or_404(OvenSettings, pk=settings_id)
    return _discard_page(request, oven_settings.draft, _settings_url(oven_settings))


@staff_member_required
def settings_version_detail(request, settings_id, version):
    version = get_object_or_404(
        OvenSettingsVersion.objects.select_related(
            'settings__profile', 'settings__oven_type', 'created_by_user', 'created_by_oven',
            'based_on__settings'),
        settings_id=settings_id, version=version)
    return render(request, 'reflow/settings_version_detail.html', {
        'version': version, 'oven_settings': version.settings, 'back': _settings_url(version.settings),
        'current': version.settings.current_version,
        **_sessions_card(version.sessions, f'settings_version={version.pk}')})


# --- sessions

def _with_session_details(sessions):
    """What partial-sessions.html needs."""
    return sessions.select_related(
        'oven', 'profile', 'settings_version__settings',
    ).annotate(pass_count=Count('passes')).order_by('-heat_on_dt', '-pk')    # Count drops Meta.ordering


def _sessions_card(sessions, query):
    """The latest of `sessions` for partial-sessions-card.html. `query` gives them all on the session list."""
    return {'sessions': _with_session_details(sessions)[:SESSIONS_SHOWN], 'session_count': sessions.count(), 'sessions_query': query}


@staff_member_required
def session_list(request):
    form = SessionFilterForm(request.GET)
    page_obj = Paginator(_with_session_details(form.filter(ReflowSession.objects)), 50).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    return render(request, 'reflow/session_list.html', {
        'form': form, 'page_obj': page_obj, 'query': query.urlencode(),
        'settings_version': form.cleaned_data.get('settings_version')})


def _pass_table(passes, profile):
    """Rows for the probe passes: the measure, its target (None without a profile) and a
    (value, difference from the target) for each pass."""
    targets = profile.targets() if profile else {}
    rows = []
    for label, unit, field in ProbePass.MEASURES:
        target = targets.get(field)
        values = [getattr(probe_pass, field) for probe_pass in passes]
        rows.append({'label': label, 'unit': unit, 'target': target, 'cells': [
            (value, None if value is None or target is None else round(float(value) - target, 2)) for value in values]})
    return rows


def _pass_chart(profile, log, passes):
    """The target curve, and the probe's trace for each pass, in seconds. Each trace is shifted to
    cross 40 °C when the curve does, because a pass has no start time of its own: the probe waits
    on the belt outside the oven. It ends when it has cooled to the end of the curve. None if the
    log has no trace to show."""
    def rises_through_40(points):
        for (t0, c0), (t1, c1) in zip(points, points[1:]):
            if c0 < 40 <= c1:
                return t0 + (40 - c0) * (t1 - t0) / (c1 - c0)

    curve = [(p['time_s'], p['temp_c']) for p in profile.points]
    start = rises_through_40(curve)
    lines = []
    for probe_pass in passes:
        # The stored times are rounded, so look a little before them for the last reading below 40.
        points = [(s, c) for s, c in log['probe']
                  if c is not None and probe_pass.start_s - 5 <= s <= probe_pass.end_s + 1]
        crossing = rises_through_40(points)
        if crossing is None or start is None:
            continue
        peak = max(range(len(points)), key=lambda i: points[i][1])
        end = next((i for i in range(peak, len(points)) if points[i][1] <= profile.cool_c), len(points) - 1)
        lines.append({'text': f'Pass {probe_pass.number}',
                      'points': [[round(s - crossing + start, 1), c] for s, c in points[:end + 1]]})
    return {'curve': curve, 'liquidus': profile.liquidus_c, 'passes': lines} if lines else None


def _session_chart(session, log, passes):
    """Data for partial-session-chart-js.html. Times are minutes from heat-on."""
    start = log['heat_on_s']

    def minutes(seconds):
        return round((seconds - start) / 60, 3)

    def line(points):
        return [[minutes(s), pv] for s, pv in points]

    markers = [{'x': 0, 'text': 'Heat on'}]
    if session.ready_dt:
        markers.append({'x': (session.ready_dt - session.heat_on_dt).total_seconds() / 60, 'text': 'Ready'})
    markers += [{'x': minutes(r['at_s']), 'text': f"Rev {r['revision']}"}
                for r in session.settings_snapshot.get('revisions', [])]
    markers.append({'x': (session.heat_off_dt - session.heat_on_dt).total_seconds() / 60,
                    'text': 'Stop' if session.end_reason == 'STOPPED' else session.get_end_reason_display()})
    return {
        'zones': {name: line(points) for name, points in log['zones'].items()},
        'probe': line(log['probe']), 'markers': markers,
        'passes': [{'from': minutes(p.start_s), 'to': minutes(p.end_s), 'text': f'Pass {p.number}'} for p in passes],
    }


@staff_member_required
def session_detail(request, session_id):
    session = get_object_or_404(ReflowSession.objects.select_related(
        'oven__oven_type', 'profile', 'settings_version__settings', 'operator'), pk=session_id)
    passes = sorted(session.passes.all(), key=lambda p: p.start_s)      # a late upload can be an early pass
    for number, probe_pass in enumerate(passes, 1):
        probe_pass.number = number
    try:
        with session.log_file.open('rb') as f:
            log = read_log(f, session.oven.oven_type.zone_count)
    except (OSError, ValueError, csv.Error):    # the file is missing, or damaged
        log = None
    start = log['heat_on_s'] if log else 0
    for probe_pass in passes:
        probe_pass.from_min = (probe_pass.start_s - start) / 60
    return render(request, 'reflow/session_detail.html', {
        'session': session, 'passes': passes, 'pass_table': _pass_table(passes, session.profile),
        'pass_chart': _pass_chart(session.profile, log, passes) if session.profile and log and log['zones'] else None,
        'chart': _session_chart(session, log, passes) if log and log['zones'] else None,
        'zone_names': list(log['zones']) if log else [],
        'events': [((s - start) / 60, text) for s, text in log['events']] if log else [],
        'revisions': [{**r, 'from_min': (r['at_s'] - start) / 60}
                      for r in session.settings_snapshot.get('revisions', [])],
    })
