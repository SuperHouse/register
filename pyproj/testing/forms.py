# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import ast
from decimal import Decimal

from django import forms
from django.core.validators import RegexValidator

from device.models import Design
from .models import (
    ManualCheck, Tester, TestModule, TestModuleType, TestModuleTypeIOMOD, TestStep, TestStepAsset,
    TestStepDiagnosticImage,
)

# Used by the LED Spectral Reading step's MUX Addr/I2C Addr fields (issue #109) - a bare hex
# string, with or without a "0x"/"0X" prefix.
hex_address_validator = RegexValidator(
    regex=r'^(0[xX])?[0-9A-Fa-f]+$', message='Enter a hex value, e.g. 70 or 0x70.',
)


class DesignChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.client.company_name} {obj.sku}: {obj.name} v{obj.hw_version}'


class TesterForm(forms.ModelForm):
    class Meta:
        model = Tester
        fields = ['name', 'version', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'version': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class TestModuleTypeForm(forms.ModelForm):
    class Meta:
        model = TestModuleType
        fields = ['name', 'version']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'version': forms.TextInput(attrs={'class': 'form-control'}),
        }


class TestModuleTypeIOMODForm(forms.Form):
    """The IOMOD type and VDD of each IOMOD slot on a TestModuleType (register#174): two
    selections per position in TestStep.IOMOD_CHOICES, each with a "Not set" choice. See
    TestModuleTypeIOMOD for why a "not set" VDD is different from 3.3 V."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    NOT_SET = ''
    TYPE_CHOICES = [(NOT_SET, 'Not set')] + TestModuleTypeIOMOD.IOMOD_TYPE_CHOICES
    VDD_CHOICES = [(NOT_SET, 'Not set')] + [(str(value), label) for value, label in TestModuleTypeIOMOD.VDD_CHOICES]

    def __init__(self, *args, module_type, **kwargs):
        super().__init__(*args, **kwargs)
        current = {iomod.position: iomod for iomod in module_type.iomods.all()}
        for position, _label in TestStep.IOMOD_CHOICES:
            iomod = current.get(position)
            self.fields[f'type_{position}'] = forms.ChoiceField(
                label=f'Slot {position} type', required=False, choices=self.TYPE_CHOICES,
                initial=iomod.iomod_type if iomod else self.NOT_SET,
                widget=forms.Select(attrs={'class': 'form-select form-select-sm',
                                           'aria-label': f'Slot {position} type'}),
            )
            self.fields[f'vdd_{position}'] = forms.ChoiceField(
                label=f'Slot {position} voltage', required=False, choices=self.VDD_CHOICES,
                initial=str(iomod.vdd) if iomod and iomod.vdd is not None else self.NOT_SET,
                widget=forms.Select(attrs={'class': 'form-select form-select-sm',
                                           'aria-label': f'Slot {position} voltage'}),
            )

    def slots(self):
        """(position, type bound field, VDD bound field) in position order, for the template."""
        return [(position, self[f'type_{position}'], self[f'vdd_{position}'])
                for position, _label in TestStep.IOMOD_CHOICES]

    def cleaned_slots(self):
        """{position: {'iomod_type': str, 'vdd': Decimal or None}} for every position."""
        result = {}
        for position, _label in TestStep.IOMOD_CHOICES:
            vdd = self.cleaned_data[f'vdd_{position}']
            result[position] = {
                'iomod_type': self.cleaned_data[f'type_{position}'],
                'vdd': Decimal(vdd) if vdd else None,
            }
        return result


class TestModuleForm(forms.ModelForm):
    class Meta:
        model = TestModule
        fields = ['module_type', 'notes']
        widgets = {
            'module_type': forms.Select(attrs={'class': 'form-select'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class CompatibleDesignAddForm(forms.Form):
    design = DesignChoiceField(
        queryset=Design.objects.filter(obsolete=False).select_related('client').order_by(
            'client__company_name', 'sku', 'name', 'hw_version'
        ),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, module_type=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Designs already compatible with this module type aren't offered again.
        if module_type is not None:
            self.fields['design'].queryset = self.fields['design'].queryset.exclude(
                pk__in=module_type.compatible_designs.values_list('pk', flat=True)
            )


class CopyTestStepsFromForm(forms.Form):
    """Backs the "Copy Test Suite from:" control at the bottom of the current Test Suite
    page: appends another Design's current Test Suite's steps (including their config) onto
    this one - see testing.views.test_suite_copy_steps_from."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    source_design = DesignChoiceField(
        queryset=Design.objects.filter(obsolete=False).select_related('client').order_by(
            'client__company_name', 'sku', 'name', 'hw_version'
        ),
        label='Copy Test Suite from',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, exclude_design=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Copying a design's steps onto itself would just duplicate them - not offered.
        if exclude_design is not None:
            self.fields['source_design'].queryset = self.fields['source_design'].queryset.exclude(pk=exclude_design.pk)


