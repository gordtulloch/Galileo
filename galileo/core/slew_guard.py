# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Refuse slews into the observatory's horizon obstructions.

The mount adapters call :func:`get_slew_guard` before they move, so every route to a
slew — the Mount page, the Star Atlas Goto, a session, plate-solve centring, the
meridian flip — is covered by the one check. The guard is off until the application
switches it on (Options > Planning, "Do not slew where obstructed") and hands it the
current Observatory's horizon and site; while it is off, or has no horizon, it never
blocks anything.
"""

from __future__ import annotations

import datetime as _dt
import logging
from typing import Any

from galileo.exceptions import MountLimitError, SlewObstructedError
from galileo.notices import WARNING, post_notice

logger = logging.getLogger(__name__)


class SlewGuard:
    """Holds the obstruction horizon and the site it belongs to.

    ``horizon`` is any object with ``is_obstructed(altitude_deg, azimuth_deg)`` (in
    practice ``galileo.planning.visibility.HorizonProfile``). ``latitude`` and
    ``longitude`` (degrees, east positive) are needed only to turn the RA/Dec of a
    coordinate slew into the altitude/azimuth the horizon is described in."""

    def __init__(self) -> None:
        self.pier = ""           # tags this guard's notices (NOTE-080)
        self.enabled = False
        self.horizon: Any = None
        self.latitude: float | None = None
        self.longitude: float | None = None
        # The Pier's Mount-page altitude / hour-angle limits (EQP-MNT-070). Unlike the horizon
        # they are enforced whenever a limit is enabled, whatever ``enabled`` says.
        self.limits: Any = None

    def check_altaz(self, altitude_deg: float, azimuth_deg: float) -> None:
        """Raise :class:`SlewObstructedError` if that direction is obstructed and the guard is on,
        or :class:`MountLimitError` if it breaks the mount's limits. A target below the horizon posts
        an on-screen notice whether or not it is refused."""
        if altitude_deg < 0.0:
            notify_below_horizon(altitude_deg, azimuth_deg, self.pier)
        self._check_limits(altitude_deg, azimuth_deg)
        if not self.enabled or self.horizon is None:
            return
        if self.horizon.is_obstructed(altitude_deg, azimuth_deg % 360.0):
            logger.warning("Slew refused: Alt %.2f° Az %.2f° is obstructed", altitude_deg, azimuth_deg)
            if altitude_deg >= 0.0:      # below 0° has been announced already
                post_notice("slew.obstructed", "Slew target is obstructed",
                            f"Alt {altitude_deg:.1f}°  Az {azimuth_deg % 360.0:.1f}° is behind your horizon. "
                            "The slew was not sent.", WARNING, pier=self.pier)
            raise SlewObstructedError()

    def check_radec(self, ra_deg: float, dec_deg: float, when: _dt.datetime | None = None) -> None:
        """As :meth:`check_altaz`, for coordinates of date (what the mount adapters are
        handed) as seen from the site now, or at *when* (UTC)."""
        need_limits = self.limits is not None and (self.limits.alt_limits_enabled or self.limits.ha_limits_enabled)
        if self.latitude is None or self.longitude is None:
            if need_limits or (self.enabled and self.horizon is not None):
                logger.warning("Horizon/limit check skipped: the Observatory has no latitude/longitude set")
            return
        from galileo.planning import star_atlas as sa
        when = when or _dt.datetime.now(_dt.UTC)
        lst = sa.local_sidereal_deg(sa.julian_date(when), self.longitude)
        alt, az = sa.equatorial_to_horizontal(ra_deg, dec_deg, lst, self.latitude)
        if need_limits:
            if alt < 0.0:                # the limits may refuse before check_altaz gets to say so
                notify_below_horizon(float(alt), float(az), self.pier)
            self._raise_if_limited(float(alt), ((lst - ra_deg) / 15.0 + 12.0) % 24.0 - 12.0)
        self.check_altaz(float(alt), float(az))

    def _check_limits(self, altitude_deg: float, azimuth_deg: float) -> None:
        if self.limits is None or not (self.limits.alt_limits_enabled or self.limits.ha_limits_enabled):
            return
        ha = None
        if self.latitude is not None:
            from galileo.mount_limits import hour_angle_from_altaz
            ha = hour_angle_from_altaz(altitude_deg, azimuth_deg, self.latitude)
        self._raise_if_limited(altitude_deg, ha)

    def _raise_if_limited(self, altitude_deg: float, ha_hours: float | None) -> None:
        from galileo.mount_limits import check_target
        found = check_target(self.limits, altitude_deg, ha_hours)
        if found:
            message = "Unable to slew there: " + "; ".join(found)
            logger.warning("Slew refused: %s", message)
            raise MountLimitError(message)


def notify_below_horizon(altitude_deg: float, azimuth_deg: float | None = None, pier: str = "") -> None:
    """Post the on-screen notice for a requested slew whose target is below the horizon."""
    where = f"Alt {altitude_deg:.1f}°"
    if azimuth_deg is not None:
        where += f"  Az {azimuth_deg % 360.0:.1f}°"
    logger.warning("Slew requested below the horizon: %s", where)
    post_notice("slew.below_horizon", "Slew target is below the horizon", where, WARNING, pier=pier)


_guards: dict[Any, SlewGuard] = {}
_enabled_default = False


def get_slew_guard(key: Any = None) -> SlewGuard:
    """The guard for *key* (a Pier key), so two Piers — possibly in different
    Observatories with different horizons — don't share one obstruction
    check. *key* defaults to a fallback guard shared by anything with no
    Pier context of its own (e.g. a mount adapter that hasn't been bound to
    a Pier yet)."""
    if key not in _guards:
        guard = SlewGuard()
        guard.enabled = _enabled_default
        guard.pier = "" if key is None else str(key)
        _guards[key] = guard
    return _guards[key]


def set_slew_guard_enabled(enabled: bool) -> None:
    """"Do not slew where obstructed" (Options > Planning) is a single
    app-wide setting, not per-Observatory — apply it to every Pier's guard
    that exists yet, and remember it for any Pier connected later."""
    global _enabled_default
    _enabled_default = enabled
    for guard in _guards.values():
        guard.enabled = enabled
