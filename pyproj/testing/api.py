# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""Test Suite Package API endpoints (issue #116), for staff User keys and Tester keys
(register#175). A TestSuite's own pk is already a
definitive identifier for one specific version of a design's Test Suite - see TestSuite in
models.py - it just wasn't exposed anywhere outside the admin until now. These two endpoints
expose it: one to list available Test Suite Packages (optionally scoped to a design), and one to
download a specific package's ZIP archive by that pk, reusing the same
build_test_suite_package_response() the "Download" link on the Design detail page's Test Suite
tab already uses.

Policy (added after issue #116's initial implementation): a Testomatic tester must never see or
fetch a Test Suite Package that's still a DRAFT - only a SAVED (finalised) version is fit for a
tester to run, since a draft can still change underneath it mid-edit. Both endpoints enforce this
by excluding/refusing DRAFT suites; the UI's own Design detail page is unaffected; it still shows
and downloads the draft being edited, same as before - this restriction is API-only."""
from django.shortcuts import get_object_or_404

from api.auth import AuthByUserOrTesterApiKey
from api.routes import router
from .models import Tester, TestModule, TestSuite
from .schemas import TestModuleSchema, TestSuiteSchema
from .views import build_test_suite_package_response
from device.schemas import Message


def _is_staff_or_tester(auth):
    """A staff user's key or a Tester's own key. A Tester key is not scoped: a Tester has no org,
    may test any client's boards, and may be fitted with any Test Module."""
    return isinstance(auth, Tester) or auth.is_staff


@router.get('test-suites/', auth=AuthByUserOrTesterApiKey(),
            response={200: list[TestSuiteSchema], 403: Message})
def list_test_suites(request, design_id: int = None):
    if not _is_staff_or_tester(request.auth):
        return 403, {'message': 'API key does not have access to Test Suite Packages'}

    suites = TestSuite.objects.exclude(status=TestSuite.DRAFT)
    if design_id is not None:
        suites = suites.filter(design_id=design_id)

    return suites


@router.get('test-suites/{suite_id}/download/', auth=AuthByUserOrTesterApiKey(), response={403: Message})
def download_test_suite(request, suite_id: int):
    if not _is_staff_or_tester(request.auth):
        return 403, {'message': 'API key does not have access to Test Suite Packages'}

    suite = get_object_or_404(TestSuite, pk=suite_id)
    if suite.status == TestSuite.DRAFT:
        return 403, {'message': 'Test Suite Package is still a draft and is not available for download'}

    return build_test_suite_package_response(suite)


def _test_module_payload(module):
    """The TestModuleSchema shape for one Test Module (register#174). Only positions with a VDD
    are listed; a missing position is "not set", and the tester uses its driver's safe default
    (3.3V).

    The IOMOD types are a separate list, not a key in `iomods`: a slot can have a type and no
    VDD, and a tester with older software would store its missing VDD as a real value."""
    module_type = module.module_type
    return {
        'id': module.pk,
        'notes': module.notes or '',
        'module_type': {
            'id': module_type.pk,
            'name': module_type.name,
            'version': module_type.version,
            'iomods': [
                {'position': iomod.position, 'vdd': float(iomod.vdd)}
                for iomod in module_type.iomods.all()
                if iomod.vdd is not None
            ],
            'iomod_types': [
                {'position': iomod.position, 'type': iomod.iomod_type}
                for iomod in module_type.iomods.all()
                if iomod.iomod_type
            ],
        },
    }


_TEST_MODULE_FORBIDDEN = {'message': 'API key does not have access to Test Modules'}


@router.get('test-modules/', auth=AuthByUserOrTesterApiKey(),
            response={200: list[TestModuleSchema], 403: Message})
def list_test_modules(request):
    """Every physical Test Module, with the IOMOD VDD values of its type (testomatic-ui#22). A
    tester shows this list so that the operator can select the fitted Test Module."""
    if not _is_staff_or_tester(request.auth):
        return 403, _TEST_MODULE_FORBIDDEN

    modules = TestModule.objects.select_related('module_type').prefetch_related('module_type__iomods').order_by('pk')
    return [_test_module_payload(module) for module in modules]


@router.get('test-modules/{module_id}/', auth=AuthByUserOrTesterApiKey(),
            response={200: TestModuleSchema, 403: Message})
def get_test_module(request, module_id: int):
    """One physical Test Module and the IOMOD VDD values of its type (register#174), so a tester
    can set each IOMOD's VDD before a run (testomatic-runner#5)."""
    if not _is_staff_or_tester(request.auth):
        return 403, _TEST_MODULE_FORBIDDEN

    module = get_object_or_404(TestModule.objects.select_related('module_type'), pk=module_id)
    return _test_module_payload(module)
