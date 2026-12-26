# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Read the event log a run writes."""
import json

from settings import OUT


def load():
    with open(OUT / "events.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]
