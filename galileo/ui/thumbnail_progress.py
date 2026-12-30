# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The status bar's progress indicator for background thumbnail processing (PLUG-270).

It shows itself only while there is work: which picture, how far through the batch and through the current
one, and a Cancel button. Screens that show thumbnails offer ``refresh_thumbnail(path)`` and are told as
each one is replaced.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QPushButton, QStatusBar, QWidget

from galileo import thumbnail_processing

logger = logging.getLogger(__name__)

_POLL_MS = 250
_MESSAGE_MS = 8000


class ThumbnailProgress(QWidget):
    def __init__(self, status_bar: QStatusBar) -> None:
        super().__init__(status_bar)
        self._status_bar = status_bar
        self._was_busy = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 8, 0)
        self.label = QLabel()
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFixedWidth(160)
        self.bar.setMaximumHeight(14)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Stop processing thumbnails. The ones not yet done stay as they are.")
        self.cancel_button.clicked.connect(thumbnail_processing.cancel)
        for widget in (self.label, self.bar, self.cancel_button):
            layout.addWidget(widget)
        status_bar.addPermanentWidget(self)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self.poll)
        self._timer.start()

    def poll(self) -> None:
        for path in thumbnail_processing.take_finished():
            self._redraw(path)
        state = thumbnail_processing.status()
        if state.busy:
            self.label.setText(f"{state.label}: {state.number} of {state.total} — {state.name}")
            self.bar.setValue(int(state.fraction * 100))
            self.show()
        elif self._was_busy:
            self.hide()
            self._status_bar.showMessage(
                f"Thumbnail processing failed — {state.error}" if state.error else "Thumbnail processing finished.",
                _MESSAGE_MS)
        self._was_busy = state.busy

    @staticmethod
    def _redraw(path: str) -> None:
        for widget in QApplication.allWidgets():
            refresh = getattr(widget, "refresh_thumbnail", None)
            if callable(refresh):
                try:
                    refresh(path)
                except Exception:
                    logger.exception("Could not redraw the thumbnail %s", path)
