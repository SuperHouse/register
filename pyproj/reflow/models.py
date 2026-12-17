# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import secrets

from django.conf import settings as django_settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction


def _is_int(value):
    """A whole number from JSON. `True` is an int to Python, but not here."""
    return isinstance(value, int) and not isinstance(value, bool)


class OvenType(models.Model):
    """A model of reflow oven (e.g. "Torch R350"), with its zone layout and limits. Oven
    settings belong to an oven type, since they don't carry over to another model of oven."""

    name = models.CharField(max_length=100)
    zone_count = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    # One entry per zone: {"zone": 1, "label": "T1", "row": "top"/"bottom", "column": 1,
    # "span": 1}. Columns count from 1 at the oven's entry.
    zone_layout = models.JSONField()
    sv_max = models.PositiveSmallIntegerField('highest setpoint (°C)')
    belt_hz_min = models.DecimalField('lowest belt speed (Hz)', max_digits=5, decimal_places=2,
                                      validators=[MinValueValidator(0)])
    belt_hz_max = models.DecimalField('highest belt speed (Hz)', max_digits=5, decimal_places=2)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def clean(self):
        errors = {}
        if self.zone_count is not None:
            problem = self._layout_problem()
            if problem:
                errors['zone_layout'] = problem
        if self.belt_hz_min is not None and self.belt_hz_max is not None \
                and self.belt_hz_min > self.belt_hz_max:
            errors['belt_hz_max'] = 'The highest belt speed is below the lowest.'
        if errors:
            raise ValidationError(errors)

    def zone_grid(self, values):
        """The zones for reflow/partial-zones.html: each with its place in a CSS grid (top row 1,
        bottom row 3, the belt between them) and its entry of `values` (zone 1 first)."""
        return {
            'columns': max(z['column'] + z['span'] - 1 for z in self.zone_layout),
            'cells': [{'zone': z['zone'], 'label': z['label'], 'value': values[z['zone'] - 1],
                       'row': 1 if z['row'] == 'top' else 3, 'column': z['column'], 'span': z['span']}
                      for z in sorted(self.zone_layout, key=lambda z: (z['row'] != 'top', z['column']))],
        }

    def _layout_problem(self):
        layout = self.zone_layout
        if not isinstance(layout, list) or not all(isinstance(z, dict) for z in layout):
            return 'The layout must be a list with one entry per zone.'
        zones = [z.get('zone') for z in layout]
        if not all(_is_int(z) for z in zones) \
                or sorted(zones) != list(range(1, self.zone_count + 1)):
            return f'The layout must have each zone from 1 to {self.zone_count} once.'
        used = {}
        for z in layout:
            if not isinstance(z.get('label'), str) or not z['label']:
                return f"Zone {z['zone']} has no label."
            if z.get('row') not in ('top', 'bottom'):
                return f"Zone {z['zone']}: row must be top or bottom."
            if not all(_is_int(z.get(k)) and z[k] >= 1 for k in ('column', 'span')):
                return f"Zone {z['zone']}: column and span must be whole numbers from 1."
            for column in range(z['column'], z['column'] + z['span']):
                other = used.setdefault((z['row'], column), z['zone'])
                if other != z['zone']:
                    return f"Zones {other} and {z['zone']} are in the same place."
        return None


class Oven(models.Model):
    """One physical reflow oven, running OpenTorch. Like a `testing.Tester`, it identifies
    itself with its own API key, so its key can be revoked without touching a person's
    account."""

    name = models.CharField(max_length=100)
    oven_type = models.ForeignKey(OvenType, on_delete=models.PROTECT, related_name='ovens')
    notes = models.TextField(blank=True)
    api_key = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def regenerate_api_key(self):
        self.api_key = secrets.token_urlsafe(32)
        self.save(update_fields=['api_key'])
        return self.api_key


class VersionedParent(models.Model):
    """The parent of a list of versions (`versions`, newest first), with the same rules as
    `testing.TestSuite`: at most one DRAFT, which is the highest version and is edited in
    place; a SAVED version never changes. Saving a draft flips its status, and the next edit
    forks a new draft from it."""

    class Meta:
        abstract = True

    @property
    def latest_version(self):
        """The highest version, which may be a draft. None if there is none yet."""
        return self.versions.order_by('-version').first()

    @property
    def draft(self):
        latest = self.latest_version
        return latest if latest is not None and latest.is_draft() else None

    @property
    def current_version(self):
        """The latest SAVED version: the one an oven is given."""
        return self.versions.filter(status=Version.SAVED).order_by('-version').first()


