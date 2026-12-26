# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Failures and notable events: python summ.py [seconds into the run to start from]."""
import collections
import json
import sys

from events import load

NOTABLE = {"session", "timeout", "stall", "hang", "driver_crash", "app_crash", "blocked_write", "dialog", "cycle",
           "finished", "stop_time"}

since = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
events = load()
failures: collections.Counter[str] = collections.Counter()
detail: dict[str, str] = {}
for e in events:
    if e["t"] <= since:
        continue
    kind = e["kind"]
    if kind == "step" and not e["ok"]:
        failures[e["name"]] += 1
        detail[e["name"]] = e["detail"][-260:]
    elif kind in NOTABLE:
        print(kind, json.dumps({k: v for k, v in e.items() if k not in ("kind", "wall", "phase", "stack")})[:300])
    elif kind == "log" and e["n"] == 1:
        print("LOG", e["level"], e["logger"], e["msg"][:220])

print("--- failed steps")
for name, count in failures.items():
    text = detail[name].replace("\n", " ")
    print(name, count, "|", text)
print("last event t =", events[-1]["t"])
