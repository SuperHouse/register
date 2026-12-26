# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import io
import json
import os
import zipfile

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.files.base import ContentFile
from django.db.models import ProtectedError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from device.models import Design
from .forms import (
    CompatibleDesignAddForm, CopyTestStepsFromForm, ManualCheckForm, TesterForm, TestModuleForm,
    TestModuleTypeForm, TestModuleTypeIOMODForm, TestStepAssetAddForm, TestStepDiagnosticImageAddForm, TestStepForm, TestStepTypeAddForm,
    TestSuiteSaveNewVersionForm,
)
from .models import (
    ManualCheck, Tester, TestModule, TestModuleType, TestModuleTypeIOMOD, TestStep, TestStepAsset,
    TestStepDiagnosticImage, TestSuite,
)


@staff_member_required
def tester_list(request):
    # The two inline-add forms share this page, so each gets a prefix to
    # keep its field names and HTML ids distinct.
    ctx = {
        'testers': Tester.objects.all(),
        'modules': TestModule.objects.select_related('module_type'),
        'tester_form': TesterForm(prefix='tester'),
        'module_form': TestModuleForm(prefix='module'),
    }
    return render(request, 'testing/tester_list.html', ctx)


@staff_member_required
def test_module_type_list(request):
    # Test module types are the abstract definitions, managed in Settings
    # (distinct from the concrete Testers/Test Modules in the Testers section).
    ctx = {
        'module_types': TestModuleType.objects.prefetch_related('compatible_designs', 'modules', 'iomods'),
        'module_type_form': TestModuleTypeForm(prefix='module_type'),
    }
    return render(request, 'testing/test_module_type_list.html', ctx)


@staff_member_required
def tester_add(request):
    if request.method == 'POST':
        form = TesterForm(request.POST, prefix='tester')
        if form.is_valid():
            form.save()
            messages.success(request, 'Tester added.')
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    return redirect('testing:tester_list')


@staff_member_required
def tester_edit(request, tester_id):
    tester = get_object_or_404(Tester, pk=tester_id)

    if request.method == 'POST':
        form = TesterForm(request.POST, instance=tester)
        if form.is_valid():
            form.save()
            messages.success(request, 'Tester updated.')
            return redirect('testing:tester_list')
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    else:
        form = TesterForm(instance=tester)

    ctx = {'form': form, 'tester': tester}
    return render(request, 'testing/tester_edit.html', ctx)


@staff_member_required
@require_POST
def tester_regenerate_key(request, tester_id):
    """Regenerate a tester's API key."""
    tester = get_object_or_404(Tester, pk=tester_id)
    tester.regenerate_api_key()
    messages.success(request, "Tester's API key has been regenerated.")

    return redirect('testing:tester_edit', tester_id=tester.pk)


@staff_member_required
def tester_delete(request, tester_id):
    tester = get_object_or_404(Tester, pk=tester_id)

    if request.method == 'POST':
        tester.delete()
        messages.success(request, 'Tester deleted.')
        return redirect('testing:tester_list')

    ctx = {'tester': tester}
    return render(request, 'testing/tester_delete.html', ctx)


@staff_member_required
def test_module_add(request):
    if request.method == 'POST':
        form = TestModuleForm(request.POST, prefix='module')
        if form.is_valid():
            form.save()
            messages.success(request, 'Test module added.')
        else:
            messages.warning(request, 'Please select a test module type to add.')
    return redirect('testing:tester_list')


@staff_member_required
def test_module_edit(request, module_id):
    module = get_object_or_404(TestModule, pk=module_id)

    if request.method == 'POST':
        form = TestModuleForm(request.POST, instance=module)
        if form.is_valid():
            form.save()
            messages.success(request, 'Test module updated.')
            return redirect('testing:tester_list')
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    else:
        form = TestModuleForm(instance=module)

    ctx = {'form': form, 'module': module}
    return render(request, 'testing/test_module_edit.html', ctx)


@staff_member_required
def test_module_delete(request, module_id):
    module = get_object_or_404(TestModule, pk=module_id)

    if request.method == 'POST':
        module.delete()
        messages.success(request, 'Test module deleted.')
        return redirect('testing:tester_list')

    ctx = {'module': module}
    return render(request, 'testing/test_module_delete.html', ctx)


@staff_member_required
def test_module_type_add(request):
    if request.method == 'POST':
        form = TestModuleTypeForm(request.POST, prefix='module_type')
        if form.is_valid():
            module_type = form.save()
            messages.success(request, 'Test module type added.')
            return redirect('testing:test_module_type_edit', module_type_id=module_type.pk)
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    return redirect('testing:test_module_type_list')


@staff_member_required
def test_module_type_edit(request, module_type_id):
    module_type = get_object_or_404(TestModuleType, pk=module_type_id)

    if request.method == 'POST':
        form = TestModuleTypeForm(request.POST, instance=module_type)
        if form.is_valid():
            form.save()
            messages.success(request, 'Test module type updated.')
            return redirect('testing:test_module_type_edit', module_type_id=module_type.pk)
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    else:
        form = TestModuleTypeForm(instance=module_type)

    ctx = {
        'form': form,
        'module_type': module_type,
        'compatible_designs': module_type.compatible_designs.select_related('client').order_by(
            'client__company_name', 'sku', 'name', 'hw_version'
        ),
        'design_form': CompatibleDesignAddForm(module_type=module_type),
        'modules': module_type.modules.all(),
        'iomod_form': TestModuleTypeIOMODForm(module_type=module_type),
    }
    return render(request, 'testing/test_module_type_edit.html', ctx)


