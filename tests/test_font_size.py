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
