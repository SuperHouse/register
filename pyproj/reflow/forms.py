# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
import json

from django import forms

from .models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ReflowProfile, ReflowProfilePoint,
    ReflowProfileVersion, Version,
)


def _style(form):
    """Bootstrap classes for every widget that has none."""
    for field in form.fields.values():
        css = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
        field.widget.attrs.setdefault('class', css)


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class ZoneLayoutField(forms.JSONField):
    """JSON with one zone per line."""

    def prepare_value(self, value):
        if isinstance(value, list) and value:
            return '[\n' + ',\n'.join('  ' + json.dumps(zone) for zone in value) + '\n]'
        return super().prepare_value(value)


class OvenTypeForm(StyledModelForm):
    class Meta:
        model = OvenType
        fields = ['name', 'zone_count', 'sv_max', 'belt_hz_min', 'belt_hz_max', 'zone_layout', 'notes']
        field_classes = {'zone_layout': ZoneLayoutField}
        widgets = {
            'zone_layout': forms.Textarea(attrs={'rows': 14, 'class': 'form-control font-monospace small'}),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }
        help_texts = {
            'zone_layout': 'One entry per zone: zone, label, row ("top" or "bottom"), column (from 1 at '
                           'the entry) and span (how many columns it covers).',
        }

    def clean_zone_count(self):
        count = self.cleaned_data['zone_count']
        if self.instance.pk and count != OvenType.objects.get(pk=self.instance.pk).zone_count \
                and OvenSettingsVersion.objects.filter(settings__oven_type=self.instance).exists():
            raise forms.ValidationError('There are settings for this oven type, with one setpoint per zone. '
                                        'Add another oven type instead.')
        return count


class OvenForm(StyledModelForm):
    class Meta:
        model = Oven
        fields = ['name', 'oven_type', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 2})}


class ReflowProfileForm(StyledModelForm):
    class Meta:
        model = ReflowProfile
        fields = ['name', 'paste', 'alloy', 'liquidus_c', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}
        help_texts = {
            'name': 'For example "AIM M8 SAC305".',
            'paste': 'For example "AIM M8 no-clean".',
            'alloy': 'For example "SAC305".',
            'liquidus_c': 'The temperature at which the alloy is fully molten: 217 for SAC305.',
            'notes': 'For example the datasheet that the profile comes from.',
        }


class ProfileVersionForm(StyledModelForm):
    """The process window of a version. Its instance is always a new, unsaved one, see
    views.profile_draft_edit."""

    class Meta:
        model = ReflowProfileVersion
        fields = ReflowProfileVersion.WINDOW_FIELDS

    def window_rows(self):
        """(label, unit, lowest field or None, highest field) for each measure."""
        return [(label, unit, self[low] if low else None, self[high])
                for label, unit, low, high in ReflowProfileVersion.MEASURES]


class PointForm(forms.Form):
    phase = forms.ChoiceField(choices=ReflowProfilePoint._meta.get_field('phase').choices)
    time_s = forms.IntegerField(min_value=0, max_value=3600)
    temp_c = forms.IntegerField(min_value=0, max_value=400)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    def has_changed(self):
        # The phase always has a value, so a row counts as empty by its numbers alone.
        return any(self[f].data not in (None, '') for f in ('time_s', 'temp_c'))


class BasePointFormSet(forms.BaseFormSet):
    def clean(self):
        if any(self.errors):
            return
        times = [p[1] for p in self.points()]
        twice = sorted({t for t in times if times.count(t) > 1})
        if twice:
            raise forms.ValidationError(f'There are two points at {twice[0]} s.')

    def points(self):
        """(phase, time_s, temp_c), by time: the order on the page does not matter."""
        rows = [f.cleaned_data for f in self.forms if f.has_changed() and not f.cleaned_data.get('DELETE')]
        return sorted(((r['phase'], r['time_s'], r['temp_c']) for r in rows), key=lambda p: p[1])


PointFormSet = forms.formset_factory(PointForm, formset=BasePointFormSet, can_delete=True, extra=0, max_num=50)


class OvenSettingsForm(StyledModelForm):
    """A named set. Its profile is set by the view on the instance."""

    class Meta:
        model = OvenSettings
        fields = ['name', 'oven_type']
        help_texts = {'name': 'For example "Trial 1".'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields['oven_type']    # its versions have that type's zones

    def clean_name(self):
        name = self.cleaned_data['name']
        oven_type = self.instance.oven_type_id or self.data.get(self.add_prefix('oven_type'))
        others = OvenSettings.objects.filter(profile=self.instance.profile, name=name).exclude(pk=self.instance.pk)
        if str(oven_type).isdigit() and others.filter(oven_type_id=oven_type).exists():
            raise forms.ValidationError('This profile already has settings with this name for this type of oven.')
        return name


class SettingsVersionForm(StyledModelForm):
    """The setpoints and belt speed of a version, with one field per zone of the oven type.
    Its instance is always a new, unsaved one, see views.settings_draft_edit."""

    class Meta:
        model = OvenSettingsVersion
        fields = ['profile_version', 'belt_hz']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        parent = self.instance.settings
        self.oven_type = parent.oven_type
        field = self.fields['profile_version']
        field.queryset = parent.profile.versions.filter(status=Version.SAVED)
        field.empty_label = None
        field.label = 'Target curve'
        field.label_from_instance = lambda v: f'v{v.version}'
        field.help_text = 'The version of the paste profile that these settings are made for.'
        self.fields['belt_hz'].help_text = f'{self.oven_type.belt_hz_min} to {self.oven_type.belt_hz_max} Hz.'
        svs = self.instance.zone_svs or []
        for zone in range(1, self.oven_type.zone_count + 1):
            self.fields[f'zone_{zone}'] = forms.IntegerField(
                label=f'Zone {zone} setpoint', min_value=0, max_value=self.oven_type.sv_max,
                initial=svs[zone - 1] if zone <= len(svs) else None,
                widget=forms.NumberInput(attrs={'class': 'form-control form-control-sm text-center'}))

    def clean(self):
        cleaned = super().clean()
        # The model checks the list as well. A zone with an error already shows its own.
        self.instance.zone_svs = [cleaned.get(f'zone_{zone}') or 0
                                  for zone in range(1, self.oven_type.zone_count + 1)]
        return cleaned

    def zone_grid(self):
        return self.oven_type.zone_grid([self[f'zone_{zone}'] for zone in range(1, self.oven_type.zone_count + 1)])


class SaveVersionForm(forms.Form):
    notes = forms.CharField(
        required=False, widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        help_text='Optional. What changed, and why.')
