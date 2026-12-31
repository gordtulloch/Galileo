# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""CAL — Calibration / Flat Wizard (TC-CAL-010 … TC-CAL-060)."""

import pytest
from unittest.mock import AsyncMock


@pytest.fixture
def cal_service(mock_indi_camera, mock_filter_wheel, mock_flat_panel, tmp_path):
    cal_mod = pytest.importorskip("galileo.calibration")
    svc = cal_mod.CalibrationService(
        camera=mock_indi_camera,
        filter_wheel=mock_filter_wheel,
        flat_panel=mock_flat_panel,
        output_dir=tmp_path,
    )
    return svc


# ---------------------------------------------------------------------------
# TC-CAL-010
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-010")
@pytest.mark.priority("MVP")
async def test_tc_cal_010_adaptive_flat_exposure_to_target_adu(mock_indi_camera, cal_service):
    """CAL-010: Automated flat-frame capture routine adjusts exposure time to reach a configured target ADU."""
    import numpy as np
    call_count = [0]
    target_adu = 30000

    async def adaptive_expose(**kwargs):
        call_count[0] += 1

    async def get_frame():
        # After 2 attempts, 'succeed' at reaching target ADU
        adu = 10000 + call_count[0] * 15000
        return np.full((100, 100), min(adu, target_adu), dtype=np.uint16)

    mock_indi_camera.start_exposure = AsyncMock(side_effect=adaptive_expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=get_frame)

    result = await cal_service.run_flat_wizard(
        filter_name="Ha",
        count=5,
        target_adu=target_adu,
        adu_tolerance=0.05,
    )
    assert result.frames_captured == 5
    assert result.final_exposure_s > 0


# ---------------------------------------------------------------------------
# TC-CAL-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-020")
@pytest.mark.priority("MVP")
async def test_tc_cal_020_flat_frames_for_all_filters(mock_indi_camera, mock_filter_wheel, cal_service):
    """CAL-020: Capture configured number of flat frames per active filter automatically, cycling the filter wheel."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.full((100, 100), 30000, dtype=np.uint16))

    results = await cal_service.run_flat_wizard_all_filters(count_per_filter=3, target_adu=30000)

    assert len(results) == len(mock_filter_wheel.filter_names)
    for r in results:
        assert r.frames_captured == 3


# ---------------------------------------------------------------------------
# TC-CAL-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-030")
@pytest.mark.priority("MVP")
async def test_tc_cal_030_dark_and_bias_capture(mock_indi_camera, cal_service, tmp_path):
    """CAL-030: Dark-frame and bias-frame capture sequences with configurable exposure/count/binning."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((100, 100), dtype=np.float32))

    dark_result = await cal_service.capture_darks(exposure_s=300.0, count=10, binning=1)
    assert dark_result.frames_captured == 10

    bias_result = await cal_service.capture_biases(count=25, binning=1)
    assert bias_result.frames_captured == 25

    dark_files = list(tmp_path.rglob("*.fits"))
    assert len(dark_files) >= 10


# ---------------------------------------------------------------------------
# TC-CAL-040
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-040")
@pytest.mark.priority("MVP")
async def test_tc_cal_040_flat_panel_integration(mock_flat_panel, cal_service):
    """CAL-040: Integrate with a connected flat panel device to control brightness/cover as part of flat capture."""
    import numpy as np
    mock_flat_panel.cover_state = "Closed"
    cal_service._camera.get_image_array = AsyncMock(return_value=np.full((100, 100), 30000, dtype=np.uint16))

    await cal_service.run_flat_wizard(filter_name="L", count=5, target_adu=30000)

    mock_flat_panel.close_cover.assert_called()      # parked over the scope for the flats
    mock_flat_panel.light_on.assert_called()
    mock_flat_panel.set_brightness.assert_called()
    mock_flat_panel.light_off.assert_called()
    mock_flat_panel.open_cover.assert_called()       # and released afterwards


# ---------------------------------------------------------------------------
# TC-CAL-050
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-050")
@pytest.mark.priority("P2")
async def test_tc_cal_050_abort_if_adu_unreachable(mock_indi_camera, cal_service):
    """CAL-050: Abort and report the flat-capture routine if target ADU cannot be reached within exposure bounds."""
    import numpy as np
    # Always return images that are too dim regardless of exposure
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((100, 100), dtype=np.uint16))

    cal_mod = pytest.importorskip("galileo.calibration")
    with pytest.raises(cal_mod.FlatCalibrationError, match="target ADU"):
        await cal_service.run_flat_wizard(
            filter_name="Ha",
            count=5,
            target_adu=30000,
            max_exposure_s=60.0,
        )


