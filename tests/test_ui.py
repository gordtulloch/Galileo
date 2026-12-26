# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""UI — Customization & Theming (TC-UI-010 … TC-UI-030)."""

import pytest


# ---------------------------------------------------------------------------
# TC-UI-010
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-UI-010")
@pytest.mark.priority("P2")
def test_tc_ui_010_light_and_dark_theme():
    """UI-010: Provide at least a light and a dark color theme, selectable by the user."""
    theme_mod = pytest.importorskip("galileo.ui.theme")
    mgr = theme_mod.ThemeManager()

    assert theme_mod.Theme.LIGHT in mgr.available_themes()
    assert theme_mod.Theme.DARK in mgr.available_themes()

    mgr.set_theme(theme_mod.Theme.DARK)
    assert mgr.current_theme == theme_mod.Theme.DARK

    mgr.set_theme(theme_mod.Theme.LIGHT)
    assert mgr.current_theme == theme_mod.Theme.LIGHT


@pytest.mark.requirement("TC-UI-010")
@pytest.mark.priority("P2")
def test_tc_ui_010_stylesheet_font_sizes_are_in_points_not_pixels():
    """UI-010: Themes size fonts in points — a pixel-only font reports pointSize() == -1, which Qt 6's
    Windows 11 style then feeds to QFont::setPointSize when it builds a combo-box popup, printing
    "QFont::setPointSize: Point size <= 0 (-1)" to the console."""
    import re

    theme_mod = pytest.importorskip("galileo.ui.theme")
    mgr = theme_mod.ThemeManager()
    for theme in (theme_mod.Theme.DARK, theme_mod.Theme.LIGHT, theme_mod.Theme.RED):
        mgr.set_theme(theme)
        sheet = mgr.stylesheet()
        assert re.search(r"font-size:\s*[\d.]+pt", sheet), "expected the theme to size fonts in points"
        assert not re.search(r"font-size:\s*[\d.]+px", sheet)


# ---------------------------------------------------------------------------
# TC-UI-011
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-UI-011")
@pytest.mark.priority("P2")
def test_tc_ui_011_red_night_vision_theme_selectable():
    """UI-011: Provide a red night-vision color theme, selectable by the user."""
    theme_mod = pytest.importorskip("galileo.ui.theme")
    mgr = theme_mod.ThemeManager()

    assert theme_mod.Theme.RED in mgr.available_themes()

    mgr.set_theme(theme_mod.Theme.RED)
    assert mgr.current_theme == theme_mod.Theme.RED


@pytest.mark.requirement("TC-UI-011")
@pytest.mark.priority("P2")
def test_tc_ui_011_red_theme_has_no_green_or_blue_channel():
    """UI-011: The red theme's tokens (and its accent) carry no green/blue component,
    so nothing rendered under it can reset a dark-adapted eye."""
    import re

    theme_mod = pytest.importorskip("galileo.ui.theme")
    mgr = theme_mod.ThemeManager()
    mgr.set_accent_color("#1E90FF")  # a deliberately non-red accent preference
    mgr.set_theme(theme_mod.Theme.RED)

    for token, value in mgr.palette().items():
        m = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", value)
        assert m, f"palette token {token!r} is not a hex color: {value!r}"
        assert m.group(2) == "00" and m.group(3) == "00", (
            f"palette token {token!r} = {value!r} has a non-zero green/blue component"
        )

    accent = mgr.accent_color
    m = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", accent)
    assert m, f"accent is not a hex color: {accent!r}"
    assert m.group(2) == "00" and m.group(3) == "00", (
        f"red theme accent {accent!r} has a non-zero green/blue component "
        "-- the user's saved accent preference must not leak through"
    )


# ---------------------------------------------------------------------------
# TC-UI-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-UI-020")
@pytest.mark.priority("P2")
def test_tc_ui_020_imaging_tab_panel_layout_persisted(settings_db):
    """UI-020: Allow imaging-tab panel arrangement to be customized and persisted across restarts."""
    theme_mod = pytest.importorskip("galileo.ui.theme")
    layout_mgr = theme_mod.LayoutManager()

    layout = {
        "histogram": {"position": "bottom-left", "visible": True},
        "stats": {"position": "right", "visible": True},
        "preview": {"position": "center", "visible": True},
    }
    layout_mgr.save_layout("imaging", layout)

    layout_mgr2 = theme_mod.LayoutManager()
    loaded = layout_mgr2.load_layout("imaging")
    assert loaded["histogram"]["position"] == "bottom-left"
    assert loaded["preview"]["position"] == "center"


