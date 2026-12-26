# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The scenario: a generator run on the UI thread; each ``yield n`` waits n seconds without blocking Qt."""
from __future__ import annotations

import asyncio
import ctypes
import faulthandler
import json
import os
import random
import socket
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes
from datetime import UTC, datetime

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QDialog, QMessageBox
from settings import INDI, OBSERVATORY, PHD2, PIER as PIER_NAME, REPO

H = None          # the harness module
W = None          # the AppWindow
CLIENT = None
LOOP = None
PIER = None
RNG = random.Random(7)
KEEP: list = []


def emit(kind, **kw):
    H.emit(kind, **kw)


def step_result(name, ok, detail=""):
    H.COUNTS["steps_ok" if ok else "steps_fail"] += 1
    emit("step", name=name, ok=bool(ok), detail=str(detail)[:700])


def step(name, fn):
    """Run one synchronous UI action, recording how it went."""
    try:
        out = fn()
        step_result(name, out is not False, "" if out in (None, True, False) else out)
        return out
    except Exception:
        step_result(name, False, traceback.format_exc()[-700:])
        return None


def wait_until(pred, timeout, what, every=0.5):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if pred():
                return True
        except Exception:
            emit("note", msg=f"wait {what}: {traceback.format_exc()[-300:]}")
        yield every
    emit("timeout", what=what, seconds=timeout)
    return False


# --- remote operations over the engine channel -------------------------------------------------------
def run_coro(coro, timeout=60):
    fut = asyncio.run_coroutine_threadsafe(coro, LOOP)
    ok = yield from wait_until(fut.done, timeout, "engine call", 0.2)
    if not ok:
        fut.cancel()
        return None
    return fut.result()


def op(op_name, /, quiet=False, timeout=90, **args):
    name = op_name
    try:
        out = yield from run_coro(CLIENT.invoke(name, PIER, args), timeout)
        if out and "take control" in str(out.get("reason", "")):
            yield from run_coro(CLIENT.take_lease(PIER, True))
            out = yield from run_coro(CLIENT.invoke(name, PIER, args), timeout)
        if out and out.get("confirm_token"):
            out = yield from run_coro(CLIENT.invoke(name, PIER, args, confirm_token=out["confirm_token"]), timeout)
    except Exception as exc:
        step_result(f"op {name}", False, repr(exc))
        return None
    status = str((out or {}).get("status", (out or {}).get("outcome", "")))
    good = status == "ok"
    if not quiet or not good:
        step_result(f"op {name}", good, json.dumps(out, default=str)[:600])
    return out


def state_values():
    snap = yield from run_coro(CLIENT.state(PIER), 30)
    return (snap or {}).get("values", {})


# --- UI helpers ---------------------------------------------------------------------------------------
def controller():
    from galileo.ui.session_runner import get_session_controller
    return get_session_controller(W)


def nav_click(item_id, column=None):
    for col in W._nav_columns:
        btn = col._buttons.get(item_id)
        if btn is not None and (column is None or col is column):
            btn.click()
            return True
    return False


def sidebar():
    return next(c for c in W._nav_columns if c.objectName() == "Sidebar")


def goto(section, sub=None):
    H.STATE["screen"] = f"{section}/{sub or ''}"
    if not nav_click(section, sidebar()):
        return False
    if sub:
        page = W._options_page if section == "options" else W._primary_pages[section]
        col = getattr(page, "_secondary_nav", None)
        if col is None or sub not in col._buttons:
            return False
        col._buttons[sub].click()
    return True


def page(section):
    return W._options_page if section == "options" else W._primary_pages[section]


def click(section, text, contains=False):
    """Click the first visible, enabled button with this caption on a section."""
    for b in page(section).findChildren(QAbstractButton):
        cap = b.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
        if (text in cap if contains else cap == text) and b.isVisible():
            if not b.isEnabled():
                return f"'{text}' is disabled"
            b.click()
            return True
    for top in QApplication.topLevelWidgets():          # floating panels such as Mount Control
        for b in top.findChildren(QAbstractButton):
            if b.text().replace("&", "") == text and b.isVisible() and b.isEnabled():
                b.click()
                return True
    return f"'{text}' not found"


def press(section, text, **kw):
    def do():
        out = click(section, text, **kw)
        if out is not True:
            emit("note", msg=f"{section}: {out}")
            return False
        return True
    return step(f"click {section} '{text}'", do)


def close_modals():
    """Nobody is at the keyboard: close any dialog that has been up for a few seconds."""
    w = QApplication.activeModalWidget() or QApplication.activePopupWidget()
    if w is None:
        KEEP.clear()
        return
    if not KEEP or KEEP[0][0] is not w:
        KEEP[:] = [(w, time.time())]
        return
    if time.time() - KEEP[0][1] < 2.5:
        return
    text = w.windowTitle()
    if isinstance(w, QMessageBox):
        text += " | " + w.text()[:300]
    accept = H.STATE["accept_dialogs"]
    H.COUNTS["dialogs"] += 1
    emit("dialog", cls=type(w).__name__, text=text, accepted=accept, screen=H.STATE["screen"])
    try:
        if accept and isinstance(w, QMessageBox):
            for role in (QMessageBox.ButtonRole.YesRole, QMessageBox.ButtonRole.AcceptRole):
                for b in w.buttons():
                    if w.buttonRole(b) == role:
                        b.click()
                        return
        if isinstance(w, QDialog):
            w.reject()
        else:
            w.close()
    finally:
        KEEP.clear()


