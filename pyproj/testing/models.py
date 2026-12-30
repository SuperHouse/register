# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import os
import secrets
from decimal import Decimal

from django.db import models
from django.utils import timezone

from device.models import Design


class Tester(models.Model):
    """A physical Testomatic chassis that can be set up to test different board types."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    name = models.CharField(max_length=100)
    version = models.CharField(max_length=20, blank=True)
    notes = models.TextField(null=True, blank=True)
    api_key = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} v{self.version}' if self.version else self.name

    def regenerate_api_key(self):
        self.api_key = secrets.token_urlsafe(32)
        self.save(update_fields=['api_key'])
        return self.api_key


class TestModuleType(models.Model):
    """An abstract definition of a test module; may suit multiple designs (e.g. a revised
    design with unchanged test point locations can reuse the same module type)."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    name = models.CharField(max_length=100)
    version = models.CharField(max_length=20, blank=True)
    compatible_designs = models.ManyToManyField(Design, blank=True, related_name='test_module_types')

    class Meta:
        ordering = ['name', 'version']

    def __str__(self):
        return f'{self.name} v{self.version}' if self.version else self.name


class TestModule(models.Model):
    """A physical test module (an instance of a TestModuleType) inserted into a Testomatic
    chassis to customise it for a specific target Device Under Test."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    module_type = models.ForeignKey(TestModuleType, on_delete=models.PROTECT, related_name='modules')
    notes = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ['module_type__name', 'module_type__version', 'pk']

    def __str__(self):
        return f'#{self.pk} {self.module_type}'


class TestSuite(models.Model):
    """One version of a Design's Test Suite (issue #101) - an ordered list of TestSteps.
    Every Design has at most one *draft* Test Suite at a time (the highest-`version` row for
    that design, when its `status` is DRAFT) - freely editable in place - plus zero or more
    *saved* rows, which are immutable historical records. The highest-`version` SAVED row (i.e.
    the one with no draft above it, or the newest one if there is a draft) is the *current*
    version - what a future Testomatic tester would be given to run (issue #110).

    A design with no rows at all has never had a step added. The very first step added to a
    design creates version 1 as a DRAFT (see `testing.views._get_or_create_draft_suite`).
    Editing/deleting/reordering a step, or adding a new one, always applies to the draft: if
    the highest version is already a draft, it's edited directly; if it's SAVED (nothing
    changed since the last save), a new draft is forked from it first (copying its steps -
    see `testing.views._fork_draft`), so a SAVED version's content can never change retroactively
    once created - this is the fix for issue #110's "same version number can mean two different
    things" problem. "Save as New Version" (`testing.views.test_suite_save_new_version`) simply
    flips the current draft's own status to SAVED in place, rather than copying it to yet another
    row - the copy-forward now happens lazily, on the *next* edit, instead of unconditionally
    at save time. Hardware revisioning lives on Design (hw_version, unique with sku), not on
    individual Devices, so a suite is scoped to a Design rather than to one physical serialized
    board."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    DRAFT = 'DRAFT'
    SAVED = 'SAVED'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (SAVED, 'Saved')]

    design = models.ForeignKey(Design, on_delete=models.CASCADE, related_name='test_suites')
    version = models.PositiveIntegerField(default=1)
    # Defaults to SAVED (immutable) since that's the safe assumption for any row created
    # without explicitly opting into draft semantics; the views that actually create drafts
    # (_get_or_create_draft_suite/_fork_draft) always pass status=DRAFT explicitly.
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=SAVED)
    notes = models.TextField(null=True, blank=True)
    created_dt = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['design', '-version']
        constraints = [
            models.UniqueConstraint(fields=['design', 'version'], name='unique_design_test_suite_version'),
        ]

    def __str__(self):
        return f'{self.design} Test Suite v{self.version}'

    def is_draft(self):
        return self.status == self.DRAFT


