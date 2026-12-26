# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Session execution engine (SES-030, SES-040, SES-050, SES-080, SES-170, SES-350).

``SessionExecutor`` runs the ordered, indent-nested action blocks of a Sessions-screen
session (``galileo.ui.sessions``) against real devices. It is the one execution path for
both the session card's Run control and a session fired by the scheduler
(``ObservatoryScheduler.run_job``).

Domain core: no Qt, no direct adapter imports. Every device and service arrives through a
``SessionContext`` — the UI layer fills it from the connected Pier's adapters and supplies
factories for the services that need UI-side wiring (``ImagingService`` with its Library
registrar, the plate solver with its configured executable, ...). Blocks are dispatched by
class name rather than imported, since the block classes live in the UI module; a block
type with no handler here but an async ``execute(context)`` of its own (a plugin block,
``NotificationBlock``) is run through that.

Error policy (SES-080): a failure in a block that only affects *this* block's product (a
bad frame, a failed autofocus, a missing guider) is logged and the session carries on. A
failure in a block the rest of the session depends on (slew to target, plate solve, dome
open, park, meridian flip — see ``_FATAL_BLOCKS``) skips everything but the shutdown blocks, since carrying on would
image the wrong sky or move equipment into an unsafe state.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime
import json
import logging
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from galileo.roof import park_roof_mounts, roof_left_open_message

logger = logging.getLogger(__name__)