# --- monitoring ---------------------------------------------------------------------------------------
class PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), ("peak_ws", ctypes.c_size_t), ("ws", ctypes.c_size_t),
                ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                ("pagefile", ctypes.c_size_t), ("peak_pagefile", ctypes.c_size_t), ("private", ctypes.c_size_t)]


def resources():
    k, u, p = ctypes.windll.kernel32, ctypes.windll.user32, ctypes.windll.psapi
    k.GetCurrentProcess.restype = wintypes.HANDLE
    h = k.GetCurrentProcess()
    pmc = PMC()
    pmc.cb = ctypes.sizeof(pmc)
    p.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    p.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
    n = wintypes.DWORD()
    k.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    k.GetProcessHandleCount(h, ctypes.byref(n))
    u.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    return {"private_mb": round(pmc.private / 1e6, 1), "rss_mb": round(pmc.ws / 1e6, 1), "handles": n.value,
            "gdi": u.GetGuiResources(h, 0), "user": u.GetGuiResources(h, 1), "py_threads": threading.active_count()}


def monitor():
    now = time.time()
    purged = 0
    for f in [*H.TMP.rglob("*"), *H.PROC.rglob("*")]:
        try:
            if f.is_file() and f.suffix.lower() in H.IMAGE_SUFFIXES and now - f.stat().st_mtime > 600:
                f.unlink()
                purged += 1
        except OSError:
            pass
    tmp = [f for f in H.TMP.rglob("*") if f.is_file()]
    r = resources()
    r.update(cpu_s=round(time.process_time(), 1), max_stall_s=round(H.STATE["max_stall"], 2), tmp_files=len(tmp),
             tmp_mb=round(sum(f.stat().st_size for f in tmp if f.exists()) / 1e6, 1), tmp_purged=purged,
             screen=H.STATE["screen"], **H.COUNTS)
    H.STATE["max_stall"] = 0.0
    emit("resources", **r)
    (H.OUT / "status.json").write_text(json.dumps({"elapsed_min": round((now - H.T0) / 60, 1),
                                                   "phase": H.STATE["phase"], **r}, indent=1))


def beat():
    now = time.time()
    gap = now - H.STATE["beat"] - 0.1
    H.STATE["beat"] = now
    H.STATE["max_stall"] = max(H.STATE["max_stall"], gap)
    if gap > 2.0:
        emit("stall", seconds=round(gap, 2), screen=H.STATE["screen"])


def hang_watch():
    dumped = False
    while True:
        time.sleep(5)
        gap = time.time() - H.STATE["beat"]
        if gap > 60 and not dumped:
            emit("hang", seconds=round(gap), screen=H.STATE["screen"])
            faulthandler.dump_traceback(H.STALL_FILE, all_threads=True)
            H.STALL_FILE.flush()
            dumped = True
        elif gap < 5:
            dumped = False


# --- weather simulator --------------------------------------------------------------------------------
def set_wind(value):
    s = socket.create_connection(INDI, 5)
    s.sendall(b'<getProperties version="1.7" device="Weather Simulator"/>\n')
    time.sleep(0.3)
    s.sendall(('<newNumberVector device="Weather Simulator" name="WEATHER_CONTROL">'
               f'<oneNumber name="Wind">{value}</oneNumber></newNumberVector>\n'
               '<newSwitchVector device="Weather Simulator" name="WEATHER_REFRESH">'
               '<oneSwitch name="REFRESH">On</oneSwitch></newSwitchVector>\n').encode())
    time.sleep(0.5)
    s.close()


# --- targets -----------------------------------------------------------------------------------------
CATALOG = [("M 31", 10.68, 41.27), ("M 33", 23.46, 30.66), ("M 34", 40.53, 42.78), ("M 37", 88.07, 32.55),
           ("M 35", 92.27, 24.33), ("M 44", 130.05, 19.67), ("M 81", 148.89, 69.07), ("M 82", 148.97, 69.68),
           ("M 101", 210.80, 54.35), ("M 51", 202.47, 47.20), ("M 13", 250.42, 36.46), ("M 92", 259.28, 43.14),
           ("M 52", 351.20, 61.59), ("NGC 281", 13.19, 56.62), ("NGC 6946", 308.72, 60.15), ("IC 342", 56.70, 68.10),
           ("NGC 891", 35.64, 42.35), ("M 3", 205.55, 28.38), ("M 97", 168.70, 55.02), ("M 106", 184.74, 47.30)]


def high_targets(n=4, min_alt=45.0):
    import astropy.units as u
    from astropy.coordinates import AltAz, EarthLocation, SkyCoord
    from astropy.time import Time
    site = W._current_observatory
    loc = EarthLocation(lat=site.latitude * u.deg, lon=site.longitude * u.deg)
    frame = AltAz(obstime=Time.now() + 20 * u.min, location=loc)
    up = [t for t in CATALOG if SkyCoord(t[1] * u.deg, t[2] * u.deg).transform_to(frame).alt.deg > min_alt]
    RNG.shuffle(up)
    return (up or CATALOG)[:n]


