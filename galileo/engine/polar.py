# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Polar alignment on the engine (CSURF-145): the Solve screen's own ``PolarAlignWorkflow``, assembled from the Pier's
devices and its Observatory's location.

A Pier runs one polar-alignment routine at a time, and none while a session or a plate solve is using the camera and
mount. The routine's live picture (phase, error, trend, the pole's offset in the latest frame, log) is kept as one
dictionary, published as the observable state ``polar.state`` on every change and returned by ``polar.status``, so a
client at the mount sees the knobs take effect without polling. The last picture stays readable after the run ends.

``polar.verify`` measures the axis afresh during a run. A client without a button for it (an app released before it
existed) is told in the published ``message``, while Verify is recommended, to stop and start again instead.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from galileo.control_surface import ObservableState, Refused
from galileo.control_surface.polar import STATE_KEY, quality
from galileo.engine.sessions import build_context
from galileo.polaralign import MEASURE_POINTS

logger = logging.getLogger(__name__)

LOG_KEPT = 30
TREND_KEPT = 12                      # the recent totals a client draws as a trend
NO_BUTTON_ADVICE = " Without a Verify button: stop, then start polar alignment again."
Factory = Callable[[str, Callable[[str], None], Callable[[Any], None]], Awaitable[Any]]


def site_of(devices: Any, pier: str) -> tuple[float, float] | None:
    """``(latitude, longitude)`` of the Pier's Observatory, or ``None`` when it has none set."""
    record = devices.pier_record(pier)
    try:
        observatory = record.observatory
        if observatory.latitude is not None and observatory.longitude is not None:
            return float(observatory.latitude), float(observatory.longitude)
    except Exception:
        logger.debug("Pier %s: could not read the Observatory's location", pier, exc_info=True)
    return None


async def build_workflow(devices: Any, pier: str, log: Callable[[str], None],
                         on_progress: Callable[[Any], None]) -> Any:
    """The Pier's ``PolarAlignWorkflow``; a solver that is not set up is refused in the solver's own words."""
    from galileo.observatory import make_pier_solver
    from galileo.polaralign import PolarAlignWorkflow
    site = site_of(devices, pier)
    if site is None:
        raise Refused("this Pier's Observatory has no latitude and longitude set")
    from galileo.current_object import pier_key
    from galileo.engine.sessions import frame_context
    context = await build_context(devices, pier)
    record = devices.pier_record(pier)
    solver = make_pier_solver(record, pier_key=pier_key(record))
    if not solver.is_available():
        raise Refused(f"the plate solver is not set up — {solver.missing_message()}")
    workflow = PolarAlignWorkflow(solver, camera=context.camera, mount=context.mount, latitude=site[0],
                                  longitude=site[1], on_progress=on_progress, log=log,
                                  frame_metadata=await frame_context(devices, pier, record, "primary"))
    workflow.filter_wheel = context.filter_wheel
    return workflow


def _error_dict(error: Any, trend: list[float]) -> dict[str, Any]:
    return {"total_arcsec": error.total_arcsec, "altitude_arcsec": error.altitude_arcsec,
            "azimuth_arcsec": error.azimuth_arcsec, "azimuth_rotation_arcsec": error.azimuth_rotation_arcsec,
            "altitude_advice": error.altitude_advice(), "azimuth_advice": error.azimuth_advice(),
            "quality": quality(error.total_arcsec), "trend": list(trend), "aligned": error.aligned,
            "uncertainty_arcsec": error.uncertainty_arcsec,
            "guides": [{"name": g.name, "direction": g.direction, "arcsec": g.arcsec, "done": g.done,
                        "amount": g.amount, "within_error": g.within_error, "text": g.text()} for g in error.guides()]}


def _verify_dict(reason: str = "", total: float | None = None, at: float | None = None) -> dict[str, Any]:
    return {"recommended": bool(reason), "reason": reason, "total_arcsec": total, "measured_at": at}


def _as_published(picture: dict[str, Any]) -> dict[str, Any]:
    """The picture as clients get it: while Verify is recommended, the message also says what to do without it."""
    out = dict(picture)
    if out["running"] and out["verify"]["recommended"]:
        out["message"] += NO_BUTTON_ADVICE
    return out


