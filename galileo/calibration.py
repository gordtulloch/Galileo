# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Calibration service — flat wizard and calibration frame capture (CAL-010 … CAL-070)."""

from __future__ import annotations

import asyncio
import datetime
import inspect
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from galileo.exceptions import FlatCalibrationError, OutsideTwilightError

logger = logging.getLogger(__name__)

# Flats Assistant dialog options (CAL-060/CAL-070) — "Flat Method" and "Method" dropdowns.
FLAT_METHODS = ("Sky Flats", "Observatory Panel", "Flat Panel")
ADU_METHODS = ("Average", "Median")

# Where Sky Flats points the mount: high altitude (away from the horizon's
# murk and gradient) in the East, away from the Milky Way/ecliptic and most
# bright stars — the standard amateur sky-flat vantage point. Tracking is
# turned off while pointed here (CAL-070) so any star in the field trails
# into a faint streak across the exposure instead of staying a sharp, bright
# point that would bias the average/median ADU reading.
SKY_FLAT_ALTITUDE_DEG = 75.0
SKY_FLAT_AZIMUTH_DEG = 90.0

# Bounds/iteration limits for the Sky Flats adaptive-exposure search (CAL-070).
_SKY_FLAT_MIN_EXPOSURE_S = 0.0005
_SKY_FLAT_MAX_EXPOSURE_S = 60.0
_SKY_FLAT_MAX_ATTEMPTS = 15

# Panel flats (CAL-090): a panel is far brighter than twilight sky, so shorter exposures are valid.
_PANEL_MIN_EXPOSURE_S = 0.001
_PANEL_START_EXPOSURE_S = 1.0
_PANEL_START_BRIGHTNESS = 128
_PANEL_MAX_BRIGHTNESS = 255
# A panel's exposure may climb to this multiple of the run's initial exposure; beyond it the panel
# brightness is raised instead. Stops a near-black first reading (LED not lit, cover not shut) from
# sending the exposure to minutes and then taking as long to come back down.
_PANEL_MAX_RAMP_FACTOR = 5.0
# After the light is switched on, before anything is read back or exposed: an LED panel takes a moment
# to reach its level, and the first frame was being taken while it was still coming up.
_PANEL_SETTLE_S = 2.0
_PANEL_COVER_TIMEOUT_S = 60.0
_PANEL_COVER_SETTLE_S = 1.0
_PANEL_COVER_BLIND_WAIT_S = 5.0   # for a panel that cannot report its cover


async def has_dust_cover(panel) -> bool:
    """Whether *panel* has a cover to open and close. A light-only panel says it has none; one that says nothing
    either way is taken to have one."""
    getter = getattr(panel, "get_status", None)
    if not callable(getter):
        return True
    try:
        status = getter()
        if inspect.isawaitable(status):
            status = await status
    except Exception:
        logger.debug("Could not read whether the flat panel has a cover", exc_info=True)
        return True
    if not isinstance(status, dict):
        return True
    return status.get("cover_supported") is not False and status.get("cover_state") != "NotPresent"


@dataclass
class CalibrationResult:
    """Summary of one calibration capture run."""
    frames_captured: int
    final_exposure_s: float
    filter_name: str = ""
    final_brightness: int | None = None     # a Flat Panel run's panel level when it finished


