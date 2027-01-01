# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Connect the devices of one Startup Sequence number together, for the Equipment screens (EQP-100).

The screens connect their own devices one after another. Before they run for a number, :func:`preconnect` connects
that number's saved devices at once; each screen then takes its ready adapter with :func:`take_prepared` in place of
connecting. A device that cannot be prepared here is simply left for its screen to connect as before.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from galileo.core.devices import DeviceCategory

logger = logging.getLogger(__name__)

#: The saved categories whose screens can take a ready adapter (also their Equipment page ids).
_CATEGORIES = {
    "camera": DeviceCategory.CAMERA, "mount": DeviceCategory.MOUNT, "focuser": DeviceCategory.FOCUSER,
    "filter_wheel": DeviceCategory.FILTER_WHEEL, "rotator": DeviceCategory.ROTATOR, "dome": DeviceCategory.DOME,
    "flat_panel": DeviceCategory.FLAT_PANEL, "switch": DeviceCategory.SWITCH,
}


def _key(category: Any, driver: str, server: str, port: int, device_name: str) -> tuple:
    return category, driver, (server or "").strip() or "localhost", int(port), device_name


def _already_connected(window: Any, category: str, slot: str) -> bool:
    """Whether the screen holds this device already. ``True`` when that cannot be told: a second connection that is
    then thrown away would disconnect the live device."""
    if category == "camera":
        label = "primary camera" if slot == "primary" else slot.replace("_", " ")
        return label in window._camera_backends
    from galileo.current_object import pier_key
    adapter_for = (window._device_pages.get(category) or {}).get("adapter_for")
    if adapter_for is None:
        return True
    held = adapter_for(pier_key(window._current_pier))
    if category == "focuser":
        return slot in (held or {})
    return held is not None


def _wanted(window: Any, level: int) -> list[tuple[tuple, str, Any]]:
    """``(key, slot, configure)`` for each device of *level* that its screen is about to connect."""
    from galileo.mount_ops import apply_site
    from galileo.observatory import list_device_configs, startup_order_of

    configs = list_device_configs(window._current_pier)
    primary = {c.category: c for c in configs if c.slot == "primary"}
    wanted: list[tuple[tuple, str, Any]] = []
    reachable: dict[tuple[str, int], bool] = {}
    for cfg in configs:
        category = _CATEGORIES.get(cfg.category)
        if category is None or not cfg.device_name or startup_order_of(cfg) != level:
            continue
        if cfg.category not in window._device_pages or _already_connected(window, cfg.category, cfg.slot):
            continue
        shared = primary.get(cfg.category, cfg)     # a screen's extra slots use the primary's connection fields
        key = _key(category, shared.driver, shared.server, shared.port, cfg.device_name)
        _, _, server, port, _ = key
        if (server, port) not in reachable:
            reachable[server, port] = window._server_reachable(server, port)
        if not reachable[server, port]:
            continue
        configure = None
        if cfg.category == "mount":
            def configure(adapter: Any, observatory: Any = window._current_observatory) -> None:
                apply_site(adapter, observatory)
        wanted.append((key, cfg.slot, configure))
    return wanted


async def _connect_one(window: Any, key: tuple, slot: str, configure: Any) -> Any:
    """Connect one device the way its screen would (through the device service when that is on); ``None`` after
    logging why not."""
    from galileo import desktop_devices

    category, driver, server, port, name = key
    try:
        if desktop_devices.enabled():
            return await desktop_devices.service().connect_device(
                desktop_devices.pier_id(window._current_pier), category.value, slot, driver, server, port, name,
                configure)
        adapter = window._make_adapter(category, driver, server, port, name)
        if configure is not None:
            configure(adapter)
        await adapter.connect()
    except Exception:
        logger.exception("Could not connect %s %r at %s:%s", category.value, name, server, port)
        return None
    return adapter


async def _connect_together(window: Any, wanted: list[tuple[tuple, str, Any]]) -> dict[tuple, Any]:
    """Connect them at once; one physical INDI device serving two categories takes them in turn."""
    groups: dict[tuple, list[tuple[tuple, str, Any]]] = {}
    for item in wanted:
        category, driver, server, port, name = item[0]
        groups.setdefault((server, port, name, None if driver == "INDI" else category), []).append(item)
    done: dict[tuple, Any] = {}

    async def connect(group: list[tuple[tuple, str, Any]]) -> None:
        for key, slot, configure in group:
            done[key] = await _connect_one(window, key, slot, configure)

    await asyncio.gather(*(connect(g) for g in groups.values()))
    return done


def preconnect(window: Any, level: int) -> None:
    """Connect *level*'s devices together, ready for the screens. Never raises."""
    from galileo import connect_status

    if window._current_pier is None:
        return
    try:
        wanted = _wanted(window, level)
        if len(wanted) < 2:                 # nothing to gain: leave it to the screen
            return
        started = time.perf_counter()
        window._prepared = connect_status.run(_connect_together(window, wanted))
        logger.info("Connected %d device(s) of Startup Sequence %d together in %.1fs",
                    sum(a is not None for a in window._prepared.values()), level, time.perf_counter() - started)
    except Exception:
        logger.exception("Could not connect Startup Sequence %d together; connecting one at a time", level)


def take_prepared(window: Any, category: Any, driver: str, server: str, port: int,
                  device_name: str) -> tuple[bool, Any]:
    """``(True, adapter)`` for a device :func:`preconnect` handled (``None`` if it failed), else ``(False, None)``."""
    prepared = getattr(window, "_prepared", None)
    key = _key(category, driver, server, port, device_name)
    if not prepared or key not in prepared:
        return False, None
    return True, prepared.pop(key)


def release_unused(window: Any) -> None:
    """Disconnect whatever no screen took."""
    prepared, window._prepared = getattr(window, "_prepared", None), {}
    for key, adapter in (prepared or {}).items():
        if adapter is None:
            continue
        logger.warning("No screen took the connection to %r; disconnecting it", key[4])
        try:
            from galileo import desktop_devices
            desktop_devices.forget(adapter)
            asyncio.run(adapter.disconnect())
        except Exception:
            logger.exception("Could not disconnect %r", key[4])
