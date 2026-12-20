# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""SES — block-based session execution engine (``galileo.session_exec``).

Covers the execution-side requirements of the Sessions screen's blocks — SES-030 (run
start-to-finish), SES-040 (pause/resume/stop), SES-050 (live progress), SES-080 (recoverable
errors), SES-150 (Notification block), SES-170 (run-time ordering rules), SES-230 (mosaic
model), SES-350 (current-block reporting) — and their hand-off to the scheduler
(``SCHED-060``). Devices are hand-written fakes, not mocks, so the tests exercise the
executor's real control flow.
"""

import asyncio

import pytest

from galileo.session_exec import (
    RunState,
    SessionContext,
    SessionExecutor,
    build_tree,
    estimate_frames,
    preflight,
)

sessions = pytest.importorskip("galileo.ui.sessions")


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeMount:
    def __init__(self, fail_slew=False):
        self.slews = []
        self.parked = False
        self.fail_slew = fail_slew
        self.tracking = None

    async def get_status(self):
        return {"equatorial_system": "J2000", "slewing": False}

    async def slew_to_coordinates(self, ra, dec):
        if self.fail_slew:
            raise RuntimeError("slew limit")
        self.slews.append((ra, dec))

    async def set_tracking(self, enabled):
        self.tracking = enabled

    async def abort_slew(self):
        pass

    async def park(self):
        self.parked = True


class FakeWheel:
    filter_names = ("L", "R", "G")
    position = 0

    def __init__(self):
        self.moves = []

    async def move_to(self, index):
        self.moves.append(index)
        self.position = index


class FakeImaging:
    """Stands in for ImagingService: records each frame; optionally fails or blocks."""

    def __init__(self, log, fail_on=(), delay=0.0):
        self.log = log
        self.fail_on = set(fail_on)
        self.delay = delay
        self.stop_requested = False
        self.object_name = ""
        self.gain = self.offset = 0
        self.series_done = 0

    async def capture_series(self, count, duration, filter_name="", frame_type="Light", **_):
        n = len(self.log) + 1
        if n in self.fail_on:
            self.log.append(("failed", filter_name))
            raise RuntimeError("download failed")
        if self.delay:
            await asyncio.sleep(self.delay)
        self.log.append((filter_name, duration, frame_type, self.object_name))

    def request_stop(self):
        self.stop_requested = True


class FakeNotify:
    def __init__(self):
        self.events = []

    async def emit(self, event, detail=""):
        self.events.append((event, detail))


def make_context(frames=None, **kw):
    frames = frames if frames is not None else []
    imaging_kw = kw.pop("imaging", {})
    ctx = SessionContext(
        camera=kw.pop("camera", object()), mount=kw.pop("mount", FakeMount()),
        filter_wheel=kw.pop("filter_wheel", FakeWheel()),
        make_imaging=lambda: FakeImaging(frames, **imaging_kw), **kw,
    )
    return ctx, frames


def run(executor, blocks):
    return asyncio.run(executor.run(blocks))


def blocks_for_two_filters():
    ForFilter = sessions.ForFilterBlock
    loop = ForFilter(filters=["L", "R"])
    child = sessions.ImageBlock(exposure=30.0, count=2)
    child.indent = 1
    return [sessions.TargetBlock(name="M31", ra_deg=10.68, dec_deg=41.27), loop, child]


# ---------------------------------------------------------------------------
# SES-030 — run start to finish
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_block_session_runs_start_to_finish_with_loops():
    """SES-030: a defined session executes start-to-finish without user interaction — the
    Target slews, and a FOR Filter loop repeats its indented Image block once per filter."""
    ctx, frames = make_context()
    result = run(SessionExecutor(ctx, name="t"), blocks_for_two_filters())

    assert result.state == RunState.COMPLETED
    assert result.frames_captured == 4
    assert ctx.mount.slews == [(10.68, 41.27)]
    assert ctx.mount.tracking is True
    assert ctx.filter_wheel.moves == [0, 1]
    # Two exposures per filter, in loop order, tagged with the target's name.
    assert [(f[0], f[3]) for f in frames] == [("L", "M31"), ("L", "M31"), ("R", "M31"), ("R", "M31")]


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_indent_builds_nested_tree_and_frame_estimate():
    """SES-030/SES-050: the flat, indent-annotated block list becomes a tree, and the frame
    total used for progress multiplies a loop body by its passes."""
    tree = build_tree(blocks_for_two_filters())
    assert [type(n.block).__name__ for n in tree] == ["TargetBlock", "ForFilterBlock"]
    assert [type(c.block).__name__ for c in tree[1].children] == ["ImageBlock"]
    assert estimate_frames(tree) == 4


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_notification_block_runs_through_context():
    """SES-150: a Notification block executed by the engine reaches the Observatory's
    notification service."""
    notify = FakeNotify()
    ctx, _ = make_context(notify_service=notify)
    result = run(SessionExecutor(ctx), [sessions.NotificationBlock(message="Halfway there")])
    assert result.state == RunState.COMPLETED
    from galileo.notify import NotificationEvent
    assert (NotificationEvent.SESSION_MESSAGE, "Halfway there") in notify.events
    # ... and the outcome itself is announced (NOTIF-010).
    assert any(e[0] == NotificationEvent.SEQUENCE_COMPLETE for e in notify.events)


# ---------------------------------------------------------------------------
# SES-040 / SES-050 / SES-350 — control and progress
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-SES-040")
@pytest.mark.priority("MVP")
def test_tc_ses_040_stop_ends_run_and_skips_remaining_blocks():
    """SES-040: Stop ends a running session promptly; blocks after the current one never run."""
    async def scenario():
        ctx, frames = make_context(imaging={"delay": 0.3})
        executor = SessionExecutor(ctx)
        blocks = [sessions.ImageBlock(exposure=1.0, count=10), sessions.ParkMountBlock()]
        task = asyncio.create_task(executor.run(blocks))
        await asyncio.sleep(0.1)
        executor.stop()
        return await task, ctx, frames

    result, ctx, frames = asyncio.run(scenario())
    assert result.state == RunState.STOPPED
    assert len(frames) < 10
    assert ctx.mount.parked is False


@pytest.mark.requirement("TC-SES-040")
@pytest.mark.priority("MVP")
def test_tc_ses_040_pause_holds_until_resumed():
    """SES-040: Pause holds the session between frames; Resume lets it finish."""
    async def scenario():
        ctx, frames = make_context(imaging={"delay": 0.05})
        states = []
        executor = SessionExecutor(ctx, on_progress=lambda p: states.append(p.state))
        task = asyncio.create_task(executor.run([sessions.ImageBlock(exposure=1.0, count=6)]))
        await asyncio.sleep(0.12)
        executor.pause()
        await asyncio.sleep(0.4)            # long enough that, unpaused, all six would be done
        held = len(frames)
        executor.resume()
        return await task, held, len(frames), states

    result, held, final, states = asyncio.run(scenario())
    assert result.state == RunState.COMPLETED
    assert held < 6 and final == 6
    assert RunState.PAUSED in states


@pytest.mark.requirement("TC-SES-050")
@pytest.mark.priority("MVP")
def test_tc_ses_050_progress_reports_current_block_and_frame_counts():
    """SES-050/SES-350: progress snapshots name the executing block, its position, and
    frames done of total."""
    ctx, _ = make_context()
    seen = []
    executor = SessionExecutor(ctx, on_progress=seen.append)
    blocks = [sessions.ImageBlock(exposure=5.0, count=2), sessions.ImageBlock(exposure=5.0, count=1)]
    run(executor, blocks)

    assert seen[0].state == RunState.RUNNING
    running_blocks = [p.block for p in seen if p.block is not None]
    assert blocks[0] in running_blocks and blocks[1] in running_blocks
    assert all(p.block_total == 2 for p in seen)
    assert max(p.frames_done for p in seen) == 3
    assert {p.frames_total for p in seen} == {3}
    assert seen[-1].state == RunState.COMPLETED


# ---------------------------------------------------------------------------
# SES-080 — error handling
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-SES-080")
@pytest.mark.priority("MVP")
def test_tc_ses_080_failed_frame_is_logged_and_session_continues():
    """SES-080: one bad frame is a recoverable error — logged, then the session carries on."""
    ctx, _frames = make_context(imaging={"fail_on": {2}})
    result = run(SessionExecutor(ctx), [sessions.ImageBlock(exposure=5.0, count=4)])
    assert result.state == RunState.COMPLETED
    assert result.frames_captured == 3
    assert any("download failed" in e for e in result.errors)


@pytest.mark.requirement("TC-SES-080")
@pytest.mark.priority("MVP")
def test_tc_ses_080_repeated_failures_give_up_the_block_not_the_session():
    """SES-080: three failed frames in a row abandon that Image block, but the next block runs."""
    ctx, _frames = make_context(imaging={"fail_on": {1, 2, 3}})
    blocks = [sessions.ImageBlock(exposure=5.0, count=10), sessions.ParkMountBlock()]
    result = run(SessionExecutor(ctx), blocks)
    assert result.state == RunState.ERROR           # it carried on, but did not do its work (SES-380)
    assert ctx.mount.parked is True
    assert any("giving up" in e for e in result.errors)


@pytest.mark.requirement("TC-SES-080")
@pytest.mark.priority("MVP")
def test_tc_ses_080_failed_slew_to_target_skips_the_imaging():
    """SES-080: a block the session depends on (slew to target) is fatal — imaging the wrong
    sky would be worse than stopping — so later blocks do not run."""
    ctx, frames = make_context(mount=FakeMount(fail_slew=True))
    blocks = [sessions.TargetBlock(name="M31", ra_deg=10.0, dec_deg=40.0), sessions.ImageBlock(count=3)]
    result = run(SessionExecutor(ctx), blocks)
    assert result.state == RunState.ERROR
    assert frames == []
    assert "slew limit" in result.errors[-1]


@pytest.mark.requirement("TC-SES-380")
@pytest.mark.priority("MVP")
def test_tc_ses_380_essential_failure_still_runs_shutdown_blocks():
    """SES-380: after a fatal failure, even inside a loop, nothing is imaged but the shutdown blocks still run."""
    ctx, _frames = make_context(mount=FakeMount(fail_slew=True))
    loop = sessions.ForFilterBlock(filters=["L", "R"])
    target = sessions.TargetBlock(name="M31", ra_deg=10.0, dec_deg=40.0)
    target.indent = 1
    image = sessions.ImageBlock(count=3)
    result = run(SessionExecutor(ctx), [loop, target, image, sessions.ParkMountBlock()])
    assert result.state == RunState.ERROR
    assert _frames == []
    assert ctx.mount.parked is True


@pytest.mark.requirement("TC-SES-080")
@pytest.mark.priority("MVP")
def test_tc_ses_080_unsafe_conditions_run_only_shutdown_blocks():
    """Safety: while the safety monitor says unsafe, imaging is skipped but Park still runs."""
    ctx, frames = make_context(is_safe=lambda: False)
    result = run(SessionExecutor(ctx), [sessions.ImageBlock(count=3), sessions.ParkMountBlock()])
    assert frames == []
    assert ctx.mount.parked is True
    assert any("unsafe" in line.lower() for line in result.log)


# ---------------------------------------------------------------------------
# SES-170 / SES-230 — validation
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-SES-170")
@pytest.mark.priority("MVP")
def test_tc_ses_170_run_time_ordering_and_placeholder_checks():
    """SES-170: at run time a Plate Solve with no Target before it, or a template's
    placeholder Target, makes the session invalid — nothing is executed."""
    ctx, frames = make_context()
    bad = [sessions.PlateSolveBlock(), sessions.ImageBlock(count=2)]
    result = run(SessionExecutor(ctx), bad)
    assert result.state == RunState.ERROR and frames == []

    placeholder = [sessions.TargetBlock(name="", is_placeholder_target=True)]
    assert any("placeholder" in p for p in preflight(placeholder, ctx))


@pytest.mark.requirement("TC-SES-170")
@pytest.mark.priority("MVP")
def test_tc_ses_170_preflight_reports_missing_equipment():
    """Run pre-flight names every device a block needs but the Pier hasn't connected."""
    ctx = SessionContext(mount=FakeMount())          # no camera, no guider
    blocks = [sessions.TargetBlock(name="M31", ra_deg=1.0, dec_deg=1.0),
              sessions.ImageBlock(count=1), sessions.GuideStartBlock()]
    problems = " ".join(preflight(blocks, ctx))
    assert "camera" in problems and "guider" in problems and "mount" not in problems


