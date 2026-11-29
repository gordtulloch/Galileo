# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
# ruff: noqa: S608  -- column names are fixed literals chosen by this migration
"""Peewee migrations -- 043_add_camera_cool_on_connect.py.

``device_configs`` gains ``cool_on_connect`` (a camera's cooler is switched on as it connects) and ``cool_target_c``
(the Target last set for that camera on the Imaging screen; NULL = never set). EQP-CAM-050. Both are replicated, so
the change-tracking update trigger from 037, which names every replicated column, is dropped and written again.
Plain SQL, for the same reasons as 037 and 041.
"""

import peewee as pw
from peewee_migrate import Migrator

_NOW = "(julianday('now') - 2440587.5) * 86400.0"

_PAYLOAD = (
    "driver", "server", "port", "device_name", "pixel_size_um", "sensor_width_px", "sensor_height_px", "sensor_name",
    "bayer_pattern", "max_well_depth", "panel_type", "flip_enabled", "flip_ha_deg", "alt_limits_enabled", "min_alt",
    "max_alt", "alt_tracking_only", "ha_limits_enabled", "max_ha_hours", "default_gain", "default_offset",
    "emergency_focus", "focuser_mode", "travel_min", "travel_max", "cool_on_connect", "cool_target_c",
)


def migrate(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    existing = set() if fake else {c.name for c in database.get_columns("device_configs")}
    if "cool_on_connect" not in existing:
        migrator.sql("ALTER TABLE device_configs ADD COLUMN cool_on_connect INTEGER NOT NULL DEFAULT 0")
    if "cool_target_c" not in existing:
        migrator.sql("ALTER TABLE device_configs ADD COLUMN cool_target_c REAL")
    changed = " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in _PAYLOAD)
    migrator.sql("DROP TRIGGER IF EXISTS repl_device_configs_upd")
    migrator.sql(
        f"CREATE TRIGGER repl_device_configs_upd AFTER UPDATE OF {', '.join(_PAYLOAD)} ON device_configs "
        f"WHEN (SELECT apply_mode FROM repl_state WHERE id = 1) = 0 AND ({changed}) BEGIN "
        f"UPDATE device_configs SET dirty = 1, modified = {_NOW}, "
        f"base_rev = CASE WHEN OLD.dirty = 1 THEN OLD.base_rev ELSE OLD.rev END WHERE rowid = NEW.rowid; END")


def rollback(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    pass
