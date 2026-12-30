# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
# ruff: noqa: S608  -- table and column names are fixed literals chosen by this migration
"""Peewee migrations -- 053_add_device_startup_order.py.

``device_configs`` and ``safety_device_configs`` gain ``startup_order``: the order devices are connected in, 1 (first)
to 10, 5 unless set (EQP-100). It is replicated, so each table's change-tracking update trigger, which names every
replicated column, is dropped and written again. Plain SQL, for the same reasons as 037 and 041.
"""

import peewee as pw
from peewee_migrate import Migrator

_NOW = "(julianday('now') - 2440587.5) * 86400.0"

_PAYLOADS = {
    "device_configs": (
        "driver", "server", "port", "device_name", "pixel_size_um", "sensor_width_px", "sensor_height_px",
        "sensor_name", "bayer_pattern", "max_well_depth", "panel_type", "flip_enabled", "flip_ha_deg",
        "alt_limits_enabled", "min_alt", "max_alt", "alt_tracking_only", "ha_limits_enabled", "max_ha_hours",
        "default_gain", "default_offset", "emergency_focus", "focuser_mode", "travel_min", "travel_max",
        "cool_on_connect", "cool_target_c", "startup_order",
    ),
    "safety_device_configs": ("driver", "server", "port", "device_name", "startup_order"),
}


def migrate(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    for table, payload in _PAYLOADS.items():
        existing = set() if fake else {c.name for c in database.get_columns(table)}
        if "startup_order" not in existing:
            migrator.sql(f"ALTER TABLE {table} ADD COLUMN startup_order INTEGER NOT NULL DEFAULT 5")
        changed = " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in payload)
        migrator.sql(f"DROP TRIGGER IF EXISTS repl_{table}_upd")
        migrator.sql(
            f"CREATE TRIGGER repl_{table}_upd AFTER UPDATE OF {', '.join(payload)} ON {table} "
            f"WHEN (SELECT apply_mode FROM repl_state WHERE id = 1) = 0 AND ({changed}) BEGIN "
            f"UPDATE {table} SET dirty = 1, modified = {_NOW}, "
            f"base_rev = CASE WHEN OLD.dirty = 1 THEN OLD.base_rev ELSE OLD.rev END WHERE rowid = NEW.rowid; END")


def rollback(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    pass
