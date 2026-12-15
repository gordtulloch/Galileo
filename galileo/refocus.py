# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Automatic refocus triggers for the Imaging screen (IMG-230).

While frames are being captured on the Imaging screen the :class:`RefocusMonitor` watches up to three
things and says when an autofocus run is due: the temperature has drifted by a set amount since the last
focus, a frame's star size (HFR) has grown past a threshold, or a set number of exposures has been taken.
It only decides; the Imaging service runs the autofocus. No Qt, device or filesystem dependency beyond
the shared settings store.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass, fields

logger = logging.getLogger(__name__)

NAMESPACE = "imaging"
KEY = "refocus"

DEFAULT_TEMP_DELTA_C = 1.0
DEFAULT_HFR_THRESHOLD = 4.0
DEFAULT_FRAMES = 20
MIN_STARS_FOR_HFR = 5          # fewer stars than this and a frame's HFR is not trusted (cloud, no field)
HFR_COOLDOWN_FRAMES = 3        # frames to let pass after a refocus before HFR can trigger another

#: Temperature sources a user can monitor: id -> label. Which of them is *available* is up to the page.
SOURCE_LABELS = {"camera": "Camera sensor", "focuser": "Focuser", "weather": "Weather station"}


@dataclass
class RefocusSettings:
    """What triggers a refocus. Each trigger is independent and off until ticked."""
    temp_enabled: bool = False
    temp_delta_c: float = DEFAULT_TEMP_DELTA_C
    temp_source: str = ""                       # a key of SOURCE_LABELS; "" until the user picks one
    hfr_enabled: bool = False
    hfr_threshold: float = DEFAULT_HFR_THRESHOLD
    frames_enabled: bool = False
    frames_every: int = DEFAULT_FRAMES

    @property
    def active(self) -> bool:
        return self.temp_enabled or self.hfr_enabled or self.frames_enabled

    @classmethod
    def from_dict(cls, raw: object) -> RefocusSettings:
        """Settings from a saved dict, with the default for anything missing or invalid."""
        result = cls()
        if not isinstance(raw, dict):
            return result
        for field in fields(cls):
            if field.name not in raw:
                continue
            value, default = raw[field.name], getattr(result, field.name)
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, int):
                ok = isinstance(value, int) and not isinstance(value, bool) and value >= 1
            elif isinstance(default, float):
                ok = (isinstance(value, (int, float)) and not isinstance(value, bool)
                      and math.isfinite(value) and value > 0)
            else:
                ok = isinstance(value, str)
            if ok:
                setattr(result, field.name, type(default)(value))
        return result


def load_refocus_settings(pier_scope: str) -> RefocusSettings:
    from galileo.settings_store import get_setting
    return RefocusSettings.from_dict(get_setting(NAMESPACE, KEY, None, scope=pier_scope))


def save_refocus_settings(pier_scope: str, settings: RefocusSettings) -> None:
    from galileo.settings_store import set_setting
    set_setting(NAMESPACE, KEY, asdict(settings), scope=pier_scope)


class RefocusMonitor:
    """Counts frames and compares readings against the settings; ``check`` returns why a refocus is due."""

    def __init__(self, settings: RefocusSettings) -> None:
        self.settings = settings
        self.baseline_temp: float | None = None    # temperature at the last focus (or the first reading)
        self.frames_since = 0
        self._cooldown = 0

    def check(self, hfr: float | None = None, star_count: int = 0, temperature: float | None = None) -> str | None:
        """Call once per captured frame. *hfr*/*star_count* are that frame's measurement (``None`` when HFR
        monitoring is off), *temperature* the chosen source's reading (``None`` when unavailable).
        Returns the reason a refocus is due, or ``None``."""
        s = self.settings
        self.frames_since += 1
        if self._cooldown > 0:
            self._cooldown -= 1
        if temperature is not None and self.baseline_temp is None:
            self.baseline_temp = temperature       # nothing to compare with yet: this is where focus is taken to be
        if s.frames_enabled and self.frames_since >= s.frames_every:
            return f"{self.frames_since} exposures since the last focus"
        if (s.temp_enabled and temperature is not None and self.baseline_temp is not None
                and abs(temperature - self.baseline_temp) >= s.temp_delta_c):
            return (f"temperature changed {temperature - self.baseline_temp:+.1f} °C "
                    f"since the last focus ({self.baseline_temp:.1f} → {temperature:.1f} °C)")
        if (s.hfr_enabled and self._cooldown == 0 and hfr is not None and math.isfinite(hfr)
                and star_count >= MIN_STARS_FOR_HFR and hfr > s.hfr_threshold):
            return f"HFR {hfr:.2f} is above {s.hfr_threshold:g}"
        return None

    def reset(self, temperature: float | None = None) -> None:
        """A focus run has just finished (however it ended): start counting again from here."""
        self.baseline_temp = temperature
        self.frames_since = 0
        self._cooldown = HFR_COOLDOWN_FRAMES
