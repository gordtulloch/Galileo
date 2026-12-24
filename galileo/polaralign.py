# SPDX-License-Identifier: GPL-3.0-or-later AND GPL-2.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
# Portions derived from KStars/Ekos (kstars/ekos/align/polaralign.cpp),
# SPDX-FileCopyrightText: 2021 Hy Murveit, GPL-2.0-or-later. Modified: translated to Python and reworked.

"""Plate-solve polar alignment (PLT-080).

Where the mount's RA axis points is found from plate solves taken at four different RA
positions, several frames at each. The mount body is fixed to the Earth, so in the Earth-fixed horizon frame a camera
attached to the mount swings on an exact circle about the RA axis whatever the mount is doing
(tracking included). Each solve is therefore converted to altitude/azimuth *at the time its frame
was taken*, and the axis is the normal of the plane through the three points. That needs no
knowledge of how far the mount really turned, so it does not trust the mount's own RA readout.

The frames at a position are averaged, their scatter and the misfit of the four positions to a
circle give the noise of a solve, and that noise is carried through the fit to an uncertainty.
Solved positions are converted to apparent place (precession, nutation and annual aberration,
through ERFA) with apparent sidereal time.

The error is the angular distance from that axis to the celestial pole, split into the two
things the mount's adjusters change: altitude, and azimuth (reported both as the distance the
axis moves across the sky and as the rotation of the mount). Solved altitudes are raised by
atmospheric refraction, as the mount must point higher to see a star, but the target stays the
geometric pole: aiming the axis at the refracted pole would help at one altitude and hurt at
every other.

Once measured, the mount stays where it is and the screen keeps solving. The user's turns of the
altitude and azimuth knobs are modelled as what they are, a rotation about the east-west
horizontal axis and then about the vertical (the smallest such pair that carries the third
measuring position onto the newly solved one, after allowing for the mount's tracking since),
and the axis is rotated by the same pair, so the error updates live and is exact wherever the
camera points. The model assumes the mount is level, as does any polar-alignment routine of this
kind.

The knob model for the live update (:func:`knob_adjustment`, :func:`axis_after_adjustment` and the two
rotation helpers) is derived from ``PolarAlign::processRefreshCoords`` and ``findSmallestThetaY`` in
KStars/Ekos (Hy Murveit, GPL-2.0-or-later), translated to Python and modified. The axis fit, error
split, refraction, frame-offset display and the workflow are Galileo's own.

:class:`PolarAlignWorkflow` is domain-core like :class:`~galileo.platesolve.SolveWorkflow`, which
it extends: it drives a camera, mount and solver through their ports and reports through a
callback on the thread it runs on.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import cast

import erfa
import numpy as np

from galileo.platesolve import (
    PlateSolver,
    SolveResult,
    SolveSettings,
    SolveWorkflow,
    j2000_to_mount_frame,
    mount_frame_to_j2000,
)
from galileo.platesolve_solvers import angular_offset_arcsec

logger = logging.getLogger(__name__)

MEASURE_POINTS = 4                    # RA positions measured before adjusting begins
FRAMES_PER_POSITION = 3               # frames solved and averaged at each
MIN_FIT_POINTS = 3                    # the fewest positions that define a circle
MAX_SPAN_DEG = 90.0                   # widest turn from the first position to the last
_NARROWER_STEPS = (25.0, 20.0, 15.0, 10.0)    # tried in turn when the step asked for does not fit the sky
_MIN_ALTITUDE_DEG = 20.0              # a position lower than this is not turned to
_MERIDIAN_MARGIN_DEG = 2.0            # the sky moves on while measuring (2 deg is about eight minutes)
NOISE_FLOOR_ARCSEC = 2.0              # no solve is taken to be better than this
_DISTURBED_RATIO = 4.0                # misfit this many times the frame scatter: something else moved
_DISTURBED_MIN_ARCSEC = 10.0          # ... and at least this much
_MOVED_NOISES = 3.0                   # a live frame this many times the noise from where tracking would put it ...
_MOVED_MIN_ARCSEC = 10.0              # ... and at least this far, means the adjusters have been turned
_TT_MINUS_UTC_S = 69.184              # terrestrial time less UTC
MIN_SEPARATION_DEG = 0.25             # solves closer together than this cannot fix the axis
SIDEREAL_DEG_PER_S = 360.98564736629 / 86400.0
_ADJUST_GIVE_UP_S = 600.0             # adjusting ends after this long without a usable reading
_ADJUST_RETRY_PAUSE_S = 2.0           # pause after a failed adjusting solve, so a dead camera is not hammered
_WEAK_SEPARATION = 0.2                # |north component| of the field below this: altitude and azimuth hard to tell apart
_WEAK_ALTITUDE_RESPONSE = 0.5         # share of an altitude-knob turn the field must show for it to be seen well
DEFAULT_STEP_DEG = 30.0               # turn between the measuring solves; half this is about four times as noisy
_TRAVEL_WARN_FRACTION = 0.9           # warn if the mount turned less than this share of what was asked
_POLE_NEIGHBOURHOOD_DEG = 2.0         # within this of a pole a meridian flip is no concern
_ZENITH_PASSES = 3                    # solve-sync-reslew rounds spent getting the mount onto the zenith
POLAR_SETTLE_S = 5.0                  # default pause after a slew; the screens never use less than this
_ARRIVAL_TOLERANCE_DEG = 1.0         # how close to its target the mount must report being before a frame is taken


DEFAULT_TARGET_ARCSEC = 60.0          # how close to the pole the user is aiming, and the limits on what they may ask
MIN_TARGET_ARCSEC = 30.0
MAX_TARGET_ARCSEC = 600.0
_ARROWS = {"left": "←", "right": "→", "up": "↑", "down": "↓"}


class PolarAlignError(Exception):
    """The measurements cannot give an axis (points too close together, too few of them)."""


def _wrap180(angle_deg: float) -> float:
    return (angle_deg + 180.0) % 360.0 - 180.0


def altaz_vector(alt_deg: float, az_deg: float) -> np.ndarray:
    """Unit vector in the horizon frame: x north, y east, z up (azimuth from north through east)."""
    alt, az = math.radians(alt_deg), math.radians(az_deg)
    return np.array([math.cos(alt) * math.cos(az), math.cos(alt) * math.sin(az), math.sin(alt)])


def vector_altaz(vector: np.ndarray) -> tuple[float, float]:
    """``(alt°, az°)`` of a horizon-frame vector; azimuth in [0, 360)."""
    return (math.degrees(math.atan2(vector[2], math.hypot(vector[0], vector[1]))),
            math.degrees(math.atan2(vector[1], vector[0])) % 360.0)


def refracted_altitude(alt_deg: float) -> float:
    """Where a star at true altitude *alt_deg* appears, at standard temperature and pressure
    (Sæmundsson). Refraction raises stars, so a mount must point this high to see one."""
    if alt_deg < -1.0:
        return alt_deg
    return alt_deg + (1.02 / math.tan(math.radians(alt_deg + 10.3 / (alt_deg + 5.11)))) / 60.0


def horizon_vector(ra_deg: float, dec_deg: float, when: dt.datetime, latitude: float, longitude: float,
                   refract: bool = True) -> np.ndarray:
    """Where coordinates of date are in the Earth-fixed horizon frame at *when* (raised by
    refraction if asked)."""
    from galileo.planning.star_atlas import equatorial_to_horizontal, julian_date, local_sidereal_deg
    lst = local_sidereal_deg(julian_date(when), longitude)
    alt, az = equatorial_to_horizontal(ra_deg, dec_deg, lst, latitude)
    return altaz_vector(refracted_altitude(float(alt)) if refract else float(alt), float(az))


def _tt_jd(when: dt.datetime) -> float:
    from galileo.planning.star_atlas import julian_date
    return julian_date(when) + _TT_MINUS_UTC_S / 86400.0


def apparent_place(ra_deg: float, dec_deg: float, when: dt.datetime) -> tuple[float, float]:
    """Where a J2000 position is seen at *when*: coordinates of the true equator and equinox of date, with
    annual aberration."""
    ri, di, origins = erfa.atci13(math.radians(ra_deg), math.radians(dec_deg), 0.0, 0.0, 0.0, 0.0, _tt_jd(when), 0.0)
    return math.degrees(float(ri - origins)) % 360.0, math.degrees(float(di))


def from_apparent_place(ra_deg: float, dec_deg: float, when: dt.datetime) -> tuple[float, float]:
    """Inverse of :func:`apparent_place`."""
    tt = _tt_jd(when)
    ra, dec, _ = erfa.atic13(math.radians(ra_deg) + float(erfa.eo06a(tt, 0.0)), math.radians(dec_deg), tt, 0.0)
    return math.degrees(float(ra)) % 360.0, math.degrees(float(dec))


def apparent_sidereal_deg(when: dt.datetime, longitude: float) -> float:
    """Local apparent sidereal time in degrees (UT1 taken as UTC)."""
    from galileo.planning.star_atlas import julian_date
    gast = erfa.gst06a(julian_date(when), 0.0, _tt_jd(when), 0.0)
    return (math.degrees(float(gast)) + longitude) % 360.0


def sky_vector(ra_deg: float, dec_deg: float, when: dt.datetime, latitude: float, longitude: float,
               refract: bool = True) -> np.ndarray:
    """Where a solved J2000 position is in the Earth-fixed horizon frame at *when*."""
    from galileo.planning.star_atlas import equatorial_to_horizontal
    ra, dec = apparent_place(ra_deg, dec_deg, when)
    alt, az = equatorial_to_horizontal(ra, dec, apparent_sidereal_deg(when, longitude), latitude)
    return altaz_vector(refracted_altitude(float(alt)) if refract else float(alt), float(az))


def pole_vector(latitude_deg: float) -> np.ndarray:
    """The celestial pole of the hemisphere (the one above the horizon), as a horizon-frame vector."""
    lat = math.radians(latitude_deg)
    return np.array([math.cos(lat), 0.0, math.sin(lat)]) if latitude_deg >= 0 \
        else np.array([-math.cos(lat), 0.0, -math.sin(lat)])


def format_angle(arcsec: float) -> str:
    """An angle as people read it off a polar-alignment screen: ``45″``, ``3′12″`` or ``1°02′05″``."""
    total = round(abs(arcsec))
    degrees, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    if degrees:
        return f"{degrees}°{minutes:02d}′{seconds:02d}″"
    if minutes:
        return f"{minutes}′{seconds:02d}″"
    return f"{seconds}″"


def format_distance(arcsec: float) -> str:
    """How far an adjuster has to move the axis, in one unit that keeps small errors visible: ``45″``, ``12.4′`` or
    ``1.2°``. The unit is chosen after rounding, so it never reads ``60″`` or ``60.0′``."""
    value = abs(arcsec)
    if round(value) < 60:
        return f"{round(value)}″"
    if round(value / 60.0, 1) < 60.0:
        return f"{value / 60.0:.1f}′"
    return f"{value / 3600.0:.1f}°"


@dataclass(frozen=True)
class AxisGuide:
    """What to do with one adjuster, as an arrow and a distance. Directions are as seen standing behind the mount
    facing the pole, and say where the pole end of the polar axis must go."""
    name: str                             # "Left / right" or "Up / down"
    direction: str | None                 # "left", "right", "up", "down"; None once aligned
    arcsec: float                         # how far, without sign
    done: bool
    within_error: bool = False            # smaller than the measurement can resolve

    @property
    def amount(self) -> str:
        """The distance as shown (see :func:`format_distance`)."""
        return format_distance(self.arcsec)

    @property
    def arrow(self) -> str:
        return _ARROWS.get(self.direction or "", "✓")

    def text(self) -> str:
        if self.done:
            return f"{self.arrow} {self.name}: aligned ({self.amount})"
        if self.within_error:
            return f"{self.name}: within measurement error ({self.amount})"
        return f"{self.arrow} {self.name}: move {self.direction} {self.amount}"


def setup_steps(latitude_deg: float | None) -> list[str]:
    """What to do before starting, for the site's hemisphere and latitude."""
    pole = "north" if latitude_deg is None or latitude_deg >= 0 else "south"
    latitude = "your latitude" if latitude_deg is None else f"your latitude, {abs(latitude_deg):.1f}°"
    return ["Level the tripod.",
            f"Set the mount's altitude scale to {latitude}.",
            f"Point the polar axis roughly true {pole}.",
            "Unpark the mount, turn tracking on and give the telescope a clear patch of sky."]