class Version(models.Model):
    """One version of something, see VersionedParent."""

    DRAFT = 'DRAFT'
    SAVED = 'SAVED'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (SAVED, 'Saved')]

    version = models.PositiveIntegerField(default=1)
    # SAVED by default, as for TestSuite: the safe assumption for a row that doesn't say.
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=SAVED)
    notes = models.TextField(blank=True)
    created_dt = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def is_draft(self):
        return self.status == self.DRAFT

    def check_complete(self):
        """Raise ValidationError if this draft can't be saved as a version yet."""
        self.full_clean()

    def save_version(self, notes=None):
        """Make this draft a SAVED version, which never changes again."""
        if not self.is_draft():
            raise ValidationError('This version has already been saved.')
        if notes is not None:
            self.notes = notes
        self.check_complete()
        self.status = self.SAVED
        self.save()


class ReflowProfile(VersionedParent):
    """A solder paste profile: the same for every oven. Its target curve and process window
    are in its versions."""

    name = models.CharField(max_length=100, unique=True)
    paste = models.CharField(max_length=100)
    alloy = models.CharField(max_length=50)
    liquidus_c = models.PositiveSmallIntegerField('liquidus (°C)')
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    @transaction.atomic
    def get_or_create_draft(self, **values):
        """The draft to edit. Forks the latest saved version with its points. The first
        version has nothing to fork, so it needs its field values in `values`."""
        latest = self.latest_version
        if latest is not None and latest.is_draft():
            return latest
        if latest is not None:
            values = {f: getattr(latest, f) for f in ReflowProfileVersion.WINDOW_FIELDS}
        draft = ReflowProfileVersion.objects.create(
            profile=self, version=latest.version + 1 if latest else 1,
            status=Version.DRAFT, **values)
        if latest is not None:
            ReflowProfilePoint.objects.bulk_create(
                ReflowProfilePoint(version=draft, order=p.order, phase=p.phase,
                                   time_s=p.time_s, temp_c=p.temp_c)
                for p in latest.points.all())
        return draft


def _rate(label, **kwargs):
    return models.DecimalField(f'{label} (°C/s)', max_digits=4, decimal_places=2,
                               validators=[MinValueValidator(0)], **kwargs)