@pytest.mark.requirement("TC-SES-230")
@pytest.mark.priority("P2")
def test_tc_ses_230_mosaic_image_block_uses_mosaic_capture():
    """SES-230: an Image block with a mosaic defined runs the mosaic round-robin capture."""
    calls = []

    class FakeMosaicImaging(FakeImaging):
        async def capture_mosaic(self, per_pane, duration, filter_name="", frame_type="Light", **_):
            calls.append((per_pane, duration))
            self.series_done += 6

    class Mosaic:
        panels = [object()] * 3

    block = sessions.ImageBlock(exposure=20.0, count=2)
    block.set_mosaic(Mosaic())
    ctx = SessionContext(camera=object(), mount=FakeMount(), make_imaging=lambda: FakeMosaicImaging([]))
    result = run(SessionExecutor(ctx), [block])
    assert result.state == RunState.COMPLETED
    assert calls == [(2, 20.0)]
    assert result.frames_captured == 6
    assert estimate_frames(build_tree([block])) == 6


# ---------------------------------------------------------------------------
# Scheduler hand-off (SCHED-060)
# ---------------------------------------------------------------------------

def _scheduled_job(frames_ctx=None, blocks=None):
    from galileo.scheduler import ObservatoryScheduler
    region = sessions.SessionRegion("Tonight", scheduler=ObservatoryScheduler())
    for b in blocks or [sessions.ImageBlock(exposure=5.0, count=2)]:
        region.insert_block(b)
    region.run_now()
    return region, region._scheduler, region._job


