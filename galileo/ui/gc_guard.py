# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Keep the cyclic garbage collector from running Qt destructors on a worker thread.

Python runs the collector on whichever thread happens to allocate when a threshold is passed. If that is a
worker thread and the garbage includes a ``QObject`` held in a reference cycle, the object is destroyed off
the GUI thread: while the GUI thread is delivering an event to it that is a segmentation fault (seen after a
live plugin install), and while the GUI thread is building widgets it can deadlock.

:func:`collect_on_gui_thread` is the protection for the desktop app: automatic collection is switched off
and a timer on the GUI thread collects instead. Reference counting still frees everything that is not in a
cycle. :func:`gc_paused` covers the same loader threads where no such timer is running.
"""

from __future__ import annotations

import contextlib
import gc
import threading
from typing import Any

_COLLECT_INTERVAL_MS = 200

_lock = threading.Lock()
_paused = 0
_was_enabled = False


@contextlib.contextmanager
def gc_paused():
    """Disable the cyclic collector while a worker thread does allocation-heavy work."""
    global _paused, _was_enabled
    with _lock:
        if _paused == 0:
            _was_enabled = gc.isenabled()
            gc.disable()
        _paused += 1
    try:
        yield
    finally:
        with _lock:
            _paused -= 1
            if _paused == 0 and _was_enabled:
                gc.enable()


def collect_if_due() -> int | None:
    """Collect the oldest generation whose threshold has been passed, on the calling thread.

    Returns the generation collected, or None when nothing was due.
    """
    if gc.isenabled():
        gc.disable()                        # something switched automatic collection back on
    counts, thresholds = gc.get_count(), gc.get_threshold()
    for generation in (2, 1, 0):
        if thresholds[0] and counts[generation] > thresholds[generation]:
            gc.collect(generation)
            return generation
    return None


def collect_on_gui_thread(app: Any) -> Any:
    """Switch automatic collection off and collect from a timer owned by *app* (call on the GUI thread)."""
    from PySide6.QtCore import QTimer

    gc.disable()
    timer = QTimer(app)
    timer.timeout.connect(collect_if_due)
    timer.start(_COLLECT_INTERVAL_MS)
    return timer
