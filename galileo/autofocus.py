# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Autofocus service — HFR curve fitting and focuser control (FOC-010 … FOC-080)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
from dataclasses import dataclass, replace
from pathlib import Path

from galileo.bus import FocusCompleteEvent, FocusExposureStartedEvent, FocusFrameEvent, FocusStartedEvent, get_bus
from galileo.core.compute import run_cpu
from galileo.exceptions import FocuserHalted
from galileo.focuser_motion import approach, travel_range
from galileo.star_measure import StarMeasurement, camera_measure_options, describe, measure_stars

logger = logging.getLogger(__name__)

# Pause after a focuser move before the next exposure, unless the Pier's settings say otherwise (FOC-070).
DEFAULT_SETTLE_S = 1.0


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class AutofocusParams:
    """Configuration for one autofocus run (FOC-070)."""
    step_size: int = 200
    num_points: int = 9
    exposure_s: float = 3.0
    backlash_compensation: int = 0
    filter_name: str = ""
    binning: int = 1
    settle_s: float = DEFAULT_SETTLE_S


@dataclass
class AutofocusResult:
    """Result of one autofocus run."""
    success: bool
    best_position: int = 0
    failure_reason: str = ""
    sample_points: list[tuple[int, float | None]] | None = None
    curve_coefficients: tuple | None = None
    # Focuser positions whose HFR was left out of the fit because the reading looked unreliable (see
    # :func:`unreliable_points`); they are still in ``sample_points``.
    rejected_positions: list[int] | None = None


@dataclass
class FilterOffset:
    """One filter's saved offset state from the Focus screen's Filter Offsets
    dialog (EQP-FW-020): up to four measured best-focus positions and the
    resulting offset relative to the Pier's Primary filter — ``None`` until
    an offset has actually been computed for this filter (e.g. no Primary
    filter's average was available yet when it was measured)."""
    filter_name: str
    is_primary: bool = False
    measurements: tuple[int | None, int | None, int | None, int | None] = (None, None, None, None)
    offset_steps: int | None = None

    @property
    def average_position(self) -> int | None:
        """Mean of whichever measurements are present, or ``None`` if there are none."""
        values = [m for m in self.measurements if m is not None]
        return round(sum(values) / len(values)) if values else None


def compute_filter_offsets(offsets: list[FilterOffset]) -> list[FilterOffset]:
    """*offsets* with every ``offset_steps`` restated from the stored measurements: the filter's average best
    focus minus the Primary filter's, which is the move from the Primary's focus to the filter's (FOC-060).
    ``None`` where either filter has no measurements."""
    primary = next((o for o in offsets if o.is_primary), None)
    base = primary.average_position if primary is not None else None
    restated = []
    for offset in offsets:
        average = offset.average_position
        steps = None if average is None or base is None else average - base
        restated.append(replace(offset, offset_steps=steps))
    return restated


# ---------------------------------------------------------------------------
# Curve fitting
# ---------------------------------------------------------------------------

def fit_parabola(positions: list[int], hfr_values: list[float]) -> tuple:
    """Fit a parabola to (position, HFR) pairs; return (a, b, c) coefficients."""
    import numpy as np
    coeffs = np.polyfit(positions, hfr_values, 2)
    return tuple(float(c) for c in coeffs)


# A reading with fewer than this fraction of the sweep's best star count, and a below-median HFR, is
# treated as unreliable.
MIN_STAR_FRACTION = 0.5
# The fewest readings the parabola fit may be left with after unreliable ones are dropped.
MIN_FIT_POINTS = 4