@pytest.mark.requirement("TC-SCHED-060")
@pytest.mark.priority("MVP")
def test_tc_sched_060_scheduler_runs_a_due_job_through_the_executor():
    """SCHED-060/SES-030: the scheduler fires a due session via the same executor, records its
    frames and log on the job, and a RunOnce job is complete afterwards."""
    _region, scheduler, job = _scheduled_job()
    assert job in scheduler.due_jobs()
    assert job.total_required == 2

    ctx, _frames = make_context()

    async def runner(j):
        return await SessionExecutor(ctx, name=j.name).run(j.sequence.blocks)

    state = asyncio.run(scheduler.run_job(job, runner))
    assert state == "completed"
    assert job.frames_captured == 2 and job.is_complete
    assert job.run_log and scheduler.active_job is None
    assert scheduler.due_jobs() == []
    assert scheduler.reap_completed_jobs() == [job]


@pytest.mark.requirement("TC-SCHED-060")
@pytest.mark.priority("MVP")
def test_tc_sched_060_failed_and_stopped_runs_are_not_refired():
    """A job whose run errored or was stopped keeps its state/log and is not picked up again."""
    for outcome, expected in ((RunState.ERROR, "error"), (RunState.STOPPED, "stopped")):
        _region, scheduler, job = _scheduled_job()

        async def runner(j, outcome=outcome):
            from galileo.session_exec import SessionRunResult
            return SessionRunResult(state=outcome, log=["x"])

        assert asyncio.run(scheduler.run_job(job, runner)) == expected
        assert job.is_complete is False
        assert scheduler.due_jobs() == []