class CalibrationService:
    """Automated calibration frame capture with adaptive flat-frame exposure."""

    def __init__(
        self,
        camera=None,
        filter_wheel=None,
        flat_panel=None,
        mount=None,
        output_dir: Path | str = ".",
        frames=None,
        pier_name: str = "",
    ) -> None:
        """*frames*, if given, takes each Sky/panel flat exposure (``present_frame``, as
        ``galileo.ui.imaging.ImagingService`` provides) so it reaches the Imaging preview and is
        filed in the Library like any other frame; without it frames are written to *output_dir*.
        *pier_name* is added to the progress notices."""
        self._camera = camera
        self._fw = filter_wheel
        self._flat_panel = flat_panel
        self._mount = mount
        self._output_dir = Path(output_dir)
        self._frames = frames
        self._pier_name = pier_name
        self.stop_requested = False
        self._panel_brightness = _PANEL_START_BRIGHTNESS
        self._exposure_cap = _SKY_FLAT_MAX_EXPOSURE_S
        self._target_fraction = 0.5
        self._target_clamp_logged = False

    def request_stop(self) -> None:
        """Ask a running Sky Flats run to stop after its current exposure (CAL-070's
        Flats Assistant Stop button) — checked between exposures and between filters,
        never mid-exposure, so it never aborts a capture already in flight."""
        self.stop_requested = True

    # --- Flat wizard (CAL-010 … CAL-050) ----------------------------------

    async def run_flat_wizard(
        self,
        filter_name: str,
        count: int,
        target_adu: int,
        adu_tolerance: float = 0.05,
        min_exposure_s: float = 0.1,
        max_exposure_s: float = 60.0,
    ) -> CalibrationResult:
        """Adaptively find the right exposure then capture *count* flat frames."""
        # Prepare flat panel if available: park it (cover closed over the scope) and light it
        if self._flat_panel is not None:
            if await has_dust_cover(self._flat_panel):
                await self._flat_panel.close_cover()
            await self._flat_panel.light_on()
            await self._flat_panel.set_brightness(128)

        try:
            exposure_s = await self._find_flat_exposure(
                target_adu, adu_tolerance, min_exposure_s, max_exposure_s
            )
            # Capture frames
            for i in range(count):
                await self._camera.start_exposure(
                    duration=exposure_s,
                    frame_type="Flat Field",
                    binning=1,
                )
                data = await self._camera.get_image_array()
                self._save_frame(data, "flat", filter_name, i + 1, exposure_s)
        finally:
            if self._flat_panel is not None:
                await self._flat_panel.light_off()
                if await has_dust_cover(self._flat_panel):
                    await self._flat_panel.open_cover()

        return CalibrationResult(
            frames_captured=count,
            final_exposure_s=exposure_s,
            filter_name=filter_name,
        )

    async def run_flat_wizard_all_filters(
        self,
        count_per_filter: int,
        target_adu: int,
    ) -> list[CalibrationResult]:
        """Run the flat wizard for every filter in the filter wheel (CAL-020)."""
        if self._fw is None:
            return [await self.run_flat_wizard("", count_per_filter, target_adu)]

        results = []
        for filter_name in self._fw.filter_names:
            await self._fw.move_to(self._fw.filter_names.index(filter_name))
            result = await self.run_flat_wizard(filter_name, count_per_filter, target_adu)
            results.append(result)
        return results

    # --- Sky Flats (CAL-070) -----------------------------------------------

    async def run_sky_flats_all_filters(
        self,
        filters: list[str] | None,
        count: int,
        max_well_depth: int,
        location=None,
        measure: str = "Average",
        exposure_s: float | None = None,
        exposure_increment_s: float = 0.1,
        target_fraction: float = 0.5,
        adu_tolerance: float = 0.10,
        on_filter_start=None,
        on_frame_done=None,
        dark_flats: bool = False,
    ) -> list[CalibrationResult]:
        """Run :meth:`run_sky_flats` once for each of *filters* (``None`` or
        empty to capture through whichever single filter the wheel is
        already on, or with no wheel at all) — the Filter field's "All"
        option (CAL-070). The twilight check and the slew-to-vantage-point/
        tracking-off bracket happen once here, not once per filter, since
        re-slewing between filters would gain nothing: the same sky position
        is still usable across the whole run.

        *on_filter_start(filter_name, index, total)* and *on_frame_done(filter_name,
        frame_index, frame_total)* are optional progress callbacks for a UI
        thread to report through, mirroring ``run_flat_wizard``'s own
        callback-free design plus the countdown-style callbacks the Imaging
        page's capture threads already use elsewhere in this codebase.

        With *dark_flats*, once every filter's flats are done :meth:`_capture_dark_flats` takes
        *count* dark flats per filter at that filter's final flat exposure."""
        try:
            self._require_twilight(location)
            names = list(filters) if filters else ([""] if self._fw is None else [None])
            if names == [None]:
                names = list(self._fw.filter_names)
            self._announce_start("Sky Flats", names, count, dark_flats)
            await self._log_run_settings(
                "Sky Flats", names, count, max_well_depth, target_fraction, adu_tolerance, measure,
                exposure_s, exposure_increment_s)

            results = []
            await self._enter_sky_flat_position(location)
            try:
                for i, filter_name in enumerate(names):
                    if self.stop_requested:
                        break
                    if on_filter_start is not None:
                        on_filter_start(filter_name, i + 1, len(names))
                    await self._select_filter(filter_name, i + 1, len(names))
                    result = await self.run_sky_flats(
                        filter_name or "", count, max_well_depth,
                        measure=measure, exposure_s=exposure_s, exposure_increment_s=exposure_increment_s,
                        target_fraction=target_fraction, adu_tolerance=adu_tolerance,
                        on_frame_done=on_frame_done, _skip_twilight_check=True,
                    )
                    results.append(result)
                if dark_flats and not self.stop_requested:
                    await self._capture_dark_flats(results, count, None)
            finally:
                await self._leave_sky_flat_position()
        except Exception as exc:
            logger.error("Flats run failed: %s", exc, exc_info=not isinstance(exc, FlatCalibrationError))  # noqa: TRY400
            self._notify("flats.failed", "Flats failed", str(exc), "error")
            raise
        self._announce_end(results)
        return results

    async def run_sky_flats(
        self,
        filter_name: str,
        count: int,
        max_well_depth: int,
        location=None,
        measure: str = "Average",
        exposure_s: float | None = None,
        exposure_increment_s: float = 0.1,
        target_fraction: float = 0.5,
        adu_tolerance: float = 0.10,
        on_frame_done=None,
        _skip_twilight_check: bool = False,
    ) -> CalibrationResult:
        """Capture *count* sky flats in *filter_name* (CAL-070): take an
        exposure of the twilight sky, measure its average/median ADU
        (*measure*), and adjust the exposure time to bring that reading to
        *target_fraction* (50% by default) of *max_well_depth* — the value
        set on Equipment > Camera's Max Well Depth field. The same
        convergence loop covers both the initial calibration (an explicit
        *exposure_s* still gets checked and nudged, not just an omitted one)
        and every later frame: twilight sky brightness keeps changing, so
        each of the *count* frames is measured and retaken, adjusting
        exposure again, until it lands within *adu_tolerance* (10%) of the
        target before moving on to the next one — "after each flat adjust
        the exposure and retake if not within 10%", as specified.

        Checks the local twilight window itself (needs *location*, an
        :class:`~galileo.planning.visibility.ObservingLocation`) unless
        *_skip_twilight_check* is set — the normal path,
        :meth:`run_sky_flats_all_filters`, already checked it once and also
        did the mount slew/tracking-off bracket, so a filter-by-filter call
        from there only needs to run the exposure convergence and capture."""
        if not _skip_twilight_check:
            self._require_twilight(location)
        target_adu = max_well_depth * target_fraction
        self._target_fraction = target_fraction
        exposure = exposure_s if exposure_s is not None else exposure_increment_s

        frames_captured = 0
        for i in range(count):
            if self.stop_requested:
                break
            converged = await self._converge_sky_flat_exposure(
                exposure, target_adu, measure, adu_tolerance, exposure_increment_s, filter_name,
            )
            if converged is None:      # stopped mid-convergence, before any frame landed
                break
            exposure, data, started = converged
            await self._keep_frame(data, filter_name, i + 1, count, exposure, started)
            frames_captured += 1
            if on_frame_done is not None:
                on_frame_done(filter_name, i + 1, count)

        return CalibrationResult(frames_captured=frames_captured, final_exposure_s=exposure, filter_name=filter_name)

    async def _converge_sky_flat_exposure(
        self, exposure: float, target_adu: float, measure: str, tolerance: float, increment_s: float,
        filter_name: str = "",
    ):
        """One sky flat: expose, measure, and — while the reading is outside
        *tolerance* of *target_adu* — adjust *exposure* by at least
        *increment_s* and retake, up to a bounded number of attempts.
        Returns ``(exposure_used, frame_data, started)`` for the frame that finally
        landed within tolerance, or ``None`` if ``stop_requested`` was set
        before a frame within tolerance was captured — checked between
        exposures, same as the frame-level Stop check, never mid-exposure."""
        for attempt in range(1, _SKY_FLAT_MAX_ATTEMPTS + 1):
            if self.stop_requested:
                return None
            started = datetime.datetime.now(datetime.UTC)
            await self._camera.start_exposure(duration=exposure, frame_type="Flat Field", binning=1)
            data = await self._camera.get_image_array()
            measured = _mean_adu(data) if measure == "Average" else _median_adu(data)
            target_adu = self._effective_target(target_adu, data)
            accepted = bool(target_adu) and abs(measured - target_adu) / target_adu <= tolerance
            self._log_attempt("Sky Flats", attempt, filter_name, exposure, data, measure, measured, target_adu,
                              tolerance, accepted)
            if accepted:
                return exposure, data, started
            await self._reject_frame(data, filter_name, exposure, started, measured, target_adu)
            wanted = _adjust_sky_flat_exposure(exposure, measured, target_adu, increment_s,
                                               _frame_stats(data)["saturated"])
            logger.info("Flats: sky exposure %.4g s -> %.4g s (measured %.0f, target %.0f)",
                        exposure, wanted, measured, target_adu)
            exposure = wanted
            if not (_SKY_FLAT_MIN_EXPOSURE_S <= exposure <= _SKY_FLAT_MAX_EXPOSURE_S):
                message = (
                    f"Sky Flats: target ADU {target_adu:.0f} not reachable within the "
                    f"{_SKY_FLAT_MIN_EXPOSURE_S:g}s–{_SKY_FLAT_MAX_EXPOSURE_S:g}s exposure range "
                    f"(wanted {exposure:.4g} s; last reading {measured:.0f})."
                )
                logger.error("Flats: %s", message)
                raise FlatCalibrationError(message)
        message = f"Sky Flats: target ADU {target_adu:.0f} not reached after {_SKY_FLAT_MAX_ATTEMPTS} attempts."
        logger.error("Flats: %s", message)
        raise FlatCalibrationError(message)

    # --- Panel flats: Flat Panel / Observatory Panel (CAL-010, CAL-040, CAL-090) ----

    async def run_panel_flats_all_filters(
        self,
        method: str,
        filters: list[str] | None,
        count: int,
        max_well_depth: int | None = None,
        measure: str = "Average",
        exposure_s: float | None = None,
        exposure_increment_s: float = 0.1,
        target_fraction: float = 0.5,
        adu_tolerance: float = 0.10,
        on_filter_start=None,
        on_frame_done=None,
        dark_flats: bool = False,
        initial_brightness: int | None = None,
        max_ramp_factor: float = _PANEL_MAX_RAMP_FACTOR,
        cover_settle_s: float | None = None,
    ) -> list[CalibrationResult]:
        """Capture *count* flats per filter of an artificial light source (CAL-090).

        *method* ``"Flat Panel"`` drives the connected flat-panel device through its port
        (park it — cover closed over the scope — light on, brightness — CAL-040) and switches
        the light off and reopens the cover afterwards;
        ``"Observatory Panel"`` (a fixed panel, dome screen or other light the observer has
        already pointed the scope at) has no device to drive, so only the exposure is tuned.
        Each frame's exposure is converged toward *target_fraction* of *max_well_depth*
        (required, as for Sky Flats) exactly like Sky Flats, and for a Flat Panel the panel
        brightness is rescaled when the target is out of reach of the exposure bounds
        (CAL-010 "or panel brightness"). Raises :class:`FlatCalibrationError` when the target
        still cannot be reached (CAL-050), or a Flat Panel run has no panel connected.

        *exposure_s* is the initial exposure and *initial_brightness* the panel level the run starts
        from (128 if not given); the light is confirmed on before the first exposure. *cover_settle_s*
        is an extra pause (default none) after the cover is reported closed, before the panel is lit,
        for covers that report "closed" while still moving. The exposure never climbs above
        *max_ramp_factor* × the initial exposure — a target out of reach at that exposure is reached
        with panel brightness instead (or, for an Observatory Panel, fails).

        With *dark_flats*, the flats are followed by *count* dark flats per filter (see
        :meth:`_capture_dark_flats`); a Flat Panel is switched off first, its cover still closed."""
        if method not in ("Flat Panel", "Observatory Panel"):
            raise FlatCalibrationError(f"Unknown panel flat method: {method!r}")
        panel = self._flat_panel if method == "Flat Panel" else None
        if method == "Flat Panel" and panel is None:
            raise FlatCalibrationError("Flat Panel flats need a connected flat panel (Equipment > Flat Panel).")
        names = list(filters) if filters else ([""] if self._fw is None else [None])
        if names == [None]:
            names = list(self._fw.filter_names)
        if not max_well_depth:
            raise FlatCalibrationError(
                "Panel flats need the camera's Max Well Depth set on Equipment > Camera "
                "to work out the target ADU."
            )
        target_adu = max_well_depth * target_fraction
        self._target_fraction = target_fraction
        exposure = exposure_s if exposure_s is not None else _PANEL_START_EXPOSURE_S
        self._panel_brightness = int(min(max(initial_brightness or _PANEL_START_BRIGHTNESS, 1), _PANEL_MAX_BRIGHTNESS))
        exposure = min(max(exposure, _PANEL_MIN_EXPOSURE_S), _SKY_FLAT_MAX_EXPOSURE_S)
        self._exposure_cap = min(exposure * max(max_ramp_factor, 1.0), _SKY_FLAT_MAX_EXPOSURE_S)

        results: list[CalibrationResult] = []
        self._announce_start(method, names, count, dark_flats)
        await self._log_run_settings(
            method, names, count, max_well_depth, target_fraction, adu_tolerance, measure,
            exposure_s, exposure_increment_s)
        logger.info("Flats: initial exposure %.4g s, exposure ceiling %.4g s (%.3g x initial), initial panel level %s",
                    exposure, self._exposure_cap, max_ramp_factor, self._panel_brightness if panel else "n/a")
        try:
            if panel is not None:
                covered = await has_dust_cover(panel)
                self._notify("flats.panel", "Flats", "Preparing the flat panel: "
                             + ("cover closed, light on" if covered else "light on"))
                if covered:
                    await panel.close_cover()   # park: cover over the scope so the panel is what it sees
                    await self._wait_cover_closed(panel)
                if covered and cover_settle_s:
                    logger.info("Flats: waiting a further %.3g s (Cover Close Delay) before lighting the panel",
                                cover_settle_s)
                    await asyncio.sleep(max(0.0, float(cover_settle_s)))
                await self._light_panel(panel, self._panel_brightness)
            try:
                for i, filter_name in enumerate(names):
                    if self.stop_requested:
                        break
                    if on_filter_start is not None:
                        on_filter_start(filter_name, i + 1, len(names))
                    await self._select_filter(filter_name, i + 1, len(names))
                    got = 0
                    for n in range(count):
                        if self.stop_requested:
                            break
                        converged = await self._converge_panel_flat_exposure(
                            panel, exposure, target_adu, measure, adu_tolerance, exposure_increment_s,
                            filter_name or "")
                        if converged is None:
                            break
                        exposure, data, started = converged
                        await self._keep_frame(data, filter_name or "", n + 1, count, exposure, started)
                        got += 1
                        if on_frame_done is not None:
                            on_frame_done(filter_name or "", n + 1, count)
                    results.append(CalibrationResult(
                        frames_captured=got, final_exposure_s=exposure, filter_name=filter_name or "",
                        final_brightness=self._panel_brightness if panel is not None else None))
                if dark_flats and not self.stop_requested:
                    await self._capture_dark_flats(results, count, panel)
            finally:
                if panel is not None:
                    try:
                        await panel.light_off()
                        if await has_dust_cover(panel):
                            await panel.open_cover()
                    except Exception:
                        logger.exception("Could not switch the flat panel off after the flats run")
        except Exception as exc:
            logger.error("Flats run failed: %s", exc, exc_info=not isinstance(exc, FlatCalibrationError))  # noqa: TRY400
            self._notify("flats.failed", "Flats failed", str(exc), "error")
            raise
        self._announce_end(results)
        return results

    async def _converge_panel_flat_exposure(
        self, panel, exposure: float, target_adu: float, measure: str, tolerance: float, increment_s: float,
        filter_name: str = "",
    ):
        """One panel flat: expose, measure and retake until within *tolerance* of
        *target_adu*. Out-of-range exposures are clamped and, with a *panel*, the brightness
        is rescaled instead; with no panel (or brightness exhausted) it raises (CAL-050).
        Returns ``(exposure, data, started)``, or ``None`` if stopped before a frame landed."""
        exposure = min(max(exposure, _PANEL_MIN_EXPOSURE_S), self._exposure_cap)
        for attempt in range(1, _SKY_FLAT_MAX_ATTEMPTS + 1):
            if self.stop_requested:
                return None
            started = datetime.datetime.now(datetime.UTC)
            await self._camera.start_exposure(duration=exposure, frame_type="Flat Field", binning=1)
            data = await self._camera.get_image_array()
            measured = _mean_adu(data) if measure == "Average" else _median_adu(data)
            target_adu = self._effective_target(target_adu, data)
            accepted = bool(target_adu) and abs(measured - target_adu) / target_adu <= tolerance
            self._log_attempt("Panel flats", attempt, filter_name, exposure, data, measure, measured, target_adu,
                              tolerance, accepted, panel_brightness=self._panel_brightness if panel else None)
            if accepted:
                return exposure, data, started
            await self._reject_frame(data, filter_name, exposure, started, measured, target_adu)
            wanted = _adjust_sky_flat_exposure(exposure, measured, target_adu, increment_s,
                                               _frame_stats(data)["saturated"])
            logger.info("Flats: panel exposure %.4g s -> %.4g s wanted (measured %.0f, target %.0f)",
                        exposure, wanted, measured, target_adu)
            if _PANEL_MIN_EXPOSURE_S <= wanted <= self._exposure_cap:
                exposure = wanted
                continue
            clamped = min(max(wanted, _PANEL_MIN_EXPOSURE_S), self._exposure_cap)
            if panel is None or (measured <= 0 and self._panel_brightness >= _PANEL_MAX_BRIGHTNESS):
                logger.error("Flats: panel target %.0f unreachable (wanted %.4g s, measured %.0f, brightness %s)",
                             target_adu, wanted, measured, self._panel_brightness)
                raise FlatCalibrationError(
                    f"Panel flats: target ADU {target_adu:.0f} not reachable within the "
                    f"{_PANEL_MIN_EXPOSURE_S:g}s–{self._exposure_cap:g}s exposure range.")
            # Rescale brightness by the shortfall that the clamp could not cover.
            scale = wanted / clamped if clamped else 1.0
            new_level = int(min(max(round(self._panel_brightness * scale), 1), _PANEL_MAX_BRIGHTNESS))
            if new_level == self._panel_brightness:
                logger.error("Flats: panel target %.0f unreachable at brightness %s (wanted %.4g s, measured %.0f)",
                             target_adu, self._panel_brightness, wanted, measured)
                raise FlatCalibrationError(
                    f"Panel flats: target ADU {target_adu:.0f} not reachable at any panel brightness "
                    f"within the {_PANEL_MIN_EXPOSURE_S:g}s–{self._exposure_cap:g}s exposure range.")
            logger.info("Flats: panel brightness %s -> %s (wanted %.4g s, clamped to %.4g s)",
                        self._panel_brightness, new_level, wanted, clamped)
            self._panel_brightness = new_level
            await self._light_panel(panel, new_level)
            self._notify("flats.brightness", "Flats", f"Panel brightness set to {new_level}")
            exposure = clamped
        logger.error("Flats: panel target %.0f not reached after %d attempts", target_adu, _SKY_FLAT_MAX_ATTEMPTS)
        raise FlatCalibrationError(
            f"Panel flats: target ADU {target_adu:.0f} not reached after {_SKY_FLAT_MAX_ATTEMPTS} attempts.")

    async def _wait_cover_closed(self, panel) -> None:
        """Wait until the panel reports its cover closed, so no exposure is taken while it is still moving
        (a cap part-way over the scope gives a frame part white, part black, and a bad first reading).
        A panel that cannot report its cover is given a fixed pause instead."""
        deadline = time.monotonic() + _PANEL_COVER_TIMEOUT_S
        saw_state = False
        while time.monotonic() < deadline and not self.stop_requested:
            getter = getattr(panel, "get_status", None)
            state = None
            if callable(getter):
                try:
                    status = getter()
                    if inspect.isawaitable(status):
                        status = await status
                    state = status.get("cover_state") if isinstance(status, dict) else None
                except Exception:
                    logger.debug("Could not read the flat panel's cover state", exc_info=True)
            if state == "Closed":
                logger.info("Flats: panel cover closed")
                await asyncio.sleep(_PANEL_COVER_SETTLE_S)
                return
            saw_state = saw_state or state is not None
            if state is None and not saw_state:
                await asyncio.sleep(_PANEL_COVER_BLIND_WAIT_S)   # cannot be told: allow the cap time to travel
                return
            await asyncio.sleep(0.5)
        logger.warning("Flats: the panel cover was not reported closed within %.0f s; carrying on", _PANEL_COVER_TIMEOUT_S)

    async def _light_panel(self, panel, level: int) -> None:
        """Set the panel to *level* and make sure it is lit, then give it a moment to settle.

        Brightness is set first and the light switched on after, because some panels ignore a level
        sent while they are off; if the panel can report whether it is lit and says it is not, the
        light is switched on once more (and logged), so the first exposure is never of a dark panel."""
        await panel.set_brightness(level)
        await panel.light_on()
        await asyncio.sleep(_PANEL_SETTLE_S)
        lit = await self._panel_is_lit(panel)
        if lit is False:
            logger.warning("Flats: the panel reports its light off after light_on; switching it on again")
            await panel.set_brightness(level)
            await panel.light_on()
            await asyncio.sleep(_PANEL_SETTLE_S)
            lit = await self._panel_is_lit(panel)
        logger.info("Flats: panel level %s, light %s", level,
                    "on" if lit else "state unknown" if lit is None else "STILL OFF")

    @staticmethod
    async def _panel_is_lit(panel) -> bool | None:
        """Whether the panel says its light is on; ``None`` if it cannot say."""
        getter = getattr(panel, "get_status", None)
        if not callable(getter):
            return None
        try:
            status = getter()
            if inspect.isawaitable(status):
                status = await status
            value = status.get("is_light_on") if isinstance(status, dict) else None
        except Exception:
            logger.debug("Could not read the flat panel's status", exc_info=True)
            return None
        return value if isinstance(value, bool) else None

    def _effective_target(self, target_adu: float, data) -> float:
        """*target_adu* limited to what the frame's pixel type can hold.

        The target is derived from Max Well Depth, which is in *electrons*, but the frame is in
        ADU: the two only agree at 1 e-/ADU, and the sensor's full-scale ADU (65535 for 16-bit
        data) is what actually bounds the reading. A well depth above the pixel ceiling would
        otherwise put the target past anything the camera can output. Clamped to
        ``target_fraction`` of the ceiling, and logged once per run."""
        ceiling = _adc_ceiling(data)
        if not ceiling or not target_adu:
            return target_adu
        clamped = ceiling * self._target_fraction
        if target_adu <= clamped:
            return target_adu
        if not self._target_clamp_logged:
            self._target_clamp_logged = True
            logger.warning(
                "Flats: target %.0f ADU (%.0f%% of Max Well Depth, in electrons) exceeds what %s pixels can "
                "hold; using %.0f ADU (%.0f%% of %d) instead.",
                target_adu, self._target_fraction * 100, getattr(data, "dtype", "?"), clamped,
                self._target_fraction * 100, ceiling)
        return clamped

    async def _log_run_settings(self, method, names, count, max_well_depth, target_fraction, tolerance, measure,
                                exposure_s, increment_s) -> None:
        """One INFO block at the start of a flats run: everything that decides what the run will do."""
        self._target_clamp_logged = False
        gain = offset = None
        reader = getattr(self._camera, "read_gain_offset", None)
        if callable(reader):
            try:
                reading = await reader()
                gain, offset = reading.get("gain"), reading.get("offset")
            except Exception:
                logger.debug("Could not read the camera's gain/offset for the flats log", exc_info=True)
        logger.info(
            "Flats run: method=%s pier=%r filters=%s count=%d max_well_depth=%s e- target_fraction=%.2f "
            "nominal_target=%.0f ADU tolerance=%.0f%% measure=%s start_exposure=%s increment=%.3g s "
            "camera_gain=%s camera_offset=%s flat_panel=%s mount=%s",
            method, self._pier_name, [n or "(none)" for n in names], count, max_well_depth, target_fraction,
            (max_well_depth or 0) * target_fraction, tolerance * 100, measure,
            f"{exposure_s:.4g} s" if exposure_s is not None else "auto", increment_s, gain, offset,
            self._flat_panel is not None, self._mount is not None)

    def _log_attempt(self, what: str, attempt: int, filter_name: str, exposure: float, data, measure: str,
                     measured: float, target_adu: float, tolerance: float, accepted: bool,
                     panel_brightness=None) -> None:
        """One INFO line per test exposure: what was taken, what it read, and the verdict."""
        stats = _frame_stats(data)
        error = (measured - target_adu) / target_adu * 100 if target_adu else float("nan")
        extra = f" panel_brightness={panel_brightness}" if panel_brightness is not None else ""
        logger.info(
            "Flats: %s filter=%r attempt %d/%d exposure=%.4g s %s=%.0f target=%.0f (%+.1f%%, tolerance ±%.0f%%) "
            "min=%s max=%s dtype=%s shape=%s%s -> %s",
            what, filter_name or "(none)", attempt, _SKY_FLAT_MAX_ATTEMPTS, exposure, measure.lower(), measured,
            target_adu, error, tolerance * 100, stats["min"], stats["max"], stats["dtype"], stats["shape"], extra,
            "accepted" if accepted else "rejected")
        if stats["saturated"]:
            logger.warning("Flats: frame is saturated at %s (max == pixel ceiling); the exposure is too long "
                           "or the light too bright", stats["max"])

    def _require_twilight(self, location) -> None:
        from galileo.planning.visibility import is_twilight
        if location is None or not is_twilight(location):
            raise OutsideTwilightError(
                "Sky Flats only works during local dawn or dusk twilight — the sky is either too "
                "bright (still daylight) or too dark (full night) right now."
            )

    async def _enter_sky_flat_position(self, location) -> None:
        """Slew to the Sky Flats vantage point (East, high altitude, away from bright
        stars) and turn tracking off, so any star in frame trails into a faint streak
        rather than staying a sharp point (CAL-070)."""
        if self._mount is None:
            return
        from galileo.planning.visibility import altaz_to_radec_deg
        radec = altaz_to_radec_deg(SKY_FLAT_ALTITUDE_DEG, SKY_FLAT_AZIMUTH_DEG, location) if location else None
        if radec is not None:
            self._notify("flats.position", "Flats", "Slewing to the sky-flat position")
            await self._mount.slew_to_coordinates(radec[0], radec[1])
        self._notify("flats.position", "Flats", "Turning tracking off")
        await self._mount.set_tracking(False)

    async def _leave_sky_flat_position(self) -> None:
        """Restore tracking once the Sky Flats run ends, successfully or not."""
        if self._mount is None:
            return
        try:
            await self._mount.set_tracking(True)
        except Exception:
            logger.exception("Could not restore mount tracking after Sky Flats")

    async def capture_darks(
        self,
        exposure_s: float,
        count: int,
        binning: int = 1,
    ) -> CalibrationResult:
        """Capture *count* dark frames at *exposure_s* (CAL-030)."""
        for i in range(count):
            await self._camera.start_exposure(duration=exposure_s, frame_type="Dark Frame", binning=binning)
            data = await self._camera.get_image_array()
            self._save_frame(data, "dark", "", i + 1, exposure_s)
        return CalibrationResult(frames_captured=count, final_exposure_s=exposure_s)

    async def capture_biases(self, count: int, binning: int = 1) -> CalibrationResult:
        """Capture *count* bias frames (CAL-030)."""
        for i in range(count):
            await self._camera.start_exposure(duration=0.001, frame_type="Bias Frame", binning=binning)
            data = await self._camera.get_image_array()
            self._save_frame(data, "bias", "", i + 1, 0.001)
        return CalibrationResult(frames_captured=count, final_exposure_s=0.001)

    # --- Progress notices and frame delivery (CAL-110) ---------------------

    def _notify(self, kind: str, title: str, message: str = "", severity: str = "info") -> None:
        from galileo.notices import post_notice
        if self._pier_name:
            message = f"{message} — {self._pier_name}" if message else self._pier_name
        post_notice(kind, title, message, severity, pier=self._pier_name)

    def _announce_start(self, method: str, names: list, count: int, dark_flats: bool = False) -> None:
        filters = ", ".join(str(n) for n in names if n)
        what = f"{method}: {count} frame(s)" + (f" in each of {filters}" if filters else "")
        if dark_flats:
            what += ", then the same number of dark flats"
        self._notify("flats.started", "Flats starting", what)
        if self._frames is not None:
            self._frames.series_total, self._frames.series_done = count * len(names) * (2 if dark_flats else 1), 0
            self._frames.library_ids = []

    def _announce_end(self, results: list) -> None:
        total = sum(r.frames_captured for r in results)
        logger.info("Flats run %s: %d frame(s) captured (%s)", "stopped" if self.stop_requested else "complete", total,
                    ", ".join(f"{r.filter_name or '(none)'}: {r.frames_captured} @ {r.final_exposure_s:.4g} s"
                              for r in results))
        if self.stop_requested:
            self._notify("flats.stopped", "Flats stopped", f"{total} frame(s) captured", "warning")
        else:
            self._notify("flats.finished", "Flats complete", f"{total} frame(s) captured", "success")

    async def _capture_dark_flats(self, results: list, count: int, panel) -> None:
        """Dark flats (Library: ``flatdark``): *count* dark frames per filter at that filter's final
        flat exposure, taken right after the flats so gain, offset, binning and sensor temperature are
        the flats' own. They calibrate the flats (removing bias and thermal signal) the way a dark
        calibrates a light, and the Library links them to their flats by exposure and temperature.

        The sensor must see no light. A Flat Panel run switches the panel off with the cover still
        closed over the scope; for any other method the caller has to have made the optics dark
        (cap, or a camera whose shutter closes for a dark frame) — the dialog asks first."""
        todo = [r for r in results if r.frames_captured > 0]
        if not todo:
            return
        if panel is not None:
            self._notify("flats.darks", "Flats", "Switching the flat panel off for the dark flats")
            await panel.light_off()
        else:
            logger.warning("Flats: taking dark flats with no flat panel to switch off; the optics must already "
                           "be dark or these frames will contain light")
        logger.info("Flats: dark flats for %s, %d frame(s) each",
                    ", ".join(f"{r.filter_name or '(none)'} @ {r.final_exposure_s:.4g} s" for r in todo), count)
        for i, result in enumerate(todo):
            if self.stop_requested:
                break
            await self._select_filter(result.filter_name, i + 1, len(todo), what="taking dark flats")
            for n in range(count):
                if self.stop_requested:
                    break
                started = datetime.datetime.now(datetime.UTC)
                await self._camera.start_exposure(duration=result.final_exposure_s, frame_type="Flat Dark", binning=1)
                data = await self._camera.get_image_array()
                self._log_dark_flat(result, n + 1, count, data)
                await self._keep_frame(data, result.filter_name, n + 1, count, result.final_exposure_s, started,
                                       kind="Flat Dark")

    def _log_dark_flat(self, result, index: int, count: int, data) -> None:
        stats = _frame_stats(data)
        logger.info("Flats: dark flat filter=%r %d/%d exposure=%.4g s mean=%.1f min=%s max=%s dtype=%s",
                    result.filter_name or "(none)", index, count, result.final_exposure_s, _mean_adu(data),
                    stats["min"], stats["max"], stats["dtype"])

    async def _select_filter(self, filter_name: str, index: int, total: int,
                             what: str = "finding the exposure") -> None:
        label = f"Filter {filter_name}" if filter_name else "No filter selection"
        self._notify("flats.filter", "Flats", f"{label} ({index} of {total}): {what}")
        if self._fw is not None and filter_name:
            await self._fw.move_to(self._fw.filter_names.index(filter_name))

    async def _reject_frame(self, data, filter_name: str, exposure: float, started, measured: float,
                            target_adu: float) -> None:
        """A test exposure outside the ADU tolerance: show it and say why it is being retaken."""
        reading = f"{exposure:.3g} s gave ADU {measured:.0f}, target {target_adu:.0f}"
        self._notify("flats.adjusting", "Flats: adjusting exposure", reading)
        await self._present(data, filter_name, exposure, started, False, f"Flats · test exposure {reading} · not saved")

    async def _keep_frame(self, data, filter_name: str, index: int, count: int, exposure: float, started,
                          kind: str = "Flat") -> None:
        """A flat within tolerance (or, with *kind* "Flat Dark", a dark flat): save it, file it in the
        Library, show it and report it."""
        label = f"{filter_name}, " if filter_name else ""
        what = f"{label}frame {index} of {count}, {exposure:.3g} s"
        if kind != "Flat":
            what = f"{kind.lower()} {what}"
        if self._frames is None or data is None:
            path = self._save_frame(data, kind.replace(" ", "").lower() if kind != "Flat" else "flat",
                                    filter_name, index, exposure)
            if path is not None:
                self._register_with_library(path)
            problem = "" if path is not None else "The frame could not be saved — see the log."
        else:
            problem = await self._present(data, filter_name, exposure, started, True, f"Flats · {what}", kind)
        self._notify("flats.frame", "Flat captured" if kind == "Flat" else "Dark flat captured", f"{what}. {problem}" if problem else what,
                     "warning" if problem else "success")

    async def _present(self, data, filter_name: str, exposure: float, started, save: bool, status: str,
                       frame_type: str = "Flat") -> str:
        """Hand a frame to the Imaging screen's service; returns why it was not saved, if it was not.
        A preview problem is logged rather than allowed to end the run."""
        if self._frames is None or data is None:
            return ""
        try:
            await self._frames.present_frame(data, exposure, filter_name, frame_type, started, save=save, status=status)
        except Exception:
            logger.exception("Could not show or save a flat frame")
            return "The frame could not be shown or saved — see the log." if save else ""
        return self._frames.library_note if save else ""

    # --- Private helpers -------------------------------------------------

    async def _find_flat_exposure(
        self,
        target_adu: int,
        tolerance: float,
        min_exp: float,
        max_exp: float,
    ) -> float:
        """Binary-search for the exposure that produces *target_adu* (CAL-010)."""
        exposure_s = (min_exp + max_exp) / 2.0
        lo, hi = min_exp, max_exp

        for _ in range(12):   # max 12 binary-search iterations
            await self._camera.start_exposure(duration=exposure_s, frame_type="Flat Field")
            data = await self._camera.get_image_array()
            mean_adu = _mean_adu(data)

            rel_error = abs(mean_adu - target_adu) / target_adu
            if rel_error <= tolerance:
                return exposure_s

            if mean_adu < target_adu:
                lo = exposure_s
            else:
                hi = exposure_s
            exposure_s = (lo + hi) / 2.0

            if exposure_s >= max_exp * 0.99:
                raise FlatCalibrationError(
                    f"target ADU {target_adu} not reachable within {max_exp}s"
                )

        return exposure_s

    def _save_frame(self, data, frame_type: str, filter_name: str, idx: int, exp: float) -> Path | None:
        """Write *data* as a FITS calibration frame; returns the path written, or
        ``None`` on failure (logged, not raised — a failed save shouldn't abort
        the rest of a capture run)."""
        try:
            import numpy as np
            from astropy.io import fits
            if data is None:
                data = np.zeros((10, 10), dtype=np.float32)
            name = f"{frame_type}_{filter_name}_{idx:04d}.fits".lstrip("_")
            path = self._output_dir / frame_type / name
            path.parent.mkdir(parents=True, exist_ok=True)
            hdr = fits.Header()
            hdr["IMAGETYP"] = frame_type
            hdr["FILTER"] = filter_name
            hdr["EXPTIME"] = exp
            # Required by the Library's ingest validator (galileo.library.core.file_processing) —
            # without it, register_capture() rejects the frame outright.
            hdr["DATE-OBS"] = datetime.datetime.now(datetime.UTC).isoformat()
            fits.PrimaryHDU(data, header=hdr).writeto(path, overwrite=True)
            return path
        except Exception:
            logger.exception("Failed to save calibration frame")
            return None

    def _register_with_library(self, path: Path) -> None:
        """Catalog a Sky Flats frame into the Library (CAL-070): moves it out of
        the scratch output folder into the repository, the same way a manual
        Imaging-tab capture is filed (``LibraryRegistrar.register_capture``).
        Logged, not raised, on failure — a frame that couldn't be filed is just
        left where :meth:`_save_frame` wrote it, rather than losing the run."""
        try:
            from galileo.library.registrar import LibraryRegistrar
            if LibraryRegistrar().register_capture(path) is None:
                logger.warning("Sky Flats frame was not added to the Library: %s", path)
        except Exception:
            logger.exception("Could not register Sky Flats frame with the Library: %s", path)


