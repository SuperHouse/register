# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
"""Reads the CSV log of a session (written by OpenTorch's oven/sessionlog.py: one row per reading and per
event) for the session page."""
import csv
import io

ZONE_POINTS = 600       # most points per zone line: more than the chart has pixels to show
OPEN_PV = 1000          # a card with an open thermocouple reads about 1360


def _number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def read_log(file, zone_count):
    """{'heat_on_s', 'zones': {name: [[s, °C], ...]}, 'probe': [[s, °C], ...], 'events':
    [(s, text)]}, times as elapsed_s in the log. A missed reading or an open thermocouple is None,
    so the line has a gap."""
    zones = {f'Z{zone}': [] for zone in range(1, zone_count + 1)}
    lines = {**zones, 'T1': []}
    events = []
    heat_on_s = first_heating_s = None
    reader = csv.DictReader(io.TextIOWrapper(file, encoding='utf-8', errors='replace', newline=''))
    for row in reader:
        elapsed = _number(row.get('elapsed_s'))
        if elapsed is None:
            continue        # e.g. a last line that was cut off
        note = row.get('note') or ''
        if row.get('state') == 'event':
            events.append((elapsed, note))
            if heat_on_s is None and note.startswith('HEAT ON'):
                heat_on_s = elapsed
            continue
        if first_heating_s is None and (row.get('state') or '').startswith('heat'):
            first_heating_s = elapsed
        line = lines.get(row.get('device'))
        # A "miss" row is one failed try, and the poll has its own row.
        if line is None or note.startswith('miss:'):
            continue
        pv = _number(row.get('pv'))
        line.append([elapsed, None if pv is None or note == 'open' or pv > OPEN_PV else round(pv)])
    if heat_on_s is None:
        heat_on_s = first_heating_s or 0
    return {
        'heat_on_s': heat_on_s,
        'zones': {name: line[::len(line) // ZONE_POINTS + 1] for name, line in zones.items() if line},
        'probe': lines['T1'] if any(pv is not None for _, pv in lines['T1']) else [],
        'events': events,
    }
