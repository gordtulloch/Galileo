# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""FOC — Autofocus (TC-FOC-010 … TC-FOC-150)."""

import pytest
import numpy as np
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from galileo.bus import EventBus
from galileo.star_measure import StarMeasurement, camera_measure_options, measure_stars

from tests.star_sim import MAX_ADU, StarField, true_hfr


@pytest.fixture
def foc_service(mock_indi_camera, mock_focuser, tmp_path):
    foc_mod = pytest.importorskip("galileo.autofocus")
    svc = foc_mod.AutofocusService(
        camera=mock_indi_camera,
        focuser=mock_focuser,
        output_dir=tmp_path,
    )
    return svc


def _synthetic_hfr(position: int, best: int = 5000, width: float = 500.0) -> float:
    """V-curve HFR model: HFR(p) = 1 + ((p - best) / width) ** 2."""
    return 1.0 + ((position - best) / width) ** 2



# ---------------------------------------------------------------------------
# TC-FOC-010
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-010")
@pytest.mark.priority("MVP")
async def test_tc_foc_010_hfr_curve_fit_to_best_focus(mock_indi_camera, mock_focuser, foc_service):
    """FOC-010: Autofocus samples HFR at multiple focuser positions and fits a curve to determine best focus."""
    positions = [4000, 4250, 4500, 4750, 5000, 5250, 5500, 5750, 6000]
    hfr_values = [_synthetic_hfr(p, best=5000) for p in positions]

    call_idx = [0]

    async def mock_measure_hfr(confirm=False):
        hfr = hfr_values[call_idx[0] % len(hfr_values)]
        call_idx[0] += 1
        return hfr

    foc_service._measure_hfr = AsyncMock(side_effect=mock_measure_hfr)
    result = await foc_service.run(step_size=250, num_points=9)

    assert result.success is True
    assert abs(result.best_position - 5000) < 300


# ---------------------------------------------------------------------------
# TC-FOC-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-020")
@pytest.mark.priority("MVP")
async def test_tc_foc_020_move_to_best_and_confirm(mock_focuser, foc_service):
    """FOC-020: Move focuser to computed best-focus position and verify with a confirmation exposure."""
    foc_service._measure_hfr = AsyncMock(return_value=1.2)
    foc_service._last_best_position = 5050

    await foc_service.apply_and_confirm(best_position=5050)
    mock_focuser.move_to.assert_called_with(5050)
    assert foc_service._measure_hfr.call_count >= 1  # confirmation exposure taken


# ---------------------------------------------------------------------------
# TC-FOC-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-030")
@pytest.mark.priority("MVP")
async def test_tc_foc_030_report_failure_distinctly(mock_indi_camera, mock_focuser, foc_service):
    """FOC-030: Report autofocus failure distinctly; do not leave focuser at untested position."""
    initial_position = mock_focuser.position

    foc_service._measure_hfr = AsyncMock(return_value=float("nan"))

    pytest.importorskip("galileo.autofocus")
    result = await foc_service.run(step_size=250, num_points=5)

    assert result.success is False
    assert result.failure_reason != ""
    # Focuser must be returned to the position it started at
    mock_focuser.move_to.assert_called_with(initial_position)


# ---------------------------------------------------------------------------
# TC-FOC-040
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-040")
@pytest.mark.priority("P2")
async def test_tc_foc_040_record_run_for_later_review(foc_service, tmp_path):
    """FOC-040: Record each autofocus run's sample points and resulting curve for later review."""
    positions = [4500, 4750, 5000, 5250, 5500]
    hfr_values = [_synthetic_hfr(p, best=5000) for p in positions]
    call_idx = [0]

    async def mock_hfr(confirm=False):
        v = hfr_values[call_idx[0] % len(hfr_values)]
        call_idx[0] += 1
        return v

    foc_service._measure_hfr = AsyncMock(side_effect=mock_hfr)
    result = await foc_service.run(step_size=250, num_points=5)

    assert result.sample_points is not None
    assert len(result.sample_points) == 5
    assert result.curve_coefficients is not None


# ---------------------------------------------------------------------------
# TC-FOC-050
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-050")
@pytest.mark.priority("MVP")
async def test_tc_foc_050_manual_and_trigger_invocation(foc_service):
    """FOC-050: Autofocus invocable both manually (on demand) and via sequencer triggers."""
    foc_service._measure_hfr = AsyncMock(return_value=1.0)
    foc_service._last_best_position = 5000

    # Manual invocation
    await foc_service.run_manual(step_size=250, num_points=5)
    assert foc_service.last_run is not None

    # Trigger-based invocation (same entry point with 'trigger' context)
    await foc_service.run_triggered(reason="hfr_increase", threshold=0.2)
    assert foc_service.last_run is not None


# ---------------------------------------------------------------------------
# TC-FOC-060
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
async def test_tc_foc_060_apply_filter_offset_without_full_run(mock_focuser, foc_service):
    """FOC-060: Apply per-filter focus offset on filter change without a full autofocus run."""
    foc_service._filter_offsets = {"Ha": 0, "OIII": -50, "SII": 10}
    foc_service._current_position = 5000

    await foc_service.apply_filter_offset(from_filter="Ha", to_filter="OIII")
    expected = 5000 + (-50 - 0)
    mock_focuser.move_to.assert_called_with(expected)


@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
def test_tc_foc_060_use_filter_offsets_default_and_override(monkeypatch):
    """FOC-060: "Use Filter Offsets" defaults on once offsets exist; a saved choice overrides."""
    from types import SimpleNamespace
    from galileo import observatory, settings_store
    pier = SimpleNamespace(id=7, name="P")
    saved: dict = {}
    monkeypatch.setattr(settings_store, "get_setting",
                        lambda ns, key, default=None, scope="": saved.get((ns, key, scope), default))
    monkeypatch.setattr(settings_store, "set_setting",
                        lambda ns, key, value, scope="": saved.__setitem__((ns, key, scope), value) or True)

    monkeypatch.setattr(observatory, "get_filter_offset_steps", lambda p: {})
    assert observatory.use_filter_offsets(pier) is False
    assert observatory.use_filter_offsets(None) is False

    monkeypatch.setattr(observatory, "get_filter_offset_steps", lambda p: {"Ha": 0, "OIII": -50})
    assert observatory.use_filter_offsets(pier) is True

    observatory.set_use_filter_offsets(pier, False)
    assert observatory.use_filter_offsets(pier) is False


