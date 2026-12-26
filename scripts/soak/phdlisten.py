# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Passive PHD2 event log (sends no commands). Run beside the harness; ends itself after 8.5 hours."""
import json
import socket
import time

from settings import OUT, PHD2

SKIP = {"GuideStep", "LoopingExposures"}


def write(out, text):
    out.write(time.strftime("%H:%M:%S ") + text + "\n")
    out.flush()


OUT.mkdir(parents=True, exist_ok=True)
end = time.time() + 8.5 * 3600
with open(OUT / "phd2.log", "a", encoding="utf-8") as log:
    while time.time() < end:
        try:
            with socket.create_connection(PHD2, 10) as sock:
                sock.settimeout(60)
                for line in sock.makefile("rb"):
                    event = json.loads(line)
                    if event.get("Event") not in SKIP:
                        event.pop("Host", None)
                        write(log, json.dumps(event))
                    if time.time() > end:
                        break
        except Exception as exc:
            write(log, f"listener: {exc!r}")
            time.sleep(5)
