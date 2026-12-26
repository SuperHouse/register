# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core import management
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


def _flush_app_data(include_users=False):
    """Delete all app data in reverse FK dependency order."""
    from erp.models import BatchProductionStage, Batch, BomEquivalenceRule, BomExclusionRule, BomLibrarySetting, BomSupplementRule, DesignBomEntry, Location, Part, PartAsset, PartCategory, PartsCartLine, PartsOrder, PartsOrderLine, PartSource, ProductionStageTemplateStep, ProductionStageTemplate, ProductionStage
    from device.models import DeviceEvent, DeviceAsset, DeviceImage, TestImage, TestRecord, Device, DesignAsset, Design
    from crm.models import Org
    from easy_thumbnails.models import Source, Thumbnail
    from testing.models import ManualCheck, Tester, TestModule, TestModuleType, TestModuleTypeIOMOD, TestStep, TestSuite
    from project.models import Project
    from reflow.models import Oven, OvenSettings, OvenSettingsVersion, OvenType, ProbePass, ReflowProfile, ReflowSession

    if include_users:
        from django.contrib.auth import get_user_model
        get_user_model().objects.all().delete()

    ProbePass.objects.all().delete()
    ReflowSession.objects.all().delete()
    OvenSettingsVersion.objects.all().delete()
    OvenSettings.objects.all().delete()
    ReflowProfile.objects.all().delete()
    Oven.objects.all().delete()
    OvenType.objects.all().delete()
    Project.objects.all().delete()
    TestModule.objects.all().delete()
    TestModuleTypeIOMOD.objects.all().delete()
    TestModuleType.objects.all().delete()
    Tester.objects.all().delete()
    TestStep.objects.all().delete()
    ManualCheck.objects.all().delete()
    TestSuite.objects.all().delete()
    PartsCartLine.objects.all().delete()
    PartsOrderLine.objects.all().delete()
    PartsOrder.objects.all().delete()
    BatchProductionStage.objects.all().delete()
    Batch.objects.all().delete()
    ProductionStageTemplateStep.objects.all().delete()
    ProductionStageTemplate.objects.all().delete()
    ProductionStage.objects.all().delete()
    Location.objects.all().delete()
    PartCategory.objects.all().delete()
    PartAsset.objects.all().delete()
    PartSource.objects.all().delete()
    DesignBomEntry.objects.all().delete()
    Part.objects.all().delete()
    BomEquivalenceRule.objects.all().delete()
    BomExclusionRule.objects.all().delete()
    BomLibrarySetting.objects.all().delete()
    BomSupplementRule.objects.all().delete()
    DeviceEvent.objects.all().delete()
    DeviceAsset.objects.all().delete()
    DeviceImage.objects.all().delete()
    TestImage.objects.all().delete()
    TestRecord.objects.all().delete()
    Device.objects.all().delete()
    DesignAsset.objects.all().delete()
    Design.objects.all().delete()
    Org.objects.all().delete()
    Source.objects.all().delete()
    Thumbnail.objects.all().delete()


def _upgrade_legacy_records(data):
    """Bring records from an export made before a data migration up to date, in place.

    loaddata writes field values as-is, bypassing both choices validation and any
    RunPython step a migration applied to rows already in the database, so an old export
    loaded into a migrated database would otherwise reintroduce the old values.

    Covers device migration 0039 (issue #140): DesignAsset.asset_type FUSION became
    CAD_PROJECT, and each design that had one got Design.cad_tool = FUSION.
    Also reflow migration 0006, which renamed ReflowRun to ReflowSession.
    """
    fusion_design_pks = set()
    for obj in data:
        if obj['model'] == 'device.designasset' and obj['fields'].get('asset_type') == 'FUSION':
            obj['fields']['asset_type'] = 'CAD_PROJECT'
            fusion_design_pks.add(obj['fields'].get('design'))

    for obj in data:
        if obj['model'] == 'device.design' and obj['pk'] in fusion_design_pks and not obj['fields'].get('cad_tool'):
            obj['fields']['cad_tool'] = 'FUSION'

    # reflow 0006: a ReflowRun became a ReflowSession.
    for obj in data:
        fields = obj['fields']
        if obj['model'] == 'reflow.reflowrun':
            obj['model'] = 'reflow.reflowsession'
            if 'run_uuid' in fields:
                fields['session_uuid'] = fields.pop('run_uuid')
        elif obj['model'] == 'reflow.probepass' and 'run' in fields:
            fields['session'] = fields.pop('run')

    # reflow 0002 created the Torch R350 oven type. The flush deletes it, and an archive from
    # before the reflow app has no copy to load, so add it.
    if not any(obj['model'] == 'reflow.oventype' for obj in data):
        from reflow.r350 import R350
        data.append({'model': 'reflow.oventype', 'pk': 1, 'fields': dict(R350)})