def phd_stop():
    with socket.create_connection(PHD2, 5) as s:
        s.sendall((json.dumps({"method": "stop_capture", "id": 1}) + "\r\n").encode())
        time.sleep(0.5)


def phd_state():
    try:
        with socket.create_connection(PHD2, 5) as s:
            s.settimeout(5)
            f = s.makefile("rwb")
            f.write((json.dumps({"method": "get_app_state", "id": 1}) + "\r\n").encode())
            f.flush()
            while True:
                d = json.loads(f.readline())
                if d.get("id") == 1:
                    return d.get("result")
    except Exception as exc:
        return repr(exc)


# --- sessions -----------------------------------------------------------------------------------------
def sessions_page():
    goto("planning", "sessions")
    nav = W._primary_pages["planning"]
    from galileo.ui.sessions import SessionsPageWidget
    found = nav.findChildren(SessionsPageWidget)
    return found[0] if found else None


def make_region(name, blocks):
    from galileo.ui.sessions import SessionRegion
    pg = sessions_page()
    region = SessionRegion(name=name)
    region.blocks = blocks
    region._normalize_indents()
    screen = pg.sessions_screen
    screen.add_session(region, pier_name=W._current_pier.name)
    region._scheduler = pg._scheduler_for(region._pier_name)
    pg._current_region = region
    pg._rebuild_regions()
    return pg, region


def history_result(name):
    try:
        from galileo.history import get_history
        return getattr(get_history(), "last_outcome", None)
    except Exception:
        return None


def run_session(name, blocks, minutes, interfere=None, safety=False):
    """Run a session from the Sessions screen, moving around the app while it goes."""
    H.STATE["phase"] = f"session {name}"
    H.COUNTS["sessions"] += 1
    frames0 = H.COUNTS["frames_discarded"]
    yield from op("mount.unpark", quiet=True)
    yield 8
    pg, region = make_region(name, blocks)
    ctl = controller()
    result = {}
    if not result:
        def watch(key, pierkey=None):
            pass
    out = step(f"run session {name}", lambda: str(ctl.start_region(region)))
    if out is None or not ctl.is_running(region):
        step_result(f"session {name}", False, f"did not start: {out}")
        return
    run = ctl.run_for(region)
    t0, last_tour, did, last_msg = time.time(), time.time(), set(), ""
    asked = None
    while ctl.is_running(region):
        el = time.time() - t0
        prog = run.progress
        msg = str(getattr(prog, "message", "") or "")
        if msg and msg != last_msg and not msg.startswith("Cooling"):
            emit("progress", session=name, msg=msg[:200], block=getattr(prog, "block_index", None),
                 frames=getattr(prog, "frames_captured", None))
            last_msg = msg
        if interfere:
            interfere(el, did, ctl, region)
        if safety and el > 120 and "wind" not in did:
            did.add("wind")
            step("raise simulated wind to 50", lambda: set_wind(50))
        if asked is None and did & {"userstop", "wind"}:
            asked = time.time()
            last_tour = time.time()                  # no screen tour while timing the stop
        if time.time() - last_tour > 150:
            last_tour = time.time()
            yield from tour_some()
            yield from readonly_ops()
        if el > minutes * 60 and "stop" not in did:
            did.add("stop")
            emit("timeout", what=f"session {name} still running", seconds=el)
            step("stop overrunning session", lambda: ctl.stop(region))
        if el > (minutes + 6) * 60:
            step_result(f"session {name}", False, "still running 6 minutes after Stop")
            faulthandler.dump_traceback(H.STALL_FILE, all_threads=True)
            return
        yield 0.5 if asked else 3
    if asked:
        emit("stop_time", name=name, cause="weather" if "wind" in did else "stop", seconds=round(time.time() - asked, 1))
    res = run.result
    errors = list(getattr(res, "errors", []) or [])
    state = str(getattr(res, "state", ""))
    ok = state == "completed" and not errors
    if (safety and "wind" in did) or "userstop" in did:
        ok = state == "stopped"
    emit("session", name=name, state=state, errors=errors[-6:], minutes=round((time.time() - t0) / 60, 1),
         frames=getattr(res, "frames_captured", None), discarded=H.COUNTS["frames_discarded"] - frames0)
    step_result(f"session {name}", ok, f"{state} {errors[-3:]}")
    if safety:
        yield 20
        yield from readonly_ops()
        yield from op("mount.status")
        yield from op("dome.status")
        step("lower simulated wind", lambda: set_wind(0))
        step("dashboard after safety stop", lambda: goto("dashboard"))
        host = W._safety_host
        emit("note", msg=f"safety: blocker={host.supervisor.acknowledge_blocker()!r} state={host.supervisor.state}")
        step("session refused while unacknowledged", lambda: bool(controller().start_region(make_region("Refused", [S_PARK()])[1])[0]))
        end = time.time() + 600
        while host.supervisor.acknowledge_blocker() and time.time() < end:
            yield from tour_some()
            yield 30
        yield from op("safety.events")
        yield from op("safety.acknowledge")
        cleared = str(host.supervisor.state).lower().endswith("ready")
        step_result("remote acknowledge cleared the stop", cleared, str(host.supervisor.state))
        if not cleared:
            step("acknowledge safety stop", lambda: (host.acknowledge(), not host.supervisor.acknowledge_blocker() or str(host.supervisor.state))[1])
        emit("note", msg=f"safety after ack: state={host.supervisor.state} safe={host.is_safe()}")
    if name.startswith("Short"):
        state = phd_state()
        step_result("PHD2 idle after unguided session with meridian flip", state == "Stopped", state)
    try:
        if region in pg.sessions_screen.visible_sessions:
            region.delete()
            pg._rebuild_regions()
    except Exception:
        emit("note", msg=traceback.format_exc()[-500:])


