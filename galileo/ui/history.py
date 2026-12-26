# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Planning > History (HIST-020, HIST-040): review the per-frame quality metrics the session
executor records (HFR, star count, guide RMS) as a chart and a table, during or after a run,
and export them to CSV.

The executor writes to ``galileo.history.get_history()`` from its worker thread; this page only
reads, on the UI thread, when it is shown or refreshed (and on a slow timer while visible so a
running session's frames appear without pressing Refresh).
"""

from __future__ import annotations

import itertools
import logging
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from galileo.history import SessionHistory, get_history
from galileo.notices import SUCCESS, post_notice
from galileo.star_measure import describe
from galileo.ui import fonts

logger = logging.getLogger(__name__)

_REFRESH_MS = 5000
_COLUMNS = ("Time", "HFR", "Stars", "Guide RA", "Guide Dec")

# (key in a frame record, legend text, colour) — HFR and guide error share the left axis (pixels or
# arcseconds are both small numbers); star count is scaled onto its own right-hand axis.
_HFR_COLOUR = QColor("#4fc3f7")
_STAR_COLOUR = QColor("#ffb74d")
_FAILED_BG = "#b71c1c"      # a failed session's entry (HIST-060)
_FAILED_FG = "#ffffff"


def summarise(frames: list[dict]) -> str:
    """One line describing a session's frames, for the label above the chart."""
    if not frames:
        return "No frames recorded."
    hfr = [f["hfr"] for f in frames if f["hfr"] is not None]
    stars = [f["star_count"] for f in frames]
    guided = [f for f in frames if f["guide_rms_ra"] or f["guide_rms_dec"]]
    sizes = (f"HFR mean {sum(hfr) / len(hfr):.2f} (best {min(hfr):.2f}, worst {max(hfr):.2f})"
             if hfr else "no HFR measured")
    text = f"{len(frames)} frame(s) — {sizes}; stars mean {sum(stars) / len(stars):.0f}"
    if guided:
        total = [(f["guide_rms_ra"] ** 2 + f["guide_rms_dec"] ** 2) ** 0.5 for f in guided]
        text += f"; guide RMS mean {sum(total) / len(total):.2f}"
    return text


class _MetricsChart(QWidget):
    """HFR (left axis) and star count (right axis) against frame number."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(200)
        self._hfr: list[float] = []
        self._stars: list[float] = []

    def set_frames(self, frames: list[dict]) -> None:
        self._hfr = [None if f["hfr"] is None else float(f["hfr"]) for f in frames]
        self._stars = [float(f["star_count"]) for f in frames]
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        app = QApplication.instance()
        picture = app is not None and app.property("galileo_background_picture")
        painter.fillRect(self.rect(), QColor(0, 0, 0, 26) if picture else QColor("#1a1a1a"))
        foreground = QColor("#cccccc")
        font = QFont(painter.font())
        font.setPointSizeF(fonts.pt(8.0))
        painter.setFont(font)
        painter.setPen(foreground)
        plot = QRectF(44, 18, self.width() - 96, self.height() - 40)
        if not self._hfr or plot.width() < 20 or plot.height() < 20:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No frames recorded")
            painter.end()
            return
        self._draw_series(painter, plot, self._hfr, _HFR_COLOUR, left=True)
        self._draw_series(painter, plot, self._stars, _STAR_COLOUR, left=False)
        painter.setPen(_HFR_COLOUR)
        painter.drawText(QPointF(plot.left(), 12), "HFR")
        painter.setPen(_STAR_COLOUR)
        painter.drawText(QPointF(plot.left() + 40, 12), "Stars")
        painter.setPen(foreground)
        painter.drawText(QRectF(plot.left(), plot.bottom() + 4, plot.width(), 16),
                         Qt.AlignmentFlag.AlignCenter, f"Frame (1 – {len(self._hfr)})")
        painter.end()

    @staticmethod
    def _draw_series(painter: QPainter, plot: QRectF, values: list[float], colour: QColor, left: bool) -> None:
        measured = [v for v in values if v is not None]
        if not measured:
            return
        low, high = min(measured), max(measured)
        if high - low < 1e-9:
            low, high = low - 1.0, high + 1.0
        pad = (high - low) * 0.1
        low, high = low - pad, high + pad
        count = len(values)

        def point(i: int, v: float) -> QPointF:
            x = plot.left() + (plot.width() * i / (count - 1) if count > 1 else plot.width() / 2)
            return QPointF(x, plot.bottom() - (v - low) / (high - low) * plot.height())

        painter.setPen(colour)
        for tick in (low, (low + high) / 2, high):
            y = point(0, tick).y()
            label = f"{tick:.1f}" if high < 100 else f"{tick:.0f}"
            if left:
                painter.drawText(QRectF(0, y - 8, plot.left() - 4, 16),
                                 Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
            else:
                painter.drawText(QRectF(plot.right() + 4, y - 8, 48, 16),
                                 Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
        pen = QPen(colour)
        pen.setWidthF(1.6)
        painter.setPen(pen)
        points = [point(i, v) for i, v in enumerate(values)]
        for a, b in itertools.pairwise(points):
            painter.drawLine(a, b)
        for p in points:
            painter.drawEllipse(p, 2.5, 2.5)


class HistoryPageWidget(QWidget):
    """The History screen — one recorded session at a time, as chart, summary and table."""

    def __init__(self, window=None, history: SessionHistory | None = None) -> None:
        super().__init__()
        self._window = window
        self._history = history
        self._frames: list[dict] = []

        layout = QVBoxLayout(self)
        form = QFormLayout()
        row = QHBoxLayout()
        self._session_combo = QComboBox()
        self._session_combo.setMinimumWidth(320)
        # The stylesheet's own item delegate ignores an item's background colour.
        self._session_combo.setItemDelegate(QStyledItemDelegate(self._session_combo))
        self._session_combo.currentIndexChanged.connect(self._show_selected)
        row.addWidget(self._session_combo, 1)
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.clicked.connect(self.reload)
        self._export_btn = QPushButton("Export CSV…")
        self._export_btn.clicked.connect(self._export)
        self._delete_btn = QPushButton("Delete Session")
        self._delete_btn.clicked.connect(self._delete)
        self._requeue_btn = QPushButton("Requeue Session")
        self._requeue_btn.clicked.connect(self._requeue)
        for button in (self._refresh_btn, self._export_btn, self._delete_btn, self._requeue_btn):
            row.addWidget(button)
        form.addRow("Session", row)
        layout.addLayout(form)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._error.setStyleSheet(f"background: {_FAILED_BG}; color: {_FAILED_FG}; padding: 8px; border-radius: 4px;")
        layout.addWidget(self._error)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setProperty("helpKey", "session log")
        self._log.setObjectName("TransparentText")
        layout.addWidget(self._log, 2)

        self._summary = QLabel("")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        self._chart = _MetricsChart()
        layout.addWidget(self._chart, 2)
        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setObjectName("TransparentList")   # shows the content-area background picture (theme.py)
        self._table.setHorizontalHeaderLabels(list(_COLUMNS))
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        layout.addWidget(self._table, 3)

        self._timer = QTimer(self)
        self._timer.setInterval(_REFRESH_MS)
        self._timer.timeout.connect(self._tick)
        self.reload()

    @property
    def history(self) -> SessionHistory:
        return self._history if self._history is not None else get_history()

    # --- Loading ----------------------------------------------------------

    def reload(self) -> None:
        """Re-read the session list (keeping the selection) and redraw the selected session."""
        sessions = [s for s in self.history.list_sessions() if s["frame_count"] or s.get("status")]
        sessions.reverse()                                # most recent first
        names = [s["name"] for s in sessions]
        current = self._session_combo.currentData()
        self._session_combo.blockSignals(True)
        self._session_combo.clear()
        for entry in sessions:
            name, count = entry["name"], entry["frame_count"]
            text = f"{name}  ({count} frame{'s' if count != 1 else ''})"
            failed = entry.get("status") == "error"
            self._session_combo.addItem(f"Error: {text}" if failed else text, name)
            if failed:
                last = self._session_combo.count() - 1
                self._session_combo.setItemData(last, QColor(_FAILED_BG), Qt.ItemDataRole.BackgroundRole)
                self._session_combo.setItemData(last, QColor(_FAILED_FG), Qt.ItemDataRole.ForegroundRole)
        index = self._session_combo.findData(current) if current is not None else -1
        self._session_combo.setCurrentIndex(index if index >= 0 else (0 if names else -1))
        self._session_combo.blockSignals(False)
        self._show_selected()

    def _show_selected(self, *_args) -> None:
        name = self._session_combo.currentData()
        self._frames = self.history.get_frames_for_session(name) if name else []
        self._summary.setText(summarise(self._frames) if name else "No sessions have been recorded yet. "
                              "Frames are logged as a session takes light exposures.")
        self._chart.set_frames(self._frames)
        self._table.setRowCount(len(self._frames))
        for row, frame in enumerate(self._frames):
            cells = (frame["timestamp"], describe(frame["hfr"]), str(frame["star_count"]),
                     f"{frame['guide_rms_ra']:.2f}", f"{frame['guide_rms_dec']:.2f}")
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(row, column, item)
        outcome = self.history.get_outcome(name) if name else {"status": "", "errors": [], "log": []}
        failed = outcome["status"] == "error"
        self._session_combo.setStyleSheet(
            f"QComboBox {{ background: {_FAILED_BG}; color: {_FAILED_FG}; }}" if failed else "")
        self._error.setText("This session failed.\n" + "\n".join(outcome["errors"]) if failed else "")
        self._error.setVisible(failed)
        self._log.setPlainText("\n".join(outcome["log"]))
        self._log.setVisible(failed)
        has = bool(self._frames)
        self._export_btn.setEnabled(has)
        self._delete_btn.setEnabled(name is not None)
        kept = bool(name) and self.history.get_definition(name) is not None
        self._requeue_btn.setEnabled(kept)
        self._requeue_btn.setToolTip("" if kept or not name else
                                     "This entry was recorded without its session's blocks, so it cannot be requeued.")

    def _tick(self) -> None:
        """Pick up frames a running session has added since the last look."""
        name = self._session_combo.currentData()
        total = sum(1 for s in self.history.list_sessions() if s["frame_count"] or s.get("status"))
        if total != self._session_combo.count() or (
                name and len(self.history.get_frames_for_session(name)) != len(self._frames)):
            self.reload()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reload()
        self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    # --- Actions ----------------------------------------------------------

    def _export(self) -> None:
        name = self._session_combo.currentData()
        if not name:
            return
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in name).strip() or "session"
        path, _ = QFileDialog.getSaveFileName(self, "Export session history", f"{safe}.csv", "CSV files (*.csv)")
        if not path:
            return
        try:
            self.history.export_csv(name, Path(path))
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))

    def _requeue(self) -> None:
        name = self._session_combo.currentData()
        definition = self.history.get_definition(name) if name else None
        if definition is None:
            return
        requeue = (getattr(self._window, "_device_pages", {}).get("sessions") or {}).get("requeue_session")
        try:
            if requeue is None:
                raise ValueError("Open Planning > Sessions once, then try again.")
            session, pier = requeue(definition)
        except Exception as exc:
            logger.exception("Could not requeue %r", name)
            QMessageBox.warning(self, "Requeue Session", f"Could not requeue this session: {exc}")
            return
        post_notice("session.requeued", "Session requeued",
                    f"{session} added to Planning > Sessions on {pier}. Not scheduled yet.", SUCCESS, pier=pier)

    def _delete(self) -> None:
        name = self._session_combo.currentData()
        if not name:
            return
        answer = QMessageBox.question(self, "Delete session history",
                                      f"Delete the recorded history for {name!r}? The images are not affected.")
        if answer == QMessageBox.StandardButton.Yes:
            self.history.delete_session(name)
            self.reload()
