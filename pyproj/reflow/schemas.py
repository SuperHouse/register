# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""What an oven gets from the API. Rates and belt speeds are numbers here, not the strings that
Decimal would give."""
from datetime import datetime
from typing import Literal

from ninja import Schema


class ZoneSchema(Schema):
    zone: int
    label: str
    row: Literal['top', 'bottom']
    column: int
    span: int


class OvenTypeSchema(Schema):
    id: int
    name: str
    zone_count: int
    zone_layout: list[ZoneSchema]
    sv_max: int
    belt_hz_min: float
    belt_hz_max: float


class OvenSchema(Schema):
    id: int
    name: str
    oven_type: OvenTypeSchema


class ProfileSchema(Schema):
    id: int
    name: str
    paste: str
    alloy: str
    liquidus_c: int
    notes: str


class WindowSchema(Schema):
    """ReflowProfileVersion.WINDOW_FIELDS. The soak values are all null for a profile without
    a soak."""
    ramp_avg_min: float
    ramp_avg_max: float
    ramp_max: float
    soak_min_c: int | None
    soak_max_c: int | None
    soak_min_s: int | None
    soak_max_s: int | None
    tal_min_s: int
    tal_max_s: int
    peak_min_c: int
    peak_max_c: int
    t40_to_peak_min_s: int
    t40_to_peak_max_s: int
    cool_max: float


class PointSchema(Schema):
    phase: Literal['HEAT', 'SOAK', 'SPIKE', 'COOL']
    time_s: int
    temp_c: int


class ProfileVersionSchema(Schema):
    id: int
    version: int
    created_dt: datetime
    notes: str
    profile: ProfileSchema
    window: WindowSchema
    points: list[PointSchema]

    @staticmethod
    def resolve_window(obj):
        return {field: getattr(obj, field) for field in obj.WINDOW_FIELDS}


class SettingsVersionSchema(Schema):
    """One SAVED version of a named set. `id` names this exact version; `settings_id` is the
    set, the same for all its versions."""
    id: int
    settings_id: int
    name: str
    oven_type_id: int
    version: int
    created_dt: datetime
    notes: str
    source: Literal['REGISTER', 'OVEN']
    created_by: str
    based_on_id: int | None
    zone_svs: list[int]
    belt_hz: float
    profile_version: ProfileVersionSchema

    @staticmethod
    def resolve_name(obj):
        return obj.settings.name

    @staticmethod
    def resolve_oven_type_id(obj):
        return obj.settings.oven_type_id

    @staticmethod
    def resolve_created_by(obj):
        if obj.created_by_user:
            return obj.created_by_user.full_name or obj.created_by_user.email
        return obj.created_by_oven.name if obj.created_by_oven else ''