@pytest.mark.requirement("TC-SCHED-060")
@pytest.mark.priority("MVP")
def test_tc_sched_060_repeat_n_times_job_becomes_due_again_until_done():
    from galileo.scheduler import RepeatNTimes
    _region, scheduler, job = _scheduled_job()
    job.completion_condition = RepeatNTimes(2)
    ctx, _ = make_context()

    async def runner(j):
        return await SessionExecutor(ctx).run(j.sequence.blocks)

    assert asyncio.run(scheduler.run_job(job, runner)) == "pending"
    assert not job.is_complete and job in scheduler.due_jobs()
    assert asyncio.run(scheduler.run_job(job, runner)) == "completed"
    assert job.is_complete


# ---------------------------------------------------------------------------
# Run control wired into the Sessions screen
# ---------------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "ses_exec.db")
    from galileo.ui.app_window import AppWindow
    win = AppWindow()
    yield win
    win._window.close()
    db.close()


def _page(window):
    from galileo.observatory import create_observatory, create_pier
    obs = create_observatory("Home", 40.0, 0.0)
    window._select_observatory(obs)
    window._current_pier = create_pier(obs, "Pier-1")
    window._on_pier_changed()
    window._primary_nav.select("planning")
    return window._window.findChildren(sessions.SessionsPageWidget)[0]


