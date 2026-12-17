# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""API for a reflow oven running OpenTorch (register#170, register#171; plan: REFLOW_PLAN.md, "API").

An oven calls these with its own key and sees only its own data: itself, and the settings for its
type of oven. A staff user's key can call them too, for any oven or type. A DRAFT is never
returned: it can still change, and an oven must only run settings that can't.

Every upload is safe to repeat: an oven that got no answer sends the same thing again, and gets
`200` with what the first upload made (`201` the first time)."""
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max, OuterRef, Subquery
from django.shortcuts import get_object_or_404
from ninja import File, UploadedFile

from api.auth import AuthByUserOrOvenApiKey
from api.routes import router
from device.schemas import Message
from .models import (
    Oven, OvenSettings, OvenSettingsVersion, ProbePass, ReflowProfileVersion, ReflowRun,
)
from .schemas import (
    OvenSchema, PassSchema, PassUploadSchema, RunSchema, RunUploadSchema, SettingsUploadSchema,
    SettingsVersionSchema,
)

NO_ACCESS = {'message': 'API key does not have access to reflow ovens'}
NO_OVEN = {'message': 'Give oven_id, or use the API key of an oven'}
LOG_HEADER = b'time,elapsed_s,state,device,'    # OpenTorch, oven/runlog.py
LOG_MAX_BYTES = 50 * 1024 * 1024                 # a real 33-minute run is 0.5 MB


def _has_access(request):
    return isinstance(request.auth, Oven) or request.auth.is_staff


def _calling_oven(request, oven_id):
    """The oven of this request: the key's own, or for a staff user's key the one that it names.
    None if it names none."""
    if isinstance(request.auth, Oven):
        return request.auth
    if oven_id is None:
        return None
    return get_object_or_404(Oven.objects.select_related('oven_type'), pk=oven_id)


def _message(error):
    """A ValidationError as one line, with the field names."""
    if hasattr(error, 'error_dict'):
        return ' '.join(f'{field}: {" ".join(texts)}' if field != '__all__' else ' '.join(texts)
                        for field, texts in error.message_dict.items())
    return ' '.join(error.messages)


def _visible_versions(request):
    """The settings versions this key may know about, drafts included."""
    versions = OvenSettingsVersion.objects.select_related(
        'settings', 'profile_version__profile', 'created_by_user', 'created_by_oven',
    ).prefetch_related('profile_version__points')
    if isinstance(request.auth, Oven):
        versions = versions.filter(settings__oven_type=request.auth.oven_type_id)
    return versions


@router.get('reflow/oven/', auth=AuthByUserOrOvenApiKey(),
            response={200: OvenSchema, 400: Message, 403: Message})
def get_reflow_oven(request, oven_id: int = None):
    """The calling oven. A staff user's key is not an oven's, so it has to give `oven_id`."""
    if not _has_access(request):
        return 403, NO_ACCESS
    return _calling_oven(request, oven_id) or (400, NO_OVEN)


@router.get('reflow/settings/', auth=AuthByUserOrOvenApiKey(),
            response={200: list[SettingsVersionSchema], 403: Message})
def list_reflow_settings(request, oven_type_id: int = None):
    """The latest SAVED version of each named set. `oven_type_id` narrows the list for a staff
    user's key; an oven only ever gets its own type."""
    if not _has_access(request):
        return 403, NO_ACCESS
    latest = OvenSettingsVersion.objects.filter(
        settings=OuterRef('settings'), status=OvenSettingsVersion.SAVED).order_by('-version')
    versions = _visible_versions(request).filter(pk=Subquery(latest.values('pk')[:1]))
    if oven_type_id is not None:
        versions = versions.filter(settings__oven_type=oven_type_id)
    return versions.order_by('settings__profile__name', 'settings__name', 'pk')


@router.get('reflow/settings/{version_id}/', auth=AuthByUserOrOvenApiKey(),
            response={200: SettingsVersionSchema, 403: Message})
def get_reflow_settings(request, version_id: int):
    """One SAVED version, also if it is not the latest."""
    if not _has_access(request):
        return 403, NO_ACCESS
    version = get_object_or_404(_visible_versions(request), pk=version_id)
    if version.is_draft():
        return 403, {'message': 'These settings are still a draft and are not available'}
    return version


# --- uploads

