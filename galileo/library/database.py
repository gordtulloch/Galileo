# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Library database: connection setup and ``peewee-migrate``-managed schema.

The library shares Galileo's one SQLite database (``galileo.platform.get_db_path``)
with the observatory/pier records, session history and scheduler. The schema is
owned by the numbered migration files in ``galileo/library/migrations`` — the
AstroFiler migrations ``001``-``012`` (the image catalog, sessions, field
mappings, master frames, variable stars) followed by Galileo's own. ``init_db``
applies any that are pending, so a fresh database and an existing AstroFiler
database both end up at the current schema.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import peewee as pw
from peewee_migrate import Router

from galileo.exceptions import DatabaseError
from galileo.library.models.base import db

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

_LOCK_RETRIES = 5
_LOCK_RETRY_DELAY = 1.0

# Migrations renumbered after some databases had already applied them: old name -> new name. peewee-migrate
# records applied migrations by name and reads each one's file again, so the old name stops Galileo starting.
_RENAMED_MIGRATIONS = {"044_add_autofocus_binning": "045_add_autofocus_binning"}


def _resolve_path(path: Path | str | None) -> Path:
    if path is None:
        from galileo.platform import get_db_path
        return get_db_path("galileo.db")
    return Path(path)


def _router() -> Router:
    return Router(db, migrate_dir=str(MIGRATIONS_DIR))


def _rename_applied_migrations(router: Router) -> None:
    """Record renumbered migrations under their new names, so they are neither missed nor run twice."""
    history = router.model
    for old, new in _RENAMED_MIGRATIONS.items():
        if history.select().where(history.name == new).exists():
            history.delete().where(history.name == old).execute()
        else:
            history.update(name=new).where(history.name == old).execute()


def init_db(path: Path | str | None = None) -> None:
    """Point the library at the SQLite file at *path* and bring its schema up to date.

    Leaves a connection open, as the ORM models expect.
    """
    target = _resolve_path(path)
    if not db.is_closed():
        db.close()
    db.init(str(target), pragmas={"journal_mode": "wal", "foreign_keys": 1, "busy_timeout": 5000})
    run_migrations()
    db.connect(reuse_if_open=True)
    from galileo.replication.tracking import reset_apply_mode
    reset_apply_mode()                  # a crash mid-apply must not leave local edits untracked (REPL-010)
    from galileo.library.core.archive import recover_pending
    recover_pending()                   # a crash mid-move must not leave files and catalog disagreeing (LIB-350)
    logger.info("Database initialised at %s", target)


def run_migrations() -> None:
    """Apply every pending migration, retrying briefly if another process holds the lock."""
    if db.database is None:
        raise DatabaseError("Database path not set; call init_db() first.")
    for attempt in range(_LOCK_RETRIES):
        try:
            db.connect(reuse_if_open=True)
            router = _router()
            _rename_applied_migrations(router)
            router.run()
            return
        except pw.OperationalError as exc:
            locked = "database is locked" in str(exc).lower()
            if locked and attempt < _LOCK_RETRIES - 1:
                wait = _LOCK_RETRY_DELAY * (2 ** attempt)
                logger.warning("Database is locked; retrying in %.1fs (%d/%d)", wait, attempt + 1, _LOCK_RETRIES)
                time.sleep(wait)
                continue
            if locked:
                raise DatabaseError(
                    f"Database is locked after {_LOCK_RETRIES} attempts; another Galileo process may be using it."
                ) from exc
            raise DatabaseError(f"Database operational error: {exc}") from exc
        except Exception as exc:
            raise DatabaseError(f"Failed to run migrations: {exc}") from exc


def setup_database() -> bool:
    """Make sure the database is initialised and migrated (idempotent); returns ``True``.

    The command-line utilities call this at start-up; the GUI has already done
    it via :func:`init_db`, in which case this only confirms the schema is current.
    """
    if db.database is None:
        init_db()
    else:
        run_migrations()
    return True


def get_migration_status() -> dict[str, Any]:
    """``{'done': [...], 'undone': [...], 'current': name-or-'none'}`` for the open database."""
    if db.database is None:
        raise DatabaseError("Database path not set; call init_db() first.")
    router = _router()
    done = list(router.done)
    return {"done": done, "undone": list(router.diff), "current": done[-1] if done else "none"}


def get_db() -> pw.SqliteDatabase:
    return db