@staff_member_required
@require_POST
def test_module_type_iomod_save(request, module_type_id):
    """Saves the VDD of each IOMOD position (register#174). A position set to "Not set" has
    its row deleted, since VDD is the only thing a TestModuleTypeIOMOD holds so far."""
    module_type = get_object_or_404(TestModuleType, pk=module_type_id)
    form = TestModuleTypeIOMODForm(request.POST, module_type=module_type)

    if form.is_valid():
        for position, vdd in form.cleaned_vdd().items():
            if vdd is None:
                module_type.iomods.filter(position=position).delete()
            else:
                TestModuleTypeIOMOD.objects.update_or_create(
                    module_type=module_type, position=position, defaults={'vdd': vdd},
                )
        messages.success(request, 'IOMOD VDD values updated.')
    else:
        messages.warning(request, 'Some IOMOD VDD values were not valid. Nothing was changed.')

    return redirect('testing:test_module_type_edit', module_type_id=module_type.pk)


@staff_member_required
def test_module_type_delete(request, module_type_id):
    module_type = get_object_or_404(TestModuleType, pk=module_type_id)

    if request.method == 'POST':
        try:
            module_type.delete()
            messages.success(request, 'Test module type deleted.')
        except ProtectedError:
            messages.warning(request, 'This test module type cannot be deleted because one or more physical test modules are of this type.')
        return redirect('testing:test_module_type_list')

    ctx = {'module_type': module_type}
    return render(request, 'testing/test_module_type_delete.html', ctx)


@staff_member_required
def test_module_type_design_add(request, module_type_id):
    module_type = get_object_or_404(TestModuleType, pk=module_type_id)

    if request.method == 'POST':
        form = CompatibleDesignAddForm(request.POST, module_type=module_type)
        if form.is_valid():
            module_type.compatible_designs.add(form.cleaned_data['design'])
            messages.success(request, 'Compatible design added.')
        else:
            messages.warning(request, 'Please select a design to add.')

    return redirect('testing:test_module_type_edit', module_type_id=module_type.pk)


@staff_member_required
def test_module_type_design_remove(request, module_type_id, design_id):
    module_type = get_object_or_404(TestModuleType, pk=module_type_id)
    design = get_object_or_404(Design, pk=design_id)

    if request.method == 'POST':
        module_type.compatible_designs.remove(design)
        messages.success(request, 'Compatible design removed.')

    return redirect('testing:test_module_type_edit', module_type_id=module_type.pk)


def _copy_step_asset(asset, new_step):
    """Duplicates one TestStepAsset's file bytes onto `new_step` (issue #121 follow-up) - used
    when forking a draft and when copying steps from another design's Test Suite. Always makes
    an independent physical copy (via ContentFile) rather than pointing the new row at the same
    storage path, so replacing/deleting one copy can never affect the other - same reasoning
    `_fork_draft` already applies to TestStep/ManualCheck (full row copies, not shared rows)."""
    new_asset = TestStepAsset(step=new_step, address=asset.address, order=asset.order)
    new_asset.file.save(asset.filename, ContentFile(asset.file.read()), save=True)
    return new_asset


def _copy_step_diagnostic_image(image, new_step):
    """Duplicates one TestStepDiagnosticImage's file bytes onto `new_step` (register#127) - same
    "always make an independent physical copy" reasoning as `_copy_step_asset` above, so editing
    a copy's image can never affect the original."""
    new_image = TestStepDiagnosticImage(step=new_step, caption=image.caption, order=image.order)
    new_image.image.save(image.filename, ContentFile(image.image.read()), save=True)
    return new_image


def _fork_draft(design, saved_suite):
    """Creates a new draft version for `design`, copying `saved_suite`'s steps (and each step's
    attached TestStepAsset files, issue #121 follow-up, and TestStepDiagnosticImage files,
    register#127) and manual checks (both lists are versioned together - issue #112;
    `saved_suite` is None for a design with no Test Suite at all yet). Returns (draft,
    step_pk_map, manual_check_pk_map, asset_pk_map, diagnostic_image_pk_map) so a caller holding
    pks from *before* the fork (e.g. a reorder payload built from the page as it was rendered,
    before this request forked it) can translate them to their counterparts in the new draft -
    see `_ensure_editable_step`/`_ensure_editable_manual_check`/`_ensure_editable_asset`/
    `_ensure_editable_diagnostic_image` and the `*_reorder` views."""
    draft = TestSuite.objects.create(
        design=design, version=(saved_suite.version + 1 if saved_suite else 1), status=TestSuite.DRAFT,
    )
    step_pk_map = {}
    manual_check_pk_map = {}
    asset_pk_map = {}
    diagnostic_image_pk_map = {}
    if saved_suite is not None:
        for step in saved_suite.steps.all():
            new_step = TestStep.objects.create(
                suite=draft, order=step.order, step_type=step.step_type,
                name=step.name, abort_on_fail=step.abort_on_fail,
                include_on_docket=step.include_on_docket, config=step.config,
                diagnostic_note=step.diagnostic_note,
            )
            step_pk_map[step.pk] = new_step
            for asset in step.assets.all():
                asset_pk_map[asset.pk] = _copy_step_asset(asset, new_step)
            for image in step.diagnostic_images.all():
                diagnostic_image_pk_map[image.pk] = _copy_step_diagnostic_image(image, new_step)
        for check in saved_suite.manual_checks.all():
            new_check = ManualCheck.objects.create(suite=draft, order=check.order, text=check.text)
            manual_check_pk_map[check.pk] = new_check
    return draft, step_pk_map, manual_check_pk_map, asset_pk_map, diagnostic_image_pk_map


