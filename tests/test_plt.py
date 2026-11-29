# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""PLT — Plate Solving (TC-PLT-010 … TC-PLT-060)."""

import asyncio
import datetime as dt

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.fixture
def solver():
    plt_mod = pytest.importorskip("galileo.platesolve")
    return plt_mod.PlateSolver(backend="astap", executable="/usr/bin/astap")


# ---------------------------------------------------------------------------
# TC-PLT-010
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("MVP")
async def test_tc_plt_010_invoke_solver_return_radec_rotation(solver, sample_fits_file):
    """PLT-010: Invoke external plate-solving engine against a frame and return solved RA/Dec and rotation."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver._run_solver = AsyncMock(return_value=plt_mod.SolveResult(
        success=True,
        ra_deg=83.8221,
        dec_deg=-5.3911,
        rotation_deg=0.5,
        scale_arcsec_px=1.22,
    ))

    result = await solver.solve(sample_fits_file)
    assert result.success is True
    assert abs(result.ra_deg - 83.8221) < 0.01
    assert abs(result.dec_deg - (-5.3911)) < 0.01
    assert isinstance(result.rotation_deg, float)


# ---------------------------------------------------------------------------
# TC-PLT-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-020")
@pytest.mark.priority("MVP")
def test_tc_plt_020_supports_local_offline_solver():
    """PLT-020: Support at least one local/offline solver; functional without an internet connection."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    assert plt_mod.PlateSolver.is_offline_capable("astap")
    assert plt_mod.PlateSolver.is_offline_capable("astrometry_local")

    with patch("socket.getaddrinfo", side_effect=OSError("no network")):
        solver = plt_mod.PlateSolver(backend="astap", executable="/usr/bin/astap")
        assert solver is not None


# ---------------------------------------------------------------------------
# TC-PLT-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-030")
@pytest.mark.priority("MVP")
async def test_tc_plt_030_solve_and_sync(solver, mock_indi_mount, sample_fits_file):
    """PLT-030: Solve-and-sync workflow syncs the mount's reported position to the solved coordinates."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver._run_solver = AsyncMock(return_value=plt_mod.SolveResult(
        success=True, ra_deg=83.8221, dec_deg=-5.3911, rotation_deg=0.0, scale_arcsec_px=1.22
    ))

    await solver.solve_and_sync(sample_fits_file, mount=mock_indi_mount)
    mock_indi_mount.sync_to_coordinates.assert_called_with(ra=83.8221, dec=-5.3911)


# ---------------------------------------------------------------------------
# TC-PLT-040
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-040")
@pytest.mark.priority("MVP")
async def test_tc_plt_040_solve_and_center(solver, mock_indi_mount, mock_indi_camera, sample_fits_file):
    """PLT-040: Solve-and-center workflow iteratively slews and re-solves until within configured tolerance."""
    import numpy as np
    plt_mod = pytest.importorskip("galileo.platesolve")

    # First solve: 0.5° off center; second solve: within tolerance
    solve_results = [
        plt_mod.SolveResult(success=True, ra_deg=83.3, dec_deg=-5.9, rotation_deg=0.0, scale_arcsec_px=1.22),
        plt_mod.SolveResult(success=True, ra_deg=83.82, dec_deg=-5.39, rotation_deg=0.0, scale_arcsec_px=1.22),
    ]
    solver._run_solver = AsyncMock(side_effect=solve_results)
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((100, 100), dtype=np.float32))

    await solver.solve_and_center(
        target_ra=83.8221,
        target_dec=-5.3911,
        mount=mock_indi_mount,
        camera=mock_indi_camera,
        tolerance_arcsec=30.0,
    )
    assert mock_indi_mount.slew_to_coordinates.call_count >= 1


# ---------------------------------------------------------------------------
# TC-PLT-050
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("MVP")
async def test_tc_plt_050_report_failure_distinctly(solver, sample_fits_file):
    """PLT-050: Report plate-solve failure distinctly from success; allow invoking workflow to react."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver._run_solver = AsyncMock(return_value=plt_mod.SolveResult(
        success=False, ra_deg=None, dec_deg=None, rotation_deg=None, scale_arcsec_px=None,
        failure_reason="No matching stars found",
    ))

    result = await solver.solve(sample_fits_file)
    assert result.success is False
    assert result.failure_reason


# ---------------------------------------------------------------------------
# TC-PLT-060
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_search_params_per_profile():
    """PLT-060: Configure solver search parameters (FOV hint, search radius, downsample) per equipment profile."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    params = plt_mod.SolverParams(
        fov_hint_deg=1.2,
        search_radius_deg=15.0,
        downsample=2,
    )
    solver = plt_mod.PlateSolver(backend="astap", executable="/usr/bin/astap", params=params)
    assert solver.params.fov_hint_deg == 1.2
    assert solver.params.downsample == 2


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_search_params_persisted_per_pier(tmp_path):
    """PLT-060: solver search parameters and the ASTAP executable path are saved per Pier
    (Options > Solve) and survive being re-read, not just held on an in-memory dataclass."""
    from galileo.library.database import db, init_db
    from galileo.observatory import create_observatory, create_pier, get_solver_settings, save_solver_settings
    from galileo.platesolve import SolverParams

    init_db(tmp_path / "plt060.db")
    try:
        pier = create_pier(create_observatory("Obs PLT-060"), "Pier PLT-060")

        # Unconfigured: falls back to the Solve screen's long-standing defaults (auto-detect,
        # no downsampling) rather than SolverParams' own general-purpose dataclass default.
        executable, params = get_solver_settings(pier)
        assert executable == "" and params.downsample == 0

        save_solver_settings(pier, "/opt/astap/astap", SolverParams(
            fov_hint_deg=2.5, search_radius_deg=10.0, downsample=2))
        executable, params = get_solver_settings(pier)
        assert executable == "/opt/astap/astap"
        assert (params.fov_hint_deg, params.search_radius_deg, params.downsample) == (2.5, 10.0, 2)

        # A Pier with no saved settings at all is unaffected by another Pier's.
        other_pier = create_pier(create_observatory("Obs PLT-060 Other"), "Pier PLT-060 Other")
        executable, params = get_solver_settings(other_pier)
        assert executable == "" and params.fov_hint_deg == 0.0

        assert get_solver_settings(None) == ("", SolverParams(downsample=0))
    finally:
        db.close()


# ---------------------------------------------------------------------------
# ASTAP integration details (PLT-010, PLT-050, PLT-060) — against a stand-in for the ASTAP process
# ---------------------------------------------------------------------------

# What a real ASTAP run wrote to <name>.ini for a successful solve of a north-up, east-left frame.
_ASTAP_OK_INI = """PLTSOLVD=T
CRPIX1= 8.0050000000000000E+002
CRPIX2= 6.0050000000000000E+002
CRVAL1= 1.1400188410380058E+002
CRVAL2=-3.8001301564651165E+001
CDELT1=-3.3335109550123448E-003
CDELT2= 3.3332229942587997E-003
CROTA1= 3.0367572026753159E-003
CROTA2=-5.4528860545771827E-003
CD1_1=-3.3335109503301796E-003
CD1_2=-1.7668078668481821E-007
CD2_1= 3.1722554975628003E-007
CD2_2= 3.3332229791634927E-003
"""


def _fake_astap(monkeypatch, returncode: int = 0, ini: str = "", stderr: bytes = b""):
    """Replace the ASTAP process. Returns the list its command lines are appended to.
    Like the real thing it writes its result to ``<-o value>.ini`` (when *ini* is given)."""
    import asyncio
    from pathlib import Path
    commands: list[list[str]] = []

    class _Proc:
        def __init__(self) -> None:
            self.returncode = returncode

        async def communicate(self):
            return b"", stderr

    async def fake_exec(*cmd, **kwargs):
        commands.append(list(cmd))
        if ini:
            Path(cmd[cmd.index("-o") + 1]).with_suffix(".ini").write_text(ini)
        return _Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    return commands


@pytest.fixture
def astap(tmp_path):
    """A PlateSolver whose executable exists (it is never run) and a frame path for it to solve."""
    import sys
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver = plt_mod.PlateSolver(backend="astap", executable=sys.executable,
                                 params=plt_mod.SolverParams(downsample=1))
    return solver, tmp_path / "frame.fits"


@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("MVP")
async def test_tc_plt_010_reads_the_solution_astap_writes(astap, monkeypatch):
    """PLT-010: Solved RA/Dec, rotation and pixel scale are read from the .ini file ASTAP writes."""
    solver, frame = astap
    _fake_astap(monkeypatch, ini=_ASTAP_OK_INI)
    result = await solver.solve(frame)
    assert result.success is True
    assert result.ra_deg == pytest.approx(114.00188, abs=1e-4)
    assert result.dec_deg == pytest.approx(-38.00130, abs=1e-4)
    assert result.scale_arcsec_px == pytest.approx(12.0006, abs=1e-3)
    assert result.rotation_deg == pytest.approx(0.0, abs=0.01)     # north up, east left is 0°, not 180°


@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("MVP")
async def test_tc_plt_010_scale_and_rotation_survive_a_rotated_frame(astap, monkeypatch):
    """PLT-010: Pixel scale is the size of a pixel however the frame is turned, and rotation is the angle it is turned by."""
    import math
    solver, frame = astap
    scale, angle = 2.0 / 3600.0, math.radians(30.0)               # 2″/px, north 30° from up
    ini = "\n".join([
        "PLTSOLVD=T", "CRVAL1=10.0", "CRVAL2=20.0",
        f"CD1_1={-scale * math.cos(angle)}", f"CD1_2={scale * math.sin(angle)}",
        f"CD2_1={scale * math.sin(angle)}", f"CD2_2={scale * math.cos(angle)}",
    ])
    _fake_astap(monkeypatch, ini=ini)
    result = await solver.solve(frame)
    assert result.scale_arcsec_px == pytest.approx(2.0, abs=1e-6)
    assert result.rotation_deg == pytest.approx(30.0, abs=1e-6)


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("MVP")
async def test_tc_plt_050_failure_reason_comes_from_astap_ini(astap, monkeypatch):
    """PLT-050: A failed solve says why. ASTAP exits non-zero with nothing on stderr; the reason is in its .ini."""
    solver, frame = astap
    _fake_astap(monkeypatch, returncode=2, ini="PLTSOLVD=F\nERROR=Not enough stars.\n")
    result = await solver.solve(frame)
    assert result.success is False
    assert result.failure_reason == "Not enough stars."
    assert result.ra_deg is None


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("MVP")
async def test_tc_plt_050_failure_reason_falls_back_to_the_exit_code(astap, monkeypatch):
    """PLT-050: With no .ini at all, the failure is still explained from ASTAP's exit code."""
    solver, frame = astap
    _fake_astap(monkeypatch, returncode=32)
    result = await solver.solve(frame)
    assert result.success is False
    assert "database" in result.failure_reason.lower()


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("MVP")
async def test_tc_plt_050_a_stale_result_is_not_mistaken_for_this_solve(astap, monkeypatch):
    """PLT-050: An .ini left by an earlier solve of the same frame must not report a solution for a solve that failed."""
    solver, frame = astap
    frame.with_suffix(".ini").write_text(_ASTAP_OK_INI)
    _fake_astap(monkeypatch, returncode=1)                        # this run leaves no .ini of its own
    result = await solver.solve(frame)
    assert result.success is False


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
async def test_tc_plt_060_search_parameters_reach_astap(tmp_path, monkeypatch):
    """PLT-060: The field-of-view hint, downsample and — given where the mount points — the search position and radius reach ASTAP."""
    import sys
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver = plt_mod.PlateSolver(backend="astap", executable=sys.executable,
                                 params=plt_mod.SolverParams(fov_hint_deg=1.2, search_radius_deg=15.0, downsample=2))
    commands = _fake_astap(monkeypatch, ini=_ASTAP_OK_INI)
    await solver.solve(tmp_path / "frame.fits", hint=(114.0, -38.0))
    cmd = commands[-1]
    assert cmd[cmd.index("-fov") + 1] == "1.2"
    assert cmd[cmd.index("-z") + 1] == "2"                        # ASTAP's flag; it silently ignores "-down"
    assert "-down" not in cmd
    assert float(cmd[cmd.index("-ra") + 1]) == pytest.approx(114.0 / 15.0)          # hours
    assert float(cmd[cmd.index("-spd") + 1]) == pytest.approx(52.0)                 # Dec + 90°
    assert cmd[cmd.index("-r") + 1] == "15"

    await solver.solve(tmp_path / "frame.fits")                   # no idea where the mount points: blind search
    assert "-ra" not in commands[-1] and "-r" not in commands[-1]


