# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""After a run: list any image files written since it began, in the run folder and in your own folders."""
import json
import os
import sqlite3
from pathlib import Path

from settings import OUT, RUN

SUFFIXES = {".fits", ".fit", ".fts", ".xisf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".fz"}
with open(OUT / "events.jsonl", encoding="utf-8") as f:
    lines = f.readlines()
# The log was last written when the run ended; its last record says how long the run had lasted by then.
start = (OUT / "events.jsonl").stat().st_mtime - json.loads(lines[-1])["t"]


def scan(label, root):
    groups = {}
    for folder, _, files in os.walk(root):
        for name in files:
            path = Path(folder) / name
            if path.suffix.lower() in SUFFIXES:
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if max(stat.st_mtime, stat.st_ctime) > start:
                    groups.setdefault(os.path.relpath(folder, root), []).append(name)
    print(f"== {label} ({root}): {sum(map(len, groups.values()))} image files new since the run began")
    for key, names in sorted(groups.items())[:25]:
        print("   ", key, len(names), names[:2])


def library_folders():
    real = Path(os.environ["APPDATA"]) / "Galileo" / "galileo.db"
    db = sqlite3.connect(f"file:{real.as_posix()}?mode=ro", uri=True)
    rows = db.execute("select key, value from app_settings where namespace='library' and key in ('repo','source')")
    out = [(key, json.loads(value)) for key, value in rows]
    db.close()
    return out


scan("run folder (generated Library test files are expected)", RUN)
for key, folder in library_folders():
    if folder:
        scan(f"your Library {key} folder", folder)
scan("your Galileo data", Path(os.environ["APPDATA"]) / "Galileo")
scan("Pictures", Path.home() / "Pictures")
