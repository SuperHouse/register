# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""The target curve moves onto the profile, which has no versions any more. Not reversible: only
the current curve of each profile is kept."""
import django.db.models.deletion
from django.core.validators import MaxValueValidator
from django.db import migrations, models

# For a profile that has no curve yet: AIM M8 SAC305, as in OpenTorch's profile_report.py.
CURVE = [
    ('heat_c', 150), ('heat_s', 90), ('soak_c', 200), ('soak_s', 160),
    ('spike_c', 240), ('spike_s', 225), ('cool_c', 100), ('cool_s', 300),
]


def move(apps, schema_editor):
    for profile in apps.get_model('reflow', 'ReflowProfile').objects.all():
        versions = profile.versions.order_by('-version')
        version = versions.filter(status='SAVED').first() or versions.first()
        if version is not None:
            for name, _ in CURVE:
                setattr(profile, name, getattr(version, name))
            profile.save()
    for run in apps.get_model('reflow', 'ReflowRun').objects.exclude(profile_version=None).select_related('profile_version'):
        run.profile_id = run.profile_version.profile_id
        run.save(update_fields=['profile'])


def field(name, default):
    phase, unit = name.split('_')
    label, highest = (f'{phase} temperature (°C)', 400) if unit == 'c' else (f'{phase} time (s)', 3600)
    return models.PositiveSmallIntegerField(label, validators=[MaxValueValidator(highest)], default=default)


class Migration(migrations.Migration):

    dependencies = [('reflow', '0004_four_phase_curve')]

    operations = [
        *(migrations.AddField('reflowprofile', name, field(name, default), preserve_default=False)
          for name, default in CURVE),
        migrations.AddField('reflowrun', 'profile', models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='runs',
            to='reflow.reflowprofile')),
        migrations.RunPython(move),
        migrations.RemoveField('reflowrun', 'profile_version'),
        migrations.RemoveField('ovensettingsversion', 'profile_version'),
        migrations.DeleteModel('ReflowProfileVersion'),
    ]
