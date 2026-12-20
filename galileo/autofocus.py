# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Autofocus service — HFR curve fitting and focuser control (FOC-010 … FOC-080)."""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from pathlib import Path

from galileo.bus import FocusCompleteEvent, FocusExposureStartedEvent, FocusFrameEvent, FocusStartedEvent, get_bus
from galileo.core.compute import run_cpu

logger = logging.getLogger(__name__)

# This module's HFR → FWHM conversion, shared by the aberration inspector and
# the autofocus frame measurements so the two report comparable numbers.
_FWHM_PER_HFR = 1.5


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


@dataclass
class AutofocusResult:
    """Result of one autofocus run."""
    success: bool
    best_position: int = 0
    failure_reason: str = ""
    sample_points: list[tuple[int, float]] | None = None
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


def unreliable_points(hfr_values: list[float], star_counts: list[int]) -> list[bool]:
    """For each reading, whether its HFR should be left out of the fit.

    The star count says how much to trust an HFR. Genuinely defocused frames also lose stars, but
    their HFR is *high*; a *low* HFR from few stars is what a hot pixel, a noise speck or a couple of
    leftover bright stars looks like, and it drags the V-curve out of shape. So a reading is dropped
    when it has no stars at all (its HFR is only the "nothing found" placeholder), or when it has less
    than ``MIN_STAR_FRACTION`` of the sweep's highest star count *and* an HFR below the sweep's median.
    A negative count means "not measured" and is never judged."""
    if not hfr_values:
        return []
    ordered = sorted(hfr_values)
    median_hfr = ordered[len(ordered) // 2]
    best_count = max(star_counts) if star_counts else 0
    return [
        count == 0 or (0 <= count < MIN_STAR_FRACTION * best_count and hfr < median_hfr)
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
    ) -> None:
        self._camera = camera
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

    def cancel(self) -> None:
        """Ask a running :meth:`run` to stop after the exposure in progress; it
        puts the focuser back where it started and reports a failure."""
        self._cancelled = True

    async def run(self, step_size: int = 200, num_points: int = 9) -> AutofocusResult:
        """Sweep the focuser across *num_points* positions and fit a curve (FOC-010).

        Publishes a ``FocusStartedEvent``, a ``FocusFrameEvent`` per measured
        exposure and, however the run ends, a ``FocusCompleteEvent``, so screens
        can follow a run started from anywhere (the Focus screen, a session
        trigger)."""
        self._cancelled = False
        initial_position = self._get_current_position()
        positions = self._sample_positions(initial_position, step_size, num_points)
        self._publish(FocusStartedEvent(
            source="autofocus", positions=positions, initial_position=initial_position,
            step_size=step_size, num_points=num_points, pier_key=self.pier_key,
        ))
        logger.info("Autofocus started: %d points, %d steps apart, from position %d.",
                    num_points, step_size, initial_position)
        result = AutofocusResult(success=False, failure_reason="Autofocus did not complete")
        try:
            result = await self._sweep(initial_position, positions)
            return result
        except Exception as exc:
            result = AutofocusResult(success=False, failure_reason=str(exc))
            raise
        finally:
            if result.success:
                logger.info("Autofocus complete: best focus at position %d.", result.best_position)
            else:
                logger.warning("Autofocus failed: %s.", result.failure_reason)
            self._publish(FocusCompleteEvent(source="autofocus", result=result, pier_key=self.pier_key))

    async def _sweep(self, initial_position: int, positions: list[int]) -> AutofocusResult:
        hfr_values: list[float] = []
        star_counts: list[int] = []

        for pos in positions:
            await self._move_to(pos)
            hfr = await self._measure_hfr()
            hfr_values.append(hfr)
            star_counts.append(self._last_star_count)
            if self._cancelled:
                await self._move_to(initial_position)
                result = AutofocusResult(
                    success=False,
                    failure_reason="Cancelled",
                    # strict=False: a cancelled or partial run has fewer HFR readings than focuser positions
                    sample_points=list(zip(positions, hfr_values, strict=False)),
                )
                self.last_run = result
                return result

        # Validate measurements
        if any(math.isnan(h) for h in hfr_values) or len(set(hfr_values)) < 2:
            await self._move_to(initial_position)
            result = AutofocusResult(
                success=False,
                failure_reason="No valid HFR measurements — check camera/stars",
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
                    logger.warning("Autofocus: ignoring position %d (HFR %.2f from %d stars) — too few stars "
                                   "for that HFR to be trusted.", p, h, n)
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
            best = round(vertex_of_parabola(coeffs))
            self._last_best_position = best
        except Exception as exc:
            await self._move_to(initial_position)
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
        """Move the focuser directly to *position*, applying the same backlash
        compensation as a sweep move — used for a manual (non-sweep) focus move."""
        await self._move_to(position)

    async def measure_once(self) -> tuple | None:
        """Take one exposure at the current focuser position and return
        ``(frame, hfr, fwhm, star_count)``, or ``None`` if the camera returned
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
        hfr, star_count = await run_cpu(_measure_stars, frame)
        return frame, hfr, hfr * _FWHM_PER_HFR, star_count

    async def apply_filter_offset(self, from_filter: str, to_filter: str) -> None:
        """Move the focuser by the delta between filter offsets (FOC-060)."""
        from_offset = self._filter_offsets.get(from_filter, 0)
        to_offset = self._filter_offsets.get(to_filter, 0)
        new_position = self._current_position + (to_offset - from_offset)
        await self._move_to(new_position)

    async def run_aberration_inspection(self) -> AberrationResult | None:
        """Compute per-region HFR indicators across the frame (FOC-080)."""
        frame = await self._camera.get_image_array()
        if frame is None:
            return None
        return await run_cpu(_compute_regional_hfr, frame)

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

    async def _move_to(self, position: int) -> None:
        self._current_position = position
        if self._focuser is None:
            return
        if self.backlash_compensation > 0:
            # Always approach from the same direction: overshoot past the target, then come back
            # to it, so mechanical backlash is taken up the same way on every move (FOC-070).
            await self._focuser.move_to(max(0, position - self.backlash_compensation))
        await self._focuser.move_to(position)

    async def _measure_hfr(self, confirm: bool = False) -> float:
        """Take a short exposure and return the mean HFR of detected stars.

        *confirm* marks this as the post-move confirmation exposure rather
        than a sweep sample, so a listener (the Focus screen) can show it
        without folding it into the V-curve."""
        if self._camera is None:
            self._last_star_count = -1      # nothing measured, so no star count to judge it by
            return 2.0
        self._publish(FocusExposureStartedEvent(
            source="autofocus", duration_s=self.exposure_s, binning=self.binning, pier_key=self.pier_key,
        ))
        await self._camera.start_exposure(duration=self.exposure_s, **self._exposure_options())
        frame = await self._camera.get_image_array()
        if frame is None:
            self._last_star_count = 0
            return float("nan")
        # SEP holds the GIL for the whole extraction (seconds on a full frame), so a thread would
        # still freeze the UI — it has to be a worker process (NFR-PERF-020).
        hfr, star_count = await run_cpu(_measure_stars, frame)
        self._last_star_count = star_count
        logger.info("Focuser position %d: %d stars, HFR %.2f.", self._current_position, star_count, hfr)
        self._publish(FocusFrameEvent(
            source="autofocus", position=self._current_position, frame=frame,
            hfr=hfr, fwhm=hfr * _FWHM_PER_HFR, star_count=star_count, confirm=confirm,
            pier_key=self.pier_key,
        ))
        return hfr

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
    hfr: float
    fwhm: float

    def __contains__(self, item: str) -> bool:  # allows ``"hfr" in region``
        return hasattr(self, item)


@dataclass
class AberrationResult:
    regions: list[RegionResult]


def _compute_regional_hfr(frame) -> AberrationResult:
    """Split the frame into a 2×2 grid and compute HFR per quadrant."""
    h, w = frame.shape[:2]
    quadrants = [
        ("top-left", frame[:h // 2, :w // 2]),
        ("top-right", frame[:h // 2, w // 2:]),
        ("bottom-left", frame[h // 2:, :w // 2]),
        ("bottom-right", frame[h // 2:, w // 2:]),
    ]
    regions = []
    for name, quad in quadrants:
        hfr = _compute_hfr(quad)
        regions.append(RegionResult(region_name=name, hfr=hfr, fwhm=hfr * _FWHM_PER_HFR))
    return AberrationResult(regions=regions)


def _to_2d(frame):
    """Collapse a colour frame to one plane for star detection — SEP requires 2-D,
    and colour carries no extra information here (same conversion as
    ``galileo.platesolve.frame_for_solver``: Alpaca hands back ``(height, width, 3)``,
    a FITS cube is plane-first)."""
    import numpy as np
    array = np.asarray(frame)
    if array.ndim <= 2:
        return array
    if array.shape[-1] in (3, 4):
        colour_axis = array.ndim - 1
    elif array.shape[0] in (3, 4):
        colour_axis = 0
    else:
        colour_axis = min(range(array.ndim), key=lambda axis: array.shape[axis])
    return array.mean(axis=colour_axis)


def _measure_stars(frame) -> tuple[float, int]:
    """``(hfr, star_count)`` for *frame*, detecting stars with SEP if available.

    HFR is the classic autofocus "half flux radius" — the flux-weighted mean
    distance of background-subtracted pixels from the star's centroid, out to
    an outer aperture (see lost-infinity.com's HFD write-up: HFR = Σ(Vᵢ·dᵢ)/ΣVᵢ,
    HFD = 2·HFR) — not ``sep.flux_radius``'s curve-of-growth radius. The two
    aren't the same size for a defocused, near-uniform "donut" star profile,
    and ``sep.flux_radius`` was coming out roughly an order of magnitude
    smaller than the values focusing software conventionally reports (and
    than the V-curve plot is scaled for).

    The HFR falls back to 2.0 when no stars are found and to a crude contrast
    estimate when SEP is unavailable or fails; the star count is 0 in both cases."""
    import numpy as np
    array = _to_2d(frame)
    try:
        import sep
        # SEP needs C-contiguous memory; astype() keeps a transposed/F-ordered layout.
        data = np.ascontiguousarray(array, dtype=np.float64)
        bkg = sep.Background(data)
        data_sub = data - bkg
        # deblend_cont=1.0 turns deblending off. With it on, a defocused donut is split into several
        # fragments that each read as a small star, so HFR collapses at exactly the positions that
        # are furthest out of focus. A higher threshold and a minimum area keep noise and hot pixels
        # out of the sample, which would otherwise swing the median wildly from frame to frame.
        objects = sep.extract(data_sub, 3.0, err=bkg.globalrms, minarea=5, deblend_cont=1.0)
        if len(objects) == 0:
            return 2.0, 0
        height, width = data_sub.shape
        # Only isolated stars: SEP flags objects merged with or biased by a neighbour (bit 1), and
        # a big aperture round a crowded star would count the neighbour's flux as its own. Fall back
        # to every detection if the field is so crowded that nothing is left.
        isolated = objects[(objects["flag"] & 1) == 0]
        sample = isolated if len(isolated) >= 5 else objects
        # Brightest first and capped: the best signal-to-noise, and a bounded cost per frame.
        sample = sample[np.argsort(sample["flux"])[::-1][:150]]
        radii = []
        for x, y, npix in zip(sample["x"], sample["y"], sample["npix"], strict=True):
            # The aperture follows the star's own detected area (a radius equivalent to its npix),
            # tripled to take in the wings, so it grows as the star defocuses and the same rule
            # applies at every focus position.
            r_outer = min(max(3.0 * math.sqrt(float(npix) / math.pi), 8.0), 80.0)
            x0, x1 = max(0, int(x - r_outer)), min(width, int(x + r_outer) + 1)
            y0, y1 = max(0, int(y - r_outer)), min(height, int(y + r_outer) + 1)
            yy, xx = np.mgrid[y0:y1, x0:x1]
            dist = np.hypot(xx - x, yy - y)
            inside = dist <= r_outer
            # Background-subtracted noise averages to zero, so don't clip it to positive: clipping
            # adds a noise pedestal at large radius that inflates HFR for sharp stars.
            values = data_sub[y0:y1, x0:x1][inside]
            d = dist[inside]
            total = values.sum()
            if total <= 0:
                continue
            # True half-flux radius: the radius enclosing half the total flux.
            order = np.argsort(d)
            cum = np.cumsum(values[order])
            idx = int(np.searchsorted(cum, 0.5 * total))
            radii.append(float(d[order][min(idx, len(d) - 1)]))
        if not radii:
            return 2.0, len(objects)
        return float(np.median(radii)), len(objects)
    except Exception:
        logger.exception("Star detection failed; falling back to a contrast-based HFR estimate.")
        return float(np.std(array) / (np.mean(array) + 1e-6) * 2.0) or 2.0, 0


def _compute_hfr(frame) -> float:
    """Estimate the mean HFR of stars in *frame* using SEP if available."""
    return _measure_stars(frame)[0]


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
        low = max(0, self.travel_min) if self.travel_min is not None else 0
        high = self.travel_max
        own_max = getattr(self._focuser, "max_step", None)
        if isinstance(own_max, (int, float)) and not isinstance(own_max, bool):
            high = int(own_max) if high is None else min(high, int(own_max))
        position = max(low, position)
        if high is not None:
            position = min(high, position)
        if position != low and high is not None and low > high:
            raise ValueError("the travel limits leave no room to move")
        return position

    # -- moves ------------------------------------------------------------------------
    async def move_to(self, position: int) -> int:
        """Move to an absolute *position* (limited), approaching from the same side when a backlash is
        set. Returns the position actually requested."""
        target = self.clamp(int(position))
        if target != position:
            logger.warning("Manual focus: %d is outside the travel limits; moving to %d instead.", position, target)
        if self.backlash > 0:
            await self._focuser.move_to(self.clamp(target - self.backlash))
        await self._focuser.move_to(target)
        return target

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
                    await self.move_by(sign * self.step)
                except Exception:
                    logger.exception("Held focus move failed")
                    holds.stop(hold_id, holder, "move failed")
                    return

        self._spawn(loop, run())
        return hold_id
