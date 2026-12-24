# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Solve screen (``galileo.ui.solve.SolvePage``), built offscreen (PLT-070).

The screen follows solves on the process-wide event bus, whoever started them. The tests start
solves the way another part of the application would — a ``PlateSolver`` running on its own thread
— for the display rules, and click the screen's own buttons for the capture-and-solve flow. The
solver, camera and mount are fakes; the frames are real FITS files.
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import os
import re
import threading
import time
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore

from galileo.bus import SolveCompleteEvent, SolveStartedEvent, get_bus
from galileo.observatory import (
    create_observatory,
    create_pier,
    delete_device_config,
    save_device_config,
)
from galileo.platesolve import (
    PlateSolver,
    SolveResult,
    mount_frame_to_j2000,
)

pytestmark = [pytest.mark.requirement("TC-PLT-070"), pytest.mark.priority("MVP")]

MOUNT_JNOW = (100.0, 20.0)         # where the fake mount says it points, in its own (JNow) frame


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "solve_page.db")
    import galileo.platform
    import galileo.ui.solve as solve_ui
    monkeypatch.setattr(galileo.platform, "get_cache_dir", lambda: tmp_path)       # frames go under tmp_path
    monkeypatch.setattr(solve_ui, "nearest_object_name", lambda ra, dec: "Polaris")  # no catalogue lookups
    from galileo.ui.app_window import AppWindow

    boxes: list[str] = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(QtWidgets.QMessageBox, kind, staticmethod(lambda *a, **k: boxes.append(a[1])))
    win = AppWindow()
    win.boxes = boxes
    win.app = app
    win.observatory = create_observatory("Test Obs")
    win.pier = create_pier(win.observatory, "Pier A")
    win._current_pier = win.pier
    win._window.show()
    yield win
    for timer in win._window.findChildren(QtCore.QTimer):
        timer.stop()
    win._window.close()
    win._window.deleteLater()
    app.processEvents()
    db.close()


@pytest.fixture(autouse=True)
def _log_tail(caplog):
    """Feed the on-screen log tail (LOG-020) from INFO records, as the running application does."""
    import logging

    from galileo import diagnostics
    diagnostics._ensure_tail_handler()
    caplog.set_level(logging.INFO)


@pytest.fixture
def page(window):
    from galileo.ui.solve import SolvePage
    return window._window.findChildren(SolvePage)[0]


def _section_index(section_id: str) -> int:
    from galileo.ui.app_window import PRIMARY_SECTIONS
    return [s[0] for s in PRIMARY_SECTIONS].index(section_id)


def _open(window, section_id: str = "solve") -> None:
    """Switch the window to a section, as clicking its sidebar button does."""
    window._current_primary_section = section_id
    window._primary_stack.setCurrentIndex(_section_index(section_id))
    window.app.processEvents()


