# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""API for a reflow oven running OpenTorch (register#170; plan: REFLOW_PLAN.md, "API").

An oven calls these with its own key and sees only its own data: itself, and the settings for its
type of oven. A staff user's key can call them too, for any oven or type. A DRAFT is never
returned: it can still change, and an oven must only run settings that can't."""
from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404

from api.auth import AuthByUserOrOvenApiKey
from api.routes import router
from device.schemas import Message
from .models import Oven, OvenSettingsVersion
from .schemas import OvenSchema, SettingsVersionSchema

NO_ACCESS = {'message': 'API key does not have access to reflow ovens'}


def _has_access(request):
    return isinstance(request.auth, Oven) or request.auth.is_staff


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
    if isinstance(request.auth, Oven):
        return request.auth
    if oven_id is None:
        return 400, {'message': 'Give oven_id, or use the API key of an oven'}
    return get_object_or_404(Oven.objects.select_related('oven_type'), pk=oven_id)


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