class Conflict(Exception):
    """The upload does not fit what Register has now (409)."""


def _save_settings(oven, data):
    """(version, created) for an uploaded settings version."""
    if (data.settings_id is None) == (data.name is None):
        raise ValidationError('Give either settings_id or the name of a new set.')
    target = ReflowProfileVersion.objects.filter(pk=data.profile_version_id).first()
    if target is None:
        raise ValidationError({'profile_version': 'There is no such profile version.'})

    # The lock makes the checks below and the new version number one step.
    sets = OvenSettings.objects.select_for_update().filter(oven_type=oven.oven_type_id)
    if data.settings_id is not None:
        parent = get_object_or_404(sets, pk=data.settings_id)
    else:
        parent = sets.filter(profile=target.profile_id, name=data.name.strip()).first()

    if parent is not None:
        repeat = parent.versions.filter(
            source=OvenSettingsVersion.OVEN, created_by_oven=oven, based_on=data.based_on_id,
            profile_version=target, notes=data.notes, operator_email=data.operator_email)
        if data.name is not None:
            repeat = repeat.filter(version=1)
        for version in repeat:
            if (version.zone_svs, version.belt_hz) == (data.zone_svs, data.belt_hz):
                return version, False

    based_on = OvenSettingsVersion.objects.filter(
        pk=data.based_on_id, settings__oven_type=oven.oven_type_id, status=OvenSettingsVersion.SAVED).first()
    number = 1
    if data.name is not None:
        if parent is not None:
            raise Conflict('This profile already has oven settings with this name.')
        if based_on is None and data.based_on_id is not None:
            raise ValidationError({'based_on': 'There is no such saved version for this type of oven.'})
        parent = OvenSettings(profile=target.profile, oven_type=oven.oven_type, name=data.name.strip())
        parent.full_clean()
        parent.save()
    else:
        latest = parent.latest_version
        if latest is not None and latest.is_draft():
            raise Conflict('These settings have a draft in Register.')
        if based_on != latest:
            raise Conflict('based_on is not the latest saved version of these settings.')
        if latest is not None:
            number = latest.version + 1

    version = OvenSettingsVersion(
        settings=parent, version=number, status=OvenSettingsVersion.SAVED, source=OvenSettingsVersion.OVEN,
        profile_version=target, zone_svs=data.zone_svs, belt_hz=data.belt_hz, notes=data.notes,
        based_on=based_on, created_by_oven=oven, operator_email=data.operator_email)
    version.full_clean()
    version.save()
    return version, True


@router.post('reflow/settings/', auth=AuthByUserOrOvenApiKey(), response={
    200: SettingsVersionSchema, 201: SettingsVersionSchema, 400: Message, 403: Message, 409: Message})
def add_reflow_settings(request, data: SettingsUploadSchema, oven_id: int = None):
    """A settings version saved on the oven. It is SAVED at once. Nothing is merged or
    overwritten: on `409`, the oven uploads it again as a new set."""
    if not _has_access(request):
        return 403, NO_ACCESS
    oven = _calling_oven(request, oven_id)
    if oven is None:
        return 400, NO_OVEN
    try:
        with transaction.atomic():
            version, created = _save_settings(oven, data)
    except ValidationError as e:
        return 400, {'message': _message(e)}
    except Conflict as e:
        return 409, {'message': str(e)}
    except IntegrityError:      # another upload made the same name or number at the same moment
        return 409, {'message': 'These settings were changed at the same time. Try again.'}
    return 201 if created else 200, _visible_versions(request).get(pk=version.pk)


def _check_log(log_file):
    if log_file.size > LOG_MAX_BYTES:
        raise ValidationError({'log_file': f'The log is larger than {LOG_MAX_BYTES // 1024 ** 2} MB.'})
    if log_file.read(len(LOG_HEADER)) != LOG_HEADER:
        raise ValidationError({'log_file': 'This is not an OpenTorch run log.'})
    log_file.seek(0)


