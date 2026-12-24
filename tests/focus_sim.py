# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""A simulated focuser with speed, start delay and backlash, reachable through both real adapters.

:class:`Motion` is the mechanics. :class:`SimAlpacaFocuser` is the real ``AlpacaFocuserAdapter`` with its HTTP
calls answered by a ``Motion``; :class:`SlowFocuserServer` is the loopback INDI server with its focuser driven by
one, so the real ``IndiFocuserAdapter`` and INDI client are exercised over the wire.
"""

from __future__ import annotations

import threading
import time
from xml.sax.saxutils import quoteattr

from galileo.adapters.alpaca import AlpacaFocuserAdapter

from tests.indi_fake_server import FakeIndiServer, sw_vec

FOCUSER = "Focuser Simulator"


class Motion:
    """The motor position is what the focuser reports; the optical position is where the drawtube really is.
    With *backlash* steps of slack the drawtube lags the motor by that much after an outward move and matches
    it after an inward one. ``speed=None`` moves instantly."""

    def __init__(self, position: int = 5000, *, speed: float | None = None, delay: float = 0.0,
                 backlash: int = 0, lands_short: int = 0) -> None:
        self.speed, self.delay, self.backlash, self.lands_short = speed, delay, backlash, lands_short
        self.commands: list[int] = []
        self.commands_while_moving = 0
        self._lock = threading.RLock()
        self._origin = self._target = position
        self._started = 0.0
        self._optical = position

    def _motor(self) -> int:
        if self.speed is None:
            return self._target
        travelled = max(0.0, time.monotonic() - self._started - self.delay) * self.speed
        distance = self._target - self._origin
        if travelled >= abs(distance):
            return self._target
        return self._origin + int(travelled if distance > 0 else -travelled)

    def _settle_slack(self, motor: int) -> None:
        self._optical = min(max(self._optical, motor - self.backlash), motor)

    @property
    def position(self) -> int:
        with self._lock:
            motor = self._motor()
            self._settle_slack(motor)
            return motor

    @property
    def optical(self) -> int:
        with self._lock:
            self._settle_slack(self._motor())
            return self._optical

    @property
    def moving(self) -> bool:
        with self._lock:
            return self._motor() != self._target

    def command(self, target: int) -> None:
        with self._lock:
            if self.moving:
                self.commands_while_moving += 1
            here = self.position
            self.commands.append(target)
            self._origin, self._target = here, target - self.lands_short
            self._started = time.monotonic()
            self._settle_slack(self._motor())

    def halt(self) -> None:
        with self._lock:
            here = self.position
            self._origin = self._target = here


class SimAlpacaFocuser(AlpacaFocuserAdapter):
    """The Alpaca focuser adapter talking to a :class:`Motion` instead of HTTP."""

    def __init__(self, motion: Motion, *, absolute: bool = True, max_step: int = 60000) -> None:
        super().__init__(host="sim.invalid", port=1)
        self.motion = motion
        self.absolute, self.max_step, self.position = absolute, max_step, motion.position

    async def _get(self, attribute: str, timeout: float = 10.0, **extra):
        values = {
            "absolute": self.absolute, "maxstep": self.max_step, "maxincrement": self.max_step,
            "position": self.motion.position, "ismoving": self.motion.moving, "temperature": 5.0,
        }
        return values[attribute]

    async def _put(self, attribute: str, **body) -> None:
        if attribute == "halt":
            self.motion.halt()
        elif attribute == "move":
            sent = body["Position"]
            self.motion.command(sent if self.absolute else self.motion.position + sent)


class SlowFocuserServer(FakeIndiServer):
    """The fake INDI server with an absolute focuser that takes time to move: Busy with the current position
    while moving, then Ok with the position actually reached."""

    def __init__(self, motion: Motion) -> None:
        self.motion = motion
        super().__init__()
        self.devices[FOCUSER]["on_connect"].append(
            sw_vec(FOCUSER, "FOCUS_ABORT_MOTION", {"ABORT": False}, rule="AtMostOne"))

    def _echo(self, sock, tag, dev, name, values):
        if name == "ABS_FOCUS_POSITION" and name not in self.refusals:
            self.motion.command(int(float(values["FOCUS_ABSOLUTE_POSITION"])))
            threading.Thread(target=self._report, args=(sock,), daemon=True).start()
            return
        if name == "FOCUS_ABORT_MOTION":
            self.motion.halt()
        super()._echo(sock, tag, dev, name, values)

    def _report(self, sock) -> None:
        def send(state: str) -> None:
            self._send(sock, f'<setNumberVector device={quoteattr(FOCUSER)} name="ABS_FOCUS_POSITION" state="{state}">'
                             f'<oneNumber name="FOCUS_ABSOLUTE_POSITION">{self.motion.position}</oneNumber>'
                             '</setNumberVector>')

        while self._running and self.motion.moving:
            send("Busy")
            time.sleep(0.02)
        send("Ok")