def _pump(window, condition, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window.app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def _frame(tmp_path, name: str = "frame.fits"):
    """A small real FITS frame with a few bright stars."""
    from astropy.io import fits
    data = np.random.default_rng(3).normal(500, 20, (60, 80)).astype(np.float32)
    for y, x in ((10, 12), (30, 40), (45, 66)):
        data[y - 1:y + 2, x - 1:x + 2] += 3000
    path = tmp_path / name
    fits.PrimaryHDU(data).writeto(path)
    return path


def _solve_elsewhere(frame, result: SolveResult) -> threading.Thread:
    """Solve *frame* the way another workflow would: a PlateSolver on its own thread and event loop."""
    solver = PlateSolver(backend="astap", executable="unused")
    solver._run_solver = AsyncMock(return_value=result)
    thread = threading.Thread(target=lambda: asyncio.run(solver.solve(frame)))
    thread.start()
    return thread


def _texts(page, kind) -> list[str]:
    return [w.text() for w in page.findChildren(kind)]


GOOD = SolveResult(success=True, ra_deg=37.95, dec_deg=89.26, rotation_deg=1.5, scale_arcsec_px=3.0)


class _Devices:
    """A fake camera, mount and scripted solver installed on the window and page."""

    def __init__(self, window, page, solutions):
        self.calls: list = []
        self.camera = MagicMock(name="cam")
        self.camera.start_exposure = AsyncMock()
        self.camera.get_image_array = AsyncMock(return_value=np.random.default_rng(1).integers(0, 4000, (60, 80)).astype(np.uint16))
        self.camera.abort_exposure = AsyncMock()
        self.mount = MagicMock(name="mount")
        self.mount.get_status = AsyncMock(return_value={
            "right_ascension": MOUNT_JNOW[0] / 15.0, "declination": MOUNT_JNOW[1],
            "equatorial_system": "JNOW", "slewing": False})
        self.mount.sync_to_coordinates = AsyncMock(side_effect=lambda ra, dec: self.calls.append(("sync", ra, dec)))
        self.mount.slew_to_coordinates = AsyncMock(side_effect=lambda ra, dec: self.calls.append(("slew", ra, dec)))
        self.mount.abort_slew = AsyncMock()
        window._camera_backends["primary camera"] = self.camera
        window._device_pages["mount"]["adapter"] = self.mount
        from galileo.current_object import pier_key
        self.solver = PlateSolver(backend="astap", executable="unused", pier_key=pier_key(window._current_pier))
        self.solver._run_solver = AsyncMock(side_effect=solutions) if isinstance(solutions, list) else AsyncMock(return_value=solutions)
        page.make_solver = lambda: self.solver

    @staticmethod
    def near_mount(d_ra_deg: float = 0.0, d_dec_deg: float = 0.0) -> SolveResult:
        """A solution near where the fake mount points (given in J2000, which is what solvers return)."""
        ra, dec = mount_frame_to_j2000(*MOUNT_JNOW, "JNOW")
        return SolveResult(success=True, ra_deg=ra + d_ra_deg, dec_deg=dec + d_dec_deg, rotation_deg=0.0, scale_arcsec_px=3.0)


# ---------------------------------------------------------------------------
# The section and its layout
# ---------------------------------------------------------------------------

def test_tc_plt_070_solve_is_a_top_level_section(window):
    """PLT-070: Solve is a top-level sidebar section with its own icon, and gets a settings page under Options."""
    from galileo.ui.app_window import OPTIONS_ITEMS, PRIMARY_SECTIONS
    from galileo.ui.icons import ICONS, make_icon
    sections = {s[0]: s for s in PRIMARY_SECTIONS}
    assert sections["solve"] == ("solve", "Solve", "solve")
    assert [s[0] for s in PRIMARY_SECTIONS].index("solve") > [s[0] for s in PRIMARY_SECTIONS].index("imaging")
    assert ("solve", "Solve", "solve") in OPTIONS_ITEMS
    assert "solve" in ICONS and not make_icon("solve", "#ffffff").isNull()
    assert set(window._device_pages["solve"]) == {"reload", "refresh_target", "refresh_solver_modes",
                                                    "capture_and_solve", "refresh_dark_available"}      # and no auto-connect


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_options_solve_page_saves_and_reloads_per_pier(window):
    """PLT-060: Options > Solve's Save button persists the current Pier's solver defaults, and
    switching Pier reloads the page's own fields from the newly selected one."""
    from galileo.observatory import create_observatory, create_pier, get_solver_settings

    from PySide6.QtWidgets import QDoubleSpinBox, QLineEdit, QPushButton, QSpinBox

    window._on_pier_changed()   # the window fixture sets _current_pier before this page's own refresh runs

    exe_edit = next(w for w in window._options_page.findChildren(QLineEdit)
                    if w.toolTip().startswith("Path to the ASTAP executable"))
    page = exe_edit.parentWidget()
    fov_spin = next(w for w in page.findChildren(QDoubleSpinBox) if w.toolTip().startswith("Field-of-view hint"))
    radius_spin = next(w for w in page.findChildren(QDoubleSpinBox) if w.toolTip().startswith("The solver searches"))
    downsample_spin = next(w for w in page.findChildren(QSpinBox) if w.toolTip().startswith("Downsample the frame"))
    assert not [b for b in page.findChildren(QPushButton) if b.text() == "Save"]

    exe_edit.setText("/usr/local/bin/astap")
    exe_edit.editingFinished.emit()
    fov_spin.setValue(3.0)
    radius_spin.setValue(20.0)
    downsample_spin.setValue(2)

    executable, params = get_solver_settings(window.pier)
    assert executable == "/usr/local/bin/astap"
    assert (params.fov_hint_deg, params.search_radius_deg, params.downsample) == (3.0, 20.0, 2)

    other_pier = create_pier(create_observatory("Obs PLT-060 UI"), "Pier PLT-060 UI")
    window._current_pier = other_pier
    window._on_pier_changed()
    assert exe_edit.text() == ""
    assert fov_spin.value() == 0.0


def test_tc_plt_070_screen_has_the_reference_elements(page):
    """PLT-070: The screen carries the elements of the reference layout (assets/samples/solve.png)."""
    QW = QtWidgets
    titles = [g.title() for g in page.findChildren(QW.QGroupBox)]
    assert titles == ["Solver Control", "Solver Action", "Telescope Coordinates (JNow)",
                      "Solution Coordinates (JNow)", "Plate Solve Capture Options", "Solver Mode"]
    buttons = _texts(page, QW.QPushButton)
    for label in ("Capture && Solve", "Load && Slew…", "Stop"):
        assert label in buttons
    assert "Manual" not in buttons and "Mount Model" not in buttons        # not offered
    assert buttons.count("Clear") == 1                                     # the results' Clear only; the log has none
    assert _texts(page, QW.QRadioButton) == ["Sync", "Slew to Target", "Nothing", "ASTAP"]
    tabs = page.findChild(QW.QTabWidget)
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Solution Results", "Polar Alignment"]
    assert [page.table.horizontalHeaderItem(i).text() for i in range(page.table.columnCount())] == \
        ["RA", "DEC", "Obj Name", "Result", "dRA", "dDE"]
    assert set(page.solution) == {"ra", "dec", "err", "pix", "pa", "fov", "ratio", "fl", "fnum"}
    assert page.exposure_spin.value() == 5.0 and page.accuracy_spin.value() == 30 and page.settle_spin.value() == 1500


def test_tc_plt_070_controls_offer_only_what_can_act(page):
    """PLT-070: Idle, Stop is off; Slew to Target is the default action; ASTAP is selected."""
    from galileo.platesolve import SolveAction
    assert page.capture_btn.isEnabled() and page.load_btn.isEnabled() and not page.stop_btn.isEnabled()
    assert page.action_radios[SolveAction.SLEW_TO_TARGET].isChecked()
    assert page.astap_radio.isChecked()


def test_tc_plt_070_top_bar_selectors_follow_the_solve_screen(window):
    """PLT-070: Solve needs an optical train, so the top bar offers both the Optics and the Camera selector there — and neither off it."""
    for slot in ("primary", "camera_2"):
        save_device_config(window.pier, "camera", driver="Alpaca", server="x", port=1, device_name=f"cam {slot}", slot=slot)
    _open(window, "equipment")
    window._refresh_optics_combo()
    window._refresh_camera_combo()
    assert not window._optics_combo.isVisibleTo(window._window) and not window._camera_combo.isVisibleTo(window._window)
    _open(window, "solve")
    window._refresh_optics_combo()
    window._refresh_camera_combo()
    assert window._optics_combo.isVisibleTo(window._window) and window._camera_combo.isVisibleTo(window._window)

    # And with a single camera too: which camera Solve will use is never left to be inferred.
    delete_device_config(window.pier, "camera", slot="camera_2")
    window._refresh_camera_combo()
    assert window._camera_combo.isVisibleTo(window._window) and window._camera_combo.count() == 1


# ---------------------------------------------------------------------------
# Following solves — and only while in view
# ---------------------------------------------------------------------------

def test_tc_plt_070_shows_a_solve_started_elsewhere(window, page, tmp_path):
    """PLT-070: A solve started by another part of the application shows its frame and results on the screen."""
    _open(window)
    frame = _frame(tmp_path)
    _solve_elsewhere(frame, GOOD).join()
    assert _pump(window, lambda: page.table.rowCount() == 1 and page.image_view.has_image and page._rows[0].status == "solved")

    assert [page.table.item(0, c).text() for c in (2, 3)] == ["Polaris", "✔"]
    assert page.table.item(0, 0).text() != "" and page.table.item(0, 1).text() != ""
    assert page.solution["pix"].text() == '3.00″' and page.solution["pa"].text() == "1.50°"
    assert page.solution["ra"].text() != "—"
    assert "frame.fits" in page.frame_label.text() and "solved" in page.frame_label.text()
    assert page._shown_path == str(frame)
    assert page.table.item(0, 4).text() == ""            # nobody gave it a target, so there is no error to show


def test_tc_plt_070_shows_a_failed_solve_with_its_reason(window, page, tmp_path):
    """PLT-070: A failed solve is a row marked as failed, whose reason is on hover; it does not replace the last good solution."""
    _open(window)
    _solve_elsewhere(_frame(tmp_path, "a.fits"), GOOD).join()
    assert _pump(window, lambda: page._rows and page._rows[0].status == "solved")
    _solve_elsewhere(_frame(tmp_path, "b.fits"), SolveResult(success=False, failure_reason="Not enough stars.")).join()
    assert _pump(window, lambda: len(page._rows) == 2 and page._rows[1].status == "failed")
    assert page.table.item(1, 3).text() == "✘" and page.table.item(1, 3).toolTip() == "Not enough stars."
    assert page.solution["pix"].text() == '3.00″'          # still the earlier good solution


def test_tc_plt_070_does_not_change_while_not_in_view(window, page, tmp_path):
    """PLT-070: While another section is showing, a solve changes nothing on the screen — no image decoded, no widget touched,
    no mount polling — and the screen catches up when it is shown again."""
    _open(window, "equipment")
    assert not page.isVisible() and not page._mount_timer.isActive()
    frame = _frame(tmp_path)
    _solve_elsewhere(frame, GOOD).join()
    assert _pump(window, lambda: len(page._rows) == 1 and page._rows[0].status == "solved")   # the result is recorded…

    assert page.table.rowCount() == 0                         # …but nothing was drawn
    assert not page.image_view.has_image and page._loading_path is None and page._shown_path is None
    assert page.solution["ra"].text() == "—" and page.frame_label.text() == "No frame yet"

    _open(window)                                              # back on the Solve screen
    assert page._mount_timer.isActive()
    assert page.table.rowCount() == 1 and page.table.item(0, 3).text() == "✔"
    assert page.solution["pix"].text() == '3.00″'
    assert _pump(window, lambda: page.image_view.has_image)    # the frame is loaded on return
    assert page._shown_path == str(frame)

    _open(window, "equipment")
    assert not page._mount_timer.isActive()


def test_tc_plt_070_has_no_log_pane_events_are_notices(window, page):
    """PLT-070: The Solve screen has no log pane of its own; what it does is announced as event notices (NOTE-010)."""
    assert not hasattr(page, "log_pane") and not hasattr(page, "_log_timer")


def test_tc_plt_070_screen_updates_through_a_solve_in_progress(window, page, tmp_path):
    """PLT-070: A solve shows as in progress from its start event, and is completed in place by its complete event."""
    _open(window)
    frame = str(_frame(tmp_path))
    get_bus().publish(SolveStartedEvent(source="test", fits_path=frame))
    assert _pump(window, lambda: page.table.rowCount() == 1)
    assert page.table.item(0, 3).text() == "…" and "solving" in page.frame_label.text()
    assert _pump(window, lambda: page.image_view.has_image)   # the frame is shown while it is being solved
    get_bus().publish(SolveCompleteEvent(source="test", fits_path=frame, result=GOOD))
    assert _pump(window, lambda: page.table.item(0, 3).text() == "✔")
    assert page.table.rowCount() == 1


# ---------------------------------------------------------------------------
# Capture & Solve, Load & Slew, Stop
# ---------------------------------------------------------------------------

def test_tc_plt_070_capture_and_solve_fills_the_screen(window, page):
    """PLT-070: Capture & Solve takes a frame, solves it, and shows the frame, the solution, its error against
    the target (where the mount pointed), and a timestamped log with the newest line first."""
    from galileo.platesolve import SolveAction
    _open(window)
    devices = _Devices(window, page, _Devices.near_mount(d_ra_deg=0.01))     # ~34″ east of the mount's pointing
    page.poll_mount()                                                        # (the screen polls on a timer; don't wait for it)
    assert _pump(window, lambda: page.scope_ra.text() != "")                 # the mount's position is on show
    page.exposure_spin.setValue(2.0)
    page.action_radios[SolveAction.NOTHING].setChecked(True)                 # isolate this test from the Action radio
    page.capture_btn.click()
    assert page._running.get(page._pier_key()) and not page.capture_btn.isEnabled() and page.stop_btn.isEnabled()
    assert _pump(window, lambda: not page._running.get(page._pier_key()) and page.table.rowCount() == 1 and page._rows[0].status == "solved")

    devices.camera.start_exposure.assert_awaited_once()
    assert devices.camera.start_exposure.await_args.kwargs["duration"] == 2.0
    assert devices.calls == []                                               # action set to Nothing: leave the mount alone
    row = page._rows[0]
    assert row.d_ra_arcsec == pytest.approx(0.01 * np.cos(np.radians(20.0)) * 3600, rel=0.02)
    assert row.d_dec_arcsec == pytest.approx(0.0, abs=0.1)
    assert page.table.item(0, 4).text().startswith("+") and page.table.item(0, 5).text() != ""
    assert re.match(r"33\.\d″ +\(dRA \+33\.\d″, dDE [+-]0\.\d″\)", page.solution["err"].text())
    assert _pump(window, lambda: page.image_view.has_image)
    assert page.capture_btn.isEnabled() and not page.stop_btn.isEnabled() and not page.busy.isVisible()



def test_tc_plt_070_two_piers_solve_concurrently(window, page):
    """PLT-070: two Piers can each run their own Capture & Solve at once — starting one on Pier B
    is not blocked by Pier A's still-running (held) solve, and Pier B's own buttons/busy-state follow
    only that Pier. A solve still running when the Pier is switched keeps its row, so the table shows
    both Piers' solves here (finished results from before the switch are cleared; see the next test)."""
    import threading
    from galileo.current_object import pier_key
    from galileo.observatory import create_observatory, create_pier
    from galileo.platesolve import SolveAction

    _open(window)
    page.action_radios[SolveAction.NOTHING].setChecked(True)                 # isolate this test from the Action radio
    pier_a = window._current_pier
    solving_a, release_a = threading.Event(), threading.Event()

    async def held_solver(path, hint=None):
        solving_a.set()
        release_a.wait(5)
        return GOOD

    devices_a = _Devices(window, page, GOOD)
    devices_a.solver._run_solver = held_solver
    page.capture_btn.click()
    assert solving_a.wait(5)
    assert page._running.get(pier_key(pier_a))

    pier_b = create_pier(create_observatory("Solve Concurrency"), "Pier B")
    window._current_pier = pier_b
    window._on_pier_changed()
    assert not page._running.get(pier_key(pier_b), False), "idle, even though Pier A is mid-solve"
    assert page.capture_btn.isEnabled() and not page.stop_btn.isEnabled()

    devices_b = _Devices(window, page, GOOD)
    page.capture_btn.click()
    assert _pump(window, lambda: not page._running.get(pier_key(pier_b), False))
    devices_b.camera.start_exposure.assert_awaited()
    assert page._running.get(pier_key(pier_a)) is True, "Pier A's solve is untouched and still going"

    release_a.set()
    assert _pump(window, lambda: not page._running.get(pier_key(pier_a), False))
    assert page.table.rowCount() == 2, "the shared results log shows both Piers' solves"


def test_tc_plt_070_switching_piers_clears_the_previous_piers_results_and_preview(window, page, tmp_path):
    """PLT-070: the results table, solution panel and preview belong to one shared view, so a Pier
    switch empties them rather than showing the previous Pier's solves. Reloading for the same Pier
    (as Options > Solve does) keeps them."""
    from galileo.observatory import create_observatory, create_pier
    from galileo.ui.solve_widgets import SolveRow

    _open(window)
    page._rows.append(SolveRow("a.fits"))
    page._rows[-1].status = "solved"
    page._latest_path = "a.fits"
    page.image_view.show_array(np.zeros((4, 4), dtype=np.uint8))
    page.refresh_view()
    page.reload()
    assert page.table.rowCount() == 1 and page.image_view.has_image, "same Pier: nothing cleared"

    window._current_pier = create_pier(create_observatory("Other Obs"), "Pier B")
    window._on_pier_changed()
    assert page.table.rowCount() == 0
    assert not page.image_view.has_image
    assert page._latest_path is None


def test_tc_plt_070_the_chosen_action_is_carried_out(window, page):
    """PLT-070: The Solver Action radio decides whether the solved position is synced to the mount."""
    from galileo.platesolve import SolveAction
    _open(window)
    devices = _Devices(window, page, _Devices.near_mount(d_ra_deg=0.01))
    page.action_radios[SolveAction.SYNC].setChecked(True)
    page.capture_btn.click()
    assert _pump(window, lambda: not page._running.get(page._pier_key()))
    assert [c[0] for c in devices.calls] == ["sync"]
    ra, dec = devices.calls[0][1:]         # sent in the mount's own frame: 0.01° east of where it pointed
    assert ra == pytest.approx(MOUNT_JNOW[0] + 0.01, abs=1e-3) and dec == pytest.approx(MOUNT_JNOW[1], abs=1e-3)


@pytest.mark.requirement("TC-PLT-100")
@pytest.mark.priority("P2")
def test_tc_plt_100_auto_centre_solves_and_centres_now_then_on_the_cadence(window, page):
    """PLT-100: Ticking Auto-Centre runs a Slew-to-Target pass at once (whatever Solver Action is chosen)
    and starts a timer at the Auto-Centre Cadence, default 2 minutes."""
    from galileo.platesolve import SolveAction
    _open(window)
    solution = _Devices.near_mount(d_ra_deg=0.0)
    _Devices(window, page, solution)
    window._set_current_object({"name": "M13", "ra_deg": solution.ra_deg, "dec_deg": solution.dec_deg,
                                "kind": "Star Atlas"})                  # already on target: one pass converges
    page.action_radios[SolveAction.NOTHING].setChecked(True)
    assert page.auto_centre_cadence.value() == 2 and not page._auto_centre_timer.isActive()

    actions = []
    real = page._solve_settings
    page._solve_settings = lambda action: (actions.append(action), real(action))[1]
    page.auto_centre_check.setChecked(True)
    assert page._auto_centre_timer.interval() == 2 * 60000
    assert _pump(window, lambda: page.table.rowCount() == 1 and not page._running.get(page._pier_key()))
    assert actions == [SolveAction.SLEW_TO_TARGET], "Auto-Centre centres even with Nothing chosen"

    page.auto_centre_cadence.setValue(5)
    assert page._auto_centre_timer.interval() == 5 * 60000
    page.auto_centre_check.setChecked(False)
    assert not page._auto_centre_timer.isActive()


@pytest.mark.requirement("TC-PLT-100")
@pytest.mark.priority("P2")
def test_tc_plt_100_auto_centre_skips_quietly_and_switches_off_on_stop(window, page, caplog):
    """PLT-100: A pass with no camera/mount/current object, or while one is running, is skipped with a log
    line and no dialog; Stop turns Auto-Centre off."""
    import logging
    _open(window)
    with caplog.at_level(logging.INFO):
        page.auto_centre_check.setChecked(True)           # no camera, mount or object
    assert not page._running.get(page._pier_key()) and window.boxes == []
    assert "Auto-Centre skipped" in caplog.text
    assert page._auto_centre_timer.isActive()

    page.stop()
    assert not page.auto_centre_check.isChecked() and not page._auto_centre_timer.isActive()


@pytest.mark.requirement("TC-PLT-100")
@pytest.mark.priority("P2")
def test_tc_plt_100_auto_centre_defers_to_imaging_and_guiding(window, page, caplog):
    """PLT-100: A pass is skipped while a session or the Imaging screen is using the camera; Auto-Centre is
    disabled, and unticked, while guiding runs."""
    import logging
    from types import SimpleNamespace
    _open(window)
    key = page._pier_key()
    solution = _Devices.near_mount(d_ra_deg=0.0)
    _Devices(window, page, solution)
    window._set_current_object({"name": "M13", "ra_deg": solution.ra_deg, "dec_deg": solution.dec_deg,
                                "kind": "Star Atlas"})

    window._imaging_capture_threads = {key: object()}              # the Imaging screen is exposing
    with caplog.at_level(logging.INFO):
        page._auto_centre_tick()
    assert "Imaging screen is capturing" in caplog.text and not page._running.get(key)
    window._imaging_capture_threads = {}

    guiding = SimpleNamespace(is_guiding=True)
    window._device_pages["guider"] = {"service_for": lambda k: guiding}
    page.auto_centre_check.setChecked(True)                        # ticking while guiding: switched straight off
    assert not page.auto_centre_check.isChecked() and not page._auto_centre_timer.isActive()
    page.refresh_auto_centre_enabled()
    assert not page.auto_centre_check.isEnabled() and not page.auto_centre_cadence.isEnabled()

    guiding.is_guiding = False
    page.refresh_auto_centre_enabled()
    assert page.auto_centre_check.isEnabled() and page.auto_centre_cadence.isEnabled()


def test_tc_plt_070_stop_ends_a_run_in_progress(window, page):
    """PLT-070: Stop cancels a run mid-exposure, aborts the camera, and puts the controls back."""
    _open(window)
    devices = _Devices(window, page, _Devices.near_mount())
    started = threading.Event()

    async def long_exposure(**kwargs):
        started.set()
        await asyncio.Event().wait()
    devices.camera.start_exposure = long_exposure
    page.capture_btn.click()
    assert _pump(window, started.is_set) and page.stop_btn.isEnabled()
    page.stop_btn.click()
    assert _pump(window, lambda: not page._running.get(page._pier_key()))
    devices.camera.abort_exposure.assert_awaited()
    assert page.capture_btn.isEnabled() and not page.stop_btn.isEnabled()
    assert page.table.rowCount() == 0                          # nothing was solved


def test_tc_plt_070_capture_without_a_camera_asks_for_one(window, page):
    """PLT-070: With no camera connected Capture & Solve says so instead of starting."""
    _open(window)
    window._camera_backends.clear()
    page.capture_btn.click()
    assert window.boxes == ["No camera connected"] and not page._running.get(page._pier_key())


def test_tc_plt_070_solving_without_astap_says_where_to_get_it(window, page, monkeypatch):
    """PLT-070: With ASTAP missing, Capture & Solve explains that rather than failing later in the log."""
    _open(window)
    _Devices(window, page, _Devices.near_mount())
    monkeypatch.setattr(PlateSolver, "_find_executable", staticmethod(lambda backend: ""))
    page.make_solver = page._default_solver
    page.capture_btn.click()
    assert window.boxes == ["ASTAP not found"] and not page._running.get(page._pier_key())


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_default_solver_uses_the_current_piers_saved_settings(window, page, monkeypatch):
    """PLT-060: Options > Solve's saved executable path and search parameters, for the
    currently selected Pier, are what a real Capture & Solve/Load & Slew run actually builds
    its PlateSolver from — not always the auto-detected executable and hardcoded defaults."""
    from galileo.observatory import save_solver_settings
    from galileo.platesolve import SolverParams

    monkeypatch.setattr(PlateSolver, "_find_executable", staticmethod(lambda backend: ""))
    save_solver_settings(window.pier, "/opt/astap/astap",
                         SolverParams(fov_hint_deg=1.5, search_radius_deg=12.0, downsample=3))

    solver = page._default_solver()
    assert solver is not None
    assert solver.executable == "/opt/astap/astap"
    assert (solver.params.fov_hint_deg, solver.params.search_radius_deg, solver.params.downsample) == (1.5, 12.0, 3)


def test_tc_plt_070_load_and_slew_solves_the_chosen_file(window, page, tmp_path, monkeypatch):
    """PLT-070: Load & Slew solves the FITS file picked in the dialog and slews the mount to its position."""
    _open(window)
    frame = _frame(tmp_path, "picked.fits")
    devices = _Devices(window, page, GOOD)
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(frame), "")))
    page.load_disk_action.trigger()
    assert _pump(window, lambda: not page._running.get(page._pier_key()) and page.table.rowCount() == 1)
    assert [c[0] for c in devices.calls] == ["slew"]
    assert page._rows[0].status == "solved"