# ---------------------------------------------------------------------------
# TC-FOC-070
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_autofocus_params_per_profile(minimal_profile):
    """FOC-070: Allow configuration of autofocus parameters (step size, points, exposure, backlash) per profile."""
    foc_mod = pytest.importorskip("galileo.autofocus")
    params = foc_mod.AutofocusParams(
        step_size=150,
        num_points=9,
        exposure_s=5.0,
        backlash_compensation=50,
    )
    assert params.step_size == 150
    assert params.num_points == 9
    assert params.exposure_s == 5.0
    assert params.backlash_compensation == 50


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
async def test_tc_foc_070_backlash_compensation_overshoots_before_every_move(mock_indi_camera, mock_focuser, tmp_path):
    """FOC-070: a configured backlash compensation actually overshoots-then-returns on every
    focuser move during a run, not just a dataclass field nothing reads."""
    foc_mod = pytest.importorskip("galileo.autofocus")
    svc = foc_mod.AutofocusService(
        camera=mock_indi_camera, focuser=mock_focuser, output_dir=tmp_path, backlash_compensation=50,
    )
    await svc._move_to(5000)
    assert mock_focuser.move_to.await_args_list == [((4950,),), ((5000,),)]


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
async def test_tc_foc_070_unset_backlash_overshoots_by_two_steps(mock_indi_camera, mock_focuser, foc_service):
    """FOC-070: with no backlash configured, a move still arrives going outward, from two sweep steps below."""
    await foc_service._move_to(5000)
    assert mock_focuser.move_to.await_args_list == [((4600,),), ((5000,),)]


# ---------------------------------------------------------------------------
# TC-FOC-080
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-FOC-080")
@pytest.mark.priority("P2")
async def test_tc_foc_080_aberration_inspection_per_region(mock_indi_camera, foc_service):
    """FOC-080: Aberration-inspection tool computing per-region HFR/tilt indicators across the frame."""
    frame = np.zeros((600, 800), dtype=np.float32)
    # Plant synthetic stars at corners to simulate tilt
    for cy, cx, fwhm in [(75, 100, 3.0), (75, 700, 5.0), (525, 100, 4.5), (525, 700, 6.0)]:
        y, x = np.mgrid[0:600, 0:800]
        frame += np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * fwhm ** 2))

    mock_indi_camera.get_image_array = AsyncMock(return_value=frame)
    result = await foc_service.run_aberration_inspection()

    assert result is not None
    assert len(result.regions) >= 3
    for region in result.regions:
        assert "hfr" in region or hasattr(region, "hfr")


# ---------------------------------------------------------------------------
# TC-FOC-090 — the run is reported on the event bus (what the Focus screen follows)
# ---------------------------------------------------------------------------

@pytest.fixture
def focus_events(foc_service, monkeypatch):
    """The service on a private bus, recording every focus event; star measurement is stubbed
    to a V-curve so the tests don't depend on SEP."""
    from galileo import autofocus as foc_mod
    from galileo.bus import (
        EventBus,
        FocusCompleteEvent,
        FocusFrameEvent,
        FocusStartedEvent,
    )

    monkeypatch.setattr(foc_mod, "measure_stars", lambda frame, **_: StarMeasurement(
        _synthetic_hfr(foc_service._current_position), 0.1, 12, 12))
    foc_service._camera.get_image_array = AsyncMock(return_value=np.zeros((20, 30), dtype=np.float32))
    bus = EventBus()
    foc_service._event_bus = bus
    seen: list = []
    for event_type in (FocusStartedEvent, FocusFrameEvent, FocusCompleteEvent):
        bus.subscribe(event_type, seen.append)
    return seen


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
async def test_tc_foc_090_run_publishes_start_each_frame_and_completion(foc_service, mock_focuser, focus_events):
    """FOC-090: a run reports its start, every measured frame (with star count, HFR, FWHM) and its result."""
    foc_service.exposure_s = 2.5
    result = await foc_service.run(step_size=100, num_points=5)

    # 5 sweep frames plus 1 confirmation frame at the best-focus position (FOC-020)
    kinds = [type(e).__name__ for e in focus_events]
    assert kinds == ["FocusStartedEvent"] + ["FocusFrameEvent"] * 6 + ["FocusCompleteEvent"]
    started, *frames, complete = focus_events
    sweep_frames, confirm_frame = frames[:5], frames[5]
    assert started.payload["positions"] == [4800, 4900, 5000, 5100, 5200]
    assert [f.payload["position"] for f in sweep_frames] == started.payload["positions"]
    assert sweep_frames[2].payload["hfr"] == pytest.approx(1.0)
    assert sweep_frames[2].payload["fwhm"] == pytest.approx(2.0)
    assert sweep_frames[2].payload["star_count"] == 12
    assert sweep_frames[0].payload["frame"].shape == (20, 30)
    assert all(not f.payload.get("confirm", False) for f in sweep_frames)
    assert complete.payload["result"] is result and result.success
    # the focuser actually ends up at the computed best-focus position
    assert confirm_frame.payload["position"] == result.best_position
    assert confirm_frame.payload["confirm"] is True
    mock_focuser.move_to.assert_called_with(result.best_position)
    # each frame is a fresh exposure of the configured length, including the confirmation
    assert foc_service._camera.start_exposure.await_count == 6
    foc_service._camera.start_exposure.assert_awaited_with(duration=2.5)


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
async def test_tc_foc_090_a_failed_run_still_publishes_completion(foc_service, focus_events):
    """FOC-090: a run that fails reports that too, so a screen following it never waits on a run that has ended."""
    foc_service._camera.get_image_array = AsyncMock(return_value=None)
    result = await foc_service.run(step_size=100, num_points=3)

    assert not result.success
    assert [type(e).__name__ for e in focus_events] == ["FocusStartedEvent", "FocusCompleteEvent"]
    assert focus_events[-1].payload["result"] is result