def _adc_ceiling(data) -> int | None:
    """The largest value *data*'s integer pixel type can hold (65535 for uint16), else ``None``."""
    try:
        import numpy as np
        dtype = getattr(data, "dtype", None)
        if dtype is not None and np.issubdtype(dtype, np.integer):
            return int(np.iinfo(dtype).max)
    except Exception:
        logger.debug("Could not work out the pixel ceiling", exc_info=True)
    return None


def _frame_stats(data) -> dict:
    """Min/max/dtype/shape of a frame for the log, tolerant of anything that is not an array."""
    out = {"min": "?", "max": "?", "dtype": "?", "shape": "?", "saturated": False}
    try:
        import numpy as np
        arr = np.asarray(data)
        lo, hi = arr.min(), arr.max()
        out.update(min=f"{lo:g}", max=f"{hi:g}", dtype=str(arr.dtype), shape=tuple(arr.shape))
        ceiling = _adc_ceiling(arr)
        out["saturated"] = bool(ceiling and hi >= ceiling)
    except Exception:
        logger.debug("Could not take frame statistics for the log", exc_info=True)
    return out


def _mean_adu(data) -> float:
    try:
        import numpy as np
        return float(np.mean(data))
    except Exception:
        return 0.0


def _median_adu(data) -> float:
    try:
        import numpy as np
        return float(np.median(data))
    except Exception:
        return 0.0


