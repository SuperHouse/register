# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import secrets

from django.conf import settings as django_settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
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


def _curve_temp(phase):
    return models.PositiveSmallIntegerField(f'{phase} temperature (°C)', validators=[MaxValueValidator(400)])


def _curve_time(phase):
    return models.PositiveSmallIntegerField(f'{phase} time (s)', validators=[MaxValueValidator(3600)])


def _crossing(before, after, temp_c):
    """When the straight line between two (time_s, temp_c) points is at temp_c."""
    (t0, c0), (t1, c1) = before, after
    return t0 + (temp_c - c0) * (t1 - t0) / (c1 - c0)


class ReflowProfile(models.Model):
    """A solder paste with its target curve, the same for every oven. The board is at START_C at
    0 s, then goes in a straight line to the temperature at the end of each phase. Times count
    from the start."""

    START_C = 25
    PHASES = ['heat', 'soak', 'spike', 'cool']
    CURVE_FIELDS = [f'{phase}_{unit}' for phase in PHASES for unit in ('c', 's')]

    name = models.CharField(max_length=100, unique=True)
    paste = models.CharField(max_length=100)
    alloy = models.CharField(max_length=50)
    liquidus_c = models.PositiveSmallIntegerField('liquidus (°C)')
    heat_c = _curve_temp('heat')
    heat_s = _curve_time('heat')
    soak_c = _curve_temp('soak')
    soak_s = _curve_time('soak')
    spike_c = _curve_temp('spike')
    spike_s = _curve_time('spike')
    cool_c = _curve_temp('cool')
    cool_s = _curve_time('cool')
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def clean(self):
        if any(getattr(self, f) is None for f in self.CURVE_FIELDS):
            return      # each empty field has its own error
        errors = {}
        before = 0
        for phase in self.PHASES:
            time_s = getattr(self, f'{phase}_s')
            if time_s <= before:
                errors[f'{phase}_s'] = f'This must be later than {before} s.'
            before = time_s
        if self.heat_c <= self.START_C:
            errors['heat_c'] = f'This must be above the start, {self.START_C} °C.'
        if self.spike_c <= max(self.heat_c, self.soak_c, self.cool_c):
            errors['spike_c'] = 'The spike must be the highest temperature.'
        if errors:
            raise ValidationError(errors)

    @property
    def points(self):
        """The curve as the pages and the API give it: the start, then the end of each phase."""
        return [{'phase': 'START', 'time_s': 0, 'temp_c': self.START_C}] + [
            {'phase': phase.upper(), 'time_s': getattr(self, f'{phase}_s'), 'temp_c': getattr(self, f'{phase}_c')}
            for phase in self.PHASES]

    def targets(self):
        """What a probe pass measures if the board follows the curve, by ProbePass field. None =
        this curve does not have it."""
        start, heat, soak, spike, cool = line = [(p['time_s'], p['temp_c']) for p in self.points]
        rise = line[:4]

        def reached(temp_c):
            for before, after in zip(rise, rise[1:]):
                if before[1] < temp_c <= after[1]:
                    return _crossing(before, after, temp_c)

        t40, molten = reached(40), reached(self.liquidus_c)
        tal_s = None
        if molten is not None:
            # A curve that ends above liquidus is counted to its end.
            set_s = _crossing(spike, cool, self.liquidus_c) if cool[1] < self.liquidus_c else cool[0]
            tal_s = round(set_s - molten)
        return {
            'peak_c': spike[1],
            'tal_s': tal_s,
            't40_to_peak_s': None if t40 is None else round(spike[0] - t40),
            'soak_s': soak[0] - heat[0] if soak[1] > heat[1] else None,
            'ramp_avg': round((heat[1] - 40) / (heat[0] - t40), 2) if heat[1] > 40 else None,
            'ramp_max': round(max((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(rise, rise[1:])), 2),
            'cool_max': round((spike[1] - cool[1]) / (cool[0] - spike[0]), 2),
        }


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
        fork, so it needs `zone_svs` and `belt_hz` in `values`."""
        latest = self.latest_version
        if latest is not None and latest.is_draft():
            return latest
        if latest is not None:
            values = {'based_on': latest, 'zone_svs': list(latest.zone_svs), 'belt_hz': latest.belt_hz}
        return OvenSettingsVersion.objects.create(
            settings=self, version=latest.version + 1 if latest else 1, status=Version.DRAFT,
            source=OvenSettingsVersion.REGISTER, created_by_user=user, **values)


class OvenSettingsVersion(Version):
    """One version of the zone setpoints and belt speed."""

    REGISTER = 'REGISTER'
    OVEN = 'OVEN'
    SOURCE_CHOICES = [(REGISTER, 'Register'), (OVEN, 'Oven')]

    settings = models.ForeignKey(OvenSettings, on_delete=models.CASCADE, related_name='versions')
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


def session_log_path(instance, filename):
    return f'reflow_sessions/{instance.oven_id}/{instance.session_uuid}.csv'


run_log_path = session_log_path     # the name that migration 0001 uses


class ReflowSession(models.Model):
    """One session, uploaded by an oven after it ended."""

    STARTED_FROM_CHOICES = [('KIOSK', 'Touchscreen'), ('LAN', 'Browser'), ('CLI', 'Command line')]
    END_REASON_CHOICES = [('STOPPED', 'Stopped'), ('FAULT', 'Fault'), ('NO_UI', 'No open UI')]

    oven = models.ForeignKey(Oven, on_delete=models.PROTECT, related_name='sessions')
    # Made by the oven, so that a repeated upload is recognised.
    session_uuid = models.UUIDField()
    # Null for a session of a draft that was never saved as a version.
    settings_version = models.ForeignKey(OvenSettingsVersion, on_delete=models.PROTECT,
                                         null=True, blank=True, related_name='sessions')
    # The probe passes are compared with its curve. Kept here as well, because a session of an unsaved
    # draft has no settings_version. Null if the profile was deleted before the upload.
    profile = models.ForeignKey(ReflowProfile, on_delete=models.PROTECT,
                                null=True, blank=True, related_name='sessions')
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
    log_file = models.FileField(upload_to=session_log_path)     # staff only, see conf/media.py
    uploaded_dt = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-heat_on_dt']
        constraints = [
            models.UniqueConstraint(fields=['oven', 'session_uuid'], name='unique_reflow_session_per_oven'),
        ]

    def __str__(self):
        return f'{self.oven} {self.heat_on_dt:%Y-%m-%d %H:%M}'

    @property
    def heating_min(self):
        return round((self.heat_off_dt - self.heat_on_dt).total_seconds() / 60)

    @property
    def ready_min(self):
        """Minutes from heat-on to READY, or None if it was never ready."""
        return round((self.ready_dt - self.heat_on_dt).total_seconds() / 60) if self.ready_dt else None

    def zone_grid(self):
        """The setpoints at heat-on in the oven's layout, or None if the oven has since been
        changed to a type with other zones."""
        svs, oven_type = self.settings_snapshot.get('zone_svs', []), self.oven.oven_type
        return oven_type.zone_grid(svs) if len(svs) == oven_type.zone_count else None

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

    session = models.ForeignKey(ReflowSession, on_delete=models.CASCADE, related_name='passes')
    order = models.PositiveSmallIntegerField(default=0)
    start_s = models.PositiveIntegerField('start in the session log (s)')
    end_s = models.PositiveIntegerField('end in the session log (s)')
    revision = models.PositiveSmallIntegerField('draft revision', null=True, blank=True)
    ramp_avg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    ramp_max = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    soak_s = models.PositiveSmallIntegerField(null=True, blank=True)
    tal_s = models.PositiveSmallIntegerField(null=True, blank=True)
    peak_c = models.PositiveSmallIntegerField(null=True, blank=True)
    t40_to_peak_s = models.PositiveSmallIntegerField(null=True, blank=True)
    cool_max = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)

    # How the session page shows them: label, unit and field. ReflowProfile.targets() has the
    # target for each.
    MEASURES = [
        ('Peak', '°C', 'peak_c'),
        ('Time above liquidus', 's', 'tal_s'),
        ('40 °C to peak', 's', 't40_to_peak_s'),
        ('Soak time', 's', 'soak_s'),
        ('Average ramp, 40 °C to soak', '°C/s', 'ramp_avg'),
        ('Steepest ramp', '°C/s', 'ramp_max'),
        ('Steepest cooling', '°C/s', 'cool_max'),
    ]

    class Meta:
        ordering = ['order']
        verbose_name_plural = 'probe passes'

    def __str__(self):
        return f'{self.session} pass {self.order}'

    def clean(self):
        if self.start_s is not None and self.end_s is not None and self.end_s <= self.start_s:
            raise ValidationError({'end_s': 'The pass must end after it starts.'})