def _build_run(oven, data, log_file):
    """The unsaved ReflowRun of an upload, checked."""
    _check_log(log_file)
    snapshot = data.settings_snapshot
    for svs in (snapshot.zone_svs, *(r.zone_svs for r in snapshot.revisions)):
        if len(svs) != oven.oven_type.zone_count:
            raise ValidationError({'settings_snapshot': f'Give {oven.oven_type.zone_count} zone setpoints.'})

    # A version that staff deleted in the meantime is no reason to refuse the run: the snapshot
    # says what ran. One that exists but could not have run on this oven is a mistake.
    settings_version = OvenSettingsVersion.objects.select_related('settings', 'profile_version').filter(
        pk=data.settings_version_id).first()
    if settings_version is not None and (
            settings_version.is_draft() or settings_version.settings.oven_type_id != oven.oven_type_id):
        raise ValidationError({'settings_version': 'This is not a saved version for this type of oven.'})
    if settings_version is not None:
        profile_version = settings_version.profile_version
    else:
        profile_version = ReflowProfileVersion.objects.filter(pk=data.profile_version_id).first()
        if profile_version is not None and profile_version.is_draft():
            raise ValidationError({'profile_version': 'This is not a saved version.'})

    operator = None
    if data.operator_email:
        operator = get_user_model().objects.filter(email__iexact=data.operator_email).first()
    run = ReflowRun(
        oven=oven, run_uuid=data.run_uuid, settings_version=settings_version, profile_version=profile_version,
        settings_snapshot=snapshot.dict(), operator=operator, operator_email=data.operator_email,
        started_from=data.started_from, heat_on_dt=data.heat_on_dt, ready_dt=data.ready_dt,
        heat_off_dt=data.heat_off_dt, end_reason=data.end_reason,
        fault_reason=data.fault_reason[:255],       # the log has all of it
        bus_misses=data.bus_misses, log_file=log_file)
    run.full_clean(validate_constraints=False)      # a repeat is not an error
    return run


def _build_pass(data, order):
    probe_pass = ProbePass(order=order, **data.rounded())
    probe_pass.full_clean(exclude=['run'])
    return probe_pass


@router.post('reflow/runs/', auth=AuthByUserOrOvenApiKey(), response={
    200: RunSchema, 201: RunSchema, 400: Message, 403: Message})
def add_reflow_run(request, data: RunUploadSchema, log_file: File[UploadedFile], oven_id: int = None):
    """A run that has ended, with its CSV log and the probe passes saved so far. The request is
    multipart/form-data: `data` (JSON) and `log_file`."""
    if not _has_access(request):
        return 403, NO_ACCESS
    oven = _calling_oven(request, oven_id)
    if oven is None:
        return 400, NO_OVEN
    runs = ReflowRun.objects.filter(oven=oven, run_uuid=data.run_uuid)
    if run := runs.first():
        return 200, run
    try:
        run = _build_run(oven, data, log_file)
        passes = [_build_pass(p, order) for order, p in
                  enumerate(sorted(data.passes, key=lambda p: p.start_s), 1)]
    except ValidationError as e:
        return 400, {'message': _message(e)}
    try:
        with transaction.atomic():
            run.save()
            for probe_pass in passes:
                probe_pass.run = run
                probe_pass.save()
    except Exception as e:
        # The file is written before the row, and a rollback does not remove it.
        if run.log_file._committed:
            run.log_file.delete(save=False)
        if isinstance(e, IntegrityError) and (first := runs.first()):
            return 200, first       # the same run, uploaded twice at the same moment
        raise
    return 201, run


@router.post('reflow/runs/{run_uuid}/passes/', auth=AuthByUserOrOvenApiKey(), response={
    200: PassSchema, 201: PassSchema, 400: Message, 403: Message})
def add_reflow_pass(request, run_uuid: UUID, data: PassUploadSchema, oven_id: int = None):
    """A probe pass that the operator saved after its run was uploaded. A pass with the same
    start and end is the same pass."""
    if not _has_access(request):
        return 403, NO_ACCESS
    oven = _calling_oven(request, oven_id)
    if oven is None:
        return 400, NO_OVEN
    with transaction.atomic():
        run = get_object_or_404(ReflowRun.objects.select_for_update(), oven=oven, run_uuid=run_uuid)
        try:
            probe_pass = _build_pass(data, (run.passes.aggregate(n=Max('order'))['n'] or 0) + 1)
        except ValidationError as e:
            return 400, {'message': _message(e)}
        if same := run.passes.filter(start_s=probe_pass.start_s, end_s=probe_pass.end_s).first():
            return 200, same
        probe_pass.run = run
        probe_pass.save()
    return 201, probe_pass