@pytest.mark.requirement("TC-FOC-090")
@pytest.mark.priority("MVP")
async def test_tc_foc_090_cancel_stops_the_run_and_restores_the_focuser(foc_service, mock_focuser, focus_events):
    """FOC-090: cancelling a run stops it after the exposure in progress and puts the focuser back where it began."""
    from galileo.bus import FocusFrameEvent

    foc_service._event_bus.subscribe(FocusFrameEvent, lambda e: foc_service.cancel() if e.payload["position"] == 4900 else None)
    result = await foc_service.run(step_size=100, num_points=5)

    assert not result.success and result.failure_reason == "Cancelled"
    assert [e.payload["position"] for e in focus_events if isinstance(e, FocusFrameEvent)] == [4800, 4900]
    mock_focuser.move_to.assert_called_with(5000)
    assert type(focus_events[-1]).__name__ == "FocusCompleteEvent"


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_measure_stars_accepts_non_contiguous_frame():
    """FOC-070: star measurement must work (SEP rejects non-C-contiguous arrays) when a frame arrives
    transposed/F-ordered."""
    rng = np.random.default_rng(1)
    frame = rng.normal(800, 20, (200, 300)).astype(np.float32)
    yy, xx = np.mgrid[-6:7, -6:7]
    star = 20000 * np.exp(-(yy ** 2 + xx ** 2) / 6.0)
    for y, x in ((50, 60), (120, 200), (150, 90)):
        frame[y - 6:y + 7, x - 6:x + 7] += star
    f_ordered = np.asfortranarray(frame)
    assert not f_ordered.flags["C_CONTIGUOUS"]
    result = measure_stars(f_ordered)
    assert result.stars_used >= 3 and result.hfr


# ---------------------------------------------------------------------------
# TC-FOC-100 … 130 — manual focus
# ---------------------------------------------------------------------------

class _Focuser:
    def __init__(self, position=5000, max_step=10000, temperature=4.5):
        self.position, self.max_step, self.temperature = position, max_step, temperature
        self.moves = []

    async def move_to(self, position):
        self.moves.append(position)
        self.position = position


@pytest.mark.requirement("TC-FOC-100")
@pytest.mark.priority("MVP")
async def test_tc_foc_100_manual_moves_halt_and_readings_need_no_screen():
    """FOC-100: manual focus moves in or out by a step, moves to an absolute position, halts and reads the
    position and temperature, as functions of the focus module."""
    from galileo.autofocus import ManualFocus
    f = _Focuser()
    mf = ManualFocus(f)
    assert mf.position() == 5000 and mf.temperature() == 4.5
    assert await mf.move_by(-120) == 4880 and f.position == 4880
    assert await mf.move_by(300) == 5180 and await mf.move_to(7000) == 7000 and f.moves[-1] == 7000
    await mf.halt()
    assert f.moves[-1] == 7000                                          # no halt of its own: holds where it is
    stopped = []
    f.halt = lambda: stopped.append(True)
    await mf.halt()
    assert stopped == [True]
    assert ManualFocus(_Focuser(temperature=None)).temperature() is None
    assert ManualFocus(object()).position() is None
    with pytest.raises(ValueError):
        await ManualFocus(object()).move_by(10)


@pytest.mark.requirement("TC-FOC-100")
@pytest.mark.priority("MVP")
async def test_tc_foc_100_limits_and_backlash_are_applied_once():
    """FOC-100 / FOC-110: the focuser's own travel and the user's limits hold every move; with a backlash
    set the focuser approaches the target from the same side."""
    from galileo.autofocus import ManualFocus
    f = _Focuser(position=100, max_step=9000)
    mf = ManualFocus(f, travel_min=500, travel_max=8000)
    assert mf.clamp(-5) == 500 and mf.clamp(20000) == 8000 and mf.clamp(4000) == 4000
    assert await mf.move_to(9500) == 8000 and f.position == 8000
    assert await mf.move_by(-99999) == 500
    assert ManualFocus(_Focuser(max_step=6000), travel_max=8000).clamp(7000) == 6000       # the tighter wins
    f2 = _Focuser(position=3000)
    await ManualFocus(f2, backlash=150).move_to(3500)
    assert f2.moves == [3350, 3500]
    f3 = _Focuser(position=3000)
    await ManualFocus(f3, backlash=150, travel_min=100).move_to(120)
    assert f3.moves == [100, 120]                                       # the overshoot is limited too


@pytest.mark.requirement("TC-FOC-110")
@pytest.mark.priority("MVP")
def test_tc_foc_110_the_focus_screen_uses_the_modules_manual_focus():
    """FOC-110: the desktop Focus screen consumes ManualFocus instead of driving the focuser itself."""
    import inspect

    from galileo.ui import focus
    source = inspect.getsource(focus.FocusPage.manual_move) + inspect.getsource(focus.FocusPage._move_worker)
    assert "ManualFocus" in source and "move_to(" in source and ".move_to(position)" not in source.replace(
        "manual.move_to(position)", "")