@pytest.mark.requirement("TC-PLT-020")
@pytest.mark.priority("MVP")
def test_tc_plt_020_finds_astap_where_its_installer_puts_it(monkeypatch):
    """PLT-020: ASTAP is found in its usual install location when it isn't on PATH (the Windows installer never adds it)."""
    import shutil
    plt_mod = pytest.importorskip("galileo.platesolve")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr("galileo.platesolve_solvers._KNOWN_LOCATIONS", {"astap": ["/no/such/astap", __file__]})
    assert plt_mod.PlateSolver._find_executable("astap") == __file__
    monkeypatch.setattr("galileo.platesolve_solvers._KNOWN_LOCATIONS", {"astap": ["/no/such/astap"]})
    assert plt_mod.PlateSolver._find_executable("astap") == ""


# ---------------------------------------------------------------------------
# PLT-070 — solves are announced on the event bus; coordinates
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_a_solve_is_announced_on_the_bus(tmp_path):
    """PLT-070: Every solve publishes a started and a complete event, so a screen can follow solves it didn't start."""
    from galileo.bus import EventBus, SolveCompleteEvent, SolveStartedEvent
    plt_mod = pytest.importorskip("galileo.platesolve")
    bus = EventBus()
    seen: list = []
    bus.subscribe(SolveStartedEvent, lambda e: seen.append(("started", e.fits_path)))
    bus.subscribe(SolveCompleteEvent, lambda e: seen.append(("complete", e.fits_path, e.result)))
    solver = plt_mod.PlateSolver(backend="astap", executable="unused", event_bus=bus)
    ok = plt_mod.SolveResult(success=True, ra_deg=10.0, dec_deg=20.0)
    solver._run_solver = AsyncMock(return_value=ok)

    frame = tmp_path / "a.fits"
    await solver.solve(frame)
    assert seen == [("started", str(frame)), ("complete", str(frame), ok)]

    solver._run_solver = AsyncMock(return_value=plt_mod.SolveResult(success=False, failure_reason="Not enough stars."))
    await solver.solve(frame)
    assert seen[-1][2].success is False and seen[-1][2].failure_reason == "Not enough stars."


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_a_cancelled_solve_still_completes_on_the_bus(tmp_path):
    """PLT-070: A solve that is cancelled is announced as ended, so the screen isn't left showing it as still solving."""
    import asyncio
    from galileo.bus import EventBus, SolveCompleteEvent
    plt_mod = pytest.importorskip("galileo.platesolve")
    bus = EventBus()
    done: list = []
    bus.subscribe(SolveCompleteEvent, lambda e: done.append(e.result))
    solver = plt_mod.PlateSolver(backend="astap", executable="unused", event_bus=bus)

    async def never(*args, **kwargs):
        await asyncio.Event().wait()
    solver._run_solver = never

    task = asyncio.ensure_future(solver.solve(tmp_path / "a.fits"))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(done) == 1 and done[0].success is False and done[0].failure_reason == "Cancelled"


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_offsets_are_on_sky_and_east_north_positive():
    """PLT-070: dRA is an on-sky distance (RA difference × cos Dec); east and north are positive."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    d_ra, d_dec = plt_mod.angular_offset_arcsec(10.01, 60.0, 10.0, 60.0)
    assert d_ra == pytest.approx(0.01 * 0.5 * 3600, rel=1e-3)      # cos 60° = 0.5
    assert d_dec == pytest.approx(0.0, abs=1e-9)
    assert plt_mod.angular_offset_arcsec(10.0, 60.01, 10.0, 60.0)[1] == pytest.approx(36.0)
    d_ra, _ = plt_mod.angular_offset_arcsec(0.005, 0.0, 359.995, 0.0)   # across RA 0°: 0.01° east, not −359.99°
    assert d_ra == pytest.approx(36.0, rel=1e-3)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_mount_frame_conversion_round_trips():
    """PLT-070: A J2000 position is turned into the mount's own frame (JNow, or J2000 if it says so) and back again."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    assert plt_mod.j2000_to_mount_frame(37.95, 89.26, "J2000") == (37.95, 89.26)
    ra, dec = plt_mod.j2000_to_mount_frame(37.95, 89.26, "JNOW")
    assert abs(dec - 89.26) > 0.1                                   # Polaris has precessed a fair way since J2000
    back = plt_mod.mount_frame_to_j2000(ra, dec, "JNOW")
    assert back[0] == pytest.approx(37.95, abs=1e-6) and back[1] == pytest.approx(89.26, abs=1e-6)


# ---------------------------------------------------------------------------
# PLT-070 — the capture-solve-correct workflow, against fake devices
# ---------------------------------------------------------------------------

class _Rig:
    """A camera, a mount and a scripted solver, with every call to the mount recorded in order."""

    def __init__(self, tmp_path, mount_ra_deg=100.0, mount_dec_deg=20.0, system="JNOW"):
        import numpy as np
        self.plt = pytest.importorskip("galileo.platesolve")
        self.calls: list = []
        self.log: list[str] = []
        self.system = system
        self.camera = MagicMock(name="cam")
        self.camera.start_exposure = AsyncMock()
        self.camera.get_image_array = AsyncMock(return_value=np.full((40, 60), 100, dtype=np.uint16))
        self.camera.abort_exposure = AsyncMock()
        self.mount = MagicMock(name="mount")
        self.mount.get_status = AsyncMock(return_value={
            "right_ascension": mount_ra_deg / 15.0, "declination": mount_dec_deg,
            "equatorial_system": system, "slewing": False})
        self.mount.sync_to_coordinates = AsyncMock(side_effect=lambda ra, dec: self.calls.append(("sync", ra, dec)))
        self.mount.slew_to_coordinates = AsyncMock(side_effect=lambda ra, dec: self.calls.append(("slew", ra, dec)))
        self.mount.abort_slew = AsyncMock()
        self.solver = self.plt.PlateSolver(backend="astap", executable="unused")   # each test scripts _run_solver
        self.workflow = self.plt.SolveWorkflow(
            self.solver, camera=self.camera, mount=self.mount, work_dir=tmp_path / "solve", log=self.log.append)

    def ok(self, ra_deg, dec_deg):
        """A successful solve at a J2000 position."""
        return self.plt.SolveResult(success=True, ra_deg=ra_deg, dec_deg=dec_deg, rotation_deg=0.0, scale_arcsec_px=3.0)

    def in_mount_frame(self, ra_deg, dec_deg):
        return self.plt.j2000_to_mount_frame(ra_deg, dec_deg, self.system)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_capture_and_solve_can_leave_the_mount_alone(tmp_path):
    """PLT-070: With the action "Nothing", a frame is captured and solved and the mount is neither synced nor slewed."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    ra, dec = plt.mount_frame_to_j2000(100.0, 20.0, "JNOW")
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(ra + 0.01, dec))
    results = await rig.workflow.capture_and_solve(plt.SolveSettings(exposure_s=2.0, action=plt.SolveAction.NOTHING))
    assert [r.success for r in results] == [True]
    rig.camera.start_exposure.assert_awaited_once()
    assert rig.camera.start_exposure.await_args.kwargs["duration"] == 2.0
    assert rig.calls == []
    assert any("Capturing image" in line for line in rig.log) and any("Solver completed" in line for line in rig.log)
    # the target is where the mount was pointing when the run began, and the solver was told to look there
    assert rig.workflow.target == pytest.approx((ra, dec))
    assert rig.solver._run_solver.await_args.args[1] == pytest.approx((ra, dec))


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_sync_tells_the_mount_where_it_really_points(tmp_path):
    """PLT-070: With the action "Sync", the mount is synced once to the solution, in the mount's own frame."""
    rig = _Rig(tmp_path)
    solution = (30.0, 40.0)
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(*solution))
    await rig.workflow.capture_and_solve(rig.plt.SolveSettings(action=rig.plt.SolveAction.SYNC))
    assert [c[0] for c in rig.calls] == ["sync"]
    assert rig.calls[0][1:] == pytest.approx(rig.in_mount_frame(*solution))


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_slew_to_target_syncs_then_slews_until_on_target(tmp_path):
    """PLT-070: "Slew to Target" syncs to the solution, slews back to the target and solves again, stopping once within the accuracy."""
    plt = pytest.importorskip("galileo.platesolve")
    target = plt.mount_frame_to_j2000(100.0, 20.0, "JNOW")
    off = (target[0] + 0.05, target[1])                            # ~170″ east of the target
    rig = _Rig(tmp_path)
    on_target = (target[0] + 0.001, target[1])                     # ~3″
    rig.solver._run_solver = AsyncMock(side_effect=[rig.ok(*off), rig.ok(*on_target)])
    settings = plt.SolveSettings(action=plt.SolveAction.SLEW_TO_TARGET, accuracy_arcsec=30.0, settle_s=0.0)
    results = await rig.workflow.capture_and_solve(settings)
    assert len(results) == 2
    assert [c[0] for c in rig.calls] == ["sync", "slew"]           # in that order, and only once each
    assert rig.calls[0][1:] == pytest.approx(rig.in_mount_frame(*off))
    assert rig.calls[1][1:] == pytest.approx(rig.in_mount_frame(*target))
    assert rig.camera.start_exposure.await_count == 2
    assert any("On target" in line for line in rig.log)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_slew_to_target_gives_up_after_the_iteration_limit(tmp_path):
    """PLT-070: A target that is never reached ends after max_iterations frames instead of slewing forever."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    target = plt.mount_frame_to_j2000(100.0, 20.0, "JNOW")
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(target[0] + 0.5, target[1]))   # always 0.5° out
    settings = plt.SolveSettings(action=plt.SolveAction.SLEW_TO_TARGET, settle_s=0.0, max_iterations=3)
    results = await rig.workflow.capture_and_solve(settings)
    assert len(results) == 3
    assert [c[0] for c in rig.calls] == ["sync", "slew", "sync", "slew"]   # none after the last frame
    assert any("giving up" in line for line in rig.log)


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("MVP")
async def test_tc_plt_050_a_failed_solve_does_not_move_the_mount(tmp_path):
    """PLT-050: If the frame can't be solved, the mount is not synced or slewed and the log says why."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.solver._run_solver = AsyncMock(return_value=plt.SolveResult(success=False, failure_reason="Not enough stars."))
    results = await rig.workflow.capture_and_solve(plt.SolveSettings(action=plt.SolveAction.SLEW_TO_TARGET))
    assert [r.success for r in results] == [False]
    assert rig.calls == []
    assert any("Solver failed" in line and "Not enough stars." in line for line in rig.log)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_mount_actions_need_a_mount(tmp_path):
    """PLT-070: With no mount connected the frame is still solved, and the log says the action was skipped."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(30.0, 40.0))
    rig.workflow.mount = None
    results = await rig.workflow.capture_and_solve(plt.SolveSettings(action=plt.SolveAction.SYNC))
    assert [r.success for r in results] == [True]
    assert any("No mount" in line for line in rig.log)
    assert rig.solver._run_solver.await_args.args[1] is None       # nothing to hint the search with


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_slew_to_target_needs_a_readable_mount_position(tmp_path):
    """PLT-070: If the mount's position can't be read there is no target to slew back to; the frame is solved, the mount is
    left alone, and the log says why (rather than failing partway with an unrelated error)."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.mount.get_status = AsyncMock(return_value={"right_ascension": None, "declination": None})
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(30.0, 40.0))
    results = await rig.workflow.capture_and_solve(plt.SolveSettings(action=plt.SolveAction.SLEW_TO_TARGET))
    assert [r.success for r in results] == [True]
    assert rig.calls == []
    assert any("no target" in line for line in rig.log)
    assert not any(line.startswith("Failed") for line in rig.log)
    assert rig.solver._run_solver.await_args.args[1] is None              # nothing to hint the search with either


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_no_camera_is_reported_not_raised(tmp_path):
    """PLT-070: Capture & Solve with no camera logs it and ends cleanly."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.workflow.camera = None
    assert await rig.workflow.capture_and_solve(plt.SolveSettings()) == []
    assert any("No camera" in line for line in rig.log)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_a_parked_mount_ends_the_run_with_its_own_message(tmp_path):
    """PLT-070: A mount that refuses to slew (parked) stops the run; the reason reaches the log rather than a traceback."""
    from galileo.exceptions import MountParkedError
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    target = plt.mount_frame_to_j2000(100.0, 20.0, "JNOW")
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(target[0] + 0.5, target[1]))
    rig.mount.slew_to_coordinates = AsyncMock(side_effect=MountParkedError("The mount is parked, so slew_to_coordinates was not sent — unpark it first."))
    await rig.workflow.capture_and_solve(plt.SolveSettings(action=plt.SolveAction.SLEW_TO_TARGET, settle_s=0.0))
    assert any("parked" in line for line in rig.log)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_stop_cancels_the_run_and_aborts_the_hardware(tmp_path):
    """PLT-070: stop() — callable from another thread — ends a run mid-exposure, aborting the exposure and any slew."""
    import asyncio
    import threading
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    started = asyncio.Event()

    async def long_exposure(**kwargs):
        started.set()
        await asyncio.Event().wait()
    rig.camera.start_exposure = long_exposure

    run = asyncio.ensure_future(rig.workflow.capture_and_solve(plt.SolveSettings(exposure_s=600.0)))
    await asyncio.wait_for(started.wait(), 2)
    threading.Thread(target=rig.workflow.stop).start()
    results = await asyncio.wait_for(run, 5)
    assert results == [] and rig.workflow.stopped is True
    rig.camera.abort_exposure.assert_awaited_once()
    rig.mount.abort_slew.assert_awaited_once()
    assert "Stopped." in rig.log


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_load_and_slew_solves_a_copy_and_slews_to_the_solution(tmp_path, sample_fits_file):
    """PLT-070: Load & Slew solves a copy of the file (ASTAP rewrites what it is given) and slews the mount to the solution."""
    rig = _Rig(tmp_path)
    solved_paths: list = []

    async def run_solver(path, hint=None):
        solved_paths.append(path)
        return rig.ok(30.0, 40.0)
    rig.solver._run_solver = run_solver
    results = await rig.workflow.solve_file(sample_fits_file, slew=True)
    assert [r.success for r in results] == [True]
    assert solved_paths[0] != sample_fits_file and solved_paths[0].exists()
    assert [c[0] for c in rig.calls] == ["slew"]
    assert rig.calls[0][1:] == pytest.approx(rig.in_mount_frame(30.0, 40.0))
    assert rig.workflow.slewed_to[:2] == (30.0, 40.0)    # what the page makes the Pier's current object


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_load_and_slew_names_the_destination_from_the_object_card(tmp_path, sample_fits_file):
    """PLT-070: Load & Slew reports where it ended up, named from the file's OBJECT card."""
    from astropy.io import fits
    with fits.open(sample_fits_file, mode="update") as hdul:
        hdul[0].header["OBJECT"] = "M13"
    rig = _Rig(tmp_path)
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(250.4, 36.46))
    await rig.workflow.solve_file(sample_fits_file, slew=True)
    assert rig.workflow.slewed_to == (250.4, 36.46, "M13")


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_only_the_newest_frames_are_kept(tmp_path):
    """PLT-070: The frames kept for the screen to show are pruned so a night of solving doesn't fill the disk."""
    plt = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(30.0, 40.0))
    rig.workflow._KEEP_FILES = 3
    for _ in range(6):
        await rig.workflow.capture_and_solve(plt.SolveSettings())
        await asyncio.sleep(0.02)                                         # distinct modification times
    assert len(list((tmp_path / "solve").glob("solve_*.fits"))) == 3