# ---------------------------------------------------------------------------
# TC-CAL-060
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-060")
@pytest.mark.priority("MVP")
def test_tc_cal_060_flat_wizard_is_not_a_top_level_navigation_section():
    """CAL-060: The flat-wizard workflow is presented within the Imaging tab, not as a separate top-level section."""
    from galileo.ui.app_window import PRIMARY_SECTIONS
    section_ids = [section[0] for section in PRIMARY_SECTIONS]
    assert "flat_wizard" not in section_ids
    assert "imaging" in section_ids


@pytest.mark.requirement("TC-CAL-100")
@pytest.mark.priority("MVP")
def test_tc_cal_100_assistants_are_modeless_and_hide_while_running():
    """CAL-100: the Darks/Flats Assistants are modeless; while a run is going they hide (run continues), the
    Imaging button is marked running and reopens the same dialog; a Pier change hides them, closing idle ones."""
    import os
    from types import SimpleNamespace
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app_ = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.current_object import pier_key
    from galileo.ui.app_window import _assistant_dialog as ad

    button = QtWidgets.QPushButton("Darks…")
    pier = SimpleNamespace(name="P1", observatory=SimpleNamespace(name="O"))
    app = SimpleNamespace(_current_pier=pier, _assistant_dialogs={}, _assistant_buttons={"darks": button})
    key = pier_key(pier)

    dialog = ad._AssistantDialog()
    ad.register_assistant(app, "darks", key, dialog)
    dialog.show()
    assert not dialog.isModal()
    assert ad.reopen_assistant(app, "darks", key) and not ad.reopen_assistant(app, "flats", key)

    dialog.running = True
    ad.refresh_assistant_buttons(app)
    assert button.text() == "Darks… (running)"
    dialog.reject()                                      # Hide / ESC / X while running: hides, stays registered
    assert not dialog.isVisible() and app._assistant_dialogs[("darks", key)] is dialog
    assert ad.reopen_assistant(app, "darks", key) and dialog.isVisible()

    ad.hide_assistants_on_pier_change(app)               # a run in progress is hidden, not closed
    assert not dialog.isVisible() and app._assistant_dialogs[("darks", key)] is dialog

    dialog.running = False
    ad.hide_assistants_on_pier_change(app)               # idle: closed and forgotten
    assert ("darks", key) not in app._assistant_dialogs
    ad.refresh_assistant_buttons(app)
    assert button.text() == "Darks…"
    app_.processEvents()


