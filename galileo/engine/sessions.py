# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Starting a saved session template on the engine (CSURF-180): the engine's side of Run.

A template is a named block list in the shared database (``SES-180``). ``EngineSessions.start`` loads it, puts a
chosen target in place of the template's placeholder Target (``SES-190``), builds the Pier's ``SessionContext``
from the device service with the same assembly the desktop uses (``galileo.session_context``), checks it with
``preflight`` and hands it to the runner. Nothing here imports Qt.

What differs from a desktop run: the FITS header context holds the optical tube, camera, site, pointing and focus
position but not the Imaging page's current target, and PHD2 is used only if a client has already connected it
(``guiding.connect``, CSURF-160); otherwise a template that guides reports "No guider connected" at pre-flight.
"""

from __future__ import annotations

import json
import logging
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from galileo.control_surface.sessions import SessionRefused
from galileo.session_context import assemble_context, build_notify_service
from galileo.session_exec import SessionExecutor, preflight

logger = logging.getLogger(__name__)


_ARBITERS: dict[str, Any] = {}
_SAFETY_GATE: Any = None       # the guard's verdict, once the engine has one


def set_safety_gate(gate: Any) -> None:
    """``gate() -> reason or \"\"``: why nothing may be started (SAFE-150); ``None`` removes it."""
    global _SAFETY_GATE
    _SAFETY_GATE = gate


def _arbiter(observatory_name: str) -> Any:
    """One ``ResourceArbiter`` per Observatory, shared by every Pier's run (OBS-100)."""
    from galileo.observatory import ResourceArbiter
    if observatory_name not in _ARBITERS:
        _ARBITERS[observatory_name] = ResourceArbiter()
    return _ARBITERS[observatory_name]


def template_names() -> list[str]:
    from galileo.library.models.session_template import SessionTemplateRecord
    return [r.name for r in SessionTemplateRecord.select().order_by(SessionTemplateRecord.name)]


def load_template(name: str, target: dict[str, Any] | None) -> list:
    """The template's blocks, its Target replaced by *target* (``name``, ``ra_deg``, ``dec_deg``) when one is given.
    A template made from a session keeps that session's target, so with none given it runs on that; only an older
    template saved with a placeholder Target insists on one."""
    from galileo.library.models.session_template import SessionTemplateRecord
    from galileo.ui.session_blocks import TargetBlock, block_from_dict
    record = SessionTemplateRecord.get_or_none(SessionTemplateRecord.name == name)
    if record is None:
        raise SessionRefused(f"There is no session template named {name!r}.")
    blocks = [block_from_dict(d) for d in json.loads(record.blocks_json)]
    for i, block in enumerate(blocks):
        if isinstance(block, TargetBlock):
            if target:                  # a chosen target always replaces the template's (a saved one is a real target)
                blocks[i] = replace(block, name=str(target["name"]), ra_deg=float(target["ra_deg"]),
                                    dec_deg=float(target["dec_deg"]), is_placeholder_target=False)
            elif block.is_placeholder_target:      # an older template saved with a placeholder
                raise SessionRefused(f"{name!r} needs a target: give a name, ra_deg and dec_deg.")
            break                       # only the first Target is the session's target
    return blocks


async def frame_context(devices: Any, pier: str, record: Any, camera_slot: str) -> dict:
    """What the FITS header learns about the rig (IMG-150), as far as the engine can tell. Nothing here may stop a run."""
    context: dict = {}
    try:
        from galileo.observatory import get_device_config, list_optical_tubes
        tubes = list_optical_tubes(record)
        if tubes:
            tube = tubes[0]
            context.update(telescope=tube.name, focal_length_mm=tube.focal_length_mm or None,
                           aperture_mm=tube.aperture_mm or None)
        cfg = get_device_config(record, "camera", slot=camera_slot)
        if cfg is not None:
            context.update(instrument=cfg.device_name or cfg.sensor_name, pixel_size_x_um=cfg.pixel_size_um,
                           pixel_size_y_um=cfg.pixel_size_um, bayer_pattern=cfg.bayer_pattern)
        observatory = record.observatory
        context.update(site=observatory.name, observer=observatory.owner,
                       site_lat_deg=observatory.latitude, site_long_deg=observatory.longitude)
    except Exception:
        logger.exception("Pier %s: could not gather the rig for the FITS header", pier)
    mount = devices.controller(pier, "mount")
    if mount is not None:
        try:
            status = await mount.get_status() or {}
            ra_hours, dec = status.get("right_ascension"), status.get("declination")
            if ra_hours is not None and dec is not None:
                from galileo.platesolve import mount_frame_to_j2000
                context["ra_deg"], context["dec_deg"] = mount_frame_to_j2000(
                    ra_hours * 15.0, dec, status.get("equatorial_system"))
            context["pier_side"] = status.get("side_of_pier")
        except Exception:
            logger.warning("Pier %s: could not read the mount's position for the FITS header", pier, exc_info=True)
    position = getattr(devices.controller(pier, "focuser"), "position", None)
    if isinstance(position, int) and position > 0:
        context["focus_position"] = position
    return {k: v for k, v in context.items() if v not in (None, "")}