def _get_or_create_draft_suite(design):
    """Every Design has at most one *draft* Test Suite at a time - the one steps/manual checks
    are actually added to/edited on (issue #110). If the highest version is already a draft,
    it's reused directly; otherwise (it's SAVED, or there's no Test Suite yet) a new draft is
    forked from it, so an already-saved version's content is never mutated in place."""
    current = design.test_suites.first()  # TestSuite.Meta.ordering = ['design', '-version']
    if current is not None and current.status == TestSuite.DRAFT:
        return current
    draft, _step_pk_map, _manual_check_pk_map, _asset_pk_map, _diagnostic_image_pk_map = _fork_draft(design, current)
    return draft


def _is_current_suite(suite):
    """Whether `suite` is the single highest-version row for its design - i.e. whether it's
    reachable/actionable from the Design detail page at all (as the draft being edited, or as
    the current saved version about to be forked into a draft on the next edit), as opposed to
    a fully superseded historical version, which is permanently locked."""
    return suite.design.test_suites.first().pk == suite.pk


def _ensure_editable_step(step):
    """`step` must already have passed `_is_current_suite(step.suite)`. If its suite is still
    just SAVED (nothing's changed since the last save), forks a new draft from it and returns
    this step's counterpart there instead, so the SAVED row itself is never mutated (issue
    #110) - the caller should apply its edit/delete to the returned step, not `step`."""
    if step.suite.status == TestSuite.DRAFT:
        return step
    _draft, step_pk_map, _manual_check_pk_map, _asset_pk_map, _diagnostic_image_pk_map = _fork_draft(step.suite.design, step.suite)
    return step_pk_map[step.pk]


def _ensure_editable_manual_check(check):
    """Mirrors `_ensure_editable_step` for ManualCheck (issue #112) - see its docstring."""
    if check.suite.status == TestSuite.DRAFT:
        return check
    _draft, _step_pk_map, manual_check_pk_map, _asset_pk_map, _diagnostic_image_pk_map = _fork_draft(check.suite.design, check.suite)
    return manual_check_pk_map[check.pk]


def _ensure_editable_asset(asset):
    """Mirrors `_ensure_editable_step` for TestStepAsset (issue #121 follow-up) - see its
    docstring."""
    if asset.step.suite.status == TestSuite.DRAFT:
        return asset
    _draft, _step_pk_map, _manual_check_pk_map, asset_pk_map, _diagnostic_image_pk_map = _fork_draft(asset.step.suite.design, asset.step.suite)
    return asset_pk_map[asset.pk]


def _ensure_editable_diagnostic_image(image):
    """Mirrors `_ensure_editable_step` for TestStepDiagnosticImage (register#127) - see its
    docstring."""
    if image.step.suite.status == TestSuite.DRAFT:
        return image
    _draft, _step_pk_map, _manual_check_pk_map, _asset_pk_map, diagnostic_image_pk_map = _fork_draft(image.step.suite.design, image.step.suite)
    return diagnostic_image_pk_map[image.pk]


def _sync_upload_firmware_config(step):
    """Rebuilds config['firmware_file']/config['images'] for a firmware-upload step from its
    actual TestStepAsset rows (issue #121 follow-up) - these are no longer typed text via
    TestStepForm, they're derived from whatever's actually attached, so this is the only place
    that writes them. Called after any TestStepAsset add/delete. Does not bump
    CONFIG_SCHEMA_VERSION - the shape of config hasn't changed, only how these two keys get
    written into it."""
    config = dict(step.config)
    if step.step_type == TestStep.UPLOAD_FIRMWARE_ESPTOOL:
        images = [{'address': a.address, 'file': a.filename} for a in step.assets.order_by('order')]
        if images:
            config['images'] = images
        else:
            config.pop('images', None)
    elif step.step_type in (
        TestStep.UPLOAD_FIRMWARE_AVRDUDE, TestStep.UPLOAD_FIRMWARE_OPENOCD, TestStep.UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER,
    ):
        asset = step.assets.first()
        if asset:
            config['firmware_file'] = asset.filename
        else:
            config.pop('firmware_file', None)
    config['schema_version'] = TestStep.CONFIG_SCHEMA_VERSION
    step.config = config
    step.save(update_fields=['config'])