# ---------------------------------------------------------------------------
# TC-CAL-090
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-090")
@pytest.mark.priority("MVP")
async def test_tc_cal_090_panel_flats_converge_exposure_and_drive_panel(mock_indi_camera, mock_flat_panel, tmp_path):
    """CAL-090: Flat Panel / Observatory Panel flats converge exposure to the target ADU, driving the panel port."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    mock_flat_panel.light_on, mock_flat_panel.light_off = AsyncMock(), AsyncMock()
    state = {"exp": 0.0}

    async def expose(duration, **kw):
        state["exp"] = duration

    async def frame():
        return np.full((10, 10), int(20000 * state["exp"]), dtype=np.uint16)   # linear in exposure

    mock_indi_camera.start_exposure = AsyncMock(side_effect=expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    results = await svc.run_panel_flats_all_filters("Flat Panel", ["L"], 2, max_well_depth=60000)
    assert results[0].frames_captured == 2
    assert abs(20000 * results[0].final_exposure_s - 30000) <= 3000
    mock_flat_panel.close_cover.assert_called()      # parked
    mock_flat_panel.light_on.assert_called()
    mock_flat_panel.set_brightness.assert_called()
    mock_flat_panel.open_cover.assert_called()       # released after the run

    mock_flat_panel.open_cover.reset_mock()
    svc2 = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc2._register_with_library = lambda path: None
    res = await svc2.run_panel_flats_all_filters("Observatory Panel", None, 1, max_well_depth=60000)
    assert res[0].frames_captured == 1
    mock_flat_panel.open_cover.assert_not_called()          # fixed panel: no device driven


@pytest.mark.requirement("TC-CAL-090")
@pytest.mark.priority("MVP")
async def test_tc_cal_090_panel_flats_rescale_brightness_or_fail(mock_indi_camera, mock_flat_panel, tmp_path):
    """CAL-090/CAL-050: brightness is rescaled when exposure bounds can't reach the target; unreachable fails."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    mock_flat_panel.light_on, mock_flat_panel.light_off = AsyncMock(), AsyncMock()
    level = {"b": 128}
    state = {"exp": 0.0}
    mock_flat_panel.set_brightness = AsyncMock(side_effect=lambda b: level.__setitem__("b", b))
    mock_indi_camera.start_exposure = AsyncMock(side_effect=lambda duration, **kw: state.__setitem__("exp", duration))

    async def frame():   # far too bright at brightness 128 even at the minimum exposure
        return np.full((10, 10), int(min(65535, 5e8 * state["exp"] * level["b"] / 128)), dtype=np.uint16)

    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    res = await svc.run_panel_flats_all_filters("Flat Panel", ["L"], 1, max_well_depth=60000, exposure_s=0.001)
    assert res[0].frames_captured == 1 and level["b"] < 128

    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((10, 10), dtype=np.uint16))
    with pytest.raises(cal_mod.FlatCalibrationError):
        await svc.run_panel_flats_all_filters("Observatory Panel", ["L"], 1, max_well_depth=60000)
    with pytest.raises(cal_mod.FlatCalibrationError):
        await cal_mod.CalibrationService(camera=mock_indi_camera, output_dir=tmp_path).run_panel_flats_all_filters(
            "Flat Panel", None, 1)
    # Max Well Depth is required for every flat method, panel ones included.
    with pytest.raises(cal_mod.FlatCalibrationError, match="Max Well Depth"):
        await svc.run_panel_flats_all_filters("Observatory Panel", ["L"], 1)


@pytest.mark.requirement("TC-CAL-090")
@pytest.mark.priority("MVP")
def test_tc_cal_090_flats_thread_dispatches_panel_methods():
    """CAL-090: the Flats Assistant's worker runs panel methods via run_panel_flats_all_filters and surfaces errors."""
    pytest.importorskip("PySide6")
    from unittest.mock import MagicMock
    from galileo.exceptions import FlatCalibrationError
    from galileo.ui.app_window._threads import _FlatsThread

    svc = MagicMock()
    svc.run_panel_flats_all_filters = AsyncMock(return_value=["r"])
    svc.run_sky_flats_all_filters = AsyncMock(return_value=["sky"])
    thread = _FlatsThread(svc, ["L"], 3, None, None, "Median", None, 0.1, method="Flat Panel")
    done, bad = [], []
    thread.finished_ok.connect(done.append)
    thread.failed.connect(bad.append)
    thread.run()
    assert done == [["r"]] and not bad
    args, kwargs = svc.run_panel_flats_all_filters.call_args
    assert args[:3] == ("Flat Panel", ["L"], 3) and kwargs["measure"] == "Median"
    svc.run_sky_flats_all_filters.assert_not_called()

    svc.run_panel_flats_all_filters = AsyncMock(side_effect=FlatCalibrationError("unreachable"))
    thread.run()
    assert bad == ["unreachable"]


