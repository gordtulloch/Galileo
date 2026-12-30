# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Progress of a slow device connect (EQP-090), without any dependency on Qt.

An adapter calls :func:`report` while it works, from whatever thread it is on. Screens connect through
:func:`run`, so the desktop can show those messages and stay painted; headless, they are only logged.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

logger = logging.getLogger(__name__)

_listeners: list[Callable[[str], None]] = []
_runner: Callable[[Coroutine], Any] | None = None


def report(message: str) -> None:
    logger.info("%s", message)
    for listener in list(_listeners):
        listener(message)


async def settle(seconds: float) -> None:
    """Give devices that have just connected time to bring up the ones attached to them (EQP-100)."""
    if seconds <= 0:
        return
    report(f"Waiting {seconds:g} s for devices to settle")
    await asyncio.sleep(seconds)


def add_listener(listener: Callable[[str], None]) -> None:
    _listeners.append(listener)


def remove_listener(listener: Callable[[str], None]) -> None:
    if listener in _listeners:
        _listeners.remove(listener)


def set_runner(runner: Callable[[Coroutine], Any] | None) -> None:
    global _runner
    _runner = runner


def run(coro: Coroutine) -> Any:
    """``asyncio.run`` for a connect, showing its progress when a screen has installed a runner."""
    return (_runner or asyncio.run)(coro)
