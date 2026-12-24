# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Focus screen (``galileo.ui.focus.FocusPage``), built offscreen (FOC-090).

The screen follows the autofocus events on the process-wide bus; the tests
publish those events directly for the display rules and run a real
``AutofocusService`` against a fake camera and focuser for the end-to-end case.
"""

from __future__ import annotations

import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore

from galileo.autofocus import AutofocusResult
from galileo.bus import (
    FocusCompleteEvent,
    FocusFrameEvent,
    FocusStartedEvent,
    get_bus,
)
from galileo.star_measure import StarMeasurement

NO_STATS = "Stars: 0  HFR: --  FWHM: --"


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "focus_page.db")
    from galileo.ui.app_window import AppWindow

    boxes: list[str] = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(QtWidgets.QMessageBox, kind, staticmethod(lambda *a, **k: boxes.append(a[1])))
    win = AppWindow()
    win.boxes = boxes
    win.app = app
    yield win
    for timer in win._window.findChildren(QtCore.QTimer):
        timer.stop()
    win._window.close()
    win._window.deleteLater()
    app.processEvents()
    db.close()


@pytest.fixture
def page(window):
    from galileo.ui.focus import FocusPage
    return window._window.findChildren(FocusPage)[0]


def _pump(window, condition, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window.app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def _started(**extra):
    payload = {"positions": [4900, 5000, 5100], "initial_position": 5000, "step_size": 100, "num_points": 3}
    get_bus().publish(FocusStartedEvent(source="test", **{**payload, **extra}))


def _frame(position: int, hfr: float, stars: int = 9, fill: int = 1000):
    get_bus().publish(FocusFrameEvent(
        source="test", position=position, hfr=hfr, fwhm=hfr * 1.5, star_count=stars,
        frame=np.full((40, 60), fill, dtype=np.uint16),
    ))


def _complete(result):
    get_bus().publish(FocusCompleteEvent(source="test", result=result))


def _drawn(page) -> bool:
    return page.image_view.has_image


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_focus_is_a_primary_section_with_the_reference_controls(window, page):
    """FOC-090: Focus is a top-level section with focuser/camera controls, an image, statistics, a V-curve and a log."""
    from galileo.ui.app_window import PRIMARY_SECTIONS
    assert {s[0]: s[1] for s in PRIMARY_SECTIONS}["focus"] == "Focus"
    texts = {b.title() for b in page.findChildren(QtWidgets.QGroupBox)}
    assert {"Focuser", "Camera", "Manual Focus"} <= texts
    assert page.autofocus_btn.text() == "Auto Focus" and page.stop_btn.text() == "Stop"
    assert page.manual_move_btn.text() == "Move" and page.capture_btn.text() == "Capture"
    assert page.loop_btn.text() == "Loop" and page.manual_stop_btn.text() == "Stop"
    assert page.stats_label.text() == NO_STATS
    assert not _drawn(page) and page.plot.points == []
    assert not page.findChildren(QtWidgets.QPlainTextEdit)              # no log pane: events are notices (NOTE-010)


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("P2")
def test_tc_foc_090_camera_panel_shows_exposure_progress(window, page):
    """FOC-090: a progress bar under the camera controls tracks the exposure in flight and clears when its frame arrives."""
    from galileo.bus import FocusExposureStartedEvent
    assert page.exposure_bar.value() == 0 and page.exposure_bar.format() == "—"
    get_bus().publish(FocusExposureStartedEvent(source="test", duration_s=30.0))
    assert _pump(window, lambda: page._exposure.get(page._pier_key()) is not None)
    page._exposure[page._pier_key()] = (time.monotonic() - 15.0, 30.0)
    page._update_exposure_bar()
    assert 450 <= page.exposure_bar.value() <= 550 and page.exposure_bar.format().endswith("/ 30.0 s")
    _started()
    _frame(5000, 2.0)
    assert _pump(window, lambda: page.exposure_bar.value() == 0)
    assert page.exposure_bar.format() == "—" and not page._exposure_timer.isActive()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_idle_screen_offers_only_what_can_act(window, page):
    """FOC-090: with no run in progress Auto Focus is available and Stop is not."""
    assert page.autofocus_btn.isEnabled() and not page.stop_btn.isEnabled()
    assert page.clear_btn.isEnabled()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_a_run_updates_image_statistics_and_curve(window, page):
    """FOC-090: each measured frame updates the image, star statistics and V-curve; the result adds the fit."""
    _started()
    assert not page.autofocus_btn.isEnabled() and not page.clear_btn.isEnabled()
    assert page.status_label.text().startswith("Focusing")

    _frame(4900, 3.2, stars=14)
    assert _drawn(page)
    assert page.stats_label.text() == "Stars: 14  HFR: 3.20  FWHM: 4.80"
    _frame(5000, 2.1, stars=17)
    _frame(5100, 3.0, stars=15)
    assert page.plot.points == [(4900, 3.2), (5000, 2.1), (5100, 3.0)]
    assert page.stats_label.text() == "Stars: 15  HFR: 3.00  FWHM: 4.50"
    assert page.position_label.text() == "5100"

    _complete(AutofocusResult(success=True, best_position=5020, curve_coefficients=(1e-4, -1.0, 2600.0)))
    assert page.plot.best_position == 5020 and page.plot.coefficients == (1e-4, -1.0, 2600.0)
    assert page.status_label.text() == "Focus complete — best position 5020."
    assert page.autofocus_btn.isEnabled() and page.clear_btn.isEnabled()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_nothing_is_redrawn_outside_a_run(window, page):
    """FOC-090: a frame that arrives while no run is in progress leaves the screen alone, before a run and after one."""
    _frame(5000, 2.0)                      # e.g. a confirmation exposure with no run open
    assert not _drawn(page) and page.stats_label.text() == NO_STATS and page.plot.points == []

    _started()
    _frame(4900, 3.2)
    _complete(AutofocusResult(success=True, best_position=5000))
    shown = (page.stats_label.text(), list(page.plot.points), page.status_label.text())

    _frame(5000, 1.1, stars=30)            # the confirmation exposure after the run
    assert (page.stats_label.text(), list(page.plot.points), page.status_label.text()) == shown
    assert _drawn(page)                    # the last run stays on screen


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_failed_run_reports_why_and_keeps_what_was_measured(window, page):
    """FOC-090: a failed run says why on the screen and leaves the measured points visible."""
    _started()
    _frame(4900, 3.2)
    _complete(AutofocusResult(success=False, failure_reason="No valid HFR measurements"))
    assert page.status_label.text() == "Focus failed — No valid HFR measurements."
    assert page.plot.points == [(4900, 3.2)] and page.plot.best_position is None


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_a_new_run_starts_from_a_clean_screen(window, page):
    """FOC-090: starting the next run forgets the previous run's image, statistics and curve."""
    _started()
    _frame(4900, 3.2)
    _complete(AutofocusResult(success=True, best_position=5000, curve_coefficients=(1e-4, -1.0, 2600.0)))
    _started()
    assert not _drawn(page) and page.stats_label.text() == NO_STATS
    assert page.plot.points == [] and page.plot.coefficients is None
    _complete(AutofocusResult(success=False, failure_reason="Cancelled"))


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_clear_forgets_the_last_run_but_not_a_run_in_progress(window, page):
    """FOC-090: Clear empties the screen between runs and is unavailable during one."""
    _started()
    _frame(4900, 3.2)
    page.clear()
    assert page.plot.points == [(4900, 3.2)]          # ignored mid-run
    _complete(AutofocusResult(success=False, failure_reason="Cancelled"))
    page.clear_btn.click()
    assert not _drawn(page) and page.plot.points == [] and page.stats_label.text() == NO_STATS


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_auto_focus_needs_a_camera_and_a_focuser(window, page):
    """FOC-090: Auto Focus without connected equipment says what is missing and starts nothing."""
    page.autofocus_btn.click()
    assert window.boxes == ["Equipment not connected"]
    assert page._services.get(page._pier_key()) is None and page.autofocus_btn.isEnabled()