@dataclass(frozen=True)
class PolarError:
    """How far the mount's RA axis is from the celestial pole."""
    axis: tuple[float, float, float]      # unit vector of the axis, horizon frame (x north, y east, z up)
    total_arcsec: float                   # angular distance from the pole
    altitude_arcsec: float                # axis altitude minus pole altitude; positive = axis too high
    azimuth_arcsec: float                 # how far east of the pole the axis points, along the sky (negative = west)
    azimuth_rotation_arcsec: float        # the same as the angle the mount is turned through in azimuth
    target_arcsec: float = DEFAULT_TARGET_ARCSEC
    measured: bool = False                # from a measurement of the axis, not the live estimate made from one
    uncertainty_arcsec: float | None = None   # of the measurement the figures rest on (RMS), if known
    disturbed: bool = False               # that measurement does not hang together, so is not to be trusted

    def guides(self) -> tuple[AxisGuide, AxisGuide]:
        """The left/right and up/down adjustments, in that order."""
        northern = self.axis[0] >= 0                                  # x is north
        sideways = "left" if (self.azimuth_arcsec > 0) == northern else "right"   # facing north, east is on the right
        vertical = "down" if self.altitude_arcsec > 0 else "up"

        # Each axis gets its share of the target, so that both ticked always means the total is within it.
        limit = self.target_arcsec / math.sqrt(2.0)

        def guide(name: str, value: float, direction: str) -> AxisGuide:
            done = abs(value) <= limit
            within = self.uncertainty_arcsec is not None and abs(value) < self.uncertainty_arcsec
            return AxisGuide(name, None if done else direction, abs(value), done, within)

        return (guide("Left / right", self.azimuth_arcsec, sideways),
                guide("Up / down", self.altitude_arcsec, vertical))

    @property
    def aligned(self) -> bool:
        """Measured within the target. A live estimate is never enough: it carries the measurement's own error."""
        return self.measured and not self.disturbed and self.total_arcsec <= self.target_arcsec

    def altitude_advice(self) -> str:
        if round(abs(self.altitude_arcsec)) == 0:
            return "Altitude is spot on."
        verb = "Lower" if self.altitude_arcsec > 0 else "Raise"
        return f"{verb} the polar axis by {format_angle(self.altitude_arcsec)}."

    def azimuth_advice(self) -> str:
        if round(abs(self.azimuth_arcsec)) == 0:
            return "Azimuth is spot on."
        side = "west" if self.azimuth_arcsec > 0 else "east"
        return (f"Move the polar axis {side} by {format_angle(self.azimuth_arcsec)} "
                f"(turn the mount {format_angle(self.azimuth_rotation_arcsec)} in azimuth).")