class ManualCheck(models.Model):
    """A single manual check item within a TestSuite (issue #112) - a plain checklist entry,
    examined in order (`Meta.ordering = ['order']`) alongside, but independently of, the
    suite's TestSteps. Unlike TestStep it has no type/config polymorphism, just a line of
    text - so it needs none of TestStep's JSONField/schema_version machinery. Shares the same
    suite/order/draft-fork versioning mechanics as TestStep (see TestSuite's docstring and
    `testing.views._fork_draft`), so editing either list puts the suite into draft mode the
    same way and both are carried forward together whenever a new draft is forked."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name='manual_checks')
    order = models.PositiveIntegerField(default=0)
    text = models.CharField(max_length=255)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return self.text

    def get_color(self):
        """Manual checks have no type/colour of their own (issue #112); issue #113 asks that
        every item be outlined in the same colour as the Operator Intervention step type,
        since a manual check is conceptually the same kind of thing - something a human does
        or verifies rather than an automated reading. Read from TestStep.STEP_TYPE_COLORS
        (referenced by name here since TestStep is defined later in this module) rather than
        duplicating the hex value, so the two stay in sync if that colour is ever changed."""
        return TestStep.STEP_TYPE_COLORS[TestStep.OPERATOR_INTERVENTION]


class TestStep(models.Model):
    """A single step within a TestSuite, executed/examined in order (issue #101) - conceptually
    similar to a firewall rule list. Each step has a fixed type (below) with its own
    type-specific configuration fields, stored as JSON since the fields differ per type and
    this is the first genuinely polymorphic config shape in this codebase."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    DELAY = 'DELAY'
    UPLOAD_FIRMWARE_AVRDUDE = 'UPLOAD_FIRMWARE_AVRDUDE'
    UPLOAD_FIRMWARE_ESPTOOL = 'UPLOAD_FIRMWARE_ESPTOOL'
    UPLOAD_FIRMWARE_OPENOCD = 'UPLOAD_FIRMWARE_OPENOCD'
    UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER = 'UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER'
    BEEP = 'BEEP'
    READ_RAIL_VOLTAGE = 'READ_RAIL_VOLTAGE'
    READ_RAIL_CURRENT = 'READ_RAIL_CURRENT'
    READ_SENSED_VOLTAGE = 'READ_SENSED_VOLTAGE'
    CONTROL_POWER_RAIL = 'CONTROL_POWER_RAIL'
    PYTHON = 'PYTHON'
    IOMOD_ANALOG_READ = 'IOMOD_ANALOG_READ'
    IOMOD_DIGITAL_READ = 'IOMOD_DIGITAL_READ'
    IOMOD_DIGITAL_WRITE = 'IOMOD_DIGITAL_WRITE'
    IOMOD_ANALOG_WRITE = 'IOMOD_ANALOG_WRITE'
    LED_SPECTRAL_READING = 'LED_SPECTRAL_READING'
    OPERATOR_INTERVENTION = 'OPERATOR_INTERVENTION'
    STEP_TYPE_CHOICES = [
        (DELAY, 'Delay'),
        (UPLOAD_FIRMWARE_AVRDUDE, 'Upload Firmware (avrdude)'),
        (UPLOAD_FIRMWARE_ESPTOOL, 'Upload Firmware (esptool.py)'),
        (UPLOAD_FIRMWARE_OPENOCD, 'Upload Firmware (OpenOCD)'),
        (UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER, 'Upload Firmware (STM32CubeProgrammer)'),
        (BEEP, 'Beep'),
        (READ_RAIL_VOLTAGE, 'Read Rail Voltage'),
        (READ_RAIL_CURRENT, 'Read Rail Current'),
        (READ_SENSED_VOLTAGE, 'Read Sensed Voltage'),
        (CONTROL_POWER_RAIL, 'Control Power Rail'),
        (PYTHON, 'Python'),
        (IOMOD_ANALOG_READ, 'IOMOD Analog Read'),
        (IOMOD_DIGITAL_READ, 'IOMOD Digital Read'),
        (IOMOD_DIGITAL_WRITE, 'IOMOD Digital Write'),
        (IOMOD_ANALOG_WRITE, 'IOMOD Analog Write'),
        (LED_SPECTRAL_READING, 'LED Spectral Reading'),
        (OPERATOR_INTERVENTION, 'Operator Intervention'),
    ]
    # Alphabetical-by-label rendering of the above, computed once rather than hand-sorted, so
    # this stays correct as more step types are added later without anyone remembering to
    # re-order STEP_TYPE_CHOICES itself. Used by the "Add" step-type dropdown and the step
    # edit page's Type dropdown; STEP_TYPE_CHOICES itself (definition order) still backs the
    # model field's `choices=` and the admin.
    STEP_TYPE_CHOICES_ALPHABETICAL = sorted(STEP_TYPE_CHOICES, key=lambda choice: choice[1])
    # Fixed per-type colour coding for the step's box header (issue #101) - types are
    # predefined by this codebase, not user-created rows, so (unlike ProductionStage.color)
    # there's no per-instance colour picker. The 4 UPLOAD_FIRMWARE_* types (issue #121) all
    # share one colour rather than getting one each - they're alternative methods for the same
    # part of the workflow (uploading firmware), not unrelated concerns, so keeping one colour
    # keeps that grouping visible instead of the palette gaining a new hue per upload tool.
    STEP_TYPE_COLORS = {
        DELAY: '#6c757d',
        UPLOAD_FIRMWARE_AVRDUDE: '#0d6efd',
        UPLOAD_FIRMWARE_ESPTOOL: '#0d6efd',
        UPLOAD_FIRMWARE_OPENOCD: '#0d6efd',
        UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER: '#0d6efd',
        BEEP: '#fd7e14',
        READ_RAIL_VOLTAGE: '#198754',
        READ_RAIL_CURRENT: '#20c997',
        # register#173: a darker green next to READ_RAIL_VOLTAGE, since both measure a voltage.
        READ_SENSED_VOLTAGE: '#146c43',
        CONTROL_POWER_RAIL: '#dc3545',
        PYTHON: '#6f42c1',
        IOMOD_DIGITAL_READ: '#0dcaf0',
        IOMOD_ANALOG_READ: '#0aa2c0',
        IOMOD_DIGITAL_WRITE: '#d63384',
        IOMOD_ANALOG_WRITE: '#ad1457',
        LED_SPECTRAL_READING: '#ffc107',
        OPERATOR_INTERVENTION: '#6610f2',
    }
    # issue #123/#126: step types whose result adds nothing useful to a printed Test Docket -
    # a rig action or a bare "ok" with no measured value - so a freshly-added step of one of
    # these types defaults to include_on_docket=False rather than the model field's own
    # default=True. Used only at creation time (views.test_step_add); it's a starting point
    # the operator can still override per step, not an enforced rule - existing steps aren't
    # touched when this set changes.
    DOCKET_DEFAULT_OFF_STEP_TYPES = {
        DELAY,
        BEEP,
        CONTROL_POWER_RAIL,
        IOMOD_ANALOG_WRITE,
        IOMOD_DIGITAL_WRITE,
    }
    # Placeholder rail names until this project integrates with Testomatic, which defines
    # power rails more fully.
    POWER_RAIL_CHOICES = [('3.3V', '3.3V'), ('5V', '5V'), ('12V', '12V')]
    # Placeholder IOMOD identifiers/pin numbers (issues #105-#108), same "hardcoded list
    # pending Testomatic integration" convention as POWER_RAIL_CHOICES above.
    IOMOD_CHOICES = [(letter, letter) for letter in 'ABCDEFG']
    IOMOD_PIN_CHOICES = [(str(n), str(n)) for n in range(8)]
    BINARY_CHOICES = [('0', '0'), ('1', '1')]
    # Placeholder connection-interface list for STM32CubeProgrammer (issue #121), same
    # "hardcoded list pending Testomatic integration" convention as POWER_RAIL_CHOICES above.
    STM32_CONNECTION_INTERFACE_CHOICES = [
        ('SWD', 'SWD'),
        ('JTAG', 'JTAG'),
        ('UART', 'UART'),
        ('USB_DFU', 'USB DFU'),
    ]
    RAIL_ACTION_ON = 'ON'
    RAIL_ACTION_OFF = 'OFF'
    RAIL_ACTION_CHOICES = [(RAIL_ACTION_ON, 'Turn On'), (RAIL_ACTION_OFF, 'Turn Off')]

    # Bumped whenever a step type's config shape changes; stored as a "schema_version" key
    # inside config itself (not just as a DB column) so it survives being exported/read
    # standalone by an external consumer, per issue #101's "enable programmatic
    # generation/modification via external scripts" requirement.
    CONFIG_SCHEMA_VERSION = 1

    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name='steps')
    order = models.PositiveIntegerField(default=0)
    # max_length=40: the longest current choice, UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER, is 35
    # characters - bumped from 32 (issue #121) with headroom for a future longer type.
    step_type = models.CharField(max_length=40, choices=STEP_TYPE_CHOICES)
    name = models.CharField(max_length=100)
    abort_on_fail = models.BooleanField(default=False)
    # issue #123: lets a step (e.g. DELAY) still run and be recorded without cluttering the
    # printed Test Docket. A step that fails is always printed regardless of this value - see
    # testomatic-ui's docket.py.
    include_on_docket = models.BooleanField(default=True)
    config = models.JSONField(default=dict, blank=True)
    # register#127: free-text guidance shown to the operator when this step fails - e.g. which
    # part of the board to examine. Applies to every step type (not just firmware uploads, unlike
    # TestStepAsset above), so it's a plain field on TestStep itself rather than living in
    # `config` - it's display-only, never read by an executor, so it doesn't need config's
    # polymorphic/schema_version machinery.
    diagnostic_note = models.TextField(blank=True)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f'{self.get_step_type_display()}: {self.name}'

    def get_color(self):
        return self.STEP_TYPE_COLORS.get(self.step_type, '#6c757d')

    def get_config_summary(self):
        """A short human-readable rendering of this step's config, for the suite edit page's
        second row (issue #101's "2 rows in a bordered box" layout)."""
        c = self.config
        if self.step_type == self.DELAY:
            return f"{c.get('delay_ms', '?')} ms"
        if self.step_type == self.UPLOAD_FIRMWARE_AVRDUDE:
            return f"{c.get('mcu', '?')} via {c.get('port', '?')} — {c.get('firmware_file', '?')}"
        if self.step_type == self.UPLOAD_FIRMWARE_ESPTOOL:
            return f"{c.get('chip', '?')} via {c.get('port', '?')} — {len(c.get('images', []))} image(s)"
        if self.step_type == self.UPLOAD_FIRMWARE_OPENOCD:
            return f"{c.get('target_config', '?')} via {c.get('interface_config', '?')} — {c.get('firmware_file', '?')}"
        if self.step_type == self.UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER:
            return f"{c.get('connection_interface', '?')} — {c.get('firmware_file', '?')}"
        if self.step_type == self.BEEP:
            return f"{c.get('count', 1)} × {c.get('duration_ms', '?')} ms"
        if self.step_type == self.READ_RAIL_VOLTAGE:
            return f"{c.get('rail', '?')}: {c.get('min_v', '?')}–{c.get('max_v', '?')} V"
        if self.step_type == self.READ_RAIL_CURRENT:
            return f"{c.get('rail', '?')}: {c.get('min_ma', '?')}–{c.get('max_ma', '?')} mA"
        if self.step_type == self.READ_SENSED_VOLTAGE:
            return (
                f"IOMOD {c.get('iomod', '?')} Pin {c.get('pin', '?')} via "
                f"{self._ohms_summary(c.get('r_upper_ohms'))}/{self._ohms_summary(c.get('r_lower_ohms'))}: "
                f"{c.get('min_v', '?')}–{c.get('max_v', '?')} V"
            )
        if self.step_type == self.CONTROL_POWER_RAIL:
            return f"{c.get('rail', '?')}: {c.get('action', '?')}"
        if self.step_type == self.PYTHON:
            return self._python_code_summary(c.get('python_code', ''))
        if self.step_type == self.IOMOD_ANALOG_READ:
            return f"IOMOD {c.get('iomod', '?')} Pin {c.get('pin', '?')}: expect {self._range_summary(c.get('expect_min'), c.get('expect_max'))}"
        if self.step_type == self.IOMOD_DIGITAL_READ:
            return f"IOMOD {c.get('iomod', '?')} Pin {c.get('pin', '?')}: expect {c.get('expect', '?')}"
        if self.step_type == self.IOMOD_DIGITAL_WRITE:
            return f"IOMOD {c.get('iomod', '?')} Pin {c.get('pin', '?')}: write {c.get('digital_write', '?')}"
        if self.step_type == self.IOMOD_ANALOG_WRITE:
            return f"IOMOD {c.get('iomod', '?')} Pin {c.get('pin', '?')}: write {c.get('analog_write', '?')}"
        if self.step_type == self.LED_SPECTRAL_READING:
            mux = f"MUX {c.get('mux_addr')}:{c.get('mux_chan', '?')} " if c.get('mux_addr') else ''
            return (
                f"{mux}I2C {c.get('i2c_addr', '?')} — "
                f"R {self._range_summary(c.get('r_min'), c.get('r_max'))}, "
                f"G {self._range_summary(c.get('g_min'), c.get('g_max'))}, "
                f"B {self._range_summary(c.get('b_min'), c.get('b_max'))}, "
                f"Lux {self._range_summary(c.get('lux_min'), c.get('lux_max'))}, "
                f"IR {self._range_summary(c.get('ir_min'), c.get('ir_max'))}"
            )
        if self.step_type == self.OPERATOR_INTERVENTION:
            return self._truncate(c.get('message', ''), 80) or 'No message'
        return ''

    @staticmethod
    def _truncate(text, max_len):
        text = text.strip()
        if len(text) > max_len:
            return text[:max_len - 3] + '...'
        return text

    @staticmethod
    def _ohms_summary(ohms):
        """A resistor value in the usual short form for a config summary, e.g. 20000 -> "20k",
        4700 -> "4.7k", 470 -> "470", 1000000 -> "1M" (register#173)."""
        if ohms is None:
            return '?'
        for divisor, suffix in ((1_000_000, 'M'), (1_000, 'k')):
            if ohms >= divisor:
                return f'{ohms / divisor:g}{suffix}'
        return f'{ohms:g}'

    @staticmethod
    def _range_summary(lo, hi):
        """Renders an optional (min, max) bound pair for the config summary - either bound
        may be absent ("or null", issue #105), meaning that side is unconstrained."""
        if lo is not None and hi is not None:
            return f"{lo}–{hi}"
        if lo is not None:
            return f"≥{lo}"
        if hi is not None:
            return f"≤{hi}"
        return 'any'

    @staticmethod
    def _python_code_summary(code):
        """A one-line rendering of a Python step's code for the config summary row, which is
        shared with the delete-confirm and frozen version-history pages and isn't built to
        hold a multi-line code block (issue #104)."""
        lines = [line for line in code.splitlines() if line.strip()]
        if not lines:
            return 'No code'
        first = lines[0].strip()
        if len(first) > 60:
            first = first[:57] + '...'
        remaining = len(lines) - 1
        if remaining:
            return f"{first} (+{remaining} more line{'s' if remaining != 1 else ''})"
        return first


def test_step_asset_upload_path(instance, filename):
    return f'test_step_assets/{instance.step_id}/{filename}'


class TestStepAsset(models.Model):
    """A binary file attached to a firmware-upload TestStep (issue #121 follow-up) - the actual
    bytes a step's config names by filename (`config['firmware_file']` for the 3 single-file
    upload types, or one entry in `config['images']` for UPLOAD_FIRMWARE_ESPTOOL). Scoped to the
    step rather than the suite, so file management lives in the same place as the rest of that
    step's configuration; `testing.views._sync_upload_firmware_config()` is the only place that
    writes those config keys, derived from whichever TestStepAsset rows exist for the step.

    `address`/`order` are only meaningful for UPLOAD_FIRMWARE_ESPTOOL, which can have more than
    one image, each at its own flash address - same "field only meaningful for certain contexts"
    convention as e.g. erp.PartsOrderLine.design (JLCPCB-only). Display order has no functional
    meaning of its own (an image's address determines behaviour, not its position), so there's
    no drag-and-drop reordering for these, unlike TestStep/ManualCheck order."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    step = models.ForeignKey(TestStep, on_delete=models.CASCADE, related_name='assets')
    file = models.FileField(upload_to=test_step_asset_upload_path)
    address = models.CharField(max_length=32, blank=True)
    order = models.PositiveIntegerField(default=0)
    uploaded_dt = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['order', 'pk']

    def __str__(self):
        return f'{self.step}: {self.filename}'

    @property
    def filename(self):
        return os.path.basename(self.file.name)


def test_step_diagnostic_image_upload_path(instance, filename):
    return f'test_step_diagnostic_images/{instance.step_id}/{filename}'


class TestStepDiagnosticImage(models.Model):
    """An image attached to a TestStep's diagnostic guidance (register#127) - e.g. a board
    photo with the area to check highlighted, shown to the operator alongside
    `TestStep.diagnostic_note` when this step fails. A separate model from TestStepAsset rather
    than an extension of it: diagnostic images apply to *every* step type (not just firmware
    uploads), there can be several per step, and they're for human display rather than something
    an executor reads by filename out of `config` - different enough concerns that folding them
    into TestStepAsset would overload what that model means.

    Unlike TestStepAsset, there's no cross-step flat-filename collision check here - the Test
    Suite Package stores these under a per-step `diagnostics/{step_id}/` folder (see
    testing.views.build_test_suite_package_response) rather than flat alongside firmware files,
    so two steps attaching same-named images can never collide."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    step = models.ForeignKey(TestStep, on_delete=models.CASCADE, related_name='diagnostic_images')
    image = models.ImageField(upload_to=test_step_diagnostic_image_upload_path)
    caption = models.CharField(max_length=255, blank=True)
    order = models.PositiveIntegerField(default=0)
    uploaded_dt = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['order', 'pk']

    def __str__(self):
        return f'{self.step}: {self.filename}'

    @property
    def filename(self):
        return os.path.basename(self.image.name)


class TestModuleTypeIOMOD(models.Model):
    """One IOMOD position on a TestModuleType (register#174). The Test Pin Carrier Board wiring
    of the type sets each IOMOD's VDD to 3.3V or 5V, the same for every physical TestModule of
    that type. A tester needs it: at the 2x ADC range the VDD limits the voltage the module can
    measure (testomatic-io#9), and the driver cannot read it.

    It also holds the type of IOMOD that the position needs (iomod_type). The API sends it to
    testers, which show it to the operator. A tester still selects the driver from the chip that
    it finds.

    A child model rather than a JSON field on TestModuleType, so that a position can later hold
    more, e.g. named sensed inputs with their dividers (register#173).

    "Not set" (vdd null) is kept separate from 3.3V: a tester uses 3.3V for a position that is
    not set, because that is safe, but the edit page shows which positions nobody has checked. A
    row exists only for a position with a type or a VDD; clearing both deletes the row."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    VDD_3V3 = Decimal('3.3')
    VDD_5V = Decimal('5.0')
    VDD_CHOICES = [(VDD_3V3, '3.3 V'), (VDD_5V, '5 V')]

    # The IOMOD designs in github.com/SuperHouse/IOMOD. testomatic-io has drivers for the
    # AD5593R and the MCP23008 only.
    IOMOD_TYPE_CHOICES = [
        ('AD5593R', 'AD5593R'),
        ('MCP23008', 'MCP23008'),
        ('MCP23S08', 'MCP23S08'),
        ('SERIAL_WOMBAT_8B', 'Serial Wombat 8B'),
    ]

    module_type = models.ForeignKey(TestModuleType, on_delete=models.CASCADE, related_name='iomods')
    # The same choices as a Test Step's IOMOD, so one change to TestStep.IOMOD_CHOICES (A-G for
    # the current chassis) updates both.
    position = models.CharField(max_length=1, choices=TestStep.IOMOD_CHOICES)
    iomod_type = models.CharField(max_length=20, choices=IOMOD_TYPE_CHOICES, blank=True)
    vdd = models.DecimalField(max_digits=2, decimal_places=1, choices=VDD_CHOICES, null=True, blank=True)

    class Meta:
        ordering = ['module_type', 'position']
        constraints = [
            models.UniqueConstraint(fields=['module_type', 'position'], name='unique_module_type_iomod_position'),
        ]

    def __str__(self):
        return f'{self.module_type} IOMOD {self.summary}'

    @property
    def summary(self):
        """For example "B: AD5593R 5 V", with only the values that are set."""
        values = [self.get_iomod_type_display(), self.get_vdd_display() if self.vdd is not None else '']
        return f'{self.position}: {" ".join(value for value in values if value) or "not set"}'
