# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

# The harness patches Galileo on purpose.
# mypy: disable-error-code="method-assign"
"""Galileo soak harness: runs the real app on an isolated configuration and drives it.

usage: python harness.py HOURS      (run prep.py first; see README.md)

Set SOAK_ONLY to a comma-separated list of blocks to run each once, for a short check.
Images are never stored: every frame is serialised to memory and discarded. No screenshots.
"""
from __future__ import annotations

import ctypes
import faulthandler
import io
import json
import logging
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from settings import OUT, REPO, RUN

TMP = RUN / "tmp"
HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0
PILOT = HOURS < 1.0

os.environ["APPDATA"] = str(RUN / "appdata")
os.environ["TEMP"] = os.environ["TMP"] = str(TMP)
os.environ["PYTHONUTF8"] = "1"
tempfile.tempdir = str(TMP)
sys.path.insert(0, str(REPO))
sys.argv = [sys.argv[0]]

from galileo import platform as gp  # noqa: E402

assert str(gp.get_data_dir()).startswith(str(RUN)), gp.get_data_dir()
assert str(gp.get_config_dir()).startswith(str(RUN))

T0 = time.time()
LOCK = threading.Lock()
COUNTS = {"frames_discarded": 0, "bytes_discarded": 0, "blocked_writes": 0, "steps_ok": 0, "steps_fail": 0,
          "sessions": 0, "dialogs": 0, "log_warnings": 0, "log_errors": 0}
STATE = {"phase": "start", "screen": "", "beat": time.time(), "max_stall": 0.0, "accept_dialogs": False}


def emit(kind, **kw):
    rec = {"t": round(time.time() - T0, 1), "wall": time.strftime("%H:%M:%S"), "kind": kind,
           "phase": STATE["phase"], **kw}
    with LOCK, open(OUT / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")


# --- no images on disk ------------------------------------------------------------------------------
from astropy.io import fits  # noqa: E402
from PIL import Image  # noqa: E402

PROC = RUN / "appdata" / "Galileo" / "cache"   # solver and Siril work files (transient, purged)
ALLOWED = [TMP, PROC, RUN / "synth", RUN / "repo", RUN / "incoming"]
IMAGE_SUFFIXES = {".fits", ".fit", ".fts", ".xisf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".fz"}


def _allowed(target):
    if not isinstance(target, (str, os.PathLike)):
        return True
    p = Path(os.path.abspath(os.fspath(target)))
    return any(p.is_relative_to(a) for a in ALLOWED)


def _block(target):
    COUNTS["blocked_writes"] += 1
    emit("blocked_write", path=str(target), stack="".join(traceback.format_stack(limit=8)[:-2]))


_hdul_writeto = fits.HDUList.writeto


def _guarded_writeto(self, fileobj, *a, **kw):
    if not _allowed(fileobj):
        return _block(fileobj)
    return _hdul_writeto(self, fileobj, *a, **kw)


fits.HDUList.writeto = _guarded_writeto
_pil_save = Image.Image.save


def _guarded_pil_save(self, fp, *a, **kw):
    if not _allowed(fp):
        return _block(fp)
    return _pil_save(self, fp, *a, **kw)


Image.Image.save = _guarded_pil_save


def discard_frame(data, metadata=None, bitpix=None, object_name=""):
    """Build the FITS exactly as Galileo would, into memory, and drop it."""
    from galileo.metadata import build_primary_hdu
    meta = dict(metadata or {})
    if getattr(data, "ndim", 0) == 3 and data.shape[-1] == 3:
        import numpy as np
        data = np.moveaxis(data, -1, 0)
        meta.pop("bayer_pattern", None)
    if object_name and "object" not in meta:
        meta["object"] = object_name
    buf = io.BytesIO()
    build_primary_hdu(data, meta, bitpix=None if bitpix == "auto" else bitpix).writeto(buf)
    COUNTS["frames_discarded"] += 1
    COUNTS["bytes_discarded"] += buf.tell()


from galileo.ui import imaging as gimg  # noqa: E402
from galileo import calibration as gcal  # noqa: E402


def _save_fits(data, path, object_name="", metadata=None, bitpix=None):
    try:
        discard_frame(data, metadata, bitpix, object_name)
    except Exception:
        logging.getLogger("soak").exception("Building the FITS for a frame failed")


def _write_frame_file(self, folder, index):
    meta = self.frame_metadata()
    if meta.get("frame_type", "Light").lower().startswith("light") and not meta.get("object"):
        meta["object"] = "Unknown"
    _save_fits(self.current_frame, None, self.object_name, meta, self.bitpix)
    return Path(folder) / f"discarded_{index:03d}.fits"


def _auto_save(self, index):
    _write_frame_file(self, self._scratch_folder(), index)
    return True


def _cal_save(self, data, frame_type, filter_name, idx, exp):
    _save_fits(data, None, "", {"frame_type": frame_type, "filter": filter_name, "exposure_s": exp}, None)
    return Path("discarded.fits")


gimg._save_fits = _save_fits
gimg.ImagingService._write_frame_file = _write_frame_file
gimg.ImagingService._auto_save_to_library = _auto_save
gcal.CalibrationService._save_frame = _cal_save
gcal.CalibrationService._register_with_library = lambda self, path: None

from galileo import registration  # noqa: E402

registration.start_startup_ping = lambda *a, **k: None      # a throwaway install must not register


# --- logging and crash evidence ---------------------------------------------------------------------
class _Capture(logging.Handler):
    seen: dict = {}

    def emit(self, record):
        if record.levelno < logging.WARNING:
            return
        COUNTS["log_errors" if record.levelno >= logging.ERROR else "log_warnings"] += 1
        key = (record.name, record.levelname, str(record.msg)[:120])
        n = self.seen.get(key, 0) + 1
        self.seen[key] = n
        if n <= 5 or n % 100 == 0:
            tb = "".join(traceback.format_exception(*record.exc_info))[-2500:] if record.exc_info else None
            globals()["emit"]("log", level=record.levelname, logger=record.name, msg=record.getMessage()[:600], n=n, tb=tb)


logging.getLogger().addHandler(_Capture())
STALL_FILE = open(OUT / "stalls.txt", "a", encoding="utf-8")

# --- run the real application, then start the driver --------------------------------------------------
from PySide6.QtGui import QDesktopServices  # noqa: E402
from PySide6.QtWidgets import QFileDialog  # noqa: E402

QDesktopServices.openUrl = staticmethod(lambda url: (emit("url_not_opened", url=str(url.toString())), True)[1])
for _n in ("getOpenFileName", "getSaveFileName", "getOpenFileNames"):
    setattr(QFileDialog, _n, staticmethod(lambda *a, **k: ("", "")))
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")

from galileo import app as gapp  # noqa: E402

_orig_auto = gapp._start_auto_stacking


def _hook(window):
    _orig_auto(window)
    import driver
    driver.start(sys.modules["__main__"], window)


gapp._start_auto_stacking = _hook

if __name__ == "__main__":
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)   # keep the computer awake for the run
    emit("start", hours=HOURS, pid=os.getpid())
    faulthandler.enable(open(OUT / "fault.txt", "w"), all_threads=True)
    try:
        gapp.main()
    except SystemExit as e:
        emit("app_exit", code=e.code, counts=COUNTS)
        raise
    except BaseException:
        emit("app_crash", tb=traceback.format_exc())
        raise