def test_tc_plt_070_cancelling_the_file_dialog_does_nothing(window, page, monkeypatch):
    """PLT-070: Dismissing the Load & Slew file dialog starts nothing."""
    _open(window)
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    page.load_disk_action.trigger()
    assert not page._running.get(page._pier_key()) and page.table.rowCount() == 0


def _library_row(frame_id: str, path, frame_type: str = "LIGHT FRAME", name: str = "M 31"):
    from galileo.library.models.fits_file import fitsFile
    fitsFile.create(fitsFileId=frame_id, fitsFileName=str(path), fitsFileType=frame_type, fitsFileObject=name,
                    fitsFileDate="2026-11-01")


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_load_and_slew_solves_a_library_frame(window, page, tmp_path, monkeypatch):
    """PLT-070: Load & Slew solves the Library frame picked in the chooser and slews the mount to its position."""
    from galileo.ui.solve_library_picker import LibraryFrameDialog
    _open(window)
    _library_row("a", _frame(tmp_path, "library.fits"))
    devices = _Devices(window, page, GOOD)

    def choose(dialog):
        dialog.table.selectRow(0)
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(LibraryFrameDialog, "exec", choose)
    page.load_library_action.trigger()
    assert _pump(window, lambda: not page._running.get(page._pier_key()) and page.table.rowCount() == 1)
    assert [c[0] for c in devices.calls] == ["slew"]


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_library_chooser_lists_and_searches_light_frames(window, tmp_path):
    """PLT-070: The chooser offers only light frames, narrowed by the search, and nothing is loadable until one is picked."""
    from galileo.ui.solve_library_picker import LibraryFrameDialog
    _library_row("a", tmp_path / "a.fits", name="M 31")
    _library_row("b", tmp_path / "b.fits", name="M 42")
    _library_row("c", tmp_path / "c.fits", frame_type="DARK FRAME")
    dialog = LibraryFrameDialog()
    assert dialog.table.rowCount() == 2 and not dialog.load_button.isEnabled()
    dialog.search.setText("42")
    assert dialog.table.rowCount() == 1
    dialog.table.selectRow(0)
    assert dialog.selected()["id"] == "b" and dialog.load_button.isEnabled()


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_library_chooser_sorts_by_column_header(window, tmp_path):
    """PLT-070: Clicking a header sorts the chooser, numbers as numbers, and the picked row is still the frame loaded."""
    from galileo.ui.solve_library_picker import LibraryFrameDialog
    for frame_id, name in (("a", "M 31"), ("b", "M 2"), ("c", "m 110")):
        _library_row(frame_id, tmp_path / f"{frame_id}.fits", name=name)
    dialog = LibraryFrameDialog(theme=window._theme)

    def objects():
        return [dialog.table.item(row, 0).text() for row in range(dialog.table.rowCount())]

    dialog.table.sortByColumn(0, QtCore.Qt.SortOrder.AscendingOrder)
    assert objects() == ["M 2", "M 31", "m 110"]
    dialog.table.selectRow(0)
    assert dialog.selected()["id"] == "b"
    dialog.search.setText("m")                         # a refreshed list keeps the chosen order
    assert objects() == ["M 2", "M 31", "m 110"]


