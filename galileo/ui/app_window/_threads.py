# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""QThread workers used by the various pages to keep slow device calls off the Qt UI thread."""

from __future__ import annotations

import contextlib
import logging
import os
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject as _QObject, Qt
from shiboken6 import isValid

from ._common import Signal, _QThreadBase

logger = logging.getLogger(__name__)


def _run_mount_coro(coro):
    """Run a mount/wheel coroutine to completion on a private selector event loop.

    ``asyncio.run`` on Windows builds a Proactor (IOCP) loop per call; these short-lived worker
    threads do that every few seconds, alongside long-lived ones, and the crashes seen in the
    ``faulthandler`` log all coincide with such loops being alive. Mount adapters only need
    sockets and threads, which the selector loop provides.
    """
    import asyncio
    loop = asyncio.SelectorEventLoop()
    try:
        return loop.run_until_complete(coro)
    finally:
        try:
            loop.run_until_complete(loop.shutdown_default_executor())
        finally:
            loop.close()


class _CaptureThread(_QThreadBase):
    """Runs one manual capture (IMG-070) off the Qt UI thread, so the
    Imaging page's countdown/status display (IMG-090) keeps updating while
    the async expose/download call is in flight — the rest of this window
    calls device adapters with a blocking ``asyncio.run`` directly on the UI
    thread since those calls are quick (scan/connect/status), but a manual
    exposure can run for minutes and would otherwise freeze the whole app."""

    finished_ok = Signal()
    failed = Signal(str)
    frame_started = Signal(int, int)     # (frame number, frames in the series)
    frame_done = Signal(int, int)

    def __init__(self, service, quantity: int, duration: float, filter_name: str, frame_type: str,
                 parent=None) -> None:
        super().__init__(parent)
        self._service = service
        self._quantity = quantity
        self._duration = duration
        self._filter_name = filter_name
        self._frame_type = frame_type

    def run(self) -> None:
        import asyncio
        try:
            asyncio.run(self._service.capture_series(
                self._quantity, self._duration, self._filter_name, self._frame_type,
                on_frame_start=self.frame_started.emit, on_frame_done=self.frame_done.emit,
            ))
        except Exception as exc:
            if not self._service.stop_requested:
                self.failed.emit(str(exc))
                return
        self.finished_ok.emit()


class _MosaicCaptureThread(_QThreadBase):
    """Runs one mosaic capture (IMG-180, FRAME-090) off the Qt UI thread — mirrors
    ``_CaptureThread``, but drives ``ImagingService.capture_mosaic`` instead of
    ``capture_series``, since a mosaic's per-pane re-slews can each take as long as
    the exposures themselves and must not freeze the window either."""

    finished_ok = Signal()
    failed = Signal(str)
    slew_started = Signal(int, int)      # (step number, steps in the mosaic)
    frame_started = Signal(int, int)
    frame_done = Signal(int, int)

    def __init__(self, service, exposures_per_pane: int, duration: float, filter_name: str, frame_type: str,
                 parent=None, solver=None) -> None:
        super().__init__(parent)
        self._service = service
        self._solver = solver       # solves each pane's first frame to place it on the mosaic canvas
        self._exposures_per_pane = exposures_per_pane
        self._duration = duration
        self._filter_name = filter_name
        self._frame_type = frame_type

    def run(self) -> None:
        import asyncio
        try:
            asyncio.run(self._service.capture_mosaic(
                self._exposures_per_pane, self._duration, self._filter_name, self._frame_type,
                on_slew_start=self.slew_started.emit,
                on_frame_start=self.frame_started.emit, on_frame_done=self.frame_done.emit,
                solver=self._solver,
            ))
        except Exception as exc:
            if not self._service.stop_requested:
                self.failed.emit(str(exc))
                return
        self.finished_ok.emit()