class RunState(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    STOPPED = "stopped"
    ERROR = "error"


class SessionBlockError(Exception):
    """A block could not do its job. ``fatal`` ends the run; otherwise it is logged and skipped."""

    def __init__(self, message: str, fatal: bool = True) -> None:
        super().__init__(message)
        self.fatal = fatal


class _Stopped(Exception):
    """Raised inside the run when the user stopped it; never escapes ``run``."""


class _Skipped(Exception):
    """Raised inside a block when the operator skipped it; caught by ``_run_node`` and never escapes it."""


class SkipRefused(Exception):
    """A skip that must not happen; the message says why, in words a person can act on."""


# Blocks whose failure ends the run (see module docstring).
_FATAL_BLOCKS = frozenset({
    "TargetBlock", "PlateSolveBlock", "MeridianFlipBlock", "ParkMountBlock", "UnparkMountBlock",
    "DomeOpenBlock", "ForObjectBlock",
})

# Blocks that still run when the safety monitor reports unsafe conditions — they put equipment
# into a safe state, so skipping them would be the dangerous choice.
_SHUTDOWN_BLOCKS = frozenset({
    "ParkMountBlock", "DomeCloseBlock", "GuideStopBlock", "WarmCameraBlock", "NotificationBlock",
})

_LOOP_BLOCKS = frozenset({"ForFilterBlock", "ForObjectBlock"})

# Device each block type needs connected, for the pre-flight check.
_BLOCK_NEEDS: dict[str, tuple[str, ...]] = {
    "TargetBlock": ("mount",),
    "ImageBlock": ("camera",),
    "FilterChangeBlock": ("filter_wheel",),
    "CoolCameraBlock": ("camera",),
    "WarmCameraBlock": ("camera",),
    "AutofocusBlock": ("camera", "focuser"),
    "PlateSolveBlock": ("camera", "mount"),
    "GuideStartBlock": ("guider",),
    "GuideStopBlock": ("guider",),
    "DitherBlock": ("guider",),
    "FlatCaptureBlock": ("camera",),
    "DarkCaptureBlock": ("camera",),
    "ParkMountBlock": ("mount",),
    "UnparkMountBlock": ("mount",),
    "MeridianFlipBlock": ("mount",),
    "DomeOpenBlock": ("dome",),
    "DomeCloseBlock": ("dome",),
    "DomeSyncBlock": ("dome", "mount"),
    "ForObjectBlock": ("mount",),
}

_DEVICE_LABELS = {
    "camera": "camera", "mount": "mount", "filter_wheel": "filter wheel", "focuser": "focuser",
    "guider": "PHD2 guider", "dome": "dome",
}

COOL_TOLERANCE_C = 1.5
COOL_TIMEOUT_S = 15 * 60.0
_POLL_S = 0.2
MAX_CONSECUTIVE_FRAME_FAILURES = 3


# ---------------------------------------------------------------------------
# Plugin block registry (SES-340, PLUG-020)
# ---------------------------------------------------------------------------

class BlockRegistry:
    """Block types a plugin has registered (``PluginContext.register_instruction_type``).

    A registered class needs only an async ``execute(context)``; ``SessionExecutor`` runs any
    block it has no built-in handler for through that. First registration wins on a name
    clash, so a plugin cannot shadow a built-in block."""

    _instance: BlockRegistry | None = None

    def __init__(self) -> None:
        self._classes: list[type] = []

    @classmethod
    def instance(cls) -> BlockRegistry:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def register(self, block_cls: type) -> None:
        if block_cls not in self._classes:
            self._classes.append(block_cls)

    def available_blocks(self) -> list[type]:
        return list(self._classes)

    def find(self, name: str) -> type | None:
        return next((c for c in self._classes if c.__name__ == name), None)


# ---------------------------------------------------------------------------
# Context, progress, result
# ---------------------------------------------------------------------------

@dataclass
class SessionContext:
    """Everything a running session can touch. Any device may be ``None`` (not connected);
    a block that needs one reports it rather than the run crashing."""
    pier_name: str = ""
    camera: Any = None
    mount: Any = None
    filter_wheel: Any = None
    focuser: Any = None
    rotator: Any = None
    dome: Any = None
    # The Pier's DomeService (slaving / shutter-with-session sync); ``None`` uses ``dome`` directly.
    dome_service: Any = None
    guider: Any = None
    flat_panel: Any = None
    notify_service: Any = None
    # Where each light frame's HFR / star count / guide RMS is recorded (HIST-010); ``None`` records nothing.
    history: Any = None
    observatory: Any = None
    # The Observatory's ``ResourceArbiter`` (OBS-100); ``None`` = no cross-Pier arbitration.
    arbiter: Any = None
    # ``() -> [(pier name, mount or None)]`` for every mount under the roof (SAFE-110); ``None`` = just this one.
    roof_mounts: Callable[[], list] | None = None
    location: Any = None
    max_well_depth: int | None = None
    # True while conditions are safe; ``None`` means no safety monitor is configured.
    is_safe: Callable[[], bool] | None = None
    # Factories for services that need UI-side wiring. Each returns a ready-to-use service.
    make_imaging: Callable[[], Any] | None = None           # -> ImagingService
    make_autofocus: Callable[[], Any] | None = None          # -> AutofocusService
    make_solve_workflow: Callable[[], Any] | None = None     # -> SolveWorkflow
    make_calibration: Callable[[], Any] | None = None        # -> CalibrationService
    # Applies the saved focus offset between two filters (FOC-060), if the Pier has any.
    apply_filter_focus_offset: Callable[[str | None, str], Awaitable[None]] | None = None


@dataclass
class SessionProgress:
    """A snapshot for the UI (SES-050, SES-350)."""
    state: RunState = RunState.IDLE
    block: Any = None            # the block executing now, if any
    block_index: int = 0         # 1-based position of that block in the session
    block_total: int = 0
    frames_done: int = 0
    frames_total: int = 0
    message: str = ""


@dataclass
class SessionRunResult:
    state: RunState
    frames_captured: int = 0
    log: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    started_utc: str = ""
    ended_utc: str = ""

    @property
    def succeeded(self) -> bool:
        return self.state == RunState.COMPLETED


# ---------------------------------------------------------------------------
# Block tree (indent -> nesting)
# ---------------------------------------------------------------------------

@dataclass
class _Node:
    block: Any
    index: int                       # 1-based position in the flat session
    children: list[_Node] = field(default_factory=list)


def build_tree(blocks: list) -> list[_Node]:
    """Turn the flat, indent-annotated block list into a tree: a block indented deeper than
    the block above it is that block's child (the Sessions model only allows this under a loop)."""
    roots: list[_Node] = []
    stack: list[tuple[int, _Node]] = []
    for i, block in enumerate(blocks, start=1):
        node = _Node(block, i)
        indent = getattr(block, "indent", 0)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        (stack[-1][1].children if stack else roots).append(node)
        stack.append((indent, node))
    return roots


def _loop_passes(block: Any) -> int:
    name = type(block).__name__
    if name == "ForFilterBlock":
        return max(1, len(block.filters))
    if name == "ForObjectBlock":
        return len(block.objects)
    return 1


def estimate_frames(nodes: list[_Node]) -> int:
    """How many exposures running *nodes* will take, for the progress display."""
    total = 0
    for node in nodes:
        block = node.block
        name = type(block).__name__
        if name == "ImageBlock":
            panes = len(block.mosaic.panels) if getattr(block, "has_mosaic", False) else 1
            total += max(1, int(block.count)) * panes
        elif name == "DarkCaptureBlock":
            total += len(block.exposures)
        total += estimate_frames(node.children) * _loop_passes(block) if name in _LOOP_BLOCKS else 0
    return total


def validate_blocks(blocks: list) -> list[str]:
    """Run-time ordering check (SES-170): problems that make the session invalid, as messages."""
    problems: list[str] = []
    seen_target = False
    for i, block in enumerate(blocks, start=1):
        name = type(block).__name__
        if name in ("TargetBlock", "ForObjectBlock"):
            seen_target = True
            if name == "TargetBlock" and getattr(block, "is_placeholder_target", False):
                problems.append(f"Block {i} (Target) is a template placeholder — choose a real target.")
        elif name == "PlateSolveBlock" and not seen_target:
            problems.append(f"Block {i} (Plate Solve) needs a Target block before it.")
        elif name == "ForFilterBlock" and not block.filters:
            problems.append(f"Block {i} (FOR Filter) has no filters listed.")
        elif name == "ForObjectBlock" and not block.objects:
            problems.append(f"Block {i} (FOR Object) has no objects listed.")
    return problems


def preflight(blocks: list, context: SessionContext) -> list[str]:
    """Everything wrong with running *blocks* against *context*, as user-readable messages:
    ordering problems plus equipment that a block needs but isn't connected. Empty = good to go."""
    problems = validate_blocks(blocks)
    missing: dict[str, set[str]] = {}
    for block in blocks:
        name = type(block).__name__
        for device in _BLOCK_NEEDS.get(name, ()):
            if getattr(context, device, None) is None:
                missing.setdefault(device, set()).add(getattr(block, "label", name))
    for device, labels in missing.items():
        problems.append(f"No {_DEVICE_LABELS.get(device, device)} connected (needed by: {', '.join(sorted(labels))}).")
    return problems


# ---------------------------------------------------------------------------
# Reporting failures
# ---------------------------------------------------------------------------

def _post_error(name: str, message: str, pier_name: str) -> None:
    """The on-screen panel for a session error (NOTE-070)."""
    from galileo.notices import ERROR, post_notice
    post_notice("session.error", "Session error", f"{name or 'Session'}: {message}", ERROR, pier=pier_name)


def _history_name(history: Any, name: str) -> str:
    base = f"{name or 'Session'} — {datetime.datetime.now().astimezone():%Y-%m-%d %H:%M}"
    taken = {s["name"] for s in history.list_sessions()}
    unique, number = base, 1
    while unique in taken:
        number += 1
        unique = f"{base} ({number})"
    return unique


def session_definition(name: str, blocks: list, *, pier_name: str = "", camera_slot: str = "primary",
                       session_type: str = "Normal") -> dict | None:
    """What a run was asked to do, in the saved-session block encoding, so History can requeue it (HIST-070).
    ``None`` if a block cannot be written down; never raises."""
    try:
        encoded = [{**dataclasses.asdict(b), "_type": type(b).__name__} for b in blocks]
        json.dumps(encoded)
    except (TypeError, ValueError):
        logger.warning("Session %r cannot be kept for requeueing", name, exc_info=True)
        return None
    return {"name": name, "pier_name": pier_name, "camera_slot": camera_slot,
            "session_type": str(session_type), "blocks": encoded}


def report_not_started(context: SessionContext, name: str, problems: list[str], *, notify: bool = False,
                       definition: dict | None = None) -> None:
    """A session that could not even start: show it on screen and keep it in the history. With *notify* (an
    unattended, scheduled start) the Observatory's notification channels are told too. Never raises."""
    detail = "Could not start: " + "; ".join(problems)
    try:
        _post_error(name, detail, context.pier_name)
        if context.history is not None:
            context.history.start_session(_history_name(context.history, name), definition=definition)
            context.history.set_outcome("error", [detail], [detail])
            context.history.end_session()
        service = context.notify_service
        if notify and service is not None:
            from galileo.notify import NotificationEvent
            # On its own thread: an e-mail server can take seconds, and the caller is the UI thread.
            threading.Thread(target=lambda: asyncio.run(service.emit(
                NotificationEvent.SEQUENCE_ERROR, f"Session {name!r}: {detail}")), daemon=True).start()
    except Exception:
        logger.exception("Could not report that session %r did not start", name)


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------

class SessionExecutor:
    """Runs one session's blocks. Control methods (``stop``, ``pause``, ``resume``) are safe to
    call from any thread; ``run`` is a coroutine on whichever loop the caller provides."""

    def __init__(
        self,
        context: SessionContext,
        on_progress: Callable[[SessionProgress], None] | None = None,
        name: str = "",
        camera_slot: str = "primary",
        session_type: str = "Normal",
    ) -> None:
        self.context = context
        self.name = name
        self.camera_slot = camera_slot
        self.session_type = session_type
        self._definition: dict | None = None
        self._on_progress = on_progress
        self.state = RunState.IDLE
        self.log: list[str] = []
        self.errors: list[str] = []
        self.frames_captured = 0
        self._frames_total = 0
        self._guiding_wanted = False           # a Guide Start block has run, with no Guide Stop since
        self._captured_ids: list = []          # Library ids of the frames this run has filed, for a Stack block
        self._block_total = 0
        self._current_block: Any = None
        self._current_index = 0
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self._skip = threading.Event()          # the operator asked to skip the current (or, between blocks, the next) block
        self._loop: asyncio.AbstractEventLoop | None = None
        self._active_services: list[Any] = []   # whatever is mid-run and can be asked to stop
        # Run-scoped state the blocks share.
        self.target: tuple[str, float, float] | None = None   # (name, ra_deg, dec_deg), J2000
        self.current_filter: str | None = None
        self._unsafe_logged = False
        self._roof_left_open = False
        self.stop_reason = ""
        self._history_started = False
        self._failed_blocks: list[str] = []      # "<block> failed: <why>" for each block that did not do its work
        self._shutdown_only = False              # an essential block failed: only the shutdown blocks still run

    def set_progress_callback(self, callback: Callable[[SessionProgress], None] | None) -> None:
        """Where progress snapshots go; called on whichever thread is running the session."""
        self._on_progress = callback

    # --- Control ------------------------------------------------------------

    def stop(self, reason: str = "") -> None:
        """End the run (``reason="safety"`` for a protective stop, which then owns the roof): ask whatever is in progress to stop, abort the camera and mount, and
        have ``run`` return a ``STOPPED`` result. Safe from any thread."""
        if reason:
            self.stop_reason = reason
        if self._stop.is_set():
            return
        self._stop.set()
        self._resume.set()
        for service in list(self._active_services):
            for method in ("request_stop", "cancel", "stop"):
                fn = getattr(service, method, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        logger.debug("Could not ask %r to stop", service, exc_info=True)
                    break
        loop = self._loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(self._abort_hardware(), loop)

    def pause(self) -> None:
        """Hold before the next block or frame (a frame already exposing finishes)."""
        if self.state == RunState.RUNNING:
            self._resume.clear()
            self._set_state(RunState.PAUSED, "Paused — will hold before the next block or frame.")

    def resume(self) -> None:
        if self.state == RunState.PAUSED:
            self._set_state(RunState.RUNNING, "Resumed.")
            self._resume.set()

    def skip(self) -> str:
        """Skip the block that is running — or, between blocks or while paused, the next one — and carry on with the
        one after it (CSURF-360). What is in flight is ended exactly as Stop ends it (the exposure is aborted, the
        slew halted, the running service asked to stop), so devices are left as a stopped block leaves them; the run
        itself continues. Shutdown blocks (park, dome close, stop guiding, warm the camera, notify) put the equipment
        in a safe state and are never skipped. Returns the display text of the block being skipped; safe from any
        thread. Raises :class:`SkipRefused` when there is nothing to skip."""
        if self.state not in (RunState.RUNNING, RunState.PAUSED) or self._stop.is_set():
            raise SkipRefused("no session is running")
        block = self._current_block
        name = type(block).__name__ if block is not None else ""
        label = getattr(block, "display_text", name) if block is not None else "the next block"
        if name in _SHUTDOWN_BLOCKS:
            raise SkipRefused(f"{label} puts the equipment in a safe state, so it cannot be skipped")
        if self._skip.is_set():
            raise SkipRefused("a skip is already under way")
        self._skip.set()
        self._record(f"Skip requested: {label}")
        for service in list(self._active_services):
            for method in ("request_stop", "cancel", "stop"):
                fn = getattr(service, method, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        logger.debug("Could not ask %r to stop for a skip", service, exc_info=True)
                    break
        loop = self._loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(self._abort_hardware(), loop)
        return label

    @property
    def is_stopping(self) -> bool:
        return self._stop.is_set()

    async def _abort_hardware(self) -> None:
        ctx = self.context
        for device, method in ((ctx.camera, "abort_exposure"), (ctx.mount, "abort_slew")):
            if device is None:
                continue
            try:
                await getattr(device, method)()
            except Exception:
                logger.debug("%s failed while stopping a session", method, exc_info=True)

    # --- Reporting ----------------------------------------------------------

    def _emit(self, message: str = "") -> None:
        if self._on_progress is None:
            return
        try:
            self._on_progress(SessionProgress(
                state=self.state, block=self._current_block, block_index=self._current_index,
                block_total=self._block_total, frames_done=self.frames_captured,
                frames_total=self._frames_total, message=message,
            ))
        except Exception:
            logger.exception("Session progress callback raised")

    def _set_state(self, state: RunState, message: str = "") -> None:
        self.state = state
        if message:
            self._record(message)
        self._emit(message)

    def _record(self, message: str, error: bool = False) -> None:
        stamp = datetime.datetime.now(datetime.UTC).strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self.log.append(line)
        if error:
            self.errors.append(message)
            logger.warning("Session %r: %s", self.name, message)
            _post_error(self.name, message, self.context.pier_name)
        else:
            logger.info("Session %r: %s", self.name, message)

    # --- Run ----------------------------------------------------------------

    async def run(self, blocks: list) -> SessionRunResult:
        """Execute *blocks* start to finish and report how it ended. Never raises for a block
        failure — that is the result's ``state``/``errors``. While it runs, the process-wide busy
        signal is set so a bulk apply of replicated settings can wait for it (REPL-060)."""
        from galileo.replication.busy import get_session_busy
        with get_session_busy().running():
            return await self._run(blocks)

    async def _run(self, blocks: list) -> SessionRunResult:
        self._loop = asyncio.get_running_loop()
        blocks = list(blocks)
        self._definition = session_definition(
            self.name, blocks, pier_name=self.context.pier_name, camera_slot=self.camera_slot,
            session_type=self.session_type)     # as asked for, before anything runs
        tree = build_tree(blocks)
        self._block_total = len(blocks)
        self._frames_total = estimate_frames(tree)
        started = datetime.datetime.now(datetime.UTC).isoformat()
        self._set_state(RunState.RUNNING, f"Session {self.name!r} started ({len(blocks)} block(s)).")
        arbiter = self.context.arbiter
        if arbiter is not None:
            arbiter.begin_activity(self.context.pier_name, "dome", "imaging")   # OBS-100
        try:
            problems = validate_blocks(blocks)
            if problems:
                raise SessionBlockError("; ".join(problems))
            await self._dome_session_sync(start=True)
            await self._run_nodes(tree)
            if self._stop.is_set():
                raise _Stopped
            self._current_block = None
            self._set_state(RunState.COMPLETED, f"Session {self.name!r} completed — {self.frames_captured} frame(s) captured.")
        except _Stopped:
            self._current_block = None
            self._set_state(RunState.STOPPED, "Session stopped for safety." if self.stop_reason == "safety"
                            else "Session stopped by the user.")
        except SessionBlockError as exc:
            self._set_state(RunState.ERROR)
            self._record(f"Session ended: {exc}", error=True)
            self._emit(str(exc))
        except asyncio.CancelledError:
            self._set_state(RunState.STOPPED, "Session cancelled.")
            raise
        except Exception as exc:
            logger.exception("Session %r failed unexpectedly", self.name)
            self._set_state(RunState.ERROR)
            self._record(f"Unexpected error: {exc}", error=True)
            self._emit(str(exc))
        if self.stop_reason != "safety":       # a protective stop parks and closes itself (SAFE-150)
            await self._dome_session_sync(start=False)
        if self.state == RunState.COMPLETED and (self._unsafe_logged or self._roof_left_open):
            # Not "completed": a completed session is removed (SES-210), and this one did not do its work.
            reason = "unsafe conditions skipped blocks" if self._unsafe_logged else "the roof was left open"
            self._set_state(RunState.ERROR)
            self._record(f"Session ended: {reason}.", error=True)
        if self.state == RunState.COMPLETED and self._failed_blocks:
            # The rest of the session ran, but it did not do what it was asked to: a failure, so the session is kept.
            count = len(self._failed_blocks)
            self._set_state(RunState.ERROR)
            self._record(f"Session ended: {count} block{'s' if count != 1 else ''} failed. "
                         f"First: {self._failed_blocks[0]}", error=True)
        if arbiter is not None:
            arbiter.end_activity(self.context.pier_name, "dome")
        if self.state == RunState.ERROR and self.context.history is not None:
            try:                                  # HIST-060: a failed run is kept, with its log, frames or not
                self._start_history()
                self.context.history.set_outcome("error", list(self.errors), list(self.log))
            except Exception:
                logger.exception("Could not record the failed session in the history")
        if self._history_started:
            try:
                self.context.history.end_session()
            except Exception:
                logger.exception("Could not save the session history")
        if self.frames_captured:
            await asyncio.to_thread(self._create_library_sessions)
        await self._notify_outcome()
        return SessionRunResult(
            state=self.state, frames_captured=self.frames_captured, log=list(self.log),
            errors=list(self.errors), started_utc=started,
            ended_utc=datetime.datetime.now(datetime.UTC).isoformat(),
        )

    async def _dome_session_sync(self, start: bool) -> None:
        """DOME-020: open the shutter at session start / close and park at its end, only when
        the operator enabled "open/close with sessions" on the Dome page. A failure is logged
        and never ends the run."""
        service = self.context.dome_service
        if service is None or not service.sequence_sync_enabled:
            return
        try:
            if start:
                await service.on_sequence_start()
            else:
                await self._arbitrate_dome("close")      # not while another Pier is imaging under it
                await self._park_before_closing()        # SAFE-110
                await service.on_sequence_end()
        except Exception as exc:
            self._record(f"Dome {'open' if start else 'close/park'} with the session failed: {exc}", error=True)

    async def _notify_outcome(self) -> None:
        """NOTIF-010: tell the Observatory's channels how the session ended."""
        service = self.context.notify_service
        if service is None or self.state == RunState.STOPPED:
            return
        try:
            from galileo.notify import NotificationEvent
            if self.state == RunState.COMPLETED:
                await service.emit(NotificationEvent.SEQUENCE_COMPLETE, f"Session {self.name!r} completed.")
            else:
                detail = self.errors[-1] if self.errors else "unknown error"
                await service.emit(NotificationEvent.SEQUENCE_ERROR, f"Session {self.name!r} failed: {detail}")
        except Exception:
            logger.exception("Could not send the session outcome notification")

    async def _checkpoint(self, skippable: bool = False) -> None:
        """Between blocks and frames: honour Stop and Pause. A block's own checkpoints (``skippable``) also honour a
        skip; the boundary ones leave it for the next block to take (``_run_node``)."""
        if skippable and self._skip.is_set():
            raise _Skipped
        while not self._resume.is_set():  # noqa: ASYNC110 -- polls a flag set from another thread
            await asyncio.sleep(_POLL_S)
        if self._stop.is_set():
            raise _Stopped
        if skippable and self._skip.is_set():
            raise _Skipped

    async def _run_nodes(self, nodes: list[_Node]) -> None:
        for node in nodes:
            await self._checkpoint()
            await self._run_node(node)

    def _unsafe(self) -> bool:
        check = self.context.is_safe
        if check is None:
            return False
        try:
            return not check()
        except Exception:
            logger.exception("Safety check failed; treating conditions as unsafe")
            return True

    async def _run_node(self, node: _Node) -> None:
        block = node.block
        name = type(block).__name__
        label = getattr(block, "display_text", name)
        self._current_block, self._current_index = block, node.index
        if name not in _SHUTDOWN_BLOCKS and self._unsafe():
            await self._checkpoint()      # a run held for the weather waits here, and is judged again on resume
        if name not in _SHUTDOWN_BLOCKS and self._unsafe():
            if not self._unsafe_logged:
                self._unsafe_logged = True
                self._record("Conditions are unsafe — skipping everything except shutdown blocks.", error=True)
                await self._notify_unsafe()
            self._emit(f"Skipped (unsafe): {label}")
            return
        if self._shutdown_only and name not in _SHUTDOWN_BLOCKS:
            if name in _LOOP_BLOCKS:
                await self._run_nodes(node.children)      # a shutdown block may be nested in it
            else:
                self._emit(f"Skipped (session failed): {label}")
            return
        if self._skip.is_set() and name not in _SHUTDOWN_BLOCKS:     # asked between blocks or while paused: this one
            self._skip.clear()
            self._record(f"Skipped block {node.index}/{self._block_total}: {label}")
            self._emit(f"Skipped: {label}")
            return
        self._record(f"Block {node.index}/{self._block_total}: {label}")
        self._emit(label)
        try:
            if name in _LOOP_BLOCKS:
                await self._run_loop(node)
            else:
                await self._dispatch(block)
            if self._skip.is_set() and name not in _LOOP_BLOCKS:      # asked as it finished: nothing left to skip
                self._skip.clear()
        except (_Stopped, asyncio.CancelledError):
            raise
        except _Skipped:
            self._skip.clear()
            self._record(f"Skipped: {label}")
            self._emit(f"Skipped: {label}")
        except Exception as exc:
            if self._stop.is_set():
                raise _Stopped from exc
            if self._skip.is_set():                                   # the abort that ended the block made it fail
                self._skip.clear()
                self._record(f"Skipped: {label} ({exc})")
                self._emit(f"Skipped: {label}")
                return
            if name in _FATAL_BLOCKS and getattr(exc, "fatal", True):
                # Carrying on would image the wrong sky or move equipment unsafely, but the equipment must
                # still be put away: skip to the shutdown blocks rather than ending here (SES-380).
                self._shutdown_only = True
                self._failed_blocks.append(f"{label} failed: {exc}")
                self._record(f"{label} failed: {exc} — skipping everything except shutdown blocks.", error=True)
                return
            self._failed_blocks.append(f"{label} failed: {exc}")
            self._record(f"{label} failed: {exc} — continuing.", error=True)

    async def _notify_urgent(self, message: str) -> None:
        """A safety alert that must reach the operator now, not just the session log."""
        service = self.context.notify_service
        if service is None:
            return
        try:
            from galileo.notify import NotificationEvent
            await service.emit(NotificationEvent.SAFETY_ABORT, message)
        except Exception:
            logger.exception("Could not send a safety alert")

    async def _notify_unsafe(self) -> None:
        service = self.context.notify_service
        if service is None:
            return
        try:
            from galileo.notify import NotificationEvent
            await service.emit(NotificationEvent.SAFETY_ABORT, f"Session {self.name!r}: unsafe conditions.")
        except Exception:
            logger.exception("Could not send the unsafe-conditions notification")

    async def _dispatch(self, block: Any) -> None:
        handler = getattr(self, f"_do_{type(block).__name__}", None)
        if handler is not None:
            await handler(block)
            return
        execute = getattr(block, "execute", None)
        if execute is None:
            raise SessionBlockError(f"{type(block).__name__} has no execution behavior", fatal=False)
        await execute(self.context)

    # --- Helpers ------------------------------------------------------------

    def _need(self, device: str) -> Any:
        obj = getattr(self.context, device, None)
        if obj is None:
            raise SessionBlockError(f"no {_DEVICE_LABELS.get(device, device)} connected")
        return obj

    def _make(self, factory_name: str, what: str) -> Any:
        factory = getattr(self.context, factory_name, None)
        if factory is None:
            raise SessionBlockError(f"{what} is not available in this environment", fatal=False)
        return factory()

    async def _run_tracked(self, service: Any, coro: Awaitable) -> Any:
        """Await *coro* while *service* is registered as stoppable."""
        self._active_services.append(service)
        try:
            return await coro
        finally:
            self._active_services.remove(service)

    async def _slew(self, name: str, ra_deg: float, dec_deg: float) -> None:
        """Slew to a J2000 position and start tracking it at the right rate."""
        from galileo.tracking import resume_tracking, wait_for_slew
        mount = self._need("mount")
        send_ra, send_dec = ra_deg, dec_deg
        status = await mount.get_status() or {}
        if status.get("equatorial_system") != "J2000":
            from galileo.planning.star_atlas import julian_date, precess_from_j2000
            jd = julian_date(datetime.datetime.now(datetime.UTC).replace(tzinfo=None))
            send_ra, send_dec = (float(v) for v in precess_from_j2000(ra_deg, dec_deg, jd))
        await mount.slew_to_coordinates(send_ra, send_dec)
        if not await wait_for_slew(mount):
            raise SessionBlockError(f"mount did not finish slewing to {name or 'the target'}")
        await resume_tracking(mount, name)
        self.target = (name, ra_deg, dec_deg)
        self._record(f"On target {name or '(unnamed)'} (RA {ra_deg / 15.0:.4f}h, Dec {dec_deg:+.4f}°).")

    async def _select_filter(self, name: str | None) -> None:
        """Move the wheel to *name* (no-op when empty, already there, or no wheel is fitted)."""
        if not name or name == self.current_filter:
            return
        wheel = self.context.filter_wheel
        if wheel is None:
            self._record(f"No filter wheel — taking frames as {name!r} without moving one.")
            self.current_filter = name
            return
        names = [str(n) for n in (getattr(wheel, "filter_names", None) or [])]
        lookup = {n.lower(): i for i, n in enumerate(names)}
        if name.lower() not in lookup:
            raise SessionBlockError(f"filter {name!r} is not on the wheel ({', '.join(names) or 'no filters known'})")
        position = getattr(wheel, "position", None)
        previous = names[position] if isinstance(position, int) and 0 <= position < len(names) else self.current_filter
        await wheel.move_to(lookup[name.lower()])
        self.current_filter = names[lookup[name.lower()]]
        offset = self.context.apply_filter_focus_offset
        if offset is not None:
            try:
                await offset(previous, self.current_filter)
            except Exception as exc:
                self._record(f"Could not apply the focus offset for {name!r}: {exc}", error=True)

    def _new_imaging(self) -> Any:
        svc = self._make("make_imaging", "Image capture")
        if self.target is not None:
            svc.object_name = self.target[0]
        return svc

    async def _expose(self, svc: Any, exposure: float, filter_name: str, frame_type: str,
                      gain: int | None = None, offset: int | None = None) -> bool:
        """One frame through *svc*; ``False`` if it failed (logged) rather than raising, so a bad
        frame never ends the session (SES-080)."""
        svc.gain, svc.offset = gain or 0, offset or 0
        try:
            await self._run_tracked(svc, svc.capture_series(1, exposure, filter_name, frame_type))
        except Exception as exc:
            if self._stop.is_set():
                raise _Stopped from exc
            self._record(f"Frame failed: {exc}", error=True)
            return False
        self.frames_captured += 1
        self._captured_ids += getattr(svc, "library_ids", None) or []
        if frame_type.lower().startswith("light"):
            await self._record_history(svc)
        self._emit(f"Frame {self.frames_captured} of {self._frames_total}")
        return True

    async def _record_history(self, svc: Any) -> None:
        """HIST-010: log the frame just taken (HFR, stars, guide RMS) to the session history. A
        failure here is logged and never costs the session a frame."""
        history = self.context.history
        frame = getattr(svc, "current_frame", None)
        if history is None or frame is None:
            return
        try:
            from galileo.core.compute import run_cpu
            from galileo.star_measure import measure_stars
            options = getattr(svc, "measure_options", None)
            measured = await run_cpu(measure_stars, frame, **(options() if callable(options) else {}))
            rms_ra = rms_dec = 0.0
            if self.context.guider is not None:
                try:
                    rms = self.context.guider.get_rms()
                    rms_ra, rms_dec = float(rms.get("ra") or 0.0), float(rms.get("dec") or 0.0)
                except Exception:
                    logger.debug("Guide RMS unavailable for the session history", exc_info=True)
            self._start_history()
            history.record_frame(datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                                 measured.hfr, measured.stars_detected, rms_ra, rms_dec)
        except Exception:
            logger.exception("Could not record the frame in the session history")

    def _create_library_sessions(self) -> None:
        """LIB-160: once a run ends, however it ended, its new frames become Library sessions, which is what the
        Library and variable-star analysis list. A failure is logged and never changes the run's outcome."""
        try:
            from galileo.library.registrar import LibraryRegistrar
            made = LibraryRegistrar().create_new_sessions()
            logger.info("Session %r: %d Library session(s) created for new frames.", self.name, made)
        except Exception:
            logger.exception("Could not create Library sessions for the new frames")

    def _start_history(self) -> None:
        """Open this run's history entry, once, under a name no earlier run has."""
        if not self._history_started:
            self.context.history.start_session(_history_name(self.context.history, self.name),
                                               definition=self._definition)
            self._history_started = True

    # --- Block handlers -----------------------------------------------------

    async def _do_TargetBlock(self, block: Any) -> None:
        if getattr(block, "is_placeholder_target", False):
            raise SessionBlockError("target is a template placeholder")
        await self._slew(block.name, block.ra_deg, block.dec_deg)

    async def _do_FilterChangeBlock(self, block: Any) -> None:
        self._need("filter_wheel")
        await self._select_filter(block.filter)

    async def _do_CoolCameraBlock(self, block: Any) -> None:
        camera = self._need("camera")
        await camera.set_temperature(block.setpoint_c)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + COOL_TIMEOUT_S
        while loop.time() < deadline:
            await self._checkpoint(skippable=True)
            try:
                temp = float(camera.get_temperature())
            except Exception:
                self._record("Camera does not report its temperature; not waiting for it to cool.")
                return
            self._emit(f"Cooling: {temp:.1f}°C → {block.setpoint_c:g}°C")
            if abs(temp - block.setpoint_c) <= COOL_TOLERANCE_C:
                self._record(f"Camera at {temp:.1f}°C.")
                return
            await asyncio.sleep(2.0)
        raise SessionBlockError(f"camera did not reach {block.setpoint_c:g}°C within {COOL_TIMEOUT_S / 60:.0f} min", fatal=False)

    async def _do_WarmCameraBlock(self, block: Any) -> None:
        await self._need("camera").warm_up()

    async def _do_AutofocusBlock(self, block: Any) -> None:
        self._need("camera"), self._need("focuser")
        await self._select_filter(block.filter)
        service = self._make("make_autofocus", "Autofocus")
        result = await self._run_tracked(service, service.run())
        if self._stop.is_set():
            raise _Stopped
        if not result.success:
            raise SessionBlockError(f"autofocus failed: {result.failure_reason or 'no reason given'}", fatal=False)
        self._record(f"Autofocus complete — best position {result.best_position}.")

    async def _do_PlateSolveBlock(self, block: Any) -> None:
        if self.target is None:
            raise SessionBlockError("no target to solve against")
        from galileo.platesolve import SolveAction, SolveSettings
        workflow = self._make("make_solve_workflow", "Plate solving")
        workflow.set_target(self.target[1], self.target[2], self.target[0])
        settings = SolveSettings(action=SolveAction.SLEW_TO_TARGET)
        results = await self._run_tracked(workflow, workflow.capture_and_solve(settings))
        if self._stop.is_set():
            raise _Stopped
        if not results or not results[-1].success:
            reason = results[-1].failure_reason if results else "no solve attempted"
            raise SessionBlockError(f"plate solve failed: {reason}")
        self._record("Plate solved and centred on the target.")

    async def _do_GuideStartBlock(self, block: Any) -> None:
        guider = self._need("guider")
        if block.calibrate and hasattr(guider, "clear_calibration"):
            await asyncio.wrap_future(guider.clear_calibration())
        await self._start_guiding(guider)
        self._guiding_wanted = True

    async def _start_guiding(self, guider: Any) -> None:
        """Start guiding and wait for it, in a way Stop and Skip can interrupt: a calibration takes minutes."""
        task = asyncio.ensure_future(guider.start_guiding())
        loop = asyncio.get_running_loop()

        class _Canceller:
            def cancel(self) -> None:
                loop.call_soon_threadsafe(task.cancel)

        try:
            await self._run_tracked(_Canceller(), task)
        except asyncio.CancelledError:
            if self._stop.is_set():
                raise _Stopped from None
            if self._skip.is_set():
                raise _Skipped from None
            raise

    async def _do_GuideStopBlock(self, block: Any) -> None:
        await self._need("guider").stop_guiding()
        self._guiding_wanted = False

    async def _do_DitherBlock(self, block: Any) -> None:
        await self._need("guider").dither()

    async def _do_ImageBlock(self, block: Any) -> None:
        self._need("camera")
        await self._select_filter(block.filter)
        filter_name = self.current_filter or ""
        svc = self._new_imaging()
        if block.has_mosaic:
            await self._capture_mosaic(svc, block, filter_name)
            return
        failures = 0
        for i in range(1, int(block.count) + 1):
            await self._checkpoint(skippable=True)
            ok = await self._expose(svc, block.exposure, filter_name, block.frame_type, block.gain, block.offset)
            failures = 0 if ok else failures + 1
            if failures >= MAX_CONSECUTIVE_FRAME_FAILURES:
                raise SessionBlockError(
                    f"giving up after {failures} failed frames in a row ({i - failures} of {block.count} captured)",
                    fatal=False)

    async def _capture_mosaic(self, svc: Any, block: Any, filter_name: str) -> None:
        """SES-230: a mosaic Image block follows the mosaic round-robin capture model."""
        svc.active_mosaic = block.mosaic
        svc._mount = self._need("mount")
        svc.gain, svc.offset = block.gain or 0, block.offset or 0
        before = svc.series_done
        try:
            await self._run_tracked(svc, svc.capture_mosaic(int(block.count), block.exposure, filter_name, block.frame_type))
        except Exception as exc:
            if self._stop.is_set():
                raise _Stopped from exc
            raise
        finally:
            self.frames_captured += max(0, svc.series_done - before)
            self._captured_ids += getattr(svc, "library_ids", None) or []
            self._emit()
        if self._stop.is_set():
            raise _Stopped

    async def _do_DarkCaptureBlock(self, block: Any) -> None:
        self._need("camera")
        await self._select_filter(block.filter)
        svc = self._new_imaging()
        panel = self.context.flat_panel if getattr(block, "close_cover", False) else None
        if panel is not None:
            from galileo.calibration import has_dust_cover
            if not await has_dust_cover(panel):
                panel = None
        if getattr(block, "close_cover", False) and panel is None:
            self._record("Close Cover: no dust cover / flip-flat panel connected; continuing without.")
        if panel is not None:
            await panel.close_cover()
        try:
            for exposure in block.exposures:
                await self._checkpoint(skippable=True)
                await self._expose(svc, exposure, block.filter or self.current_filter or "", "Dark")
        finally:
            if panel is not None:
                try:
                    await panel.open_cover()
                except Exception as exc:   # don't mask the run's own outcome
                    logger.warning("Could not reopen the cover after darks: %s", exc)

    async def _do_FlatCaptureBlock(self, block: Any) -> None:
        from galileo.exceptions import FlatCalibrationError
        self._need("camera")
        sky = block.method == "Sky Flats"
        if not sky and block.method not in ("Flat Panel", "Observatory Panel"):
            raise SessionBlockError(f"Unknown flat method {block.method!r}", fatal=False)
        if not self.context.max_well_depth:
            raise SessionBlockError(
                f"{block.method} needs the camera's Max Well Depth set on Equipment > Camera", fatal=False)
        if block.method == "Flat Panel" and self.context.flat_panel is None:
            raise SessionBlockError("Flat Panel flats need a connected flat panel (Equipment > Flat Panel)", fatal=False)
        service = self._make("make_calibration", "Flat capture")
        filters = None if block.filter == "All" else [block.filter]
        if sky:
            run = service.run_sky_flats_all_filters(
                filters, block.count, self.context.max_well_depth, location=self.context.location,
                measure=block.adu_method, exposure_s=block.exposure or None,
                exposure_increment_s=block.exposure_increment,
            )
        else:   # CAL-090: panel / dome-screen flats converge exposure (and panel brightness) to the target ADU
            run = service.run_panel_flats_all_filters(
                block.method, filters, block.count, self.context.max_well_depth,
                measure=block.adu_method, exposure_s=block.exposure or None,
                exposure_increment_s=block.exposure_increment,
            )
        try:
            results = await self._run_tracked(service, run)
        except FlatCalibrationError as exc:   # CAL-050: target ADU unreachable
            raise SessionBlockError(str(exc), fatal=False) from exc
        got = sum(r.frames_captured for r in results)
        self.frames_captured += got
        if self._stop.is_set():
            raise _Stopped
        self._record(f"Flats done — {got} frame(s).")

    async def _do_StackBlock(self, block: Any) -> None:
        """PROC-160: queue the frames filed so far to be stacked, and carry straight on."""
        if not self._captured_ids:
            self._record("Stack: this run has filed no frames in the Library yet, so there is nothing to stack.")
            return
        from galileo.processing.batch import StackJob, get_stack_queue

        get_stack_queue().submit(StackJob(file_ids=tuple(self._captured_ids), recipe=block.recipe))
        self._record(f"Stack queued for {len(self._captured_ids)} frame(s).")

    async def _do_ParkMountBlock(self, block: Any) -> None:
        await self._need("mount").park()

    async def _do_UnparkMountBlock(self, block: Any) -> None:
        await self._need("mount").unpark()

    async def _do_MeridianFlipBlock(self, block: Any) -> None:
        from galileo.meridianflip import MeridianFlipConfig, MeridianFlipService
        from galileo.tracking import resume_tracking
        mount = self._need("mount")
        if self.target is None:
            status = await mount.get_status() or {}
            ra, dec = (status.get("right_ascension") or 0.0) * 15.0, status.get("declination") or 0.0
        else:
            _name, ra, dec = self.target
        guider = self.context.guider
        # Asked before the flip, which can lose the star: only guiding that was wanted is started again.
        was_guiding = self._guiding_wanted or getattr(guider, "is_guiding", False) is True
        service = MeridianFlipService(
            mount=mount, config=MeridianFlipConfig(post_flip_recenter=False, post_flip_restart_guiding=False))
        await service.execute_flip(target_ra=ra, target_dec=dec)
        await resume_tracking(mount, self.target[0] if self.target else None)
        if self.context.dome_service is not None:  # DOME-020: shutter stays open; re-slave to the new azimuth
            try:
                await self.context.dome_service.on_meridian_flip()
            except Exception as exc:
                self._record(f"Could not re-slave the dome after the flip: {exc}", error=True)
        if guider is not None and was_guiding:
            try:
                await self._start_guiding(guider)
            except (_Stopped, _Skipped):
                raise
            except Exception as exc:
                self._record(f"Could not restart guiding after the flip: {exc}", error=True)

    async def _arbitrate_dome(self, action: str) -> None:
        """OBS-100/110/130: ask the Observatory's arbiter before disturbing a shared dome. A
        denial skips the block (non-fatal); a safety close (unsafe conditions) overrides."""
        arbiter = self.context.arbiter
        if arbiter is None:
            return
        from galileo.observatory import PRIORITY_EMERGENCY, PRIORITY_NORMAL
        unsafe = self.context.is_safe is not None and not self.context.is_safe()
        decision = await arbiter.request(
            self.context.pier_name, "dome", action,
            PRIORITY_EMERGENCY if unsafe else PRIORITY_NORMAL)
        if not decision.granted:
            raise SessionBlockError(decision.reason, fatal=False)

    def _mounts_under_roof(self) -> list:
        ctx = self.context
        own = [(ctx.pier_name or "this Pier", ctx.mount)] if ctx.mount is not None else []
        shared = ctx.arbiter is None or ctx.arbiter.scope("dome") == "observatory"
        if ctx.roof_mounts is None or not shared:
            return own
        try:
            return list(ctx.roof_mounts()) or own
        except Exception:
            logger.exception("Could not list the mounts under the roof")
            return [*own, ("the Observatory", None)]      # park what we can; do not close

    async def _park_before_closing(self) -> None:
        """SAFE-110: every mount under the roof is parked and confirmed parked, or the roof is not closed."""
        if self.context.guider is not None:
            try:
                await self.context.guider.stop_guiding()
            except Exception:
                logger.debug("Could not stop guiding before parking", exc_info=True)
        unconfirmed = await park_roof_mounts(self._mounts_under_roof())
        if not unconfirmed:
            return
        self._roof_left_open = True
        message = roof_left_open_message(unconfirmed)
        await self._notify_urgent(f"Session {self.name!r}: {message}")
        raise SessionBlockError(message, fatal=False)

    async def _do_DomeOpenBlock(self, block: Any) -> None:
        await self._arbitrate_dome("open")
        # DOME-020: through the Pier's DomeService when the app built one.
        dome = self._need("dome")
        await (self.context.dome_service or dome).open_shutter()

    async def _do_DomeCloseBlock(self, block: Any) -> None:
        await self._arbitrate_dome("close")
        dome = self._need("dome")
        await self._park_before_closing()
        await (self.context.dome_service or dome).close_shutter()

    async def _do_DomeSyncBlock(self, block: Any) -> None:
        dome, mount = self._need("dome"), self._need("mount")
        await self._arbitrate_dome("slew")
        if self.context.dome_service is not None:  # DOME-010: the service reads the mount's azimuth
            await self.context.dome_service.sync_to_mount(force=True)
            return
        azimuth = (await mount.get_status() or {}).get("azimuth")
        if azimuth is None:
            raise SessionBlockError("the mount does not report its azimuth", fatal=False)
        await dome.slew_to_azimuth(float(azimuth))

    # --- Loops --------------------------------------------------------------

    async def _run_loop(self, node: _Node) -> None:
        block = node.block
        if type(block).__name__ == "ForFilterBlock":
            for filter_name in block.filters:
                await self._checkpoint()
                self._record(f"FOR Filter: {filter_name}")
                try:
                    await self._select_filter(filter_name)
                except SessionBlockError as exc:
                    self._record(f"Skipping filter {filter_name!r}: {exc}", error=True)
                    continue
                await self._run_nodes(node.children)
        else:
            for obj in block.objects:
                await self._checkpoint()
                self._record(f"FOR Object: {obj.get('name', '')}")
                await self._slew(obj.get("name", ""), float(obj["ra_deg"]), float(obj["dec_deg"]))
                await self._run_nodes(node.children)