def unreliable_points(hfr_values: list[float | None], star_counts: list[int]) -> list[bool]:
    """For each reading, whether its HFR should be left out of the fit.

    The star count says how much to trust an HFR. Genuinely defocused frames also lose stars, but
    their HFR is *high*; a *low* HFR from few stars is what a hot pixel, a noise speck or a couple of
    leftover bright stars looks like, and it drags the V-curve out of shape. So a reading is dropped
    when it has no value or no stars at all, or when it has less
    than ``MIN_STAR_FRACTION`` of the sweep's highest star count *and* an HFR below the sweep's median.
    A negative count means "not measured" and is never judged."""
    if not hfr_values:
        return []
    ordered = sorted(h for h in hfr_values if h is not None)
    median_hfr = ordered[len(ordered) // 2] if ordered else 0.0
    best_count = max(star_counts) if star_counts else 0
    return [
        hfr is None or count == 0 or (0 <= count < MIN_STAR_FRACTION * best_count and hfr < median_hfr)
        for hfr, count in zip(hfr_values, star_counts, strict=True)
    ]


def vertex_of_parabola(coeffs: tuple) -> float:
    """Return the x-coordinate (focuser position) of the parabola's vertex."""
    a, b, _c = coeffs
    if a == 0:
        return 0.0
    return -b / (2 * a)


# ---------------------------------------------------------------------------
# Autofocus service
# ---------------------------------------------------------------------------

class AutofocusService:
    """Runs an autofocus routine using HFR measurements at multiple positions."""

    def __init__(
        self,
        camera=None,
        focuser=None,
        output_dir: Path | str = ".",
        event_bus=None,
        exposure_s: float = AutofocusParams.exposure_s,
        backlash_compensation: int = AutofocusParams.backlash_compensation,
        pier_key=None,
        filter_offsets: dict[str, int] | None = None,
        gain: int | None = None,
        offset: int | None = None,
        binning: int = AutofocusParams.binning,
        step_size: int = AutofocusParams.step_size,
        settle_s: float | None = None,
        rig: tuple[str | None, str | None] | None = None,
    ) -> None:
        self._camera = camera
        # (telescope, camera) names, for finding the matching dark master; None subtracts none.
        self.rig = rig
        self._last_measurement: StarMeasurement | None = None
        # Camera gain/offset for the focus exposures; None/0 leaves the camera's own setting alone.
        self.gain = gain
        self.offset = offset
        # Camera binning (both axes) of the focus exposures; 1 is unbinned.
        self.binning = binning
        self._focuser = focuser
        self._output_dir = Path(output_dir)
        self._event_bus = event_bus
        # Carried on every published event so a listener subscribed process-wide
        # (the Focus screen) can tell which Pier's run this is — two Piers can
        # each have their own AutofocusService running at once.
        self.pier_key = pier_key
        self.exposure_s = exposure_s
        self.backlash_compensation = backlash_compensation
        # The sweep's step: with no backlash set, moves overshoot by two of these (FOC-070).
        self.step_size = step_size
        self.settle_s = DEFAULT_SETTLE_S if settle_s is None else settle_s
        # Where the last move ended, if it got there going outward: the next outward move needs no overshoot.
        self._reached: int | None = None
        # filter_name -> offset_steps, consumed by apply_filter_offset (FOC-060).
        # Seeded from the Pier's saved Filter Offsets (galileo.observatory.get_filter_offset_steps)
        # by whichever caller is applying an offset outside of a sweep's own run.
        self._filter_offsets: dict[str, int] = dict(filter_offsets or {})
        self._current_position: int = 5000
        self._last_best_position: int | None = None
        self._last_star_count: int = -1     # stars found in the most recent measurement (-1: not measured)
        self._cancelled = False
        self.last_run: AutofocusResult | None = None

    # --- Public API -------------------------------------------------------

    @property
    def overshoot(self) -> int:
        """How far below a target a move starts, so that it arrives going outward (FOC-070)."""
        return self.backlash_compensation if self.backlash_compensation > 0 else 2 * self.step_size

    def cancel(self) -> None:
        """Ask a running :meth:`run` to stop: a focuser move in progress is halted, or the exposure in progress
        is finished; it then puts the focuser back where it started and reports a failure."""
        self._cancelled = True

    async def run(self, step_size: int = 200, num_points: int = 9) -> AutofocusResult:
        """Sweep the focuser across *num_points* positions and fit a curve (FOC-010).

        Publishes a ``FocusStartedEvent``, a ``FocusFrameEvent`` per measured
        exposure and, however the run ends, a ``FocusCompleteEvent``, so screens
        can follow a run started from anywhere (the Focus screen, a session
        trigger)."""
        self._cancelled = False
        self._reached = None
        self.step_size = step_size
        self._samples: list[tuple[int, float | None]] = []
        initial_position = self._get_current_position()
        refusal = ""
        try:
            positions = self._plan_sweep(initial_position, step_size, num_points)
        except ValueError as exc:
            positions, refusal = [], str(exc)
        self._publish(FocusStartedEvent(
            source="autofocus", positions=positions, initial_position=initial_position,
            step_size=step_size, num_points=num_points, pier_key=self.pier_key,
        ))
        logger.info("Autofocus started: %d points, %d steps apart, from position %d.",
                    num_points, step_size, initial_position)
        result = AutofocusResult(success=False, failure_reason="Autofocus did not complete")
        try:
            if refusal:
                result = self.last_run = AutofocusResult(success=False, failure_reason=refusal, sample_points=[])
                return result
            result = await self._sweep(initial_position, positions)
            return result
        except FocuserHalted as exc:
            # Halted by cancel(): go back. Halted by anything else: stay put, a halt means stop.
            if self._cancelled:
                await self._return_to(initial_position)
            result = self.last_run = AutofocusResult(
                success=False, failure_reason="Cancelled" if self._cancelled else str(exc),
                sample_points=list(self._samples))
            return result
        except Exception as exc:
            result = AutofocusResult(success=False, failure_reason=str(exc))
            await self._return_to(initial_position)
            raise
        finally:
            if result.success:
                logger.info("Autofocus complete: best focus at position %d.", result.best_position)
            else:
                logger.warning("Autofocus failed: %s.", result.failure_reason)
            self._publish(FocusCompleteEvent(source="autofocus", result=result, pier_key=self.pier_key))

    async def _sweep(self, initial_position: int, positions: list[int]) -> AutofocusResult:
        hfr_values: list[float | None] = []
        star_counts: list[int] = []

        for pos in positions:
            await self._move_to(pos)
            if not self._cancelled:
                hfr = await self._measure_hfr()
                if hfr is not None and not math.isfinite(hfr):
                    hfr = None
                hfr_values.append(hfr)
                star_counts.append(self._last_star_count)
                self._samples.append((pos, hfr))
            if self._cancelled:
                await self._return_to(initial_position)
                result = AutofocusResult(success=False, failure_reason="Cancelled", sample_points=list(self._samples))
                self.last_run = result
                return result

        # Validate measurements
        if len({h for h in hfr_values if h is not None}) < 2:
            await self._return_to(initial_position)
            why = self._last_measurement.reason if self._last_measurement is not None else ""
            result = AutofocusResult(
                success=False,
                failure_reason="No valid HFR measurements — check camera/stars" + (f" ({why})" if why else ""),
                sample_points=list(zip(positions, hfr_values, strict=False)),
            )
            self.last_run = result
            return result

        try:
            # Leave out readings the star count says to distrust, and say so in the log.
            drop = unreliable_points(hfr_values, star_counts)
            rejected = [p for p, bad in zip(positions, drop, strict=True) if bad]
            for p, h, n, bad in zip(positions, hfr_values, star_counts, drop, strict=True):
                if bad:
                    logger.warning("Autofocus: ignoring position %d (HFR %s from %d stars) — too few stars "
                                   "for that HFR to be trusted.", p, describe(h), n)
            kept = [(p, h) for p, h, bad in zip(positions, hfr_values, drop, strict=True) if not bad]
            if len(kept) < MIN_FIT_POINTS:
                raise ValueError(f"Only {len(kept)} of {len(positions)} readings had enough stars to trust — "
                                 f"try a longer exposure or a smaller step size")
            coeffs = fit_parabola([p for p, _ in kept], [h for _, h in kept])
            if coeffs[0] <= 0:
                # HFR must be a V/U-shaped (concave-up) function of position; a downward parabola
                # has a maximum, not a focus point, so moving to its vertex would be worst focus.
                raise ValueError("HFR curve is inverted (no minimum in the sampled range) — "
                                 "widen the step size or check the star measurements")
            vertex = vertex_of_parabola(coeffs)
            if not min(positions) <= vertex <= max(positions):
                # A nearly flat curve puts its minimum far from anything measured; moving there would be a
                # guess, and can drive the focuser to the end of its travel (FOC-030).
                side = "below" if vertex < min(positions) else "above"
                raise ValueError(f"Best focus is outside the swept range ({min(positions)} to {max(positions)}), "
                                 f"{side} it — move the focuser that way or widen the step size")
            best = self._within_travel(round(vertex))
            self._last_best_position = best
        except Exception as exc:
            await self._return_to(initial_position)
            result = AutofocusResult(
                success=False,
                failure_reason=str(exc),
                sample_points=list(zip(positions, hfr_values, strict=False)),
            )
            self.last_run = result
            return result

        # FOC-020: the routine isn't done at "computed the best position" — it
        # must actually move the focuser there and confirm with an exposure.
        await self.apply_and_confirm(best)
        result = AutofocusResult(
            success=True,
            best_position=best,
            sample_points=list(zip(positions, hfr_values, strict=False)),
            curve_coefficients=coeffs,
            rejected_positions=rejected,
        )
        self.last_run = result
        return result

    async def apply_and_confirm(self, best_position: int) -> None:
        """Move to *best_position* and take a confirmation exposure (FOC-020),
        so whatever is watching the run gets a look at focus at the position
        actually used, not just the last sweep sample."""
        await self._move_to(best_position)
        await self._measure_hfr(confirm=True)

    async def run_manual(self, step_size: int = 200, num_points: int = 9) -> AutofocusResult:
        """User-initiated autofocus run (FOC-050)."""
        return await self.run(step_size=step_size, num_points=num_points)

    async def run_triggered(self, reason: str = "", threshold: float = 0.0) -> AutofocusResult:
        """Trigger-initiated autofocus run (FOC-050)."""
        return await self.run()

    async def move_to(self, position: int) -> None:
        """Move the focuser to *position* the way a sweep move does (approach side, overshoot, settle)."""
        await self._move_to(position)

    async def measure_once(self) -> tuple | None:
        """Take one exposure at the current focuser position and return
        ``(frame, StarMeasurement)``, or ``None`` if the camera returned
        no frame — used for a manual focus capture/loop, outside of a sweep
        and without publishing a ``FocusFrameEvent``."""
        if self._camera is None:
            return None
        self._publish(FocusExposureStartedEvent(
            source="autofocus", duration_s=self.exposure_s, binning=self.binning, pier_key=self.pier_key,
        ))
        await self._camera.start_exposure(duration=self.exposure_s, **self._exposure_options())
        frame = await self._camera.get_image_array()
        if frame is None:
            return None
        return frame, await self._measure_frame(frame)

    async def apply_filter_offset(self, from_filter: str, to_filter: str) -> None:
        """Move the focuser by the delta between filter offsets (FOC-060). Nothing moves unless both
        filters have a saved offset: an unmeasured filter is unknown, not zero."""
        if from_filter not in self._filter_offsets or to_filter not in self._filter_offsets:
            logger.info("No focus offset applied from %s to %s: not measured for both.", from_filter, to_filter)
            return
        delta = self._filter_offsets[to_filter] - self._filter_offsets[from_filter]
        if delta:
            await self._move_to(self._current_position + delta)

    async def run_aberration_inspection(self) -> AberrationResult | None:
        """Compute per-region HFR indicators across the frame (FOC-080)."""
        frame = await self._camera.get_image_array()
        if frame is None:
            return None
        return await run_cpu(_compute_regional_hfr, frame, await self._measure_options())

    # --- Private helpers --------------------------------------------------

    def _exposure_options(self) -> dict:
        options = {}
        if self.gain:
            options["gain"] = int(self.gain)
        if self.offset:
            options["offset"] = int(self.offset)
        if self.binning > 1:        # the adapters take an omitted binning as 1
            options["binning"] = int(self.binning)
        return options

    def _get_current_position(self) -> int:
        if self._focuser is not None:
            return int(getattr(self._focuser, "position", self._current_position))
        return self._current_position

    def _plan_sweep(self, center: int, step: int, num: int) -> list[int]:
        """The sweep positions about *center*, shifted as needed to fit the focuser's travel with room below
        the first for its approach. Raises ``ValueError`` if they cannot fit (FOC-030)."""
        positions = self._sample_positions(center, step, num)
        if self._focuser is None:
            return positions
        low, high = travel_range(self._focuser)
        floor = None if low is None else low + self.overshoot
        if floor is not None and high is not None and positions[-1] - positions[0] > high - floor:
            raise ValueError(
                f"The focuser's travel range ({low} to {high}) is too small for this sweep, which needs "
                f"{positions[-1] - positions[0] + self.overshoot} steps — reduce the step size or number of points")
        shift = 0
        if floor is not None and positions[0] < floor:
            shift = floor - positions[0]
        elif high is not None and positions[-1] > high:
            shift = high - positions[-1]
        return [p + shift for p in positions]

    def _within_travel(self, position: int) -> int:
        if self._focuser is None:
            return position
        low, high = travel_range(self._focuser)
        if low is not None:
            position = max(low, position)
        return position if high is None else min(high, position)

    async def _move_to(self, position: int, *, interruptible: bool = True) -> None:
        """Move so as to arrive going outward, then let the focuser settle (FOC-070)."""
        self._current_position = position
        if self._focuser is None:
            return
        position = self._current_position = self._within_travel(position)
        at = getattr(self._focuser, "position", None)
        continuing = self._reached is not None and at == self._reached and position >= self._reached
        self._reached = None
        low = travel_range(self._focuser)[0]
        await approach(lambda p: self._send_move(p, interruptible), position, 0 if continuing else self.overshoot, low)
        self._reached = position
        await self._settle(interruptible)

    async def _send_move(self, position: int, interruptible: bool) -> None:
        """One focuser move, halted if the run is cancelled while it is in progress."""
        move = asyncio.ensure_future(self._focuser.move_to(position))
        while not move.done():
            await asyncio.wait({move}, timeout=0.1)
            if interruptible and self._cancelled and not move.done():
                halt = getattr(self._focuser, "halt", None)
                if callable(halt):
                    halted = halt()
                    if hasattr(halted, "__await__"):
                        await halted
                break
        await move

    async def _settle(self, interruptible: bool) -> None:
        remaining = self.settle_s
        while remaining > 0 and not (interruptible and self._cancelled):
            await asyncio.sleep(min(0.1, remaining))
            remaining -= 0.1

    async def _return_to(self, position: int) -> None:
        """Put the focuser back after a run that did not succeed; a failure to do so is only logged, so that
        it does not replace the reason the run ended."""
        try:
            await self._move_to(position, interruptible=False)
        except Exception:
            logger.exception("Could not return the focuser to position %d", position)

    async def _measure_options(self) -> dict:
        """What :func:`galileo.star_measure.measure_stars` needs to know about this camera's frames."""
        options = await camera_measure_options(self._camera, binning=self.binning)
        if self.rig is not None:
            from galileo.dark_master import dark_path_for
            path = await asyncio.to_thread(dark_path_for, self.rig, self.exposure_s, self.binning)
            if path:
                options["dark_path"] = path
        return options

    async def _measure_frame(self, frame) -> StarMeasurement:
        # SEP holds the GIL for the whole extraction (seconds on a full frame), so a thread would
        # still freeze the UI — it has to be a worker process (NFR-PERF-020).
        return await run_cpu(measure_stars, frame, **await self._measure_options())

    async def _measure_hfr(self, confirm: bool = False) -> float | None:
        """Take a short exposure and return the HFR of its stars, or ``None`` if it has no value.

        *confirm* marks this as the post-move confirmation exposure rather
        than a sweep sample, so a listener (the Focus screen) can show it
        without folding it into the V-curve."""
        self._last_measurement = None
        if self._camera is None:
            self._last_star_count = -1      # nothing measured, so no star count to judge it by
            return None
        self._publish(FocusExposureStartedEvent(
            source="autofocus", duration_s=self.exposure_s, binning=self.binning, pier_key=self.pier_key,
        ))
        await self._camera.start_exposure(duration=self.exposure_s, **self._exposure_options())
        frame = await self._camera.get_image_array()
        if frame is None:
            self._last_star_count = 0
            return None
        stars = self._last_measurement = await self._measure_frame(frame)
        self._last_star_count = stars.stars_detected
        logger.info("Focuser position %d: %d stars detected, %d used, HFR %s%s.", self._current_position,
                    stars.stars_detected, stars.stars_used, describe(stars.hfr),
                    f" ({stars.reason})" if stars.reason else "")
        self._publish(FocusFrameEvent(
            source="autofocus", position=self._current_position, frame=frame,
            hfr=stars.hfr, fwhm=stars.fwhm, uncertainty=stars.uncertainty, star_count=stars.stars_detected,
            stars_used=stars.stars_used, reason=stars.reason, confirm=confirm, pier_key=self.pier_key,
        ))
        return stars.hfr

    def _publish(self, event) -> None:
        (self._event_bus if self._event_bus is not None else get_bus()).publish(event)

    @staticmethod
    def _sample_positions(center: int, step: int, num: int) -> list[int]:
        half = (num - 1) // 2
        return [center + (i - half) * step for i in range(num)]


# ---------------------------------------------------------------------------
# Regional aberration inspection
# ---------------------------------------------------------------------------

@dataclass
class RegionResult:
    region_name: str
    hfr: float | None
    fwhm: float | None

    def __contains__(self, item: str) -> bool:  # allows ``"hfr" in region``
        return hasattr(self, item)


@dataclass
class AberrationResult:
    regions: list[RegionResult]


def _compute_regional_hfr(frame, options: dict | None = None) -> AberrationResult:
    """Split the frame into a 2×2 grid and measure the stars in each quadrant."""
    options = dict(options or {})
    dark_path = options.pop("dark_path", None)
    if dark_path:                   # taken off the whole frame: the master does not match a quadrant's shape
        from galileo.dark_master import load_master_data, subtract
        frame = subtract(frame, load_master_data(dark_path))
    h, w = frame.shape[:2]
    quadrants = [
        ("top-left", frame[:h // 2, :w // 2]),
        ("top-right", frame[:h // 2, w // 2:]),
        ("bottom-left", frame[h // 2:, :w // 2]),
        ("bottom-right", frame[h // 2:, w // 2:]),
    ]
    regions = []
    for name, quad in quadrants:
        stars = measure_stars(quad, **options)
        regions.append(RegionResult(region_name=name, hfr=stars.hfr, fwhm=stars.fwhm))
    return AberrationResult(regions=regions)


# ---------------------------------------------------------------------------
# Manual focus (FOC-100 … FOC-130)
# ---------------------------------------------------------------------------

class ManualFocus:
    """Manual focus as a function of the focus module, independent of any screen.

    Relative and absolute moves, halt, and the position and temperature the focuser reports, with the
    focuser's limits and backlash applied in one place. The desktop Focus screen and the Control Surface
    both call this (FOC-110, FOC-120), so there is one implementation and one set of limits. A *held*
    move — in or out for as long as a button is held — registers with the held-motion manager and so
    carries its deadman (FOC-130, CSURF-400)."""

    def __init__(self, focuser, *, backlash: int = 0, travel_min: int | None = None, travel_max: int | None = None,
                 pier_key: str = "", step: int = 50) -> None:
        self._focuser = focuser
        self.backlash = max(0, backlash)
        self.travel_min, self.travel_max = travel_min, travel_max
        self.pier_key = pier_key
        self.step = max(1, step)
        self._held: str | None = None                  # id of the hold currently moving the focuser
        self._tasks: set[asyncio.Task] = set()         # held-move work, kept referenced until it ends

    # -- readings -------------------------------------------------------------------
    def position(self) -> int | None:
        value = getattr(self._focuser, "position", None)
        return int(value) if isinstance(value, (int, float)) else None

    def temperature(self) -> float | None:
        """The focuser's temperature, or ``None`` where it does not report one."""
        value = getattr(self._focuser, "temperature", None)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    # -- limits -----------------------------------------------------------------------
    def clamp(self, position: int) -> int:
        """*position* held inside the focuser's travel: its own ``max_step``, then the user's limits."""
        low, high = travel_range(self._focuser, self.travel_min, self.travel_max)
        if low is not None:
            position = max(low, position)
        if high is not None:
            position = min(high, position)
        if low is not None and high is not None and position != low and low > high:
            raise ValueError("the travel limits leave no room to move")
        return position

    # -- moves ------------------------------------------------------------------------
    async def move_to(self, position: int) -> int:
        """Move to an absolute *position* (limited), arriving going outward when a backlash is set, and return
        once the focuser has stopped. Returns the position requested, or where a halt left it."""
        target = self.clamp(int(position))
        if target != position:
            logger.warning("Manual focus: %d is outside the travel limits; moving to %d instead.", position, target)
        try:
            await approach(self._focuser.move_to, target, self.backlash, travel_range(
                self._focuser, self.travel_min, self.travel_max)[0])
        except FocuserHalted:
            return self._halted_at(target)
        return target

    def _halted_at(self, target: int) -> int:
        position = self.position()
        return target if position is None else position

    async def _step_by(self, steps: int) -> None:
        """One increment of a held move: direct, since overshooting every increment would fight the hold."""
        current = self.position()
        if current is None:
            raise ValueError("the focuser does not report its position")
        with contextlib.suppress(FocuserHalted):
            await self._focuser.move_to(self.clamp(current + steps))

    async def move_by(self, steps: int) -> int:
        """Move in (negative) or out (positive) by *steps* from where the focuser is now."""
        current = self.position()
        if current is None:
            raise ValueError("the focuser does not report its position")
        return await self.move_to(current + int(steps))

    async def halt(self) -> None:
        """Stop a move in progress: the focuser's own halt where it has one, otherwise a move to where it is."""
        for name in ("halt", "abort", "abort_motion"):
            fn = getattr(self._focuser, name, None)
            if callable(fn):
                result = fn()
                if hasattr(result, "__await__"):
                    await result
                return
        current = self.position()
        if current is not None:
            await self._focuser.move_to(current)

    def _spawn(self, loop: asyncio.AbstractEventLoop, coro) -> None:
        task = loop.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # -- held moves (FOC-130) ------------------------------------------------------------
    def start_hold(self, holds, direction: int, holder: str, *, origin: str = "") -> str:
        """Begin moving in (-1) or out (+1) in small steps until the hold ends. ``holds`` is a
        ``control_surface.HoldManager``: when its deadman, the holder, the lease or a safety stop ends the
        hold, the focuser is halted and the loop exits. Returns the hold id the client keeps beating."""
        loop = asyncio.get_running_loop()
        sign = 1 if direction >= 0 else -1

        def stop() -> None:
            self._held = None
            loop.call_soon_threadsafe(lambda: self._spawn(loop, self.halt()))

        hold_id = holds.start(self.pier_key, holder, stop, origin or "focus")
        self._held = hold_id

        async def run() -> None:
            while self._held == hold_id and hold_id in holds.active(self.pier_key):
                await asyncio.sleep(0)                  # always give the loop (and the watchdog) a turn
                try:
                    await self._step_by(sign * self.step)
                except Exception:
                    logger.exception("Held focus move failed")
                    holds.stop(hold_id, holder, "move failed")
                    return

        self._spawn(loop, run())
        return hold_id
