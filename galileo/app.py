# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Galileo application entry point (EXT-010).

Starts the PySide6 QApplication and the main window.
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import cast

logger = logging.getLogger(__name__)

_SPLASH_MINIMUM_MS = 1000
_SPLASH_PAINT_GRACE_MS = 100
_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "images" / "logo.png"
_ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "images" / "galileo.ico"


def main() -> None:
    """Launch Galileo."""
    # A frozen (Nuitka/MSI) build re-launches this executable for each CPU worker process
    # (galileo.core.compute); this makes those launches run the worker, not a second app.
    # It does nothing when running from source.
    import multiprocessing
    multiprocessing.freeze_support()

    # `Galileo --auto-calibration [switches]`: how Library > Calibration runs the command in a frozen build,
    # which has no `python -m` (LIB-230).
    if sys.argv[1:2] == ["--auto-calibration"]:
        sys.exit(_run_auto_calibration(sys.argv[2:]))

    # `Galileo --selftest [REPORT_FILE]`: headless check of an installed/frozen build (CI runs it).
    if "--selftest" in sys.argv:
        from galileo.selftest import run
        idx = sys.argv.index("--selftest")
        report = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else None
        sys.exit(run(report))

    # Selector event loops on Windows: every `asyncio.run` otherwise builds a Proactor (IOCP) loop, and
    # access violations in the faulthandler log coincided with such loops being alive. Solver
    # subprocesses, which a selector loop cannot spawn, go through platesolve_solvers._ThreadProcess.
    if sys.platform == "win32":
        import asyncio
        policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
        if policy is not None:
            asyncio.set_event_loop_policy(policy())

    # `Galileo --engine`: the headless engine (HEAD-010) — no window, no Qt, for a controller with no screen.
    if "--engine" in sys.argv:
        from galileo.engine import main as engine_main
        sys.exit(engine_main([a for a in sys.argv[1:] if a != "--engine"]))

    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QIcon
    except ImportError:
        print("PySide6 is required to run Galileo.  Install it with: pip install PySide6")
        sys.exit(1)

    # instance() is typed as QCoreApplication; a running one here is always the QApplication we create.
    app = cast(QApplication, QApplication.instance() or QApplication(sys.argv))
    app.setApplicationName("Galileo")
    app.setDesktopFileName("galileo")  # matches galileo.desktop in the AppImage, so Wayland shells show its icon
    app.setOrganizationName("GordTulloch")
    # Before any background thread exists: a collection on one of them can destroy Qt objects under the GUI.
    from galileo.ui.gc_guard import collect_on_gui_thread
    collect_on_gui_thread(app)
    if _ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(_ICON_PATH)))
    else:
        logger.warning("Application icon not found at %s", _ICON_PATH)

    splash_started_at = time.monotonic()
    splash = _show_splash(app)

    # Operations still to come once the main window module is imported are added then (add_steps);
    # the fixed ones here are: diagnostics, crash handlers, database, window code, window chrome,
    # plugins, top bar, theme, watchdog.
    from galileo.ui import startup_progress
    progress = None
    if splash is not None:
        progress = startup_progress.StartupProgress(splash, app, total=9)
        startup_progress.set_reporter(progress)

    startup_progress.report("Starting diagnostics")
    from galileo.diagnostics import DiagnosticsService
    DiagnosticsService()
    logger.info("Galileo %s starting", _version())
    from galileo.notices import install_bridge, set_notices_enabled
    set_notices_enabled(False)    # NOTE-060: nothing is announced until start-up (and its splash) has finished
    install_bridge()          # NOTE-030: device, solve, focus, safety and session events become on-screen notices

    # Last-chance crash reporting (LOG-070): excepthooks, faulthandler, fatal-error dialog.
    startup_progress.report("Installing crash reporting")
    from galileo.crashreport import install_crash_handlers, show_fatal_dialog
    install_crash_handlers(dialog=show_fatal_dialog)

    startup_progress.report("Opening database and applying migrations")
    from galileo.library.database import init_db
    init_db()

    startup_progress.report("Loading user interface code")
    from galileo.ui.app_window import AppWindow, PRIMARY_SECTIONS
    startup_progress.add_steps(len(PRIMARY_SECTIONS) + 2)   # one per screen, plus Options
    window = AppWindow()

    startup_progress.report("Starting watchdog")
    # Crash/hang watchdog (SAFE-060): beaten from the event loop, stopped on aboutToQuit.
    try:
        from galileo.ui.app_window._watchdog import start_watchdog
        start_watchdog(window)
    except Exception:
        logger.exception("Could not start the watchdog")

    startup_progress.report("Starting the safety watch")
    # The protective stop (SAFE-130 … SAFE-180). The watchdog above covers a hang; this covers the weather.
    try:
        from galileo.ui.safety_host import start_safety
        start_safety(window)
    except Exception:
        logger.exception("Could not start the safety watch")

    _start_auto_stacking(window)

    startup_progress.set_reporter(None)
    if progress is not None:
        progress.finish()
    if splash is not None:
        # Keep the splash as the only thing on screen until the window has painted (no white flash in the dark).
        window.show_hidden_until_painted()
    else:
        window.show()
    try:
        window.open_control_panel_on_startup()   # an INDI server saved under Equipment > Control Panel
    except Exception:
        logger.exception("Could not open the Control Panel at start-up")

    if splash is not None:
        _schedule_splash_finish(splash, getattr(window, "_window", None), splash_started_at, window.reveal)
    else:
        set_notices_enabled(True)
        _load_processing_engine()

    _schedule_registration_ping()
    _schedule_library_preload()

    # With "Hold devices in the device service" on, host the engine in this process (HEAD-090).
    engine_attachment = None
    try:
        from galileo import desktop_devices
        engine_attachment = desktop_devices.host_engine()
    except Exception:
        logger.exception("Could not start the hosted engine")
    try:
        # The desktop owns the live job queue, so a phone or browser changes it through this window (CSURF-205).
        engine = getattr(engine_attachment, "engine", None)
        if engine is not None and getattr(engine, "schedule", None) is not None:
            from galileo.ui.remote_schedule import DesktopScheduleOwner
            engine.schedule.set_owner(DesktopScheduleOwner(window, engine.devices))
    except Exception:
        logger.exception("Could not give the hosted engine the desktop's job queue")
    try:
        # The desktop runs its own safety supervisor, so a phone or browser sees and acknowledges its stops (CSURF-220).
        engine = getattr(engine_attachment, "engine", None)
        if engine is not None and getattr(engine, "safety", None) is not None:
            from galileo.ui.safety_host import DesktopSafety
            engine.safety.set_owner(DesktopSafety(window))
    except Exception:
        logger.exception("Could not give the hosted engine the desktop's safety stops")

    exit_code = app.exec()
    if engine_attachment is not None:
        try:
            engine_attachment.close(confirmed=True)       # the desktop's own exit prompts already ran
        except Exception:
            logger.exception("The hosted engine did not stop cleanly")
    # Close Connect Link's listener and loop if it was ever started (LINK-270); pairings are kept.
    try:
        from galileo.connect_link.host import shutdown_host
        shutdown_host()
    except Exception:
        logger.exception("Connect Link did not shut down cleanly")
    # Stop the CPU worker pool (SDD §2.3) now rather than leaving atexit to do it after Qt is gone.
    from galileo.core.compute import shutdown_cpu_executor
    shutdown_cpu_executor(wait=False)
    sys.exit(exit_code)


