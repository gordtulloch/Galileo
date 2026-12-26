# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Summary of a run: sessions, resource use by hour, stalls, log messages and step counts."""
import collections

from events import load

events = load()


def of_kind(kind):
    return [e for e in events if e["kind"] == kind]


sessions = of_kind("session")
print("SESSIONS", len(sessions))
for i, e in enumerate(sessions, 1):
    first = e["errors"][0][:70] if e["errors"] else ""
    print(i, e["wall"], e["name"], e["state"], e["frames"], e["minutes"], len(e["errors"]), first)

resources = of_kind("resources")
for hour in range(int(resources[-1]["t"] // 3600) + 1):
    block = [r for r in resources if hour * 3600 <= r["t"] < (hour + 1) * 3600]
    if not block:
        continue
    last = block[-1]
    print("HOUR", hour + 1, "private MB", round(sum(r["private_mb"] for r in block) / len(block)),
          "handles", last["handles"], "gdi", last["gdi"], "threads", last["py_threads"], "tmp files", last["tmp_files"],
          "longest stall", max(r["max_stall_s"] for r in block))
first = resources[0]
print("first: private MB", first["private_mb"], "handles", first["handles"], "gdi", first["gdi"],
      "threads", first["py_threads"])

stalls = of_kind("stall")
print("stalls over 2 s:", len(stalls))
for low, high in ((2, 5), (5, 10), (10, 15), (15, 30), (30, 10_000)):
    print("  ", low, "to", high, "s:", sum(low <= e["seconds"] < high for e in stalls))

for e in of_kind("stop_time"):
    print("STOP", e["name"], e["cause"], e["seconds"], "s")

logged: collections.Counter[tuple] = collections.Counter()
for e in of_kind("log"):
    key = (e["level"], e["logger"], e["msg"][:90])
    logged[key] = max(logged[key], e["n"])
for key, count in logged.most_common(45):
    print(count, key)

steps = of_kind("step")
print("steps", len(steps), "passed", sum(e["ok"] for e in steps), "cycles", len(of_kind("cycle")))
names = collections.defaultdict(list)
for e in steps:
    if not e["name"].startswith(("click ", "screen ")):
        names[e["name"].split(" #")[0]].append(e["ok"])
for name, results in sorted(names.items()):
    print(f"  {sum(results)}/{len(results)}  {name}")
