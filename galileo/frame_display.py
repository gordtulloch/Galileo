# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Background preview and statistics for captured frames, so the next exposure never waits for them
(NFR-PERF-040).

One job runs at a time per key (a Pier) and at most one more waits; a newer frame replaces the waiting one,
so a camera that delivers frames faster than they can be drawn drops pictures, not exposures, and only one
spare frame is ever held in memory.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Hashable

logger = logging.getLogger(__name__)


class LatestOnlyQueue:
    """Runs the newest job submitted for each key on a worker thread of that key's own."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[Hashable, Callable[[], None]] = {}
        self._threads: dict[Hashable, threading.Thread] = {}

    def submit(self, key: Hashable, job: Callable[[], None]) -> None:
        """Run *job* soon, in place of any job still waiting under *key*."""
        with self._lock:
            self._pending[key] = job
            if key in self._threads:
                return
            thread = self._threads[key] = threading.Thread(
                target=self._run, args=(key,), name="frame-display", daemon=True)
            thread.start()

    def busy(self, key: Hashable) -> bool:
        with self._lock:
            return key in self._threads

    def wait(self, key: Hashable, timeout: float | None = None) -> None:
        """Block until everything submitted under *key* has run."""
        with self._lock:
            thread = self._threads.get(key)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    def _run(self, key: Hashable) -> None:
        while True:
            with self._lock:
                job = self._pending.pop(key, None)
                if job is None:
                    del self._threads[key]
                    return
            try:
                job()
            except Exception:
                logger.exception("Could not prepare a captured frame for display")
            job = None          # let go of the frame before waiting for the lock again


display_queue = LatestOnlyQueue()