class _PreviewRenderer(_QObject):
    """Re-renders the Imaging page's preview (debayer + stretch) off the Qt UI thread — seconds of
    work on a large frame (NFR-PERF-020). One render runs at a time: requests made meanwhile are
    folded into a single further one, so dragging a slider cannot pile up threads and memory."""

    _done = Signal(object, object)          # (service, result of ImagingService.render_preview)

    def __init__(self, on_rendered, parent=None) -> None:
        super().__init__(parent)
        self._on_rendered = on_rendered     # (service, result, superseded), on the UI thread
        self._thread: threading.Thread | None = None
        self._pending: list = []            # services wanting another render
        self._done.connect(self._finished, Qt.ConnectionType.QueuedConnection)

    @property
    def busy(self) -> bool:
        return self._thread is not None

    def request(self, service) -> None:
        if self._thread is not None:
            if service not in self._pending:
                self._pending.append(service)
            return
        self._thread = threading.Thread(target=self._run, args=(service,), daemon=True)
        self._thread.start()

    def join(self, timeout: float | None = None) -> None:
        """Wait for the render under way (its result still arrives through the event loop)."""
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self, service) -> None:
        try:
            result = service.render_preview()
        except Exception:
            logger.exception("Could not render the Imaging preview")
            result = None
        with contextlib.suppress(RuntimeError):     # the page may already be gone
            self._done.emit(service, result)

    def _finished(self, service, result) -> None:
        self._thread = None
        superseded = service in self._pending
        if self._pending:
            self.request(self._pending.pop(0))
        self._on_rendered(service, result, superseded)


class _AnnotateThread(_QThreadBase):
    """Runs one Annotate solve+render (IMG-200) off the Qt UI thread: plate-solving is an
    external process that can take tens of seconds, and the Imaging page must stay responsive
    while it runs, same as every other blocking device/solver call in this window."""

    done = Signal()

    def __init__(self, service, solver, parent=None) -> None:
        super().__init__(parent)
        self._service = service
        self._solver = solver

    def run(self) -> None:
        import asyncio
        try:
            asyncio.run(self._service.annotate_current_frame(self._solver))
        except Exception as exc:
            logger.exception("Annotate failed")
            self._service.annotate_note = f"Annotate failed: {exc}"
        self.done.emit()


class _DetermineRotationThread(_QThreadBase):
    """Runs one Determine Rotation solve (FRAME-100) off the Qt UI thread for the Framing
    Assistant dialog: plate-solves the Imaging tab's current frame via
    ``ImagingService.solve_current_frame`` (the same solve plumbing Annotate uses) and reports
    success/failure, mirroring ``_AnnotateThread`` but without building the annotate overlay."""

    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, service, solver, parent=None) -> None:
        super().__init__(parent)
        self._service = service
        self._solver = solver

    def run(self) -> None:
        import asyncio
        try:
            result = asyncio.run(self._service.solve_current_frame(self._solver))
        except Exception as exc:
            logger.exception("Determine Rotation solve failed")
            self.failed.emit(str(exc))
            return
        if result.success and result.rotation_deg is not None:
            self.finished_ok.emit()
        else:
            self.failed.emit(result.failure_reason or "The solver found no solution.")