@pytest.mark.integration
@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("MVP")
async def test_tc_plt_010_real_astap_solves_a_synthetic_star_field(tmp_path):
    """PLT-010: The real ASTAP, run through PlateSolver, solves a rendered star field to the right place, and reports a failed
    solve of noise with a reason. Needs ASTAP with a star database and the cached Bright Star Catalogue."""
    import numpy as np
    plt_mod = pytest.importorskip("galileo.platesolve")
    fits = pytest.importorskip("astropy.io.fits")
    solver = plt_mod.PlateSolver(backend="astap", params=plt_mod.SolverParams(fov_hint_deg=4.0, downsample=1))
    if not solver.executable:
        pytest.skip("ASTAP is not installed")
    # The Star Atlas cache the app keeps (the test session points the loader at an offline list, so read the file itself).
    import json
    from galileo.platform import get_cache_dir
    from galileo.planning import star_atlas
    cache = get_cache_dir() / star_atlas._CATALOG_FILENAME
    if not cache.exists():
        pytest.skip("the Bright Star Catalogue is not cached (open the Star Atlas once with a network connection)")
    raw = json.loads(cache.read_text("utf-8"))
    cat_ra, cat_dec, cat_mag = np.array(raw["ra"]), np.array(raw["dec"]), np.array(raw["mag"])

    # Render the catalogue's stars around a known place (a 5.3° × 4° field, 12″/px).
    width, height, scale, ra0, dec0 = 1600, 1200, 12.0, 114.0, -38.0
    d_ra, dec, d0 = np.radians(cat_ra - ra0), np.radians(cat_dec), np.radians(dec0)
    q = np.sin(d0) * np.sin(dec) + np.cos(d0) * np.cos(dec) * np.cos(d_ra)
    xi = np.cos(dec) * np.sin(d_ra) / q
    eta = (np.cos(d0) * np.sin(dec) - np.sin(d0) * np.cos(dec) * np.cos(d_ra)) / q
    px = width / 2 - np.degrees(xi) * 3600 / scale
    py = height / 2 + np.degrees(eta) * 3600 / scale
    inside = (q > 0) & (px > 8) & (px < width - 8) & (py > 8) & (py < height - 8)
    image = np.random.default_rng(7).normal(500, 15, (height, width))
    yy, xx = np.mgrid[0:height, 0:width]
    for x, y, mag in zip(px[inside], py[inside], cat_mag[inside], strict=True):
        window = (slice(max(int(y) - 7, 0), int(y) + 8), slice(max(int(x) - 7, 0), int(x) + 8))
        image[window] += 40000 * 10 ** (-0.4 * (mag - 1.0)) * np.exp(-((xx[window] - x) ** 2 + (yy[window] - y) ** 2) / (2 * 1.8 ** 2))
    if inside.sum() < 20:
        pytest.skip("too few catalogue stars in the test field to solve reliably")
    field = tmp_path / "field.fits"
    fits.PrimaryHDU(np.clip(image, 0, 65535).astype(np.float32)).writeto(field)

    result = await solver.solve(field, hint=(ra0, dec0))
    assert result.success, result.failure_reason
    assert result.ra_deg == pytest.approx(ra0, abs=0.02) and result.dec_deg == pytest.approx(dec0, abs=0.02)
    assert result.scale_arcsec_px == pytest.approx(scale, rel=0.01)

    noise = tmp_path / "noise.fits"
    fits.PrimaryHDU(np.random.default_rng(1).normal(1000, 30, (600, 800)).astype(np.float32)).writeto(noise)
    result = await solver.solve(noise, hint=(ra0, dec0))
    assert result.success is False and result.failure_reason


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_captured_frames_tell_the_solver_the_image_scale(tmp_path):
    """PLT-070: a frame captured for solving carries the pixel size, focal length and Bayer pattern, so the solver can work out the image scale itself instead of searching for it."""
    from astropy.io import fits
    plt_mod = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.workflow.frame_metadata = {
        "focal_length_mm": 1000.0, "pixel_size_x_um": 3.76, "pixel_size_y_um": 3.76,
        "bayer_pattern": "RGGB", "telescope": "Newt 200", "instrument": "ASI2600MC",
    }
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(10.0, 41.0))

    await rig.workflow.capture_and_solve(plt_mod.SolveSettings(action=plt_mod.SolveAction.NOTHING))

    frame = next((tmp_path / "solve").glob("solve_*.fits"))
    hdr = fits.getheader(frame)
    assert hdr["FOCALLEN"] == 1000.0 and hdr["XPIXSZ"] == 3.76 and hdr["YPIXSZ"] == 3.76
    assert hdr["BAYERPAT"] == "RGGB", "a one-shot-colour sensor's mosaic layout"
    assert hdr["TELESCOP"] == "Newt 200" and hdr["INSTRUME"] == "ASI2600MC"


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_a_frame_with_nothing_configured_is_still_written(tmp_path):
    """PLT-070: with no optics or camera configured the frame is still written, just without the scale keywords — solving is then the solver's own search."""
    from astropy.io import fits
    plt_mod = pytest.importorskip("galileo.platesolve")
    rig = _Rig(tmp_path)
    rig.solver._run_solver = AsyncMock(return_value=rig.ok(10.0, 41.0))

    await rig.workflow.capture_and_solve(plt_mod.SolveSettings(action=plt_mod.SolveAction.NOTHING))

    frame = next((tmp_path / "solve").glob("solve_*.fits"))
    hdr = fits.getheader(frame)
    assert "FOCALLEN" not in hdr and "BAYERPAT" not in hdr
    assert fits.getdata(frame).shape == (40, 60), "the pixels are what matter and they are there"


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_frames_are_written_in_a_format_the_solver_can_read(tmp_path):
    """PLT-070: whatever the camera hands back, the frame written for the solver is a single plane at a bit depth solvers accept — a 64-bit or multi-plane FITS is rejected as a broken file."""
    import json
    import numpy as np
    from astropy.io import fits
    plt_mod = pytest.importorskip("galileo.platesolve")

    # Alpaca builds its image from JSON numbers, which numpy makes 64-bit integers.
    alpaca = np.asarray(json.loads(json.dumps([[100, 200], [300, 400]]))).swapaxes(0, 1)
    assert alpaca.dtype == np.int64, "the case this guards against"
    colour = np.asarray(json.loads(json.dumps([[[1, 2, 3], [4, 5, 6]], [[7, 8, 9], [10, 11, 12]]])))

    for name, data in (("alpaca_mono", alpaca), ("alpaca_colour", colour),
                       ("indi", np.zeros((4, 4), dtype=np.uint16)),
                       ("float", np.zeros((4, 4))),
                       ("planes_first", np.zeros((3, 4, 5), dtype=np.uint16))):
        path = tmp_path / f"{name}.fits"
        plt_mod._write_frame(data, path)
        hdr = fits.getheader(path)
        assert hdr["NAXIS"] == 2, f"{name}: one plane, not a cube"
        assert hdr["BITPIX"] in (16, -32), f"{name}: BITPIX {hdr['BITPIX']} is not one solvers read"


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_solve_frame_puts_bzero_bscale_ahead_of_the_header_not_after_it(tmp_path):
    """PLT-070: for a 16-bit-unsigned solve frame, BSCALE/BZERO must land right after NAXIS2, ahead of the
    instrument keywords — ASTAP refused a real captured frame with "Error reading the image file" when they
    landed at the end instead, even though astropy (and Tenmon) read the exact same bytes without complaint."""
    import numpy as np
    from astropy.io import fits
    plt_mod = pytest.importorskip("galileo.platesolve")

    # The real reported case: an Alpaca-sourced 1920x1080 frame with typical solve metadata.
    data = np.random.default_rng(0).integers(0, 60000, size=(1920, 1080), dtype=np.int64)
    path = tmp_path / "solve_frame.fits"
    plt_mod._write_frame(data, path, metadata={
        "telescope": "Newt 200", "instrument": "ZWO ASI294MC Pro",
        "focal_length_mm": 1000.0, "pixel_size_x_um": 4.63, "aperture_mm": 200.0,
    })

    header = fits.getheader(path)
    keys = list(header.keys())
    assert "BZERO" in keys and "BSCALE" in keys
    first_custom = min(keys.index(k) for k in ("TELESCOP", "INSTRUME", "FOCALLEN"))
    assert keys.index("BZERO") < first_custom and keys.index("BSCALE") < first_custom
    assert keys.index("BZERO") - keys.index("NAXIS2") <= 3, "nothing but structural cards between them"

    # And the data is unharmed by any of this.
    data16 = np.clip(data, 0, 65535).astype(np.uint16)
    assert np.array_equal(fits.getdata(path), data16)


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_preparing_a_frame_keeps_its_pixels():
    """PLT-070: converting a frame for the solver preserves the image — the stars have to survive it."""
    import numpy as np
    plt_mod = pytest.importorskip("galileo.platesolve")

    mono = np.array([[10, 20], [30, 40]], dtype=np.int64)
    assert np.array_equal(plt_mod.frame_for_solver(mono), mono)

    # Colour planes are averaged, which is what a solver wants: one luminance image.
    colour = np.zeros((2, 2, 3), dtype=np.int64)
    colour[..., 0], colour[..., 1], colour[..., 2] = 30, 60, 90
    assert np.allclose(plt_mod.frame_for_solver(colour), 60.0)

    # Data too big for 16 bits keeps its values rather than wrapping round.
    wide = np.array([[0, 200000]], dtype=np.int64)
    prepared = plt_mod.frame_for_solver(wide)
    assert prepared.dtype == np.int32 and prepared.max() == 200000


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_a_file_loaded_from_disk_is_rewritten_into_a_readable_form(tmp_path):
    """PLT-070: Load & Slew accepts the FITS files that exist in the wild — tile-compressed, three-plane colour, 64-bit — by rewriting them, not copying them."""
    import numpy as np
    from astropy.io import fits
    plt_mod = pytest.importorskip("galileo.platesolve")
    data = (np.random.default_rng(0).random((60, 80)) * 1000).astype(np.uint16)

    compressed = tmp_path / "compressed.fits"
    fits.HDUList([fits.PrimaryHDU(), fits.CompImageHDU(data, compression_type="RICE_1")]).writeto(compressed)
    colour = tmp_path / "colour.fits"
    fits.PrimaryHDU(np.stack([data] * 3)).writeto(colour)
    wide = tmp_path / "int64.fits"
    header = fits.Header()
    header["FOCALLEN"], header["XPIXSZ"] = 1000.0, 3.76
    fits.PrimaryHDU(data.astype(np.int64), header=header).writeto(wide)

    for source in (compressed, colour, wide):
        out = tmp_path / f"{source.stem}_solver.fits"
        plt_mod._normalise_fits(source, out)
        result = fits.getheader(out)
        assert result["NAXIS"] == 2, f"{source.name}: one plane"
        assert result["BITPIX"] in (16, -32), f"{source.name}: BITPIX {result['BITPIX']}"

    # What the solver could use from the original header is kept.
    kept = fits.getheader(tmp_path / "int64_solver.fits")
    assert kept["FOCALLEN"] == 1000.0 and kept["XPIXSZ"] == 3.76

    with pytest.raises(ValueError):
        plt_mod._normalise_fits(_headers_only(tmp_path), tmp_path / "nope.fits")


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
def test_tc_plt_070_a_rewritten_file_also_puts_bzero_bscale_ahead_of_the_kept_header(tmp_path):
    """PLT-070: Load & Slew's rewrite has the same ordering requirement as a freshly captured solve frame — the
    kept source-header cards (WCS, focal length, …) must not push BSCALE/BZERO past NAXIS2."""
    import numpy as np
    from astropy.io import fits
    plt_mod = pytest.importorskip("galileo.platesolve")

    data = (np.random.default_rng(0).random((60, 80)) * 60000).astype(np.uint16)
    source = tmp_path / "loaded.fits"
    header = fits.Header()
    header["TELESCOP"], header["FOCALLEN"], header["CRVAL1"] = "Newt 200", 1000.0, 10.5
    fits.PrimaryHDU(data.astype(np.int64), header=header).writeto(source)

    out = tmp_path / "rewritten.fits"
    plt_mod._normalise_fits(source, out)

    keys = list(fits.getheader(out).keys())
    assert "BZERO" in keys and "BSCALE" in keys
    first_kept = min(keys.index(k) for k in ("TELESCOP", "FOCALLEN", "CRVAL1"))
    assert keys.index("BZERO") < first_kept and keys.index("BSCALE") < first_kept