class ReflowProfileVersion(Version):
    """One version of a paste's target curve (its points) and process window. The window
    fields are those of `Target` in OpenTorch's profile_report.py."""

    RANGES = [
        ('ramp_avg_min', 'ramp_avg_max'),
        ('soak_min_c', 'soak_max_c'),
        ('soak_min_s', 'soak_max_s'),
        ('tal_min_s', 'tal_max_s'),
        ('peak_min_c', 'peak_max_c'),
        ('t40_to_peak_min_s', 't40_to_peak_max_s'),
    ]
    # How the pages show the window: label, unit, lowest (or None) and highest.
    MEASURES = [
        ('Average ramp, 40 °C to soak', '°C/s', 'ramp_avg_min', 'ramp_avg_max'),
        ('Steepest ramp', '°C/s', None, 'ramp_max'),
        ('Soak temperature', '°C', 'soak_min_c', 'soak_max_c'),
        ('Soak time', 's', 'soak_min_s', 'soak_max_s'),
        ('Time above liquidus', 's', 'tal_min_s', 'tal_max_s'),
        ('Peak', '°C', 'peak_min_c', 'peak_max_c'),
        ('40 °C to peak', 's', 't40_to_peak_min_s', 't40_to_peak_max_s'),
        ('Steepest cooling', '°C/s', None, 'cool_max'),
    ]
    SOAK_FIELDS = ['soak_min_c', 'soak_max_c', 'soak_min_s', 'soak_max_s']
    WINDOW_FIELDS = [f for pair in RANGES for f in pair] + ['ramp_max', 'cool_max']

    profile = models.ForeignKey(ReflowProfile, on_delete=models.CASCADE, related_name='versions')
    ramp_avg_min = _rate('average ramp from 40 °C to the soak, lowest')
    ramp_avg_max = _rate('average ramp from 40 °C to the soak, highest')
    ramp_max = _rate('steepest ramp before the peak')
    # All four blank = a ramp-to-spike profile, with no soak.
    soak_min_c = models.PositiveSmallIntegerField('soak start (°C)', null=True, blank=True)
    soak_max_c = models.PositiveSmallIntegerField('soak end (°C)', null=True, blank=True)
    soak_min_s = models.PositiveSmallIntegerField('soak time, shortest (s)', null=True, blank=True)
    soak_max_s = models.PositiveSmallIntegerField('soak time, longest (s)', null=True, blank=True)
    tal_min_s = models.PositiveSmallIntegerField('time above liquidus, shortest (s)')
    tal_max_s = models.PositiveSmallIntegerField('time above liquidus, longest (s)')
    peak_min_c = models.PositiveSmallIntegerField('peak, lowest (°C)')
    peak_max_c = models.PositiveSmallIntegerField('peak, highest (°C)')
    t40_to_peak_min_s = models.PositiveSmallIntegerField('40 °C to peak, shortest (s)')
    t40_to_peak_max_s = models.PositiveSmallIntegerField('40 °C to peak, longest (s)')
    cool_max = _rate('steepest cooling after the peak')

    class Meta:
        ordering = ['profile', '-version']
        constraints = [
            models.UniqueConstraint(fields=['profile', 'version'],
                                    name='unique_reflow_profile_version'),
            models.UniqueConstraint(fields=['profile'], condition=models.Q(status='DRAFT'),
                                    name='one_draft_per_reflow_profile'),
        ]

    def __str__(self):
        return f'{self.profile} v{self.version}'

    def clean(self):
        errors = {}
        for low, high in self.RANGES:
            a, b = getattr(self, low), getattr(self, high)
            if a is not None and b is not None and a > b:
                errors[high] = 'The upper limit is below the lower limit.'
        soak = [getattr(self, f) is not None for f in self.SOAK_FIELDS]
        if any(soak) and not all(soak):
            missing = self.SOAK_FIELDS[soak.index(False)]
            errors[missing] = 'Fill in all four soak values, or none for a profile without a soak.'
        if errors:
            raise ValidationError(errors)

    def window(self):
        """[(label, unit, lowest or None, highest)], without the measures it does not have."""
        rows = [(label, unit, getattr(self, low) if low else None, getattr(self, high))
                for label, unit, low, high in self.MEASURES]
        return [r for r in rows if r[3] is not None]

    def check_complete(self):
        super().check_complete()
        validate_points(self.points.all())


PHASE_CHOICES = [('HEAT', 'Heat'), ('SOAK', 'Soak'), ('SPIKE', 'Spike'), ('COOL', 'Cool')]


class ReflowProfilePoint(models.Model):
    """One point of a target curve. The points are checked together, by validate_points(),
    because changing several at once passes through states that are wrong one by one."""

    version = models.ForeignKey(ReflowProfileVersion, on_delete=models.CASCADE, related_name='points')
    order = models.PositiveSmallIntegerField(default=0)
    phase = models.CharField('phase that ends here', max_length=5, choices=PHASE_CHOICES)
    time_s = models.PositiveIntegerField('time (s)')
    temp_c = models.PositiveSmallIntegerField('temperature (°C)')

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f'{self.time_s} s, {self.temp_c} °C'


def validate_points(points):
    """Raise ValidationError unless `points` make a curve: at least two, the first at 0 s, and
    each later than the one before it."""
    points = sorted(points, key=lambda p: p.order)
    if len(points) < 2:
        raise ValidationError('The target curve needs at least two points.')
    if points[0].time_s != 0:
        raise ValidationError('The first point must be at 0 s.')
    for before, after in zip(points, points[1:]):
        if after.time_s <= before.time_s:
            raise ValidationError(f'The point at {after.time_s} s must be later than the one '
                                  f'before it ({before.time_s} s).')


class OvenSettings(VersionedParent):
    """A named set of oven settings for one paste profile on one type of oven, e.g. "Trial 1".
    A profile can have several, so a known-good set stays available while another is tuned."""

    profile = models.ForeignKey(ReflowProfile, on_delete=models.PROTECT, related_name='oven_settings')
    oven_type = models.ForeignKey(OvenType, on_delete=models.PROTECT, related_name='oven_settings')
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ['profile', 'oven_type', 'name']
        verbose_name_plural = 'oven settings'
        constraints = [
            models.UniqueConstraint(fields=['profile', 'oven_type', 'name'],
                                    name='unique_oven_settings_name'),
        ]

    def __str__(self):
        return f'{self.profile} / {self.oven_type} / {self.name}'

    def get_or_create_draft(self, user=None, **values):
        """The draft to edit. Forks the latest saved version. The first version has nothing to
        fork, so it needs `profile_version`, `zone_svs` and `belt_hz` in `values`."""
        latest = self.latest_version
        if latest is not None and latest.is_draft():
            return latest
        if latest is not None:
            values = {'profile_version': latest.profile_version, 'based_on': latest,
                      'zone_svs': list(latest.zone_svs), 'belt_hz': latest.belt_hz}
        return OvenSettingsVersion.objects.create(
            settings=self, version=latest.version + 1 if latest else 1, status=Version.DRAFT,
            source=OvenSettingsVersion.REGISTER, created_by_user=user, **values)


