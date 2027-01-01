# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Diagnostics and structured logging service (LOG-010 … LOG-040)."""

from __future__ import annotations

import collections
import logging
import socket
import sys
import threading
import traceback
from enum import IntEnum
from pathlib import Path

from galileo.capture_log import LOGGER_NAME as CAPTURE_LOGGER
from galileo.exceptions import DeviceError

_APP_ROOT = Path(__file__).resolve().parent.parent


def default_log_dir() -> Path:
    """``.\\logs\\`` under the application root (not the per-user platform
    log directory) — the location Galileo's own log file lives in. A frozen
    (installed) build lives in a read-only location (Program Files, a .app,
    an AppImage mount), so there it uses the per-user log directory."""
    if getattr(sys, "frozen", False):
        from galileo.platform import get_log_dir
        return get_log_dir()
    return _APP_ROOT / "logs"


# Failures that mean "the device/network isn't reachable", not "Galileo has a
# bug": worth one readable line, not a traceback.
_EXPECTED_CONNECTIVITY_ERRORS = (DeviceError, ConnectionError, TimeoutError, socket.gaierror)

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


# Siril prints a great deal; these loggers (and their children) go to siril.log and not to the run's log (LOG-090)
_SIRIL_LOGGERS = ("galileo.processing.siril", "galileo.processing.siril_output")


def _not_siril(record: logging.LogRecord) -> bool:
    return not any(record.name == name or record.name.startswith(name + ".") for name in _SIRIL_LOGGERS)


def _install_side_log(log_dir: Path, file_name: str, *logger_names: str) -> None:
    """A log of its own for *logger_names*: appended to, unlike the run's log, so that restarting after a fault keeps
    the record of it. Rolled over at 2 MB, three old files kept."""
    from logging.handlers import RotatingFileHandler

    handler = RotatingFileHandler(log_dir / file_name, maxBytes=2_000_000, backupCount=3, encoding="utf-8",
                                  delay=True)
    handler.setFormatter(_ConciseFormatter(_LOG_FORMAT))
    for name in logger_names:
        side = logging.getLogger(name)
        for old in [h for h in side.handlers if isinstance(h, RotatingFileHandler)]:
            side.removeHandler(old)
            old.close()
        side.addHandler(handler)


class _ConciseFormatter(logging.Formatter):
    """Formats records like the stdlib default, except that a record carrying
    an expected connectivity failure (device off, unreachable host, mDNS
    lookup timeout, ...) is written as its message plus the exception's own
    text, without a traceback. Any other exception keeps its full traceback."""

    def format(self, record: logging.LogRecord) -> str:
        exc = record.exc_info[1] if record.exc_info else None
        if not isinstance(exc, _EXPECTED_CONNECTIVITY_ERRORS):
            return super().format(record)
        saved = record.exc_info, record.exc_text
        record.exc_info = record.exc_text = None
        try:
            return f"{super().format(record)} — {exc}"
        finally:
            record.exc_info, record.exc_text = saved


# ---------------------------------------------------------------------------
# Process-wide tail buffer, so any UI pane can show "the last N log lines"
# without needing a reference to whichever DiagnosticsService instance set
# logging up — every record any module logs (via plain
# ``logging.getLogger(__name__)`` or through DiagnosticsService itself)
# passes through here once installed, since it hooks the root logger.
# ---------------------------------------------------------------------------

_TAIL_BUFFER: collections.deque[str] = collections.deque(maxlen=1000)
_TAIL_LOCK = threading.Lock()
_tail_handler_installed = False


