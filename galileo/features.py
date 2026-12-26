# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Features held back from this release.

The code stays in the tree and under test; only the way in is closed. A deferred feature's screens are
not built, its help is not listed, and a deferred plugin is neither offered in the marketplace nor
loaded from an installed copy. To release a feature, remove its name from :data:`DEFERRED` (and, for a
plugin, from ``UNLISTED`` in Galileo-Plugins' ``build_plugins.py``).

For development, set ``GALILEO_ENABLE_DEFERRED`` to a comma-separated list of names, or ``all``.
"""

from __future__ import annotations

import os

#: Core features: ``outreach``; ``notifications`` (e-mail, text and phone delivery); ``schedule`` (the
#: Schedule screen and Autoschedule); ``cloud_sync``; ``finishing`` (Siril finishing recipes); ``dual_band``;
#: ``auto_stack`` (idle stacking). Every other name is a plugin's manifest name.
DEFERRED = frozenset({
    "outreach",
    "notifications",
    "schedule",
    "cloud_sync",
    "finishing",
    "dual_band",
    "auto_stack",
    "nodeconnect",
    "webconnect",
    "generic_relay",
    "switchbot_bot",
})

#: Screen ids (Options items and help documents) that belong to a deferred feature.
_SCREENS = {
    "connect_link_outreach": "outreach",
    "options.connect_link_outreach": "outreach",
    "options.notifications": "notifications",
    "planning.schedule": "schedule",
    "cloud": "cloud_sync",
    "library.cloud": "cloud_sync",
}

ENV_VAR = "GALILEO_ENABLE_DEFERRED"


def is_enabled(name: str) -> bool:
    """Whether the feature or plugin *name* is available; anything not deferred is."""
    if name not in DEFERRED:
        return True
    enabled = {part.strip() for part in os.environ.get(ENV_VAR, "").split(",")}
    return "all" in enabled or name in enabled


def is_screen_enabled(screen_id: str) -> bool:
    """Whether the screen, or help document, *screen_id* is available."""
    return is_enabled(_SCREENS.get(screen_id, screen_id))