def _blank_picture() -> dict[str, Any]:
    return {"running": False, "phase": "idle", "message": "", "step": 0, "steps": MEASURE_POINTS, "error": None,
            "target_offset_arcmin": None, "frame": None, "log": [], "stopped": False, "reading": 0,
            "measured_at": None, "stale": False, "problem": "", "warnings": [], "target_arcsec": None,
            "verify": _verify_dict(), "measuring_for": "start"}


class EnginePolar:
    """``PolarAccess`` (``galileo.control_surface.polar``) over the device service and session runner."""

    def __init__(self, devices: Any, runner: Any, state: ObservableState, factory: Factory | None = None,
                 busy: Callable[[str], bool] | None = None, frames: Callable[[str, Any], int] | None = None) -> None:
        self._devices, self._runner, self._state = devices, runner, state
        self._frames = frames                                # takes each frame captured, so a client can look at it
        self._factory: Factory = factory or (lambda pier, log, progress: build_workflow(devices, pier, log, progress))
        self._busy = busy or (lambda pier: False)            # whether something else (a plate solve) holds the rig
        self._workflows: dict[str, Any] = {}
        self._picture: dict[str, dict[str, Any]] = {}

    def why_not(self, pier: str) -> str | None:
        camera = self._devices.controller(pier, "camera")
        if camera is None:
            return "this Pier has no camera"
        if not getattr(camera, "is_connected", True):
            return "the camera is not connected"
        mount = self._devices.controller(pier, "mount")
        if mount is None or not getattr(mount, "is_connected", True):
            return "the mount is not connected"
        if self._runner.is_running(pier):
            return "a session is running on this Pier"
        if pier in self._workflows:
            return "polar alignment is already running on this Pier"
        if self._busy(pier):
            return "a plate solve is running on this Pier"
        if site_of(self._devices, pier) is None:
            return "this Pier's Observatory has no latitude and longitude set"
        return None

    def why_not_verify(self, pier: str) -> str | None:
        if pier not in self._workflows:
            return "polar alignment is not running on this Pier"
        workflow = self._workflows[pier]
        if workflow is None or not workflow.can_verify:
            return "Verify is available while adjusting, one at a time"
        return None

    async def verify(self, pier: str) -> bool:
        workflow = self._workflows.get(pier)
        return workflow is not None and workflow.request_verify()

    def running(self, pier: str) -> bool:
        return pier in self._workflows

    def _publish(self, pier: str) -> None:
        self._state.publish(pier, STATE_KEY, _as_published(self._picture[pier]))

    async def run(self, pier: str, *, exposure_s: float, settle_s: float, step_deg: float, direction: str,
                  refraction: bool, slew_from_zenith: bool, progress: Callable[..., None],
                  target_arcsec: float | None = None) -> dict[str, Any]:
        reason = self.why_not(pier)
        if reason:
            raise Refused(reason)
        from galileo.current_object import pier_key
        from galileo.polaralign import PolarAlignSettings
        from galileo.polaralign_settings import load_target_arcsec
        if target_arcsec is None:
            target_arcsec = load_target_arcsec(pier_key(self._devices.pier_record(pier)))
        log: list[str] = []
        trend: deque[float] = deque(maxlen=TREND_KEPT)
        picture: dict[str, Any] = {**_blank_picture(), "running": True, "phase": "measuring", "message": "Starting…",
                                   "log": log, "target_arcsec": target_arcsec}
        self._picture[pier] = picture

        def note(message: str) -> None:
            logger.info("Polar alignment (Pier %s): %s", pier, message)
            log.append(message)
            del log[:-LOG_KEPT]
            # Whatever the workflow says it is doing (slewing, capturing, solving...) is what the client shows, so a
            # long step never leaves the last "report" on screen as if nothing were happening.
            picture.update(message=message, log=list(log))
            self._publish(pier)

        def on_progress(update: Any) -> None:
            measured_at, previous_reading = update.measured_at, picture["reading"]
            at = update.measured_total_at
            picture.update(measuring_for=update.measuring_for, verify=_verify_dict(
                update.verify_reason, update.measured_total_arcsec, None if at is None else at.timestamp()))
            picture.update(phase=update.phase, message=update.message, step=update.step, steps=update.steps,
                           reading=update.reading, stale=update.stale, problem=update.problem,
                           warnings=list(update.warnings),
                           measured_at=None if measured_at is None else measured_at.timestamp())
            if update.error is not None:
                if update.reading != previous_reading:
                    trend.append(round(update.error.total_arcsec, 1))
                picture["error"] = _error_dict(update.error, list(trend))
                picture["target_offset_arcmin"] = (list(update.target_offset)
                                                   if update.target_offset is not None else None)
            geometry = getattr(update, "geometry", None)
            if geometry is not None and latest["width"]:
                # Where the axis point (circle) and the pole (cross) are in the frame "solve:<pier>" now holds, in
                # that frame's pixels from its top left, with what is needed to draw them over it.
                cx, cy = latest["width"] / 2.0, latest["height"] / 2.0
                picture["frame"] = {
                    "ref": f"solve:{pier}", "version": latest["version"], "width": latest["width"],
                    "height": latest["height"], "axis_px": [cx + geometry.axis_px[0], cy + geometry.axis_px[1]],
                    "pole_px": [cx + geometry.pole_px[0], cy + geometry.pole_px[1]],
                    "arcmin_per_px": geometry.arcmin_per_px}
            picture["log"] = list(log)
            self._publish(pier)
            # A fraction while measuring; adjusting has no end, so its bar keeps moving instead.
            progress(update.message, (update.step / update.steps) if update.steps and update.phase == "measuring" else None)

        latest: dict[str, Any] = {"version": 0, "width": 0, "height": 0}

        def on_frame(data: Any) -> None:
            shape = getattr(data, "shape", None) or (0, 0)
            latest.update(height=int(shape[0]), width=int(shape[1]))
            if self._frames is not None:
                latest["version"] = self._frames(pier, data)

        self._workflows[pier] = None                         # claimed, so a second request is refused at once
        self._publish(pier)
        workflow = None
        try:
            workflow = await self._factory(pier, note, on_progress)
            self._workflows[pier] = workflow
            workflow.on_frame = on_frame
            await workflow.align(PolarAlignSettings(
                exposure_s=exposure_s, settle_s=settle_s, step_deg=step_deg, direction=direction,
                refraction=refraction, slew_from_zenith=slew_from_zenith, target_arcsec=target_arcsec))
            stopped = bool(getattr(workflow, "stopped", False))
            if picture["error"] is None and not stopped:
                # It ended without measuring anything (a slew refused as obstructed, a frame that would not solve):
                # that is a failure the client is told about, in the workflow's own words, not a quiet success.
                raise Refused(f"polar alignment did not complete: {picture['message']}")
            return {"error": picture["error"], "stopped": stopped, "log": list(log),
                    "end_reason": getattr(workflow, "end_reason", "")}
        finally:
            self._workflows.pop(pier, None)
            stopped = bool(getattr(workflow, "stopped", False))
            # Once it has ended, the message says so, rather than keeping the last step as if it were still going.
            end_reason = getattr(workflow, "end_reason", "")
            ended = ("Polar alignment stopped." if stopped else
                     f"Polar alignment ended. {end_reason}" if end_reason else
                     "Polar alignment finished." if picture["error"] is not None else
                     f"Polar alignment ended without a result. Last step: {picture['message']}")
            picture.update(running=False, phase="finished", log=list(log), stopped=stopped, message=ended,
                           measuring_for="start", verify={**picture["verify"], "recommended": False, "reason": ""})
            self._publish(pier)

    async def stop(self, pier: str) -> bool:
        workflow = self._workflows.get(pier)
        if workflow is None:
            return False
        workflow.stop()
        return True

    def status(self, pier: str) -> dict[str, Any]:
        picture = self._picture.get(pier) or _blank_picture()
        from galileo.polaralign import setup_steps
        site = site_of(self._devices, pier)
        if picture["target_arcsec"] is None:
            from galileo.current_object import pier_key
            from galileo.polaralign_settings import load_target_arcsec
            picture = {**picture, "target_arcsec": load_target_arcsec(pier_key(self._devices.pier_record(pier)))}
        return {**_as_published(picture), "running": pier in self._workflows, "why_not": self.why_not(pier) or "",
                "setup": setup_steps(None if site is None else site[0])}


__all__ = ["EnginePolar", "build_workflow", "site_of"]