# ---------------------------------------------------------------------------
# Results table and plot
# ---------------------------------------------------------------------------

def _add_result(page, path: str, result: SolveResult, target=None) -> None:
    page._on_solve_started({"path": path})
    if target is not None:
        page._workflows[None] = type("W", (), {"target": target})()
        page._run_target_active[None] = True
    page._on_solve_finished({"path": path, "result": result, "size": (80, 60), "name": "Polaris"})
    page._run_target_active[None] = False


def test_tc_plt_070_results_can_be_cleared_removed_and_saved(window, page, tmp_path, monkeypatch):
    """PLT-070: Clear empties the table, Remove drops the selected rows, and Save writes the rest as CSV."""
    _open(window)
    for i in range(3):
        _add_result(page, f"f{i}.fits", GOOD, target=(37.95, 89.26 + 0.001 * i))
    assert page.table.rowCount() == 3

    page.table.selectRow(0)
    page.remove_btn.click()
    assert page.table.rowCount() == 2

    out = tmp_path / "out.csv"
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "")))
    page.save_btn.click()
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert [r["fits_path"] for r in rows] == ["f1.fits", "f2.fits"]
    assert float(rows[0]["ra_deg_j2000"]) == pytest.approx(37.95) and rows[0]["solved"] == "True"

    page.clear_results_btn.click()
    assert page.table.rowCount() == 0 and page.solution["ra"].text() == "—"


