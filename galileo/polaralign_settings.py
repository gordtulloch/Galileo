# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Saved settings for polar alignment (PLT-080): the accuracy each Pier aims for."""

from __future__ import annotations

from typing import Any

from galileo.polaralign import DEFAULT_TARGET_ARCSEC, MAX_TARGET_ARCSEC, MIN_TARGET_ARCSEC

NAMESPACE = "polar_alignment"
TARGET_KEY = "target_arcsec"


def _clamp(value: Any) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return DEFAULT_TARGET_ARCSEC
    return min(MAX_TARGET_ARCSEC, max(MIN_TARGET_ARCSEC, float(value)))


def load_target_arcsec(pier_key: Any) -> float:
    """The target accuracy saved for the Pier, or the default. Never raises."""
    from galileo.settings_store import get_setting
    return _clamp(get_setting(NAMESPACE, TARGET_KEY, DEFAULT_TARGET_ARCSEC, scope=str(pier_key or "")))


def save_target_arcsec(pier_key: Any, value: float) -> None:
    from galileo.settings_store import set_setting
    set_setting(NAMESPACE, TARGET_KEY, _clamp(value), scope=str(pier_key or ""))
