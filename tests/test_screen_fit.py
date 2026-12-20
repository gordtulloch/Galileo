# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Windows stay within the screen (``galileo.ui.screen_fit``), built offscreen."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.mark.requirement("TC-UI-040")
@pytest.mark.priority("P2")
def test_window_and_dialog_never_exceed_the_screen(app):
    """UI-040: a layout wider and taller than the screen must not push a window past it."""
    from galileo.ui.screen_fit import install_screen_fit

    available = app.primaryScreen().availableGeometry()
    window = QtWidgets.QMainWindow()
    wide = QtWidgets.QWidget()
    wide.setMinimumSize(available.width() * 2, available.height() * 2)
    central = QtWidgets.QWidget()
    QtWidgets.QVBoxLayout(central).addWidget(wide)
    window.setCentralWidget(central)
    install_screen_fit(window)
    dialog = QtWidgets.QDialog(window)
    dialog.resize(available.width() * 2, available.height() * 2)
    try:
        window.resize(available.width() * 2, available.height() * 2)
        window.show()
        dialog.show()
        app.processEvents()
        for shown in (window, dialog):
            assert shown.width() <= available.width()
            assert shown.height() <= available.height()
    finally:
        dialog.close()
        window.close()


def test_long_selector_text_does_not_set_the_minimum_width(app):
    from galileo.ui.screen_fit import ElidedComboBox

    combo = ElidedComboBox()
    combo.addItem("A very long equipment name " * 10)
    holder = QtWidgets.QWidget()
    QtWidgets.QHBoxLayout(holder).addWidget(combo)

    assert holder.minimumSizeHint().width() < 150
    assert combo.sizeHint().width() > 500          # the full name when there is room
    assert combo.toolTip() == combo.currentText()
    holder.resize(120, 40)
    holder.grab()                                  # paints the truncated text


@pytest.mark.requirement("TC-UI-040")
@pytest.mark.priority("P2")
def test_input_fields_narrow_with_the_window(app):
    """UI-040: fields must not hold a window wide; a width set by the code is kept."""
    from galileo.ui.screen_fit import install_screen_fit

    window = QtWidgets.QMainWindow()
    install_screen_fit(window)
    combo, line, spin, fixed = (QtWidgets.QComboBox(), QtWidgets.QLineEdit(), QtWidgets.QDoubleSpinBox(),
                                QtWidgets.QComboBox())
    combo.addItem("A very long equipment name " * 10)
    fixed.setFixedWidth(200)
    for widget in (combo, line, spin, fixed):
        widget.ensurePolished()

    assert (combo.minimumWidth(), line.minimumWidth(), spin.minimumWidth()) == (60, 60, 60)
    assert fixed.minimumWidth() == 200
    assert combo.sizeHint().width() > 500      # the full width when there is room
    assert spin.findChild(QtWidgets.QLineEdit).minimumWidth() == 0


@pytest.mark.requirement("TC-UI-040")
@pytest.mark.priority("P2")
def test_button_row_wraps_when_too_narrow(app):
    """UI-040: a row of controls takes further lines instead of holding the window wide."""
    from galileo.ui.screen_fit import WrapLayout

    holder = QtWidgets.QWidget()
    row = WrapLayout(holder)
    buttons = [QtWidgets.QPushButton(f"Button number {i}") for i in range(6)]
    for button in buttons[:5]:
        row.addWidget(button)
    row.addStretch(1)
    row.addWidget(buttons[5])
    one = buttons[0].sizeHint().width()

    assert holder.minimumSizeHint().width() < 2 * one
    wide, narrow = 10 * one, int(2.5 * one)
    assert row.heightForWidth(narrow) > 2 * row.heightForWidth(wide)

    holder.resize(wide, 200)
    holder.show()
    app.processEvents()
    assert len({b.y() for b in buttons}) == 1
    assert buttons[5].geometry().right() >= wide - 20          # the stretch still pushes it right
    holder.resize(narrow, row.heightForWidth(narrow))
    app.processEvents()
    assert len({b.y() for b in buttons}) >= 3
    assert all(b.geometry().right() < narrow for b in buttons)
    holder.close()
