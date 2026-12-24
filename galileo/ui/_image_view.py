# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Shared pan/zoom image-preview widget and its Fit/1:1/+/− toolbar.

Used by the Solve, Imaging, Guiding and Focus screens so the same frame
view behaves — and is driven — the same way everywhere: fits the window
until the user zooms, drag to pan, with a small toolbar of Fit/1:1/+/−
buttons in the top-right corner of the preview.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QPushButton,
)

from galileo.ui.screen_fit import WrapLayout


class ImagePreviewView(QGraphicsView):
    """A frame preview: fits the window until the user zooms; drag to pan."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self._item = QGraphicsPixmapItem()
        self._scene.addItem(self._item)
        self.setScene(self._scene)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(Qt.GlobalColor.black)
        self.setMinimumHeight(200)
        self.fit = True
        self.has_image = False
        self._crosshair_on = False
        self._crosshair_items: list = []
        self.on_zoom = None          # called after the zoom changes, if set

    def needs_full_resolution(self) -> bool:
        """Whether the user has zoomed in so far that a half-resolution picture would be stretched."""
        return not self.fit and self.transform().m11() * self.devicePixelRatioF() > 0.5

    def _zoom_changed(self) -> None:
        if self.on_zoom is not None:
            self.on_zoom()

    def drawBackground(self, painter, rect) -> None:
        """Black normally; with the content-area picture active, the picture shows through a light 10%
        dark tint (the view and its viewport are transparent then, see theme.py)."""
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None and app.property("galileo_background_picture"):
            painter.fillRect(rect, QColor(0, 0, 0, 26))
        else:
            super().drawBackground(painter, rect)

    def show_array(self, array: np.ndarray, scale: int = 1) -> None:
        """Show *array*. *scale* is how many frame pixels each of its pixels covers, so a reduced picture
        keeps the frame's size in the view and zoom and pan are unaffected."""
        arr = np.ascontiguousarray(array)
        h, w = arr.shape[:2]
        if arr.ndim == 3:
            image = QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
        else:
            image = QImage(arr.data, w, h, w, QImage.Format.Format_Grayscale8).copy()
        self._item.setPixmap(QPixmap.fromImage(image))
        self._item.setScale(scale)
        self._scene.setSceneRect(0, 0, w * scale, h * scale)
        self.has_image = True
        self._update_crosshair()
        if self.fit:
            self.fit_to_window()

    def set_crosshair(self, on: bool) -> None:
        """Show or hide a diagonal crosshair with a target circle marking the frame centre."""
        self._crosshair_on = on
        self._update_crosshair()

    def _update_crosshair(self) -> None:
        for item in self._crosshair_items:
            self._scene.removeItem(item)
        self._crosshair_items = []
        if not self._crosshair_on or not self.has_image:
            return
        rect = self._scene.sceneRect()
        w, h = rect.width(), rect.height()
        cx, cy = w / 2, h / 2
        pen = QPen(QColor(255, 60, 60, 200))
        pen.setCosmetic(True)       # constant on-screen width at any zoom
        pen.setWidth(1)
        radius = min(w, h) * 0.05
        items = [
            self._scene.addLine(0, 0, w, h, pen),
            self._scene.addLine(w, 0, 0, h, pen),
            self._scene.addEllipse(cx - radius, cy - radius, 2 * radius, 2 * radius, pen),
        ]
        for item in items:
            item.setZValue(10)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)   # don't block drag-to-pan
        self._crosshair_items = items

    def clear_image(self) -> None:
        self._item.setPixmap(QPixmap())
        self.has_image = False
        self._update_crosshair()

    def fit_to_window(self) -> None:
        self.fit = True
        if self.has_image:
            self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)
            self._zoom_changed()

    def actual_size(self) -> None:
        self.fit = False
        self.resetTransform()
        self._zoom_changed()

    def zoom(self, factor: float) -> None:
        self.fit = False
        self.scale(factor, factor)
        self._zoom_changed()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.fit:
            self.fit_to_window()


def build_zoom_toolbar(image_view: ImagePreviewView, label: QLabel | None = None) -> WrapLayout:
    """A row for the top-right corner of a preview: *label* (if given, stretched
    to the left) followed by Fit / 1:1 / + / − buttons wired to *image_view*."""
    row = WrapLayout()
    row.setSpacing(4)
    if label is not None:
        row.addWidget(label, 1)
    else:
        row.addStretch(1)
    for text, tip, slot in (
        ("Fit", "Fit the whole frame in the window.", image_view.fit_to_window),
        ("1:1", "Show the frame at actual size.", image_view.actual_size),
        ("+", "Zoom in.", lambda: image_view.zoom(1.25)),
        ("−", "Zoom out.", lambda: image_view.zoom(0.8)),
    ):
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setProperty("helpKey", {"+": "zoom in", "−": "zoom out"}.get(text, text))
        button.setFixedWidth(40)
        button.clicked.connect(slot)
        row.addWidget(button)
    return row
