# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""AutoConfigure: find a Pier's equipment on one INDI or Alpaca server and save it (EQP-080).

The top bar's AutoConfigure dialog asks which kinds of equipment the server has, then for each one
:func:`detect` lists the devices of that kind; a kind with exactly one is taken, a kind with several is
put to the person (``choose``). :func:`apply_choices` saves the result as the Pier's device configuration,
which the Equipment pages then connect from. Nothing here imports Qt.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from galileo.core.devices import DeviceCategory
from galileo.device_ops import scan_devices

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AutoKind:
    """One kind of equipment AutoConfigure can look for. ``key`` is the saved-configuration category and
    the Equipment page id; ``category`` is what the adapters list."""

    key: str
    label: str
    category: DeviceCategory


# The Pier's own devices that live on an INDI/Alpaca server. Weather and safety devices belong to the
# Observatory and the guider is PHD2, so neither is found this way.
AUTO_KINDS: tuple[AutoKind, ...] = (
    AutoKind("camera", "Camera", DeviceCategory.CAMERA),
    AutoKind("mount", "Mount", DeviceCategory.MOUNT),
    AutoKind("filter_wheel", "Filter Wheel", DeviceCategory.FILTER_WHEEL),
    AutoKind("focuser", "Focuser", DeviceCategory.FOCUSER),
    AutoKind("rotator", "Rotator", DeviceCategory.ROTATOR),
    AutoKind("dome", "Dome", DeviceCategory.DOME),
    AutoKind("flat_panel", "Flat Panel", DeviceCategory.FLAT_PANEL),
    AutoKind("switch", "Switch", DeviceCategory.SWITCH),
)

KINDS_BY_KEY = {kind.key: kind for kind in AUTO_KINDS}


class Cancelled(Exception):
    """The person cancelled AutoConfigure; nothing is saved."""


@dataclass
class Detection:
    """What :func:`detect` found. ``chosen`` is the device taken for each kind that had one or more;
    ``missing`` the kinds with none on the server; ``failed`` the kinds whose scan could not be made."""

    chosen: dict[str, str]
    missing: list[str]
    failed: list[str]


def detect(
    keys: Iterable[str], driver: str, server: str, port: int,
    choose: Callable[[AutoKind, list[str]], str | None],
    should_cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[str], None] = lambda _text: None,
) -> Detection:
    """Look on *server* for each kind in *keys*. *choose* picks one of several devices of a kind and returns
    ``None`` when the person backs out. Raises :class:`Cancelled` when *should_cancel* turns true between
    kinds or *choose* returns ``None``."""
    result = Detection({}, [], [])
    for key in keys:
        if should_cancel():
            raise Cancelled
        kind = KINDS_BY_KEY[key]
        progress(f"Looking for {kind.label}…")
        found = scan_devices(kind.category, driver, server, port)
        if found is None:
            result.failed.append(kind.label)
            continue
        if not found:
            result.missing.append(kind.label)
            continue
        if should_cancel():
            raise Cancelled
        pick = found[0] if len(found) == 1 else choose(kind, found)
        if pick is None:
            raise Cancelled
        result.chosen[key] = pick
        logger.info("AutoConfigure: %s -> %r (%d on %s:%s)", kind.label, pick, len(found), server, port)
    return result


def apply_choices(pier, driver: str, server: str, port: int, chosen: dict[str, str]) -> list[str]:
    """Save each chosen device as *pier*'s configuration for its kind; returns the keys saved."""
    from galileo.observatory import set_device_connection
    saved = []
    for key, device_name in chosen.items():
        set_device_connection(pier, key, driver, server, port, device_name)
        saved.append(key)
    return saved