def _adjust_sky_flat_exposure(current: float, measured_adu: float, target_adu: float, increment_s: float,
                              saturated: bool = False) -> float:
    """Move *current* toward producing *target_adu*, for the flats convergence loops (CAL-070, CAL-090).

    ADU is roughly proportional to exposure time, so a ratio step normally gets there in one or two
    attempts. Three things keep it from misbehaving:

    * the ratio is limited to a factor of 10 either way per step, because a reading near the camera's
      bias level (or a clipped one) says little about how far off the exposure really is;
    * a *saturated* frame (clipped at the pixel ceiling) understates how bright it was, so the exposure
      at least halves;
    * a reading of zero or below, where the ratio is meaningless, moves by *increment_s* — and no
      step is ever forced up to *increment_s* otherwise: a fixed minimum step bigger than the exposure
      itself (0.1 s against a 0.1 s exposure) made the search flip between a saturated frame and a
      near-empty one for ever."""
    if measured_adu <= 0:
        return current + min(increment_s, max(current, _SKY_FLAT_MIN_EXPOSURE_S))
    factor = min(max(target_adu / measured_adu, 0.1), 10.0)
    if saturated:
        factor = min(factor, 0.5)
    return max(current * factor, _SKY_FLAT_MIN_EXPOSURE_S)