@pytest.mark.requirement("TC-UI-020")
@pytest.mark.priority("P2")
def test_tc_ui_020_layout_model_show_hide_reorder_reset(settings_db):
    """UI-020: the imaging-tab layout model hides, reorders and resets panels, and a saved
    layout is restored by a fresh store (as at start-up)."""
    from galileo.ui.imaging_layout import DEFAULT_ORDER, ImagingLayout, ImagingLayoutStore

    layout = ImagingLayout()
    assert layout.is_default()
    layout.set_visible("progress", False)
    assert layout.move("progress", -10) and layout.order[0] == "progress"
    assert not layout.move("progress", -1)
    store = ImagingLayoutStore()
    store.save(layout)

    restored = ImagingLayoutStore().load()
    assert restored.order == layout.order and not restored.is_visible("progress")
    restored.reset()
    assert restored.order == list(DEFAULT_ORDER) and restored.is_default()


@pytest.mark.requirement("TC-UI-020")
@pytest.mark.priority("P2")
def test_tc_ui_020_layout_ignores_corrupt_saved_data(tmp_path):
    """UI-020: unknown/duplicate/malformed saved entries are dropped and new panels appended."""
    from galileo.ui.imaging_layout import DEFAULT_ORDER, ImagingLayout, ImagingLayoutStore

    layout = ImagingLayout.from_dict({"order": ["progress", "progress", "bogus", 3, "view"], "hidden": ["x", "view"]})
    assert layout.order[:2] == ["progress", "view"]
    assert sorted(layout.order) == sorted(DEFAULT_ORDER)
    assert layout.hidden == {"view"}
    assert ImagingLayout.from_dict("junk").is_default()
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert ImagingLayoutStore(tmp_path / "bad.json").load().is_default()


# ---------------------------------------------------------------------------
# TC-UI-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-UI-030")
@pytest.mark.priority("P3")
def test_tc_ui_030_accent_color_customization():
    """UI-030: Allow accent-color customization within a theme."""
    theme_mod = pytest.importorskip("galileo.ui.theme")
    mgr = theme_mod.ThemeManager()
    mgr.set_accent_color("#1E90FF")  # Dodger Blue
    assert mgr.accent_color == "#1E90FF"

    mgr.set_accent_color("#FF6347")  # Tomato
    assert mgr.accent_color == "#FF6347"


@pytest.mark.requirement("TC-UI-010")
@pytest.mark.priority("P2")
def test_tc_ui_010_library_screen_built_outside_the_window_shows_the_background():
    """UI-010: a Library screen, built before it is inside the window, still takes the window's theme —
    it must not keep a solid grey background over the background picture."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from galileo.ui.library.pages import _LazyPage
    from galileo.ui.theme import BackgroundStack, Theme, ThemeManager

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    previous = app.styleSheet()
    try:
        manager = ThemeManager()
        app.setStyleSheet(manager.stylesheet())
        screen = QtWidgets.QWidget()           # parentless and already styled, as the real screens are
        screen.ensurePolished()
        screen.grab()

        class Screens:
            def widget(self, item_id):
                return screen

        stack = BackgroundStack(manager)
        stack.setObjectName("PrimaryStack")
        page = _LazyPage(Screens(), "sessions")
        stack.addWidget(page)
        stack.resize(400, 300)
        page.fill()
        shot = stack.grab().toImage()

        solid = manager.palette()["bg"]
        samples = {shot.pixelColor(x, y).name() for x in range(50, 350, 25) for y in range(50, 250, 25)}
        assert manager.current_theme == Theme.DARK
        assert samples != {solid}, "the screen is painted solid over the background picture"
    finally:
        app.setStyleSheet(previous)


@pytest.mark.requirement("TC-UI-010")
@pytest.mark.priority("P2")
def test_tc_ui_010_theme_change_restores_the_event_filters():
    """UI-010: the app-wide event filters stand aside while every widget is restyled, then are back."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton

    from galileo.ui import theme as theme_mod
    from galileo.ui.screen_fit import install_screen_fit

    qapp = QApplication.instance() or QApplication([])
    window = QMainWindow()
    install_screen_fit(window)
    mgr = theme_mod.ThemeManager()
    mgr.set_theme(theme_mod.Theme.DARK)
    removed, installed = [], []
    original_remove, original_install = qapp.removeEventFilter, qapp.installEventFilter
    qapp.removeEventFilter = lambda f: (removed.append(f), original_remove(f))
    qapp.installEventFilter = lambda f: (installed.append(f), original_install(f))
    try:
        button = QPushButton("Go", window)
        mgr.set_theme(theme_mod.Theme.LIGHT)
    finally:
        del qapp.removeEventFilter, qapp.installEventFilter
    assert {qapp._galileo_button_painter, qapp._galileo_screen_fit} <= set(removed)
    assert set(removed) == set(installed)
    button.deleteLater()

