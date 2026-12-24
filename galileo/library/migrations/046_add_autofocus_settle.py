# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
# ruff: noqa: S608  -- column names are fixed literals chosen by this migration
"""Peewee migrations -- 046_add_autofocus_settle.py.

``autofocus_settings`` gains ``settle_s``, the pause after a focuser move before the next exposure (FOC-070). It is
replicated, so the change-tracking update trigger, which names every replicated column, is written again, as in 045.
"""

import peewee as pw
from peewee_migrate import Migrator

_NOW = "(julianday('now') - 2440587.5) * 86400.0"

_PAYLOAD = ("step_size", "num_points", "exposure_s", "backlash_compensation", "binning", "settle_s")


def migrate(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    existing = set() if fake else {c.name for c in database.get_columns("autofocus_settings")}
    if "settle_s" not in existing:
        migrator.sql("ALTER TABLE autofocus_settings ADD COLUMN settle_s REAL NOT NULL DEFAULT 1.0")
    changed = " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in _PAYLOAD)
    migrator.sql("DROP TRIGGER IF EXISTS repl_autofocus_settings_upd")
    migrator.sql(
        f"CREATE TRIGGER repl_autofocus_settings_upd AFTER UPDATE OF {', '.join(_PAYLOAD)} ON autofocus_settings "
        f"WHEN (SELECT apply_mode FROM repl_state WHERE id = 1) = 0 AND ({changed}) BEGIN "
        f"UPDATE autofocus_settings SET dirty = 1, modified = {_NOW}, "
        f"base_rev = CASE WHEN OLD.dirty = 1 THEN OLD.base_rev ELSE OLD.rev END WHERE rowid = NEW.rowid; END")


def rollback(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    pass
