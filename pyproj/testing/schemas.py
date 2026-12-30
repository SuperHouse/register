# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
from datetime import datetime
from typing import Literal

from ninja import Schema


class TestSuiteSchema(Schema):
    id: int
    design_id: int
    version: int
    status: Literal['DRAFT', 'SAVED']
    created_dt: datetime


class TestModuleTypeIOMODSchema(Schema):
    """One IOMOD position with a VDD (register#174). A position that is not set is left out."""
    position: str
    vdd: float


class TestModuleTypeIOMODTypeSchema(Schema):
    """The type of IOMOD that one slot needs. A slot with no type set is left out."""
    position: str
    type: str


class TestModuleTypeSchema(Schema):
    id: int
    name: str
    version: str
    iomods: list[TestModuleTypeIOMODSchema]
    iomod_types: list[TestModuleTypeIOMODTypeSchema]


class TestModuleSchema(Schema):
    id: int
    notes: str
    module_type: TestModuleTypeSchema
