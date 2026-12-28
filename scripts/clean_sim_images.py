# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
"""Delete simulator images from the Library: the files, their catalog records and the sessions left empty.

An image or master counts as simulated when its camera name contains "simulator" (for example INDI's
"CCD Simulator"), in the catalog or in the ``INSTRUME`` header of a FITS file in the repository.

    python scripts/clean_sim_images.py             # list what would be deleted
    python scripts/clean_sim_images.py --apply     # back up the database, then delete

Deleted files cannot be recovered; the database backup restores the records only. Close Galileo first.
"""

from __future__ import annotations

import argparse
import datetime
import os
import sqlite3

from astropy.io import fits

from galileo.library.config import load_config
from galileo.library.database import setup_database
from galileo.library.models import Masters, fitsFile, fitsSession
from galileo.library.models.source_file import sourceFiles
from galileo.platform import get_db_path

_FITS_SUFFIXES = (".fit", ".fits", ".fts", ".fit.gz", ".fits.gz", ".fit.fz", ".fits.fz")


def _simulated(name: str | None) -> bool:
    return "simulator" in str(name or "").lower()


def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _header_is_simulated(path: str) -> bool:
    try:
        with fits.open(path) as hdul:
            return any(_simulated(hdu.header.get("INSTRUME")) for hdu in hdul[:2])
    except Exception as error:
        print(f"  could not read {path}: {error}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="delete; without it, only list")
    parser.add_argument("--repo", help="repository folder (default: the Library's)")
    args = parser.parse_args()

    if not setup_database():
        print("Could not open the database")
        return 1
    repo = args.repo or load_config().get("DEFAULT", "repo", fallback="")

    frames = [r for r in fitsFile.select() if _simulated(r.fitsFileInstrument)]
    masters = [m for m in Masters.select() if _simulated(m.instrument)]
    paths = {_key(p): p for p in [r.fitsFileName for r in frames] + [m.master_path for m in masters] if p}

    # Files the catalog does not know, or knows under another camera name.
    if repo and os.path.isdir(repo):
        for root, _dirs, files in os.walk(repo):
            for name in files:
                path = os.path.join(root, name)
                if name.lower().endswith(_FITS_SUFFIXES) and _key(path) not in paths \
                        and os.path.exists(path) and _header_is_simulated(path):      # skips dead links
                    paths[_key(path)] = path
    else:
        print(f"Repository folder not found ({repo!r}); only cataloged files are considered")

    frames = list({r.fitsFileId: r for r in [*frames, *(r for r in fitsFile.select()
                  if r.fitsFileName and _key(r.fitsFileName) in paths)]}.values())
    frame_ids = {r.fitsFileId for r in frames}
    used = {r.fitsFileSession for r in fitsFile.select() if r.fitsFileId not in frame_ids}
    sessions = [s for s in fitsSession.select()
                if s.fitsSessionId not in used
                and (_simulated(s.fitsSessionImager) or s.fitsSessionId in {r.fitsFileSession for r in frames})]

    for path in sorted(paths.values()):
        print(path)
    print(f"\n{len(paths)} files, {len(frames)} frame records, {len(masters)} masters, "
          f"{len(sessions)} sessions to delete")
    if not args.apply:
        print("Nothing was changed. Run again with --apply to delete.")
        return 0
    if not (paths or frames or masters or sessions):
        return 0

    backup = f"{get_db_path()}.before-sim-cleanup-{datetime.datetime.now().astimezone():%Y%m%d%H%M%S}"
    source, target = sqlite3.connect(get_db_path()), sqlite3.connect(backup)
    source.backup(target)
    target.close()
    source.close()
    print("Database backup:", backup)

    kept: set[str] = set()      # files that could not be deleted keep their records
    for key, path in paths.items():
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as error:
            kept.add(key)
            print(f"  could not delete {path}: {error}")
            continue
        folder = os.path.dirname(os.path.abspath(path))
        while repo and _key(folder).startswith(_key(repo) + os.sep) and os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
            folder = os.path.dirname(folder)

    for record in frames:
        if record.fitsFileName and _key(record.fitsFileName) in kept:
            continue
        sourceFiles.delete().where((sourceFiles.resultId == record.fitsFileId)
                                   | (sourceFiles.sourceId == record.fitsFileId)).execute()
        record.delete_instance()
    for master in masters:
        if master.master_path and _key(master.master_path) in kept:
            continue
        sourceFiles.delete().where(sourceFiles.resultId == master.galuid).execute()
        master.delete_instance()
    for session in sessions:
        if not fitsFile.select().where(fitsFile.fitsFileSession == session.fitsSessionId).exists():
            session.delete_instance()

    print("Done" if not kept else f"Done, but {len(kept)} files could not be deleted")
    return 1 if kept else 0


if __name__ == "__main__":
    raise SystemExit(main())