class OvenSettingsVersion(Version):
    """One version of the zone setpoints and belt speed."""

    REGISTER = 'REGISTER'
    OVEN = 'OVEN'
    SOURCE_CHOICES = [(REGISTER, 'Register'), (OVEN, 'Oven')]

    settings = models.ForeignKey(OvenSettings, on_delete=models.CASCADE, related_name='versions')
    # The target these settings were tuned against. It stays when the profile gets a new
    # version, so old probe results keep their meaning.
    profile_version = models.ForeignKey(ReflowProfileVersion, on_delete=models.PROTECT,
                                        related_name='settings_versions')
    # Zone 1 first, one whole number per zone of the oven type, 0 = zone off.
    zone_svs = models.JSONField('zone setpoints (°C)')
    belt_hz = models.DecimalField('belt speed (Hz)', max_digits=5, decimal_places=2)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=REGISTER)
    # What this version started from. Null for the first, and for a draft that the oven
    # imported from a TOML file. It can be a version of another set: a conflicting upload
    # becomes a new named set.
    based_on = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='derived_versions')
    # device.CreatedByMixin's rule, with an Oven in place of a Tester.
    created_by_user = models.ForeignKey(django_settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name='+')
    created_by_oven = models.ForeignKey(Oven, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='+')
    operator_email = models.EmailField(blank=True)   # who saved it, if made on an oven

    class Meta:
        ordering = ['settings', '-version']
        constraints = [
            models.UniqueConstraint(fields=['settings', 'version'],
                                    name='unique_oven_settings_version'),
            models.UniqueConstraint(fields=['settings'], condition=models.Q(status='DRAFT'),
                                    name='one_draft_per_oven_settings'),
            models.CheckConstraint(
                condition=~models.Q(created_by_user__isnull=False, created_by_oven__isnull=False),
                name='reflow_ovensettingsversion_single_creator',
                violation_error_message='A version is made by a user or by an oven, not both.',
            ),
        ]

    def __str__(self):
        return f'{self.settings} v{self.version}'

    def zone_grid(self):
        return self.settings.oven_type.zone_grid(self.zone_svs)

    @property
    def creator(self):
        """Who made this version, as text."""
        if self.source == self.REGISTER:
            return str(self.created_by_user or '')
        oven = self.created_by_oven.name if self.created_by_oven else ''
        return f'{oven} ({self.operator_email})' if self.operator_email else oven

    def clean(self):
        errors = {}
        parent = self.settings if self.settings_id else None
        target = self.profile_version if self.profile_version_id else None
        if target is not None:
            if target.is_draft():
                errors['profile_version'] = 'Choose a saved version of the profile, not a draft.'
            elif parent is not None and target.profile_id != parent.profile_id:
                errors['profile_version'] = f'Choose a version of {parent.profile}.'
        if parent is not None:
            oven_type = parent.oven_type
            svs = self.zone_svs
            if not isinstance(svs, list) or len(svs) != oven_type.zone_count:
                errors['zone_svs'] = (f'Give one setpoint for each of the {oven_type.zone_count} '
                                      'zones, zone 1 first.')
            elif not all(_is_int(sv) and 0 <= sv <= oven_type.sv_max for sv in svs):
                errors['zone_svs'] = (f'Each setpoint must be a whole number from 0 (zone off) to '
                                      f'{oven_type.sv_max} °C.')
            if self.belt_hz is not None and not (
                    oven_type.belt_hz_min <= self.belt_hz <= oven_type.belt_hz_max):
                errors['belt_hz'] = (f'The belt speed must be {oven_type.belt_hz_min} to '
                                     f'{oven_type.belt_hz_max} Hz.')
        if errors:
            raise ValidationError(errors)


