# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""INDI adapter(s) for dome devices."""

from __future__ import annotations

from galileo.adapters import indi_client as ic
from galileo.adapters.indi._base import IndiAdapter
from galileo.core.devices import DeviceCategory
from galileo.exceptions import DeviceError

#: Longest a roll-off roof may take to open or close.
ROOF_TIMEOUT_S = 180.0


class IndiDomeAdapter(IndiAdapter):
    def __init__(self, host: str = "localhost", port: int = 7624, **kwargs) -> None:
        super().__init__(DeviceCategory.DOME, host, port, **kwargs)
        self.azimuth = 0.0
        self.shutter_state = "Closed"
        self.is_at_park = True

    async def slew_to_azimuth(self, azimuth: float) -> None:
        self._log_interaction("slew_to_azimuth", azimuth=azimuth)
        self._set_num("ABS_DOME_POSITION", {"DOME_ABSOLUTE_POSITION": azimuth})
        self.azimuth = azimuth

    def _is_roll_off(self) -> bool:
        """A roll-off roof: it parks and unparks but has no shutter and no azimuth, so parking is what closes it
        (INDI's ``indi_rolloff_dome`` and the drivers like it). A rotating dome is never taken for one -- parking
        it leaves the slit where it was."""
        if self._client is None:
            return False

        def has(name: str) -> bool:
            return self._client.get_property(self.device_name, name) is not None

        return has("DOME_PARK") and not (
            has("DOME_SHUTTER") or has("ABS_DOME_POSITION") or has("REL_DOME_POSITION"))

    async def _move_roof(self, close: bool) -> None:
        """Park (close) or unpark (open) a roll-off roof and wait until the driver says it got there."""
        element, verb = ("PARK", "close") if close else ("UNPARK", "open")
        if self._sw("DOME_PARK", element) and self._state("DOME_PARK") in (ic.OK, ic.IDLE):
            self.shutter_state, self.is_at_park = ("Closed" if close else "Open"), close
            return
        seq = self._c().blob_seq(self.device_name, "DOME_PARK")
        self.shutter_state, self.is_at_park = ("Closing" if close else "Opening"), False
        self._set_sw("DOME_PARK", {"PARK": close, "UNPARK": not close})
        await self._wait_not_busy("DOME_PARK", ROOF_TIMEOUT_S, f"{verb} the roof", after_seq=seq)
        if not self._sw("DOME_PARK", element):
            self.shutter_state = "Error"
            raise DeviceError(f"INDI {self.device_name!r} did not {verb} the roof")
        self.shutter_state, self.is_at_park = ("Closed" if close else "Open"), close

    def _read_roof(self) -> None:
        state, parked = self._state("DOME_PARK"), self._sw("DOME_PARK", "PARK")
        if state == ic.BUSY:
            self.shutter_state = "Closing" if parked else "Opening"
        elif state == ic.ALERT:
            self.shutter_state = "Error"
        elif parked:
            self.shutter_state = "Closed"
        else:
            self.shutter_state = "Open" if self._sw("DOME_PARK", "UNPARK") else "Unknown"
        self.is_at_park = self.shutter_state == "Closed"

    async def open_shutter(self) -> None:
        self._log_interaction("open_shutter")
        if self._is_roll_off():
            await self._move_roof(close=False)
            return
        self._set_sw("DOME_SHUTTER", {"SHUTTER_OPEN": True, "SHUTTER_CLOSE": False})
        self.shutter_state = "Open"

    async def close_shutter(self) -> None:
        self._log_interaction("close_shutter")
        if self._is_roll_off():
            await self._move_roof(close=True)
            return
        self._set_sw("DOME_SHUTTER", {"SHUTTER_OPEN": False, "SHUTTER_CLOSE": True})
        self.shutter_state = "Closed"

    async def park(self) -> None:
        self._log_interaction("park")
        self._set_sw("DOME_PARK", {"PARK": True, "UNPARK": False})
        self.is_at_park = True

    async def unpark(self) -> None:
        self._log_interaction("unpark")
        self._set_sw("DOME_PARK", {"PARK": False, "UNPARK": True})
        self.is_at_park = False

    async def abort_slew(self) -> None:
        self._log_interaction("abort_slew")
        self._set_sw("DOME_ABORT_MOTION", {"ABORT": True})

    async def get_status(self) -> dict:
        """Live status from ``DOME_SHUTTER``, ``ABS_DOME_POSITION`` and
        ``DOME_PARK`` — each read defensively, since a shutter-less or
        non-absolute-positioning dome won't define every property."""
        shutter_open = self._sw("DOME_SHUTTER", "SHUTTER_OPEN")
        if shutter_open is not None:
            self.shutter_state = "Open" if shutter_open else "Closed"
        azimuth = self._num("ABS_DOME_POSITION", "DOME_ABSOLUTE_POSITION")
        if azimuth is not None:
            self.azimuth = azimuth
        parked = self._sw("DOME_PARK", "PARK")
        if self._is_roll_off():
            self._read_roof()
        elif parked is not None:
            self.is_at_park = parked
        return {
            **self._driver_info(),
            "shutter_state": self.shutter_state,
            "azimuth": self.azimuth,
            "is_at_park": self.is_at_park,
        }