def test_tc_plt_070_error_plot_shows_solutions_that_have_a_target(window, page):
    """PLT-070: Only solutions that were compared with a target reach the error plot, and its rings follow Accuracy."""
    _open(window)
    _add_result(page, "a.fits", GOOD)                                          # no target: nothing to plot
    _add_result(page, "b.fits", GOOD, target=(37.95 + 0.01, 89.26))
    assert len(page.error_plot.points) == 1
    d_ra, d_dec = page.error_plot.points[0]
    assert d_ra != 0.0 or d_dec != 0.0
    page.accuracy_spin.setValue(45)
    assert page.error_plot.ring == 45.0
    page.error_plot.grab()                                                     # paints without error


def test_tc_plt_070_focal_length_and_scale_ratio_use_the_camera_and_train(window, page):
    """PLT-070: With the optical train and camera pixel size known, the solution shows the solved focal length, f-ratio and
    how far the solved pixel scale is from the one the train predicts."""
    from galileo.observatory import save_optical_tubes
    save_optical_tubes(window.pier, [{"name": "Scope", "focal_length_mm": 500.0, "aperture_mm": 100.0}])
    save_device_config(window.pier, "camera", driver="Alpaca", server="x", port=1, device_name="cam", slot="primary",
                       pixel_size_um=3.76)
    _open(window)
    expected_scale = 206.265 * 3.76 / 500.0                                    # 1.551″/px
    _add_result(page, "a.fits", SolveResult(success=True, ra_deg=10.0, dec_deg=20.0, rotation_deg=0.0,
                                            scale_arcsec_px=expected_scale * 1.02))
    assert page.solution["ratio"].text() == "1.02x"
    assert page.solution["fl"].text().endswith("(500)") and page.solution["fl"].text().startswith("490")
    assert page.solution["fnum"].text().startswith("4.9") and page.solution["fnum"].text().endswith("(5.0)")