def run_log_path(instance, filename):
    return f'reflow_runs/{instance.oven_id}/{instance.run_uuid}.csv'


class ReflowRun(models.Model):
    """One run, uploaded by an oven after it ended."""

    STARTED_FROM_CHOICES = [('KIOSK', 'Touchscreen'), ('LAN', 'Browser'), ('CLI', 'Command line')]
    END_REASON_CHOICES = [('STOPPED', 'Stopped'), ('FAULT', 'Fault'), ('NO_UI', 'No open UI')]

    oven = models.ForeignKey(Oven, on_delete=models.PROTECT, related_name='runs')
    # Made by the oven, so that a repeated upload is recognised.
    run_uuid = models.UUIDField()
    # Null for a run of a draft that was never saved as a version.
    settings_version = models.ForeignKey(OvenSettingsVersion, on_delete=models.PROTECT,
                                         null=True, blank=True, related_name='runs')
    # The target that the probe passes are judged against. Kept here as well, because a run of
    # an unsaved draft has no settings_version. Null if the profile is gone.
    profile_version = models.ForeignKey(ReflowProfileVersion, on_delete=models.PROTECT,
                                        null=True, blank=True, related_name='runs')
    # What actually ran, see schemas.SnapshotSchema.
    settings_snapshot = models.JSONField()
    operator = models.ForeignKey(django_settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='+')
    operator_email = models.EmailField(blank=True)   # kept if the user is deleted
    started_from = models.CharField(max_length=10, choices=STARTED_FROM_CHOICES)
    heat_on_dt = models.DateTimeField('heat on')
    ready_dt = models.DateTimeField('first ready', null=True, blank=True)
    heat_off_dt = models.DateTimeField('heat off')
    end_reason = models.CharField(max_length=10, choices=END_REASON_CHOICES)
    fault_reason = models.CharField(max_length=255, blank=True)
    bus_misses = models.PositiveIntegerField(default=0)
    log_file = models.FileField(upload_to=run_log_path)     # staff only, see conf/media.py
    uploaded_dt = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-heat_on_dt']
        constraints = [
            models.UniqueConstraint(fields=['oven', 'run_uuid'], name='unique_reflow_run_per_oven'),
        ]

    def __str__(self):
        return f'{self.oven} {self.heat_on_dt:%Y-%m-%d %H:%M}'

    def clean(self):
        errors = {}
        if self.heat_on_dt and self.heat_off_dt:
            if self.heat_off_dt < self.heat_on_dt:
                errors['heat_off_dt'] = 'Heat off is before heat on.'
            elif self.ready_dt and not self.heat_on_dt <= self.ready_dt <= self.heat_off_dt:
                errors['ready_dt'] = 'The oven must be ready between heat on and heat off.'
        if errors:
            raise ValidationError(errors)


class ProbePass(models.Model):
    """A pass of the temperature probe through the oven that the operator chose to save, with
    the measures of OpenTorch's profile_report.py. A measure is null if the trace didn't have
    it (e.g. it never reached liquidus)."""

    run = models.ForeignKey(ReflowRun, on_delete=models.CASCADE, related_name='passes')
    order = models.PositiveSmallIntegerField(default=0)
    start_s = models.PositiveIntegerField('start in the run log (s)')
    end_s = models.PositiveIntegerField('end in the run log (s)')
    revision = models.PositiveSmallIntegerField('draft revision', null=True, blank=True)
    ramp_avg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    ramp_max = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    soak_s = models.PositiveSmallIntegerField(null=True, blank=True)
    tal_s = models.PositiveSmallIntegerField(null=True, blank=True)
    peak_c = models.PositiveSmallIntegerField(null=True, blank=True)
    t40_to_peak_s = models.PositiveSmallIntegerField(null=True, blank=True)
    cool_max = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    in_window = models.PositiveSmallIntegerField('measures inside the window')
    checks = models.PositiveSmallIntegerField('measures checked')

    class Meta:
        ordering = ['order']
        verbose_name_plural = 'probe passes'

    def __str__(self):
        return f'{self.run} pass {self.order}'

    def clean(self):
        errors = {}
        if self.start_s is not None and self.end_s is not None and self.end_s <= self.start_s:
            errors['end_s'] = 'The pass must end after it starts.'
        if self.in_window is not None and self.checks is not None and self.in_window > self.checks:
            errors['in_window'] = 'More measures inside the window than were checked.'
        if errors:
            raise ValidationError(errors)
