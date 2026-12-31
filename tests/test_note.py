"""NOTE — event notices (TC-NOTE-010 … TC-NOTE-060)."""

from __future__ import annotations

import pytest

from galileo import notices
from galileo.bus import (
    DeviceConnectedEvent,
    DeviceDisconnectedEvent,
    EventBus,
    FocusCompleteEvent,
    FocusStartedEvent,
    SolveCompleteEvent,
    SolveStartedEvent,
)
from galileo.notices import NoticeEvent


@pytest.fixture
def bus():
    b = EventBus()
    seen: list[dict] = []
    b.subscribe(NoticeEvent, lambda e: seen.append(dict(e.payload)))
    b.seen = seen
    return b


@pytest.mark.requirement("TC-NOTE-020")
@pytest.mark.priority("MVP")
def test_tc_note_020_notice_text(monkeypatch):
    """NOTE-020: the text names what happened, with the values a person wants (duration, coordinates)."""
    got: list[tuple] = []
    monkeypatch.setattr(notices, "post_notice", lambda kind, title, message="", severity="info", **kw: got.append(
        (kind, title, message, severity)))
    notices.notice_for_command("Camera", "start_exposure", "ZWO", duration=30, frame_type="Light")
    notices.notice_for_command("Telescope", "slew_to_coordinates", "EQ6", ra=180.0, dec=-12.5)
    notices.notice_for_command("Telescope", "slewtocoordinatesasync", "M", RightAscension=3.0, Declination=40.0)
    notices.notice_for_command("Camera", "startexposure", "A", Duration=5, Light=False)
    notices.notice_for_command("Telescope", "move_axis", "EQ6", axis=0, deg_per_s=1.0)
    assert got[0] == ("exposure.started", "Exposure started", "30 s Light — Camera ZWO", "info")
    assert got[1][:2] == ("slew.started", "Slew started") and "RA 12h00.0m" in got[1][2] and "-12°30" in got[1][2]
    assert "RA 03h00.0m" in got[2][2], "an Alpaca body (hours) is shown the same way"
    assert "5 s Dark" in got[3][2]
    assert len(got) == 4, "continuous-motion commands are not announced"


@pytest.mark.requirement("TC-NOTE-020")
@pytest.mark.priority("MVP")
def test_tc_note_020_slew_end_is_posted_once(monkeypatch):
    """NOTE-020: 'Slew complete' is posted when a mount that was slewing stops, and only then."""
    got: list[str] = []
    monkeypatch.setattr(notices, "post_notice", lambda kind, *a, **k: got.append(kind))
    notices.note_slew_state("EQ6", False, False)
    notices.note_slew_state("EQ6", False, True)
    notices.note_slew_state("EQ6", True, True)
    notices.note_slew_state("EQ6", True, False)
    assert got == ["slew.ended"]


@pytest.mark.requirement("TC-NOTE-030")
@pytest.mark.priority("MVP")
def test_tc_note_030_bridge_turns_bus_events_into_notices(bus):
    """NOTE-030: device connect/disconnect, solve start/result and focus result published elsewhere become notices."""
    from types import SimpleNamespace

    notices.install_bridge(bus)
    try:
        bus.publish(DeviceConnectedEvent(source="camera", pier="p1", slot="primary"))
        bus.publish(DeviceDisconnectedEvent(source="mount", pier="p1", slot="primary"))
        bus.publish(SolveStartedEvent(source="platesolve", fits_path="/x/m31.fits"))
        bus.publish(SolveCompleteEvent(source="platesolve", fits_path="/x/m31.fits",
                                       result=SimpleNamespace(success=True, ra_deg=10.68, dec_deg=41.27)))
        bus.publish(SolveCompleteEvent(source="platesolve", fits_path="/x/m31.fits",
                                       result=SimpleNamespace(success=False, failure_reason="no stars")))
        bus.publish(FocusCompleteEvent(source="autofocus", result=SimpleNamespace(
            success=True, best_position=12345, sample_points=[(1, 2.0)] * 7)))
        bus.publish(FocusCompleteEvent(source="autofocus", result=SimpleNamespace(success=False, failure_reason="too few stars")))
    finally:
        notices.uninstall_bridge(bus)
    kinds = [n["kind"] for n in bus.seen]
    assert kinds == ["device.connected", "device.disconnected", "solve.started", "solve.resolved", "solve.failed",
                     "focus.result", "focus.failed"]
    assert bus.seen[0]["severity"] == "success" and bus.seen[1]["severity"] == "warning"
    assert bus.seen[2]["message"] == "m31.fits" and "RA 00h42.7m" in bus.seen[3]["message"]
    assert "12345" in bus.seen[5]["message"] and bus.seen[6]["message"] == "too few stars"
    bus.publish(DeviceConnectedEvent(source="camera"))
    assert len(bus.seen) == 7, "uninstalling stops the translation"