@staff_member_required
def test_suite_copy_steps_from(request, design_id):
    """Appends another Design's current (latest saved) Test Suite's steps and manual checks
    (issue #112) onto this Design's draft, at the end of each respective list. Copies from the
    source's last SAVED version specifically, not any in-progress draft it might have, so an
    unfinished edit on the source can't leak in via a copy."""
    design = get_object_or_404(Design, pk=design_id)

    if request.method == 'POST':
        form = CopyTestStepsFromForm(request.POST, exclude_design=design)
        if form.is_valid():
            source_design = form.cleaned_data['source_design']
            source_suite = source_design.test_suites.filter(status=TestSuite.SAVED).first()
            source_steps = list(source_suite.steps.all()) if source_suite else []
            source_checks = list(source_suite.manual_checks.all()) if source_suite else []

            if not source_steps and not source_checks:
                messages.warning(request, f'{source_design} has no saved test steps or manual checks to copy.')
            else:
                suite = _get_or_create_draft_suite(design)
                skipped_assets = 0
                if source_steps:
                    last_step = suite.steps.order_by('-order').first()
                    next_order = (last_step.order + 1) if last_step else 1
                    for offset, step in enumerate(source_steps):
                        new_step = TestStep.objects.create(
                            suite=suite,
                            order=next_order + offset,
                            step_type=step.step_type,
                            name=step.name,
                            abort_on_fail=step.abort_on_fail,
                            include_on_docket=step.include_on_docket,
                            config=step.config,
                            diagnostic_note=step.diagnostic_note,
                        )
                        # Copy this step's attached binaries too (issue #121 follow-up) - own
                        # file-byte duplication, same as _fork_draft. A filename already used
                        # by a *different* step already on the destination draft would clash
                        # when the suite's files are bundled flat into one Test Suite Package
                        # folder, so skip just that one asset rather than silently colliding -
                        # config is then resynced to reflect what actually got attached.
                        any_skipped = False
                        for asset in step.assets.all():
                            clash = TestStepAsset.objects.filter(
                                step__suite=suite, file__endswith=f'/{asset.filename}',
                            ).exclude(step=new_step).exists()
                            if clash:
                                any_skipped = True
                                skipped_assets += 1
                                continue
                            _copy_step_asset(asset, new_step)
                        if any_skipped:
                            _sync_upload_firmware_config(new_step)
                        # Diagnostic images (register#127) live under a per-step folder in the
                        # package, not a flat namespace, so there's no clash to check for here -
                        # unlike the asset copy above, every image is always copied.
                        for image in step.diagnostic_images.all():
                            _copy_step_diagnostic_image(image, new_step)
                if source_checks:
                    last_check = suite.manual_checks.order_by('-order').first()
                    next_order = (last_check.order + 1) if last_check else 1
                    for offset, check in enumerate(source_checks):
                        ManualCheck.objects.create(suite=suite, order=next_order + offset, text=check.text)
                message = f'Copied {len(source_steps)} step(s) and {len(source_checks)} manual check(s) from {source_design}.'
                if skipped_assets:
                    message += (
                        f' {skipped_assets} attached file(s) were not copied because a file with the same '
                        f'name is already attached to a different step in this Test Suite.'
                    )
                messages.success(request, message)
        else:
            messages.warning(request, 'Please select a design to copy from.')

    return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')


@staff_member_required
def test_suite_save_new_version(request, design_id):
    """Marks the design's current draft SAVED (immutable) in place (issue #110) - see
    TestSuite's docstring. No new row is created here; the next edit made after this will
    lazily fork one from it via `_get_or_create_draft_suite`/`_ensure_editable_step`."""
    design = get_object_or_404(Design, pk=design_id)
    draft = design.test_suites.first()

    if draft is None or draft.status != TestSuite.DRAFT:
        messages.info(request, 'There are no unsaved changes to save.')
        return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')

    if request.method == 'POST':
        form = TestSuiteSaveNewVersionForm(request.POST)
        if form.is_valid():
            draft.notes = form.cleaned_data['notes']
            draft.status = TestSuite.SAVED
            draft.save(update_fields=['notes', 'status'])
            messages.success(request, f'Version {draft.version} saved.')
            return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    else:
        form = TestSuiteSaveNewVersionForm()

    return render(request, 'testing/test_suite_save_new_version.html', {'design': design, 'suite': draft, 'form': form})


@staff_member_required
def test_suite_discard_draft(request, design_id):
    """Deletes the design's current draft outright, discarding whatever's changed since the
    last saved version (issue #110's "operator could choose to discard the draft, or save it
    as a new version")."""
    design = get_object_or_404(Design, pk=design_id)
    draft = design.test_suites.first()

    if draft is None or draft.status != TestSuite.DRAFT:
        messages.info(request, 'There is no draft to discard.')
        return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')

    if request.method == 'POST':
        version = draft.version
        draft.delete()
        messages.success(request, f'Draft version {version} discarded.')
        return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')

    return render(request, 'testing/test_suite_discard_draft.html', {'design': design, 'suite': draft})


@staff_member_required
def test_suite_version_list(request, design_id):
    design = get_object_or_404(Design, pk=design_id)
    suites = design.test_suites.prefetch_related('steps', 'manual_checks')
    highest = suites.first()  # the draft if one exists, else the current saved version
    current = suites.filter(status=TestSuite.SAVED).first()  # may be None - never saved yet

    return render(request, 'testing/test_suite_version_list.html', {
        'design': design, 'suites': suites, 'highest': highest, 'current': current,
    })


@staff_member_required
def test_suite_version_detail(request, design_id, version):
    design = get_object_or_404(Design, pk=design_id)
    suite = get_object_or_404(design.test_suites, version=version)
    highest = design.test_suites.first()
    latest_saved = design.test_suites.filter(status=TestSuite.SAVED).first()

    return render(request, 'testing/test_suite_version_detail.html', {
        'design': design,
        'suite': suite,
        'steps': suite.steps.all(),
        'manual_checks': suite.manual_checks.all(),
        # Whether this suite is the design's single actionable "edit slot" right now (the
        # draft, or - if there's no draft - the latest saved version) - distinct from whether
        # it's the *latest saved* version, since those can diverge once a newer draft exists
        # on top of an already-saved suite (issue #110): that suite is still "Current" for
        # anyone fetching a version, but is no longer where further edits land.
        'is_highest': highest is not None and highest.pk == suite.pk,
        'is_current_saved': latest_saved is not None and latest_saved.pk == suite.pk,
        'highest': highest,
    })