def mounts_under_roof(devices: Any, observatory: Any = None) -> list:
    """``(pier name, mount or None)`` for every Pier (of *observatory*, when given) that has a mount, connected or
    only configured (SAFE-110)."""
    from galileo.observatory import get_device_config
    found = []
    for pier in devices.pier_ids():
        record = None
        mount = devices.controller(pier, "mount")
        try:
            record = devices.pier_record(pier)
            if observatory is not None and record.observatory != observatory:
                continue
            configured = get_device_config(record, "mount") is not None
        except Exception:
            logger.debug("Pier %s: could not read its mount configuration", pier, exc_info=True)
            configured = True      # unknown: do not assume there is no telescope there
        if mount is not None or configured:
            found.append((getattr(record, "name", "") or pier, mount))
    return found


async def build_context(devices: Any, pier: str, camera_slot: str = "primary", guider: Any = None) -> Any:
    from galileo.current_object import pier_key
    record = devices.pier_record(pier)
    if record is None:
        raise SessionRefused(f"There is no Pier {pier}.")
    observatory = None
    location = None
    try:
        observatory = record.observatory
        if observatory.latitude is not None and observatory.longitude is not None:
            from galileo.planning.visibility import ObservingLocation
            location = ObservingLocation(name=observatory.name, latitude=observatory.latitude,
                                         longitude=observatory.longitude,
                                         elevation_m=getattr(observatory, "elevation_m", None) or 0.0)
    except Exception:
        logger.exception("Pier %s: could not read its Observatory", pier)
    cameras = devices.controllers(pier, "camera")

    def is_safe() -> bool:
        if _SAFETY_GATE is not None and _SAFETY_GATE():
            return False
        # The engine's guard keeps the monitor polled; nothing connected means nothing to gate on.
        monitor = devices.controller(pier, "safety")
        return monitor is None or not getattr(monitor, "is_connected", False) or bool(monitor.is_safe)

    return assemble_context(
        pier=record, key=pier_key(record), camera_slot=camera_slot,
        camera=cameras.get(camera_slot) or devices.controller(pier, "camera"),
        mount=devices.controller(pier, "mount"), filter_wheel=devices.controller(pier, "filter_wheel"),
        focuser=devices.controller(pier, "focuser"), rotator=devices.controller(pier, "rotator"),
        dome=devices.controller(pier, "dome"), dome_service=None,
        guider=guider,                    # the Pier's connected PHD2, if a client has connected it (CSURF-160)
        flat_panel=devices.controller(pier, "flat_panel"),
        arbiter=_arbiter(getattr(observatory, "name", "") or ""), observatory=observatory,
        notify_service=build_notify_service(observatory), location=location,
        frame_context=await frame_context(devices, pier, record, camera_slot),
        is_safe=is_safe, roof_mounts=lambda: mounts_under_roof(devices, observatory))