@pytest.mark.requirement("TC-NOTE-050")
@pytest.mark.priority("P2")
def test_tc_note_050_identical_notices_in_a_moment_are_one(bus):
    """NOTE-050: the same notice posted twice at once (a command seen by two layers) is shown once."""
    notices.post_notice("a", "Same", "thing", bus=bus)
    notices.post_notice("a", "Same", "thing", bus=bus)
    notices.post_notice("a", "Same", "other", bus=bus)
    assert [n["message"] for n in bus.seen] == ["thing", "other"]
    notices.post_notice("a", "Bad severity", severity="bogus", bus=bus)
    assert bus.seen[-1]["severity"] == "info"


@pytest.mark.requirement("TC-NOTE-060")
@pytest.mark.priority("MVP")
def test_tc_note_060_nothing_is_announced_during_startup(bus):
    """NOTE-060: while the gate is closed (start-up) notices are dropped, not queued; they flow once it opens."""
    notices.set_notices_enabled(False)
    notices.post_notice("device.connected", "Connected", "camera", bus=bus)
    notices.set_notices_enabled(True)
    assert bus.seen == [], "nothing is replayed when the gate opens"
    notices.post_notice("device.connected", "Connected", "camera", bus=bus)
    assert len(bus.seen) == 1


@pytest.mark.requirement("TC-NOTE-040")
@pytest.mark.priority("MVP")
def test_tc_note_040_notices_reach_the_engine_feed():
    """NOTE-040: the engine feed forwards NoticeEvent, which is how the mobile apps hear of them."""
    from galileo.control_surface.feed import FEED_EVENTS

    assert NoticeEvent in FEED_EVENTS


# -- the desktop panel -------------------------------------------------------------------------------------

