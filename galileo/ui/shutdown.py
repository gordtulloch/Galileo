# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""What happens after the window has closed, with a status panel saying so (UI-050).

Stopping some things takes seconds (a plugin stopping the INDI server, sessions ending). The window is
already gone by then, so without the panel Galileo looks as if it has quit while it is still busy.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from galileo.ui import startup_progress

logger = logging.getLogger(__name__)


def shut_down(window: Any, engine_attachment: Any = None) -> None:
    """Stop, in order, the hosted engine, the plugins, Connect Link and the CPU workers.

    A step that fails is logged and the rest still run.
    """
    # Painting the panel pumps the event loop; periodic timers check this flag and skip, so none of them
    # touches a device while it is being closed.
    window._pier_switching = True
    plugins = getattr(window, "_plugin_manager", None)
    steps: list[tuple[str | None, Callable[[], Any]]] = []
    from galileo.ui.app_window._threads import calls_running
    if calls_running():
        # A roof or mount command still under way, finished before its device is closed.
        steps.append(("Waiting for the roof or mount to finish", _wait_for_device_calls))
    if engine_attachment is not None:
        # The desktop's own exit prompts already ran.
        steps.append(("Stopping the device engine", lambda: engine_attachment.close(confirmed=True)))
    if plugins is not None:
        # No heading of its own: each plugin is named as it stops.
        steps.append((None, lambda: plugins.shutdown(startup_progress.report)))
    steps.append(("Closing Connect Link", _close_connect_link))
    steps.append(("Stopping background workers", _stop_workers))

    extra = len(plugins.loaded_names()) if plugins is not None else 0
    with startup_progress.transient_progress(len(steps) + extra):
        for message, step in steps:
            if message:
                startup_progress.report(message)
            try:
                step()
            except Exception:
                logger.exception("%s failed", message or "Stopping plugins")


def _wait_for_device_calls() -> None:
    from PySide6.QtWidgets import QApplication

    from galileo.ui.app_window._threads import wait_for_calls
    wait_for_calls(QApplication.processEvents)


def _close_connect_link() -> None:
    """Close Connect Link's listener and loop if it was ever started (LINK-270); pairings are kept."""
    from galileo.connect_link.host import shutdown_host
    shutdown_host()


def _stop_workers() -> None:
    """Stop the CPU worker pool (SDD §2.3) now rather than leaving atexit to do it after Qt is gone."""
    from galileo.core.compute import shutdown_cpu_executor
    shutdown_cpu_executor(wait=False)