def _wait(controller, timeout_s=10.0):
    """Wait for the controller's run(s) to finish, delivering only *their* queued signals.

    Deliberately not ``QApplication.processEvents()``: other test files leave closed-but-alive
    AppWindows whose timers crash the process if the global event loop is pumped."""
    import time
    from PySide6.QtCore import QCoreApplication
    deadline = time.monotonic() + timeout_s
    while controller.is_running() and time.monotonic() < deadline:
        for run in list(controller._runs.values()):
            QCoreApplication.sendPostedEvents(run.thread, 0)
        QCoreApplication.sendPostedEvents(controller, 0)
        time.sleep(0.01)
    assert not controller.is_running(), "session did not finish"


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_run_button_refuses_without_equipment(window):
    """SES-030: Run checks equipment first — an Image block with no camera connected is
    refused with a reason, and nothing is scheduled or started."""
    page = _page(window)
    region = page.sessions_screen.add_session_from_context_menu()
    region._scheduler = page._scheduler_for(region._pier_name)
    region.insert_block(sessions.ImageBlock(count=1))

    problems, _conflicts = page._controller.start_region(region)
    assert any("camera" in p for p in problems)
    assert not region.is_scheduled and not page._controller.is_running()


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_run_button_executes_session_and_completed_session_is_deleted(window, monkeypatch):
    """SES-030/SES-210: Run executes the session's blocks now on a worker thread; on success
    the job completes and the session is deleted (a completed session has nothing left)."""
    from galileo.ui import session_runner
    page = _page(window)
    ctx, frames = make_context()
    monkeypatch.setattr(session_runner, "build_session_context", lambda _w, *a, **k: ctx)

    region = page.sessions_screen.add_session_from_context_menu()
    region._scheduler = page._scheduler_for(region._pier_name)
    region.insert_block(sessions.ImageBlock(exposure=5.0, count=2))

    problems, _ = page._controller.start_region(region)
    assert problems == []
    assert page._controller.is_running(region)
    _wait(page._controller)

    assert len(frames) == 2
    assert region not in page.sessions_screen.visible_sessions


@pytest.mark.requirement("TC-SES-040")
@pytest.mark.priority("MVP")
def test_tc_ses_040_stopped_manual_run_returns_session_to_editable_draft(window, monkeypatch):
    """SES-040/SES-210: stopping a manual Run leaves the session intact and editable again."""
    from galileo.ui import session_runner
    page = _page(window)
    ctx, _frames = make_context(imaging={"delay": 0.5})
    monkeypatch.setattr(session_runner, "build_session_context", lambda _w, *a, **k: ctx)

    region = page.sessions_screen.add_session_from_context_menu()
    region._scheduler = page._scheduler_for(region._pier_name)
    region.insert_block(sessions.ImageBlock(exposure=5.0, count=20))

    page._controller.start_region(region)
    page._controller.stop(region)
    _wait(page._controller)

    assert region in page.sessions_screen.visible_sessions
    assert region.is_scheduled is False and region.is_editable


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_run_does_not_put_the_session_on_the_schedule(window, monkeypatch):
    """SES-030: Run executes the session at once without adding it to the Schedule."""
    from galileo.ui import session_runner
    page = _page(window)
    ctx, frames = make_context(imaging={"delay": 0.2})
    monkeypatch.setattr(session_runner, "build_session_context", lambda _w, *a, **k: ctx)
    region = page.sessions_screen.add_session_from_context_menu()
    region._scheduler = page._scheduler_for(region._pier_name)
    region.insert_block(sessions.ImageBlock(exposure=5.0, count=1))

    problems, conflicts = page._controller.start_region(region)
    assert problems == [] and conflicts == []
    assert page._controller.is_running(region)
    assert not region.is_scheduled and region._scheduler.jobs == []
    _wait(page._controller)
    assert len(frames) == 1 and region._scheduler.jobs == []


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_run_terminates_a_running_scheduled_session(window, monkeypatch):
    """SES-030: Run while a scheduled session is running stops that session and then runs this one."""
    from galileo.ui import session_runner
    page = _page(window)
    ctx, _frames = make_context(imaging={"delay": 0.5})
    monkeypatch.setattr(session_runner, "build_session_context", lambda _w, *a, **k: ctx)
    controller = page._controller

    scheduled = page.sessions_screen.add_session_from_context_menu()
    scheduled._scheduler = page._scheduler_for(scheduled._pier_name)
    scheduled.insert_block(sessions.ImageBlock(exposure=5.0, count=20))
    scheduled.run_now()                                    # on the Schedule, due now
    controller._tick_pier(window._current_pier)
    assert controller.is_running(scheduled) and not controller.run_for(scheduled).manual

    other = page.sessions_screen.add_session_from_context_menu()
    other._scheduler = scheduled._scheduler
    other.insert_block(sessions.ImageBlock(exposure=5.0, count=1))
    problems, _ = controller.start_region(other)
    assert problems == []
    _wait(controller, 20.0)
    for _ in range(200):                                   # the takeover run starts after the first ends
        if not controller.is_running():
            break
        _wait(controller, 1.0)
    assert scheduled._job.run_state == "stopped"
    assert other not in page.sessions_screen.visible_sessions      # it ran to completion and was removed


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_due_scheduled_session_connects_the_pier_devices_first(window, monkeypatch):
    """SES-030: before a scheduled session starts, every device of its Pier is connected — the session is not
    started against whatever happened to be connected (it used to fail with "no connected devices")."""
    from galileo.ui import session_runner
    page = _page(window)
    ctx, _frames = make_context(imaging={"delay": 0.2})
    order: list[str] = []
    monkeypatch.setattr(window, "_connect_all_pier_devices", lambda: order.append("connect"), raising=False)

    def build(_w, *a, **k):
        order.append("context")
        return ctx

    monkeypatch.setattr(session_runner, "build_session_context", build)
    controller = page._controller
    region = page.sessions_screen.add_session_from_context_menu()
    region._scheduler = page._scheduler_for(region._pier_name)
    region.insert_block(sessions.ImageBlock(exposure=5.0, count=1))
    region.run_now()                                       # on the Schedule, due now
    controller._tick_pier(window._current_pier)
    assert order[:2] == ["connect", "context"]             # connected first, then the context is read
    _wait(controller)