# ---------------------------------------------------------------------------
# Bus housekeeping
# ---------------------------------------------------------------------------

def test_tc_plt_070_page_stops_listening_once_deleted(window, page):
    """PLT-070: A deleted page unsubscribes from the bus, so long-lived solves don't call into freed widgets."""
    bus = get_bus()
    handlers = list(page._bus_handlers)
    assert all(h in bus._handlers[t] for t, h in handlers)
    page.setParent(None)
    page.deleteLater()
    window.app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    window.app.processEvents()
    assert not any(h in bus._handlers[t] for t, h in handlers)
    bus.publish(SolveStartedEvent(source="test", fits_path="x.fits"))          # nothing left to call into


# ---------------------------------------------------------------------------
# Polar alignment tab (PLT-080)
# ---------------------------------------------------------------------------

_POLAR_LAT, _POLAR_LON = 51.0, -114.0


def _lst_now() -> float:
    import datetime as dt

    from galileo.planning.star_atlas import julian_date, local_sidereal_deg
    return local_sidereal_deg(julian_date(dt.datetime.now(dt.UTC)), _POLAR_LON)


def _zenith_solution() -> SolveResult:
    """The solve of the frame taken at the zenith that starts a polar-alignment run."""
    ra, dec = mount_frame_to_j2000(_lst_now(), _POLAR_LAT, None)
    return SolveResult(success=True, ra_deg=ra, dec_deg=dec, rotation_deg=0.0, scale_arcsec_px=3.0)