def S_PARK():
    from galileo.ui.session_blocks import ParkMountBlock
    return ParkMountBlock()


def control_interference(el, did, ctl, region):
    for t, name, fn in ((90, "pause", ctl.pause), (115, "resume", ctl.resume)):
        if el > t and name not in did:
            did.add(name)
            step(f"session {name}", lambda fn=fn: fn(region))
    if el > 180 and "skip" not in did:
        did.add("skip")
        run = ctl.run_for(region)
        if run:
            step("session skip", lambda: str(run.executor.skip()))


def stop_midway(el, did, ctl, region):
    if el > 150 and "userstop" not in did:
        did.add("userstop")
        step("stop session midway", lambda: ctl.stop(region))


def session_lrgb(S, n):
    name, ra, dec = high_targets(1)[0]
    blocks = [S.UnparkMountBlock(), S.CoolCameraBlock(setpoint_c=-10), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec),
              S.GuideStartBlock(calibrate=(n % 4 == 1)), S.AutofocusBlock(filter="Luminance"),
              S.ForFilterBlock(filters=["Luminance", "Red", "Green", "Blue"]),
              S.ImageBlock(exposure=15, count=5, indent=1), S.DitherBlock(indent=1),
              S.ImageBlock(exposure=15, count=5, indent=1), S.DitherBlock(indent=1),
              S.StackBlock(), S.NotificationBlock(message=f"soak: LRGB {name} done"),
              S.GuideStopBlock(), S.ParkMountBlock()]
    yield from run_session(f"LRGB {name} #{n}", blocks, 30, interfere=control_interference if n % 2 else None)


def session_short(S, n):
    name, ra, dec = high_targets(1)[0]
    blocks = [S.UnparkMountBlock(), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec),
              S.FilterChangeBlock(filter="Luminance"), S.ImageBlock(exposure=2, count=150),
              S.ImageBlock(exposure=2, count=30, binning=2), S.MeridianFlipBlock(), S.ImageBlock(exposure=2, count=20),
              S.ParkMountBlock()]
    emit("note", msg=f"PHD2 before the unguided session: {phd_state()}")
    phd_stop()
    yield 8
    step_result("PHD2 idle before unguided session", phd_state() == "Stopped", phd_state())
    yield from run_session(f"Short {name} #{n}", blocks, 25)


def session_narrow(S, n):
    name, ra, dec = high_targets(1)[0]
    blocks = [S.UnparkMountBlock(), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec), S.GuideStartBlock(),
              S.ForFilterBlock(filters=["H_Alpha", "OIII", "SII"]), S.ImageBlock(exposure=60, count=4, indent=1),
              S.DitherBlock(indent=1), S.ImageBlock(exposure=60, count=3, indent=1),
              S.GuideStopBlock(), S.ParkMountBlock()]
    yield from run_session(f"Narrowband {name} #{n}", blocks, 35)


def session_roof(S, n):
    objs = [{"name": a, "ra_deg": b, "dec_deg": c} for a, b, c in high_targets(3)]
    blocks = [S.DomeOpenBlock(), S.UnparkMountBlock(), S.DomeSyncBlock(), S.ForObjectBlock(objects=objs),
              S.TargetBlock(indent=1), S.ImageBlock(exposure=5, count=10, indent=1),
              S.ParkMountBlock(), S.DomeCloseBlock(),
              S.DarkCaptureBlock(exposures=[1.0, 5.0], close_cover=False),
              S.FlatCaptureBlock(method="Flat Panel", count=5, filter="Luminance"), S.WarmCameraBlock()]
    yield from run_session(f"Roof-darks-flats #{n}", blocks, 30)


def session_solve(S, n):
    name, ra, dec = high_targets(1)[0]
    blocks = [S.UnparkMountBlock(), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec), S.PlateSolveBlock(),
              S.ImageBlock(exposure=5, count=5), S.ParkMountBlock()]
    yield from run_session(f"Solve {name} #{n}", blocks, 12)


def session_stop(S, n):
    name, ra, dec = high_targets(1)[0]
    blocks = [S.UnparkMountBlock(), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec), S.GuideStartBlock(),
              S.ImageBlock(exposure=20, count=60), S.GuideStopBlock(), S.ParkMountBlock()]
    yield from run_session(f"Stopped {name} #{n}", blocks, 10, interfere=stop_midway)


def session_safety(S, n):
    name, ra, dec = high_targets(1)[0]
    blocks = [S.DomeOpenBlock(), S.UnparkMountBlock(), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec),
              S.ImageBlock(exposure=10, count=60), S.ParkMountBlock(), S.DomeCloseBlock()]
    yield from run_session(f"Weather abort {name} #{n}", blocks, 12, safety=True)


