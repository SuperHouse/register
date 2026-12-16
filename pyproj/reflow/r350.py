# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""The "Torch R350" oven type. Used by migration 0002, and by `import_data` for an archive made
before the `reflow` app existed. The layout was measured on the oven (OpenTorch's CLAUDE.md,
"Heater layout"). The limits are those of OpenTorch's supervisor (`Limits` in
controller/oven/supervisor.py); it has no lowest belt speed, so 1 Hz here is only a sanity
check."""


def _row(row, zones):
    return [{'zone': zone, 'label': label, 'row': row, 'column': column, 'span': span}
            for zone, label, column, span in zones]


R350 = {
    'name': 'Torch R350',
    'zone_count': 12,
    # Entry to exit. Zone 9 is a convection zone in the lid, over the last three bottom zones.
    'zone_layout': sorted(
        _row('top', [(1, 'T1', 1, 1), (3, 'T2', 2, 1), (5, 'T3', 3, 1), (7, 'T4', 4, 1),
                     (9, 'Conv.', 5, 3)])
        + _row('bottom', [(2, 'B1', 1, 1), (4, 'B2', 2, 1), (6, 'B3', 3, 1), (8, 'B4', 4, 1),
                          (10, 'B5', 5, 1), (11, 'B6', 6, 1), (12, 'B7', 7, 1)]),
        key=lambda z: z['zone']),
    'sv_max': 280,
    'belt_hz_min': '1.00',
    'belt_hz_max': '15.00',
    'notes': '',
}