@pytest.mark.requirement("TC-FOC-120")
@pytest.mark.priority("MVP")
async def test_tc_foc_120_control_surface_offers_focus_not_a_generic_focuser_move():
    """FOC-120: manual focus is published under the focus area, from the module's own ManualFocus; a
    remote client reaches it through the registry and gets the same limits."""
    from galileo.autofocus import ManualFocus
    from galileo.control_surface import Arg, OperationSpec, Registry

    f = _Focuser(position=5000, max_step=6000)
    mf = ManualFocus(f)
    reg = Registry()
    reg.register(OperationSpec("focus.move_to", "operate", (Arg("position", "int", minimum=0),), needs_lease=True),
                 lambda ctx, a: mf.move_to(a["position"]))
    reg.register(OperationSpec("focus.move_by", "operate", (Arg("steps", "int"),), needs_lease=True),
                 lambda ctx, a: mf.move_by(a["steps"]))
    assert not any(n.startswith("focuser.") for n in reg.names())
    assert (await reg.invoke("focus.move_to", {"position": 9000}, "p1", "c")).value == 6000        # same limit
    assert (await reg.invoke("focus.move_by", {"steps": -1000}, "p1", "c")).value == 5000


@pytest.mark.requirement("TC-FOC-130")
@pytest.mark.priority("MVP")
async def test_tc_foc_130_a_held_move_runs_while_beats_arrive_and_stops_on_the_deadman():
    """FOC-130: a held move keeps stepping while the keep-alive arrives and halts when it stops, using the
    deadman semantics of CSURF-400."""
    import asyncio

    from galileo.autofocus import ManualFocus
    from galileo.control_surface import HoldManager

    now = [0.0]
    holds = HoldManager(lambda: now[0], beat_s=0.25, deadman_s=0.6)
    f = _Focuser(position=1000)
    halted = []
    f.halt = lambda: halted.append(f.position)
    mf = ManualFocus(f, pier_key="p1", step=10)
    hold_id = mf.start_hold(holds, +1, "client-a")
    for _ in range(20):
        await asyncio.sleep(0)
    assert f.position > 1000 and holds.active("p1") == [hold_id]
    moved = f.position
    now[0] += 0.3
    holds.beat(hold_id, "client-a")
    now[0] += 0.5
    assert holds.check() == 0                                           # a beat 0.5 s ago is still fresh
    now[0] += 0.2
    assert holds.check() == 1
    for _ in range(20):
        await asyncio.sleep(0)
    assert halted and holds.active("p1") == []
    settled = f.position
    for _ in range(20):
        await asyncio.sleep(0)
    assert f.position == settled >= moved                                # nothing moves after the stop
    inward = mf.start_hold(holds, -1, "client-a")
    for _ in range(10):
        await asyncio.sleep(0)
    assert f.position < settled
    assert holds.cancel_pier("p1", "lease changed") == 1 and inward


@pytest.mark.requirement("TC-FOC-010")
@pytest.mark.priority("MVP")
def test_tc_foc_010_hfr_rises_monotonically_with_defocus():
    """FOC-010: the HFR measured from a crowded star field must rise steadily as the stars defocus, so the
    sweep's V-curve is a V. Regression: deblending split defocused donuts into small fragments and noise
    detections swung the median, so HFR was huge at moderate defocus and tiny when far out of focus."""
    from itertools import pairwise

    import numpy as np

    rng = np.random.default_rng(3)
    size, n = 700, 90
    xs, ys = rng.uniform(70, size - 70, n), rng.uniform(70, size - 70, n)
    flux = rng.uniform(3000, 40000, n)
    noise = rng.normal(500, 8, (size, size))

    def frame(radius: float):
        img = noise.copy()
        r = int(max(radius * 2.5, 6)) + 2
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        for x, y, f in zip(xs, ys, flux, strict=True):
            ix, iy = int(x), int(y)
            d = np.hypot(xx - (x - ix), yy - (y - iy))
            p = np.exp(-d ** 2 / (2 * 1.3 ** 2)) if radius < 1 else 1 / (1 + np.exp((d - radius) / 0.8))
            img[iy - r:iy + r + 1, ix - r:ix + r + 1] += p / p.sum() * f
        return img

    hfrs = [measure_stars(frame(r)).hfr for r in (0.5, 3, 6, 9, 12, 15)]
    assert all(b > a for a, b in pairwise(hfrs)), hfrs
    assert hfrs[0] < 2.5 and hfrs[-1] > 8


@pytest.mark.requirement("TC-FOC-010")
@pytest.mark.priority("MVP")
def test_tc_foc_010_low_hfr_from_few_stars_is_ignored():
    """FOC-010: a low HFR backed by few stars (a hot pixel, a noise speck) is left out of the V-curve fit,
    while a high HFR with few stars (really defocused) and any reading with plenty of stars are kept."""
    from galileo.autofocus import unreliable_points
    #            far out        far out       near focus  focus  near focus  bogus      far out
    hfr =    [9.0, 7.0, 5.0, 3.0, 1.5, 3.0, 5.0, 0.9, 8.0]
    counts = [40,  90,  150, 260, 280, 250, 140, 12,  35]
    drop = unreliable_points(hfr, counts)
    assert drop == [False] * 7 + [True, False]       # only the 0.9-from-12-stars reading goes
    assert unreliable_points([2.0], [0]) == [True]    # no stars at all: only the placeholder HFR
    assert unreliable_points([2.0, 3.0], [-1, -1]) == [False, False]   # not measured: not judged
    assert unreliable_points([], []) == []


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
def test_tc_foc_070_binning_reaches_the_camera():
    """FOC-070: the configured binning is passed with the focus exposures; 1 leaves it to the adapter."""
    from galileo.autofocus import AutofocusService
    assert AutofocusService(binning=2)._exposure_options() == {"binning": 2}
    assert AutofocusService()._exposure_options() == {}


# ---------------------------------------------------------------------------
# Focuser movement and filter offsets, against a simulated focuser (tests/focus_sim.py)
# ---------------------------------------------------------------------------