class TestSuiteSaveNewVersionForm(forms.Form):
    """Backs the "Save as New Version" action: freezes the current version's steps as a
    historical record (optionally noting what's in it) and starts the next version as an
    editable copy - see TestSuite's docstring and testing.views.test_suite_save_new_version."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    notes = forms.CharField(
        required=False, label='Notes',
        help_text='Optional - what does this version represent? Shown in the version history.',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
    )


class ManualCheckForm(forms.ModelForm):
    """Covers ManualCheck's one field (issue #112) - used both for the inline "Add" row
    (unbound to any suite yet - testing.views.manual_check_add sets `suite`/`order` itself)
    and for editing an existing check (testing.views.manual_check_edit)."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    class Meta:
        model = ManualCheck
        fields = ['text']
        widgets = {
            'text': forms.TextInput(attrs={'class': 'form-control'}),
        }


class TestStepTypeAddForm(forms.Form):
    """Backs the suite edit page's drop-down + Add button for appending a new step of a
    chosen type (issue #101's suggested initial implementation, in place of a drag-and-drop
    palette)."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    step_type = forms.ChoiceField(choices=TestStep.STEP_TYPE_CHOICES_ALPHABETICAL, widget=forms.Select(attrs={'class': 'form-select'}))


class TestStepForm(forms.ModelForm):
    """A single form covering every step type's config fields; clean() picks out only the
    subset relevant to the selected step_type (see TYPE_FIELDS) and validates that type's
    required fields, rather than needing six separate forms/views per type. The template
    shows/hides each type's fieldset client-side based on the step_type dropdown."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    # Declared explicitly (rather than left to Meta/the model field) so its choices can be
    # alphabetical-by-label instead of TestStep.STEP_TYPE_CHOICES' definition order.
    step_type = forms.ChoiceField(choices=TestStep.STEP_TYPE_CHOICES_ALPHABETICAL,
                                   widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_step_type'}))

    delay_ms = forms.IntegerField(required=False, min_value=0, label='Delay (ms)',
                                   widget=forms.NumberInput(attrs={'class': 'form-control'}))

    # Firmware upload fields (issue #121 - split from one generic UPLOAD_FIRMWARE type into
    # 4 tool-specific types, since each tool needs its own parameters). `port` is shared by
    # whichever of the 4 types actually use it (see TYPE_FIELDS below); a live dropdown of
    # available serial ports isn't possible from this web app - it has no connection to the
    # physical Tester that would eventually run this step - so this is plain text for now
    # (issue #101 asked for a drop-down; flagged as a deliberate simplification rather than
    # silently reinterpreted). The actual firmware binary/binaries are handled entirely
    # outside this form, as TestStepAsset uploads on the step edit page (issue #121 follow-up)
    # - config['firmware_file']/config['images'] are derived from those uploads by
    # testing.views._sync_upload_firmware_config(), not typed here.
    port = forms.CharField(required=False, label='Serial Port / Device',
                            widget=forms.TextInput(attrs={'class': 'form-control'}))
    # Shared by avrdude/esptool.py - both take a baud rate for the upload connection.
    baud_rate = forms.IntegerField(required=False, min_value=0, label='Baud Rate',
                                    widget=forms.NumberInput(attrs={'class': 'form-control'}))
    # Shared by OpenOCD/STM32CubeProgrammer - the address to start flashing at, when the
    # tool/file doesn't already imply one. Reuses hex_address_validator, same "0x71"-style
    # hex text convention as the LED Spectral Reading fields below.
    flash_address = forms.CharField(required=False, label='Flash Address', validators=[hex_address_validator],
                                     widget=forms.TextInput(attrs={'class': 'form-control',
                                                                    'style': 'max-width: 150px;'}))

    # avrdude only. Free text, not a fixed choice list - avrdude has dozens of programmer
    # types (-c) and MCU signatures (-p), and both sets change as new hardware is added, so
    # (like `port` above) this is plain text for now rather than a guessed-at enum.
    programmer_type = forms.CharField(required=False, label='Programmer Type',
                                       widget=forms.TextInput(attrs={'class': 'form-control'}))
    mcu = forms.CharField(required=False, label='Target MCU',
                           widget=forms.TextInput(attrs={'class': 'form-control'}))

    # esptool.py only. Same "plain text, not a fixed choice list" reasoning as `mcu` above -
    # esptool.py's supported chip names grow over time.
    chip = forms.CharField(required=False, label='Chip',
                            widget=forms.TextInput(attrs={'class': 'form-control'}))

    # OpenOCD only. OpenOCD selects the debug probe/target through config files rather than a
    # serial port - `adapter_serial` optionally picks one specific probe when more than one is
    # attached.
    interface_config = forms.CharField(required=False, label='Interface Config File',
                                        widget=forms.TextInput(attrs={'class': 'form-control'}))
    target_config = forms.CharField(required=False, label='Target Config File',
                                     widget=forms.TextInput(attrs={'class': 'form-control'}))
    adapter_serial = forms.CharField(required=False, label='Adapter Serial',
                                      widget=forms.TextInput(attrs={'class': 'form-control'}))

    # STM32CubeProgrammer only. Its `-c port=` connection interface is a genuinely fixed,
    # small set (unlike avrdude's programmer types), so this is a real choice field - same
    # convention as `rail`/`action` above.
    connection_interface = forms.ChoiceField(required=False, label='Connection Interface',
                                              choices=TestStep.STM32_CONNECTION_INTERFACE_CHOICES,
                                              widget=forms.Select(attrs={'class': 'form-select'}))

    count = forms.IntegerField(required=False, min_value=1, initial=1, label='Count',
                                widget=forms.NumberInput(attrs={'class': 'form-control'}))
    duration_ms = forms.IntegerField(required=False, min_value=0, initial=100, label='Duration (ms)',
                                      widget=forms.NumberInput(attrs={'class': 'form-control'}))

    rail = forms.ChoiceField(required=False, choices=TestStep.POWER_RAIL_CHOICES,
                              widget=forms.Select(attrs={'class': 'form-select'}))
    min_v = forms.FloatField(required=False, label='Min V',
                              widget=forms.NumberInput(attrs={'class': 'form-control', 'step': 'any'}))
    max_v = forms.FloatField(required=False, label='Max V',
                              widget=forms.NumberInput(attrs={'class': 'form-control', 'step': 'any'}))
    # register#173: the voltage divider on the Test Pin Carrier Board in front of the IOMOD pin.
    r_upper_ohms = forms.IntegerField(
        required=False, min_value=1, label='Upper resistor (Ω)',
        help_text='Between the signal and the IOMOD pin.',
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    r_lower_ohms = forms.IntegerField(
        required=False, min_value=1, label='Lower resistor (Ω)',
        help_text='Between the IOMOD pin and ground.',
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    min_ma = forms.FloatField(required=False, label='Min mA',
                               widget=forms.NumberInput(attrs={'class': 'form-control', 'step': 'any'}))
    max_ma = forms.FloatField(required=False, label='Max mA',
                               widget=forms.NumberInput(attrs={'class': 'form-control', 'step': 'any'}))

    action = forms.ChoiceField(required=False, choices=TestStep.RAIL_ACTION_CHOICES, widget=forms.RadioSelect)

    python_code = forms.CharField(required=False, label='Python Code',
                                   widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 10,
                                                                 'style': 'font-family: monospace;'}))

    # Shared by all four IOMOD step types (issues #105-#108), same as `rail` above.
    iomod = forms.ChoiceField(required=False, label='IOMOD', choices=TestStep.IOMOD_CHOICES,
                               widget=forms.Select(attrs={'class': 'form-select'}))
    pin = forms.ChoiceField(required=False, label='Pin', choices=TestStep.IOMOD_PIN_CHOICES,
                             widget=forms.Select(attrs={'class': 'form-select'}))
    expect_min = forms.IntegerField(required=False, label='Expect Min',
                                     widget=forms.NumberInput(attrs={'class': 'form-control'}))
    expect_max = forms.IntegerField(required=False, label='Expect Max',
                                     widget=forms.NumberInput(attrs={'class': 'form-control'}))
    expect = forms.ChoiceField(required=False, label='Expect', choices=TestStep.BINARY_CHOICES,
                                widget=forms.RadioSelect)
    # Distinct field names/types for IOMOD Digital Write vs IOMOD Analog Write even though
    # both issues call this "Write" - one is a 0/1 radio pair, the other a free integer, so
    # they can't share a single form field.
    digital_write = forms.ChoiceField(required=False, label='Write', choices=TestStep.BINARY_CHOICES,
                                       widget=forms.RadioSelect)
    analog_write = forms.IntegerField(required=False, label='Write',
                                       widget=forms.NumberInput(attrs={'class': 'form-control'}))

    # LED Spectral Reading (issue #109). mux_chan reuses IOMOD_PIN_CHOICES - both are a plain
    # 0-7 selector, just for a different piece of hardware.
    # A placeholder, not an initial value: MUX Addr is genuinely optional (issue #109's "can
    # be null"), so this is shown greyed-out as a likely-value hint but is never part of the
    # submitted data unless the user actually types into the field, unlike i2c_addr's default
    # below (a real initial value, since I2C Addr is required and needs *some* value anyway).
    mux_addr = forms.CharField(required=False, label='MUX Addr', validators=[hex_address_validator],
                                widget=forms.TextInput(attrs={'class': 'form-control', 'style': 'max-width: 150px;',
                                                               'placeholder': '0x71'}))
    mux_chan = forms.ChoiceField(required=False, label='MUX Chan', choices=TestStep.IOMOD_PIN_CHOICES,
                                  widget=forms.Select(attrs={'class': 'form-select', 'style': 'max-width: 150px;'}))
    i2c_addr = forms.CharField(required=False, label='I2C Addr', initial='0x10', validators=[hex_address_validator],
                                widget=forms.TextInput(attrs={'class': 'form-control', 'style': 'max-width: 150px;'}))
    r_min = forms.IntegerField(required=False, label='RMin', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    r_max = forms.IntegerField(required=False, label='RMax', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    g_min = forms.IntegerField(required=False, label='GMin', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    g_max = forms.IntegerField(required=False, label='GMax', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    b_min = forms.IntegerField(required=False, label='BMin', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    b_max = forms.IntegerField(required=False, label='BMax', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    lux_min = forms.IntegerField(required=False, label='LuxMin', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    lux_max = forms.IntegerField(required=False, label='LuxMax', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    ir_min = forms.IntegerField(required=False, label='IRMin', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    ir_max = forms.IntegerField(required=False, label='IRMax', widget=forms.NumberInput(attrs={'class': 'form-control'}))

    message = forms.CharField(required=False, label='Message',
                               widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}))

    # Maps each step type to the config fields it actually uses (a subset of the fields
    # declared above): 'required' fields must be filled for that type; 'optional' fields are
    # included in config only when given (their absence lets a consumer apply its own
    # default, e.g. Beep's count defaulting to 1).
    TYPE_FIELDS = {
        TestStep.DELAY: {'required': ['delay_ms'], 'optional': []},
        # firmware_file/images aren't listed here any more (issue #121 follow-up) - they're
        # derived from TestStepAsset uploads (testing.views._sync_upload_firmware_config), not
        # typed through this form. A step missing its firmware is a soft "not yet attached"
        # state, not a validation error blocking these other fields from being saved.
        TestStep.UPLOAD_FIRMWARE_AVRDUDE: {
            'required': ['port', 'programmer_type', 'mcu'],
            'optional': ['baud_rate'],
        },
        TestStep.UPLOAD_FIRMWARE_ESPTOOL: {
            'required': ['port', 'chip'],
            'optional': ['baud_rate'],
        },
        TestStep.UPLOAD_FIRMWARE_OPENOCD: {
            'required': ['interface_config', 'target_config'],
            'optional': ['adapter_serial', 'flash_address'],
        },
        TestStep.UPLOAD_FIRMWARE_STM32CUBEPROGRAMMER: {
            'required': ['connection_interface'],
            'optional': ['port', 'flash_address'],
        },
        TestStep.BEEP: {'required': ['duration_ms'], 'optional': ['count']},
        TestStep.READ_RAIL_VOLTAGE: {'required': ['rail', 'min_v', 'max_v'], 'optional': []},
        TestStep.READ_RAIL_CURRENT: {'required': ['rail', 'min_ma', 'max_ma'], 'optional': []},
        TestStep.READ_SENSED_VOLTAGE: {
            'required': ['iomod', 'pin', 'r_upper_ohms', 'r_lower_ohms', 'min_v', 'max_v'],
            'optional': [],
        },
        TestStep.CONTROL_POWER_RAIL: {'required': ['rail', 'action'], 'optional': []},
        TestStep.PYTHON: {'required': ['python_code'], 'optional': []},
        TestStep.IOMOD_ANALOG_READ: {'required': ['iomod', 'pin'], 'optional': ['expect_min', 'expect_max']},
        TestStep.IOMOD_DIGITAL_READ: {'required': ['iomod', 'pin', 'expect'], 'optional': []},
        TestStep.IOMOD_DIGITAL_WRITE: {'required': ['iomod', 'pin', 'digital_write'], 'optional': []},
        TestStep.IOMOD_ANALOG_WRITE: {'required': ['iomod', 'pin', 'analog_write'], 'optional': []},
        TestStep.LED_SPECTRAL_READING: {
            'required': ['mux_chan', 'i2c_addr'],
            'optional': ['mux_addr', 'r_min', 'r_max', 'g_min', 'g_max',
                         'b_min', 'b_max', 'lux_min', 'lux_max', 'ir_min', 'ir_max'],
        },
        TestStep.OPERATOR_INTERVENTION: {'required': ['message'], 'optional': []},
    }

    class Meta:
        model = TestStep
        fields = ['step_type', 'name', 'abort_on_fail', 'include_on_docket', 'diagnostic_note']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'abort_on_fail': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'include_on_docket': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'diagnostic_note': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            # Seed the type-specific fields from the stored config; schema_version is never
            # user-facing.
            config = self.instance.config
            self.initial.update({k: v for k, v in config.items() if k != 'schema_version'})
            # A step whose config already has real values (i.e. it's been through this form
            # and saved at least once, as opposed to a fresh one straight from test_step_add,
            # whose config is just {'schema_version': ...}) must show a field it was saved
            # with left blank as blank - not silently resurface a field-level default (e.g.
            # mux_addr's "0x71") for a value the user deliberately cleared or never set.
            #
            # issue #126: this must only touch config-derived fields (i2c_addr and friends),
            # never a real model field like `include_on_docket` - those are seeded correctly
            # from the instance by ModelForm's own __init__ already, and this loop used to
            # blank any of them that happened to declare a truthy field-level `initial`
            # (include_on_docket=True's auto-generated BooleanField has initial=True, copied
            # from the model field's own default). That blanked the checkbox's displayed state
            # to unchecked on every edit of an already-True step, even though the instance's
            # real value was never touched - silently flipping the flag off for real the
            # moment someone saved without noticing and re-checking it.
            if any(k != 'schema_version' for k in config):
                for name, field in self.fields.items():
                    if name in self.Meta.fields:
                        continue
                    if field.initial and name not in config:
                        self.initial[name] = ''

    def clean(self):
        cleaned = super().clean()
        field_spec = self.TYPE_FIELDS.get(cleaned.get('step_type'))
        if field_spec is None:
            return cleaned

        config = {}
        for field_name in field_spec['required']:
            value = cleaned.get(field_name)
            if value in (None, ''):
                self.add_error(field_name, 'This field is required for this step type.')
            else:
                config[field_name] = value
        for field_name in field_spec['optional']:
            value = cleaned.get(field_name)
            if value not in (None, ''):
                config[field_name] = value

        # Cheap server-side typo-catcher for the Python step (issue #104): this app never
        # executes the code itself (it's stored config for external Testomatic hardware to
        # run later), so this only checks it parses, not that it's safe to run.
        if cleaned.get('step_type') == TestStep.PYTHON and 'python_code' in config:
            try:
                ast.parse(config['python_code'])
            except SyntaxError as e:
                self.add_error('python_code', f'Invalid Python syntax: {e}')

        # register#173: Register cannot check the range against the ADC (it does not know the
        # chip on the IOMOD); the Test Runner does that at run time. This only catches a window
        # that can never pass.
        if (cleaned.get('step_type') == TestStep.READ_SENSED_VOLTAGE
                and 'min_v' in config and 'max_v' in config and config['min_v'] >= config['max_v']):
            self.add_error('max_v', 'Max V must be more than Min V.')

        cleaned['config'] = config
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        config = dict(self.cleaned_data.get('config', {}))
        # firmware_file/images (issue #121 follow-up) are derived from TestStepAsset uploads
        # via testing.views._sync_upload_firmware_config(), not from this form's own fields -
        # preserve whatever was last written there, since self.cleaned_data['config'] never
        # includes them and would otherwise silently wipe them out on every other edit.
        for key in ('firmware_file', 'images'):
            if key in instance.config:
                config[key] = instance.config[key]
        config['schema_version'] = TestStep.CONFIG_SCHEMA_VERSION
        instance.config = config
        if commit:
            instance.save()
        return instance


class TestStepAssetAddForm(forms.Form):
    """Backs the "Upload"/"Add Image" mini-forms on the step edit page (issue #121 follow-up) -
    a plain Form (not a ModelForm) since `step` isn't user-supplied (testing.views resolves it,
    forking a draft first if needed) and `address` is only required for one step type
    (UPLOAD_FIRMWARE_ESPTOOL), which the view checks itself rather than this form, since
    validity here doesn't depend on which step it's for."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    file = forms.FileField()
    address = forms.CharField(required=False, validators=[hex_address_validator])


class TestStepDiagnosticImageAddForm(forms.Form):
    """Backs the "Add Diagnostic Image" mini-form on the step edit page (register#127) - a
    plain Form, not a ModelForm, same reasoning as TestStepAssetAddForm above: `step` is
    resolved by the view rather than user-supplied."""
    __test__ = False  # not a test class, despite the Test* name matching pytest's pattern

    image = forms.ImageField()
    caption = forms.CharField(required=False, max_length=255)
