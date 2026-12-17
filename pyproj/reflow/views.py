# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import (
    OvenForm, OvenSettingsForm, OvenTypeForm, PointFormSet, ProfileVersionForm, ReflowProfileForm,
    SaveVersionForm, SettingsVersionForm,
)
from .models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ReflowProfile, ReflowProfilePoint, ReflowProfileVersion,
)

FORM_ERRORS = 'Some field values have errors. Please review, and amend as required.'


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
    return render(request, 'reflow/oven_edit.html', {'form': form, 'oven': oven})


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
        blocked='This oven has uploaded runs, so it cannot be deleted.')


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

def _curve(profile, version):
    """Data for the target curve chart (partial-curve.html)."""
    return {
        'points': [{'x': p.time_s, 'y': p.temp_c, 'phase': p.get_phase_display()} for p in version.points.all()],
        'liquidus': profile.liquidus_c, 'peak': [version.peak_min_c, version.peak_max_c],
    }


def _problems(draft):
    """Why this draft can't be saved as a version yet: a list of messages."""
    try:
        draft.check_complete()
    except ValidationError as e:
        return e.messages
    return []


@staff_member_required
def profile_list(request):
    profiles = list(ReflowProfile.objects.prefetch_related('versions', 'oven_settings__oven_type'))
    return render(request, 'reflow/profile_list.html', {'profiles': profiles})


@staff_member_required
def profile_add(request):
    form = ReflowProfileForm(request.POST or None)
    if request.method == 'POST':
        if form.is_valid():
            profile = form.save()
            messages.success(request, 'Profile added. Now enter its target curve and process window.')
            return redirect('reflow:profile_draft_edit', profile.pk)
        messages.warning(request, FORM_ERRORS)
    return _form_page(request, form, 'Add Reflow Profile', reverse('reflow:profile_list'), submit='Add Profile')


