# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from .models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ProbePass, ReflowProfile,
    ReflowProfilePoint, ReflowProfileVersion, ReflowRun, validate_points,
)


@admin.register(OvenType)
class OvenTypeAdmin(admin.ModelAdmin):
    list_display = ['name', 'zone_count', 'sv_max', 'belt_hz_min', 'belt_hz_max']
    search_fields = ['name', 'notes']


@admin.register(Oven)
class OvenAdmin(admin.ModelAdmin):
    list_display = ['name', 'oven_type']
    list_select_related = ['oven_type']
    search_fields = ['name', 'notes']


@admin.register(ReflowProfile)
class ReflowProfileAdmin(admin.ModelAdmin):
    list_display = ['name', 'paste', 'alloy', 'liquidus_c']
    search_fields = ['name', 'paste', 'alloy', 'notes']


class PointFormSet(BaseInlineFormSet):
    def clean(self):
        """A draft may be incomplete; a SAVED version must have a valid curve."""
        super().clean()
        if any(self.errors) or self.instance.is_draft():
            return
        points = [f.instance for f in self.forms
                  if f not in self.deleted_forms and (f.instance.pk or f.has_changed())]
        try:
            validate_points(points)
        except ValidationError as e:
            raise ValidationError(e.messages)


class ReflowProfilePointInline(admin.TabularInline):
    model = ReflowProfilePoint
    formset = PointFormSet
    extra = 0


@admin.register(ReflowProfileVersion)
class ReflowProfileVersionAdmin(admin.ModelAdmin):
    list_display = ['profile', 'version', 'status', 'created_dt']
    list_filter = ['status']
    list_select_related = ['profile']
    search_fields = ['profile__name', 'notes']
    inlines = [ReflowProfilePointInline]


@admin.register(ReflowProfilePoint)
class ReflowProfilePointAdmin(admin.ModelAdmin):
    list_display = ['version', 'order', 'phase', 'time_s', 'temp_c']
    list_select_related = ['version__profile']
    search_fields = ['version__profile__name']


@admin.register(OvenSettings)
class OvenSettingsAdmin(admin.ModelAdmin):
    list_display = ['name', 'profile', 'oven_type']
    list_filter = ['oven_type']
    list_select_related = ['profile', 'oven_type']
    search_fields = ['name', 'profile__name']


@admin.register(OvenSettingsVersion)
class OvenSettingsVersionAdmin(admin.ModelAdmin):
    list_display = ['settings', 'version', 'status', 'belt_hz', 'source', 'created_dt']
    list_filter = ['status', 'source']
    list_select_related = ['settings__profile', 'settings__oven_type']
    search_fields = ['settings__name', 'settings__profile__name', 'notes']
    raw_id_fields = ['based_on', 'created_by_user']


class ProbePassInline(admin.TabularInline):
    model = ProbePass
    extra = 0


@admin.register(ReflowRun)
class ReflowRunAdmin(admin.ModelAdmin):
    list_display = ['oven', 'heat_on_dt', 'settings_version', 'end_reason', 'operator_email']
    list_filter = ['oven', 'end_reason']
    list_select_related = ['oven', 'settings_version__settings__profile',
                           'settings_version__settings__oven_type']
    search_fields = ['run_uuid', 'operator_email', 'fault_reason']
    raw_id_fields = ['settings_version', 'profile_version', 'operator']
    inlines = [ProbePassInline]


@admin.register(ProbePass)
class ProbePassAdmin(admin.ModelAdmin):
    list_display = ['run', 'order', 'peak_c', 'tal_s', 'in_window', 'checks']
    list_select_related = ['run__oven']