class _FakeFocuser:
    position = 5000
    temperature = 12.5

    async def move_to(self, position: int) -> None:
        self.position = position


class _FakeCamera:
    def __init__(self, focuser: _FakeFocuser) -> None:
        self._focuser = focuser
        self.exposures: list[float] = []

    async def start_exposure(self, duration: float, **kwargs) -> None:
        self.exposures.append(duration)

    async def get_image_array(self):
        return np.full((40, 60), self._focuser.position, dtype=np.float32)


@pytest.fixture
def rig(window, monkeypatch):
    """A fake camera and focuser wired into the window, and a V-curve centred on 5020."""
    from galileo import autofocus
    from galileo.ui.focus import FocusPage
    monkeypatch.setattr(FocusPage, "_settle_s", lambda self: 0.0)       # nothing to settle in a fake focuser
    focuser = _FakeFocuser()
    camera = _FakeCamera(focuser)
    window._camera_backends["primary camera"] = camera
    window._device_pages["focuser"]["get_adapter"] = lambda: focuser
    monkeypatch.setattr(autofocus, "measure_stars", lambda frame, **_: StarMeasurement(
        1.0 + ((float(frame[0, 0]) - 5020) / 300) ** 2, 0.1, 11, 11))
    return camera, focuser


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_auto_focus_button_runs_a_sweep_and_shows_it(window, page, rig):
    """FOC-090: Auto Focus runs the sweep with the entered step size, points and exposure, and the screen shows it."""
    camera, _focuser = rig
    page.step_spin.setValue(100)
    page.points_spin.setValue(7)
    page.exposure_spin.setValue(1.5)
    page.autofocus_btn.click()
    assert not page.autofocus_btn.isEnabled() and page.stop_btn.isEnabled()

    assert _pump(window, lambda: page._services.get(page._pier_key()) is None and page.status_label.text().startswith("Focus complete"))
    assert [p for p, _ in page.plot.points] == [4700, 4800, 4900, 5000, 5100, 5200, 5300]
    # 7 sweep exposures plus 1 confirmation exposure at the computed best position (FOC-020)
    assert camera.exposures == [1.5] * 8
    assert abs(page.plot.best_position - 5020) < 50
    assert page.stats_label.text().startswith("Stars: 11")
    assert _drawn(page)
    assert page.autofocus_btn.isEnabled() and not page.stop_btn.isEnabled()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_stop_ends_the_run_and_restores_the_focuser(window, page, rig):
    """FOC-090: Stop cancels the run it started; the focuser goes back to where it began."""
    import threading
    camera, focuser = rig
    original = camera.get_image_array
    exposing, release = threading.Event(), threading.Event()

    async def held_image():
        exposing.set()
        release.wait(5)                    # hold the first exposure until the user has pressed Stop
        return await original()

    camera.get_image_array = held_image
    page.points_spin.setValue(9)
    page.autofocus_btn.click()
    assert exposing.wait(5)
    page.stop_btn.click()
    assert page.status_label.text().startswith("Stopping")
    release.set()
    assert _pump(window, lambda: page._services.get(page._pier_key()) is None and page.status_label.text().startswith("Focus failed"))
    assert page.status_label.text() == "Focus failed — Cancelled."
    assert focuser.position == 5000
    assert len(page.plot.points) < 9


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_a_run_started_elsewhere_is_followed(window, page, rig):
    """FOC-090: a run started by something other than this screen (a sequencer trigger) is displayed the same way."""
    import asyncio

    from galileo.autofocus import AutofocusService
    camera, focuser = rig

    asyncio.run(AutofocusService(camera=camera, focuser=focuser, exposure_s=0.5).run(step_size=100, num_points=5))
    assert [p for p, _ in page.plot.points] == [4800, 4900, 5000, 5100, 5200]
    assert page.status_label.text().startswith("Focus complete")
    assert page._services.get(page._pier_key()) is None and page.autofocus_btn.isEnabled()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("P2")
