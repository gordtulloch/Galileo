# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Start a camera's cooler as it connects (EQP-CAM-050).

Whether a camera does so is the *Cool on connect* toggle of its Equipment > Camera panel, and the temperature is the
Target last set for that camera on the Imaging screen. Both live on the camera's saved device configuration. Every
route that connects a camera (the desktop's screens and the engine's device service) calls :func:`cool_on_connect`.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_TARGET_C = -10.0


def cooling_target(config: Any) -> float:
    """The temperature (°C) saved for the camera of *config*, or the default when none has been set."""
    saved = getattr(config, "cool_target_c", None)
    return DEFAULT_TARGET_C if saved is None else float(saved)


async def cool_on_connect(pier: Any, slot: str, camera: Any) -> float | None:
    """If the camera saved in *slot* of *pier* is set to cool on connect, switch the just-connected *camera*'s cooler
    on and return the target; otherwise ``None``. A camera that refuses raises, for the caller to report: the camera
    stays connected either way."""
    from galileo.observatory import get_device_config
    if pier is None or not hasattr(camera, "set_cooler"):
        return None
    config = get_device_config(pier, "camera", slot=slot)
    if config is None or not config.cool_on_connect:
        return None
    target = cooling_target(config)
    await camera.set_temperature(target)
    await camera.set_cooler(True)
    logger.info("Camera %s: cooling to %g °C on connect", config.device_name or slot, target)
    return target


__all__ = ["DEFAULT_TARGET_C", "cool_on_connect", "cooling_target"]