# Version of the *export envelope* itself (the overall JSON shape returned by
# _serialize_test_suite - top-level keys, nesting, field names) - distinct from
# TestStep.CONFIG_SCHEMA_VERSION, which versions the shape of one step's own `config` blob and
# is carried through unchanged inside each step's `config_schema_version` below. Bump this if
# the envelope shape itself changes (e.g. a top-level key is renamed or restructured); bumping
# TestStep.CONFIG_SCHEMA_VERSION instead is what's needed when a step type's config fields
# change.
TEST_SUITE_EXPORT_SCHEMA_VERSION = 1


def _diagnostic_image_package_path(step, image):
    """The path a TestStepDiagnosticImage is stored at inside a Test Suite Package (register#127)
    - a per-step `diagnostics/{step_id}/` folder, unlike TestStepAsset's flat firmware-file
    layout, since diagnostic images have no cross-step filename-clash check to keep a flat
    namespace safe (any step type can carry any number of them)."""
    return f'diagnostics/{step.pk}/{image.filename}'


def _serialize_diagnostic(step):
    """Builds a step's optional `diagnostic` key (register#127): a free-text note plus any
    attached images, resolved to their package-relative path (see
    `_diagnostic_image_package_path` above). Returns None when the step has neither a note nor
    any images, so `_serialize_test_suite` can omit the key entirely - same "absent means nothing
    to show" convention as every other optional field in this format."""
    note = step.diagnostic_note
    images = [_diagnostic_image_package_path(step, image) for image in step.diagnostic_images.all()]
    if not note and not images:
        return None
    return {'note': note, 'images': images}


def _serialize_test_step(step):
    """One entry in `_serialize_test_suite()`'s `test_steps` list - split out purely so the
    register#127 `diagnostic` key (optional, only added when there's something to show) can be
    merged in afterwards without a walrus/comprehension one-liner."""
    data = {
        'order': step.order,
        'step_type': step.step_type,
        'name': step.name,
        'abort_on_fail': step.abort_on_fail,
        # issue #123: whether this step is printed on the Test Docket when it passes - always
        # executed/recorded regardless, and a failing step is always printed regardless too
        # (see testomatic-ui's docket.py). No export_schema_version bump: purely additive, an
        # absent key is treated as `true` by consumers.
        'include_on_docket': step.include_on_docket,
        # Pulled out alongside config rather than left for a consumer to dig out of the nested
        # blob - step.config already carries this same value under its own 'schema_version' key
        # (stamped by TestStepForm.save(), see TestStep.CONFIG_SCHEMA_VERSION), so this is just
        # a more discoverable copy of it, not a separate value.
        'config_schema_version': step.config.get('schema_version'),
        'config': step.config,
    }
    # register#127: operator-facing note/images shown on a failure - omitted entirely (not just
    # null) when the step has neither, same convention as every other optional field here; no
    # export_schema_version bump, purely additive.
    diagnostic = _serialize_diagnostic(step)
    if diagnostic is not None:
        data['diagnostic'] = diagnostic
    return data


def _serialize_test_suite(suite):
    """Flat, external-consumer-friendly representation of a TestSuite (issue #114) - Test Steps
    and Manual Checks together, since they're versioned as one unit (see TestSuite's
    docstring). Intended to double as the shape a future Testomatic tester API endpoint
    returns (issue #101), so this is the single place that shape is defined."""
    return {
        'export_schema_version': TEST_SUITE_EXPORT_SCHEMA_VERSION,
        'design': {
            'id': suite.design.pk,
            'sku': suite.design.sku,
            'name': suite.design.name,
            'hw_version': suite.design.hw_version,
        },
        'test_suite': {
            'id': suite.pk,
            'version': suite.version,
            'status': suite.status,
            'notes': suite.notes,
            'created_dt': suite.created_dt.isoformat(),
        },
        'test_steps': [_serialize_test_step(step) for step in suite.steps.all()],
        'manual_checks': [
            {'order': check.order, 'text': check.text}
            for check in suite.manual_checks.all()
        ],
    }


def build_test_suite_package_response(suite):
    """Builds the Test Suite Package (issue #114) HttpResponse for one specific TestSuite: a ZIP
    archive containing one top-level folder (named the same as the archive, minus its extension)
    holding a single test-suite-definition.json file covering both Test Steps and Manual Checks.
    Wrapping everything in a same-named folder means extracting the archive - dragging it out of
    a Downloads folder, say - can never scatter its contents loose into whatever directory it
    lands in; it always stays self-contained. The package is the transport format an external
    consumer (e.g. a Testomatic tester, or the API endpoint in testing.api - issue #116) reads;
    test-suite-definition.json's own shape is what _serialize_test_suite() defines above. The
    archive also holds any files a step references by name (e.g. a firmware-upload step's
    firmware_file/images - issue #121 follow-up), stored flat in that same folder alongside the
    JSON - the cross-step filename clash check in test_step_asset_add is what keeps this flat
    namespace safe (two different steps in the same suite can never attach the same filename).
    Diagnostic images (register#127) are stored separately, under a per-step
    `diagnostics/{step_id}/` folder rather than flat, so they need no equivalent clash check -
    see `_diagnostic_image_package_path`.

    Shared by test_suite_download (the UI's "Download" link, which always resolves to whatever
    the design's Test Suite tab is currently showing) and testing.api's download endpoint (which
    addresses a specific suite - any version - directly by its own pk), so the archive's shape
    only exists in one place."""
    design = suite.design
    data = _serialize_test_suite(suite)
    package_name = f'{slugify(design.sku)}-hw{slugify(design.hw_version)}-test-suite-v{suite.version}'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f'{package_name}/test-suite-definition.json', json.dumps(data, indent=2))
        for step in suite.steps.all():
            for asset in step.assets.all():
                archive.writestr(f'{package_name}/{asset.filename}', asset.file.read())
            for image in step.diagnostic_images.all():
                archive.writestr(f'{package_name}/{_diagnostic_image_package_path(step, image)}', image.image.read())

    response = HttpResponse(buffer.getvalue(), content_type='application/zip')
    response['Content-Disposition'] = f'attachment; filename="{package_name}.zip"'
    return response