class _FlatsThread(_QThreadBase):
    """Runs one Sky Flats run (CAL-070) off the Qt UI thread: the twilight-window check,
    the mount slew/tracking-off bracket, and the per-frame adaptive-exposure convergence
    loop can together take many minutes (longer still across every filter), so this keeps
    the Flats Assistant dialog responsive the same way every other multi-minute device
    sequence in this window already runs off-thread (mirrors ``_CaptureThread``)."""

    filter_started = Signal(object, int, int)    # (filter_name, index, total)
    frame_done = Signal(object, int, int)        # (filter_name, frame index, frame total)
    finished_ok = Signal(list)                   # list[CalibrationResult]
    failed = Signal(str)

    def __init__(self, service, filters, count: int, max_well_depth: int, location, measure: str,
                 exposure_s, exposure_increment_s: float, parent=None, method: str = "Sky Flats",
                 dark_flats: bool = False, initial_brightness: int | None = None,
                 cover_settle_s: float | None = None) -> None:
        super().__init__(parent)
        self._dark_flats = dark_flats
        self._initial_brightness = initial_brightness
        self._cover_settle_s = cover_settle_s
        self._method = method
        self._service = service
        self._filters = filters
        self._count = count
        self._max_well_depth = max_well_depth
        self._location = location
        self._measure = measure
        self._exposure_s = exposure_s
        self._exposure_increment_s = exposure_increment_s

    def run(self) -> None:
        import asyncio
        try:
            if self._method == "Sky Flats":
                coro = self._service.run_sky_flats_all_filters(
                    self._filters, self._count, self._max_well_depth, location=self._location,
                    measure=self._measure, exposure_s=self._exposure_s,
                    exposure_increment_s=self._exposure_increment_s,
                    on_filter_start=self.filter_started.emit, on_frame_done=self.frame_done.emit,
                    dark_flats=self._dark_flats,
                )
            else:   # Flat Panel / Observatory Panel (CAL-090)
                coro = self._service.run_panel_flats_all_filters(
                    self._method, self._filters, self._count, self._max_well_depth,
                    measure=self._measure, exposure_s=self._exposure_s,
                    exposure_increment_s=self._exposure_increment_s,
                    on_filter_start=self.filter_started.emit, on_frame_done=self.frame_done.emit,
                    dark_flats=self._dark_flats, initial_brightness=self._initial_brightness,
                    cover_settle_s=self._cover_settle_s,
                )
            results = asyncio.run(coro)
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.finished_ok.emit(results)


class _DarksThread(_QThreadBase):
    """Captures one dark frame at each requested exposure length in order, off the Qt UI thread.
    Calls ImagingService.capture_series(count, exposure_s, filter_name, "Dark") for each entry
    so every frame is auto-saved to the Library the same way a manual capture is."""

    # (exposure index, exposure total, exposure_s, frame index, frame total)
    frame_started = Signal(int, int, float, int, int)
    frame_done = Signal(int, int, float, int, int)
    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, service, exposures: list, filter_name: str, count: int = 1,
                 parent=None, wheel=None) -> None:
        super().__init__(parent)
        self._service = service
        self._exposures = exposures
        self._filter_name = filter_name
        self._count = max(1, int(count))
        self._wheel = wheel
        self.library_ids: list = []     # every frame the run added to the Library, across exposures

    def _select_filter(self) -> None:
        """Put the chosen filter in the optical path before the first exposure (the frames are only
        labelled with it otherwise). A name the wheel doesn't have, or no wheel, leaves it as a label."""
        wheel = self._wheel
        if wheel is None or not self._filter_name:
            return
        names = [str(n) for n in (getattr(wheel, "filter_names", None) or [])]
        if self._filter_name not in names:
            return
        index = names.index(self._filter_name)
        if getattr(wheel, "position", None) != index:
            _run_mount_coro(wheel.move_to(index))

    def run(self) -> None:
        import asyncio
        try:
            self._select_filter()
        except Exception as exc:
            self.failed.emit(f"Could not move the filter wheel to {self._filter_name!r}: {exc}")
            return
        total = len(self._exposures)
        for i, exposure_s in enumerate(self._exposures):
            if self._service.stop_requested:
                break
            try:
                asyncio.run(self._service.capture_series(
                    self._count, exposure_s, self._filter_name, "Dark",
                    on_frame_start=lambda f, n, i=i, e=exposure_s: self.frame_started.emit(i + 1, total, e, f, n),
                    on_frame_done=lambda f, n, i=i, e=exposure_s: self.frame_done.emit(i + 1, total, e, f, n),
                ))
            except Exception as exc:
                if not self._service.stop_requested:
                    self.failed.emit(str(exc))
                    return
            finally:
                # capture_series starts a new list each call.
                self.library_ids += getattr(self._service, "library_ids", [])
        self.finished_ok.emit()