def _polar_solutions(count: int) -> list[SolveResult]:
    """*count* solves of a camera 35° from an axis 12′ too high and 0.3° east of the pole at the test site,
    turned 30° about it between solves (the last repeated)."""
    from galileo.planning.star_atlas import horizontal_to_equatorial
    from galileo.polaralign import _rotate_about, altaz_vector, apparent_sidereal_deg, from_apparent_place, vector_altaz

    axis = altaz_vector(_POLAR_LAT + 0.2, 0.3)
    perpendicular = np.cross(axis, [0.0, 0.0, 1.0])
    perpendicular /= np.linalg.norm(perpendicular)
    start = _rotate_about(axis, perpendicular, 35.0)
    when = dt.datetime.now(dt.UTC)
    lst = apparent_sidereal_deg(when, _POLAR_LON)
    results = []
    for i in range(count):
        alt, az = vector_altaz(_rotate_about(start, axis, 30.0 * min(i // 3, 3)))     # three frames a position
        ra, dec = horizontal_to_equatorial(alt, az, lst, _POLAR_LAT)
        j2000 = from_apparent_place(ra, dec, when)
        results.append(SolveResult(success=True, ra_deg=j2000[0], dec_deg=j2000[1], rotation_deg=0.0, scale_arcsec_px=3.0))
    return results


def test_tc_plt_080_polar_alignment_tab_has_its_controls(page):
    """PLT-080: The Polar Alignment tab offers a start button, the rotation step and direction and the refraction option, and starts idle."""
    assert page.polar_start_btn.isEnabled() and page.polar_start_btn.text() == "Start Polar Alignment"
    assert page.polar_step_spin.value() == 30 and not page.polar_from_zenith.isChecked()
    assert [page.polar_direction.itemData(i) for i in range(page.polar_direction.count())] == ["east", "west"]
    assert page.polar_refraction.isChecked()
    assert page.polar_status.text() == "Not started." and page.polar_total.text() == "—"


def test_tc_plt_080_polar_alignment_needs_a_camera_mount_and_site(window, page):
    """PLT-080: Without a camera, a mount, or a site location the start button says what is missing instead of running."""
    page.polar_start_btn.click()
    assert window.boxes == ["No camera connected"] and not page._running.get(page._pier_key())
    window.boxes.clear()

    _Devices(window, page, _polar_solutions(3))
    window._device_pages["mount"]["adapter"] = None
    page.polar_start_btn.click()
    assert window.boxes == ["No mount connected"]
    window.boxes.clear()

    window._device_pages["mount"]["adapter"] = MagicMock()
    page.polar_start_btn.click()
    assert window.boxes == ["Site location unknown"]
    assert not page._running.get(page._pier_key())


def test_tc_plt_080_polar_alignment_run_shows_the_error_and_advice(window, page, tmp_path, monkeypatch):
    """PLT-080: Start Polar Alignment turns the mount, solves, and shows the measured error with plain advice; Stop ends it."""
    window.observatory.latitude, window.observatory.longitude = _POLAR_LAT, _POLAR_LON
    window.observatory.save()
    devices = _Devices(window, page, [_zenith_solution(), *_polar_solutions(400)])
    # The scope starts anywhere (here low in the south-east, nowhere near the pole); the fake mount ends up where it is sent.
    slewed: list = []
    devices.mount.slew_to_coordinates = AsyncMock(side_effect=lambda ra, dec: (
        slewed.append((ra, dec)), devices.calls.append(("slew", ra, dec))))
    devices.mount.get_status = AsyncMock(side_effect=lambda: {
        "right_ascension": (slewed[-1][0] if slewed else 100.0) / 15.0,
        "declination": slewed[-1][1] if slewed else 10.0,
        "equatorial_system": "JNOW", "slewing": False})
    page.settle_spin.setValue(0)
    page.exposure_spin.setValue(0.1)
    page.polar_direction.setCurrentIndex(1)
    page.polar_refraction.setChecked(False)
    monkeypatch.setattr("galileo.ui.solve.POLAR_SETTLE_S", 0.0)    # the screen's 5 s minimum pause would stall the test
    page.polar_step_spin.setValue(30)              # the canned solutions below swing 30° a step
    page.polar_from_zenith.setChecked(True)        # this run goes through the zenith first (unticked is the default)
    _open(window, "solve")

    assert not page.polar_verify_btn.isEnabled()
    page.polar_start_btn.click()
    assert not page.polar_start_btn.isEnabled() and page.stop_btn.isEnabled()
    assert _pump(window, lambda: page.polar_total.text() != "—"), page.polar_status.text()

    assert page.polar_total.text().startswith("16′")        # 12′ high and 0.3°·cos(51°) east: 16.5′ from the pole
    assert re.match(r"↓ Up / down: move down 12\.0′", page.polar_altitude.text())
    assert page.polar_azimuth.text().startswith("← Left / right: move left")
    assert "<b>3. Adjust</b>" in page.polar_stage.text() and page.polar_setup.isHidden()
    slews = [call[1:] for call in devices.calls if call[0] == "slew"]
    assert slews[0][0] == pytest.approx(_lst_now(), abs=0.5) and slews[0][1] == pytest.approx(_POLAR_LAT, abs=0.01)  # zenith first
    assert [round((slews[0][0] - ra) % 360.0) for ra, _ in slews] == [0, 30, 60, 90]     # measured at the zenith, then turned

    assert _pump(window, lambda: page.polar_verify_btn.isEnabled())
    page.polar_verify_btn.click()
    assert not page.polar_verify_btn.isEnabled()

    page.stop()
    assert _pump(window, lambda: page.polar_start_btn.isEnabled())
    assert not page.stop_btn.isEnabled() and not page.polar_verify_btn.isEnabled()


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_backend_choice_is_saved_per_pier_and_preselects_solver_mode(window, page):
    """PLT-060: Options > Solve saves the solver backend per Pier (here a plugin's, since only ASTAP is
    built in); the Solve screen's Solver Mode starts on it and the solver is built from it."""
    from PySide6.QtWidgets import QComboBox

    from galileo.observatory import get_solver_backend
    from galileo.platesolve import SolverBackend, SolverBackendRegistry

    class _Fake(SolverBackend):
        key, label = "fake_solver", "Fake solver"

        async def solve(self, fits_path, hint, params):
            raise NotImplementedError

    SolverBackendRegistry.register(_Fake(), owner="test")
    try:
        window._on_pier_changed()
        window._solve_choices_refresh()
        options = window._options_page
        backend_combo = next(w for w in options.findChildren(QComboBox) if w.toolTip().startswith("Which solver"))
        backend_combo.setCurrentIndex(backend_combo.findData("fake_solver"))
        backend_combo.activated.emit(backend_combo.currentIndex())
        assert get_solver_backend(window.pier) == "fake_solver"
        page._add_plugin_modes()
        page._select_saved_backend()
        assert page._selected_backend() == "fake_solver"
        assert page._default_solver().backend == "fake_solver"
    finally:
        SolverBackendRegistry.unregister_owner("test")


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("P2")
def test_tc_plt_070_capture_options_reach_the_camera_and_filter_wheel(window, page):
    """PLT-070: Bin, Gain/ISO, Filter and Dark in Plate Solve Capture Options are applied to the
    solve exposure: binning and gain reach the camera, the wheel moves, and a dark is subtracted."""
    from galileo.platesolve import SolveAction

    _open(window)
    devices = _Devices(window, page, _Devices.near_mount())
    wheel = MagicMock()
    wheel.get_filter_names = MagicMock(return_value=["L", "R", "Ha"])
    wheel.move_to_filter = AsyncMock()
    window._device_pages["filter_wheel"] = {"adapter": wheel}
    page.refresh_filters()
    assert [page.filter_combo.itemText(i) for i in range(page.filter_combo.count())] == ["Current", "L", "R", "Ha"]
    page.action_radios[SolveAction.NOTHING].setChecked(True)
    page.bin_combo.setCurrentIndex(1)
    page.gain_spin.setValue(120)
    page.filter_combo.setCurrentText("Ha")
    page.capture_btn.click()
    assert _pump(window, lambda: not page._running.get(page._pier_key()) and page.table.rowCount() == 1)
    wheel.move_to_filter.assert_awaited_once_with("Ha")
    exposures = devices.camera.start_exposure.await_args_list
    assert [c.kwargs["frame_type"] for c in exposures] == ["Light"]   # darks are subtracted from the Library's master, not taken
    assert all(c.kwargs["binning"] == 2 and c.kwargs["gain"] == 120 for c in exposures)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("P2")
def test_tc_plt_070_filter_box_reads_a_device_adapter_wheel(window, page):
    """PLT-070: the Filter box works with the connected device adapter (``filter_names`` /
    ``position`` / ``move_to(slot)``), not just a controller: it lists the filters, names the one in
    the beam on its first entry, and picking another moves the wheel to that slot."""
    from galileo.platesolve import SolveAction

    class AdapterWheel:
        filter_names = ["L", "R", "Ha"]
        position = 1
        moved: list[int] = []

        async def move_to(self, index):
            self.moved.append(index)
            self.position = index

    _open(window)
    _Devices(window, page, _Devices.near_mount())
    wheel = AdapterWheel()
    window._device_pages["filter_wheel"] = {"adapter": wheel}
    page.refresh_filters()
    items = [page.filter_combo.itemText(i) for i in range(page.filter_combo.count())]
    assert items == ["Current (R)", "L", "R", "Ha"]
    page.action_radios[SolveAction.NOTHING].setChecked(True)
    page.filter_combo.setCurrentText("Ha")
    page.capture_btn.click()
    assert _pump(window, lambda: not page._running.get(page._pier_key()) and page.table.rowCount() == 1)
    assert wheel.moved == [2]
    assert page.filter_combo.itemText(0) == "Current (Ha)"      # repainted once the run ended
    assert page.filter_combo.currentText() == "Ha"


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("P2")
def test_tc_plt_070_layout_follows_the_frame_shape_unless_chosen(window, page):
    """PLT-070: like the Imaging screen, a portrait frame moves the image to a full-height column on the right
    and the Portrait / Landscape button overrides the frame's shape."""
    import numpy as np
    from galileo.ui.imaging import LANDSCAPE, PORTRAIT
    choice = page.layout_choice
    assert choice.orientation == LANDSCAPE and page._image_box.parent() is page._right
    choice.set_frame(np.zeros((60, 40), dtype=np.uint8))
    assert choice.orientation == PORTRAIT
    assert page._image_box.parent() is page and page._results_box.parent() is page and not page._right.isVisibleTo(page)
    choice.button.click()
    assert choice.orientation == LANDSCAPE and page._image_box.parent() is page._right
    choice.button.click()
    assert choice.manual is None
    assert choice.orientation == PORTRAIT


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("P2")
def test_tc_img_110_solve_preview_is_debayered_when_the_camera_or_header_says_colour(tmp_path):
    """IMG-110: the Solve screen's preview is debayered (colour) when the camera reports a Bayer pattern or the
    frame's own BAYERPAT header names one, and mono otherwise."""
    import numpy as np
    from astropy.io import fits
    from galileo.ui.solve import load_preview
    data = (np.random.default_rng(0).random((64, 64)) * 60000).astype(np.uint16)
    path = tmp_path / "frame.fits"
    fits.writeto(path, data)
    assert load_preview(str(path)).ndim == 2
    colour = load_preview(str(path), "RGGB")
    assert colour.ndim == 3 and colour.shape[2] == 3

    tagged = tmp_path / "tagged.fits"
    header = fits.Header()
    header["BAYERPAT"] = "GRBG"
    fits.writeto(tagged, data, header)
    assert load_preview(str(tagged)).ndim == 3


@pytest.mark.requirement("TC-PLUG-220")
@pytest.mark.priority("P2")
def test_tc_plug_220_solver_installed_while_running_is_offered_at_once(window, page):
    """PLUG-220 / PLUG-190: a solver registered after the window is built gets a Solver Mode button and an
    Options > Solve entry without a restart, and both go when it is unregistered."""
    from PySide6.QtWidgets import QComboBox

    from galileo.platesolve import SolverBackend, SolverBackendRegistry

    class Late(SolverBackend):
        key = "late"
        label = "Late solver"

    window._on_pier_changed()
    combo = next(w for w in window._options_page.findChildren(QComboBox) if w.toolTip().startswith("Which solver"))
    SolverBackendRegistry.register(Late(), owner="LatePlugin")
    try:
        window._sync_solver_choices()
        window._sync_solver_choices()                      # repeating adds nothing twice
        radios = [r for r, name in page._mode_backends.items() if name == "late"]
        assert [r.text() for r in radios] == ["Late solver"]
        assert combo.findData("late") >= 0
        radios[0].setChecked(True)
        assert page._selected_backend() == "late"
    finally:
        SolverBackendRegistry.unregister_owner("LatePlugin")
    window._sync_solver_choices()
    assert "late" not in page._mode_backends.values() and combo.findData("late") < 0
    assert page.astap_radio.isChecked()


def test_tc_plt_070_dark_availability_is_shown_and_ticks_subtract_dark(window, page, monkeypatch):
    """PLT-070: the screen says whether a dark master matches, ticks Subtract dark if so, and keeps an override."""
    from galileo import dark_master
    monkeypatch.setattr(page, "_frame_metadata", lambda: {"telescope": "T", "instrument": "C"})
    monkeypatch.setattr(dark_master, "find_dark_master_path",
                        lambda telescope, instrument, exposure, bx, by: "/x/Master-Dark.fits" if exposure == 5.0 else None)
    _open(window)
    page.refresh_dark_available()
    assert page.dark_available_label.text() == "Dark available" and page.subtract_dark_check.isChecked()
    assert "Master-Dark.fits" in page.dark_available_label.toolTip()

    page.exposure_spin.setValue(7.0)
    assert page.dark_available_label.text() == "No dark available" and not page.subtract_dark_check.isChecked()

    page.exposure_spin.setValue(5.0)
    page.subtract_dark_check.click()                       # the user overrides
    page.refresh_dark_available()
    assert not page.subtract_dark_check.isChecked()
    page.exposure_spin.setValue(7.0)
    page.exposure_spin.setValue(5.0)
    assert not page.subtract_dark_check.isChecked()        # remembered for that setup


def test_tc_plt_070_subtract_dark_is_applied_before_solving(window, page, monkeypatch):
    """PLT-070: with Subtract dark ticked, the solver is given the frame with the dark master taken off."""
    from galileo.platesolve import SolveAction
    from astropy.io import fits

    from galileo import dark_master
    devices = _Devices(window, page, GOOD)
    monkeypatch.setattr(page, "_frame_metadata", lambda: {"telescope": "T", "instrument": "C"})
    monkeypatch.setattr(dark_master, "find_dark_master_path", lambda *a: "/x/Master-Dark.fits")
    monkeypatch.setattr(dark_master, "load_master_data", lambda path: np.full((60, 80), 10000.0, dtype=np.float32))
    seen = []

    async def solve(path, *args, **kwargs):
        header = fits.getheader(path)
        seen.append((header.get("DARKMAST"), float(fits.getdata(path).max())))
        return GOOD

    devices.solver.solve = solve
    page.action_radios[SolveAction.NOTHING].setChecked(True)
    _open(window)
    page.capture_and_solve()
    assert _pump(window, lambda: bool(seen))
    assert seen[0] == ("Master-Dark.fits", 0.0)         # every pixel was below the dark
    _pump(window, lambda: not page._running.get(page._pier_key()))


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_target_accuracy_is_saved_per_pier(window, page):
    """PLT-080: The target accuracy set on the Polar Alignment tab is saved for the Pier and shown again."""
    from galileo.polaralign_settings import load_target_arcsec, save_target_arcsec
    page.polar_target_spin.setValue(90)
    assert load_target_arcsec(page._pier_key()) == 90.0
    assert page.polar_target.ring == pytest.approx(1.5)
    save_target_arcsec(page._pier_key(), 5.0)                      # out of range: held to the limit
    page.refresh_polar_target()
    assert page.polar_target_spin.value() == 30