def session_scheduled(S, n):
    """Schedule a session, let the Scheduler start it, and save it as a template on the way."""
    H.STATE["phase"] = "scheduled session"
    name, ra, dec = high_targets(1)[0]
    pg, region = make_region(f"Scheduled {name} #{n}", [
        S.UnparkMountBlock(), S.TargetBlock(name=name, ra_deg=ra, dec_deg=dec),
        S.ImageBlock(exposure=5, count=20), S.ParkMountBlock()])
    step("save session", lambda: region.save())
    step("save as template", lambda: region.save_as_template("Soak template"))
    step("add session from template", lambda: pg.sessions_screen.add_session_from_template("Soak template").delete())
    step("schedule session", lambda: region.schedule())

    def due():
        region._job.scheduled_start_utc = datetime.now(UTC).isoformat()
        region._scheduler.save()

    step("set start time to now", due)
    pg._rebuild_regions()
    step("schedule screen", lambda: goto("planning", "schedule"))
    for text in ("Zoom In", "Zoom Out", "More Days", "Fewer Days", "Day ▶", "◀ Day", "Today"):
        press("planning", text)
        yield 1
    ctl = controller()
    ctl.start_ticking()
    ok = yield from wait_until(lambda: ctl.is_running() or region._job is None or region._job.run_state not in (None, "", "pending", "queued", "scheduled"),
                               90, "scheduler to start the job")
    emit("note", msg=f"job state after start: {getattr(region._job, 'run_state', None)}")
    step_result("scheduler started the job", ok)
    if ok:
        yield from wait_until(lambda: not ctl.is_running(), 600, "scheduled session to finish", 3)
        step_result("scheduled session finished", not ctl.is_running())
    yield from op("scheduler.jobs")
    yield from op("session.saved")


# --- screens ------------------------------------------------------------------------------------------
def all_screens():
    out = []
    for sid, col_page in [*W._primary_pages.items(), ("options", W._options_page)]:
        col = getattr(col_page, "_secondary_nav", None)
        if col is None:
            out.append((sid, None))
        else:
            out.extend((sid, sub) for sub, b in col._buttons.items() if not b.isHidden())
    return out


def tour(screens, dwell=1.5):
    for sid, sub in screens:
        step(f"screen {sid}/{sub or ''}", lambda: goto(sid, sub))
        yield dwell


def tour_some():
    yield from tour(RNG.sample(all_screens(), 6), 1.0)


def chrome():
    H.STATE["phase"] = "window chrome"
    for _ in range(3):
        step("cycle theme", W._toggle_theme)
        yield 2
    step("log viewer", W._show_log_viewer)
    yield 3
    dlg = getattr(W, "_log_viewer", None)
    if dlg:
        step("log viewer close", dlg.close)
    step("about box", W._show_about)
    yield 1
    step("F1 help", lambda: (goto("imaging"), W._help.help_for_screen())[0])
    yield 3
    for w in QApplication.topLevelWidgets():
        if w.isVisible() and w is not W._window and isinstance(w, QDialog):
            w.close()
    main = W._window
    step("minimise", main.showMinimized)
    yield 2
    step("restore", main.showNormal)
    yield 1
    for size in ((1100, 750), (1600, 950)):
        step(f"resize {size}", lambda: main.resize(*size))
        yield 2
    step("maximise", main.showMaximized)
    yield 2


def planning():
    H.STATE["phase"] = "planning and atlas"
    from PySide6.QtWidgets import QLineEdit
    step("star atlas", lambda: goto("star_atlas"))
    yield 3
    for text in ("+", "+", "+", "Live (follow the clock)", "Live (follow the clock)", "Hide Controls"):
        press("star_atlas", text)
        yield 1.5
    step("targets", lambda: goto("planning", "targets"))
    yield 2
    step("search screen", lambda: goto("planning", "search"))

    def search():
        for e in page("planning").findChildren(QLineEdit):
            if e.isVisible() and e.isEnabled() and not e.isReadOnly():
                e.setText(RNG.choice(["M 31", "NGC 7000", "Vega", "M 13", "Jupiter", "SS Cyg"]))
                QTest.keyClick(e, Qt.Key.Key_Return)
                return e.text()
        return False

    step("search for an object", search)
    yield 4
    press("planning", "Search")
    yield 4
    step("what's up", lambda: goto("planning", "whats_up"))
    yield 2
    press("planning", "Rank Tonight")
    yield 15
    step("history", lambda: goto("planning", "history"))
    press("planning", "Refresh")
    yield 3
    yield from op("history.sessions")
    step("science / VSTarget", lambda: goto("science"))
    yield 4


def imaging_ui():
    H.STATE["phase"] = "imaging screen"
    step("imaging screen", lambda: goto("imaging"))
    yield 2
    press("imaging", "Mount Control")
    yield 1
    press("imaging", "Track On")
    before = H.COUNTS["frames_discarded"]
    press("imaging", "Capture")
    ok = yield from wait_until(lambda: H.COUNTS["frames_discarded"] > before, 90, "manual capture")
    step_result("manual capture delivered a frame", ok)
    yield 3
    for text in ("Histogram", "Crosshair", "Debayer", "Debayer", "Crosshair"):
        press("imaging", text)
        yield 2
    press("imaging", "Live Stack")
    before = H.COUNTS["frames_discarded"]
    press("imaging", "Loop")
    yield 30
    press("imaging", "Stop")
    step_result("loop capture delivered frames", H.COUNTS["frames_discarded"] > before + 1,
                H.COUNTS["frames_discarded"] - before)
    yield 5
    press("imaging", "Live Stack")
    press("imaging", "Annotate")
    yield 40
    press("imaging", "Annotate")
    press("imaging", "Photometry")
    yield 25
    press("imaging", "Photometry")
    press("imaging", "Home")
    yield 10
    press("imaging", "Park")
    H.STATE["accept_dialogs"] = True
    yield 8
    H.STATE["accept_dialogs"] = False


