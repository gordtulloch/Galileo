# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Remembered Imaging options (Options > Imaging), kept in the shared database (``app_settings``, namespace ``imaging``)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from galileo.metadata import BITPIX_AUTO, BITPIX_CHOICES

logger = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    # The FITS sample format saved frames are written in (IMG-170): "auto" picks the smallest
    # portable type that fits each frame (the historical behaviour), or one of BITPIX_CHOICES'
    # other values forces every frame to that one format.
    "bitpix": BITPIX_AUTO,
    # How much neighbouring mosaic panes overlap, as a percentage of a pane (FRAME-040). Shared by
    # both Framing Assistant entry points (the Imaging tab and the Session Image block).
    "mosaic_overlap_pct": 10.0,
    # Seconds to wait after the mount reports a mosaic re-slew finished, before exposing: a mount
    # stops reporting "slewing" while it is still ringing, and the first frame there is smeared.
    "mosaic_settle_s": 5.0,
    # Where a captured frame goes (IMG-250): UPLOAD_MODES. The names follow INDI's UPLOAD_MODE.
    "upload_mode": "local",
    # The folder "local" and "both" save into; empty means default_local_save_folder().
    "local_save_folder": "",
}

# value -> label of the Imaging screen's dropdown
UPLOAD_MODES = {"local": "Save Local", "download": "Download", "both": "Both"}


def default_local_save_folder() -> Path:
    from galileo.platform import get_data_dir
    return get_data_dir() / "captures"


def local_save_folder(settings: dict[str, Any]) -> Path:
    """The folder locally saved frames are written to."""
    chosen = str(settings.get("local_save_folder") or "").strip()
    return Path(chosen).expanduser() if chosen else default_local_save_folder()

MOSAIC_OVERLAP_RANGE = (0.0, 50.0)
MOSAIC_SETTLE_RANGE = (0.0, 120.0)


NAMESPACE = "imaging"
LEGACY_FILE = "imaging.json"   # one-time import, then renamed *.migrated


def load_imaging_settings() -> dict[str, Any]:
    """The saved options, with a default for anything missing, unreadable or no longer valid."""
    from galileo.settings_store import load_with_legacy
    settings = dict(DEFAULTS)
    raw = load_with_legacy(NAMESPACE, LEGACY_FILE)
    if raw.get("bitpix") in BITPIX_CHOICES:
        settings["bitpix"] = raw["bitpix"]
    overlap = raw.get("mosaic_overlap_pct")
    if isinstance(overlap, (int, float)) and not isinstance(overlap, bool)             and MOSAIC_OVERLAP_RANGE[0] <= overlap <= MOSAIC_OVERLAP_RANGE[1]:
        settings["mosaic_overlap_pct"] = float(overlap)
    settle = raw.get("mosaic_settle_s")
    if (isinstance(settle, (int, float)) and not isinstance(settle, bool)
            and MOSAIC_SETTLE_RANGE[0] <= settle <= MOSAIC_SETTLE_RANGE[1]):
        settings["mosaic_settle_s"] = float(settle)
    if raw.get("upload_mode") in UPLOAD_MODES:
        settings["upload_mode"] = raw["upload_mode"]
    if isinstance(raw.get("local_save_folder"), str):
        settings["local_save_folder"] = raw["local_save_folder"]
    return settings


def save_imaging_settings(settings: dict[str, Any]) -> None:
    from galileo.settings_store import set_namespace
    bitpix = settings.get("bitpix", BITPIX_AUTO)
    overlap = settings.get("mosaic_overlap_pct", DEFAULTS["mosaic_overlap_pct"])
    low, high = MOSAIC_OVERLAP_RANGE
    settle = settings.get("mosaic_settle_s", DEFAULTS["mosaic_settle_s"])
    settle_low, settle_high = MOSAIC_SETTLE_RANGE
    mode = settings.get("upload_mode", DEFAULTS["upload_mode"])
    set_namespace(NAMESPACE, {
        "upload_mode": mode if mode in UPLOAD_MODES else DEFAULTS["upload_mode"],
        "local_save_folder": str(settings.get("local_save_folder") or ""),
        "bitpix": bitpix if bitpix in BITPIX_CHOICES else BITPIX_AUTO,
        "mosaic_overlap_pct": float(min(max(overlap, low), high)),
        "mosaic_settle_s": float(min(max(settle, settle_low), settle_high)),
    })