@staff_member_required
def test_suite_download(request, design_id):
    """Downloads the design's current Test Suite (the draft being edited, or the latest saved
    version if there's no draft - i.e. whatever the Test Suite tab is showing) as a Test Suite
    Package - see build_test_suite_package_response() above for the archive's shape."""
    design = get_object_or_404(Design, pk=design_id)
    suite = design.test_suites.first()  # TestSuite.Meta.ordering = ['design', '-version']

    if suite is None:
        messages.info(request, 'There is no Test Suite to download yet.')
        return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')

    return build_test_suite_package_response(suite)


@staff_member_required
def test_step_add(request, design_id):
    design = get_object_or_404(Design, pk=design_id)

    if request.method == 'POST':
        form = TestStepTypeAddForm(request.POST)
        if form.is_valid():
            step_type = form.cleaned_data['step_type']
            suite = _get_or_create_draft_suite(design)
            last_step = suite.steps.order_by('-order').first()
            next_order = (last_step.order + 1) if last_step else 1

            step = TestStep.objects.create(
                suite=suite,
                order=next_order,
                step_type=step_type,
                name=dict(TestStep.STEP_TYPE_CHOICES).get(step_type, step_type),
                # issue #123/#126: some step types add nothing useful to a printed Test Docket
                # (a rig action, or a bare "ok" with no measured value), so default those off -
                # see TestStep.DOCKET_DEFAULT_OFF_STEP_TYPES. Every other type defaults on,
                # same as the model field's own default.
                include_on_docket=(step_type not in TestStep.DOCKET_DEFAULT_OFF_STEP_TYPES),
                config={'schema_version': TestStep.CONFIG_SCHEMA_VERSION},
            )
            messages.success(request, 'Step added - fill in its configuration below.')
            return redirect('testing:test_step_edit', step_id=step.pk)
        else:
            messages.warning(request, 'Please select a step type to add.')

    return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')


@staff_member_required
def test_step_edit(request, step_id):
    step = get_object_or_404(TestStep.objects.select_related('suite__design'), pk=step_id)

    if not _is_current_suite(step.suite):
        messages.warning(request, 'This step belongs to a historical version and can no longer be edited.')
        return redirect('testing:test_suite_version_detail', design_id=step.suite.design_id, version=step.suite.version)

    if request.method == 'POST':
        form = TestStepForm(request.POST, instance=step)
        if form.is_valid():
            # Validate against the original step first (harmless even when it's about to be
            # superseded by a fork); only apply the change to whichever instance is actually
            # editable, so a rejected submission never forks a version for nothing.
            target = _ensure_editable_step(step)
            target.step_type = form.cleaned_data['step_type']
            target.name = form.cleaned_data['name']
            target.abort_on_fail = form.cleaned_data['abort_on_fail']
            target.include_on_docket = form.cleaned_data['include_on_docket']
            target.diagnostic_note = form.cleaned_data['diagnostic_note']
            config = dict(form.cleaned_data.get('config', {}))
            # firmware_file/images (issue #121 follow-up) are derived from TestStepAsset
            # uploads, not from this form - preserve whatever _sync_upload_firmware_config
            # last wrote, since form.cleaned_data['config'] never includes them and would
            # otherwise silently wipe them out on every other field edit.
            for key in ('firmware_file', 'images'):
                if key in target.config:
                    config[key] = target.config[key]
            config['schema_version'] = TestStep.CONFIG_SCHEMA_VERSION
            target.config = config
            target.save()
            messages.success(request, 'Step updated.')
            return redirect(reverse('design_detail', args=[target.suite.design_id]) + '#test-suite')
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    else:
        form = TestStepForm(instance=step)

    return render(request, 'testing/test_step_edit.html', {'form': form, 'step': step})


@staff_member_required
def test_step_delete(request, step_id):
    step = get_object_or_404(TestStep.objects.select_related('suite__design'), pk=step_id)

    if not _is_current_suite(step.suite):
        messages.warning(request, 'This step belongs to a historical version and can no longer be deleted.')
        return redirect('testing:test_suite_version_detail', design_id=step.suite.design_id, version=step.suite.version)

    design_id = step.suite.design_id

    if request.method == 'POST':
        target = _ensure_editable_step(step)
        target.delete()
        messages.success(request, 'Step removed.')
        return redirect(reverse('design_detail', args=[design_id]) + '#test-suite')

    return render(request, 'testing/test_step_delete.html', {'step': step})


