# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
from django.db import migrations

from reflow.r350 import R350


def add_r350(apps, schema_editor):
    apps.get_model('reflow', 'OvenType').objects.get_or_create(name=R350['name'], defaults=R350)


class Migration(migrations.Migration):

    dependencies = [
        ('reflow', '0001_initial'),
    ]

    operations = [
        # Going back drops the table, so there is nothing to undo here.
        migrations.RunPython(add_r350, migrations.RunPython.noop),
    ]
