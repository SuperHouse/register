# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""The target curve becomes one temperature and time for each of four phases, and the process
window goes. Not reversible: the window is not kept."""
from django.core.validators import MaxValueValidator
from django.db import migrations, models

PHASES = ['heat', 'soak', 'spike', 'cool']
WINDOW = [
    'ramp_avg_min', 'ramp_avg_max', 'ramp_max', 'soak_min_c', 'soak_max_c', 'soak_min_s', 'soak_max_s',
    'tal_min_s', 'tal_max_s', 'peak_min_c', 'peak_max_c', 't40_to_peak_min_s', 't40_to_peak_max_s', 'cool_max',
]


def four_phases(points):
    """{phase: (time_s, temp_c)} from [(phase, time_s, temp_c)]. The last point of a phase is its
    end. A missing phase goes halfway between its neighbours, so the line stays the same."""
    ends = {phase.lower(): (time_s, temp_c) for phase, time_s, temp_c in points if time_s}
    before = (0, 25)
    for i, phase in enumerate(PHASES):
        if phase not in ends:
            after = next((ends[p] for p in PHASES[i + 1:] if p in ends), None)
            if after:
                ends[phase] = ((before[0] + after[0]) // 2, (before[1] + after[1]) // 2)
            else:       # nothing to go by: down for the cool, up for the others
                ends[phase] = (before[0] + 60, before[1] // 2 if phase == 'cool' else before[1] + 1)
        ends[phase] = (max(ends[phase][0], before[0] + 1), ends[phase][1])
        before = ends[phase]
    return ends


def convert(apps, schema_editor):
    for version in apps.get_model('reflow', 'ReflowProfileVersion').objects.all():
        points = version.points.order_by('order').values_list('phase', 'time_s', 'temp_c')
        for phase, (time_s, temp_c) in four_phases(points).items():
            setattr(version, f'{phase}_s', time_s)
            setattr(version, f'{phase}_c', temp_c)
        version.save()


def field(label, highest):
    return models.PositiveSmallIntegerField(label, validators=[MaxValueValidator(highest)], default=0)


class Migration(migrations.Migration):

    dependencies = [('reflow', '0003_upload_fields')]

    operations = [
        *(migrations.AddField('reflowprofileversion', name, field(label, highest), preserve_default=False)
          for phase in PHASES
          for name, label, highest in ((f'{phase}_c', f'{phase} temperature (°C)', 400),
                                       (f'{phase}_s', f'{phase} time (s)', 3600))),
        migrations.RunPython(convert),
        *(migrations.RemoveField('reflowprofileversion', name) for name in WINDOW),
        migrations.DeleteModel('ReflowProfilePoint'),
        migrations.RemoveField('probepass', 'in_window'),
        migrations.RemoveField('probepass', 'checks'),
    ]