def _headers_only(tmp_path):
    from astropy.io import fits
    path = tmp_path / "no_image.fits"
    fits.PrimaryHDU().writeto(path, overwrite=True)
    return path


@pytest.mark.requirement("TC-PLT-070")
@pytest.mark.priority("MVP")
async def test_tc_plt_070_a_solver_rejecting_the_file_says_what_it_was_given(tmp_path, sample_fits_file):
    """PLT-070: "Error reading the image file" on its own says nothing, so the frame's actual shape and bit depth are reported with it."""
    from unittest.mock import AsyncMock, MagicMock
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver = plt_mod.PlateSolver(backend="astap", executable=str(sample_fits_file))

    process = MagicMock()
    process.communicate = AsyncMock(return_value=(b"", b""))
    process.returncode = 16          # ASTAP: could not read the image file

    async def fake_exec(*args, **kwargs):
        return process

    import asyncio as _asyncio
    original = _asyncio.create_subprocess_exec
    _asyncio.create_subprocess_exec = fake_exec
    try:
        result = await solver.solve(sample_fits_file)
    finally:
        _asyncio.create_subprocess_exec = original

    assert result.success is False
    assert "Error reading the image file" in result.failure_reason
    assert "100x100" in result.failure_reason and "BITPIX" in result.failure_reason


# ---------------------------------------------------------------------------
# PLT-080 — polar alignment from plate solves
# ---------------------------------------------------------------------------

LATITUDE, LONGITUDE = 51.0, -114.0


def _axis_off_pole(alt_error_deg, az_error_deg, latitude=LATITUDE):
    """The horizon-frame unit vector of an axis *alt_error_deg* above the pole's altitude and
    *az_error_deg* east of north."""
    from galileo.polaralign import altaz_vector
    return altaz_vector(abs(latitude) + alt_error_deg, az_error_deg)


def _swing(axis, separation_deg, step_deg, count):
    """Where a camera *separation_deg* from *axis* points as the mount turns *step_deg* about it, *count* times."""
    import numpy as np

    from galileo.polaralign import _rotate_about
    perpendicular = np.cross(axis, [0.0, 0.0, 1.0])
    perpendicular /= np.linalg.norm(perpendicular)
    start = _rotate_about(axis, perpendicular, separation_deg)
    return [_rotate_about(start, axis, step_deg * i) for i in range(count)]


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("separation", [5.0, 35.0, 70.0])
def test_tc_plt_080_three_solves_recover_the_axis_and_its_altitude_azimuth_error(separation):
    """PLT-080: The mount's RA axis is found from three solves at different RA positions, wherever the camera
    points, and its error against the pole is split into altitude (positive = too high) and azimuth (positive = east)."""
    import numpy as np

    from galileo.polaralign import fit_rotation_axis, polar_error
    truth = _axis_off_pole(0.2, 0.3)                            # 12′ too high and 0.3° east
    axis = fit_rotation_axis(_swing(truth, separation, 30.0, 3), LATITUDE)
    assert np.degrees(np.arccos(np.clip(axis @ truth, -1, 1))) * 3600 < 1.0          # to the arcsecond

    error = polar_error(axis, LATITUDE)
    cos_lat = np.cos(np.radians(LATITUDE))
    assert error.altitude_arcsec == pytest.approx(0.2 * 3600, abs=2)
    assert error.azimuth_arcsec == pytest.approx(0.3 * cos_lat * 3600, abs=2)          # along the sky
    assert error.azimuth_rotation_arcsec == pytest.approx(0.3 * 3600, abs=2)           # as the mount turns
    assert error.total_arcsec == pytest.approx(np.hypot(0.2, 0.3 * cos_lat) * 3600, abs=2)
    assert "Lower the polar axis by 12′00″" in error.altitude_advice()
    assert "Move the polar axis west by" in error.azimuth_advice() and "in azimuth" in error.azimuth_advice()

    low_west = polar_error(fit_rotation_axis(_swing(_axis_off_pole(-0.1, -0.2), separation, 30.0, 3), LATITUDE), LATITUDE)
    assert "Raise" in low_west.altitude_advice() and "Move the polar axis east" in low_west.azimuth_advice()


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_southern_hemisphere_aligns_to_the_south_pole():
    """PLT-080: South of the equator the target is the south celestial pole, and east is still east."""
    import numpy as np

    from galileo.polaralign import altaz_vector, fit_rotation_axis, polar_error
    lat = -33.0
    # Az 180 is due south; the axis is 0.1° high and 0.2° east of it, i.e. at azimuth 180 - 0.2/cos(alt).
    truth = altaz_vector(33.1, 180.0 - 0.2 / np.cos(np.radians(33.0)))
    axis = fit_rotation_axis(_swing(truth, 35.0, 30.0, 3), lat)
    error = polar_error(axis, lat)
    assert axis @ truth > 0.99999
    assert error.altitude_arcsec == pytest.approx(0.1 * 3600, abs=3)
    assert error.azimuth_arcsec == pytest.approx(0.2 * 3600, abs=3)           # east of the pole, as built
    assert "west" in error.azimuth_advice()                                    # so it has to go west


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_positions_too_close_together_are_refused():
    """PLT-080: Solves that cannot fix a circle (all but on top of each other) raise PolarAlignError rather than a wild answer."""
    from galileo.polaralign import PolarAlignError, altaz_vector, fit_rotation_axis
    close = [altaz_vector(50.0, 10.0 + 0.01 * i) for i in range(3)]
    with pytest.raises(PolarAlignError, match="too close"):
        fit_rotation_axis(close, LATITUDE)
    with pytest.raises(PolarAlignError, match="at least 3"):
        fit_rotation_axis(close[:2], LATITUDE)


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_angles_read_naturally():
    """PLT-080: Errors are shown as ″, ′″ or °′″, whichever fits."""
    from galileo.polaralign import format_angle
    assert [format_angle(x) for x in (0, 45, -45, 192, 3725)] == ["0″", "45″", "45″", "3′12″", "1°02′05″"]


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_knob_turns_are_recovered_for_a_field_anywhere():
    """PLT-080: The altitude-then-azimuth turns that carried one position to another are found exactly, however far
    from the pole the camera points — so the live figure needs no near-pole caveat."""
    import numpy as np

    from galileo.polaralign import _rotate_y, _rotate_z, altaz_vector, knob_adjustment
    for alt, az in ((80.0, 10.0), (51.0, 0.0), (30.0, 120.0), (15.0, 250.0)):
        start = altaz_vector(alt, az)
        goal = _rotate_z(_rotate_y(start, -0.25), 0.4)
        turns = knob_adjustment(start, goal)
        assert turns is not None
        assert np.allclose(_rotate_z(_rotate_y(start, turns[0]), turns[1]), goal, atol=1e-9)
        assert abs(turns[0]) < 1.0 and abs(turns[1]) < 1.0


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("latitude", [51.0, -33.0])
def test_tc_plt_080_tracking_turns_the_field_about_the_axis_at_the_sidereal_rate(latitude):
    """PLT-080: A star fixed in the sky turns about the pole at the sidereal rate in the Earth-fixed frame, in the
    direction tracking_angle gives — in either hemisphere."""
    import datetime as dt

    import numpy as np

    from galileo.polaralign import _rotate_about, horizon_vector, pole_vector, tracking_angle
    t0 = dt.datetime(2026, 10, 7, 4, 0, tzinfo=dt.UTC)
    before = horizon_vector(100.0, 20.0, t0, latitude, LONGITUDE, refract=False)
    after = horizon_vector(100.0, 20.0, t0 + dt.timedelta(seconds=600), latitude, LONGITUDE, refract=False)
    predicted = _rotate_about(before, pole_vector(latitude), tracking_angle(600.0, latitude))
    assert np.degrees(np.arccos(np.clip(predicted @ after, -1, 1))) * 3600 < 1.0


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_adjusting_the_knobs_moves_the_axis_with_the_field():
    """PLT-080: After the user turns the knobs, with the mount tracking meanwhile, the axis estimate follows from where
    the field now is — exactly, for a camera well away from the pole."""
    import numpy as np

    from galileo.polaralign import (
        _rotate_about,
        _rotate_y,
        _rotate_z,
        axis_after_adjustment,
        fit_rotation_axis,
        polar_error,
        tracking_angle,
    )
    truth = _axis_off_pole(0.2, 0.3)
    anchor = _swing(truth, 35.0, 30.0, 3)[2]
    axis = fit_rotation_axis(_swing(truth, 35.0, 30.0, 3), LATITUDE)

    seconds = 180.0
    tracked = _rotate_about(anchor, axis, tracking_angle(seconds, LATITUDE))
    assert np.allclose(axis_after_adjustment(axis, anchor, tracked, seconds, LATITUDE), axis, atol=1e-9)   # nothing touched

    # The user lowers the axis 0.15° and swings it 0.1° west; the camera goes with the mount.
    moved_axis = _rotate_z(_rotate_y(truth, 0.15), -0.1)
    moved_camera = _rotate_z(_rotate_y(tracked, 0.15), -0.1)
    after = axis_after_adjustment(axis, anchor, moved_camera, seconds, LATITUDE)
    assert after is not None
    assert np.degrees(np.arccos(np.clip(after @ moved_axis, -1, 1))) * 3600 < 1.0
    assert polar_error(after, LATITUDE).total_arcsec < polar_error(axis, LATITUDE).total_arcsec


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_refraction_raises_altitudes_by_about_a_minute_at_45_degrees():
    """PLT-080: Solved altitudes are raised by refraction (about 1′ at 45°, growing towards the horizon, negligible overhead)."""
    from galileo.polaralign import refracted_altitude
    assert (refracted_altitude(45.0) - 45.0) * 60 == pytest.approx(1.0, abs=0.05)
    assert (refracted_altitude(10.0) - 10.0) * 60 > 4.5
    assert (refracted_altitude(89.0) - 89.0) * 60 < 0.05