@pytest.mark.requirement("TC-SES-030")
@pytest.mark.priority("MVP")
def test_tc_ses_030_next_start_is_prepared_ahead_so_it_begins_on_time(window, monkeypatch):
    """SES-030: a scheduled session that starts soon has its Pier's devices connected ahead of time and a tick armed
    for its exact start (the regular tick is 15 s apart and connecting at the start delayed it further). It does
    not start before its time."""
    import datetime
    from galileo.ui import session_runner
    page = _page(window)
    ctx, _frames = make_context(imaging={"delay": 0.2})
    connects: list[str] = []
    monkeypatch.setattr(window, "_connect_all_pier_devices", lambda: connects.append("connect"), raising=False)
    monkeypatch.setattr(session_runner, "build_session_context", lambda _w, *a, **k: ctx)
    armed: list[int] = []
    from PySide6.QtCore import QTimer
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(lambda ms, fn: armed.append(ms)))
    controller = page._controller
    region = page.sessions_screen.add_session_from_context_menu()
    region._scheduler = page._scheduler_for(region._pier_name)
    region.insert_block(sessions.ImageBlock(exposure=5.0, count=1))
    region.schedule()
    start = datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=10)
    region._job.scheduled_start_utc = start.isoformat()
    controller._tick_pier(window._current_pier)
    assert connects == ["connect"]                          # connected ahead of the start
    assert armed and 5_000 < armed[0] < 15_000              # a tick armed for ~10 s from now
    assert not controller.is_running(region)                # and it has not started early
    controller._tick_pier(window._current_pier)
    assert connects == ["connect"]                          # not connected again for the same job


@pytest.mark.requirement("TC-SES-380")
@pytest.mark.priority("MVP")
def test_tc_ses_380_failed_block_fails_the_session_and_is_reported(tmp_path):
    """SES-380/NOTE-070/HIST-060: a filter that is not on the wheel fails the session, which is
    announced on screen and to the notification channels, and kept in the history with its log."""
    from galileo.bus import get_bus
    from galileo.history import SessionHistory
    from galileo.notices import NoticeEvent
    from galileo.notify import NotificationEvent

    notices = []
    handler = notices.append
    get_bus().subscribe(NoticeEvent, handler)
    try:
        notify = FakeNotify()
        history = SessionHistory(tmp_path / "history.json")
        ctx, _ = make_context(notify_service=notify, history=history)
        blocks = [sessions.ImageBlock(exposure=1.0, count=1, filter="Z"), sessions.ParkMountBlock()]
        result = run(SessionExecutor(ctx, name="VS"), blocks)
    finally:
        get_bus().unsubscribe(NoticeEvent, handler)

    assert result.state == RunState.ERROR and ctx.mount.parked is True
    assert any(n.payload["severity"] == "error" and "not on the wheel" in n.payload["message"] for n in notices)
    assert [e for e, _ in notify.events] == [NotificationEvent.SEQUENCE_ERROR]
    [entry] = SessionHistory(tmp_path / "history.json").list_sessions()       # survives a restart
    assert entry["status"] == "error" and entry["frame_count"] == 0
    outcome = history.get_outcome(entry["name"])
    assert any("not on the wheel" in e for e in outcome["errors"]) and outcome["log"]

    from PySide6 import QtWidgets
    from galileo.ui.history import HistoryPageWidget
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    page = HistoryPageWidget(history=history)
    assert page._session_combo.currentText().startswith("Error: VS")
    assert not page._error.isHidden() and "not on the wheel" in page._error.text()
    assert "not on the wheel" in page._log.toPlainText()