def focus_guide_ui():
    H.STATE["phase"] = "focus and guiding screens"
    yield from op("mount.unpark")
    yield from op("mount.track", enabled=True)
    step("focus screen", lambda: goto("focus"))
    yield 2
    press("focus", "Capture")
    yield 10
    before = H.COUNTS["frames_discarded"]
    press("focus", "Auto Focus")
    yield 120
    yield from wait_until(lambda: click_state("focus", "Auto Focus"), 240, "autofocus to finish", 3)
    emit("note", msg=f"focus screen autofocus done, frames {H.COUNTS['frames_discarded'] - before}")
    step("guiding screen", lambda: goto("guiding"))
    yield 3
    press("guiding", "Loop")
    yield 15
    press("guiding", "Auto Star")
    yield 10
    press("guiding", "Guide")
    yield 90
    press("guiding", "Dither")
    yield 30
    for text in ("+", "−", "Star", "Full frame"):
        press("guiding", text)
        yield 3
    yield from op("guiding.status")
    press("guiding", "Stop")
    yield 8


def click_state(section, text):
    for b in page(section).findChildren(QAbstractButton):
        if b.text() == text:
            return b.isEnabled()
    return True


def solve_ui():
    H.STATE["phase"] = "solve screen"
    step("solve screen", lambda: goto("solve"))
    yield 2
    caps = [b.text() for b in page("solve").findChildren(QAbstractButton) if b.isVisible() and b.text()]
    emit("note", msg=f"solve buttons: {caps}")
    for text in caps:
        if "Solve" in text and "Stop" not in text:
            press("solve", text.replace("&&", "&"))
            yield 75
            break
    for text in caps:
        if text in ("Stop", "Abort", "Cancel"):
            press("solve", text.replace("&&", "&"))


# --- remote control ------------------------------------------------------------------------------------
def readonly_ops():
    for name in ("mount.status", "camera.status", "imaging.status", "session.status",
                 "polar.status", "guiding.status", "pier.list"):
        yield from op(name, quiet=True)
    yield from state_values()


def remote_manual():
    H.STATE["phase"] = "remote control"
    yield from run_coro(CLIENT.acquire_lease(PIER))
    lease = None
    emit("note", msg=f"lease: {lease}")
    lease = yield from run_coro(CLIENT.take_lease(PIER, True))
    emit("note", msg=f"lease take: {lease}")
    cat = yield from run_coro(CLIENT.catalogue(PIER))
    emit("note", msg=f"catalogue: {json.dumps(cat)[:1500]}")
    yield from readonly_ops()
    yield from op("mount.unpark")
    yield 3
    yield from op("mount.track", enabled=True)
    _, ra, dec = high_targets(1)[0]
    yield from op("mount.slew", ra_deg=ra, dec_deg=dec)
    yield 25
    yield from op("mount.sync", ra_deg=ra, dec_deg=dec)
    yield from op("mount.slew", ra_deg=(ra + 30) % 360, dec_deg=40.0)
    yield 3
    yield from op("mount.abort_slew")
    yield from op("mount.track", enabled=True)
    for direction in ("north", "east"):
        out = yield from op("mount.hold_start", direction=direction)
        value = (out or {}).get("value")
        hold = value.get("hold_id") if isinstance(value, dict) else value
        if hold:
            for _ in range(5):
                yield 0.4
                yield from op("mount.hold_beat", hold_id=hold, quiet=True)
            yield from op("mount.hold_stop", hold_id=hold)
    yield from op("filter.names")
    for f in ("Red", "Green", "Blue", "H_Alpha", "Luminance"):
        yield from op("filter.select", name=f)
        yield 2
    yield from op("focus.status")
    yield from op("focus.move_by", steps=500)
    yield 4
    yield from op("focus.move_by", steps=-500)
    yield 4
    yield from op("focus.move_to", position=50000)
    yield 1
    yield from op("focus.halt")
    for angle in (45.0, 180.0, 0.0):
        yield from op("rotator.move", angle=angle)
        yield 6
        yield from op("rotator.status")
    yield from op("dome.status")
    yield from op("dome.open")
    yield 30
    yield from op("dome.status")
    yield from op("flatpanel.light", on=True)
    yield from op("flatpanel.brightness", level=120)
    yield from op("flatpanel.status")
    yield from op("flatpanel.light", on=False)
    yield from op("camera.set_temperature", celsius=-12.0)
    yield from op("imaging.controls")
    yield from op("weather.readings")
    before = H.COUNTS["frames_discarded"]
    yield from op("imaging.capture", seconds=4.0, count=8, live_stack=True, filter="Luminance")
    for _ in range(14):
        yield 4
        yield from op("imaging.status", quiet=True)
    step_result("remote live-stack capture delivered frames", H.COUNTS["frames_discarded"] > before,
                H.COUNTS["frames_discarded"] - before)
    yield from op("imaging.capture", seconds=30.0, count=10)
    yield 12
    yield from op("imaging.stop")
    yield 8
    yield from op("guiding.connect")
    yield from op("guiding.loop")
    yield 8
    yield from op("guiding.find_star")
    yield 5
    yield from op("guiding.start")
    yield 60
    yield from op("guiding.dither")
    yield 30
    yield from op("guiding.stop")
    yield 5
    yield from op("dome.close")
    yield 40
    yield from op("dome.status")
    yield from op("mount.park")
    yield 30
    yield from op("mount.status")