@pytest.fixture(params=["alpaca", "indi"])
async def sim_focuser(request):
    """``make(**Motion options) -> (adapter, motion)`` for both focuser drivers."""
    from galileo.adapters import indi

    from tests.focus_sim import FOCUSER, Motion, SimAlpacaFocuser, SlowFocuserServer

    opened: list = []

    async def make(**options):
        motion = Motion(**options)
        if request.param == "alpaca":
            return SimAlpacaFocuser(motion), motion
        server = SlowFocuserServer(motion)
        adapter = indi.IndiFocuserAdapter(host="127.0.0.1", port=server.port, device_name=FOCUSER)
        opened.append((adapter, server))
        await adapter.connect()
        return adapter, motion

    yield make
    for adapter, server in opened:
        await adapter.disconnect()
        server.close()


def _hyperbola(position: float, best: float) -> float:
    return float(np.hypot(1.5, 0.008 * (position - best)))


def _optical_service(monkeypatch, focuser, motion, *, best: int, **options):
    """An ``AutofocusService`` whose camera records where the drawtube really is at each exposure, with the
    star measurement replaced by an ideal curve about *best*. Returns ``(service, exposures)``, the latter a
    list of ``(focuser still moving, optical position)``."""
    from galileo import autofocus as foc_mod
    from galileo.bus import EventBus

    exposures: list[tuple[bool, int]] = []

    class Camera:
        async def start_exposure(self, **kwargs):
            exposures.append((motion.moving, motion.optical))

        async def get_image_array(self):
            return np.array([[exposures[-1][1]]])

    monkeypatch.setattr(foc_mod, "measure_stars", lambda frame, **_: StarMeasurement(
        _hyperbola(float(frame[0, 0]), best), 0.1, 50, 50))
    service = foc_mod.AutofocusService(camera=Camera(), focuser=focuser, event_bus=EventBus(), **options)
    return service, exposures


@pytest.mark.requirement("TC-FOC-140")
@pytest.mark.priority("MVP")
async def test_tc_foc_140_move_returns_only_when_the_focuser_has_stopped(sim_focuser):
    """FOC-140: a focuser move is complete when the focuser has stopped, not when the command is sent."""
    focuser, motion = await sim_focuser(speed=2000, delay=0.05)
    await focuser.move_to(6000)
    assert not motion.moving
    assert focuser.position == 6000 == motion.position


@pytest.mark.requirement("TC-FOC-140")
@pytest.mark.priority("MVP")
async def test_tc_foc_140_no_exposure_starts_while_the_focuser_is_moving(sim_focuser, monkeypatch):
    """FOC-140: every focus exposure, including the confirmation, starts with the focuser at rest."""
    focuser, motion = await sim_focuser(speed=4000, delay=0.02)
    service, exposures = _optical_service(monkeypatch, focuser, motion, best=5000)
    await service.run(step_size=100, num_points=5)
    assert exposures and not any(moving for moving, _ in exposures), exposures


@pytest.mark.requirement("TC-FOC-140")
@pytest.mark.priority("MVP")
async def test_tc_foc_140_a_move_that_ends_elsewhere_is_an_error(sim_focuser):
    """FOC-140: a focuser that stops somewhere other than the requested position is reported, not accepted."""
    from galileo.exceptions import DeviceError

    focuser, _motion = await sim_focuser(speed=4000, lands_short=200)
    with pytest.raises(DeviceError):
        await focuser.move_to(6000)


@pytest.mark.requirement("TC-FOC-140")
@pytest.mark.priority("MVP")
async def test_tc_foc_140_halt_stops_a_move_in_progress(sim_focuser):
    """FOC-140: halting stops the focuser short of its target, and the interrupted move ends promptly."""
    import asyncio

    from galileo.autofocus import ManualFocus

    focuser, motion = await sim_focuser(speed=1000)
    manual = ManualFocus(focuser)
    move = asyncio.create_task(manual.move_to(9000))
    await asyncio.sleep(0.4)
    await manual.halt()
    await asyncio.wait([move], timeout=2.0)
    await asyncio.sleep(0.2)
    assert move.done() and not motion.moving
    assert 5000 < motion.position < 8000


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
async def test_tc_foc_070_backlash_return_is_sent_after_the_overshoot_finishes(sim_focuser, monkeypatch):
    """FOC-070: the return from a backlash overshoot is not sent while the overshoot is still running."""
    focuser, motion = await sim_focuser(speed=4000, delay=0.02)
    service, _exposures = _optical_service(monkeypatch, focuser, motion, best=5000, backlash_compensation=200)
    await service.move_to(5600)
    assert motion.commands == [5400, 5600]
    assert motion.commands_while_moving == 0


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
async def test_tc_foc_070_final_move_lands_on_focus_with_backlash_left_unset(monkeypatch):
    """FOC-070: the final move approaches from the sweep's side, so 300 steps of backlash with the setting at 0
    does not leave the drawtube short of best focus."""
    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000, backlash=300)
    service, _exposures = _optical_service(monkeypatch, SimAlpacaFocuser(motion), motion, best=4700)
    result = await service.run(step_size=200, num_points=9)
    assert result.success
    assert abs(motion.optical - 4700) <= 25, motion.optical


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
async def test_tc_foc_070_backlash_compensation_cannot_stack(monkeypatch):
    """FOC-070: driving a focuser through its controller adds no second overshoot to the service's own."""
    from galileo.core.devices import FocuserController

    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000)
    controller = FocuserController(SimAlpacaFocuser(motion))
    service, _exposures = _optical_service(monkeypatch, controller, motion, best=5000, backlash_compensation=50)
    await service.move_to(5600)
    assert motion.commands == [5550, 5600]


@pytest.mark.requirement("TC-FOC-030")
@pytest.mark.priority("MVP")
async def test_tc_foc_030_sweep_positions_are_limited_before_the_sweep(monkeypatch):
    """FOC-030: the sweep is planned inside the travel range, so every recorded position is one the focuser
    was really at."""
    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000)
    focuser = SimAlpacaFocuser(motion)
    focuser.travel_max = 5400
    service, _exposures = _optical_service(monkeypatch, focuser, motion, best=4900)
    result = await service.run(step_size=200, num_points=9)
    positions = [p for p, _ in result.sample_points]
    assert max(positions) <= 5400 and len(set(positions)) == len(positions), positions


