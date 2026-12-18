# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
from django.contrib import admin

from .models import (
    Oven, OvenSettings, OvenSettingsVersion, OvenType, ProbePass, ReflowProfile,
    ReflowSession,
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


@admin.register(ReflowSession)
class ReflowSessionAdmin(admin.ModelAdmin):
    list_display = ['oven', 'heat_on_dt', 'settings_version', 'end_reason', 'operator_email']
    list_filter = ['oven', 'end_reason']
    list_select_related = ['oven', 'settings_version__settings__profile',
                           'settings_version__settings__oven_type']
    search_fields = ['session_uuid', 'operator_email', 'fault_reason']
    raw_id_fields = ['settings_version', 'profile', 'operator']
    inlines = [ProbePassInline]


@admin.register(ProbePass)
class ProbePassAdmin(admin.ModelAdmin):
    list_display = ['session', 'order', 'peak_c', 'tal_s', 't40_to_peak_s']
    list_select_related = ['session__oven']