@staff_member_required
def test_step_asset_add(request, step_id):
    """Attaches a binary file to a firmware-upload step (issue #121 follow-up) - either its one
    firmware file (avrdude/OpenOCD/STM32CubeProgrammer) or one more esptool.py image. Always
    redirects back to the step edit page, which is the only place this is linked from."""
    step = get_object_or_404(TestStep.objects.select_related('suite__design'), pk=step_id)

    if not _is_current_suite(step.suite):
        messages.warning(request, 'This step belongs to a historical version and can no longer be edited.')
        return redirect('testing:test_suite_version_detail', design_id=step.suite.design_id, version=step.suite.version)

    if request.method == 'POST':
        form = TestStepAssetAddForm(request.POST, request.FILES)
        if form.is_valid():
            target = _ensure_editable_step(step)
            uploaded = form.cleaned_data['file']
            address = form.cleaned_data['address']
            filename = os.path.basename(uploaded.name)

            # The Test Suite Package bundles every step's files flat into one folder - a
            # different step in the same suite already using this filename would silently
            # collide with this one on export, so refuse rather than let one overwrite the
            # other.
            clash = TestStepAsset.objects.filter(
                step__suite=target.suite, file__endswith=f'/{filename}',
            ).exclude(step=target).exists()
            if clash:
                messages.warning(request, f'"{filename}" is already attached to a different step in this Test Suite.')
                return redirect('testing:test_step_edit', step_id=target.pk)

            if target.step_type == TestStep.UPLOAD_FIRMWARE_ESPTOOL:
                if not address:
                    messages.warning(request, 'An address is required for each image.')
                    return redirect('testing:test_step_edit', step_id=target.pk)
                # Re-adding the same filename replaces that one image; other images are untouched.
                existing = next((a for a in target.assets.all() if a.filename == filename), None)
                if existing:
                    existing.file.delete(save=False)
                    existing.delete()
                last = target.assets.order_by('-order').first()
                TestStepAsset.objects.create(step=target, file=uploaded, address=address, order=(last.order + 1 if last else 1))
            else:
                # These 3 types only ever have one firmware file - any existing one is replaced,
                # regardless of its name, same "one per slot, replaced on re-upload" convention
                # device.views.design_asset_add uses for DesignAsset core types.
                for existing in target.assets.all():
                    existing.file.delete(save=False)
                    existing.delete()
                TestStepAsset.objects.create(step=target, file=uploaded)

            _sync_upload_firmware_config(target)
            messages.success(request, 'File attached.')
            return redirect('testing:test_step_edit', step_id=target.pk)
        else:
            messages.warning(request, 'Choose a file to attach.')

    return redirect('testing:test_step_edit', step_id=step.pk)


@staff_member_required
def test_step_asset_delete(request, asset_id):
    """Removes one attached binary file (issue #121 follow-up). POST-only, no confirm page - a
    single attached file is a smaller-blast-radius action than deleting a whole step or manual
    check (both of which do get confirm pages)."""
    asset = get_object_or_404(TestStepAsset.objects.select_related('step__suite__design'), pk=asset_id)

    if not _is_current_suite(asset.step.suite):
        messages.warning(request, 'This step belongs to a historical version and can no longer be edited.')
        return redirect('testing:test_suite_version_detail', design_id=asset.step.suite.design_id, version=asset.step.suite.version)

    if request.method == 'POST':
        target = _ensure_editable_asset(asset)
        step_id = target.step_id
        target.file.delete(save=False)
        target.delete()
        _sync_upload_firmware_config(TestStep.objects.get(pk=step_id))
        messages.success(request, 'File removed.')
        # target.step_id (not asset.step_id) - if this request forked a new draft, asset's own
        # step now belongs to a superseded suite, and redirecting there would just bounce the
        # user straight to the historical-version warning above.
        return redirect('testing:test_step_edit', step_id=step_id)

    return redirect('testing:test_step_edit', step_id=asset.step_id)


@staff_member_required
def test_step_diagnostic_image_add(request, step_id):
    """Attaches a diagnostic image to a step (register#127) - shown to the operator alongside
    the step's diagnostic note when it fails. Unlike test_step_asset_add, any step type can
    carry any number of these, and a same-named file attached to a different step is never a
    problem (see TestStepDiagnosticImage's docstring), so there's no clash check here."""
    step = get_object_or_404(TestStep.objects.select_related('suite__design'), pk=step_id)

    if not _is_current_suite(step.suite):
        messages.warning(request, 'This step belongs to a historical version and can no longer be edited.')
        return redirect('testing:test_suite_version_detail', design_id=step.suite.design_id, version=step.suite.version)

    if request.method == 'POST':
        form = TestStepDiagnosticImageAddForm(request.POST, request.FILES)
        if form.is_valid():
            target = _ensure_editable_step(step)
            last = target.diagnostic_images.order_by('-order').first()
            TestStepDiagnosticImage.objects.create(
                step=target,
                image=form.cleaned_data['image'],
                caption=form.cleaned_data['caption'],
                order=(last.order + 1 if last else 1),
            )
            messages.success(request, 'Diagnostic image added.')
            return redirect('testing:test_step_edit', step_id=target.pk)
        else:
            messages.warning(request, 'Choose an image to attach.')

    return redirect('testing:test_step_edit', step_id=step.pk)


@staff_member_required
def test_step_diagnostic_image_delete(request, image_id):
    """Removes one diagnostic image (register#127). POST-only, no confirm page - same
    smaller-blast-radius reasoning as test_step_asset_delete."""
    image = get_object_or_404(TestStepDiagnosticImage.objects.select_related('step__suite__design'), pk=image_id)

    if not _is_current_suite(image.step.suite):
        messages.warning(request, 'This step belongs to a historical version and can no longer be edited.')
        return redirect('testing:test_suite_version_detail', design_id=image.step.suite.design_id, version=image.step.suite.version)

    if request.method == 'POST':
        target = _ensure_editable_diagnostic_image(image)
        step_id = target.step_id
        target.image.delete(save=False)
        target.delete()
        messages.success(request, 'Diagnostic image removed.')
        # target.step_id (not image.step_id) - same "redirect to the post-fork step" reasoning
        # as test_step_asset_delete.
        return redirect('testing:test_step_edit', step_id=step_id)

    return redirect('testing:test_step_edit', step_id=image.step_id)