@pytest.mark.requirement("TC-FOC-030")
@pytest.mark.priority("MVP")
async def test_tc_foc_030_too_little_travel_for_the_sweep_is_refused(monkeypatch):
    """FOC-030: a travel range too narrow for the sweep is reported as such, without moving through it."""
    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000)
    focuser = SimAlpacaFocuser(motion)
    focuser.travel_min, focuser.travel_max = 4900, 5100
    service, exposures = _optical_service(monkeypatch, focuser, motion, best=5000)
    result = await service.run(step_size=200, num_points=9)
    assert not result.success and "travel" in result.failure_reason.lower(), result.failure_reason
    assert not exposures


@pytest.mark.requirement("TC-FOC-030")
@pytest.mark.priority("MVP")
async def test_tc_foc_030_an_error_mid_sweep_returns_the_focuser_to_the_start(monkeypatch):
    """FOC-030: an exception during the sweep does not leave the focuser at an untested position."""
    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000)
    service, exposures = _optical_service(monkeypatch, SimAlpacaFocuser(motion), motion, best=5000)
    expose = service._camera.start_exposure

    async def fail_on_third(**kwargs):
        if len(exposures) == 2:
            raise RuntimeError("camera went away")
        await expose(**kwargs)

    service._camera.start_exposure = fail_on_third
    with pytest.raises(RuntimeError):
        await service.run(step_size=200, num_points=9)
    assert motion.position == 5000


@pytest.mark.requirement("TC-FOC-030")
@pytest.mark.priority("MVP")
@pytest.mark.parametrize("hfr", [[1.83, 1.78, 1.74, 1.71, 1.69], [1.69, 1.71, 1.74, 1.78, 1.83]],
                         ids=["beyond-the-top", "beyond-the-bottom"])
async def test_tc_foc_030_a_minimum_outside_the_sweep_is_not_moved_to(mock_focuser, foc_service, hfr):
    """FOC-030: a nearly flat curve can put the fitted minimum far outside the positions sampled; the run fails
    and the focuser is never sent there."""
    initial_position = mock_focuser.position
    foc_service._measure_hfr = AsyncMock(side_effect=[*hfr, hfr[-1]])     # one more for a confirmation frame

    result = await foc_service.run(step_size=250, num_points=5)

    assert result.success is False
    assert "outside" in result.failure_reason, result.failure_reason
    positions = [p for p, _ in result.sample_points]
    moves = [c.args[0] for c in mock_focuser.move_to.call_args_list]
    lowest = min(positions) - foc_service.overshoot      # each move starts this far below its target
    assert all(lowest <= m <= max(positions) for m in moves), moves
    assert moves[-1] == initial_position


@pytest.mark.requirement("TC-EQP-FOC-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_foc_010_alpaca_relative_focuser_is_sent_the_difference():
    """EQP-FOC-010: a relative-only Alpaca focuser is sent the step difference, not the absolute target."""
    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000)
    focuser = SimAlpacaFocuser(motion, absolute=False)
    await focuser.move_to(5200)
    assert motion.position == 5200


