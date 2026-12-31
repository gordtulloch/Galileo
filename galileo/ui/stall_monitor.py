# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Record when the interface stops responding, and what it was doing (LOG-100).

A timer on the GUI thread beats; a daemon thread watches the beat. When it is late by more than the threshold the
watcher takes the GUI thread's Python stack, and once the beat returns (or after :data:`_HANG_S`, if it has not)
logs how long the interface was stalled with that stack, to the run's log and to ``stalls.log``.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from typing import Any

logger = logging.getLogger("galileo.stall")

_BEAT_MS = 50
_THRESHOLD_S = 0.2
_HANG_S = 10.0          # reported while still stalled: it may never come back

_context = "start-up"


def note(context: str) -> None:
    """What the person last did ("switched to imaging"), quoted in the next stall report."""
    global _context
    _context = context


class StallMonitor:
    def __init__(self, threshold_s: float = _THRESHOLD_S) -> None:
        self._threshold = threshold_s
        self._beat = time.monotonic()
        self._gui = threading.get_ident()
        self._stop = threading.Event()
        self._timer: Any = None
        self._thread: threading.Thread | None = None

    def start(self, owner: Any) -> None:
        """Start watching; call on the GUI thread. *owner* (the application) owns the timer."""
        from PySide6.QtCore import QTimer, Qt

        self._gui = threading.get_ident()
        self._timer = QTimer(owner)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start(_BEAT_MS)
        self._beat = time.monotonic()
        self._thread = threading.Thread(target=self._watch, name="stall-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._timer is not None:
            self._timer.stop()
        if self._thread is not None:
            self._thread.join(1.0)

    def _tick(self) -> None:
        self._beat = time.monotonic()

    def _watch(self) -> None:
        stalled_since: float | None = None
        stack = context = ""
        hang_reported = False
        while not self._stop.wait(_BEAT_MS / 1000.0):
            beat = self._beat
            if stalled_since is not None and beat != stalled_since:          # it came back
                logger.warning("Interface stalled for %d ms (%s). It was in:\n%s",
                               round((beat - stalled_since) * 1000), context, stack)
                stalled_since = None
                continue
            late = time.monotonic() - beat
            if late < self._threshold:
                continue
            if stalled_since is None:
                stalled_since, context, hang_reported = beat, _context, False
                frame = sys._current_frames().get(self._gui)
                stack = "".join(traceback.format_stack(frame, limit=25)) if frame is not None else "(no stack)"
            elif late >= _HANG_S and not hang_reported:
                hang_reported = True
                logger.warning("Interface has been stalled for over %d s (%s). It is in:\n%s",
                               int(_HANG_S), context, stack)