class Command(BaseCommand):
    help = 'Import application data and media files from a ZIP archive (replaces ALL existing data)'

    def add_arguments(self, parser):
        parser.add_argument('input', help='ZIP archive produced by export_data')
        parser.add_argument(
            '--yes',
            action='store_true',
            help='Skip the confirmation prompt',
        )
        parser.add_argument(
            '--exclude-users',
            action='store_true',
            help='Do not import user accounts, even if the archive contains them — '
                 'existing user accounts on this system are left untouched',
        )

    def handle(self, *args, **options):
        input_path = options['input']

        if not zipfile.is_zipfile(input_path):
            raise CommandError(f'{input_path} is not a valid ZIP file')

        with zipfile.ZipFile(input_path, 'r') as zf:
            names = set(zf.namelist())
            if 'manifest.json' not in names or 'data.json' not in names:
                raise CommandError(
                    'Archive is missing manifest.json or data.json — not a valid register export'
                )
            manifest = json.loads(zf.read('manifest.json'))

        include_users = manifest.get('includes_users', False) and not options['exclude_users']

        if not options['yes']:
            self.stdout.write(self.style.WARNING(
                '\nWARNING: This will permanently delete ALL existing application data and\n'
                'replace it with the contents of the import archive. This cannot be undone.\n'
            ))
            self.stdout.write(f"  Archive date: {manifest['export_dt']}")
            self.stdout.write(f"  App version:  {manifest['app_version']}")
            self.stdout.write(f"  Records:      {manifest['record_count']}\n")
            if include_users:
                self.stdout.write(self.style.WARNING(
                    '  This archive includes user accounts — ALL existing user accounts on\n'
                    '  this system (including yours) will also be deleted and replaced.\n'
                ))
            confirm = input('Type "yes" to continue: ')
            if confirm.strip() != 'yes':
                self.stdout.write('Aborted.')
                return

        with zipfile.ZipFile(input_path, 'r') as zf:
            data = json.loads(zf.read('data.json'))

            if not include_users:
                # Either the archive never had users, or --exclude-users was passed —
                # either way, drop any authuser rows and the Org.users M2M that
                # references them so loaddata doesn't try to link to a user that
                # won't exist on this system.
                data = [obj for obj in data if not obj['model'].startswith('authuser.')]
                for obj in data:
                    if obj['model'] == 'crm.org':
                        obj['fields'].pop('users', None)

            _upgrade_legacy_records(data)

            # Write fixture to a temp file so loaddata can infer format from extension.
            tmp_fd, tmp_path = tempfile.mkstemp(suffix='.json')
            try:
                with os.fdopen(tmp_fd, 'w') as tmp:
                    json.dump(data, tmp)

                with transaction.atomic():
                    self.stdout.write('Clearing existing data...')
                    _flush_app_data(include_users=include_users)

                    self.stdout.write('Loading database records...')
                    management.call_command('loaddata', tmp_path, verbosity=0)
            finally:
                os.unlink(tmp_path)

            self.stdout.write('Restoring media files...')
            media_root = Path(settings.MEDIA_ROOT) if settings.MEDIA_ROOT else None
            if not media_root:
                self.stdout.write(self.style.WARNING('MEDIA_ROOT is not configured — skipping media restore'))
            else:
                if media_root.exists():
                    shutil.rmtree(media_root)
                media_root.mkdir(parents=True, exist_ok=True)

                media_files = [n for n in zf.namelist() if n.startswith('media/') and not n.endswith('/')]
                for name in media_files:
                    rel_path = name[len('media/'):]
                    dest = media_root / rel_path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(name) as src, open(dest, 'wb') as dst:
                        shutil.copyfileobj(src, dst)

                users_note = ' (including user accounts)' if include_users else ''
                self.stdout.write(self.style.SUCCESS(
                    f'Import complete: {len(data)} records and {len(media_files)} media files restored{users_note}.'
                ))