@staff_member_required
def profile_detail(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    version = profile.latest_version
    sets = []
    for s in profile.oven_settings.select_related('oven_type').prefetch_related(
            'versions__created_by_user', 'versions__created_by_oven', 'versions__profile_version'):
        versions = list(s.versions.all())
        for v in versions:
            v.settings = s      # with its oven type, so that zone_grid() makes no query
        latest = versions[0] if versions else None
        current = next((v for v in versions if not v.is_draft()), None)
        sets.append({'settings': s, 'versions': versions, 'latest': latest, 'current': current,
                     'problems': _problems(latest) if latest and latest.is_draft() else []})
    return render(request, 'reflow/profile_detail.html', {
        'profile': profile, 'version': version, 'current': profile.current_version,
        'versions': profile.versions.prefetch_related('points'),
        'curve': _curve(profile, version) if version else None,
        'problems': _problems(version) if version and version.is_draft() else [],
        'sets': sets,
    })


@staff_member_required
def profile_edit(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    back = reverse('reflow:profile_detail', args=[profile.pk])
    form = ReflowProfileForm(request.POST or None, instance=profile)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated.')
            return redirect(back)
        messages.warning(request, FORM_ERRORS)
    return _form_page(request, form, 'Edit Reflow Profile', back, intro=(
        'These details apply to every version of the profile. The target curve and the process window are '
        'in its versions.'))


@staff_member_required
def profile_delete(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    return _delete_page(
        request, profile, 'Delete Reflow Profile', f'Delete the profile "{profile}" with all its versions?',
        back=reverse('reflow:profile_detail', args=[profile.pk]), done=reverse('reflow:profile_list'),
        blocked='This profile has oven settings or uploaded runs. Delete the settings first. A profile with runs cannot be deleted.')


@staff_member_required
def profile_draft_edit(request, profile_id):
    """Edit the draft, or, if the latest version is SAVED, what would become the next draft:
    the draft is made when a change is submitted, not when the page is opened. The form works
    on a scratch instance, so a SAVED version can't be changed by it."""
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    latest = profile.latest_version
    back = reverse('reflow:profile_detail', args=[profile.pk])
    fields = ReflowProfileVersion.WINDOW_FIELDS
    values = {f: getattr(latest, f) for f in fields} if latest else {}
    points = [(p.phase, p.time_s, p.temp_c) for p in latest.points.all()] if latest else []

    form = ProfileVersionForm(request.POST or None, instance=ReflowProfileVersion(profile=profile, **values))
    formset = PointFormSet(request.POST or None, prefix='points',
                           initial=[dict(zip(('phase', 'time_s', 'temp_c'), p)) for p in points])
    if request.method == 'POST':
        if form.is_valid() and formset.is_valid():
            new_values = {f: form.cleaned_data[f] for f in fields}
            new_points = formset.points()
            if latest and new_values == values and new_points == points:
                messages.info(request, 'Nothing was changed.')
                return redirect(back)
            with transaction.atomic():
                draft = profile.get_or_create_draft(**new_values)
                for field, value in new_values.items():
                    setattr(draft, field, value)
                draft.save()
                draft.points.all().delete()
                ReflowProfilePoint.objects.bulk_create(
                    ReflowProfilePoint(version=draft, order=order, phase=phase, time_s=time_s, temp_c=temp_c)
                    for order, (phase, time_s, temp_c) in enumerate(new_points))
            messages.success(request, f'Draft version {draft.version} updated.')
            return redirect(back)
        messages.warning(request, FORM_ERRORS)
    return render(request, 'reflow/profile_draft_edit.html', {
        'profile': profile, 'latest': latest, 'form': form, 'formset': formset, 'back': back})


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
            messages.error(request, f'Draft version {version} has uploaded runs, so it cannot be discarded.')
            return redirect(back)
        messages.success(request, f'Draft version {version} discarded.')
        return redirect(back)
    return render(request, 'reflow/confirm_page.html', {
        'title': 'Discard Draft', 'back': back, 'submit': 'Discard Draft',
        'text': f'Discard draft version {draft.version}? Everything changed since the last saved version will be '
                'lost. This cannot be undone.'})


@staff_member_required
def profile_draft_save(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    return _save_page(request, profile.draft, reverse('reflow:profile_detail', args=[profile.pk]), f'"{profile}"')


@staff_member_required
def profile_draft_discard(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    return _discard_page(request, profile.draft, reverse('reflow:profile_detail', args=[profile.pk]))


@staff_member_required
def profile_version_detail(request, profile_id, version):
    version = get_object_or_404(ReflowProfileVersion.objects.select_related('profile'),
                                profile_id=profile_id, version=version)
    return render(request, 'reflow/profile_version_detail.html', {
        'profile': version.profile, 'version': version, 'curve': _curve(version.profile, version),
        'current': version.profile.current_version})


# --- oven settings

def _settings_url(oven_settings):
    """The set's card on its profile's page."""
    return reverse('reflow:profile_detail', args=[oven_settings.profile_id]) + f'#settings-{oven_settings.pk}'


@staff_member_required
def settings_add(request, profile_id):
    profile = get_object_or_404(ReflowProfile, pk=profile_id)
    back = reverse('reflow:profile_detail', args=[profile.pk]) + '#oven-settings'
    if profile.current_version is None:
        messages.warning(request, 'Save a version of the profile first. Oven settings are made for a saved target curve.')
        return redirect(back)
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
        blocked='These settings have runs, so they cannot be deleted.')


@staff_member_required
def settings_draft_edit(request, settings_id):
    """As profile_draft_edit, for the setpoints and belt speed."""
    oven_settings = get_object_or_404(OvenSettings.objects.select_related('profile', 'oven_type'), pk=settings_id)
    latest = oven_settings.latest_version
    back = _settings_url(oven_settings)
    current_target = oven_settings.profile.current_version
    if current_target is None:
        messages.warning(request, 'Save a version of the profile first.')
        return redirect(back)
    values = {'profile_version': latest.profile_version, 'zone_svs': latest.zone_svs,
              'belt_hz': latest.belt_hz} if latest else {}
    scratch = OvenSettingsVersion(settings=oven_settings, **(values or {'profile_version': current_target}))
    form = SettingsVersionForm(request.POST or None, instance=scratch)
    if request.method == 'POST':
        if form.is_valid():
            new_values = {f: getattr(form.instance, f) for f in ('profile_version', 'zone_svs', 'belt_hz')}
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
            'settings__profile', 'settings__oven_type', 'profile_version', 'created_by_user', 'created_by_oven',
            'based_on__settings'),
        settings_id=settings_id, version=version)
    return render(request, 'reflow/settings_version_detail.html', {
        'version': version, 'oven_settings': version.settings, 'back': _settings_url(version.settings),
        'current': version.settings.current_version})
