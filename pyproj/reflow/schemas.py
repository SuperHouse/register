# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""What an oven gets from the API and sends to it. In the answers, rates and belt speeds are numbers here, not the strings that
Decimal would give."""
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from ninja import Schema
from pydantic import AwareDatetime, FiniteFloat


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
    operator_email: str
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


# --- from the oven. Ranges are checked by the models' full_clean(), see api.py.

class SettingsUploadSchema(Schema):
    """A settings version saved on an oven: the next version of the set `settings_id`, or the
    first version of a new set called `name`."""
    settings_id: int | None = None
    name: str | None = None
    based_on_id: int | None = None
    profile_version_id: int
    zone_svs: list[int]
    belt_hz: Decimal
    notes: str = ''
    operator_email: str = ''


class RevisionSchema(Schema):
    """A change of the settings during a draft run."""
    revision: int
    at_s: FiniteFloat       # elapsed_s in the run log
    zone_svs: list[int]
    belt_hz: FiniteFloat


class SnapshotSchema(Schema):
    """What actually ran. `zone_svs` and `belt_hz` are those at heat-on."""
    name: str = ''          # of the settings or the draft
    draft: bool = False
    zone_svs: list[int]
    belt_hz: FiniteFloat
    revisions: list[RevisionSchema] = []


class PassUploadSchema(Schema):
    """A probe pass, as measured by OpenTorch's profile_report.analyse(). The values may have
    any number of decimals: Register rounds them. Null = the trace did not have it."""
    start_s: FiniteFloat
    end_s: FiniteFloat
    revision: int | None = None
    ramp_avg: FiniteFloat | None = None
    ramp_max: FiniteFloat | None = None
    soak_s: FiniteFloat | None = None
    tal_s: FiniteFloat | None = None
    peak_c: FiniteFloat | None = None
    t40_to_peak_s: FiniteFloat | None = None
    cool_max: FiniteFloat | None = None
    in_window: int
    checks: int

    def rounded(self):
        """The values as ProbePass stores them."""
        values = self.dict()
        for field, value in values.items():
            if isinstance(value, float):
                values[field] = round(Decimal(str(value)), 2) if field in (
                    'ramp_avg', 'ramp_max', 'cool_max') else round(value)
        return values


class RunUploadSchema(Schema):
    run_uuid: UUID
    settings_version_id: int | None = None
    profile_version_id: int | None = None   # for a draft; otherwise the settings version has it
    settings_snapshot: SnapshotSchema
    operator_email: str = ''
    started_from: str
    heat_on_dt: AwareDatetime
    ready_dt: AwareDatetime | None = None
    heat_off_dt: AwareDatetime
    end_reason: str
    fault_reason: str = ''
    bus_misses: int = 0
    passes: list[PassUploadSchema] = []


class PassSchema(Schema):
    id: int
    order: int
    start_s: int
    end_s: int
    revision: int | None


class RunSchema(Schema):
    """Register's copy of an uploaded run."""
    id: int
    run_uuid: UUID
    settings_version_id: int | None
    profile_version_id: int | None
    uploaded_dt: datetime
    passes: list[PassSchema]