def fit_rotation_axis(vectors: list[np.ndarray], latitude_deg: float) -> np.ndarray:
    """The axis a set of horizon-frame positions swings round: the normal of the plane through them
    (least-squares for more than three), as a unit vector on the pole's side.

    Raises :class:`PolarAlignError` if there are fewer than three, or they are too close together
    or too nearly in line to define a circle."""
    if len(vectors) < MIN_FIT_POINTS:
        raise PolarAlignError(f"Need at least {MIN_FIT_POINTS} solved positions, have {len(vectors)}.")
    points = np.array(vectors)
    widest = max(math.degrees(math.acos(float(np.clip(points[i] @ points[j], -1.0, 1.0))))
                 for i in range(len(points)) for j in range(i))
    if widest < MIN_SEPARATION_DEG:
        raise PolarAlignError(
            f"The solved positions are only {widest:.2f}° apart — too close to find the axis. "
            "Rotate further, or point nearer the equator.")
    _, singular, vt = np.linalg.svd(points - points.mean(axis=0))
    if singular[1] < 0.005 * singular[0]:
        raise PolarAlignError("The solved positions are in a straight line, so they do not define a circle.")
    normal = vt[2]
    return normal if normal @ pole_vector(latitude_deg) >= 0 else -normal


@dataclass(frozen=True)
class AxisMeasurement:
    """An axis fitted to measured positions, and how far it can be believed."""
    axis: np.ndarray
    noise_arcsec: float                  # of one solve
    uncertainty_arcsec: float            # of the axis, RMS
    disturbed: bool                      # the positions miss a circle by much more than the frames' scatter


def scatter_of(frames: list[tuple[float, float, float]]) -> tuple[float, int]:
    """``(sum of squared residuals in arcsec², degrees of freedom)`` of the ``(ra°, dec°, seconds)`` solves of
    one position. With three or more, a steady drift in time is taken out first: a mount that is not yet aligned
    moves the field slowly while tracking, which is not noise."""
    if len(frames) < 2:
        return 0.0, 0
    ra, dec, seconds = (np.array(column, dtype=float) for column in zip(*frames, strict=True))
    east = np.array([_wrap180(value - ra[0]) for value in ra]) * math.cos(math.radians(float(dec.mean()))) * 3600.0
    north = (dec - dec[0]) * 3600.0
    order = 1 if len(frames) >= 3 and np.ptp(seconds) > 0 else 0
    total = 0.0
    for offsets in (east, north):
        fitted = np.polyval(np.polyfit(seconds - seconds[0], offsets, order), seconds - seconds[0])
        total += float(np.sum((offsets - fitted) ** 2))
    return total, 2 * (len(frames) - order - 1)