class _MastersThread(_QThreadBase):
    """Stacks masters from the frames an assistant run added to the Library (CAL-140), off the UI thread."""

    progress = Signal(str)
    finished_ok = Signal(str)      # what was made, worded for the user
    failed = Signal(str)

    def __init__(self, file_ids: list, parent=None) -> None:
        super().__init__(parent)
        self._file_ids = list(file_ids)

    def run(self) -> None:
        try:
            from galileo.library.core.run_masters import create_masters_for_frames
            result = create_masters_for_frames(self._file_ids, self.progress.emit)
        except Exception as exc:
            logger.exception("Could not create masters after the assistant run")
            self.failed.emit(str(exc))
            return
        self.finished_ok.emit(result.summary())


class _FilterMoveThread(_QThreadBase):
    """Moves the filter wheel to a slot off the Qt UI thread — a wheel can take
    several seconds to settle (INDI waits up to a minute), which would otherwise
    freeze the window the way a blocking ``asyncio.run`` on the UI thread does."""

    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, wheel, index: int, parent=None) -> None:
        super().__init__(parent)
        self._wheel = wheel
        self._index = index

    def run(self) -> None:
        try:
            _run_mount_coro(self._wheel.move_to(self._index))
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.finished_ok.emit()


class _CallThread(_QThreadBase):
    """Runs a blocking call off the Qt UI thread and reports what it returned: a focuser move returns only once
    the focuser has stopped, which can take a minute. The call must handle its own exceptions."""

    done = Signal(object)

    def __init__(self, call, parent=None) -> None:
        super().__init__(parent)
        self._call = call

    def run(self) -> None:
        self.done.emit(self._call())


#: Calls still running. The threads have no parent: a window destroyed with a running child thread aborts the process.
_calls: set[_CallThread] = set()


def start_call(call, done) -> _CallThread:
    """Run *call* on a worker thread and give what it returns to *done* on the UI thread."""
    thread = _CallThread(call)
    thread.done.connect(done, Qt.ConnectionType.QueuedConnection)

    def forget() -> None:
        thread.wait()                    # "finished" is sent just before the thread has ended
        _calls.discard(thread)

    thread.finished.connect(forget, Qt.ConnectionType.QueuedConnection)
    _calls.add(thread)
    thread.start()
    return thread


def calls_running() -> bool:
    return any(thread.isRunning() for thread in _calls)


def wait_for_calls(pump: Callable[[], object] | None = None) -> None:
    """Wait for every call to return, calling *pump* meanwhile. Each is bounded by its device's own time limit."""
    for thread in list(_calls):
        while not thread.wait(50):
            if pump:
                pump()


#: Keys of the :func:`run_off_ui` calls under way, and the one repeat each may have waiting behind it.
_busy: set = set()
_again: dict = {}


def run_off_ui(owner, key, call, done=None, *, again: bool = False) -> bool:
    """Run *call*, which talks to a device, on a worker thread (NFR-PERF-050).

    *done* gets what it returned, on the UI thread, unless *owner* (the page) has been deleted by then. Only one
    call per *key* runs at a time: a second is refused (``False``), or with *again* is run once the first has
    returned. *call* must not touch widgets and must handle its own exceptions.

    ``GALILEO_INLINE_DEVICE_CALLS=1`` (the test suite) runs *call* and *done* at once on the calling thread.
    """
    if os.environ.get("GALILEO_INLINE_DEVICE_CALLS") == "1":
        result = call()
        if done is not None:
            done(result)
        return True
    if key in _busy:
        if again:
            _again[key] = (owner, call, done)
        return False

    def finished(result) -> None:
        _busy.discard(key)
        waiting = _again.pop(key, None)
        if not isValid(owner):
            return
        if done is not None:
            done(result)
        if waiting is not None:
            run_off_ui(waiting[0], key, waiting[1], waiting[2])

    _busy.add(key)
    start_call(call, finished)
    return True


