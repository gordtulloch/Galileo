# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
"""Peewee migrations -- 044_add_session_type.py.

``saved_sessions`` gains ``session_type`` (SES-370): "Normal", or "VariableStar" for a session whose targets are
variable stars. Sessions already saved are Normal. The table is not replicated, so no trigger changes.
"""

import peewee as pw
from peewee_migrate import Migrator


def migrate(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    existing = set() if fake else {c.name for c in database.get_columns("saved_sessions")}
    if "session_type" not in existing:
        migrator.sql("ALTER TABLE saved_sessions ADD COLUMN session_type VARCHAR(255) NOT NULL DEFAULT 'Normal'")


def rollback(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    pass