class _TailBufferHandler(logging.Handler):
    """Appends every formatted log record to the shared in-memory tail buffer."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:
            return
        with _TAIL_LOCK:
            _TAIL_BUFFER.append(line)


def _ensure_tail_handler() -> None:
    global _tail_handler_installed
    if _tail_handler_installed:
        return
    handler = _TailBufferHandler()
    handler.setFormatter(_ConciseFormatter(_LOG_FORMAT))
    # The tail buffer (get_recent_log_lines, used by crash reports) is meant for a
    # glance at what the app was doing, not for debugging internals —
    # DEBUG-level records still reach the on-disk file via the root logger's
    # own DEBUG level and the separate FileHandler, just not this buffer.
    handler.setLevel(logging.INFO)
    handler.addFilter(_not_siril)
    logging.getLogger().addHandler(handler)
    _tail_handler_installed = True


def get_current_log_file() -> Path | None:
    """The log file this run is writing (the datestamped ``galileo_<date>.log``), or None if not set up."""
    for handler in reversed(logging.getLogger().handlers):
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).name.startswith("galileo_"):
            return Path(handler.baseFilename)
    return None


def get_recent_log_lines(n: int = 10) -> list[str]:
    """Return the last *n* formatted log lines written by any module (LOG-020)."""
    with _TAIL_LOCK:
        return list(_TAIL_BUFFER)[-n:]


class Severity(IntEnum):
    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR
    CRITICAL = logging.CRITICAL


class LogEntry:
    """One log entry with severity, message, and optional stack trace."""

    def __init__(
        self,
        severity: Severity,
        message: str,
        timestamp: str = "",
        stack_trace: str | None = None,
        context: dict | None = None,
    ) -> None:
        self.severity = severity
        self.message = message
        self.timestamp = timestamp
        self.stack_trace = stack_trace
        self.context = context or {}


class DiagnosticsService:
    """Records structured log entries and writes them to a log file (LOG-010 … LOG-040)."""

    def __init__(self, log_dir: Path | str | None = None) -> None:
        if log_dir is None:
            log_dir = default_log_dir()
        self._log_dir = Path(log_dir)
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._entries: list[LogEntry] = []

        import datetime
        log_file = self._log_dir / f"galileo_{datetime.date.today().isoformat()}.log"  # noqa: DTZ011 -- local calendar date by design
        self._log_file = log_file

        root_logger = logging.getLogger()
        # Every module logs via its own logger.info()/.exception()/etc.
        # (not just through this service's own log_*() methods below); the
        # root logger's level gates all of that, so it must be permissive
        # for "all runtime information" to actually reach the file/tail
        # buffer rather than being silently dropped before any handler sees it.
        root_logger.setLevel(logging.DEBUG)
        # asyncio's DEBUG chatter (e.g. "Using proactor: IocpProactor" on every
        # event-loop creation) is noise that would bloat the log in 24/7 use.
        logging.getLogger("asyncio").setLevel(logging.INFO)
        # peewee logs every SQL statement at DEBUG, which swamps the log (hundreds of lines a minute from the
        # status timers); real database problems still log at WARNING and above.
        logging.getLogger("peewee").setLevel(logging.WARNING)

        # mode="w" (not the logging default "a") so the datestamped file
        # resets on every run rather than accumulating across same-day runs.
        # A prior handler for this same file (e.g. an earlier DiagnosticsService
        # in this same process) must be replaced, not reused — reusing it would
        # keep appending to the file it already truncated-and-opened on *its*
        # construction, defeating the per-run reset LOG-050 requires.
        existing = [h for h in root_logger.handlers if isinstance(h, logging.FileHandler) and Path(h.baseFilename) == log_file]
        for handler in existing:
            root_logger.removeHandler(handler)
            handler.close()
        file_handler = logging.FileHandler(log_file, mode="w", encoding="utf-8")
        file_handler.setFormatter(_ConciseFormatter(_LOG_FORMAT))
        file_handler.addFilter(_not_siril)
        root_logger.addHandler(file_handler)

        _ensure_tail_handler()
        _install_side_log(self._log_dir, "capture.log", CAPTURE_LOGGER)        # LOG-080
        _install_side_log(self._log_dir, "siril.log", *_SIRIL_LOGGERS)          # LOG-090
        _install_side_log(self._log_dir, "stalls.log", "galileo.stall")        # LOG-100

    def log_info(self, message: str) -> None:
        self._record(Severity.INFO, message)

    def log_warning(self, message: str) -> None:
        self._record(Severity.WARNING, message)

    def log_error(self, message: str) -> None:
        self._record(Severity.ERROR, message)

    def log_exception(self, exc: BaseException, context: dict | None = None) -> None:
        """Log an exception with its full stack trace (LOG-030)."""
        tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
        self._record(
            Severity.ERROR,
            str(exc),
            stack_trace="".join(tb),
            context=context,
        )

    def get_entries(self) -> list[LogEntry]:
        return list(self._entries)

    def export_support_bundle(self, dest: Path | str) -> None:
        """Export a zip bundle of recent logs plus non-sensitive config (LOG-040)."""
        import zipfile

        dest_path = Path(dest)
        with zipfile.ZipFile(dest_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for log_path in self._log_dir.glob("*.log"):
                zf.write(log_path, log_path.name)

    def _record(
        self,
        severity: Severity,
        message: str,
        stack_trace: str | None = None,
        context: dict | None = None,
    ) -> None:
        import datetime

        ts = datetime.datetime.now(datetime.UTC).isoformat()
        entry = LogEntry(
            severity=severity,
            message=message,
            timestamp=ts,
            stack_trace=stack_trace,
            context=context,
        )
        self._entries.append(entry)

        # Route through stdlib logging — the root-logger file handler and
        # tail buffer installed in __init__ pick this up from there; no
        # separate write to self._log_file needed (that would just double
        # every line, once here and once via the handler).
        py_level = int(severity)
        logger = logging.getLogger("galileo.diagnostics")
        logger.log(py_level, message)
        if stack_trace:
            logger.log(py_level, "Stack trace:\n%s", stack_trace)


class LogViewer:
    """In-app log viewer with severity filtering (LOG-020)."""

    def __init__(self, service: DiagnosticsService) -> None:
        self._service = service

    def get_entries(self, min_severity: Severity = Severity.INFO) -> list[LogEntry]:
        return [e for e in self._service.get_entries() if e.severity >= min_severity]