def test_tc_foc_090_two_piers_run_autofocus_concurrently(window, page, rig):
    """FOC-090: two Piers can each run their own autofocus at once. Starting a run on Pier B is not
    blocked by Pier A's still-running (held) exposure, Pier B's controls show idle the moment it's
    selected even though Pier A is mid-run, and finishing Pier B's run doesn't touch Pier A's."""
    import threading
    from galileo.current_object import pier_key
    from galileo.observatory import create_observatory, create_pier

    camera_a, _focuser_a = rig
    exposing_a, release_a = threading.Event(), threading.Event()
    original_a = camera_a.get_image_array

    async def held_a():
        exposing_a.set()
        release_a.wait(5)
        return await original_a()
    camera_a.get_image_array = held_a

    page.points_spin.setValue(3)
    page.autofocus_btn.click()
    assert exposing_a.wait(5)
    key_a = page._pier_key()
    assert page._services.get(key_a) is not None

    pier_b = create_pier(create_observatory("Foc Concurrency"), "Pier B")
    window._current_pier = pier_b
    window._on_pier_changed()
    assert page._services.get(pier_key(pier_b)) is None, "idle, even though Pier A is mid-run"
    assert page.autofocus_btn.isEnabled() and not page.stop_btn.isEnabled()

    focuser_b = _FakeFocuser()
    camera_b = _FakeCamera(focuser_b)
    window._camera_backends["primary camera"] = camera_b
    window._device_pages["focuser"]["get_adapter"] = lambda: focuser_b
    page.points_spin.setValue(5)
    page.step_spin.setValue(100)
    page.autofocus_btn.click()

    assert _pump(window, lambda: page._services.get(pier_key(pier_b)) is None)
    assert camera_b.exposures, "Pier B's run completed independently of Pier A's still-held one"
    assert page._services.get(key_a) is not None, "Pier A's run is untouched and still going"

    release_a.set()
    assert _pump(window, lambda: page._services.get(key_a) is None)


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_manual_move_moves_the_focuser(window, page, rig):
    """FOC-090: the Manual Focus Move button moves the focuser to the entered position."""
    _camera, focuser = rig
    page.manual_position_spin.setValue(5123)
    page.manual_move_btn.click()
    assert _pump(window, lambda: page.status_label.text() == "Moved to position 5123.")
    assert focuser.position == 5123
    assert page.status_label.text() == "Moved to position 5123."
    assert page.position_label.text() == "5123"


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("P2")
def test_tc_foc_090_emergency_focus_is_saved_per_focuser_and_returned_to(window, page, rig):
    """FOC-090: Set Emergency remembers the focuser's position with that focuser's settings; Go to Emergency returns to it."""
    from galileo.observatory import create_observatory, create_pier, get_emergency_focus, save_device_config

    _camera, focuser = rig
    pier = create_pier(create_observatory("Obs emergency"), "Pier emergency")
    window._current_pier = pier
    page.reload()
    assert page.emergency_label.text() == "—" and not page.emergency_go_btn.isEnabled()
    focuser.position = 5400
    page.emergency_set_btn.click()          # the focuser's settings are not saved yet
    assert window.boxes[-1] == "Focuser not saved yet" and get_emergency_focus(pier) is None
    save_device_config(pier, "focuser", driver="INDI", server="h", port=1, device_name="F1")
    save_device_config(pier, "focuser", driver="INDI", server="h", port=1, device_name="F2", slot="focuser_2")
    page.emergency_set_btn.click()
    assert get_emergency_focus(pier) == 5400 and page.emergency_label.text() == "5400"
    assert get_emergency_focus(pier, "focuser_2") is None       # a second focuser keeps its own
    assert page.emergency_go_btn.isEnabled()
    focuser.position = 9000
    page.emergency_go_btn.click()
    assert _pump(window, lambda: focuser.position == 5400 and page.manual_move_btn.isEnabled())
    other = create_pier(create_observatory("Obs emergency 2"), "Pier emergency 2")
    window._current_pier = other
    page.reload()
    assert page.emergency_label.text() == "—"


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("P2")
def test_tc_foc_090_equipment_focuser_page_offers_the_emergency_focus(window, page):
    """FOC-090: Equipment > Focuser shows the focuser's saved emergency focus with enabled Set/Move buttons."""
    from galileo.observatory import create_observatory, create_pier, save_device_config, set_emergency_focus

    pier = create_pier(create_observatory("Obs emergency eq"), "Pier emergency eq")
    save_device_config(pier, "focuser", driver="INDI", server="h", port=1, device_name="F1")
    assert set_emergency_focus(pier, 4321)
    window._current_pier = pier
    window._device_pages["focuser"]["reload"]()
    move = [b for b in window._window.findChildren(QtWidgets.QPushButton) if b.property("helpKey") == "emergency focus"]
    assert len(move) == 1 and move[0].isEnabled()
    assert any(lbl.text() == "4321" for lbl in window._window.findChildren(QtWidgets.QLabel))


