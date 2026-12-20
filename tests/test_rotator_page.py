# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Rotator Equipment page (``AppWindow._build_rotator_page``), built offscreen.

Drives the real Qt widgets with a fake rotator adapter — the first UI-level
tests in the suite — covering the parts a user sees and touches: the shared
connection line every Equipment page has, connect/status display, Goto,
Reverse and backlash availability. EQP-ROT-010 covers the position display and
move commands. Field derotation is not on the screen in the initial release.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from galileo.exceptions import DevicePropertyError


class FakeRotator:
    """Records commands; reports a configurable status."""

    def __init__(self, backlash_supported: bool = False) -> None:
        self.calls: list[tuple] = []
        self.status = {
            "name": "Fake Rotator", "position": 158.29, "mechanical_position": 12.5,
            "is_moving": False, "reverse": False, "can_sync": True, "max_angle": 360.0,
            "backlash": 0.5 if backlash_supported else None, "backlash_supported": backlash_supported,
        }

    async def get_status(self):
        return dict(self.status)

    async def move_to_angle(self, angle):
        self.calls.append(("move_to_angle", angle))

    async def set_reverse(self, reverse):
        self.calls.append(("set_reverse", reverse))

    async def sync_position(self, angle):
        self.calls.append(("sync_position", angle))

    async def set_backlash(self, steps):
        self.calls.append(("set_backlash", steps))
        if not self.status["backlash_supported"]:
            raise DevicePropertyError("no backlash on this driver")


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "rotator_page.db")  # throwaway DB, never the user's
    from galileo.ui.app_window import AppWindow

    # A modal message box would hang a headless test; record it instead.
    boxes: list[str] = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(QtWidgets.QMessageBox, kind, staticmethod(lambda *a, **k: boxes.append(a[1])))
    win = AppWindow()
    win.boxes = boxes
    win.app = app
    yield win
    win._window.close()
    db.close()


def _find(page, cls, text):
    matches = [w for w in page.findChildren(cls) if getattr(w, "text", lambda: None)() == text]
    assert matches, f"no {cls.__name__} with text {text!r}"
    return matches[0]


def _button(page, text):
    return _find(page, QtWidgets.QPushButton, text)


def _connect(window, adapter):
    """Build the page, and connect it to *adapter* through the real Connect button."""
    page = window._build_rotator_page()
    window._connect_device_adapter = lambda *a, **k: adapter
    device_combo = next(c for c in page.findChildren(QtWidgets.QComboBox) if c.isEditable())
    device_combo.setEditText("Fake Rotator")
    _button(page, "Connect").click()
    return page


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
def test_tc_eqp_rot_010_page_keeps_the_shared_connection_line(window):
    """EQP-ROT-010: the rotator page keeps the Driver/Server/Port/Scan + Device/Connect line every Equipment page has."""
    page = window._build_rotator_page()
    table = page.findChildren(QtWidgets.QTableWidget)[0]
    assert [table.horizontalHeaderItem(i).text() for i in range(4)] == ["Driver", "Server", "Port", ""]
    combos = page.findChildren(QtWidgets.QComboBox)
    assert [combos[0].itemText(i) for i in range(combos[0].count())] == ["Alpaca", "INDI"]
    for text in ("Scan", "Connect", "Save"):
        _button(page, text)
    for text in ("Goto", "Set Current Position as Zero"):
        _button(page, text)
    _find(page, QtWidgets.QCheckBox, "Reverse")


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
def test_tc_eqp_rot_010_controls_are_disabled_until_connected(window):
    """EQP-ROT-010: device controls stay disabled with no rotator connected."""
    page = window._build_rotator_page()
    for text in ("Goto", "Set Current Position as Zero"):
        assert not _button(page, text).isEnabled()
    assert not _find(page, QtWidgets.QCheckBox, "Reverse").isEnabled()


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
def test_tc_eqp_rot_010_connect_shows_position_and_sends_commands(window):
    """EQP-ROT-010: connecting shows mechanical/sky position; Goto, Reverse and Set-as-Zero reach the adapter."""
    rotator = FakeRotator()
    page = _connect(window, rotator)

    labels = [w.text() for w in page.findChildren(QtWidgets.QLabel)]
    assert "158.29" in labels                                 # the big position readout
    assert "Mechanical 12.50° · Sky 158.29°" in labels        # both angles, per EQP-ROT-010
    assert _button(page, "Goto").isEnabled()

    spin = next(s for s in page.findChildren(QtWidgets.QDoubleSpinBox) if s.suffix() == "°")
    assert spin.value() == pytest.approx(158.29)              # seeded from the live position
    spin.setValue(45.5)
    _button(page, "Goto").click()
    _find(page, QtWidgets.QCheckBox, "Reverse").click()
    _button(page, "Set Current Position as Zero").click()
    assert ("move_to_angle", 45.5) in rotator.calls
    assert ("set_reverse", True) in rotator.calls
    assert ("sync_position", 0.0) in rotator.calls


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
def test_tc_eqp_rot_010_backlash_only_enabled_when_the_driver_supports_it(window):
    """EQP-ROT-010: the backlash slider is disabled (with an explanation) for a driver that has no backlash setting."""
    page = _connect(window, FakeRotator(backlash_supported=False))
    slider = next(s for s in page.findChildren(QtWidgets.QSlider) if s.maximum() == 1000)
    assert not slider.isEnabled() and "no backlash" in slider.toolTip()

    rotator = FakeRotator(backlash_supported=True)
    page = _connect(window, rotator)
    slider = next(s for s in page.findChildren(QtWidgets.QSlider) if s.maximum() == 1000)
    assert slider.isEnabled() and slider.value() == 5         # driver's 0.5 shown in tenths
    slider.setValue(25)
    next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "OK").click()
    assert ("set_backlash", 2.5) in rotator.calls


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
def test_tc_eqp_rot_010_page_offers_no_derotation(window):
    """EQP-ROT-010: derotation is left out of the initial release, so the page shows none of it."""
    page = window._build_rotator_page()
    shown = [w.text() for cls in (QtWidgets.QPushButton, QtWidgets.QLabel) for w in page.findChildren(cls)]
    assert not [t for t in shown if "derotat" in t.lower() or t in ("Sync", "Browse Folder", "Latitude")]
