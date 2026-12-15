# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""AutoConfigure: find a Pier's equipment on one INDI or Alpaca server and save it (EQP-080).

The top bar's AutoConfigure dialog asks which kinds of equipment the server has, then for each one
:func:`detect` lists the devices of that kind; a kind with exactly one is taken, a kind with several is
put to the person (``choose``), who gives each a role: Primary, Secondary (kinds that can have more than
one) or Ignore. :func:`apply_choices` saves the result as the Pier's device configuration,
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
    multi: bool = False         # the Pier can hold more than one (Secondary), saved as "<key>_2", "<key>_3", ...


# The Pier's own devices that live on an INDI/Alpaca server. Weather and safety devices belong to the
# Observatory and the guider is PHD2, so neither is found this way.
AUTO_KINDS: tuple[AutoKind, ...] = (
    AutoKind("camera", "Camera", DeviceCategory.CAMERA, multi=True),
    AutoKind("mount", "Mount", DeviceCategory.MOUNT),
    AutoKind("filter_wheel", "Filter Wheel", DeviceCategory.FILTER_WHEEL),
    AutoKind("focuser", "Focuser", DeviceCategory.FOCUSER, multi=True),
    AutoKind("rotator", "Rotator", DeviceCategory.ROTATOR),
    AutoKind("dome", "Dome", DeviceCategory.DOME),
    AutoKind("flat_panel", "Flat Panel", DeviceCategory.FLAT_PANEL),
    AutoKind("switch", "Switch", DeviceCategory.SWITCH),
)

KINDS_BY_KEY = {kind.key: kind for kind in AUTO_KINDS}

PRIMARY, SECONDARY, IGNORE = "Primary", "Secondary", "Ignore"


def slot_for(key: str, index: int) -> str:
    """The saved-configuration slot of the *index*-th device (0 = Primary) of kind *key*."""
    return "primary" if index == 0 else f"{key}_{index + 1}"


def devices_from_roles(roles: dict[str, str]) -> list[str] | None:
    """Turn the user's ``{device: Primary/Secondary/Ignore}`` into the ordered device list (Primary first,
    Secondaries in the order given). ``None`` if the roles are unusable: more than one Primary, or a
    Secondary with no Primary."""
    primaries = [name for name, role in roles.items() if role == PRIMARY]
    secondaries = [name for name, role in roles.items() if role == SECONDARY]
    if len(primaries) > 1 or (secondaries and not primaries):
        return None
    return primaries + secondaries


class Cancelled(Exception):
    """The person cancelled AutoConfigure; nothing is saved."""


@dataclass
class Detection:
    """What :func:`detect` found. ``chosen`` is the devices taken for each kind, Primary first then any
    Secondary (a kind whose devices were all ignored is absent);
    ``missing`` the kinds with none on the server; ``failed`` the kinds whose scan could not be made."""

    chosen: dict[str, list[str]]
    missing: list[str]
    failed: list[str]


def detect(
    keys: Iterable[str], driver: str, server: str, port: int,
    choose: Callable[[AutoKind, list[str]], list[str] | None],
    should_cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[str], None] = lambda _text: None,
) -> Detection:
    """Look on *server* for each kind in *keys*. *choose* is given the several devices of a kind and returns
    the ones to use, Primary first (empty to ignore them all), or ``None`` when the person backs out. Raises :class:`Cancelled` when *should_cancel* turns true between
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
        picks = [found[0]] if len(found) == 1 else choose(kind, found)
        if picks is None:
            raise Cancelled
        if picks:
            result.chosen[key] = picks
        logger.info("AutoConfigure: %s -> %r (%d on %s:%s)", kind.label, picks, len(found), server, port)
    return result


def apply_choices(pier, driver: str, server: str, port: int, chosen: dict[str, list[str]]) -> list[str]:
    """Save the chosen devices as *pier*'s configuration for each kind (Primary, then Secondaries in their
    own slots; a slot of that kind left over from before is removed); returns the keys saved."""
    from galileo.observatory import delete_device_config, list_device_config_slots, set_device_connection
    saved = []
    for key, names in chosen.items():
        slots = [slot_for(key, i) for i in range(len(names))]
        for slot, device_name in zip(slots, names, strict=True):
            set_device_connection(pier, key, driver, server, port, device_name, slot=slot)
        if KINDS_BY_KEY[key].multi:
            for stale in set(list_device_config_slots(pier, key)) - set(slots):
                delete_device_config(pier, key, slot=stale)
        saved.append(key)
    return saved