@pytest.mark.requirement("TC-LIB-160")
@pytest.mark.priority("MVP")
def test_tc_lib_160_a_finished_run_makes_library_sessions_for_new_frames(tmp_path):
    """LIB-160: when a run ends, catalogued frames that have no session get one; a run with no frames makes none."""
    from galileo.library.database import db, init_db
    from galileo.library.models import fitsFile, fitsSession

    init_db(tmp_path / "lib160.db")
    try:
        for n, band in enumerate(("Red", "Red", "Blue")):
            fitsFile.create(fitsFileId=f"f{n}", fitsFileName=f"{n}.fits", fitsFileType="LIGHT", fitsFileObject="AG Dra",
                            fitsFileFilter=band, fitsFileExpTime="30.0", fitsFileDate="2026-12-16")

        ctx, _frames = make_context()
        run(SessionExecutor(ctx), [sessions.NotificationBlock(message="nothing imaged")])
        assert not list(fitsSession.select())

        result = run(SessionExecutor(ctx, name="VS"), [sessions.ImageBlock(exposure=30.0, count=1)])
        assert result.state == RunState.COMPLETED
        assert sorted((r.fitsSessionObjectName, r.fitsSessionFilter) for r in fitsSession.select()) == [
            ("AG Dra", "Blue"), ("AG Dra", "Red")]
        assert all(f.fitsFileSession for f in fitsFile.select())
    finally:
        db.close()


@pytest.mark.requirement("TC-SES-040")
@pytest.mark.priority("MVP")
def test_tc_ses_040_stop_interrupts_a_guide_start_still_waiting_to_settle():
    """SES-040: Stop ends a run promptly even while Guide Start is waiting out a long calibration."""
    class SlowGuider:
        cancelled = False

        async def start_guiding(self):
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                SlowGuider.cancelled = True
                raise

        async def stop_guiding(self):
            pass

    async def scenario():
        ctx, _frames = make_context(guider=SlowGuider())
        executor = SessionExecutor(ctx)
        task = asyncio.create_task(executor.run([sessions.GuideStartBlock(), sessions.ImageBlock(count=3)]))
        await asyncio.sleep(0.1)
        executor.stop()
        return await asyncio.wait_for(task, 5)

    result = asyncio.run(scenario())
    assert result.state == RunState.STOPPED and SlowGuider.cancelled and result.frames_captured == 0


@pytest.mark.requirement("TC-SES-120")
@pytest.mark.priority("MVP")
def test_tc_ses_120_double_click_adds_block_to_current_session(window):
    """SES-120: a double-clicked palette block is appended to the session last clicked or added."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from galileo.observatory import create_observatory, create_pier
    from galileo.ui.sessions import SessionsPageWidget

    window._current_pier = create_pier(create_observatory("Click Obs"), "Click Pier")
    page = SessionsPageWidget(window)
    palette = page._palette
    park = next(palette.item(i) for i in range(palette.count()) if palette.item(i).text() == "Park Mount")

    palette.itemDoubleClicked.emit(park)                 # no session yet: nothing to add to
    assert not page.sessions_screen.visible_sessions

    page._add_session_from_menu()
    page._add_session_from_menu()
    first, second = page.sessions_screen.visible_sessions
    palette.itemDoubleClicked.emit(park)
    assert [len(first.blocks), len(second.blocks)] == [0, 1]

    card = page._region_widgets()[0]
    QTest.mouseClick(card._blocks_list.viewport(), Qt.MouseButton.LeftButton)
    palette.itemDoubleClicked.emit(park)
    palette.itemDoubleClicked.emit(park)
    assert [len(first.blocks), len(second.blocks)] == [2, 1]