def _lst_now():
    import datetime as dt

    from galileo.planning.star_atlas import julian_date, local_sidereal_deg
    return local_sidereal_deg(julian_date(dt.datetime.now(dt.UTC)), LONGITUDE)


def _sky_solutions(vectors):
    """Plate-solver results (J2000) for cameras at the given horizon-frame positions, now."""
    from galileo.planning.star_atlas import horizontal_to_equatorial
    from galileo.platesolve import SolveResult, mount_frame_to_j2000
    from galileo.polaralign import vector_altaz
    lst = _lst_now()
    results = []
    for v in vectors:
        alt, az = vector_altaz(v)
        ra, dec = horizontal_to_equatorial(alt, az, lst, LATITUDE)
        ra, dec = mount_frame_to_j2000(ra, dec, None)
        results.append(SolveResult(success=True, ra_deg=ra, dec_deg=dec, rotation_deg=0.0, scale_arcsec_px=3.0))
    return results


def _zenith_solution(off_deg=0.0):
    """The solve of a frame taken at the zenith (or *off_deg* of Dec away from it, for a mount that was out)."""
    from galileo.platesolve import SolveResult, mount_frame_to_j2000
    ra, dec = mount_frame_to_j2000(_lst_now(), LATITUDE + off_deg, None)
    return [SolveResult(success=True, ra_deg=ra, dec_deg=dec, rotation_deg=0.0, scale_arcsec_px=3.0)]


def _polar_rig(tmp_path, results, on_progress, hour_angle_deg=-90.0, dec=70.0):
    """A PolarAlignWorkflow on a fake camera and mount (pointing at *hour_angle_deg*, dec 70), with a solver
    that returns *results* in turn."""
    import numpy as np

    from galileo.platesolve import PlateSolver
    from galileo.polaralign import PolarAlignWorkflow
    camera = MagicMock()
    camera.start_exposure = AsyncMock()
    camera.get_image_array = AsyncMock(return_value=np.full((40, 50), 500, dtype="uint16"))
    camera.abort_exposure = AsyncMock()
    mount = MagicMock()
    start_ra = (_lst_now() - hour_angle_deg) % 360.0
    mount.get_status = AsyncMock(return_value={"right_ascension": start_ra / 15.0, "declination": dec,
                                               "equatorial_system": "JNOW", "slewing": False})
    slews: list = []
    mount.slew_to_coordinates = AsyncMock(side_effect=lambda ra, dec: slews.append((ra, dec)))
    initial = mount.get_status.return_value if hasattr(mount.get_status, "return_value") else None

    async def where_it_is():             # the fake mount ends up where it was last sent
        if not slews:
            return dict(initial)
        return {**initial, "right_ascension": slews[-1][0] / 15.0, "declination": slews[-1][1]}
    mount.get_status = AsyncMock(side_effect=where_it_is)
    mount.abort_slew = AsyncMock()
    solver = PlateSolver(backend="astap", executable="unused")
    solver._run_solver = AsyncMock(side_effect=results)
    workflow = PolarAlignWorkflow(solver, camera=camera, mount=mount, latitude=LATITUDE, longitude=LONGITUDE,
                                  work_dir=tmp_path, on_progress=on_progress)
    return workflow, slews, start_ra


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_workflow_rotates_measures_then_follows_the_adjustment(tmp_path):
    """PLT-080: The workflow solves, turns the mount in RA between solves, reports the measured error, and then keeps
    reporting as the field moves, until stopped."""
    from galileo.polaralign import PolarAlignSettings
    vectors = _swing(_axis_off_pole(0.2, 0.3), 35.0, 30.0, 3)
    results = _zenith_solution() + _sky_solutions(vectors) + _sky_solutions(vectors[2:])      # then a solve with nothing touched
    seen: list = []

    def on_progress(progress):
        seen.append(progress)
        if sum(p.error is not None for p in seen) >= 2:
            workflow.stop()

    workflow, slews, _start_ra = _polar_rig(tmp_path, results, on_progress)
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, step_deg=30.0, direction="west",
                                            refraction=False, slew_from_zenith=True))

    assert slews[0][1] == pytest.approx(LATITUDE, abs=0.01)                      # the zenith first, wherever it began
    assert [round((slews[0][0] - ra) % 360.0) for ra, _ in slews] == [0, 30, 60]       # measured there, then turned west by 30° twice
    assert all(dec == pytest.approx(LATITUDE, abs=0.01) for _, dec in slews)            # never off the zenith's declination
    measured = [p.error for p in seen if p.error is not None]
    assert len(measured) >= 2 and workflow.stopped
    assert measured[0].altitude_arcsec == pytest.approx(0.2 * 3600, abs=60)
    assert measured[1].total_arcsec == pytest.approx(measured[0].total_arcsec, abs=15)
    assert [p.step for p in seen if p.phase == "measuring" and "taking a frame and solving it" in p.message] == [1, 2, 3]


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("hour_angle_deg, dec", [(-10.0, 20.0), (60.0, -30.0), (0.0, 89.9)])
async def test_tc_plt_080_workflow_starts_from_the_zenith_wherever_the_scope_is(tmp_path, hour_angle_deg, dec):
    """PLT-080: The scope need not be pre-positioned: from any position (near the meridian, below the equator, at
    the pole) the mount first slews to the zenith, measures there, and then turns in RA for the other frames."""
    from galileo.planning.star_atlas import julian_date, local_sidereal_deg
    from galileo.polaralign import PolarAlignSettings
    vectors = _swing(_axis_off_pole(0.2, 0.3), 35.0, 30.0, 3)
    results = _zenith_solution() + _sky_solutions(vectors) + _sky_solutions(vectors[2:])
    seen: list = []

    def on_progress(progress):
        seen.append(progress)
        if sum(p.error is not None for p in seen) >= 2:
            workflow.stop()

    workflow, slews, _ = _polar_rig(tmp_path, results, on_progress, hour_angle_deg=hour_angle_deg, dec=dec)
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, step_deg=30.0, direction="west",
                                            refraction=False, slew_from_zenith=True))
    assert len(slews) == 3
    assert slews[0][1] == pytest.approx(LATITUDE, abs=0.01)                      # zenith: Dec = latitude, on the meridian
    lst = local_sidereal_deg(julian_date(dt.datetime.now(dt.UTC)), LONGITUDE)
    assert slews[0][0] == pytest.approx(lst, abs=0.5)
    assert all(d == pytest.approx(LATITUDE, abs=0.01) for _, d in slews)             # no move to a higher declination
    assert [round((slews[0][0] - ra) % 360.0) for ra, _ in slews] == [0, 30, 60]     # measured there, then two RA turns
    hour_angles = [((lst - ra + 180.0) % 360.0) - 180.0 for ra, _ in slews[1:]]
    assert all(h < 0 for h in hour_angles) or all(h > 0 for h in hour_angles)        # the swing never crosses the meridian
    assert any("zenith" in p.message for p in seen)
    assert workflow.error is not None


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_unsynced_mount_is_synced_to_the_zenith_solve_and_sent_there_again(tmp_path):
    """PLT-080: A mount that is not really at the zenith when it says it is (never synced) is synced to the solution
    and slewed to the zenith again before the measuring starts."""
    from galileo.polaralign import PolarAlignSettings
    vectors = _swing(_axis_off_pole(0.2, 0.3), 35.0, 30.0, 3)
    results = (_zenith_solution(off_deg=-12.0) + _zenith_solution() + _sky_solutions(vectors)
               + _sky_solutions(vectors[2:]))
    seen: list = []

    def on_progress(progress):
        seen.append(progress)
        if sum(p.error is not None for p in seen) >= 2:
            workflow.stop()

    workflow, slews, _ = _polar_rig(tmp_path, results, on_progress, hour_angle_deg=40.0, dec=-20.0)
    workflow.mount.sync_to_coordinates = AsyncMock()
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, step_deg=30.0, direction="west",
                                            refraction=False, slew_from_zenith=True))
    assert workflow.mount.sync_to_coordinates.await_count == 1
    synced_dec = workflow.mount.sync_to_coordinates.await_args.args[1]
    assert synced_dec == pytest.approx(LATITUDE - 12.0, abs=0.05)
    assert len(slews) == 4 and slews[0][1] == pytest.approx(LATITUDE, abs=0.01) == pytest.approx(slews[1][1], abs=0.01)
    assert any("from the zenith" in p.message for p in seen) and workflow.error is not None


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_default_run_measures_where_the_mount_points_and_turns_30_degrees(tmp_path):
    """PLT-080: By default the run does not go to the zenith: it solves where the mount already points, then turns
    30° in RA for each of the other two measuring frames, at the same declination."""
    from galileo.polaralign import PolarAlignSettings
    defaults = PolarAlignSettings()
    assert defaults.slew_from_zenith is False and defaults.step_deg == 30.0 and defaults.settle_s >= 5.0
    vectors = _swing(_axis_off_pole(0.2, 0.3), 35.0, 30.0, 3)
    seen: list = []

    def on_progress(progress):
        seen.append(progress)
        if sum(p.error is not None for p in seen) >= 2:
            workflow.stop()

    from galileo.platesolve import SolveResult, mount_frame_to_j2000
    start_ra = (_lst_now() + 90.0) % 360.0                              # the rig's mount: hour angle -90°, Dec 70°
    ra, dec = mount_frame_to_j2000(start_ra, 70.0, "JNOW")
    here = [SolveResult(success=True, ra_deg=ra, dec_deg=dec, rotation_deg=0.0, scale_arcsec_px=3.0)]
    results = here + _sky_solutions(vectors) + _sky_solutions(vectors[2:])      # the check solve, then the three
    workflow, slews, _ = _polar_rig(tmp_path, results, on_progress, hour_angle_deg=-90.0, dec=70.0)
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, direction="west", refraction=False))
    assert len(slews) == 2 and all(dec == pytest.approx(70.0, abs=0.01) for _, dec in slews)   # the first needs none
    assert [round((start_ra - ra) % 360.0) for ra, _ in slews] == [30, 60]
    assert not any("zenith" in p.message for p in seen)


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_no_frame_is_taken_while_the_mount_still_reports_slewing(tmp_path):
    """PLT-080: A mount within a degree of its target but still slewing (decelerating) is not imaged: the run waits
    until it reports being stopped, so stars do not trail."""
    from galileo.polaralign import PolarAlignSettings
    seen: list = []
    workflow, slews, _ = _polar_rig(tmp_path, [], seen.append, dec=89.9)
    real_status = workflow.mount.get_status
    polls = {"n": 0}

    async def still_moving():
        status = await real_status()
        if slews and polls["n"] < 3:
            polls["n"] += 1
            return {**status, "slewing": True}               # at the target already, but not yet stopped
        return status
    workflow.mount.get_status = AsyncMock(side_effect=still_moving)
    frames_at: list = []
    workflow.camera.start_exposure = AsyncMock(side_effect=lambda **kw: frames_at.append(polls["n"]))
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, step_deg=30.0, direction="west",
                                            slew_from_zenith=True))
    assert polls["n"] == 3 and frames_at and frames_at[0] == 3


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_workflow_stops_when_a_solve_fails(tmp_path):
    """PLT-080: A failed measuring solve ends the run and says so, rather than fitting an axis to missing data."""
    from galileo.platesolve import SolveResult
    from galileo.polaralign import PolarAlignSettings
    seen: list = []
    workflow, _, _ = _polar_rig(tmp_path, [SolveResult(success=False, failure_reason="No stars.")] * 2, seen.append)
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, direction="west"))
    assert workflow.error is None
    assert "did not solve" in seen[-1].message and seen[-1].error is None