@pytest.mark.requirement("TC-CAL-080")
@pytest.mark.priority("MVP")
def test_tc_cal_080_darks_move_the_filter_wheel_before_capturing():
    """CAL-080: the Darks Assistant's chosen filter is moved into the optical path before the first dark,
    not merely written into the frames' headers; a wheel already there is not moved, and a failed move stops the run."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock
    from galileo.ui.app_window._threads import _DarksThread

    def run(wheel, filter_name="Dark"):
        order = []
        service = MagicMock(stop_requested=False)
        service.capture_series = AsyncMock(side_effect=lambda *a, **k: order.append("capture"))
        thread = _DarksThread(service, [10.0], filter_name, 1, wheel=wheel)
        failures = []
        thread.failed.connect(failures.append)
        if wheel is not None:
            wheel.move_to = AsyncMock(side_effect=lambda i: order.append(f"move{i}"))
        thread.run()
        return order, failures

    wheel = SimpleNamespace(filter_names=["L", "R", "Dark"], position=0)
    assert run(wheel)[0] == ["move2", "capture"]
    assert run(SimpleNamespace(filter_names=["L", "Dark"], position=1))[0] == ["capture"]
    assert run(None)[0] == ["capture"]

    broken = SimpleNamespace(filter_names=["L", "Dark"], position=0)
    service = MagicMock(stop_requested=False)
    service.capture_series = AsyncMock()
    thread = _DarksThread(service, [10.0], "Dark", 1, wheel=broken)
    broken.move_to = AsyncMock(side_effect=RuntimeError("stuck"))
    failures = []
    thread.failed.connect(failures.append)
    thread.run()
    assert failures and "stuck" in failures[0] and not service.capture_series.called


@pytest.mark.requirement("TC-CAL-110")
@pytest.mark.priority("MVP")
async def test_tc_cal_110_flats_post_notices_and_deliver_frames(mock_indi_camera, tmp_path):
    """CAL-110: a flats run announces its steps, shows every exposure and saves only the accepted ones."""
    import numpy as np
    from galileo.bus import FrameCapturedEvent, get_bus
    from galileo.calibration import CalibrationService
    from galileo.notices import NoticeEvent
    from galileo.ui.imaging import ImagingService
    state = {"exp": 0.0}

    async def expose(duration, **kw):
        state["exp"] = duration

    async def frame():
        return np.full((32, 32), int(20000 * state["exp"]), dtype=np.uint16)

    mock_indi_camera.start_exposure = AsyncMock(side_effect=expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    frames = ImagingService(camera=mock_indi_camera)
    frames.pier_key, frames.scratch_dir = "pier-1", tmp_path
    frames.library_registrar = type("R", (), {"register_capture": lambda self, path: path.name})()
    notices, shown = [], []

    def on_notice(event):
        notices.append(event.payload["kind"])

    def on_frame(event):
        shown.append(event.payload["service"].status_text)

    get_bus().subscribe(NoticeEvent, on_notice)
    get_bus().subscribe(FrameCapturedEvent, on_frame)
    try:
        svc = CalibrationService(camera=mock_indi_camera, output_dir=tmp_path, frames=frames)
        await svc.run_panel_flats_all_filters("Observatory Panel", None, 2, max_well_depth=60000)
    finally:
        get_bus().unsubscribe(NoticeEvent, on_notice)
        get_bus().unsubscribe(FrameCapturedEvent, on_frame)

    assert notices[0] == "flats.started" and notices[-1] == "flats.finished"
    assert "flats.adjusting" in notices and "flats.frame" in notices
    assert len(frames.library_ids) == 2
    assert "not saved" in shown[0] and "2 added to the Library" in shown[-1]


@pytest.mark.requirement("TC-CAL-090")
@pytest.mark.priority("P2")
async def test_tc_cal_090_flats_run_is_logged_for_diagnosis(mock_indi_camera, tmp_path, caplog):
    """CAL-090: a flats run logs its settings, one line per test exposure (reading, target, verdict) and its end."""
    import logging
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")

    state = {"exp": 1.0}

    async def expose(duration, **kw):
        state["exp"] = duration

    async def frame():
        return np.full((10, 10), int(20000 * state["exp"]), dtype=np.uint16)

    mock_indi_camera.start_exposure = AsyncMock(side_effect=expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    mock_indi_camera.read_gain_offset = AsyncMock(return_value={"gain": 120, "offset": 30})
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    with caplog.at_level(logging.INFO, logger="galileo.calibration"):
        await svc.run_panel_flats_all_filters("Observatory Panel", None, 1, max_well_depth=60000)
    text = caplog.text
    assert "Flats run: method=Observatory Panel" in text and "camera_gain=120" in text
    assert "attempt 1/" in text and "-> rejected" in text and "-> accepted" in text
    assert "Flats run complete" in text


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_mnt_010_stop_sent_to_parked_alpaca_mount_is_not_logged(caplog, monkeypatch):
    """EQP-MNT-010: a rate-0 stop is still sent, but not logged as a device interaction."""
    import logging
    from galileo.adapters.alpaca import AlpacaMountAdapter

    mount = AlpacaMountAdapter(host="h", port=1)

    async def noop():
        return None

    mount._ensure_resolved = noop
    sent = []

    class _Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ErrorNumber": 0, "ErrorMessage": ""}'

    def fake_urlopen(req, timeout):
        sent.append(req.full_url)
        return _Reply()

    import galileo.adapters.alpaca._base as base
    monkeypatch.setattr(base, "urlopen_http", fake_urlopen)
    monkeypatch.setitem(__import__("sys").modules, "httpx", None)     # force the urllib path
    with caplog.at_level(logging.INFO):
        await mount.move_axis(0, 0.0)
    assert sent and sent[0].endswith("/moveaxis")
    assert "device interaction" not in caplog.text


@pytest.mark.requirement("TC-CAL-120")
@pytest.mark.priority("P2")
async def test_tc_cal_120_dark_flats_follow_the_flats_at_the_same_exposure(mock_indi_camera, mock_flat_panel, tmp_path):
    """CAL-120: with dark_flats, each filter's flats are followed by as many "Flat Dark" frames at the final
    flat exposure, taken after the panel is switched off; the Library's flat-dark detection accepts them."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    from galileo.library.core.utils import is_flat_dark_image_type

    calls = []
    state = {"exp": 1.0}

    async def expose(duration, frame_type="Light", **kw):
        state["exp"] = duration
        calls.append((frame_type, duration, mock_flat_panel.light_off.call_count))

    async def frame():
        return np.full((10, 10), int(20000 * state["exp"]), dtype=np.uint16)

    mock_indi_camera.start_exposure = AsyncMock(side_effect=expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    results = await svc.run_panel_flats_all_filters("Flat Panel", None, 2, max_well_depth=60000, dark_flats=True)
    darks = [c for c in calls if c[0] == "Flat Dark"]
    assert len(darks) == 2 and all(d[1] == results[0].final_exposure_s for d in darks)
    assert all(d[2] >= 1 for d in darks)             # panel already off when the dark flats were taken
    assert all(c[0] == "Flat Field" for c in calls if c not in darks)
    assert is_flat_dark_image_type("Flat Dark")
    assert (tmp_path / "flatdark").is_dir()


@pytest.mark.requirement("TC-CAL-130")
@pytest.mark.priority("P2")
async def test_tc_cal_130_panel_exposure_ramp_is_capped_and_light_is_on_for_the_first_exposure(
        mock_indi_camera, mock_flat_panel, tmp_path, monkeypatch):
    """CAL-130: the panel level is set and the light confirmed on before the first exposure, and a near-black
    reading never sends the exposure above 5x the initial exposure; brightness is raised instead."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    monkeypatch.setattr(cal_mod, "_PANEL_SETTLE_S", 0)

    order, exposures = [], []
    levels = {"v": 0}

    async def set_brightness(level):
        order.append(("level", level))
        levels["v"] = level

    async def expose(duration, **kw):
        order.append(("exposure", duration))
        exposures.append(duration)

    async def frame():
        # Dark until the panel is bright enough, then proportional to level x exposure.
        lit = levels["v"] >= 200
        return np.full((10, 10), min(int(60 * levels["v"] * exposures[-1]), 65535) if lit else 5, dtype=np.uint16)

    async def light_on():
        order.append(("light_on", None))

    mock_flat_panel.set_brightness = AsyncMock(side_effect=set_brightness)
    mock_flat_panel.light_on = AsyncMock(side_effect=light_on)
    mock_indi_camera.start_exposure = AsyncMock(side_effect=expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    await svc.run_panel_flats_all_filters("Flat Panel", None, 1, max_well_depth=60000, exposure_s=1.0,
                                          initial_brightness=100)

    first_exposure = next(i for i, o in enumerate(order) if o[0] == "exposure")
    assert order[0] == ("level", 100) and ("light_on", None) in order[:first_exposure]
    assert max(exposures) <= 5.0 + 1e-9, exposures                   # never above 5x the initial exposure
    assert levels["v"] >= 200                                         # brightness was raised instead


@pytest.mark.requirement("TC-CAL-130")
@pytest.mark.priority("P2")
def test_tc_cal_130_flats_start_values_are_saved_per_pier_and_method(settings_db):
    """CAL-130: the starting exposure/LED level are remembered per Pier and flat method, with defaults until saved."""
    from types import SimpleNamespace
    from galileo.observatory import FLATS_DEFAULT_EXPOSURE_S, FLATS_DEFAULT_LED_LEVEL, get_flats_start, set_flats_start

    one, two = SimpleNamespace(id=1, name="A"), SimpleNamespace(id=2, name="B")
    assert get_flats_start(one, "Flat Panel") == (FLATS_DEFAULT_EXPOSURE_S, FLATS_DEFAULT_LED_LEVEL)
    set_flats_start(one, "Flat Panel", 0.0375, 180)
    assert get_flats_start(one, "Flat Panel") == (0.0375, 180)
    assert get_flats_start(two, "Flat Panel") == (FLATS_DEFAULT_EXPOSURE_S, FLATS_DEFAULT_LED_LEVEL)
    assert get_flats_start(one, "Sky Flats") == (FLATS_DEFAULT_EXPOSURE_S, FLATS_DEFAULT_LED_LEVEL)


@pytest.fixture(autouse=True)
def _fast_panel_cover_waits(monkeypatch):
    cal_mod = pytest.importorskip("galileo.calibration")
    monkeypatch.setattr(cal_mod, "_PANEL_COVER_BLIND_WAIT_S", 0)
    monkeypatch.setattr(cal_mod, "_PANEL_COVER_SETTLE_S", 0)


@pytest.mark.requirement("TC-CAL-130")
@pytest.mark.priority("P2")
async def test_tc_cal_130_panel_flats_wait_for_the_cover_to_close(mock_indi_camera, mock_flat_panel, tmp_path):
    """CAL-130: no exposure is taken until the panel reports its cover closed (a moving cap ruins the frame)."""
    cal_mod = pytest.importorskip("galileo.calibration")
    states = iter(["Open", "Open", "Closed"])
    polls = []

    async def get_status():
        polls.append(1)
        return {"cover_state": next(states, "Closed"), "is_light_on": True}

    mock_flat_panel.get_status = get_status
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    await svc._wait_cover_closed(mock_flat_panel)
    assert len(polls) == 3


@pytest.mark.requirement("TC-CAL-130")
@pytest.mark.priority("P2")
async def test_tc_cal_130_cover_close_delay_is_waited_before_the_panel_is_lit(mock_indi_camera, mock_flat_panel, tmp_path, monkeypatch):
    """CAL-130: the Cover Close Delay is waited after the cover is closed and before the light comes on."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    events = []
    real_sleep = cal_mod.asyncio.sleep

    async def fake_sleep(seconds, *a, **k):
        if seconds == 7.5:
            events.append("delay")
        await real_sleep(0)

    monkeypatch.setattr(cal_mod.asyncio, "sleep", fake_sleep)
    mock_flat_panel.close_cover.side_effect = lambda: events.append("close")
    mock_flat_panel.light_on.side_effect = lambda: events.append("light")
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.full((4, 4), 30000, dtype=np.uint16))
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    await svc.run_panel_flats_all_filters("Flat Panel", None, 1, max_well_depth=60000, cover_settle_s=7.5)
    assert events.index("close") < events.index("delay") < events.index("light")