def _load_processing_engine() -> None:
    """Load Siril in the background (PROC-080). Start-up never waits for it, and fails without it."""
    try:
        from galileo.processing import get_processing_service
        get_processing_service().load()
    except Exception:
        logger.exception("Could not start loading the processing engine")
    try:
        from galileo.platesolve import advise_if_no_solver
        advise_if_no_solver()
    except Exception:
        logger.exception("Could not check for a plate solver")


def _start_auto_stacking(window) -> None:
    """PROC-150: does nothing unless it is turned on under Options > Processing."""
    try:
        from galileo.processing.idle import AutoStacker
        from galileo.ui.session_runner import get_session_controller

        controller = get_session_controller(window)

        def busy() -> bool:
            return controller.is_running() or any(t.isRunning() for t in list(window._imaging_capture_threads.values()))

        AutoStacker(busy).start()
    except Exception:
        logger.exception("Could not start automatic stacking")


def _run_auto_calibration(args: list[str]) -> int:
    """Run the auto-calibration command in this process, writing to the pipe the UI reads."""
    # A windowed build starts with no sys.stdout/stderr even when the parent has redirected them.
    for name, descriptor in (("stdout", 1), ("stderr", 2)):
        try:
            stream = open(descriptor, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False)  # noqa: SIM115 -- lives as long as the process
            setattr(sys, name, stream)
        except OSError:
            logger.debug("No %s to write the command's output to", name, exc_info=True)
    from galileo.commands.auto_calibration import main as auto_calibration_main
    sys.argv = ["galileo-auto-calibration", *args]
    return auto_calibration_main()


