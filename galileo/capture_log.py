# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The record of every capture (LOG-080): when it starts, is asked to stop and really ends, with the object, frame
number and live stack size, and whether an earlier run was still going. It goes to ``capture.log``, which is appended
to across restarts (:mod:`galileo.diagnostics`), and to the run's main log."""

from __future__ import annotations

import contextlib
import contextvars
import itertools
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

LOGGER_NAME = "galileo.capture"
logger = logging.getLogger(LOGGER_NAME)


@dataclass
class _Run:
    number: int
    service: Any
    total: int
    started: float


_numbers = itertools.count(1)
_lock = threading.Lock()
_active: dict[int, _Run] = {}       # runs that have started and not yet ended, in any thread
_current: contextvars.ContextVar[_Run | None] = contextvars.ContextVar("galileo_capture_run", default=None)


def _state(service: Any) -> str:
    return (f"object={service.object_name!r} frames_done={service.series_done}/{service.series_total} "
            f"stack={service.stack_frame_count} stop_requested={service.stop_requested}")


def _describe(run: _Run) -> str:
    return f"run {run.number} (service {id(run.service):#x}, {time.monotonic() - run.started:.0f} s old)"


@contextlib.contextmanager
def capture_run(service: Any, kind: str, total: int, duration: float, filter_name: str, frame_type: str):
    """Log the start and the real end of one series or mosaic on *service*."""
    run = _Run(next(_numbers), service, total, time.monotonic())
    with _lock:
        others = list(_active.values())
        _active[run.number] = run
    if others:
        same = any(o.service is service or o.service._camera is service._camera for o in others)
        logger.log(logging.WARNING if same else logging.INFO, "run %d: STARTING WHILE STILL RUNNING%s: %s", run.number,
                   " on the same camera or screen" if same else " on another camera",
                   ", ".join(_describe(o) for o in others))
    logger.info("run %d START %s: %d x %g s %s filter=%r live_stack=%s pier=%r service=%#x object=%r "
                "stack_before=%d", run.number, kind, total, duration, frame_type, filter_name,
                service.live_stack_enabled, service._notice_pier(), id(service), service.object_name,
                service.stack_frame_count)
    token = _current.set(run)
    outcome = "completed"
    try:
        yield
        if service.stop_requested:
            outcome = "stopped"
    except BaseException as exc:
        outcome = f"failed ({type(exc).__name__}: {exc})"
        raise
    finally:
        _current.reset(token)
        with _lock:
            _active.pop(run.number, None)
        logger.info("run %d END %s after %.0f s: %s", run.number, outcome, time.monotonic() - run.started,
                    _state(service))


def frame(service: Any, event: str, index: int) -> None:
    """Log *event* for frame *index* of the run this thread is in."""
    run = _current.get()
    if run is not None:
        logger.info("run %d frame %d/%d %s: %s", run.number, index, run.total, event, _state(service))


def note(service: Any, message: str, *args: Any) -> None:
    """Log something done to *service* from outside its run (a Stop, a refused Capture), with the runs still going."""
    with _lock:
        runs = [_describe(r) for r in _active.values() if r.service is service]
    text = message % args if args else message
    logger.info("%s [%s; running on this screen: %s]", text, _state(service), ", ".join(runs) or "none")
