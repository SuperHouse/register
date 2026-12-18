# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""A reflow run is now a reflow session: a conveyor oven holds its settings for the whole day, so
"run" was the wrong word. Only names change. Log files that were already uploaded keep their path
under reflow_runs/."""
import django.db.models.deletion
from django.db import migrations, models

import reflow.models


class Migration(migrations.Migration):

    dependencies = [
        ('reflow', '0005_curve_on_profile'),
    ]

    operations = [
        migrations.RemoveConstraint('reflowrun', 'unique_reflow_run_per_oven'),
        migrations.RenameModel('ReflowRun', 'ReflowSession'),
        migrations.RenameField('reflowsession', 'run_uuid', 'session_uuid'),
        migrations.RenameField('probepass', 'run', 'session'),
        migrations.AddConstraint('reflowsession', models.UniqueConstraint(
            fields=['oven', 'session_uuid'], name='unique_reflow_session_per_oven')),
        migrations.AlterField('reflowsession', 'oven', models.ForeignKey(
            on_delete=django.db.models.deletion.PROTECT, related_name='sessions', to='reflow.oven')),
        migrations.AlterField('reflowsession', 'settings_version', models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
            related_name='sessions', to='reflow.ovensettingsversion')),
        migrations.AlterField('reflowsession', 'profile', models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
            related_name='sessions', to='reflow.reflowprofile')),
        migrations.AlterField('reflowsession', 'log_file', models.FileField(
            upload_to=reflow.models.session_log_path)),
        migrations.AlterField('probepass', 'start_s', models.PositiveIntegerField(
            verbose_name='start in the session log (s)')),
        migrations.AlterField('probepass', 'end_s', models.PositiveIntegerField(
            verbose_name='end in the session log (s)')),
    ]
