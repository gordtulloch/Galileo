# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Options > General font size (UI-040), built offscreen."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def database(tmp_path):
    from galileo.library.database import db, init_db
    from galileo.ui import fonts

    init_db(tmp_path / "font_size.db")
    fonts.load()
    yield fonts
    fonts.reset()
    db.close()


@pytest.mark.requirement("TC-UI-040")
@pytest.mark.priority("P2")
def test_tc_ui_040_font_size_is_saved_and_styles_the_interface(database):
    """UI-040: the user can set the text size, and it persists."""
    from galileo.ui.theme import ThemeManager

    fonts = database
    assert fonts.size() == fonts.default_size()

    assert fonts.set_size(15)
    fonts.load()                                   # as at the next start
    assert fonts.size() == 15
    assert "font-size: 15pt;" in ThemeManager().stylesheet()
    assert fonts.taller(42) > 42
    assert fonts.nav_width() > 74

    fonts.set_size(99)
    assert fonts.size() == fonts.MAXIMUM
    fonts.reset()
    fonts.load()
    assert fonts.size() == fonts.default_size()


@pytest.mark.requirement("TC-UI-040")
@pytest.mark.priority("P2")
def test_tc_ui_040_font_size_applies_once_the_box_settles(database):
    """UI-040: there is no Submit button; the screens are redrawn once the value stops changing."""
    from unittest.mock import MagicMock

    from PySide6 import QtCore

    from galileo.ui.app_window import AppWindow

    fonts = database
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = MagicMock()
    page = AppWindow._build_general_settings_page(window)
    spin = page.findChild(QtWidgets.QSpinBox)
    buttons = {b.text(): b for b in page.findChildren(QtWidgets.QPushButton)}
    assert set(buttons) == {"Reset to default"}

    def settle():
        timer = page.findChild(QtCore.QTimer)
        assert timer.isActive()
        timer.stop()
        timer.timeout.emit()

    spin.setValue(fonts.default_size() + 4)
    spin.setValue(fonts.default_size() + 5)
    assert fonts.size() == fonts.default_size()
    window._apply_font_size.assert_not_called()

    settle()
    assert fonts.size() == fonts.default_size() + 5
    window._apply_font_size.assert_called_once_with()

    buttons["Reset to default"].click()
    settle()
    assert fonts.size() == fonts.default_size()
    assert app is not None
