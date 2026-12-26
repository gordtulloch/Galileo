# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""Automatic stacking once every Pier has been idle for a set time (PROC-150). Off unless the user turns it on."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from collections.abc import Callable

from galileo import features, settings_store
from galileo.processing.batch import StackJob, get_stack_queue
from galileo.processing.settings import NAMESPACE, load_settings

logger = logging.getLogger(__name__)

_TICK_S = 60.0
#: Only sessions this recent are stacked by themselves, so that turning this on does not stack the whole Library.
RECENT_DAYS = 2


class AutoStacker:
    def __init__(self, busy: Callable[[], bool], submit: Callable[[StackJob], None] | None = None) -> None:
        self._busy = busy
        self._submit = submit or (lambda job: get_stack_queue().submit(job))
        self._last_activity = time.monotonic()
        self._stopped = threading.Event()

    def note_activity(self, _event: object = None) -> None:
        self._last_activity = time.monotonic()

    def start(self) -> None:
        from galileo.bus import FrameCapturedEvent, get_bus

        get_bus().subscribe(FrameCapturedEvent, self.note_activity)
        threading.Thread(target=self._run, daemon=True, name="auto-stack").start()

    def stop(self) -> None:
        self._stopped.set()

    def _run(self) -> None:
        while not self._stopped.wait(_TICK_S):
            try:
                self.tick()
            except Exception:
                logger.exception("Automatic stacking check failed")

    def tick(self, now: float | None = None) -> bool:
        """Queue the recent sessions not yet stacked, if it is on and everything has been idle long enough."""
        now = time.monotonic() if now is None else now
        settings = load_settings()
        if not settings.auto_stack or not features.is_enabled("auto_stack"):
            return False
        if self._busy():
            self._last_activity = now
            return False
        if now - self._last_activity < settings.auto_stack_minutes * 60:
            return False
        done = set(settings_store.get_setting(NAMESPACE, "auto_stacked") or [])
        new = [key for key in _recent_sessions() if key not in done]
        if not new:
            return False
        settings_store.set_setting(NAMESPACE, "auto_stacked", sorted(done | set(new))[-500:])
        self._submit(StackJob(session_ids=tuple(key.split(":")[0] for key in new), recipe=settings.auto_stack_recipe))
        return True


def _recent_sessions() -> list[str]:
    """``<session id>:<frames>`` for each recent light session with something to stack; more frames make a new key."""
    from galileo.library.core.utils import session_light_frames
    from galileo.library.models import fitsSession

    since = dt.datetime.now().astimezone().date() - dt.timedelta(days=RECENT_DAYS)
    keys = []
    for session in fitsSession.select().where(fitsSession.fitsSessionDate >= since):
        if (session.fitsSessionObjectName or "") in ("", "Bias", "Dark", "Flat", "FlatDark"):
            continue
        frames = len(session_light_frames(session, calibrated_only=False))
        if frames >= 2:
            keys.append(f"{session.fitsSessionId}:{frames}")
    return keys