def poll_status(owner, state: dict, read, apply, *, again: bool = False, key: str = "adapter") -> None:
    """Read the status of the device in ``state[key]`` off the UI thread and show it with *apply*.

    *read* gets the adapter and returns its status, or ``None``. A reply from a device that is no longer the one
    in *state* (the Pier was switched, or it was disconnected) is dropped."""
    adapter = state.get(key)
    if adapter is None:
        return

    def show(status) -> None:
        if status is not None and state.get(key) is adapter:
            apply(status)

    run_off_ui(owner, ("status", id(owner), id(state), id(adapter)), lambda: read(adapter), show, again=again)


def send_command(window, owner, key, call, done) -> bool:
    """:func:`run_off_ui` for something the person asked for: says so when the previous one is still running."""
    if run_off_ui(owner, key, call, done):
        return True
    window.statusBar().showMessage("Still waiting for the device to finish the last command.", 4000)
    return False


#: Adapters with an unpark under way (by ``id``), so that no page starts a second one.
_unparking: set[int] = set()


def is_unparking(adapter) -> bool:
    return id(adapter) in _unparking


def unpark_in_background(adapter, done) -> bool:
    """Unpark *adapter* without holding up the window: the mount is waited for, which can take a minute. *done* gets
    the ``MountOps`` outcome. False if it is already unparking."""
    from galileo.mount_ops import MountOps

    key = id(adapter)
    if key in _unparking:
        return False

    def finished(outcome) -> None:
        _unparking.discard(key)
        done(outcome)

    _unparking.add(key)
    start_call(lambda: MountOps(lambda: adapter, run=_run_mount_coro).unpark(), finished)
    return True


class _ResumeTrackingThread(_QThreadBase):
    """Waits for a slew to finish and then starts tracking at the target's rate (EQP-MNT-050).

    Off the Qt UI thread because the wait lasts as long as the slew does — minutes, for a mount
    crossing the sky — and the window must stay responsive throughout."""

    done = Signal(str)          # the rate set, or "" if the mount never settled
    failed = Signal(str)

    def __init__(self, mount, target=None, parent=None) -> None:
        super().__init__(parent)
        self._mount = mount
        self._target = target

    def run(self) -> None:
        from galileo.tracking import resume_tracking
        try:
            rate = _run_mount_coro(resume_tracking(self._mount, self._target))
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.done.emit(rate or "")


class _MountPositionThread(_QThreadBase):
    """Reads one mount's position off the Qt UI thread, for the Star Atlas telescope reticles
    (SKYMAP-090). A mount that can't be read reports nothing rather than failing: the reticle is
    a convenience, and a slow or absent mount must not stall the sky view."""

    position = Signal(object)      # the mount's status dict, or None

    def __init__(self, mount, parent=None) -> None:
        super().__init__(parent)
        self._mount = mount

    def run(self) -> None:
        try:
            status = _run_mount_coro(self._mount.get_status()) or {}
        except Exception:
            logger.debug("Could not read the mount position for the Star Atlas", exc_info=True)
            status = None
        self.position.emit(status)


class _GeocodeThread(_QThreadBase):
    """Looks a place name up through Open-Meteo's geocoding service (SKY-090) off the Qt UI thread, for
    the Observatory dialog's Look Up button. Reports ``{}`` when nothing was found or the service
    could not be reached."""

    found = Signal(dict)

    def __init__(self, query: str, parent=None) -> None:
        super().__init__(parent)
        self._query = query

    def run(self) -> None:
        import asyncio
        from galileo.planning.sky_atlas import geocode_address
        try:
            result = asyncio.run(geocode_address(self._query))
        except Exception:
            logger.debug("Could not geocode %r", self._query, exc_info=True)
            result = {}
        self.found.emit(result)