class EngineSessions:
    """``SessionAccess`` (``galileo.control_surface.sessions``) over the engine's runner and device service."""

    def __init__(self, devices: Any, runner: Any, guiding: Any = None) -> None:
        self._devices, self._runner, self._guiding = devices, runner, guiding

    # -- reading and controlling a run (the runner's own view) -----------------------------------
    def progress(self, pier: str) -> dict[str, Any] | None:
        from galileo.control_surface.sessions import RunnerSessions
        return RunnerSessions(self._runner).progress(pier)

    def pause(self, pier: str) -> bool:
        return bool(self._runner.pause(pier))

    def resume(self, pier: str) -> bool:
        return bool(self._runner.resume(pier))

    def stop(self, pier: str) -> bool:
        return bool(self._runner.stop(pier))

    def skip(self, pier: str) -> str | None:
        """Skip the block the Pier's session is on (CSURF-360); its display text, or ``None`` with no session."""
        return self._runner.skip(pier)

    # -- templates and starting ------------------------------------------------------------------
    def templates(self) -> list[str]:
        return template_names()

    async def estimate(self, pier: str, template: str, target: dict[str, Any] | None = None,
                       camera_slot: str = "primary") -> dict[str, Any]:
        """The pre-run summary of *template* on *pier* (``CSURF-185``): duration, storage, flip time and warnings."""
        from galileo.session_estimate import estimate_run
        blocks = load_template(template, target)
        if not blocks:
            raise SessionRefused("This session has no blocks to run.")
        record = self._devices.pier_record(pier)
        if record is None:
            raise SessionRefused(f"There is no Pier {pier}.")
        width = height = None
        try:
            from galileo.observatory import get_device_config
            cfg = get_device_config(record, "camera", slot=camera_slot)
            width, height = (cfg.sensor_width_px, cfg.sensor_height_px) if cfg is not None else (None, None)
        except Exception:
            logger.debug("Pier %s: no camera configuration for the pre-run summary", pier, exc_info=True)
        free = None
        try:
            from galileo.library.config import get_repository_path
            free = shutil.disk_usage(get_repository_path()).free
        except Exception:
            logger.debug("Could not read free storage for the pre-run summary", exc_info=True)
        location = None
        try:
            observatory = record.observatory
            if observatory.latitude is not None and observatory.longitude is not None:
                from galileo.planning.visibility import ObservingLocation
                location = ObservingLocation(name=observatory.name, latitude=observatory.latitude,
                                             longitude=observatory.longitude,
                                             elevation_m=getattr(observatory, "elevation_m", None) or 0.0)
        except Exception:
            logger.debug("Pier %s: no site for the pre-run summary", pier, exc_info=True)
        start = datetime.now(UTC)
        facts = night_facts(blocks, location, start)
        return estimate_run(blocks, start=start, width_px=width, height_px=height, free_bytes=free,
                            **facts).to_dict()

    async def start(self, pier: str, template: str, target: dict[str, Any] | None = None,
                    camera_slot: str = "primary") -> None:
        """Start *template* on *pier*; raises ``SessionRefused`` saying why not."""
        from galileo.engine.runner import RunnerBusy
        if self._runner.is_running(pier):
            raise SessionRefused("A session is already running on this Pier.")
        blocks = load_template(template, target)
        if not blocks:
            raise SessionRefused("This session has no blocks to run.")
        context = await build_context(self._devices, pier, camera_slot,
                                      guider=self._guiding.service(pier) if self._guiding is not None else None)
        problems = preflight(blocks, context)
        if problems:
            raise SessionRefused(" ".join(problems))
        reason = _SAFETY_GATE() if _SAFETY_GATE is not None else ""
        if reason:
            raise SessionRefused(f"Conditions are unsafe: {reason}.")
        safety = self._devices.controller(pier, "safety")
        if safety is not None and getattr(safety, "is_connected", False) and not safety.is_safe:
            raise SessionRefused(f"Conditions are unsafe: {safety.explanation}.")
        try:
            self._runner.start(pier, template, SessionExecutor(context, name=template, camera_slot=camera_slot),
                               blocks, manual=True)
        except RunnerBusy as exc:
            raise SessionRefused(str(exc)) from exc


def night_facts(blocks: list, location: Any, start: datetime) -> dict[str, Any]:
    """When dawn comes, when the first Target sets and when it crosses the meridian, as far as they can be worked
    out (``None`` where not): the limits the pre-run summary checks the session against."""
    facts: dict[str, Any] = {"dawn": None, "sets_at": None, "flip_at": None}
    if location is None:
        return facts
    from galileo.planning.visibility import rise_transit_set, sun_altitude_track
    try:
        track = sun_altitude_track(location, start=start)
        alts, times = track.get("altitudes") or [], track.get("times") or []
        dark = False
        for t, alt in zip(times, alts, strict=False):
            if alt < -18.0:
                dark = True
            elif dark:                                  # the first sample after the sky was dark and is now brightening
                facts["dawn"] = datetime.fromisoformat(t)
                break
    except Exception:
        logger.debug("Could not work out dawn for the pre-run summary", exc_info=True)
    from galileo.ui.session_blocks import ForObjectBlock, TargetBlock
    target = next((b for b in blocks if isinstance(b, TargetBlock)), None)
    if target is None and any(isinstance(b, ForObjectBlock) for b in blocks):
        return facts                                    # several targets: no single set or flip time to check
    if target is not None:
        try:
            rts = rise_transit_set(target.ra_deg, target.dec_deg, location)

            def parse(text: str | None) -> datetime | None:
                if not text:
                    return None
                t = datetime.fromisoformat(text)
                return t if t.tzinfo else t.replace(tzinfo=UTC)
            facts["sets_at"], facts["flip_at"] = parse(rts.get("set")), parse(rts.get("transit"))
            if facts["sets_at"] is not None and facts["sets_at"] < start:
                facts["sets_at"] = None
            if facts["flip_at"] is not None and facts["flip_at"] < start:
                facts["flip_at"] = None
        except Exception:
            logger.debug("Could not work out the target's set and transit times", exc_info=True)
    return facts


__all__ = ["EngineSessions", "SessionRefused", "build_context", "frame_context", "load_template", "night_facts", "template_names"]
