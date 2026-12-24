# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""How a focuser is moved: when a move is complete, which side it approaches from and how far it may go
(FOC-070, FOC-140).

Pure functions with no Qt or database access, shared by both transport adapters, autofocus and manual focus so
that each rule exists once. Backlash is compensated here and nowhere else.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from galileo.exceptions import DeviceError

POSITION_TOLERANCE = 2          # steps a stopped focuser may be from the requested position
STALL_GRACE_S = 2.0             # how long a focuser that is at rest elsewhere may take to report arriving
TIMEOUT_BASE_S = 30.0
MIN_STEPS_PER_S = 50.0          # slower than any focuser expected: sets how long a long move may take


def move_timeout(distance: int) -> float:
    """The longest a move of *distance* steps may take."""
    return TIMEOUT_BASE_S + abs(distance) / MIN_STEPS_PER_S


class ArrivalCheck:
    """Decides, from repeated readings, whether a move has finished."""

    def __init__(self, target: int, name: str) -> None:
        self.target, self.name = target, name
        self._last: int | None = None
        self._since = time.monotonic()

    def arrived(self, position: int, busy: bool) -> bool:
        """``True`` once the focuser is at rest on the target. Raises ``DeviceError`` once it has been at rest
        somewhere else, without moving, for ``STALL_GRACE_S``."""
        now = time.monotonic()
        if busy or position != self._last:
            self._last, self._since = position, now
        if busy:
            return False
        if abs(position - self.target) <= POSITION_TOLERANCE:
            return True
        if now - self._since >= STALL_GRACE_S:
            raise DeviceError(f"{self.name} stopped at {position} instead of {self.target}.")
        return False


def _whole(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def travel_range(focuser, travel_min: int | None = None, travel_max: int | None = None) -> tuple[int | None, int | None]:
    """``(lowest, highest)`` position *focuser* may be sent to: its own ``0..max_step`` narrowed by the user's
    limits (*travel_min* / *travel_max*, else the ones the focuser was configured with). ``None`` is no limit.

    A relative-only focuser that cannot report a position counts from wherever it was connected, so only the
    user's limits apply to it."""
    low = travel_min if travel_min is not None else _whole(getattr(focuser, "travel_min", None))
    high = travel_max if travel_max is not None else _whole(getattr(focuser, "travel_max", None))
    if getattr(focuser, "absolute", None) is not False:
        low = max(0, low or 0)
        own = _whole(getattr(focuser, "max_step", None))
        if own is not None:
            high = own if high is None else min(high, own)
    return low, high


async def approach(move: Callable[[int], Awaitable[object]], target: int, overshoot: int,
                   low: int | None = 0) -> None:
    """Move to *target* so that it is reached going outward: first *overshoot* steps below it, then out to it.
    Both moves are complete before the next begins, because *move* returns only when the focuser has stopped."""
    if overshoot > 0:
        before = target - overshoot if low is None else max(low, target - overshoot)
        if before < target:
            await move(before)
    await move(target)