@pytest.mark.requirement("TC-CAL-130")
@pytest.mark.priority("P2")
def test_tc_cal_130_flats_default_method_follows_the_equipment_flat_panel(settings_db, monkeypatch):
    """CAL-130: the Flats Assistant defaults to the panel type set up in Equipment (None when there is none)."""
    from types import SimpleNamespace
    import galileo.observatory as obs

    pier = SimpleNamespace(id=1, name="A")
    monkeypatch.setattr(obs, "get_device_config", lambda p, c, slot="primary": None)
    assert obs.configured_flat_method(pier) is None
    monkeypatch.setattr(obs, "get_device_config", lambda p, c, slot="primary": SimpleNamespace(panel_type="Observatory Panel"))
    assert obs.configured_flat_method(pier) == "Observatory Panel"
    monkeypatch.setattr(obs, "get_device_config", lambda p, c, slot="primary": SimpleNamespace(panel_type="Flat Panel"))
    assert obs.configured_flat_method(pier) == "Flat Panel"


@pytest.mark.requirement("TC-CAL-130")
@pytest.mark.priority("P2")
async def test_tc_cal_130_exposure_search_does_not_flip_between_saturated_and_empty(mock_indi_camera, tmp_path):
    """CAL-130: starting far too bright with a 0.1 s hunting step must converge, not alternate between a
    saturated 0.101 s frame and a near-empty 0.001 s one (a minimum step as big as the exposure did that)."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    exposures = []

    async def expose(duration, **kw):
        exposures.append(duration)

    async def frame():
        return np.full((10, 10), min(int(500 + 600000 * exposures[-1]), 65535), dtype=np.uint16)   # 30000 ADU at ~0.05 s

    mock_indi_camera.start_exposure = AsyncMock(side_effect=expose)
    mock_indi_camera.get_image_array = AsyncMock(side_effect=frame)
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    results = await svc.run_panel_flats_all_filters("Observatory Panel", None, 1, max_well_depth=60000,
                                                    exposure_s=1.0, exposure_increment_s=0.1)
    assert results[0].frames_captured == 1
    assert len(exposures) <= 8, exposures
    assert 0.04 <= results[0].final_exposure_s <= 0.06


@pytest.mark.requirement("TC-CAL-090")
@pytest.mark.priority("MVP")
async def test_tc_cal_090_panel_flats_on_a_light_only_panel(mock_indi_camera, mock_flat_panel, tmp_path):
    """CAL-040/CAL-090: a flat panel with no dust cover is lit and used, and its absent cover is left alone."""
    import numpy as np
    cal_mod = pytest.importorskip("galileo.calibration")
    mock_flat_panel.get_status = AsyncMock(return_value={"cover_supported": False, "light_supported": True})
    mock_indi_camera.start_exposure = AsyncMock()
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.full((10, 10), 30000, dtype=np.uint16))
    svc = cal_mod.CalibrationService(camera=mock_indi_camera, flat_panel=mock_flat_panel, output_dir=tmp_path)
    svc._register_with_library = lambda path: None
    results = await svc.run_panel_flats_all_filters("Flat Panel", ["L"], 1, max_well_depth=60000)
    assert results[0].frames_captured == 1
    mock_flat_panel.light_on.assert_awaited()
    mock_flat_panel.close_cover.assert_not_called()
    mock_flat_panel.open_cover.assert_not_called()

    mock_flat_panel.get_status = AsyncMock(return_value={"cover_state": "NotPresent"})       # Alpaca's way
    assert not await cal_mod.has_dust_cover(mock_flat_panel)


# ---------------------------------------------------------------------------
# TC-CAL-140
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-CAL-140")
@pytest.mark.priority("P2")
def test_tc_cal_140_masters_are_made_from_the_run_frames_only(tmp_path, monkeypatch):
    """CAL-140: one master per calibration session from only the run's frames, correcting masters first; a
    group of one frame is reported instead of stacked."""
    import datetime
    import uuid

    from galileo.library.core import run_masters
    from galileo.library.database import init_db
    from galileo.library.models import fitsFile

    init_db(tmp_path / "library.db")

    def add(kind, exposure):
        ident = str(uuid.uuid4())
        fitsFile.create(fitsFileId=ident, fitsFileName=str(tmp_path / f"{ident}.fits"), fitsFileType=kind,
                        fitsFileObject=kind, fitsFileDate=datetime.datetime(2026, 1, 1, 12), fitsFileExpTime=exposure,
                        fitsFileTelescop="T", fitsFileInstrument="C", fitsFileXBinning="1", fitsFileYBinning="1")
        return ident

    add("Dark", "10")                                     # an earlier frame, not part of the run
    flats = [add("Flat", "1"), add("Flat", "1")]
    dark_flats = [add("Flat Dark", "1"), add("Flat Dark", "1")]
    darks = [add("Dark", "10"), add("Dark", "10")]
    lone = [add("Dark", "20")]

    made = []

    class Manager:
        def create_master_from_session(self, session_id, cal_type, min_files, progress, frame_ids=None):
            made.append((cal_type, sorted(frame_ids)))
            return object()

    monkeypatch.setattr(run_masters, "get_master_manager", lambda: Manager())
    result = run_masters.create_masters_for_frames(flats + dark_flats + darks + lone)

    assert made == [("dark", sorted(darks)), ("flatdark", sorted(dark_flats)), ("flat", sorted(flats))]
    assert result.created == 3 and len(result.problems) == 1 and "at least 2" in result.problems[0]
