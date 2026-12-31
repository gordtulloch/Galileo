# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Show a slow connect's progress in the status bar and a progress dialog (EQP-090)."""

from __future__ import annotations

import asyncio
import queue
from collections.abc import Coroutine
from typing import Any

from PySide6.QtCore import QEventLoop, Qt, QThread
from PySide6.QtWidgets import QApplication, QProgressDialog

from galileo import connect_status
from galileo.ui import startup_progress
from galileo.ui.later import call_later


def install(window) -> None:
    """Make connects made from *window*'s screens report there."""
    connect_status.set_runner(lambda coro: _run(window, coro))


def _run(window, coro: Coroutine) -> Any:
    app = QApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return asyncio.run(coro)

    messages: queue.SimpleQueue[str] = queue.SimpleQueue()
    dialog: QProgressDialog | None = None
    last = ""

    def show() -> None:
        nonlocal dialog, last
        while not messages.empty():
            last = messages.get()
            if dialog is None:       # only a connect that has something to say gets a dialog
                dialog = QProgressDialog(last, "", 0, 0, window)
                dialog.setCancelButton(None)
                dialog.setWindowTitle("Connecting device")
                dialog.setWindowModality(Qt.WindowModality.WindowModal)
                dialog.setMinimumWidth(460)
                dialog.setMinimumDuration(0)
                dialog.show()
            dialog.setLabelText(last)
            window.statusBar().showMessage(last)
            startup_progress.begin_detail(last)      # the splash, during start-up or a Pier switch
        if dialog is not None:
            # No clicks while connecting: they could start a second connect inside this one.
            app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    async def watch() -> Any:
        task = asyncio.ensure_future(coro)
        while not task.done():
            await asyncio.wait({task}, timeout=0.1)
            show()
        return task.result()

    connect_status.add_listener(messages.put)
    try:
        return asyncio.run(watch())
    finally:
        connect_status.remove_listener(messages.put)
        show()
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()
            # After the screen's own "Connected"/"Could not connect" line, so the outcome stays readable.
            call_later(window, 0, lambda text=last: window.statusBar().showMessage(text, 10000))