def _schedule_splash_finish(splash, main_window, started_at: float, reveal=None) -> None:
    """Keep the splash visible until Qt has had time to paint the main window, then reveal it."""
    from PySide6.QtCore import QTimer

    elapsed_ms = int((time.monotonic() - started_at) * 1000)
    delay_ms = max(_SPLASH_PAINT_GRACE_MS, _SPLASH_MINIMUM_MS - elapsed_ms)

    def finish() -> None:
        if reveal is not None:
            reveal()
        splash.finish(main_window)
        from galileo.notices import set_notices_enabled
        set_notices_enabled(True)               # NOTE-060: start-up is over; from here on events are announced
        _load_processing_engine()

    QTimer.singleShot(delay_ms, finish)


def _show_splash(app, compact: bool = False):
    """Show the Galileo logo immediately as a translucent splash screen.

    It stays up only while startup work (database, main window) runs; ``main``
    closes it as soon as the window is shown, with no fixed minimum display time.
    *compact* gives a plain dark progress panel with no logo, version or copyright notice, for
    operations after start-up (switching Observatory or Pier).
    """
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtCore import Qt

    from galileo.copyright import FULL_NOTICE

    if not _LOGO_PATH.exists():
        logger.warning("Splash logo not found at %s", _LOGO_PATH)
        return None

    pixmap = QPixmap(str(_LOGO_PATH))
    if pixmap.isNull():
        logger.warning("Failed to load splash logo at %s", _LOGO_PATH)
        return None

    from PySide6.QtGui import QPainter

    from galileo.ui.startup_progress import PROGRESS_AREA_HEIGHT, make_splash_class

    if compact:
        panel = QPixmap(min(pixmap.width(), 640), PROGRESS_AREA_HEIGHT + 30)
        panel.fill(QColor(20, 24, 32, 235))
        splash = make_splash_class()(panel, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        splash.show()
        app.processEvents()
        return splash

    # Extend the logo downwards with a transparent strip so the progress bar sits beneath the licence notice
    # instead of over the artwork.
    logo_height = pixmap.height()
    padded = QPixmap(pixmap.width(), logo_height + PROGRESS_AREA_HEIGHT)
    padded.fill(Qt.transparent)
    painter = QPainter(padded)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()

    splash = make_splash_class()(padded, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
    splash.set_logo_height(logo_height)
    splash.setAttribute(Qt.WA_TranslucentBackground)
    font = splash.font()
    font.setPointSize(16)
    splash.setFont(font)
    splash.showMessage(
        f"v{_version()}\n{FULL_NOTICE}",
        Qt.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
        QColor("white"),
    )
    splash.show()
    app.processEvents()
    return splash


def _version() -> str:
    from galileo import __version__
    return __version__


def _schedule_registration_ping() -> None:
    """Fire the usage-tracking registration ping once the event loop is spinning (never blocks startup)."""
    try:
        from PySide6.QtCore import QTimer
        from galileo.registration import start_startup_ping
        QTimer.singleShot(0, start_startup_ping)
    except Exception:
        logger.debug("Could not schedule the registration ping", exc_info=True)


def _schedule_library_preload() -> None:
    """Import the Library's heavy modules (scipy, astropy) on a background thread once the window is up.

    The Library screens are built the first time the section is opened, on the UI thread; most of that
    time is these imports, not the catalog, so doing them early removes the pause on first open.
    """
    def _preload() -> None:
        try:
            import galileo.library.core
            import galileo.ui.library.pages  # noqa: F401
        except Exception:
            logger.debug("Library preload failed", exc_info=True)

    try:
        import threading
        from PySide6.QtCore import QTimer
        QTimer.singleShot(
            500, lambda: threading.Thread(target=_preload, name="library-preload", daemon=True).start())
    except Exception:
        logger.debug("Could not schedule the Library preload", exc_info=True)


if __name__ == "__main__":
    main()