@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
def test_tc_foc_060_measured_offset_moves_towards_the_new_filters_focus(monkeypatch, mock_focuser):
    """FOC-060: with L in focus at 5000 and Ha at 5100, the offsets the Filter Offsets dialog saves move the
    focuser to 5100 on changing from L to Ha."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from galileo import autofocus as foc_mod
    from galileo import observatory
    from galileo.ui.filter_offsets_dialog import FilterOffsetsDialog

    best = {"L": 5000, "Ha": 5100}
    wheel = SimpleNamespace(filter_names=list(best), position=0)

    async def turn(index):
        wheel.position = index

    wheel.move_to = turn

    class Sweep:
        def __init__(self, **kwargs):
            pass

        async def run(self, **kwargs):
            return foc_mod.AutofocusResult(success=True, best_position=best[wheel.filter_names[wheel.position]])

    saved: dict = {}
    real_service = foc_mod.AutofocusService
    monkeypatch.setattr(foc_mod, "AutofocusService", Sweep)
    monkeypatch.setattr(observatory, "get_autofocus_params", lambda pier: foc_mod.AutofocusParams())
    monkeypatch.setattr(observatory, "save_filter_offset",
                        lambda pier, offset: saved.__setitem__(offset.filter_name, offset))
    monkeypatch.setattr(observatory, "get_filter_offsets", lambda pier: list(saved.values()))

    dialog = MagicMock()
    dialog._stop_requested = False
    dialog.table.item.side_effect = lambda row, column: SimpleNamespace(text=lambda: wheel.filter_names[row])
    dialog._primary_box.side_effect = lambda row: SimpleNamespace(isChecked=lambda: row == 0)
    FilterOffsetsDialog._worker(dialog, None, None, wheel, SimpleNamespace(id=1), [0, 1])
    dialog._failed.emit.assert_not_called()

    steps = {name: offset.offset_steps for name, offset in saved.items()}
    service = real_service(focuser=mock_focuser, filter_offsets=steps)
    service._current_position = 5000
    asyncio.run(service.apply_filter_offset("L", "Ha"))
    mock_focuser.move_to.assert_called_with(5100)


@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
async def test_tc_foc_060_no_move_when_a_filter_has_no_saved_offset(mock_focuser):
    """FOC-060: an unmeasured filter is not treated as having offset 0; the focuser stays where it is."""
    from galileo.autofocus import AutofocusService

    service = AutofocusService(focuser=mock_focuser, filter_offsets={"L": 0, "Ha": 100})
    service._current_position = 5100
    await service.apply_filter_offset("Ha", "OIII")
    mock_focuser.move_to.assert_not_called()


@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
def test_tc_foc_060_changing_the_primary_filter_rebases_every_offset(monkeypatch):
    """FOC-060: offsets are differences from one baseline, so choosing another Primary filter restates them all."""
    from dataclasses import replace
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from galileo import observatory
    from galileo.autofocus import FilterOffset
    from galileo.ui.filter_offsets_dialog import FilterOffsetsDialog

    saved = {
        "L": FilterOffset("L", is_primary=True, measurements=(5000, None, None, None), offset_steps=0),
        "Ha": FilterOffset("Ha", measurements=(5100, None, None, None), offset_steps=100),
    }
    monkeypatch.setattr(observatory, "get_filter_offsets", lambda pier: list(saved.values()))

    def save(pier, offset):                      # as the real one does: there is only ever one Primary
        if offset.is_primary:
            saved.update({name: replace(o, is_primary=False) for name, o in saved.items()})
        saved[offset.filter_name] = offset

    monkeypatch.setattr(observatory, "save_filter_offset", save)

    dialog = MagicMock()
    dialog.table.rowCount.return_value = 2
    dialog.table.item.return_value = SimpleNamespace(text=lambda: "Ha")
    FilterOffsetsDialog._on_primary_toggled(dialog, 1, True)
    assert (saved["Ha"].offset_steps, saved["L"].offset_steps) == (0, -100)


@pytest.mark.requirement("TC-FOC-140")
@pytest.mark.priority("MVP")
async def test_tc_foc_140_cancel_halts_a_move_and_returns_to_the_start():
    """FOC-140: cancelling a run interrupts the focuser move in progress and goes back to where it began."""
    import asyncio

    from galileo.autofocus import AutofocusService
    from galileo.bus import EventBus
    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000, speed=1000)
    service = AutofocusService(focuser=SimAlpacaFocuser(motion), event_bus=EventBus())
    run = asyncio.create_task(service.run(step_size=500, num_points=9))
    await asyncio.sleep(0.4)
    service.cancel()
    result = await asyncio.wait_for(run, 10)
    assert not result.success and result.failure_reason == "Cancelled"
    assert motion.position == 5000 and not motion.moving
    assert min(motion.commands) == 2000 and len(motion.commands) <= 4      # no further sweep points were sent


@pytest.mark.requirement("TC-FOC-070")
@pytest.mark.priority("MVP")
async def test_tc_foc_070_settle_time_passes_between_a_move_and_the_exposure(monkeypatch):
    """FOC-070: the settle time is waited after the focuser stops, before exposing."""
    import time

    from tests.focus_sim import Motion, SimAlpacaFocuser

    motion = Motion(5000)
    service, _exposures = _optical_service(monkeypatch, SimAlpacaFocuser(motion), motion, best=5000, settle_s=0.3)
    started = time.monotonic()
    await service.move_to(5600)
    assert time.monotonic() - started >= 0.3


@pytest.mark.requirement("TC-FOC-060")
@pytest.mark.priority("P2")
def test_tc_foc_060_upgrade_recalculates_saved_offsets_and_lists_the_rest(settings_db):
    """FOC-060: migration 047 restates saved offsets from their measurements; one without any is not applied
    but listed for re-measurement."""
    import importlib

    from galileo import observatory
    from galileo.autofocus import FilterOffset
    from galileo.library.database import db

    pier = observatory.create_pier(observatory.create_observatory("Obs offsets"), "Pier offsets")
    for offset in (
        FilterOffset("L", is_primary=True, measurements=(5000, 5002, None, None), offset_steps=0),
        FilterOffset("Ha", measurements=(5100, 5102, None, None), offset_steps=-100),       # saved with the old sign
        FilterOffset("OIII", offset_steps=40),
    ):
        observatory.save_filter_offset(pier, offset)
    migration = importlib.import_module("galileo.library.migrations.047_correct_filter_offset_sign")
    migration._recalculate(db)
    migration._recalculate(db)                                                            # safe to run twice
    assert observatory.get_filter_offset_steps(pier) == {"L": 0, "Ha": 100}
    assert observatory.get_stale_filter_offsets(pier) == {"OIII": 40}


# --- FOC-150: star measurement ---------------------------------------------

def _measured(field, radius, *, seeing=1.3, **options):
    return measure_stars(field.render(radius, seeing_sigma=seeing), saturation=MAX_ADU, **options)


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
@pytest.mark.parametrize("options", [{}, {"bayer": "RGGB"}, {"hot_pixels": 300, "bright": 6}],
                         ids=["mono", "colour", "hot-pixels-and-saturated-stars"])
def test_tc_foc_150_hfr_is_within_5_percent_from_sharp_to_well_defocused(options):
    """FOC-150: the HFR matches the radius holding half the light, for mono and colour cameras, with or
    without hot pixels and saturated stars, and never falls as defocus grows."""
    field = StarField(3, **options)
    bayer = {"bayer_pattern": options["bayer"]} if "bayer" in options else {}
    values = []
    for radius in (1.5, 3, 5, 8, 12, 16):
        result = _measured(field, radius, **bayer)
        assert result.hfr == pytest.approx(true_hfr(radius), rel=0.05), radius
        assert result.stars_used >= 30 and result.uncertainty >= 0.0299 * result.hfr
        values.append(result.hfr)
    assert values == sorted(values)


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
def test_tc_foc_150_a_frame_that_cannot_be_measured_has_no_value():
    """FOC-150: no stars, only hot pixels, only saturated stars, too few stars or a flat frame give no
    number at all, and say why."""
    frames = {
        "sky only": StarField(3, stars=0).render(0),
        "hot pixels only": StarField(3, stars=0, hot_pixels=1500).render(0),
        "saturated stars only": StarField(3, stars=0, bright=12).render(5),
        "two stars": StarField(3, stars=2).render(3),
        "flat": np.full((300, 300), 500, dtype=np.uint16),
    }
    for name, frame in frames.items():
        result = measure_stars(frame, saturation=MAX_ADU)
        assert (result.hfr, result.uncertainty, result.fwhm) == (None, None, None), name
        assert result.reason, name


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
@pytest.mark.parametrize(("radius", "transparency"), [(12, 0.08), (20, 0.2), (16, 0.12)])
def test_tc_foc_150_faint_defocused_rings_do_not_read_as_small_stars(radius, transparency):
    """FOC-150: through cloud, a well-defocused ring is found only in pieces; the pieces must not be
    reported as small stars."""
    for seed in (1, 3, 4):
        field = StarField(seed, size=1200)
        result = measure_stars(field.render(radius, transparency=transparency), saturation=MAX_ADU)
        assert result.hfr is None or result.hfr == pytest.approx(true_hfr(radius), rel=0.1), (seed, result)


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
def test_tc_foc_150_far_out_donuts_are_measured():
    """FOC-150: rings far out of focus still read their size rather than a random small value."""
    field = StarField(3, size=1600, stars=50, flux=(2e5, 2e6))
    for radius in (22, 35, 45):
        assert _measured(field, radius).hfr == pytest.approx(true_hfr(radius), rel=0.05), radius


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
def test_tc_foc_150_saturation_uses_the_cameras_maximum():
    """FOC-150: a 12-bit camera's stars saturate at 4095, which is where they are rejected."""
    frame = np.minimum(StarField(3).render(3), 4095).astype(np.uint16)
    clipped = measure_stars(frame, saturation=4095)
    unaware = measure_stars(frame)
    assert clipped.stars_used < unaware.stars_used


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
def test_tc_foc_150_dark_master_is_subtracted(tmp_path):
    """FOC-150: a matching dark master is taken off before measuring."""
    from astropy.io import fits
    field = StarField(3)
    rng = np.random.default_rng(5)
    glow = np.zeros((field.size, field.size), dtype=np.float32)
    glow[rng.integers(5, field.size - 5, 400), rng.integers(5, field.size - 5, 400)] = 4000
    glow = np.maximum.reduce([glow, np.roll(glow, 1, 0), np.roll(glow, 1, 1), np.roll(glow, (1, 1), (0, 1))])
    glow = np.maximum.reduce([glow, np.roll(glow, 2, 0), np.roll(glow, 2, 1), np.roll(glow, (2, 2), (0, 1))])
    path = tmp_path / "dark.fits"
    fits.writeto(path, glow)
    frame = field.render(0) + glow.astype(np.uint16)          # 4x4 warm patches, which look like stars
    contaminated = measure_stars(frame, saturation=MAX_ADU)
    cleaned = measure_stars(frame, saturation=MAX_ADU, dark_path=str(path))
    assert cleaned.hfr == pytest.approx(true_hfr(0), rel=0.05)
    assert cleaned.stars_detected < contaminated.stars_detected


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
async def test_tc_foc_150_camera_pattern_and_maximum_reach_the_measurement():
    """FOC-150: the colour mosaic and maximum value the camera reports are used, but not the mosaic of a
    binned camera, whose colours are already mixed."""
    camera = SimpleNamespace(get_bayer_pattern=AsyncMock(return_value="RGGB"), get_max_adu=AsyncMock(return_value=4095))
    assert await camera_measure_options(camera) == {"bayer_pattern": "RGGB", "saturation": 4095.0}
    assert await camera_measure_options(camera, binning=2) == {"saturation": 4095.0}
    assert await camera_measure_options(MagicMock()) == {}


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
async def test_tc_foc_150_a_position_with_no_value_is_left_out_of_the_fit(monkeypatch):
    """FOC-150: one unmeasurable frame neither fails the run nor enters the curve as a number."""
    foc_mod = pytest.importorskip("galileo.autofocus")
    focuser = SimpleNamespace(position=5000, max_step=100000, move_to=AsyncMock())

    async def move_to(position):
        focuser.position = position

    focuser.move_to = move_to
    service = foc_mod.AutofocusService(focuser=focuser, camera=None, event_bus=EventBus(), step_size=100)

    async def measure(confirm=False):
        offset = service._current_position - 5000
        service._last_star_count = 20
        return None if offset == -200 else 2.0 + (offset / 200) ** 2

    monkeypatch.setattr(service, "_measure_hfr", measure)
    result = await service.run(step_size=100, num_points=7)
    assert result.success and abs(result.best_position - 5000) <= 2
    assert (4800, None) in result.sample_points and result.rejected_positions == [4800]


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
async def test_tc_foc_150_imaging_screen_measures_with_the_cameras_details(mock_indi_camera):
    """FOC-150: the Imaging screen's refocus trigger, statistics and history use the camera's mosaic and
    maximum value, and no mosaic once binned."""
    imaging = pytest.importorskip("galileo.ui.imaging")
    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value="RGGB")
    mock_indi_camera.get_max_adu = AsyncMock(return_value=4095)
    service = imaging.ImagingService(camera=mock_indi_camera)
    await service._detect_bayer_pattern()
    assert service.measure_options() == {"bayer_pattern": "RGGB", "saturation": 4095.0}
    service.binning = 2
    assert service.measure_options() == {"saturation": 4095.0}


@pytest.mark.requirement("TC-FOC-150")
@pytest.mark.priority("MVP")
async def test_tc_foc_150_camera_adapters_report_their_maximum():
    """FOC-150: ASCOM ``MaxADU`` and INDI's bits per pixel give the camera's largest value."""
    from galileo.adapters.alpaca import AlpacaCameraAdapter
    from galileo.adapters.indi import IndiCameraAdapter
    alpaca = AlpacaCameraAdapter.__new__(AlpacaCameraAdapter)
    alpaca._get = AsyncMock(return_value=4095)
    assert await alpaca.get_max_adu() == 4095
    indi = IndiCameraAdapter.__new__(IndiCameraAdapter)
    indi._num = lambda prop, element: 12.0 if element == "CCD_BITSPERPIXEL" else None
    assert await indi.get_max_adu() == 4095
    indi._num = lambda prop, element: None
    assert await indi.get_max_adu() is None
