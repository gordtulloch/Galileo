# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Portrait / landscape page layout shared by the Imaging, Focus and Solve screens (IMG-120).

By default a page lays itself out for the shape of the frame it is showing: a portrait frame gets
a full-height column about a third of the page wide, with everything else beside it. A button on
the preview's Fit row switches to the other layout; switching back to the frame's own shape resumes
following it. The page supplies the function that actually rearranges its widgets; this module
holds the decision and the button.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QPushButton, QWidget

from galileo.ui.imaging import LANDSCAPE, PORTRAIT, frame_orientation

_UNLIMITED_WIDTH = 16777215   # QWIDGETSIZE_MAX


def orientation_button() -> QPushButton:
    """The Portrait / Landscape toggle; label it with :func:`label_orientation_button`."""
    button = QPushButton()
    button.setProperty("helpKey", "portrait / landscape")
    return button


def label_orientation_button(button: QPushButton, orientation: str) -> None:
    """Name the button for the layout it switches to from *orientation*."""
    other = "Landscape" if orientation == PORTRAIT else "Portrait"
    button.setText(other)
    button.setToolTip(f"Switch to the {other.lower()} layout. By default the layout follows the shape of the frame.")


def toggled_override(orientation: str, detected: str) -> str | None:
    """The manual override after a click: the other layout, or ``None`` (follow the frame) when that
    is the frame's own shape."""
    other = LANDSCAPE if orientation == PORTRAIT else PORTRAIT
    return None if other == detected else other


class FrameLayoutChoice:
    """The orientation a page should use, and the button that overrides it."""

    def __init__(self, page: QWidget, image_column: QWidget, apply: Callable[[str], None]) -> None:
        self._apply = apply
        self.detected = LANDSCAPE
        self.manual: str | None = None
        self._applied: str | None = None
        self.button = orientation_button()
        label_orientation_button(self.button, self.orientation)
        self.button.clicked.connect(lambda _checked=False: self.toggle())
        self._page, self._image_column = page, image_column

    @property
    def orientation(self) -> str:
        return self.manual or self.detected

    def toggle(self) -> None:
        self.manual = toggled_override(self.orientation, self.detected)
        self.refresh()

    def set_frame(self, data) -> None:
        """Follow the shape of *data* (an image array); ``None`` leaves the layout as it is."""
        if data is None:
            return
        self.detected = frame_orientation(data)
        self.refresh()

    def refresh(self) -> None:
        orientation = self.orientation
        if orientation != self._applied:
            self._applied = orientation
            label_orientation_button(self.button, orientation)
            self._apply(orientation)
        self.fit_width()

    def fit_width(self) -> None:
        """Portrait: the image column is a third of the page's width. The page calls this from its
        ``resizeEvent``; it is also run after every layout change."""
        if self.orientation == PORTRAIT:
            self._image_column.setFixedWidth(max(1, self._page.width() // 3))
        else:
            self._image_column.setMinimumWidth(0)
            self._image_column.setMaximumWidth(_UNLIMITED_WIDTH)