def _focuser_page_widgets(window):
    """The Equipment > Focuser page's driver combo, mode combo and buttons (by help key)."""
    fp = window._window.findChild(QtWidgets.QWidget, "FocuserPage")
    combos = fp.findChildren(QtWidgets.QComboBox)
    driver = next(c for c in combos if [c.itemText(i) for i in range(c.count())] == ["Alpaca", "INDI"])
    mode = next(c for c in combos if [c.itemText(i) for i in range(c.count())] == ["Absolute", "Pulse"])
    buttons = {b.property("helpKey"): b for b in fp.findChildren(QtWidgets.QPushButton) if b.property("helpKey")}
    return fp, driver, mode, buttons


@pytest.mark.requirement("TC-EQP-FOC-040")
@pytest.mark.priority("P2")
def test_tc_eqp_foc_040_pulse_fields_only_show_in_pulse_mode_and_pulse_needs_indi(window):
    """EQP-FOC-040: Equipment > Focuser has an Absolute/Pulse mode; the Pulse set-up controls are only shown for
    Pulse, and Pulse is not offered for an Alpaca focuser (ASCOM has no timed move)."""
    fp, driver, mode, buttons = _focuser_page_widgets(window)
    assert mode.currentText() == "Absolute" and not buttons["reset to middle"].isVisibleTo(fp)
    assert not mode.model().item(1).isEnabled()                         # Alpaca is the default driver
    driver.setCurrentText("INDI")
    assert mode.model().item(1).isEnabled()
    mode.setCurrentText("Pulse")
    assert buttons["reset to middle"].isVisibleTo(fp)
    assert buttons["set min"].isVisibleTo(fp)                            # travel guard-rails are for both modes
    driver.setCurrentText("Alpaca")                                     # Pulse can't stay selected on Alpaca
    assert mode.currentText() == "Absolute" and not buttons["reset to middle"].isVisibleTo(fp)


