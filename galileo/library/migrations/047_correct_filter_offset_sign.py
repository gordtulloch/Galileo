# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
"""Peewee migrations -- 047_correct_filter_offset_sign.py.

Filter offsets were saved as Primary minus filter, but are applied as the move from one filter's focus to another's,
so every filter change moved the wrong way (FOC-060). Each is recalculated as filter minus Primary from the stored
best-focus measurements. That gives the same answer however often it runs, unlike negating the stored value.

An offset with no measurements to recalculate it from is not guessed: it is cleared, so that it is not applied, and
kept in ``stale_offset_steps`` for the Filter Offsets dialog to list. That column is this machine's own and is not
replicated.
"""

import logging

import peewee as pw
from peewee_migrate import Migrator

logger = logging.getLogger(__name__)


def _average(values) -> int | None:
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present)) if present else None


def _recalculate(database: pw.Database) -> None:
    rows = database.execute_sql(
        "SELECT id, pier_id, filter_name, is_primary, offset_steps, measurement_1, measurement_2, measurement_3, "
        "measurement_4 FROM filter_offsets").fetchall()
    baselines = {row[1]: _average(row[5:]) for row in rows if row[3]}
    for ident, pier, name, is_primary, old, *measurements in rows:
        average, base = _average(measurements), baselines.get(pier)
        new = None if average is None or base is None else average - base
        stale = old if new is None and old is not None and not is_primary else None
        if stale is not None:
            logger.warning("Filter offset for %r (was %+d) cannot be recalculated; measure it again.", name, stale)
        if new != old or stale is not None:
            database.execute_sql("UPDATE filter_offsets SET offset_steps = ?, stale_offset_steps = ? WHERE id = ?",
                                 (new, stale, ident))


def migrate(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    if fake:
        return
    if "stale_offset_steps" not in {c.name for c in database.get_columns("filter_offsets")}:
        database.execute_sql("ALTER TABLE filter_offsets ADD COLUMN stale_offset_steps INTEGER")
    _recalculate(database)


def rollback(migrator: Migrator, database: pw.Database, *, fake=False, **kwargs):
    pass