@staff_member_required
def test_step_reorder(request, design_id):
    design = get_object_or_404(Design, pk=design_id)

    if request.method == 'POST':
        current = design.test_suites.first()
        data = json.loads(request.body)
        requested_pks = [int(pk) for pk in data.get('order', [])]

        if current is not None and current.status == TestSuite.DRAFT:
            suite = current
            ordered_pks = requested_pks
        else:
            # The pks in the request came from the page as it was rendered, before this fork -
            # translate them to their counterparts in the new draft (see _fork_draft).
            suite, step_pk_map, _manual_check_pk_map, _asset_pk_map, _diagnostic_image_pk_map = _fork_draft(design, current)
            ordered_pks = [step_pk_map[pk].pk for pk in requested_pks if pk in step_pk_map]

        steps_by_id = {step.pk: step for step in suite.steps.all()}
        for index, step_pk in enumerate(ordered_pks, start=1):
            step = steps_by_id.get(step_pk)
            if step and step.order != index:
                step.order = index
                step.save(update_fields=['order'])

    return JsonResponse({'status': 'ok'})


@staff_member_required
def manual_check_add(request, design_id):
    """Appends a new ManualCheck to the design's draft (issue #112), forking one first if
    needed - the text is taken directly from the inline "Add" row on the Design detail page,
    unlike test_step_add, which only picks a type there and fills in the rest on a follow-up
    edit page; a ManualCheck has nothing else to configure, so there's no second step."""
    design = get_object_or_404(Design, pk=design_id)

    if request.method == 'POST':
        form = ManualCheckForm(request.POST)
        if form.is_valid():
            suite = _get_or_create_draft_suite(design)
            last_check = suite.manual_checks.order_by('-order').first()
            next_order = (last_check.order + 1) if last_check else 1
            ManualCheck.objects.create(suite=suite, order=next_order, text=form.cleaned_data['text'])
            messages.success(request, 'Manual check added.')
        else:
            messages.warning(request, 'Please enter some text for the manual check.')

    return redirect(reverse('design_detail', args=[design.pk]) + '#test-suite')


@staff_member_required
def manual_check_edit(request, check_id):
    check = get_object_or_404(ManualCheck.objects.select_related('suite__design'), pk=check_id)

    if not _is_current_suite(check.suite):
        messages.warning(request, 'This manual check belongs to a historical version and can no longer be edited.')
        return redirect('testing:test_suite_version_detail', design_id=check.suite.design_id, version=check.suite.version)

    if request.method == 'POST':
        form = ManualCheckForm(request.POST, instance=check)
        if form.is_valid():
            # Validate against the original check first (harmless even when it's about to be
            # superseded by a fork); only apply the change to whichever instance is actually
            # editable, so a rejected submission never forks a version for nothing.
            target = _ensure_editable_manual_check(check)
            target.text = form.cleaned_data['text']
            target.save()
            messages.success(request, 'Manual check updated.')
            return redirect(reverse('design_detail', args=[target.suite.design_id]) + '#test-suite')
        else:
            messages.warning(request, 'Some field values have errors. Please review, and amend as required.')
    else:
        form = ManualCheckForm(instance=check)

    return render(request, 'testing/manual_check_edit.html', {'form': form, 'check': check})


@staff_member_required
def manual_check_delete(request, check_id):
    check = get_object_or_404(ManualCheck.objects.select_related('suite__design'), pk=check_id)

    if not _is_current_suite(check.suite):
        messages.warning(request, 'This manual check belongs to a historical version and can no longer be deleted.')
        return redirect('testing:test_suite_version_detail', design_id=check.suite.design_id, version=check.suite.version)

    design_id = check.suite.design_id

    if request.method == 'POST':
        target = _ensure_editable_manual_check(check)
        target.delete()
        messages.success(request, 'Manual check removed.')
        return redirect(reverse('design_detail', args=[design_id]) + '#test-suite')

    return render(request, 'testing/manual_check_delete.html', {'check': check})


@staff_member_required
def manual_check_reorder(request, design_id):
    design = get_object_or_404(Design, pk=design_id)

    if request.method == 'POST':
        current = design.test_suites.first()
        data = json.loads(request.body)
        requested_pks = [int(pk) for pk in data.get('order', [])]

        if current is not None and current.status == TestSuite.DRAFT:
            suite = current
            ordered_pks = requested_pks
        else:
            # The pks in the request came from the page as it was rendered, before this fork -
            # translate them to their counterparts in the new draft (see _fork_draft).
            suite, _step_pk_map, manual_check_pk_map, _asset_pk_map, _diagnostic_image_pk_map = _fork_draft(design, current)
            ordered_pks = [manual_check_pk_map[pk].pk for pk in requested_pks if pk in manual_check_pk_map]

        checks_by_id = {check.pk: check for check in suite.manual_checks.all()}
        for index, check_pk in enumerate(ordered_pks, start=1):
            check = checks_by_id.get(check_pk)
            if check and check.order != index:
                check.order = index
                check.save(update_fields=['order'])

    return JsonResponse({'status': 'ok'})
