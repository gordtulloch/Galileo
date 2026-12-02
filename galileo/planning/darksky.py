# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""DarkSkySites sky-brightness client (What's Up Tonight Bortle / SQM line).

Uses ``GET https://darkskysites.com/api/sqm?lat=..&lng=..`` (zenith SQM in mag/arcsec² and a Bortle class derived
from it). The key goes in the ``x-api-key`` header, never the URL, and is set under Options > Planning. The values
are modelled, not a meter reading. Free-tier use requires a visible "DarkSkySites.com" credit next to the numbers.
Standard library only; failures never raise: ``fetch_sky_brightness`` returns an error string the screen shows.
"""

from __future__ import annotations

import contextlib
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

logger = logging.getLogger(__name__)

API_URL = "https://darkskysites.com/api/sqm"
SITE_URL = "https://darkskysites.com"
# A site's modelled brightness changes at most monthly, so one lookup per location per run is plenty and keeps
# well inside the free tier's daily call allowance.
_CACHE_SECONDS = 24 * 3600.0
_cache: dict[tuple[str, float, float], tuple[float, SkyBrightness]] = {}


@dataclass(frozen=True)
class SkyBrightness:
    sqm: float            # mag/arcsec², higher is darker
    bortle: int           # 1 (darkest) .. 9
    description: str


def fetch_sky_brightness(api_key: str, latitude: float, longitude: float,
                         timeout: float = 15.0) -> tuple[SkyBrightness | None, str]:
    """``(value, "")`` on success, else ``(None, reason)``. Cached for a day per key/location."""
    key = api_key.strip()
    if not key:
        return None, "no API key set (Options > Planning)"
    cache_key = (key, round(latitude, 3), round(longitude, 3))
    hit = _cache.get(cache_key)
    if hit and time.monotonic() - hit[0] < _CACHE_SECONDS:
        return hit[1], ""
    query = urllib.parse.urlencode({"lat": f"{latitude:.5f}", "lng": f"{longitude:.5f}"})
    req = urllib.request.Request(f"{API_URL}?{query}", headers={"x-api-key": key, "Accept": "application/json"})  # noqa: S310 -- fixed https URL
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 -- fixed https URL
            data = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        detail = ""
        with contextlib.suppress(Exception):
            body = json.loads(exc.read())
            detail = str(body.get("error") or body.get("message") or "") if isinstance(body, dict) else ""
        reason = {
            400: "invalid location", 401: "key missing or invalid", 403: "key suspended or restricted",
            404: "no data for this location", 422: "no data for this location",
            429: "quota or rate limit reached, try later",
        }.get(exc.code, f"HTTP {exc.code}")
        logger.warning("DarkSkySites HTTP %s: %s", exc.code, detail)
        return None, reason
    except Exception as exc:
        logger.warning("DarkSkySites request failed: %s", exc)
        return None, f"request failed ({exc})"
    try:
        value = SkyBrightness(sqm=float(data["sqm"]), bortle=int(data["bortleClass"]),
                              description=str(data.get("bortleDescription") or ""))
    except (KeyError, TypeError, ValueError):
        logger.warning("DarkSkySites unexpected response: %s", str(data)[:300])
        return None, "unexpected response"
    _cache[cache_key] = (time.monotonic(), value)
    return value, ""