def polar():
    H.STATE["phase"] = "polar alignment"
    step("imaging for polar", lambda: goto("imaging"))
    yield from op("mount.unpark")
    yield from op("mount.track", enabled=True)
    yield from op("polar.start", exposure_s=3.0, settle_s=2.0, step_deg=20.0, slew_from_zenith=True)
    for _ in range(16):
        yield 15
        yield from op("polar.status", quiet=True)
    yield from op("polar.status")
    yield from op("polar.stop")
    yield 10


def emergency():
    H.STATE["phase"] = "emergency stop"
    yield from op("mount.unpark")
    yield from op("dome.open")
    yield 20
    yield from op("imaging.capture", seconds=30.0, count=3)
    _, ra, dec = high_targets(1)[0]
    yield from op("mount.slew", ra_deg=ra, dec_deg=dec)
    yield 4
    yield from op("system.stop_everything")
    yield 15
    yield from op("mount.status")
    yield from op("mount.emergency_park")
    yield 40
    yield from op("dome.emergency_close")
    yield 40
    yield from op("dome.status")
    yield from op("mount.status")


def reconnect():
    H.STATE["phase"] = "disconnect and reconnect"
    step("top bar disconnect", lambda: W._pier_connect_btn.click() if W._pier_is_connected() else None)
    yield 8
    step("pier reports disconnected", lambda: not W._pier_is_connected())
    for sid, sub in all_screens():
        if sid == "equipment":
            step(f"screen {sid}/{sub} disconnected", lambda: goto(sid, sub))
            yield 1
    step("top bar connect", lambda: W._pier_connect_btn.click() if not W._pier_is_connected() else None)
    yield 15
    step("pier reports connected", W._pier_is_connected)


def library():
    """Ingest and process generated (not captured) FITS files, then work the Library screens."""
    H.STATE["phase"] = "library"
    result = {}

    def work():
        try:
            import numpy as np
            from astropy.io import fits
            from galileo.library.registrar import LibraryRegistrar
            reg = LibraryRegistrar()
            n = work.cycle
            added = 0
            stamp = int(time.time())
            for kind, filt, count, exp in (("Light", "Luminance", 30, 60), ("Light", "Red", 20, 60), ("Dark", "", 10, 60),
                                           ("Bias", "", 10, 0.001), ("Flat", "Luminance", 10, 2), ("Flat", "Red", 10, 2)):
                for i in range(count):
                    h = fits.Header()
                    h["IMAGETYP"], h["EXPTIME"], h["FILTER"] = kind, exp, filt
                    h["OBJECT"] = f"Synthetic {n % 4}" if kind == "Light" else kind
                    h["DATE-OBS"] = datetime.now(UTC).isoformat(timespec="milliseconds")[:23]
                    h["TELESCOP"], h["INSTRUME"] = "Synth", "SynthCam"
                    h["XBINNING"], h["YBINNING"], h["CCD-TEMP"], h["GAIN"], h["OFFSET"] = 1, 1, -10.0, 110, 32
                    level = {"Light": 1200, "Dark": 300, "Bias": 250, "Flat": 9000}[kind]
                    data = np.random.default_rng(stamp + i + added).poisson(level, (128, 128)).astype(np.uint16)
                    p = H.RUN / "synth" / f"{kind}_{filt}_{stamp}_{i:03d}.fits"
                    fits.PrimaryHDU(data, h).writeto(p)
                    if reg.register_capture(p):
                        added += 1
            result["added"] = added
            result["sessions"] = reg.create_new_sessions()
        except Exception:
            result["error"] = traceback.format_exc()[-900:]

    work.cycle = library.cycle = getattr(library, "cycle", 0) + 1
    t = threading.Thread(target=work, daemon=True)
    t.start()
    yield from wait_until(lambda: not t.is_alive(), 600, "library ingest", 1)
    step_result("library ingest and sessions", "error" not in result and result.get("added", 0) > 0, result)

    proc = subprocess.Popen([sys.executable, "-m",
                             "galileo.commands.auto_calibration"], cwd=REPO,
                            stdout=open(H.OUT / "auto_calibration.log", "a"), stderr=subprocess.STDOUT,
                            creationflags=0x08000000)
    ok = yield from wait_until(lambda: proc.poll() is not None, 600, "auto calibration", 2)
    if not ok:
        proc.kill()
    step_result("auto calibration command", proc.returncode == 0, f"exit {proc.returncode}")

    screens = [s for s in all_screens() if s[0] == "library"]
    for sid, sub in screens:
        step(f"library {sub}", lambda: goto(sid, sub))
        yield 3
        caps = [b.text() for b in page("library").findChildren(QAbstractButton) if b.isVisible() and b.isEnabled() and b.text()]
        emit("note", msg=f"library/{sub} buttons: {caps}")
        for text in caps:
            if text.replace("&", "") in ("Refresh", "Expand All", "Collapse All", "Find Duplicates", "Analyze",
                                         "Scan", "Reload", "Clear Filters"):
                press("library", text)
                yield 6