def _adjusting_run(tmp_path, adjusting_results, stop_when):
    """A zenith-start run whose solves after the three measuring ones are *adjusting_results*; stops when
    *stop_when(progress so far)* is true."""
    vectors = _swing(_axis_off_pole(0.2, 0.3), 35.0, 30.0, 3)
    results = _zenith_solution() + _sky_solutions(vectors) + adjusting_results(vectors)
    seen: list = []

    def on_progress(progress):
        seen.append(progress)
        if stop_when(seen):
            workflow.stop()

    workflow, _, _ = _polar_rig(tmp_path, results, on_progress)
    return workflow, seen


def _zenith_settings():
    from galileo.polaralign import PolarAlignSettings
    return PolarAlignSettings(exposure_s=0.1, settle_s=0.0, step_deg=30.0, direction="west", refraction=False,
                              slew_from_zenith=True)


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_failed_adjusting_solves_are_marked_stale_and_retried(tmp_path, monkeypatch):
    """PLT-080: Adjusting solves that fail, however many in a row, leave the last error marked stale with the reason
    and are retried; the next good one is a new, fresh reading."""
    from galileo import polaralign
    from galileo.platesolve import SolveResult
    monkeypatch.setattr(polaralign, "_ADJUST_RETRY_PAUSE_S", 0.0)
    failed = SolveResult(success=False, failure_reason="No stars.")
    workflow, seen = _adjusting_run(
        tmp_path, lambda vectors: [failed] * 10 + _sky_solutions(vectors[2:]),       # 5 attempts: each retries blind
        lambda so_far: so_far[-1].reading >= 2)
    await workflow.align(_zenith_settings())
    stale = [p for p in seen if p.stale]
    assert len(stale) >= 5 and all(p.reading == 1 and p.error is None for p in stale)
    assert "No stars" in stale[0].problem and "Still trying" in stale[0].message
    assert seen[-1].reading == 2 and not seen[-1].stale and seen[-1].measured_at is not None
    assert workflow.end_reason == ""


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_adjusting_gives_up_with_a_reason_after_a_long_run_of_failures(tmp_path, monkeypatch):
    """PLT-080: With no usable reading for the give-up time, adjusting ends and says why."""
    from galileo import polaralign
    from galileo.platesolve import SolveResult
    monkeypatch.setattr(polaralign, "_ADJUST_GIVE_UP_S", 0.0)
    failed = SolveResult(success=False, failure_reason="No stars.")
    workflow, seen = _adjusting_run(tmp_path, lambda vectors: [failed] * 2, lambda so_far: False)
    await workflow.align(_zenith_settings())
    assert "No new reading" in workflow.end_reason and "No stars" in workflow.end_reason
    assert seen[-1].stale and seen[-1].message == workflow.end_reason


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_adjusting_ends_if_the_mount_is_not_tracking(tmp_path):
    """PLT-080: A mount that reports it is not tracking would drift, which would read as a turn of the knobs, so no
    reading is made from it and the run ends saying so."""
    workflow, seen = _adjusting_run(tmp_path, lambda vectors: _sky_solutions(vectors[2:]), lambda so_far: False)
    where_it_is = workflow.mount.get_status.side_effect

    async def not_tracking():
        return {**await where_it_is(), "tracking": False}
    workflow.mount.get_status = AsyncMock(side_effect=not_tracking)
    await workflow.align(_zenith_settings())
    assert "not tracking" in workflow.end_reason and seen[-1].stale and seen[-1].reading == 1


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_poor_pointing_is_warned_about():
    """PLT-080: A field low in the east or west, or near due east, due west or overhead, is warned about."""
    from galileo.polaralign import altaz_vector, pointing_warnings
    assert "barely" in pointing_warnings(altaz_vector(10.0, 94.0))[0]
    assert "hard to tell apart" in pointing_warnings(altaz_vector(60.0, 270.0))[0]
    assert "hard to tell apart" in pointing_warnings(altaz_vector(89.0, 0.0))[0]
    assert pointing_warnings(altaz_vector(45.0, 180.0)) == [] == pointing_warnings(altaz_vector(51.0, 0.0))


# ---------------------------------------------------------------------------
# astrometry.net backends (PLT-010, PLT-020, PLT-050, PLT-060) and solve_and_center (PLT-040)
# ---------------------------------------------------------------------------

def _wcs_text(ra: float, dec: float, scale_deg: float) -> bytes:
    from astropy.io import fits
    header = fits.Header()
    header["CRVAL1"], header["CRVAL2"] = ra, dec
    header["CD1_1"], header["CD1_2"], header["CD2_1"], header["CD2_2"] = -scale_deg, 0.0, 0.0, scale_deg
    import io
    buffer = io.BytesIO()
    fits.PrimaryHDU(header=header).writeto(buffer)
    return buffer.getvalue()


def _fake_solve_field(monkeypatch, write_wcs: bool = True, returncode: int = 0, stderr: bytes = b""):
    """Replace ``solve-field``. Like the real program it writes ``<--dir>/<--out>.wcs`` on success."""
    import asyncio
    from pathlib import Path
    commands: list[list[str]] = []

    class _Proc:
        def __init__(self) -> None:
            self.returncode = returncode

        async def communicate(self):
            return b"", stderr

    async def fake_exec(*cmd, **kwargs):
        commands.append(list(cmd))
        if write_wcs:
            out = Path(cmd[cmd.index("--dir") + 1]) / (cmd[cmd.index("--out") + 1] + ".wcs")
            out.write_bytes(_wcs_text(150.0, 30.0, 2.0 / 3600.0))
        return _Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    return commands


@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("P2")
async def test_tc_plt_010_local_astrometry_reads_the_wcs_it_writes(tmp_path, monkeypatch):
    """PLT-010/PLT-060: solve-field is run with the FOV, downsample and position hints, and the
    solution is read from the WCS file it writes."""
    import sys
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver = plt_mod.PlateSolver(
        backend="astrometry_local", executable=sys.executable,
        params=plt_mod.SolverParams(fov_hint_deg=2.0, search_radius_deg=10.0, downsample=3))
    commands = _fake_solve_field(monkeypatch)
    result = await solver.solve(tmp_path / "frame.fits", hint=(150.5, 30.5))
    assert result.success is True
    assert result.ra_deg == pytest.approx(150.0) and result.dec_deg == pytest.approx(30.0)
    assert result.scale_arcsec_px == pytest.approx(2.0, abs=1e-6)
    cmd = commands[0]
    assert cmd[cmd.index("--downsample") + 1] == "3"
    assert cmd[cmd.index("--radius") + 1] == "10"
    assert cmd[cmd.index("--ra") + 1] == "150.500000"
    assert float(cmd[cmd.index("--scale-low") + 1]) < 2.0 < float(cmd[cmd.index("--scale-high") + 1])


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("P2")
async def test_tc_plt_050_local_astrometry_failure_and_missing_program(tmp_path, monkeypatch):
    """PLT-050: A solve-field run that finds no solution, or a missing program, reports a failure reason."""
    import sys
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver = plt_mod.PlateSolver(backend="astrometry_local", executable=sys.executable)
    _fake_solve_field(monkeypatch, write_wcs=False)
    result = await solver.solve(tmp_path / "frame.fits")
    assert result.success is False and result.failure_reason == "No solution found"
    missing = plt_mod.PlateSolver(backend="astrometry_local", executable=str(tmp_path / "nope"))
    assert (await missing.solve(tmp_path / "frame.fits")).failure_reason == "solve-field not found"


@pytest.mark.requirement("TC-PLT-020")
@pytest.mark.priority("P2")
def test_tc_plt_020_only_the_web_backend_needs_internet():
    """PLT-020: ASTAP and local astrometry.net work offline; nova.astrometry.net does not."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    assert plt_mod.PlateSolver.is_offline_capable("astap")
    assert plt_mod.PlateSolver.is_offline_capable("astrometry_local")
    assert not plt_mod.PlateSolver.is_offline_capable("astrometry_web")


@pytest.fixture
def fake_tetra3(monkeypatch):
    """A stand-in ``tetra3`` module: it records what it is asked and answers with a fixed solution."""
    import sys
    import types
    calls: dict = {"loaded": [], "solve": []}

    class _Tetra3:
        def __init__(self, load_database=None):
            calls["loaded"].append(load_database)

        def solve_from_centroids(self, centroids, size, **kwargs):
            calls["solve"].append((size, kwargs))
            if calls.get("fail"):
                return {"RA": None, "Dec": None, "Roll": None, "FOV": None}
            return {"RA": 150.0, "Dec": 30.0, "Roll": 12.5, "FOV": 2.0}

    module = types.ModuleType("tetra3")
    module.Tetra3 = _Tetra3
    module.get_centroids_from_image = lambda image: [(1.0, 2.0)] * (calls.get("stars", 10))
    monkeypatch.setitem(sys.modules, "tetra3", module)
    monkeypatch.setattr("galileo.platesolve_solvers._tetra3_instances", {})
    return calls


def _write_star_frame(path, width=200, height=100):
    import numpy as np
    from astropy.io import fits
    fits.PrimaryHDU(np.zeros((height, width), dtype=np.float32)).writeto(path, overwrite=True)


@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("P2")
async def test_tc_plt_010_tetra3_solves_in_process(tmp_path, fake_tetra3):
    """PLT-010/PLT-060: the tetra3 backend centroids the frame, solves it with the FOV hint and the
    configured database, and reports the centre, roll and scale (FOV over image width)."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    frame = tmp_path / "frame.fits"
    _write_star_frame(frame)
    solver = plt_mod.PlateSolver(backend="tetra3", executable="mine.npz",
                                 params=plt_mod.SolverParams(fov_hint_deg=2.0))
    result = await solver.solve(frame, hint=(10.0, 10.0))
    assert result.success is True
    assert result.ra_deg == pytest.approx(150.0) and result.dec_deg == pytest.approx(30.0)
    assert result.rotation_deg == pytest.approx(12.5)
    assert result.scale_arcsec_px == pytest.approx(2.0 * 3600.0 / 200)
    size, kwargs = fake_tetra3["solve"][0]
    assert size == (100, 200) and kwargs["fov_estimate"] == 4.0 and kwargs["fov_max_error"] == pytest.approx(1.2)  # height hint -> width
    assert fake_tetra3["loaded"] == ["mine.npz"]
    await solver.solve(frame)
    assert fake_tetra3["loaded"] == ["mine.npz"]      # the database is loaded once, then reused
    blank = plt_mod.PlateSolver(backend="tetra3")
    await blank.solve(frame)
    assert fake_tetra3["loaded"][-1] == "default_database"


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("P2")
async def test_tc_plt_050_tetra3_failures_are_reported(tmp_path, fake_tetra3, monkeypatch):
    """PLT-050: tetra3 finding no match, too few stars, or not being installed reports a failure reason."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    frame = tmp_path / "frame.fits"
    _write_star_frame(frame)
    solver = plt_mod.PlateSolver(backend="tetra3")
    fake_tetra3["fail"] = True
    assert (await solver.solve(frame)).failure_reason == "No solution found"
    fake_tetra3["fail"], fake_tetra3["stars"] = False, 2
    assert (await solver.solve(frame)).failure_reason == "Not enough stars detected"
    monkeypatch.setattr("galileo.platesolve_solvers.tetra3_installed", lambda: False)
    assert not solver.is_available() and "github.com/esa/tetra3" in solver.missing_message()
    assert "not installed" in (await solver.solve(frame)).failure_reason


@pytest.mark.requirement("TC-PLT-020")
@pytest.mark.priority("P2")
def test_tc_plt_020_tetra3_is_offline_and_listed():
    """PLT-020/PLT-060: tetra3 works offline and is one of the choosable solvers."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    assert plt_mod.PlateSolver.is_offline_capable("tetra3")
    assert "tetra3" in plt_mod.BACKENDS


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_tetra3_database_is_saved_per_pier(tmp_path):
    """PLT-060: the tetra3 database path is saved per Pier and reaches the solver built for it."""
    from galileo.library.database import db, init_db
    from galileo.observatory import (
        create_observatory, create_pier, get_tetra3_database, make_pier_solver,
        save_solver_backend, save_tetra3_database,
    )

    init_db(tmp_path / "plt060t3.db")
    try:
        pier = create_pier(create_observatory("Obs PLT-060 T3"), "Pier PLT-060 T3")
        assert get_tetra3_database(pier) == ""
        save_solver_backend(pier, "tetra3")
        save_tetra3_database(pier, "/data/t3.npz")
        assert get_tetra3_database(pier) == "/data/t3.npz"
        solver = make_pier_solver(pier)
        assert solver.backend == "tetra3" and solver.executable == "/data/t3.npz"
    finally:
        db.close()