def mean_position(frames: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    """The average ``(ra°, dec°, seconds)`` of one position's solves. Averaged on the sky, where a tracking mount
    holds the field still."""
    ra = np.radians([f[0] for f in frames])
    dec = np.radians([f[1] for f in frames])
    x, y, z = np.mean(np.cos(dec) * np.cos(ra)), np.mean(np.cos(dec) * np.sin(ra)), np.mean(np.sin(dec))
    return (math.degrees(math.atan2(y, x)) % 360.0, math.degrees(math.atan2(z, math.hypot(x, y))),
            float(np.mean([f[2] for f in frames])))


def assess_axis(vectors: list[np.ndarray], counts: list[int], scatter_arcsec: float,
                latitude_deg: float) -> AxisMeasurement:
    """Fit the axis to the positions (*counts* frames each, the frames of one solve scattering by
    *scatter_arcsec*) and say how good it is.

    The noise of a solve is the larger of the scatter and what the misfit to a circle implies (only possible
    with more than three positions), never below :data:`NOISE_FLOOR_ARCSEC`. A position moved along the circle
    cannot be told from a different turn of the mount, and a steady creep looks like another axis; a jump of
    one position off the circle shows. The uncertainty is that noise carried through the fit."""
    axis = fit_rotation_axis(vectors, latitude_deg)
    scatter = max(scatter_arcsec, NOISE_FLOOR_ARCSEC)
    misfit = 0.0
    radius = float(np.mean([np.linalg.norm(np.cross(v, axis)) for v in vectors]))   # sine of the circle's radius
    spare = len(vectors) - MIN_FIT_POINTS
    if spare > 0 and radius > 0.02:
        centre = np.mean(vectors, axis=0)
        off = sum(float((v - centre) @ axis) ** 2 for v in vectors)
        misfit = math.degrees(math.sqrt(off / spare) / radius) * 3600.0 * math.sqrt(float(np.mean(counts)))
    disturbed = misfit > max(_DISTURBED_RATIO * scatter, _DISTURBED_MIN_ARCSEC)
    noise = max(scatter, misfit)

    squares = 0.0
    for i, (vector, count) in enumerate(zip(vectors, counts, strict=True)):
        step = math.radians(noise / math.sqrt(count) / 3600.0)
        first = np.cross(vector, axis)
        first /= np.linalg.norm(first) or 1.0
        for direction in (first, np.cross(vector, first)):
            moved = list(vectors)
            moved[i] = (vector + step * direction) / np.linalg.norm(vector + step * direction)
            try:
                other = fit_rotation_axis(moved, latitude_deg)
            except PolarAlignError:
                continue
            squares += float(np.linalg.norm(other - axis)) ** 2
    return AxisMeasurement(axis, noise, math.degrees(math.sqrt(squares)) * 3600.0, disturbed)


def polar_error(axis: np.ndarray, latitude_deg: float, target_arcsec: float = DEFAULT_TARGET_ARCSEC,
                measured: bool = False) -> PolarError:
    """The error of *axis* (unit vector, horizon frame) against the pole. *measured* says the axis has just been
    measured, rather than estimated from how the field has moved since."""
    northern = latitude_deg >= 0
    pole = pole_vector(latitude_deg)
    total = math.degrees(math.atan2(float(np.linalg.norm(np.cross(axis, pole))), float(axis @ pole)))
    alt, az = vector_altaz(axis)
    pole_alt = abs(latitude_deg)
    # Azimuth rises eastward only when facing north; facing the south pole it rises westward.
    east = _wrap180(az - (0.0 if northern else 180.0)) * (1.0 if northern else -1.0)
    return PolarError(
        axis=(float(axis[0]), float(axis[1]), float(axis[2])), total_arcsec=total * 3600.0,
        altitude_arcsec=(alt - pole_alt) * 3600.0,
        azimuth_arcsec=east * math.cos(math.radians(pole_alt)) * 3600.0,    # a degree of azimuth is shorter up high
        azimuth_rotation_arcsec=east * 3600.0, target_arcsec=target_arcsec, measured=measured)


@dataclass(frozen=True)
class TargetGeometry:
    """Where the axis point (circle) and the celestial pole (cross) lie in the frame just solved."""
    offset_arcmin: tuple[float, float]       # pole minus axis point, arcminutes, x right and y down
    axis_px: tuple[float, float]             # the axis point, pixels from the frame's centre (x right, y down)
    pole_px: tuple[float, float]             # the pole, the same way
    arcmin_per_px: float


def target_geometry(result, axis: np.ndarray, when: dt.datetime, latitude: float, longitude: float,
                    ) -> TargetGeometry | None:
    """Where the celestial pole lies relative to where the mount's axis points, as seen in the frame *result* solved.

    The axis is a fixed point in the camera's view (the camera turns about it), and the pole moves towards it as
    the altitude and azimuth adjusters are turned, so the user is asked to bring the pole (drawn as an X) into the
    axis point (drawn as a circle). Both are put through the same horizon frame, so they coincide exactly when the
    reported error is nil. Pixel positions are measured from the reference pixel, taken to be the frame's centre
    (true of the solvers Galileo uses), with x to the right and y downwards in array order, which is the way the
    frame is shown. ``None`` if the solver gave no CD matrix, or either point is too far from the frame centre for
    a flat projection."""
    cd = getattr(result, "cd", None)
    if cd is None or result.ra_deg is None or result.dec_deg is None:
        return None
    from galileo.planning.star_atlas import horizontal_to_equatorial
    lst = apparent_sidereal_deg(when, longitude)
    ra0, dec0 = math.radians(result.ra_deg), math.radians(result.dec_deg)

    def pixels(vector: np.ndarray) -> np.ndarray | None:
        alt, az = vector_altaz(vector)
        ra, dec = horizontal_to_equatorial(alt, az, lst, latitude)
        ra, dec = from_apparent_place(ra, dec, when)
        ra, dec = math.radians(ra), math.radians(dec)
        d = math.sin(dec) * math.sin(dec0) + math.cos(dec) * math.cos(dec0) * math.cos(ra - ra0)
        if d <= 0.05:
            return None
        xi = math.degrees(math.cos(dec) * math.sin(ra - ra0) / d)           # standard coordinates, east
        eta = math.degrees((math.sin(dec) * math.cos(dec0) - math.cos(dec) * math.sin(dec0) * math.cos(ra - ra0)) / d)
        return np.linalg.solve(np.array([[cd[0], cd[1]], [cd[2], cd[3]]]), np.array([xi, eta]))

    circle, cross = pixels(axis), pixels(pole_vector(latitude))
    if circle is None or cross is None:
        return None
    scale_arcmin = math.hypot(cd[0], cd[2]) * 60.0
    dx, dy = (cross - circle) * scale_arcmin
    return TargetGeometry((float(dx), float(dy)), (float(circle[0]), float(circle[1])),
                          (float(cross[0]), float(cross[1])), float(scale_arcmin))


def target_offset_arcmin(result, axis: np.ndarray, when: dt.datetime, latitude: float, longitude: float,
                         ) -> tuple[float, float] | None:
    """``(dx, dy)`` in arcminutes from the axis point to the pole in the solved frame, or ``None``
    (see :func:`target_geometry`)."""
    geometry = target_geometry(result, axis, when, latitude, longitude)
    return None if geometry is None else geometry.offset_arcmin


def _rotate_about(vector: np.ndarray, axis: np.ndarray, degrees: float) -> np.ndarray:
    a = math.radians(degrees)
    return (vector * math.cos(a) + np.cross(axis, vector) * math.sin(a)
            + axis * float(axis @ vector) * (1 - math.cos(a)))


def _rotate_y(vector: np.ndarray, degrees: float) -> np.ndarray:
    """About the east-west horizontal axis: what the altitude knob turns the mount through."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([c * vector[0] + s * vector[2], vector[1], -s * vector[0] + c * vector[2]])


def _rotate_z(vector: np.ndarray, degrees: float) -> np.ndarray:
    """About the vertical: what the azimuth knob turns the mount through."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([c * vector[0] - s * vector[1], s * vector[0] + c * vector[1], vector[2]])


def knob_adjustment(start: np.ndarray, goal: np.ndarray) -> tuple[float, float] | None:
    """The smallest turns of the altitude knob then the azimuth knob, ``(about y°, about z°)``, that carry
    *start* to *goal*; ``None`` if no such pair does. The altitude turn leaves the point's y alone and
    the azimuth turn leaves its z alone, which fixes the intermediate point up to a sign."""
    radicand = 1.0 - start[1] ** 2 - goal[2] ** 2
    if radicand < -1e-9:
        return None
    root = math.sqrt(max(0.0, radicand))
    best: tuple[float, float] | None = None
    for x in (root, -root):
        theta_y = _wrap180(math.degrees(math.atan2(x, goal[2]) - math.atan2(start[0], start[2])))
        turned = _rotate_y(start, theta_y)
        theta_z = _wrap180(math.degrees(math.atan2(goal[1], goal[0]) - math.atan2(turned[1], turned[0])))
        if best is None or abs(theta_y) + abs(theta_z) < abs(best[0]) + abs(best[1]):
            best = (theta_y, theta_z)
    return best


def tracking_angle(seconds: float, latitude_deg: float) -> float:
    """How far a camera on a tracking mount turns about the pole-side RA axis in *seconds*, in degrees
    (about an axis pointing at the pole, as :func:`fit_rotation_axis` returns it). The sign flips with
    the hemisphere, and is the opposite of what a right-handed frame would give because the horizon
    frame (x north, y east, z up) is left-handed."""
    return SIDEREAL_DEG_PER_S * seconds * (1.0 if latitude_deg >= 0 else -1.0)


def axis_after_adjustment(axis: np.ndarray, anchor: np.ndarray, new: np.ndarray, seconds: float,
                          latitude_deg: float) -> np.ndarray | None:
    """The RA axis once the user has turned the mount's knobs, given *anchor* (the last measuring
    position), *new* (where the field is now, taken *seconds* later) and the *axis* as measured.
    ``None`` if the knobs cannot explain the move."""
    untouched = _rotate_about(anchor, axis, tracking_angle(seconds, latitude_deg))     # tracking alone moves it
    turns = knob_adjustment(untouched, new)
    if turns is None:
        return None
    return _rotate_z(_rotate_y(axis, turns[0]), turns[1])


def pointing_warnings(vector: np.ndarray) -> list[str]:
    """What is wrong with adjusting while the camera points along *vector* (horizon frame), as warnings for the user.

    The altitude knob turns about the east-west horizontal axis, so a field near that axis (low in the east or west)
    hardly moves when it is turned. And both knobs move a field in the east-west vertical plane (due east or west, or
    overhead) the same way, so :func:`knob_adjustment` cannot tell them apart and magnifies any other disturbance."""
    north, up = float(vector[0]), float(vector[2])
    if math.hypot(north, up) < _WEAK_ALTITUDE_RESPONSE:
        return ["Poor pointing: the camera will be low in the east or west, where turning the altitude adjuster barely "
                "moves the picture. Start from a field higher up, towards the south or north."]
    if abs(north) < _WEAK_SEPARATION:
        return ["Poor pointing: the camera will be near due east, due west or overhead, where altitude and azimuth "
                "adjustments are hard to tell apart and the live figures can jump. Start from a field further towards "
                "the south or north."]
    return []


@dataclass
class PolarAlignSettings(SolveSettings):
    """One polar-alignment run's settings. ``exposure_s``, ``settle_s`` and ``scale_hint_arcsec_px``
    are those of :class:`~galileo.platesolve.SolveSettings`."""
    step_deg: float = DEFAULT_STEP_DEG  # how far the mount turns in RA between the measuring solves
    direction: str = "east"           # "east" or "west": which way the RA axis turns
    refraction: bool = True           # raise solved altitudes by atmospheric refraction
    target_arcsec: float = DEFAULT_TARGET_ARCSEC      # how close to the pole the user is aiming
    slew_from_zenith: bool = False    # True: slew to the zenith, check it by solving, and measure from there. False: solve where the mount already points (the first
                                      # measurement) and turn in RA from there for the second and third
    arrival_timeout_s: float = 120.0  # how long to wait for the mount to reach each position before giving up
    settle_s: float = POLAR_SETTLE_S  # pause once the mount has stopped, before a frame (trailed stars do not solve)


@dataclass
class PolarAlignProgress:
    """What the workflow tells its caller as it goes."""
    phase: str                        # "measuring" | "adjusting"
    message: str
    step: int = 0                     # measuring: the solve being taken, 1-based
    steps: int = MEASURE_POINTS
    error: PolarError | None = None   # known once measuring is done, refreshed on every adjusting solve
    # Adjusting: where the pole (X) lies relative to the axis point (circle) in the latest frame, in
    # arcminutes (x right, y down); ``None`` when the solver gave no WCS to place them with.
    target_offset: tuple[float, float] | None = None
    # The same in the frame's own pixels, for drawing the circle and cross over the picture of that frame.
    geometry: TargetGeometry | None = None
    # Which reading the current error is (1: the measurement; then one more for each adjusting solve that updated it)
    # and when its frame was taken, so a screen can show that it is fresh and how old it is.
    reading: int = 0
    measured_at: dt.datetime | None = None
    stale: bool = False               # the latest attempt did not update the error
    problem: str = ""                 # why, when stale
    warnings: tuple[str, ...] = ()    # poor-pointing warnings for this run
    measuring_for: str = "start"      # "verify" while a Verify measurement is being taken
    can_verify: bool = False          # adjusting, with no Verify already under way
    verify_reason: str = ""           # why Verify is recommended now; empty when it is not
    measured_total_arcsec: float | None = None    # the latest measured (not estimated) total error, and when
    measured_total_at: dt.datetime | None = None


class PolarAlignWorkflow(SolveWorkflow):
    """Measure the polar-alignment error and then keep it up to date while the user adjusts (PLT-080)."""

    def __init__(
        self,
        solver: PlateSolver,
        camera=None,
        mount=None,
        *,
        latitude: float,
        longitude: float,
        on_progress: Callable[[PolarAlignProgress], None] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(solver, camera=camera, mount=mount, **kwargs)
        self.latitude, self.longitude = latitude, longitude
        self._on_progress = on_progress or (lambda progress: None)
        self.error: PolarError | None = None      # the latest
        self.end_reason = ""                      # why live adjustment ended by itself, if it did
        self.warnings: tuple[str, ...] = ()
        self._reading = 0
        self._measured_at: dt.datetime | None = None
        self._failure = ""                        # why the last _capture_solve gave nothing
        self._reset()

    def _reset(self) -> None:
        self._phase, self._last_message = "", ""
        self._verify_requested = self._verifying = False
        self._target_arcsec = DEFAULT_TARGET_ARCSEC
        self._measured: tuple[float, dt.datetime] | None = None
        self._axis: np.ndarray | None = None
        self._anchor: tuple[np.ndarray, dt.datetime] | None = None    # a position, and when the camera was there
        self._untouched = False                   # the adjusters have not moved since the measurement
        self._noise = NOISE_FLOOR_ARCSEC
        self._hint: tuple[float, float] | None = None
        self._attempt = 0
        self._sweep = 1.0                         # which way in RA the last measurement turned

    @property
    def can_verify(self) -> bool:
        """Whether a Verify can be asked for: adjusting, and none already under way."""
        return (self._phase == "adjusting" and not self.end_reason and not self.stopped
                and not self._verifying and not self._verify_requested)

    def request_verify(self) -> bool:
        """Ask for the axis to be measured afresh; it starts after the frame in hand. ``False`` if it cannot."""
        if not self.can_verify:
            return False
        self._verify_requested = True
        return True

    def _verify_reason(self, phase: str) -> str:
        error = self.error
        if phase != "adjusting" or error is None or self.end_reason or self._verifying or self._verify_requested:
            return ""
        if error.disturbed:
            return "The measurement could not be trusted."
        if error.measured:
            return ""
        if error.total_arcsec <= self._target_arcsec:
            return "The live figures are within the target accuracy, but they carry the last measurement's error."
        if error.total_arcsec <= (error.uncertainty_arcsec or 0.0):
            return "The live figures are smaller than the measurement can resolve."
        return ""

    async def align(self, settings: PolarAlignSettings) -> None:
        """Measure, then adjust until :meth:`stop` is called (or the error can no longer be updated, in which case
        :attr:`end_reason` says why)."""
        self.error, self.end_reason, self.warnings = None, "", ()
        self._reading, self._measured_at = 0, None
        self._reset()
        self._target_arcsec = settings.target_arcsec
        await self._run(self._align(settings))

    def _report(self, phase: str, message: str, step: int = 0, error: PolarError | None = None,
                geometry: TargetGeometry | None = None, stale: bool = False, problem: str = "") -> None:
        self._log(message)
        self._phase, self._last_message = phase, message
        total, at = self._measured if self._measured is not None else (None, None)
        self._on_progress(PolarAlignProgress(
            phase, message, step=step, error=error, geometry=geometry,
            measuring_for="verify" if self._verifying and phase == "measuring" else "start",
            can_verify=self.can_verify, verify_reason=self._verify_reason(phase), measured_total_arcsec=total,
            measured_total_at=at,
            target_offset=None if geometry is None else geometry.offset_arcmin, reading=self._reading,
            measured_at=self._measured_at, stale=stale, problem=problem, warnings=self.warnings))

    def _end_adjusting(self, reason: str) -> None:
        self.end_reason = reason
        logger.warning("Polar alignment ended: %s", reason)
        self._report("adjusting", reason, MEASURE_POINTS, stale=True, problem=reason)

    async def _tracking_off(self) -> bool:
        """Whether the mount says it is not tracking. A mount that does not say is taken to be tracking."""
        try:
            return (await self.mount.get_status() or {}).get("tracking") is False
        except Exception:
            return False

    def _crosses_meridian(self, start_ra: float, dec: float, offsets: list[float],
                          on_meridian: bool = False) -> bool:
        """Whether turning to *offsets* degrees from *start_ra* takes a GEM across the meridian (where it
        would flip, which ruins the measurement). Near a pole there is no meridian to speak of."""
        if abs(dec) > 90.0 - _POLE_NEIGHBOURHOOD_DEG:
            return False
        from galileo.planning.star_atlas import julian_date, local_sidereal_deg
        lst = local_sidereal_deg(julian_date(dt.datetime.now(dt.UTC)), self.longitude)
        hour_angles = [_wrap180(lst - (start_ra + offset)) for offset in offsets]
        if not on_meridian:
            hour_angles += [angle + _MERIDIAN_MARGIN_DEG for angle in hour_angles]
        if on_meridian:              # starting on the meridian (the zenith): fine if every turn goes the same way from it
            hour_angles[0] = 0.0
            return min(hour_angles) < 0.0 < max(hour_angles)
        return min(hour_angles) <= 0.0 <= max(hour_angles)

    async def _slew_and_arrive(self, ra: float, dec: float, system: str | None, settings: PolarAlignSettings,
                               ) -> tuple[float, float, str | None] | None:
        """Slew to the mount-frame position (*ra*, *dec*) and wait until the mount reports being there, then settle.
        Returns where it ended up, or ``None`` (after saying so) if it never got there. A mount's "slewing" flag can
        still read false just after the command, so the slew finishing is not taken as arriving: a frame taken then
        is of the wrong place."""
        await self._slew(mount_frame_to_j2000(ra, dec, system), system)
        deadline = asyncio.get_running_loop().time() + settings.arrival_timeout_s
        while True:
            position = await self._mount_position()
            if position is not None:
                separation = math.hypot(_wrap180(position[0] - ra) * math.cos(math.radians(dec)), position[1] - dec)
                if separation <= _ARRIVAL_TOLERANCE_DEG and not await self._mount_slewing():
                    break
            if asyncio.get_running_loop().time() >= deadline:
                self._report("measuring", "The mount did not reach the position it was sent to, so no frame was taken "
                                          "there. Check that it is unparked, tracking, and clear of its limits.")
                return None
            await asyncio.sleep(1.0)
        await asyncio.sleep(settings.settle_s)
        return position

    async def _mount_slewing(self) -> bool:
        """Whether the mount says it is still in motion. Within a degree of the target is not the same as stopped:
        a mount decelerating into its last degree would otherwise be imaged while still moving."""
        try:
            return bool((await self.mount.get_status() or {}).get("slewing"))
        except Exception:
            return False

    def _zenith_j2000(self) -> tuple[float, float]:
        """The zenith now (RA = local sidereal time, Dec = latitude, of date) as J2000 coordinates."""
        from galileo.planning.star_atlas import julian_date, local_sidereal_deg
        lst = local_sidereal_deg(julian_date(dt.datetime.now(dt.UTC)), self.longitude)
        return mount_frame_to_j2000(lst, self.latitude, None)

    async def _go_to_zenith(self, settings: PolarAlignSettings, system: str | None) -> int | None:
        """Slew to the zenith and solve to check the mount really is there. If it is not (it has never been synced,
        so its idea of its position is wrong) sync it to the solution and slew again, up to ``_ZENITH_PASSES``
        times. Returns how many frames were taken, or ``None`` after saying why the run cannot start."""
        attempt = 0
        for pass_number in range(1, _ZENITH_PASSES + 1):
            zenith = self._zenith_j2000()
            self._report("measuring", "Moving the mount to the zenith to start…" if pass_number == 1
                         else "Moving the mount to the zenith again…")
            mount_zenith = j2000_to_mount_frame(*zenith, system)
            if await self._slew_and_arrive(mount_zenith[0], mount_zenith[1], system, settings) is None:
                return None
            self._report("measuring", "Taking a frame at the zenith to check the mount is there…")
            solved = None
            for hint in (zenith, None):              # then blind, in case the mount's position is far out
                frame = await self._capture(settings, attempt)
                attempt += 1
                if frame is None:
                    return None
                result = await self._solve(frame, hint, settings)
                if result.success and result.ra_deg is not None and result.dec_deg is not None:
                    solved = (result.ra_deg, result.dec_deg)
                    break
            if solved is None:
                self._report("measuring", "The frame at the zenith did not solve, so the mount's position cannot be "
                                          "checked. Check focus and exposure, and that the sky is clear overhead.")
                return None
            d_ra, d_dec = angular_offset_arcsec(*solved, *zenith)
            off_deg = math.hypot(d_ra, d_dec) / 3600.0
            if off_deg <= _ARRIVAL_TOLERANCE_DEG:
                self._log(f"The mount is at the zenith ({off_deg * 60.0:.1f}′ off).")
                return attempt
            self._report("measuring", f"The mount is {off_deg:.1f}° from the zenith, not where it reports being. "
                                      "Syncing it to the solution" +
                         (" and moving to the zenith again…" if pass_number < _ZENITH_PASSES else "."))
            await self._sync(solved, system)
        self._log("The mount is still not at the zenith after syncing; carrying on from where it is.")
        return attempt

    async def _check_and_sync(self, settings: PolarAlignSettings, position: tuple[float, float, str | None],
                              system: str | None) -> tuple[int, tuple[float, float, str | None]] | None:
        """Solve where the mount points now and, if the solution is not where it reports being, sync it to the
        solution. Returns the frames taken and the mount's (possibly new) position, or ``None`` after saying why
        the run cannot start."""
        reported = mount_frame_to_j2000(position[0], position[1], system)
        self._report("measuring", "Taking a frame where the mount points to check its position…")
        attempt, solved = 0, None
        for hint in (reported, None):                # then blind, in case the mount's position is far out
            frame = await self._capture(settings, attempt)
            attempt += 1
            if frame is None:
                return None
            result = await self._solve(frame, hint, settings)
            if result.success and result.ra_deg is not None and result.dec_deg is not None:
                solved = (result.ra_deg, result.dec_deg)
                break
        if solved is None:
            self._report("measuring", "The first frame did not solve, so the mount's position cannot be checked. "
                                      "Check focus and exposure, and that the field has stars.")
            return None
        d_ra, d_dec = angular_offset_arcsec(*solved, *reported)
        off_deg = math.hypot(d_ra, d_dec) / 3600.0
        if off_deg <= _ARRIVAL_TOLERANCE_DEG:
            self._log(f"The mount is where it reports ({off_deg * 60.0:.1f}′ off).")
            return attempt, position
        self._report("measuring", f"The mount is {off_deg:.1f}° from where it reports being. Syncing it to the solution…")
        await self._sync(solved, system)
        fresh = await self._mount_position()
        return attempt, fresh if fresh is not None else position

    async def _align(self, settings: PolarAlignSettings) -> None:
        if self.mount is None:
            self._log("Polar alignment needs a connected mount to rotate.")
            return
        position = await self._mount_position()
        if position is None:
            self._log("The mount's position is unknown, so it cannot be rotated.")
            return
        system = position[2]
        direction = 1.0 if settings.direction == "east" else -1.0

        attempt = 0
        on_meridian = False
        if settings.slew_from_zenith:
            # The scope can be anywhere to begin with, and its idea of where it points may be wrong (never synced).
            # It is first sent to the zenith and a solve there confirms it; if it is somewhere else the mount is
            # synced to the solution and sent again. The measuring then starts right there, the zenith being the
            # first position, and the other two follow by turning in RA.
            zenith_attempts = await self._go_to_zenith(settings, system)
            if zenith_attempts is None:
                return
            attempt = zenith_attempts
            position = await self._mount_position()
            if position is None:
                self._report("measuring", "The mount's position is unknown after reaching the zenith.")
                return
            start_ra, dec, system = position
            on_meridian = True                       # the zenith is on the meridian: only the turn away from it counts
        else:
            # Measure from where the mount already points. A solve there first checks the mount's idea of its
            # position and syncs it if wrong; the other two positions follow by turning in RA at the same declination.
            checked = await self._check_and_sync(settings, position, system)
            if checked is None:
                return
            attempt, position = checked
            start_ra, dec, system = position
        start_ra_date, dec_date = j2000_to_mount_frame(*mount_frame_to_j2000(start_ra, dec, system), None)
        step, warning = self._choose_step(settings, direction, start_ra_date, dec_date, on_meridian)
        if step is None:
            self._report("measuring", warning)
            return
        offsets = [direction * step * i for i in range(MEASURE_POINTS)]
        last = mount_frame_to_j2000((start_ra + offsets[-1]) % 360.0, dec, system)
        self.warnings = ((warning,) if warning else ()) + tuple(pointing_warnings(horizon_vector(
            *j2000_to_mount_frame(*last, None), dt.datetime.now(dt.UTC), self.latitude, self.longitude,
            refract=False)))
        for warning in self.warnings:
            logger.warning("Polar alignment: %s", warning)
            self._report("measuring", warning)
        self._sweep, self._attempt = direction, attempt
        self._hint = mount_frame_to_j2000(start_ra, dec, system)
        measured = await self._measure(settings, start_ra, dec, system, step, direction)
        if measured is None:
            return
        self._take_measurement(settings, *measured)
        if cast(PolarError, self.error).disturbed:
            warning = ("Something other than the RA axis moved between the positions, so this measurement cannot be "
                       "trusted. Check for a loose clamp, dragging cables or movement in Dec, then Verify.")
            self.warnings += (warning,)
            logger.warning("Polar alignment: %s", warning)
        self._report_measurement(measured, "Turn the altitude and azimuth adjusters to bring the X into the circle.")
        await self._adjust(settings)

    async def _measure(self, settings: PolarAlignSettings, start_ra: float, dec: float, system: str | None,
                       step: float, direction: float) -> tuple[AxisMeasurement, np.ndarray, dt.datetime, SolveResult] | None:
        """Solve at :data:`MEASURE_POINTS` positions turning *step* degrees in RA from where the mount is, and fit
        the axis. Returns the measurement with the last position, its time and a solve there, or ``None`` after
        saying why."""
        offsets = [direction * step * i for i in range(MEASURE_POINTS)]
        way = "east" if direction > 0 else "west"
        prefix = "Verifying: position" if self._verifying else "Position"
        vectors: list[np.ndarray] = []
        stamps: list[dt.datetime] = []
        counts: list[int] = []
        squares, freedom = 0.0, 0
        result: SolveResult | None = None

        for i in range(MEASURE_POINTS):
            if i:
                self._report("measuring", f"Rotating the mount {step:g}° {way} to position {i + 1} of "
                                          f"{MEASURE_POINTS}…", i)
                moved = await self._slew_and_arrive((start_ra + offsets[i]) % 360.0, dec, system, settings)
                if moved is None:
                    return None
                self._hint = mount_frame_to_j2000(moved[0], moved[1], system)
                turned = _wrap180(moved[0] - start_ra)
                if abs(turned) < _TRAVEL_WARN_FRACTION * abs(offsets[i]):
                    self._log(f"The mount turned {turned:+.1f}° of the {offsets[i]:+.1f}° asked for; carrying on.")
            frames: list[tuple[float, float, float]] = []
            epoch: dt.datetime | None = None
            for frame_number in range(FRAMES_PER_POSITION):
                self._report("measuring", f"{prefix} {i + 1} of {MEASURE_POINTS}: taking and solving frame "
                                          f"{frame_number + 1} of {FRAMES_PER_POSITION}…", i + 1)
                solved = await self._capture_solved(settings, self._hint, self._attempt)
                self._attempt += 1
                if solved is None:
                    continue
                result, stamp = solved
                epoch = epoch or stamp
                frames.append((cast(float, result.ra_deg), cast(float, result.dec_deg),     # checked when solved
                               (stamp - epoch).total_seconds()))
            if not frames or epoch is None:
                self._report("measuring", f"Position {i + 1} did not solve, so the axis cannot be measured. "
                                          f"{self._failure}", i + 1)
                return None
            ra, dec_solved, seconds = mean_position(frames)
            when = epoch + dt.timedelta(seconds=seconds)
            vectors.append(sky_vector(ra, dec_solved, when, self.latitude, self.longitude, settings.refraction))
            stamps.append(when)
            counts.append(len(frames))
            added, dof = scatter_of(frames)
            squares, freedom = squares + added, freedom + dof

        try:
            measurement = assess_axis(vectors, counts, math.sqrt(squares / freedom) if freedom else 0.0,
                                      self.latitude)
        except PolarAlignError as exc:
            self._report("measuring", str(exc), MEASURE_POINTS)
            return None
        return measurement, vectors[-1], stamps[-1], cast(SolveResult, result)

    def _take_measurement(self, settings: PolarAlignSettings, measurement: AxisMeasurement, vector: np.ndarray,
                          when: dt.datetime, result: SolveResult) -> None:
        """Make *measurement* the one the figures rest on."""
        self.error = replace(polar_error(measurement.axis, self.latitude, settings.target_arcsec, measured=True),
                             uncertainty_arcsec=measurement.uncertainty_arcsec, disturbed=measurement.disturbed)
        self._axis, self._anchor = measurement.axis, (vector, when)
        self._noise, self._untouched = measurement.noise_arcsec, True
        self._measured = (self.error.total_arcsec, when)
        self._reading, self._measured_at = self._reading + 1, when
        logger.info("Polar alignment measurement: noise per solve %.1f arcsec, uncertainty %.0f arcsec",
                    measurement.noise_arcsec, measurement.uncertainty_arcsec)
        self._log_reading(vector, self.error)

    def _report_measurement(self, measured: tuple, then: str) -> None:
        measurement, _vector, when, result = measured
        error = cast(PolarError, self.error)
        verdict = "Polar alignment complete: the" if error.aligned else "The"
        self._report("adjusting", f"{verdict} polar axis is {format_angle(error.total_arcsec)} from the pole "
                                  f"(±{format_distance(measurement.uncertainty_arcsec)}). {then}",
                     MEASURE_POINTS, error,
                     target_geometry(result, measurement.axis, when, self.latitude, self.longitude))

    async def _verify(self, settings: PolarAlignSettings) -> None:
        """Measure the axis afresh, turning back the way the last measurement came. The result replaces the old one;
        if there is none, or it cannot be trusted, the old axis is kept and followed from where the mount now is."""
        self._verify_requested, self._verifying = False, True
        previous, was_untouched = cast(PolarError, self.error), self._untouched
        self.error, self._untouched = replace(previous, measured=False), False
        measured, turned, problem = None, False, ""
        try:
            self._report("measuring", "Verifying: measuring the polar axis again. Do not touch the adjusters.",
                         error=self.error)
            position = await self._mount_position()
            if position is None:
                problem = "The mount's position is unknown."
            else:
                ra, dec, system = position
                direction = -self._sweep
                way = replace(settings, direction="east" if direction > 0 else "west")
                of_date = j2000_to_mount_frame(*mount_frame_to_j2000(ra, dec, system), None)
                step, warning = self._choose_step(way, direction, *of_date, False)
                if step is None:
                    problem = warning
                else:
                    if warning:
                        self._log(warning)
                    turned, self._sweep = True, direction
                    measured = await self._measure(settings, ra, dec, system, step, direction)
                    if measured is None:
                        problem = self._last_message
                    elif measured[0].disturbed:
                        measured, problem = None, "Something other than the RA axis moved between the positions."
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Polar alignment: Verify failed")
            turned, problem = True, f"{exc}"
        finally:
            self._verifying = False
        if measured is not None:
            self.warnings = tuple(w for w in self.warnings if not w.startswith("Something other than"))
            self._take_measurement(settings, *measured)
            self._report_measurement(measured, "Verified.")
            return
        if turned:
            self._anchor = None                  # taken again where the mount is now
        else:
            self.error, self._untouched = previous, was_untouched
        self._report("adjusting", f"Verify did not work: {problem} The figures are from the earlier measurement.",
                     MEASURE_POINTS, self.error)

    def _choose_step(self, settings: PolarAlignSettings, direction: float, ra: float, dec: float,
                     on_meridian: bool) -> tuple[float | None, str]:
        """The turn between positions: the one asked for (no wider than keeps the whole turn within
        ``MAX_SPAN_DEG``), or the widest narrower one that stays this side of the meridian and high enough to
        solve. Returns it with a warning when narrowed, or ``None`` with why no turn fits."""
        from galileo.planning.star_atlas import equatorial_to_horizontal, julian_date, local_sidereal_deg
        turns = MEASURE_POINTS - 1
        asked = min(settings.step_deg, MAX_SPAN_DEG / turns)
        lst = local_sidereal_deg(julian_date(dt.datetime.now(dt.UTC)), self.longitude)

        def altitude(offset: float) -> float:
            return float(equatorial_to_horizontal(ra + offset, dec, lst, self.latitude)[0])

        floor = min(_MIN_ALTITUDE_DEG, altitude(0.0))
        first_reason = ""
        for step in (asked, *(s for s in _NARROWER_STEPS if s < asked)):
            offsets = [direction * step * i for i in range(MEASURE_POINTS)]
            if self._crosses_meridian(ra, dec, offsets, on_meridian):
                reason = "would take the mount across the meridian, where it would flip"
            elif min(altitude(offset) for offset in offsets) < floor - 0.01:
                reason = f"would take the camera below {_MIN_ALTITUDE_DEG:g}° altitude"
            else:
                return step, "" if step == asked else (
                    f"Measuring over {step * turns:g}° instead of {asked * turns:g}°, which is less accurate: "
                    f"a wider turn {first_reason}.")
            first_reason = first_reason or reason
        return None, (f"Turning {settings.direction} {first_reason}. Turn the other way, or start further from the "
                      "meridian or higher up.")

    def _log_reading(self, field: np.ndarray, error: PolarError) -> None:
        """One line per reading in the log file, so a night's adjusting can be worked through afterwards."""
        alt, az = vector_altaz(field)
        logger.info("Polar alignment reading %d: field alt %.4f deg az %.4f deg; axis error total %.0f arcsec, "
                    "altitude %+.0f, azimuth %+.0f", self._reading, alt, az, error.total_arcsec,
                    error.altitude_arcsec, error.azimuth_arcsec)

    async def _adjust(self, settings: PolarAlignSettings) -> None:
        """Keep solving where the measuring ended and update the error from how the field has moved, measuring afresh
        when asked (Verify). A frame that gives no reading leaves the last one, marked stale with the reason, and is
        retried."""
        loop = asyncio.get_running_loop()
        last_good = loop.time()
        failures = 0
        while True:
            if self._verify_requested:
                await self._verify(settings)
                failures, last_good = 0, loop.time()
                continue
            fresh = await self._capture_solve(settings, self._hint, self._attempt)
            self._attempt += 1
            # Checked after the frame, so one taken while tracking was off is never read as a turn of the knobs.
            if await self._tracking_off():
                self._end_adjusting("The mount is not tracking, so the error can no longer be updated. Turn tracking on "
                                    "and start polar alignment again.")
                return
            axis, adjusted = cast(np.ndarray, self._axis), None
            problem = self._failure
            if fresh is not None:
                if self._anchor is None:             # first frame after a Verify that moved the mount but failed
                    self._anchor = (fresh[0], fresh[1])
                anchor, anchor_time = self._anchor
                seconds = (fresh[1] - anchor_time).total_seconds()
                adjusted = axis_after_adjustment(axis, anchor, fresh[0], seconds, self.latitude)
                problem = "The picture moved in a way the altitude and azimuth adjusters cannot explain."
            if fresh is None or adjusted is None:
                failures += 1
                logger.warning("Polar alignment: no new reading (%d in a row): %s", failures, problem)
                if loop.time() - last_good >= _ADJUST_GIVE_UP_S:
                    self._end_adjusting(f"No new reading for {_ADJUST_GIVE_UP_S / 60.0:.0f} minutes, so live adjustment "
                                        f"has stopped. Last problem: {problem}")
                    return
                self._report("adjusting", f"Not updated: {problem} Still trying ({failures} in a row); the figures "
                                          f"are from reading {self._reading}.", MEASURE_POINTS, stale=True,
                             problem=problem)
                await asyncio.sleep(_ADJUST_RETRY_PAUSE_S)
                continue
            failures, last_good = 0, loop.time()
            if self._untouched:
                expected = _rotate_about(anchor, axis, tracking_angle(seconds, self.latitude))
                moved = math.degrees(math.atan2(float(np.linalg.norm(np.cross(expected, fresh[0]))),
                                                float(expected @ fresh[0]))) * 3600.0
                self._untouched = moved <= max(_MOVED_NOISES * self._noise, _MOVED_MIN_ARCSEC)
            if self._untouched:
                adjusted = axis                      # nothing turned: the measured figures stand
            else:
                measured_error = cast(PolarError, self.error)
                self.error = replace(polar_error(adjusted, self.latitude, settings.target_arcsec),
                                     uncertainty_arcsec=measured_error.uncertainty_arcsec,
                                     disturbed=measured_error.disturbed)
            error = cast(PolarError, self.error)
            self._reading, self._measured_at = self._reading + 1, fresh[1]
            self._log_reading(fresh[0], error)
            verdict = "Polar alignment complete: the" if error.aligned else "The"
            message = (f"{verdict} polar axis is {format_angle(error.total_arcsec)} from the pole "
                       f"(±{format_distance(error.uncertainty_arcsec or 0.0)}, reading {self._reading}).")
            if not error.measured and all(g.done for g in error.guides()):
                message += " Both adjusters are within the target on this live estimate. Verify measures it afresh."
            self._report("adjusting", message, MEASURE_POINTS, error,
                         target_geometry(fresh[2], adjusted, fresh[1], self.latitude, self.longitude))

    async def _capture_solved(self, settings: PolarAlignSettings, hint, attempt: int,
                              ) -> tuple[SolveResult, dt.datetime] | None:
        """One frame, solved: the solver's result and the frame's mid-exposure time, or ``None`` if either step
        failed (:attr:`_failure` says why)."""
        self._failure = ""
        frame = await self._capture(settings, attempt)
        if frame is None:
            self._failure = "The camera did not give a frame."
            return None
        stamp = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=settings.exposure_s / 2.0)
        result = await self._solve(frame, hint, settings)
        if not result.success or result.ra_deg is None or result.dec_deg is None:
            reason = (result.failure_reason or "no solution").rstrip(".")
            self._failure = f"The frame did not solve: {reason}."
            return None
        return result, stamp

    async def _capture_solve(self, settings: PolarAlignSettings, hint, attempt: int) -> tuple[np.ndarray, dt.datetime, object] | None:
        """One frame, solved: where it points in the horizon frame, when (mid-exposure) and the solver's result,
        or ``None`` if either step failed."""
        solved = await self._capture_solved(settings, hint, attempt)
        if solved is None:
            return None
        result, stamp = solved
        return (sky_vector(cast(float, result.ra_deg), cast(float, result.dec_deg), stamp, self.latitude, self.longitude, settings.refraction),
                stamp, result)
