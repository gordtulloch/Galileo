# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Dome Equipment page (``AppWindow._build_dome_page``), built offscreen (EQP-DOME-010).

Drives the real Qt widgets with a fake Dome backend, the same pattern
test_aux_page.py/test_rotator_page.py use for their own device categories.
"""

from __future__ import annotations

import os
import time
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


class FakeDome:
    """Records commands; reports a configurable shutter/azimuth/park state."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.azimuth = 180.0
        self.shutter_state = "Open"
        self.is_at_park = False
        self.disconnect = AsyncMock()

    async def get_status(self) -> dict:
        return {"azimuth": self.azimuth, "shutter_state": self.shutter_state, "is_at_park": self.is_at_park}

    async def open_shutter(self) -> None:
        self.calls.append("open_shutter")
        self.shutter_state = "Open"

    async def close_shutter(self) -> None:
        self.calls.append("close_shutter")
        self.shutter_state = "Closed"

    async def park(self) -> None:
        self.calls.append("park")
        self.is_at_park = True

    async def abort_slew(self) -> None:
        self.calls.append("abort_slew")


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "dome_page.db")  # throwaway DB, never the user's
    from galileo.ui.app_window import AppWindow

    boxes: list[str] = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(QtWidgets.QMessageBox, kind, staticmethod(lambda *a, **k: boxes.append(a[1])))
    win = AppWindow()
    win.boxes = boxes
    win.app = app
    yield win
    win._window.close()
    db.close()


def _find(obj, cls, text):
    matches = [w for w in obj.findChildren(cls) if getattr(w, "text", lambda: None)() == text]
    assert matches, f"no {cls.__name__} with text {text!r}"
    return matches[0]


def _until(window, condition):
    """Let the worker thread's result reach the page."""
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "the page did not get there"
        window.app.processEvents()
        time.sleep(0.01)


def _button(obj, text):
    return _find(obj, QtWidgets.QPushButton, text)


def _connect(window, adapter):
    """Build the page, and connect it to *adapter* through the real Connect button."""
    page = window._build_dome_page()
    window._connect_device_adapter = lambda *a, **k: adapter
    device_combo = next(c for c in page.findChildren(QtWidgets.QComboBox) if c.isEditable())
    device_combo.setEditText("Dome Simulator")
    _button(page, "Connect").click()
    return page


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_page_keeps_the_shared_connection_line(window):
    """EQP-DOME-010: the Dome page keeps the Driver/Server/Port/Scan + Device/Connect line every Equipment page has."""
    page = window._build_dome_page()
    table = page.findChildren(QtWidgets.QTableWidget)[0]
    assert [table.horizontalHeaderItem(i).text() for i in range(4)] == ["Driver", "Server", "Port", ""]
    combos = page.findChildren(QtWidgets.QComboBox)
    assert [combos[0].itemText(i) for i in range(combos[0].count())] == ["Alpaca", "INDI"]
    for text in ("Scan", "Connect", "Open", "Close", "Park", "Abort"):
        _button(page, text)


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_connect_shows_shutter_azimuth_and_park_chip(window):
    """EQP-DOME-010: connecting shows the shutter state, azimuth, and a Parked/Unparked chip."""
    dome = FakeDome()
    page = _connect(window, dome)

    shutter_labels = [w for w in page.findChildren(QtWidgets.QLabel) if w.text() == "Open"]
    assert shutter_labels
    azimuth_labels = [w for w in page.findChildren(QtWidgets.QLabel) if w.text() == "180.0°"]
    assert azimuth_labels
    _find(page, QtWidgets.QLabel, "Unparked")


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_open_close_park_abort_call_the_adapter(window):
    """EQP-DOME-010: Open/Close/Park/Abort each call straight through to the connected adapter."""
    dome = FakeDome()
    page = _connect(window, dome)

    _button(page, "Close").click()
    _until(window, lambda: _button(page, "Open").isEnabled())
    assert "close_shutter" in dome.calls
    _button(page, "Open").click()
    _until(window, lambda: _button(page, "Park").isEnabled())
    assert "open_shutter" in dome.calls
    _button(page, "Park").click()
    _until(window, lambda: "park" in dome.calls)
    _button(page, "Abort").click()
    assert "abort_slew" in dome.calls


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_a_slow_roof_does_not_hold_up_the_window_or_abort(window):
    """EQP-DOME-010: while the roof is moving the page answers, a second movement is held off and Abort works."""
    import asyncio
    import threading

    stop = threading.Event()

    class SlowRoof(FakeDome):
        async def close_shutter(self) -> None:
            self.calls.append("close_shutter")
            await asyncio.to_thread(stop.wait, 10)
            self.shutter_state = "Closed"

        async def abort_slew(self) -> None:
            await super().abort_slew()
            stop.set()

    dome = SlowRoof()
    page = _connect(window, dome)

    _button(page, "Close").click()
    assert not stop.is_set(), "the click returned while the roof was still moving"
    assert not _button(page, "Open").isEnabled() and not _button(page, "Close").isEnabled()
    assert _button(page, "Abort").isEnabled()
    _until(window, lambda: "close_shutter" in dome.calls)          # the roof is now moving

    _until(window, lambda: "close_shutter" in dome.calls)    # the worker thread has sent it
    _button(page, "Abort").click()
    _until(window, lambda: _button(page, "Close").isEnabled())
    assert dome.calls == ["close_shutter", "abort_slew"]


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_observatory_status_reflects_dome_connection(window):
    """EQP-DOME-010: the Observatory Status panel's Dome row reflects this page's own connection state."""
    page = window._build_dome_page()
    _find(page, QtWidgets.QLabel, "Not connected")

    dome = FakeDome()
    window._connect_device_adapter = lambda *a, **k: dome
    device_combo = next(c for c in page.findChildren(QtWidgets.QComboBox) if c.isEditable())
    device_combo.setEditText("Dome Simulator")
    _button(page, "Connect").click()

    _find(page, QtWidgets.QLabel, "Connected")
    assert not [w for w in page.findChildren(QtWidgets.QLabel) if w.text() == "Not connected"]


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_observatory_status_reads_the_weather_page_without_a_second_connection(window):
    """EQP-DOME-010: the Weather row reads the existing Weather-page accessors (EQP-WX-020) rather than opening its own connection."""
    from galileo.safety import WeatherSafetyRule

    page = _connect(window, FakeDome())

    window._device_pages["weather"] = {
        "connected": lambda: True,
        "get_latest_readings": lambda: {"wind_speed": 5.0},
        "get_rules": lambda: [WeatherSafetyRule(parameter="wind_speed", operator=">=", threshold=20.0, safety_related=True)],
    }
    window._device_pages["dome"]["reload"]()
    _find(page, QtWidgets.QLabel, "Safe")

    window._device_pages["weather"]["get_latest_readings"] = lambda: {"wind_speed": 30.0}
    window._device_pages["dome"]["reload"]()
    unsafe_labels = [w for w in page.findChildren(QtWidgets.QLabel) if w.text().startswith("Unsafe")]
    assert unsafe_labels


