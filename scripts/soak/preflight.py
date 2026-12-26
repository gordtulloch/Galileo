# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Before a run: are the INDI simulators and PHD2 reachable? --stop-phd2 also stops PHD2 capturing."""
import json
import re
import socket
import sys
import time

from settings import INDI, PHD2


def phd2(method):
    with socket.create_connection(PHD2, 10) as sock:
        sock.settimeout(5)
        stream = sock.makefile("rwb")
        stream.write((json.dumps({"method": method, "id": 1}) + "\r\n").encode())
        stream.flush()
        while True:
            reply = json.loads(stream.readline())
            if reply.get("id") == 1:
                return reply.get("result", reply.get("error"))


def indi_devices():
    with socket.create_connection(INDI, 10) as sock:
        sock.sendall(b'<getProperties version="1.7"/>\n')
        sock.settimeout(2)
        data, end = b"", time.time() + 6
        while time.time() < end:
            try:
                chunk = sock.recv(65536)
            except TimeoutError:
                break
            if not chunk:
                break
            data += chunk
    return sorted(set(re.findall(r'device="([^"]+)"', data.decode("latin1"))))


print("INDI devices:", indi_devices())
if "--stop-phd2" in sys.argv:
    print("PHD2 stop:", phd2("stop_capture"))
    time.sleep(3)
for name in ("get_app_state", "get_calibrated", "get_exposure", "get_pixel_scale"):
    print("PHD2", name, phd2(name))