class _MountGuardThread(_QThreadBase):
    """One pass of the Mount page's limit/flip monitor (EQP-MNT-060/070), off the Qt UI thread:
    read the mount, and if it has broken a limit stop it, or if a requested flip is due perform it
    (a flip slews, so it can run for minutes)."""

    finished_with = Signal(object)      # {"status", "kind", "reasons", "error"}

    def __init__(self, mount, limits, parent=None) -> None:
        super().__init__(parent)
        self._mount = mount
        self._limits = limits

    def run(self) -> None:
        result: dict = {"status": None, "kind": "", "reasons": (), "error": ""}
        try:
            _run_mount_coro(self._guard(result))
        except Exception as exc:
            logger.exception("Mount limit/flip monitor failed")
            result["error"] = str(exc)
        self.finished_with.emit(result)

    async def _guard(self, result: dict) -> None:
        from galileo.mount_limits import deferrals, evaluate, hour_angle_hours
        status = await self._mount.get_status() or {}
        result["status"] = status
        lst, ra = status.get("sidereal_time"), status.get("right_ascension")
        ha = hour_angle_hours(lst, ra) if lst is not None and ra is not None else None
        action = evaluate(
            self._limits, alt_deg=status.get("altitude"), ha_hours=ha,
            side_of_pier=status.get("side_of_pier"),
            tracking=bool(status.get("tracking")), slewing=bool(status.get("slewing")),
            flip_deferred=deferrals.active(self._mount, self._limits, ha) is not None,   # CSURF-350: a phone deferred it
        )
        result["reasons"] = action.reasons
        if action.stop:
            result["kind"] = "stopped"
            await self._mount.abort_slew()
            for axis in (0, 1):             # a held jog isn't a slew; stop it too
                try:
                    await self._mount.move_axis(axis, 0.0)
                except Exception:
                    logger.debug("Could not stop axis %d", axis, exc_info=True)
            await self._mount.set_tracking(False)
        elif action.flip:
            from galileo.meridianflip import MeridianFlipConfig, MeridianFlipService
            from galileo.tracking import resume_tracking
            result["kind"] = "flipped"
            service = MeridianFlipService(
                mount=self._mount,
                config=MeridianFlipConfig(post_flip_recenter=False, post_flip_restart_guiding=False),
            )
            await service.execute_flip(target_ra=ra * 15.0, target_dec=status.get("declination") or 0.0)
            await resume_tracking(self._mount, None)
            result["status"] = await self._mount.get_status() or status


class _ThumbnailPackThread(_QThreadBase):
    """Downloads the catalog thumbnail pack (one ZIP from galileo-imaging.com) and unpacks it into the
    thumbnail cache, off the Qt UI thread (Options > Planning > "Download Catalog Images", SKY-080).
    The work itself is ``galileo.planning.thumbnail_pack``; this only reports progress as Qt signals.
    Thumbnails already cached are left alone, so re-running after the pack is updated adds only new ones."""

    progress = Signal(str, int, int)    # (phase: "Downloading" | "Unpacking", done, total)
    finished_ok = Signal(int)           # thumbnails added
    failed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stop_requested = False

    def stop(self) -> None:
        self._stop_requested = True

    def run(self) -> None:
        import tempfile
        from pathlib import Path

        from galileo.planning import thumbnail_pack as pack
        try:
            with tempfile.TemporaryDirectory(prefix="galileo-thumbs-") as tmp:
                zip_path = Path(tmp) / "thumbnails.zip"
                completed = pack.download_pack(
                    zip_path, progress=lambda d, t: self.progress.emit("Downloading", d, t),
                    should_stop=lambda: self._stop_requested)
                if not completed:
                    self.finished_ok.emit(0)
                    return
                added = pack.install_pack(
                    zip_path, progress=lambda d, t: self.progress.emit("Unpacking", d, t),
                    should_stop=lambda: self._stop_requested)
        except pack.PackError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            logger.exception("Thumbnail pack install failed")
            self.failed.emit(str(exc))
            return
        self.finished_ok.emit(added)