class FakeMount:
    def __init__(self, azimuth=90.0) -> None:
        self.azimuth = azimuth

    async def get_status(self) -> dict:
        return {"azimuth": self.azimuth, "tracking": True, "slewing": False, "at_park": False}


@pytest.mark.requirement("TC-DOME-010")
@pytest.mark.priority("P2")
def test_tc_dome_010_page_builds_domeservice_and_slaves_to_mount(window):
    """DOME-010/030: connecting a dome creates the Pier's DomeService; ticking the Slave checkbox
    follows the connected mount, and Sync to mount works with slaving off."""
    dome = FakeDome()
    dome.slewed = []

    async def slew(az):
        dome.slewed.append(az)
    dome.slew_to_azimuth = slew
    page = _connect(window, dome)
    window._device_pages["mount"] = {"adapter": FakeMount(90.0)}
    state = window._device_pages["dome"]
    service = state["get_service"]()
    assert service is not None and service.dome is dome and not service.slaving_enabled

    _button(page, "Sync to mount").click()
    assert dome.slewed == [90.0]

    _find(page, QtWidgets.QCheckBox, "Slave dome to mount").setChecked(True)
    assert service.slaving_enabled
    window._device_pages["dome"]["get_service"]().last_slaved_azimuth = None
    import asyncio
    assert asyncio.run(service.track_mount()) is True
    assert service.mount is window._device_pages["mount"]["adapter"]


@pytest.mark.requirement("TC-DOME-020")
@pytest.mark.priority("P2")
def test_tc_dome_020_session_context_carries_dome_service(window):
    """DOME-020: the session context exposes the Pier's DomeService so Dome blocks use it."""
    dome = FakeDome()
    _connect(window, dome)
    from galileo.ui.session_runner import build_session_context
    ctx = build_session_context(window)
    assert ctx.dome is dome and ctx.dome_service is not None


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
def test_tc_eqp_dome_010_quitting_waits_for_a_command_still_under_way(window):
    """EQP-DOME-010: a background command is finished before Galileo exits, and its thread is not the window's."""
    import threading

    from galileo.ui.app_window._threads import calls_running, start_call, wait_for_calls

    release, finished = threading.Event(), []

    def command():
        release.wait(10)
        finished.append(True)

    thread = start_call(command, lambda _result: None)
    assert thread.parent() is None and calls_running()

    wait_for_calls(release.set)

    assert finished == [True] and not calls_running()
    _until(window, lambda: True)