@pytest.mark.requirement("TC-PLT-010")
@pytest.mark.priority("P2")
async def test_tc_plt_010_nova_uploads_polls_and_reads_the_calibration(tmp_path, monkeypatch):
    """PLT-010: The web backend logs in with the API key, uploads the frame with the hints, polls
    the submission and job, and returns the job's calibration."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    monkeypatch.setattr("galileo.platesolve_solvers._NOVA_POLL_S", 0.0)
    solver = plt_mod.PlateSolver(backend="astrometry_web", api_key="KEY",
                                 params=plt_mod.SolverParams(fov_hint_deg=2.0, downsample=2))
    calls: list = []
    statuses = iter(["solving", "success"])

    def fake(path, fields=None, file=None):
        calls.append((path, fields, file))
        if path == "login":
            return {"status": "success", "session": "S"}
        if path == "upload":
            return {"status": "success", "subid": 7}
        if path == "submissions/7":
            return {"jobs": [None] if len(calls) < 4 else [9]}
        if path == "jobs/9":
            return {"status": next(statuses)}
        if path == "jobs/9/calibration":
            return {"ra": 10.5, "dec": -20.25, "pixscale": 1.5, "orientation": 12.0}
        raise AssertionError(path)

    solver._nova_request = fake
    frame = tmp_path / "frame.fits"
    frame.write_bytes(b"x")
    result = await solver.solve(frame, hint=(10.0, -20.0))
    assert (result.success, result.ra_deg, result.dec_deg, result.scale_arcsec_px, result.rotation_deg) == \
        (True, 10.5, -20.25, 1.5, 12.0)
    assert calls[0][1] == {"apikey": "KEY"}
    upload = next(c for c in calls if c[0] == "upload")
    assert upload[1]["session"] == "S" and upload[1]["center_ra"] == 10.0 and upload[1]["downsample_factor"] == 2
    assert upload[2] == frame


@pytest.mark.requirement("TC-PLT-050")
@pytest.mark.priority("P2")
async def test_tc_plt_050_nova_reports_missing_key_and_job_failure(tmp_path, monkeypatch):
    """PLT-050: No API key, a failed job and a network error are each reported as a failed solve."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    monkeypatch.setattr("galileo.platesolve_solvers._NOVA_POLL_S", 0.0)
    frame = tmp_path / "frame.fits"
    frame.write_bytes(b"x")
    assert "API key" in (await plt_mod.PlateSolver(backend="astrometry_web").solve(frame)).failure_reason

    solver = plt_mod.PlateSolver(backend="astrometry_web", api_key="KEY")
    solver._nova_request = lambda path, fields=None, file=None: {
        "login": {"session": "S"}, "upload": {"status": "success", "subid": 1},
        "submissions/1": {"jobs": [2]}, "jobs/2": {"status": "failure"}}[path]
    assert (await solver.solve(frame)).failure_reason == "No solution found"

    def boom(path, fields=None, file=None):
        raise OSError("offline")
    solver._nova_request = boom
    result = await solver.solve(frame)
    assert not result.success and "offline" in result.failure_reason


@pytest.mark.requirement("TC-PLT-040")
@pytest.mark.priority("MVP")
async def test_tc_plt_040_solve_and_center_syncs_before_slewing_and_uses_cos_dec(solver, mock_indi_camera):
    """PLT-040: Each correction syncs the mount to the solution before slewing, and closeness is
    measured on the sky (RA difference x cos Dec): at Dec 60 a 0.01 deg RA error is under 30 arcsec."""
    import numpy as np
    plt_mod = pytest.importorskip("galileo.platesolve")
    order: list[str] = []
    mount = MagicMock()
    mount.sync_to_coordinates = AsyncMock(side_effect=lambda **kw: order.append("sync"))
    mount.slew_to_coordinates = AsyncMock(side_effect=lambda **kw: order.append("slew"))
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((20, 20), dtype=np.float32))
    solver._run_solver = AsyncMock(side_effect=[
        plt_mod.SolveResult(success=True, ra_deg=100.0, dec_deg=60.5, rotation_deg=0.0, scale_arcsec_px=1.0),
        plt_mod.SolveResult(success=True, ra_deg=100.0, dec_deg=60.0001, rotation_deg=0.0, scale_arcsec_px=1.0),
    ])
    with patch("galileo.platesolve.asyncio.sleep", new=AsyncMock()):
        assert await solver.solve_and_center(100.0, 60.0, mount, mock_indi_camera) is True
    assert order == ["sync", "slew"]

    # 18 arcsec on the sky, but 36 arcsec if RA were compared raw.
    solver._run_solver = AsyncMock(return_value=plt_mod.SolveResult(
        success=True, ra_deg=100.01, dec_deg=60.0, rotation_deg=0.0, scale_arcsec_px=1.0))
    mount.reset_mock()
    assert await solver.solve_and_center(100.0, 60.0, mount, mock_indi_camera) is True
    mount.sync_to_coordinates.assert_not_called()


# ---------------------------------------------------------------------------
# tetra3 database generation (PLT-090)
# ---------------------------------------------------------------------------

def _t3_pier(name, tubes, camera=(3.76, 6248)):
    """A Pier with *tubes* (focal lengths, mm) and a primary camera of ``(pixel um, width px)``."""
    from galileo.observatory import create_observatory, create_pier, save_device_config, save_optical_tubes
    pier = create_pier(create_observatory(f"Obs {name}"), f"Pier {name}")
    save_optical_tubes(pier, [{"name": f"T{i}", "focal_length_mm": f} for i, f in enumerate(tubes)])
    if camera:
        save_device_config(pier, "camera", "sim", "localhost", 7624, pixel_size_um=camera[0],
                           sensor_width_px=camera[1])
    return pier


@pytest.mark.requirement("TC-PLT-090")
@pytest.mark.priority("P2")
def test_tc_plt_090_plans_follow_each_piers_field_of_view(tmp_path, monkeypatch):
    """PLT-090: one database per distinct field-of-view range, sized from focal length, pixel size and
    sensor width; Pier ranges that match share a database; narrow fields use Tycho; incomplete Piers are skipped."""
    from galileo.library.database import db, init_db
    from galileo import tetra3_db

    monkeypatch.setattr(tetra3_db, "tetra3_dir", lambda: tmp_path)
    init_db(tmp_path / "plt090.db")
    try:
        wide = _t3_pier("wide", [200])               # 206.265*3.76/200*6248/3600 = 6.73 deg
        twin = _t3_pier("twin", [200])
        narrow = _t3_pier("narrow", [2000, 1000])    # 0.67 and 1.35 deg
        incomplete = _t3_pier("none", [], camera=None)
        plans, skipped = tetra3_db.plan_databases([wide, twin, narrow, incomplete])
        assert len(plans) == 2 and len(skipped) == 1 and "Pier none" in skipped[0]
        narrow_plan, wide_plan = plans
        assert (wide_plan.min_fov, wide_plan.max_fov) == (6.73, 6.73) and wide_plan.catalog == "hip_main"
        assert wide_plan.pier_ids == (wide.id, twin.id)
        assert (narrow_plan.min_fov, narrow_plan.max_fov) == (0.67, 1.35) and narrow_plan.catalog == "tyc_main"
        assert narrow_plan.path.parent == tmp_path and narrow_plan.path.suffix == ".npz"
        assert tetra3_db.download_size_mb(plans) == 51 + 354
        (tmp_path / "hip_main.dat").write_text("x")
        assert tetra3_db.download_size_mb(plans) == 354
        assert len(tetra3_db.all_piers()) == 4
    finally:
        db.close()


@pytest.mark.requirement("TC-PLT-090")
@pytest.mark.priority("P2")
def test_tc_plt_090_build_downloads_generates_and_reuses(tmp_path, monkeypatch):
    """PLT-090: a build fetches the catalogue once, generates each database under a partial name then renames
    it, skips one that exists, and reports a failure without leaving a partial file."""
    import sys
    import types
    from pathlib import Path
    from galileo import tetra3_db

    generated: list[dict] = []

    class _Tetra3:
        def __init__(self, load_database="default_database"):
            assert load_database is None

        def generate_database(self, **kwargs):
            generated.append(kwargs)
            if kwargs["max_fov"] == 99:
                raise MemoryError("too big")
            Path(kwargs["save_as"]).write_bytes(b"db")

    module = types.ModuleType("tetra3")
    module.Tetra3 = _Tetra3
    monkeypatch.setitem(sys.modules, "tetra3", module)
    downloads: list[str] = []
    monkeypatch.setattr(tetra3_db, "_download_catalog",
                        lambda catalog, folder, emit: downloads.append(catalog))

    def plan(name, fov, catalog="hip_main"):
        return tetra3_db.DatabasePlan(fov, fov, catalog, tmp_path / f"{name}.npz", (1,), ("P",))

    existing = plan("have", 5.0)
    existing.path.write_bytes(b"old")
    plans = [plan("a", 8.0), existing, plan("b", 6.0), plan("bad", 99.0)]
    events: list[tuple] = []
    tetra3_db.build_databases(plans, lambda *a: events.append(a), folder=tmp_path)
    assert [e for e in events if e[0] == "built"] == [
        ("built", 0, str(plans[0].path)), ("built", 1, str(existing.path)), ("built", 2, str(plans[2].path))]
    failed = [e for e in events if e[0] == "failed"]
    assert len(failed) == 1 and failed[0][1] == 3 and "MemoryError" in failed[0][2]
    assert plans[0].path.read_bytes() == b"db" and existing.path.read_bytes() == b"old"
    assert not list(tmp_path.glob("*.partial.npz")) and not plans[3].path.exists()
    assert [g["max_fov"] for g in generated] == [8.0, 6.0, 99.0] and generated[0]["star_catalog"] == "hip_main"
    assert downloads == ["hip_main", "hip_main", "hip_main"]