@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.mark.requirement("TC-NOTE-010")
@pytest.mark.priority("MVP")
def test_tc_note_010_panels_stack_top_right_close_on_x_and_on_timeout(qapp):
    """NOTE-010: a notice shows as a panel in the window's top-right corner; the X closes it, a timer closes it
    after the timeout, at most five show at once, and a night-vision theme gets a red-only accent."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMainWindow

    from galileo.ui.notice_toast import MAX_VISIBLE, TIMEOUT_MS, NoticeToasts
    from galileo.ui.theme import ThemeManager

    assert TIMEOUT_MS == 10_000
    window = QMainWindow()
    window.resize(1000, 700)
    window.show()
    theme = ThemeManager()
    toasts = NoticeToasts(window, theme.palette, lambda: True, timeout_ms=400)
    try:
        toasts.notify("Exposure started", "30 s Light", "info")
        qapp.processEvents()
        panel = toasts.panels[0]
        assert panel.title_label.text() == "Exposure started" and panel.message_label.text() == "30 s Light"
        assert panel.x() + panel.width() <= window.width() and panel.x() > window.width() // 2, "right side"
        assert panel.y() < 40, "top"
        assert theme.palette()["text_bright"] in panel.styleSheet(), "night vision: accent from the palette, not a colour"

        toasts.notify("Slew complete")
        second = toasts.panels[1]
        assert second.y() > panel.y(), "newest below the older one"
        panel.close_button.click()
        qapp.processEvents()
        assert len(toasts.panels) == 1

        for i in range(8):
            toasts.notify(f"n{i}")
        assert len(toasts.panels) == MAX_VISIBLE

        QTimer.singleShot(900, qapp.quit)
        qapp.exec()
        assert toasts.panels == [], "they close themselves after the timeout"
    finally:
        toasts.close()
        window.close()


@pytest.mark.requirement("TC-NOTE-010")
@pytest.mark.priority("MVP")
def test_tc_note_010_bus_notices_are_shown_and_gated(qapp):
    """NOTE-010/NOTE-060: a notice posted on the bus (from any thread) appears; one posted while gated does not."""
    import threading

    from PySide6.QtWidgets import QMainWindow

    from galileo.ui.notice_toast import NoticeToasts
    from galileo.ui.theme import ThemeManager

    window = QMainWindow()
    window.show()
    toasts = NoticeToasts(window, ThemeManager().palette)
    try:
        notices.set_notices_enabled(False)
        notices.post_notice("device.connected", "Connected", "camera")
        qapp.processEvents()
        assert toasts.panels == []
        notices.set_notices_enabled(True)
        worker = threading.Thread(target=notices.post_notice, args=("solve.resolved", "Plate solve resolved", "M31"))
        worker.start()
        worker.join()
        qapp.processEvents()
        assert [p.title_label.text() for p in toasts.panels] == ["Plate solve resolved"]
    finally:
        toasts.close()
        window.close()


@pytest.mark.requirement("TC-NOTE-010")
@pytest.mark.priority("MVP")
def test_tc_note_010_screens_have_no_log_pane(qapp):
    """NOTE-010: the per-screen log panes are gone (notices replace them); only the View Log dialog remains."""
    from galileo.ui.app_window import AppWindow, _widgets

    assert not hasattr(AppWindow, "_build_log_pane") and not hasattr(AppWindow, "set_log_pane_text")
    assert not hasattr(_widgets, "_LogPane")


@pytest.mark.requirement("TC-NOTE-080")
@pytest.mark.priority("MVP")
def test_tc_note_080_only_the_selected_piers_notices_are_shown(qapp):
    """NOTE-080: the desktop shows the selected Pier's notices and those of no Pier, not another Pier's."""
    from PySide6.QtWidgets import QMainWindow

    from galileo.ui.notice_toast import NoticeToasts
    from galileo.ui.theme import ThemeManager

    window = QMainWindow()
    window.show()
    selected = {"1", "North"}
    toasts = NoticeToasts(window, ThemeManager().palette, current_pier=lambda: selected)
    try:
        notices.post_notice("a", "Mine by key", pier="1")
        notices.post_notice("a", "Mine by name", pier="North")
        notices.post_notice("a", "Theirs", pier="2")
        notices.post_notice("a", "Everyone's")
        with notices.pier_scope(2):
            notices.post_notice("a", "Theirs from a session")
            notices.notice_for_command("Camera", "park", "cam", pier="1")
        qapp.processEvents()
        assert [p.title_label.text() for p in toasts.panels] == ["Mine by key", "Mine by name", "Everyone's", "Parking"]
    finally:
        toasts.close()
        window.close()


@pytest.mark.requirement("TC-NOTE-080")
@pytest.mark.priority("MVP")
def test_tc_note_080_device_and_event_notices_carry_their_pier():
    """NOTE-080: an adapter's notices carry the Pier it was built for; bus events pass their Pier key on; the same
    message from two Piers is not dropped as a duplicate."""
    from galileo.adapters.alpaca.mount import AlpacaMountAdapter
    from galileo.adapters.indi.mount import IndiMountAdapter

    notices.set_selected_pier(7)
    try:
        assert IndiMountAdapter().notice_pier == "7" and AlpacaMountAdapter().notice_pier == "7"
    finally:
        notices.set_selected_pier(None)

    bus = EventBus()
    got = []
    bus.subscribe(notices.NoticeEvent, lambda e: got.append(e.payload["pier"]))
    notices.install_bridge(bus)
    try:
        bus.publish(FocusStartedEvent(source="autofocus", num_points=9, pier_key=3))
        bus.publish(FocusStartedEvent(source="autofocus", num_points=9, pier_key=4))
    finally:
        notices.uninstall_bridge(bus)
    assert got == ["3", "4"]


@pytest.mark.requirement("TC-NOTE-090")
@pytest.mark.priority("P2")
def test_tc_note_090_devices_connected_together_are_announced_once(monkeypatch):
    """NOTE-090: per-device connection notices give way to one, naming any that failed."""
    from types import SimpleNamespace

    from galileo import notices

    posted: list[tuple[str, str]] = []
    bus = SimpleNamespace(publish=lambda e: posted.append((e.payload["kind"], e.payload["message"])))
    monkeypatch.setattr(notices, "get_bus", lambda: bus)
    monkeypatch.setattr(notices, "_enabled", True)
    monkeypatch.setattr(notices, "_recent", {})

    with notices.connecting_devices():
        pass
    assert posted == []
    with notices.connecting_devices():
        for name in ("camera", "mount"):
            notices.post_notice("device.connected", "Connected", name)
        notices.note_connect_failure("Roof")
    assert posted == [("devices.connected", "complete. Not connected: Roof")]
    notices.post_notice("device.connected", "Connected", "focuser")      # one device on its own is still announced
    assert posted[-1] == ("device.connected", "focuser")


@pytest.mark.requirement("TC-NOTE-090")
@pytest.mark.priority("P2")
def test_tc_note_090_splash_shows_one_line_for_many_operations():
    """NOTE-090: screens and devices each give the splash one line, a device connect during the screens included."""
    from types import SimpleNamespace

    from galileo.ui import startup_progress

    shown: list[str] = []
    splash = SimpleNamespace(set_progress=lambda _f, message, _done: shown.append(message))
    reporter = startup_progress.StartupProgress(splash, SimpleNamespace(processEvents=lambda: None), total=9)
    startup_progress.set_reporter(reporter)
    try:
        startup_progress.report("Loading user interface code")
        with startup_progress.single_line("Building screens…"):
            startup_progress.report("Building Imaging screen")
            with startup_progress.single_line("Connecting devices…"):
                startup_progress.begin_detail("Connecting to mount")
                startup_progress.end_detail("Connected to mount", True)
            startup_progress.report("Building Solve screen")
        startup_progress.report("Starting watchdog")
    finally:
        startup_progress.set_reporter(None)
    assert set(shown) - {""} == {"Loading user interface code", "Building screens…", "Connecting devices…", "Starting watchdog"}
    assert [text for text, _ok in reporter._completed] == [
        "Loading user interface code", "Connecting devices… complete.", "Building screens… complete."]