# --- the run -------------------------------------------------------------------------------------------
def scenario():
    global CLIENT, PIER
    from galileo import __version__
    from galileo.engine.client import EngineClient, find_engine
    from galileo.ui import session_blocks as S

    H.STATE["phase"] = "connect"
    yield 20
    step("window shows the simulator observatory and Pier",
         lambda: (W._current_observatory.name, W._current_pier.name) == (OBSERVATORY, PIER_NAME))
    if not W._pier_is_connected():
        step("top bar connect", W._pier_connect_btn.click)
    yield 20
    step("pier connected", W._pier_is_connected)
    step("guiding connected", lambda: W._device_pages["guider"]["connected"]())
    emit("note", msg=f"device pages: {sorted(W._device_pages)}")
    emit("note", msg=f"screens: {all_screens()}")

    ok = yield from wait_until(lambda: bool(find_engine()), 60, "engine channel")
    step_result("engine channel published", ok)
    info = find_engine()
    CLIENT = EngineClient(info["address"], info["token"], __version__)
    hello = yield from run_coro(CLIENT.attach())
    emit("note", msg=f"engine hello: {hello}")
    asyncio.run_coroutine_threadsafe(CLIENT.start_events(), LOOP)
    piers = yield from run_coro(CLIENT.piers())
    emit("note", msg=f"piers: {piers}")
    PIER = str(piers[0].get("id") or piers[0].get("pier") or piers[0].get("name"))

    deadline = H.T0 + H.HOURS * 3600
    pilot = [s for s in os.environ.get("SOAK_ONLY", "").split(",") if s]
    step("lower wind", lambda: set_wind(0))
    blocks = {
        "tour": lambda n: tour(all_screens(), 1.5), "chrome": lambda n: chrome(), "planning": lambda n: planning(),
        "imaging": lambda n: imaging_ui(), "focusguide": lambda n: focus_guide_ui(), "solveui": lambda n: solve_ui(),
        "remote": lambda n: remote_manual(), "polar": lambda n: polar(), "library": lambda n: library(),
        "emergency": lambda n: emergency(), "reconnect": lambda n: reconnect(),
        "lrgb": lambda n: session_lrgb(S, n), "short": lambda n: session_short(S, n),
        "narrow": lambda n: session_narrow(S, n), "roof": lambda n: session_roof(S, n),
        "solve": lambda n: session_solve(S, n), "stop": lambda n: session_stop(S, n),
        "safety": lambda n: session_safety(S, n), "scheduled": lambda n: session_scheduled(S, n),
    }
    order = ["tour", "remote", "lrgb", "imaging", "short", "planning", "focusguide", "roof", "chrome", "library",
             "scheduled", "narrow", "solveui", "solve", "polar", "safety", "reconnect", "stop", "emergency"]
    n = 0
    while time.time() < deadline:
        n += 1
        emit("cycle", n=n)
        for key in (pilot or order):
            if time.time() > deadline:
                break
            emit("block_start", name=key)
            try:
                yield from blocks[key](n)
            except Exception:
                step_result(f"block {key}", False, traceback.format_exc()[-1500:])
            H.STATE["accept_dialogs"] = False
            yield 3
        if pilot:
            break

    H.STATE["phase"] = "shutdown"
    ctl = controller()
    for run in list(ctl._runs.values()):
        run.executor.stop()
    yield from wait_until(lambda: not ctl.is_running(), 300, "sessions to stop", 2)
    step("lower wind", lambda: set_wind(0))
    yield from op("imaging.stop", quiet=True)
    yield from op("guiding.stop")
    yield from op("mount.park")
    yield 30
    yield from op("dome.close")
    yield 40
    yield from op("mount.status")
    yield from op("dome.status")
    yield from run_coro(CLIENT.close())
    step("top bar disconnect", lambda: W._pier_connect_btn.click() if W._pier_is_connected() else None)
    yield 8
    monitor()
    emit("finished", counts=H.COUNTS)
    W._quit_dialog_shown = True
    W._window.close()
    QApplication.instance().quit()


def start(harness, window):
    global H, W, LOOP
    H, W = harness, window
    LOOP = asyncio.SelectorEventLoop()
    threading.Thread(target=LOOP.run_forever, daemon=True, name="soak-client").start()
    threading.Thread(target=hang_watch, daemon=True, name="soak-hangwatch").start()
    gen = scenario()

    def advance():
        try:
            delay = next(gen)
        except StopIteration:
            return
        except Exception:
            emit("driver_crash", tb=traceback.format_exc())
            QApplication.instance().quit()
            return
        QTimer.singleShot(int(delay * 1000), advance)

    def begin():
        app = QApplication.instance()
        H.STATE["beat"] = time.time()
        for interval, fn in ((100, beat), (1000, close_modals), (60000, monitor)):
            t = QTimer(app)
            t.timeout.connect(fn)
            t.start(interval)
            KEEP_TIMERS.append(t)
        monitor()
        advance()

    QTimer.singleShot(3000, begin)


KEEP_TIMERS: list = []