@pytest.mark.requirement("TC-PLT-090")
@pytest.mark.priority("P2")
def test_tc_plt_090_builder_runs_in_a_cancellable_process(tmp_path):
    """PLT-090: the builder reports a build process that ends without finishing (here, cancelled) as finished,
    and cleans up partial files, so the page can never be left waiting."""
    from galileo import tetra3_db

    plan = tetra3_db.DatabasePlan(5.0, 5.0, "hip_main", tmp_path / "x.npz", (1,), ("P",))
    tetra3_db.partial_path(plan).write_bytes(b"half")
    builder = tetra3_db.DatabaseBuilder([plan])
    builder._process = _DeadProcess()
    builder.cancel()
    assert builder.poll()[-1] == ("finished",) and not builder.running
    assert not tetra3_db.partial_path(plan).exists()
    crashed = tetra3_db.DatabaseBuilder([plan])
    crashed._process = _DeadProcess(exitcode=-9)
    messages = crashed.poll()
    assert messages[0][0] == "failed" and "-9" in messages[0][2] and messages[-1] == ("finished",)


class _DeadProcess:
    def __init__(self, exitcode=1):
        self.exitcode = exitcode

    def is_alive(self):
        return False

    def terminate(self):
        pass


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("latitude, east, high, sideways, vertical", [
    (51.0, 600.0, 600.0, "left", "down"), (51.0, -600.0, -600.0, "right", "up"),
    (-34.0, 600.0, -600.0, "right", "up"), (-34.0, -600.0, 600.0, "left", "down")])
def test_tc_plt_080_guides_give_arrows_as_seen_facing_the_pole(latitude, east, high, sideways, vertical):
    """PLT-080: Each adjuster is shown as a direction and distance, as seen from behind the mount facing the pole."""
    from galileo.polaralign import PolarError, pole_vector
    pole = tuple(float(v) for v in pole_vector(latitude))
    error = PolarError(axis=pole, total_arcsec=850.0, altitude_arcsec=high, azimuth_arcsec=east,
                       azimuth_rotation_arcsec=east)
    assert [g.direction for g in error.guides()] == [sideways, vertical]
    assert not error.aligned and error.guides()[0].text().endswith(f"move {sideways} 0.2°")


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_aligned_within_two_arcminutes_and_setup_names_the_latitude():
    """PLT-080: An adjuster showing 0.1° or less is ticked, both ticked is complete; the set-up checklist is for the site."""
    from galileo.polaralign import PolarError, pole_vector, setup_steps
    pole = tuple(float(v) for v in pole_vector(51.0))
    near = PolarError(axis=pole, total_arcsec=130.0, altitude_arcsec=-119.0, azimuth_arcsec=60.0,
                      azimuth_rotation_arcsec=95.0)
    assert near.aligned and all(g.arrow == "✓" and g.direction is None for g in near.guides())
    # The tick follows the figure shown to one decimal place: 0.14° reads 0.1° (ticked), 0.16° reads 0.2° (not).
    edge = PolarError(axis=pole, total_arcsec=800.0, altitude_arcsec=0.14 * 3600, azimuth_arcsec=0.16 * 3600,
                      azimuth_rotation_arcsec=900.0)
    sideways, vertical = edge.guides()
    assert vertical.done and vertical.amount == "0.1°"
    assert not sideways.done and sideways.amount == "0.2°" and not edge.aligned
    assert "49.9°" in setup_steps(49.9)[1] and "north" in setup_steps(49.9)[2]
    assert "34.0°" in setup_steps(-34.0)[1] and "south" in setup_steps(-34.0)[2]


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
def test_tc_plt_080_target_offset_is_nil_on_the_pole_and_points_toward_it_otherwise():
    """PLT-080: The aiming view puts the pole (X) on the axis point (circle) when the error is nil, and offset by about the error otherwise."""
    import datetime as dt

    import numpy as np

    from galileo.platesolve import SolveResult
    from galileo.polaralign import altaz_vector, pole_vector, target_offset_arcmin, vector_altaz
    when = dt.datetime.now(dt.UTC)
    lst = _lst_now()
    # A frame centred 20° from the pole, 3″ per pixel, north up/east left.
    from galileo.planning.star_atlas import horizontal_to_equatorial
    from galileo.platesolve import mount_frame_to_j2000
    alt, az = vector_altaz(pole_vector(LATITUDE))
    ra, dec = horizontal_to_equatorial(alt - 20.0, az, lst, LATITUDE)
    ra, dec = mount_frame_to_j2000(ra, dec, None)
    scale = 3.0 / 3600.0
    result = SolveResult(success=True, ra_deg=ra, dec_deg=dec, scale_arcsec_px=3.0, cd=(-scale, 0.0, 0.0, scale))
    on_pole = target_offset_arcmin(result, pole_vector(LATITUDE), when, LATITUDE, LONGITUDE)
    assert on_pole is not None and abs(on_pole[0]) < 1e-6 and abs(on_pole[1]) < 1e-6
    off = altaz_vector(alt + 0.5, az)                    # axis half a degree too high
    dx, dy = target_offset_arcmin(result, off, when, LATITUDE, LONGITUDE)
    assert np.hypot(dx, dy) == pytest.approx(30.0, rel=0.15)
    assert target_offset_arcmin(SolveResult(success=True, ra_deg=ra, dec_deg=dec), off, when, LATITUDE, LONGITUDE) is None


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_no_frame_is_taken_until_the_mount_has_arrived(tmp_path):
    """PLT-080: A mount whose status still shows the old position (or "not slewing") just after a slew command is waited for; no frame is taken at the pole."""
    from galileo.polaralign import PolarAlignSettings
    seen: list = []
    workflow, slews, _ = _polar_rig(tmp_path, [], seen.append, dec=89.9)
    real_status = workflow.mount.get_status
    polls = {"n": 0}

    async def lagging():                 # the first few polls after the slew still show the pole
        status = await real_status()
        if slews and polls["n"] < 3:
            polls["n"] += 1
            return {**status, "declination": 89.9}
        return status
    workflow.mount.get_status = AsyncMock(side_effect=lagging)
    frames_at: list = []
    workflow.camera.start_exposure = AsyncMock(side_effect=lambda **kw: frames_at.append(
        workflow.mount.get_status.await_count and polls["n"]))
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, step_deg=30.0, direction="west",
                                            slew_from_zenith=True))
    assert polls["n"] == 3 and frames_at and frames_at[0] == 3      # the first frame came only after the lag cleared


@pytest.mark.requirement("TC-PLT-080")
@pytest.mark.priority("P2")
async def test_tc_plt_080_run_stops_if_the_mount_never_arrives(tmp_path):
    """PLT-080: If the mount never reaches the position it was sent to, the run says so and takes no frame."""
    from galileo.polaralign import PolarAlignSettings
    seen: list = []
    workflow, _slews, _ = _polar_rig(tmp_path, [], seen.append, dec=89.9)
    stuck = {"right_ascension": 1.0, "declination": 89.9, "equatorial_system": "JNOW", "slewing": False}
    workflow.mount.get_status = AsyncMock(return_value=stuck)
    await workflow.align(PolarAlignSettings(exposure_s=0.1, settle_s=0.0, arrival_timeout_s=0.2,
                                            slew_from_zenith=True))
    assert "did not reach" in seen[-1].message and workflow.camera.start_exposure.await_count == 0


@pytest.mark.requirement("TC-PLT-030")
@pytest.mark.priority("P2")
async def test_tc_plt_030_exposure_is_announced_while_it_runs():
    """PLT-030: the solve workflow reports each exposure's start (duration, label) and end, so the UI can show it."""
    from unittest.mock import AsyncMock, MagicMock
    from galileo.platesolve import SolveWorkflow
    camera = MagicMock()
    camera.start_exposure = AsyncMock()
    camera.get_image_array = AsyncMock(return_value="frame")
    workflow = SolveWorkflow(MagicMock(), camera=camera)
    seen: list = []
    workflow.on_exposure = lambda duration, label: seen.append((duration, label))
    assert await workflow._expose(3.0, "Light", {}, "Exposing") == "frame"
    assert seen == [(3.0, "Exposing"), (None, "")]


@pytest.mark.requirement("TC-PLT-030")
@pytest.mark.priority("P2")
async def test_tc_plt_030_solver_process_falls_back_when_the_loop_cannot_spawn(monkeypatch):
    """PLT-030: a loop that cannot spawn asyncio subprocesses (selector loop on Windows) still runs the solver."""
    import asyncio
    import sys
    from galileo import platesolve_solvers as ps

    async def unsupported(*_a, **_k):
        raise NotImplementedError
    monkeypatch.setattr(asyncio, "create_subprocess_exec", unsupported)
    proc = await ps._start_process([sys.executable, "-c", "print('ok')"])
    out, _ = await asyncio.wait_for(proc.communicate(), 30)
    assert isinstance(proc, ps._ThreadProcess) and out.strip() == b"ok" and proc.returncode == 0


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
async def test_tc_plt_060_astap_options_override_and_default_to_auto(tmp_path, monkeypatch):
    """PLT-060: ASTAP is sent no -z by default (auto, as standalone ASTAP); the user's ASTAP options
    are appended, replace the same option Galileo would send, and cannot change -f or -o."""
    import sys
    plt_mod = pytest.importorskip("galileo.platesolve")
    commands = _fake_astap(monkeypatch, ini=_ASTAP_OK_INI)
    frame = tmp_path / "frame.fits"

    plain = plt_mod.PlateSolver(backend="astap", executable=sys.executable)
    await plain.solve(frame)
    assert "-z" not in commands[-1] and "-fov" not in commands[-1]

    solver = plt_mod.PlateSolver(backend="astap", executable=sys.executable, params=plt_mod.SolverParams(
        fov_hint_deg=1.2, downsample=2, extra_args='-z 4 -d "/my db" -s 500 -f other.fits'))
    await solver.solve(frame, hint=(10.0, 20.0))
    cmd = commands[-1]
    assert cmd.count("-z") == 1 and cmd[cmd.index("-z") + 1] == "4"
    assert cmd[cmd.index("-d") + 1] == "/my db" and cmd[cmd.index("-s") + 1] == "500"
    assert cmd[cmd.index("-fov") + 1] == "1.2"
    assert cmd.count("-f") == 1 and cmd[cmd.index("-f") + 1] == str(frame)


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
async def test_tc_plt_060_astap_retries_without_a_bad_position_hint(tmp_path, monkeypatch):
    """PLT-060: a solve that fails with a position hint is retried once without it, so ASTAP reads
    the position from the header as standalone ASTAP does."""
    import sys
    plt_mod = pytest.importorskip("galileo.platesolve")
    solver = plt_mod.PlateSolver(backend="astap", executable=sys.executable)
    commands = _fake_astap(monkeypatch, ini="PLTSOLVD=F\nERROR=No solution found\n")
    result = await solver.solve(tmp_path / "frame.fits", hint=(10.0, 20.0))
    assert result.success is False and len(commands) == 2
    assert "-ra" in commands[0] and "-ra" not in commands[1]


@pytest.mark.requirement("TC-PLT-060")
@pytest.mark.priority("P2")
def test_tc_plt_060_astap_options_persisted_per_pier(tmp_path):
    """PLT-060: the ASTAP command-line options are saved per Pier (Options > Solve)."""
    from galileo.library.database import db, init_db
    from galileo.observatory import create_observatory, create_pier, get_solver_settings, save_solver_settings
    from galileo.platesolve import SolverParams

    init_db(tmp_path / "plt060a.db")
    try:
        pier = create_pier(create_observatory("Obs PLT-060a"), "Pier PLT-060a")
        assert get_solver_settings(pier)[1].extra_args == ""
        save_solver_settings(pier, "", SolverParams(extra_args="-s 500 "))
        assert get_solver_settings(pier)[1].extra_args == "-s 500"
    finally:
        db.close()