@pytest.mark.requirement("TC-EQP-FOC-050")
@pytest.mark.priority("P2")
def test_tc_eqp_foc_050_settings_are_retained_and_reset_to_middle_is_confirmed(window, monkeypatch):
    """EQP-FOC-050: mode, position and travel limits are kept with the saved focuser and come back on reload;
    Reset to middle asks first, then retains the middle (25000) of the 0..50000 pulse range."""
    from galileo.focuser_settings import FocuserSettings
    from galileo.observatory import (
        create_observatory, create_pier, get_focuser_settings, save_device_config, save_focuser_settings,
        set_focuser_position,
    )

    pier = create_pier(create_observatory("Obs pulse"), "Pier pulse")
    assert get_focuser_settings(pier) == FocuserSettings()                 # nothing saved: Absolute, no position
    assert not save_focuser_settings(pier, FocuserSettings(mode="Pulse"))  # no device config row yet
    save_device_config(pier, "focuser", driver="INDI", server="h", port=1, device_name="F1")
    assert save_focuser_settings(pier, FocuserSettings(mode="Pulse", position=30_000, travel_min=10_000, travel_max=40_000))
    assert set_focuser_position(pier, 31_000)
    saved = get_focuser_settings(pier)
    assert (saved.mode, saved.position, saved.travel_min, saved.travel_max) == ("Pulse", 31_000, 10_000, 40_000)

    window._current_pier = pier
    window._device_pages["focuser"]["reload"]()
    fp, _driver, mode, buttons = _focuser_page_widgets(window)
    assert mode.currentText() == "Pulse" and buttons["reset to middle"].isVisibleTo(fp)
    labels = {lbl.text() for lbl in window._window.findChildren(QtWidgets.QLabel)}
    assert {"10000", "40000"} <= labels

    answers = iter([QtWidgets.QMessageBox.StandardButton.No, QtWidgets.QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(lambda *a, **k: next(answers)))
    buttons["reset to middle"].click()
    assert get_focuser_settings(pier).position == 31_000                    # declined: unchanged
    buttons["reset to middle"].click()
    assert get_focuser_settings(pier).position == 25_000
    buttons["clear travel limits"].click()
    cleared = get_focuser_settings(pier)
    assert (cleared.travel_min, cleared.travel_max) == (None, None)
    buttons["set min"].click()                                              # not connected
    assert window.boxes[-1] == "Not connected"


@pytest.mark.requirement("TC-EQP-FOC-050")
@pytest.mark.priority("P2")
def test_tc_eqp_foc_050_travel_limits_must_leave_a_range():
    """EQP-FOC-050: a minimum at or above the maximum is rejected; unset bounds never block; moves clamp to the range."""
    from galileo.focuser_settings import FocuserSettings, clamp_position, travel_problem
    assert travel_problem(100, 100) and travel_problem(500, 100)
    assert travel_problem(100, 101) is None and travel_problem(None, 5) is None and travel_problem(5, None) is None
    assert (clamp_position(5, 10, 20), clamp_position(25, 10, 20), clamp_position(15, None, None)) == (10, 20, 15)
    assert FocuserSettings(mode="Pulse").start_position() == 25_000
    assert FocuserSettings(mode="Pulse", position=60_000).start_position() == 50_000    # held on the axis


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("P2")
def test_tc_foc_090_layout_follows_the_frame_shape_unless_chosen(window, page):
    """FOC-090: like the Imaging screen, a portrait frame moves the image to a full-height column on the right
    and the Portrait / Landscape button overrides the frame's shape."""
    from galileo.ui.imaging import LANDSCAPE, PORTRAIT
    choice = page.layout_choice
    assert choice.orientation == LANDSCAPE and page._image_box.parent() is page._right
    _started()
    get_bus().publish(FocusFrameEvent(
        source="test", position=5000, hfr=2.0, fwhm=3.0, star_count=9, frame=np.full((60, 40), 1000, dtype=np.uint16),
    ))
    assert _pump(window, lambda: choice.orientation == PORTRAIT)
    assert page._image_box.parent() is page and page._curve_box.parent() is page and not page._right.isVisibleTo(page)
    assert choice.button.text() == "Landscape"
    choice.button.click()                               # Landscape, whatever the frame
    assert choice.orientation == LANDSCAPE and page._image_box.parent() is page._right
    choice.button.click()                               # back to the frame's own shape: following it again
    assert choice.manual is None
    assert choice.orientation == PORTRAIT


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("P2")
def test_tc_foc_090_a_colour_camera_frame_is_previewed_in_colour():
    """FOC-090: a mosaic is shown debayered (RGB) when the camera has a Bayer pattern, and as plain grey without."""
    from galileo.ui.focus import _preview
    mosaic = np.random.default_rng(1).integers(100, 60000, (64, 48)).astype(np.uint16)
    assert _preview(mosaic).ndim == 2
    colour = _preview(mosaic, "RGGB")
    assert colour.ndim == 3 and colour.shape == (32, 24, 3)


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_manual_capture_takes_one_exposure_and_updates_hfr(window, page, rig):
    """FOC-090: Capture takes a single exposure, and the frame's HFR/star-count/image are shown."""
    camera, focuser = rig
    focuser.position = 5020                # the rig's fake HFR-vs-position curve is centred here
    page.exposure_spin.setValue(2.5)
    page.capture_btn.click()
    assert not page.capture_btn.isEnabled() and not page.loop_btn.isEnabled()

    assert _pump(window, lambda: page.capture_btn.isEnabled())
    assert camera.exposures == [2.5]
    assert page.stats_label.text() == "Stars: 11  HFR: 1.00  FWHM: 2.00"
    assert page.position_label.text() == "5020"
    assert _drawn(page)
    assert page.status_label.text() == "Manual focus — position 5020, HFR 1.00."
    assert page.autofocus_btn.isEnabled() and page.manual_move_btn.isEnabled()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_loop_repeats_exposures_until_stopped(window, page, rig):
    """FOC-090: Loop keeps exposing until Stop is pressed, each frame updating the HFR display."""
    camera, _focuser = rig
    page.exposure_spin.setValue(0.1)
    page.loop_btn.click()
    assert not page.loop_btn.isEnabled() and not page.capture_btn.isEnabled() and not page.autofocus_btn.isEnabled()
    assert page.manual_stop_btn.isEnabled()

    assert _pump(window, lambda: len(camera.exposures) >= 3)
    page.manual_stop_btn.click()
    assert page.status_label.text().startswith("Stopping")

    assert _pump(window, lambda: page.loop_btn.isEnabled())
    assert not page.manual_stop_btn.isEnabled()
    count_after_stop = len(camera.exposures)
    window.app.processEvents()
    assert len(camera.exposures) == count_after_stop, "no further exposures once stopped"


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_manual_focus_needs_a_camera(window, page):
    """FOC-090: Capture/Loop without a connected camera says so and starts nothing."""
    page.capture_btn.click()
    assert window.boxes == ["Camera not connected"]
    assert page.capture_btn.isEnabled()


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_manual_controls_disabled_during_an_autofocus_sweep(window, page, rig):
    """FOC-090: Move/Capture/Loop are unavailable while an autofocus sweep is running on this Pier."""
    import threading
    camera, _focuser = rig
    exposing, release = threading.Event(), threading.Event()
    original = camera.get_image_array

    async def held_image():
        exposing.set()
        release.wait(5)
        return await original()

    camera.get_image_array = held_image
    page.points_spin.setValue(3)
    page.autofocus_btn.click()
    assert exposing.wait(5)

    assert not page.manual_move_btn.isEnabled()
    assert not page.capture_btn.isEnabled() and not page.loop_btn.isEnabled()

    release.set()
    assert _pump(window, lambda: page._services.get(page._pier_key()) is None)


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
def test_tc_foc_090_a_deleted_page_stops_listening(window):
    """FOC-090: a page that has been deleted leaves no handlers behind on the process-wide bus."""
    from galileo.ui.focus import FocusPage
    bus = get_bus()
    before = {t: len(bus._handlers[t]) for t in (FocusStartedEvent, FocusFrameEvent, FocusCompleteEvent)}
    extra = FocusPage(window)
    assert all(len(bus._handlers[t]) == n + 1 for t, n in before.items())
    extra.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert {t: len(bus._handlers[t]) for t in before} == before


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_options_focus_page_persists_per_pier(window, page):
    """FOC-070: Options > Focus saves autofocus defaults per Pier, and both the Options
    page and the live Focus screen reload from them on a Pier switch."""
    from galileo.observatory import create_observatory, create_pier

    pier = create_pier(create_observatory("Obs FOC-070"), "Pier FOC-070")
    window._current_pier = pier
    options_page = window._options_page

    from galileo.autofocus import AutofocusParams
    from galileo.observatory import save_autofocus_params
    save_autofocus_params(
        pier, AutofocusParams(step_size=321, num_points=11, exposure_s=4.5, backlash_compensation=77, binning=3))

    window._on_pier_changed()

    assert page.step_spin.value() == 321
    assert page.points_spin.value() == 11
    assert page.exposure_spin.value() == 4.5
    assert page.backlash_spin.value() == 77
    assert page.binning_spin.value() == 3
    assert options_page is window._options_page   # built once, reused rather than rebuilt


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_options_focus_change_persists_and_reloads_the_live_screen(window, page):
    """FOC-070: editing Options > Focus's fields updates the DB and
    immediately re-seeds the live Focus screen's controls, without waiting for a Pier switch."""
    from galileo.observatory import create_observatory, create_pier, get_autofocus_params

    pier = create_pier(create_observatory("Obs FOC-070 Save"), "Pier FOC-070 Save")
    window._current_pier = pier
    window._focus_settings_refresh()

    from PySide6.QtWidgets import QSpinBox
    step_spin = next(w for w in window._options_page.findChildren(QSpinBox)
                     if w.toolTip().startswith("Focuser steps between"))
    step_spin.setValue(555)

    assert get_autofocus_params(pier).step_size == 555
    assert page.step_spin.value() == 555


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_editing_the_focus_screen_directly_persists_without_a_save_button(window, page):
    """FOC-070: changing step/points/exposure/backlash right on the Focus screen saves to the
    DB immediately — no Save button on this screen — and reloads back on a Pier switch."""
    from galileo.observatory import create_observatory, create_pier, get_autofocus_params

    pier = create_pier(create_observatory("Obs FOC-070 Direct"), "Pier FOC-070 Direct")
    window._current_pier = pier
    window._on_pier_changed()

    page.step_spin.setValue(444)
    page.points_spin.setValue(13)
    page.exposure_spin.setValue(6.5)
    page.backlash_spin.setValue(88)
    page.binning_spin.setValue(2)

    saved = get_autofocus_params(pier)
    assert (saved.step_size, saved.num_points, saved.exposure_s, saved.backlash_compensation) == (444, 13, 6.5, 88)
    assert saved.binning == 2

    # Switch away and back — the screen reloads what was just typed, not the old defaults.
    other_pier = create_pier(create_observatory("Obs FOC-070 Direct Other"), "Other Pier")
    window._current_pier = other_pier
    window._on_pier_changed()
    assert page.step_spin.value() != 444           # a fresh Pier, nothing saved for it yet

    window._current_pier = pier
    window._on_pier_changed()
    assert page.step_spin.value() == 444
    assert page.points_spin.value() == 13
    assert page.exposure_spin.value() == 6.5
    assert page.backlash_spin.value() == 88
    assert page.binning_spin.value() == 2


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_editing_the_focus_screen_keeps_options_focus_in_sync(window, page):
    """FOC-070: a value changed on the Focus screen is reflected immediately on Options >
    Focus too, without needing to reopen that page — the two screens share one saved record."""
    from galileo.observatory import create_observatory, create_pier

    pier = create_pier(create_observatory("Obs FOC-070 Sync"), "Pier FOC-070 Sync")
    window._current_pier = pier
    window._on_pier_changed()

    from PySide6.QtWidgets import QSpinBox
    options_step_spin = next(w for w in window._options_page.findChildren(QSpinBox)
                             if w.toolTip().startswith("Focuser steps between"))

    page.step_spin.setValue(777)
    assert options_step_spin.value() == 777


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_switching_to_a_pier_with_no_saved_settings_does_not_write_defaults(window, page):
    """FOC-070: merely reloading the screen for a Pier that has never been saved (a Pier
    switch, or opening the app) must not itself create a settings row of default values —
    only an actual edit should, else every Pier would silently get a row it never asked for."""
    from galileo.observatory import create_observatory, create_pier
    from galileo.library.models.autofocus_settings import AutofocusSettingsRecord

    pier = create_pier(create_observatory("Obs FOC-070 No Write"), "Pier FOC-070 No Write")
    window._current_pier = pier
    window._on_pier_changed()
    window._current_pier = pier
    window._on_pier_changed()          # reload a second time for good measure

    assert AutofocusSettingsRecord.get_or_none(AutofocusSettingsRecord.pier == pier) is None


@pytest.mark.requirement("TC-FOC-140")
@pytest.mark.priority("MVP")
def test_tc_foc_140_focuser_page_move_does_not_block_the_window(window):
    """FOC-140: the Focuser page's Move returns at once, stays unavailable while the focuser moves, and reports
    when it has stopped."""
    import threading

    release = threading.Event()

    class Slow(_FakeFocuser):
        async def move_to(self, position: int) -> None:
            release.wait(5)
            self.position = position

        async def get_status(self):
            return {"position": self.position, "is_moving": False}

        async def get_driver_info(self):
            return {}

    focuser = Slow()
    window._connect_device_adapter = lambda *a, **k: focuser
    focuser_page = window._build_focuser_page()
    for combo in focuser_page.findChildren(QtWidgets.QComboBox):
        if not combo.currentText().strip():
            combo.addItem("Sim Focuser")
            combo.setCurrentIndex(combo.count() - 1)
    buttons = {b.text(): b for b in focuser_page.findChildren(QtWidgets.QPushButton)
               if b.property("helpKey") != "emergency focus"}
    buttons["Connect"].click()
    assert not window.boxes, window.boxes
    move = buttons["Move"]
    move.click()                                    # returns while the focuser is still on its way
    assert focuser.position == 5000 and not move.isEnabled()
    release.set()
    assert _pump(window, lambda: move.isEnabled())
    assert focuser.position != 0


@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
def test_tc_foc_060_a_filter_change_focus_move_holds_off_capture_until_it_ends(window, monkeypatch):
    """FOC-060 / FOC-140: the offset move after a filter change runs in the background and is registered as the
    Pier's filter change in progress, which the Imaging page's Capture waits for."""
    import threading

    from galileo import autofocus, observatory
    from galileo.current_object import pier_key
    from galileo.ui.app_window._common import apply_filter_focus_offset

    release = threading.Event()

    class Slow(_FakeFocuser):
        async def move_to(self, position: int) -> None:
            release.wait(5)
            self.position = position

    focuser = Slow()
    pier = observatory.create_pier(observatory.create_observatory("Foc offsets"), "Pier offsets")
    window._current_pier = pier
    window._device_pages["focuser"]["get_adapter"] = lambda: focuser
    monkeypatch.setattr(observatory, "use_filter_offsets", lambda p: True)
    monkeypatch.setattr(observatory, "get_filter_offset_steps", lambda p: {"L": 0, "Ha": 100})
    monkeypatch.setattr(autofocus, "DEFAULT_SETTLE_S", 0.0)
    monkeypatch.setattr(observatory, "get_autofocus_params", lambda p: autofocus.AutofocusParams(settle_s=0.0))

    apply_filter_focus_offset(window, "L", "Ha")
    assert window._imaging_filter_threads.get(pier_key(pier)) is not None and focuser.position == 5000
    release.set()
    assert _pump(window, lambda: window._imaging_filter_threads.get(pier_key(pier)) is None)
    assert focuser.position == 5100
