# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""UI theming — light/dark themes and panel layout persistence (UI-010 … UI-030)."""

from __future__ import annotations

import colorsys
import logging
from enum import StrEnum
from pathlib import Path

logger = logging.getLogger(__name__)


class Theme(StrEnum):
    LIGHT = "light"
    DARK = "dark"
    RED = "red"
    SYSTEM = "system"


# Palette tokens for the light and dark themes, kept in one place so Galileo's
# shell reads consistently across every page (UI-010). Accent is
# user-customizable (UI-030); everything else is fixed per theme.
#
# Theme.RED is a night-vision theme for use at the eyepiece/laptop under a dark
# sky: every token below uses only the red channel (green/blue held at 0x00),
# since red light doesn't reset eyes that have dark-adapted, while any stray
# white/blue/green pixel would (UI-011). Keep every hex value in this palette
# in "#RR0000" form for that reason -- don't add a token here with a non-zero
# green or blue component.
_PALETTE = {
    Theme.DARK: {
        "bg": "#263238",
        "surface": "#2a2c31",
        "surface_alt": "#1c2126",
        "border": "#37474f",
        "text": "#d7dadd",
        "text_dim": "#8a949c",
        "text_bright": "#ffffff",
    },
    Theme.LIGHT: {
        "bg": "#eef1f3",
        "surface": "#e2e6e9",
        "surface_alt": "#d3d8db",
        "border": "#b7bec3",
        "text": "#20262a",
        "text_dim": "#5b656b",
        "text_bright": "#000000",
    },
    Theme.RED: {
        "bg": "#0a0000",
        "surface": "#140000",
        "surface_alt": "#050000",
        "border": "#400000",
        "text": "#a30000",
        "text_dim": "#600000",
        "text_bright": "#ff0000",
    },
}

# Fixed accent for Theme.RED -- forced regardless of the user's saved accent
# preference (UI-030), since a user-picked accent (e.g. the default teal) is
# very likely to contain green/blue and would defeat the night-vision theme's
# purpose. Same "#RR0000" constraint as the palette above.
_NIGHT_VISION_ACCENT = "#c00000"


def _make_button_painter(manager: ThemeManager):
    """Build an application event filter that paints push buttons as right-leaning parallelograms.

    Qt stylesheets cannot express a skewed shape, so the buttons are painted by hand. The fill is a
    shade darker than the button's normal theme background (accent for ``AccentButton``). Flat
    buttons and buttons whose own stylesheet sets a background/border keep their native look.
    """
    from PySide6.QtCore import QEvent, QObject, QPointF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
    from PySide6.QtWidgets import QPushButton, QStyle, QStyleOptionButton

    class _ParallelogramButtons(QObject):
        def eventFilter(self, obj, event):
            if event.type() != QEvent.Type.Paint or not isinstance(obj, QPushButton):
                return False
            if obj.isFlat():
                return False
            own = obj.styleSheet()
            if "background" in own or "border" in own:
                return False
            self._paint(obj)
            return True

        @staticmethod
        def _paint(btn) -> None:
            pal = manager.palette()
            accent = QColor(manager.accent_color)
            is_accent = btn.objectName() == "AccentButton"
            base = accent if is_accent else QColor(pal["surface_alt"])
            fill = base.darker(125)
            if btn.isDown():
                fill = fill.darker(120)
            elif btn.isChecked():
                fill = accent.darker(125)
            elif btn.underMouse() and btn.isEnabled():
                fill = fill.lighter(112)
            border = accent if (btn.underMouse() and btn.isEnabled()) else QColor(pal["border"])
            text = QColor(pal["text_bright"] if is_accent else pal["text"])
            if not btn.isEnabled():
                fill = fill.darker(115) if not is_accent else fill
                text = QColor(pal["text_dim"])

            w, h = btn.width(), btn.height()
            skew = min(h * 0.25, w * 0.2)
            poly = QPolygonF([QPointF(skew, 0.5), QPointF(w - 0.5, 0.5),
                              QPointF(w - skew, h - 0.5), QPointF(0.5, h - 0.5)])
            painter = QPainter(btn)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(fill)
            painter.setPen(Qt.PenStyle.NoPen if is_accent else QPen(border, 1))
            painter.drawPolygon(poly)

            opt = QStyleOptionButton()
            opt.initFrom(btn)
            opt.text = btn.text()
            opt.icon = btn.icon()
            opt.iconSize = btn.iconSize()
            opt.features = QStyleOptionButton.ButtonFeature.None_
            opt.state |= QStyle.StateFlag.State_Raised
            opt.palette.setColor(opt.palette.ColorRole.ButtonText, text)
            opt.palette.setColor(opt.palette.ColorRole.WindowText, text)
            font = painter.font()
            font.setBold(font.bold() or is_accent)
            painter.setFont(font)
            opt.rect = btn.rect().adjusted(int(skew / 2), 0, -int(skew / 2), 0)
            btn.style().drawControl(QStyle.ControlElement.CE_PushButtonLabel, opt, painter, btn)
            painter.end()

    return _ParallelogramButtons()


class ThemeManager:
    """Manages application-wide theme and accent colour (UI-010, UI-030)."""

    def __init__(self) -> None:
        self._theme = Theme.DARK
        self._accent_color = "#12877b"  # default teal
        self._button_painter = None

    def available_themes(self) -> list[Theme]:
        return [Theme.LIGHT, Theme.DARK, Theme.RED]

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._apply()

    @property
    def current_theme(self) -> Theme:
        return self._theme

    def set_accent_color(self, hex_color: str) -> None:
        self._accent_color = hex_color
        self._apply()

    @property
    def accent_color(self) -> str:
        """Effective accent colour for the current theme.

        Theme.RED forces `_NIGHT_VISION_ACCENT` here regardless of the saved
        preference; every caller (stylesheet, sidebar icons, histogram accent)
        reads this property rather than the raw preference, so nothing on
        screen can show a non-red accent while night-vision mode is active.
        """
        if self._theme == Theme.RED:
            return _NIGHT_VISION_ACCENT
        return self._accent_color

    def palette(self) -> dict:
        """Return the colour tokens for the current theme (SYSTEM resolves to DARK)."""
        return _PALETTE[self._theme if self._theme in _PALETTE else Theme.DARK]

    def block_tint_rgb(self, hue_deg: int) -> tuple[int, int, int]:
        """An (r, g, b) tint for a session block's colour identity (*hue_deg*,
        0-359), blended lightly into this theme's own surface tone (UI-010)
        rather than an independently bright/saturated colour — so a block
        reads as a subtle variation on whichever theme is active instead of a
        jarring, oversaturated tile. The hue itself is the caller's fixed
        per-block-type identity (see ``galileo.ui.sessions._BLOCK_HUES``); this
        method only decides how strongly, and how safely, to show it.

        Theme.RED (night vision, UI-011) is special-cased to vary intensity
        only, on the red channel alone -- consistent with that theme's own
        palette above, no token here may carry a non-zero green/blue
        component regardless of *hue_deg*.
        """
        surface = self.palette()["surface_alt"]
        r0, g0, b0 = (int(surface[i:i + 2], 16) for i in (1, 3, 5))
        if self._theme == Theme.RED:
            spread = int((hue_deg / 359.0) * 90)
            return (max(r0, min(255, r0 + 40 + spread)), 0, 0)
        _, _, surface_v = colorsys.rgb_to_hsv(r0 / 255, g0 / 255, b0 / 255)
        tint_v = min(1.0, surface_v + 0.35)
        tr, tg, tb = colorsys.hsv_to_rgb(hue_deg / 359.0, 0.45, tint_v)
        mix = 0.55  # how much of the block's hue identity shows through the theme's surface tone
        return (
            round(r0 * (1 - mix) + tr * 255 * mix),
            round(g0 * (1 - mix) + tg * 255 * mix),
            round(b0 * (1 - mix) + tb * 255 * mix),
        )

    def _arrow_images(self, color: str) -> dict[str, str]:
        """Render up/down arrow PNGs for spin boxes and return ``{"up": path, "down": path}``.

        Styling a spin box's border in a stylesheet makes Qt drop its native arrows, so the
        arrows must be supplied as images. Returns ``{}`` when Qt/a ``QApplication`` isn't available.
        """
        try:
            from PySide6.QtCore import Qt, QPointF
            from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap, QPolygonF
            if QGuiApplication.instance() is None:
                return {}
            from galileo.platform import get_cache_dir
            folder = get_cache_dir() / "theme"
            folder.mkdir(parents=True, exist_ok=True)
            paths: dict[str, str] = {}
            for name, tip, base in (("up", 2.0, 8.0), ("down", 8.0, 2.0)):
                path = folder / f"spin_{name}_{color.lstrip('#')}.png"
                pix = QPixmap(10, 10)
                pix.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pix)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(color))
                painter.drawPolygon(QPolygonF([QPointF(5, tip), QPointF(1, base), QPointF(9, base)]))
                painter.end()
                pix.save(str(path))
                paths[name] = path.as_posix()
            return paths
        except Exception:
            return {}

    def stylesheet(self) -> str:
        """Build the Qt stylesheet for the current theme + accent colour."""
        p = self.palette()
        accent = self.accent_color
        arrows = self._arrow_images(p['text'])
        spin_arrows = ""
        if arrows:
            spin_arrows = f"""
        QSpinBox::up-button, QDoubleSpinBox::up-button {{
            subcontrol-origin: border; subcontrol-position: top right; width: 16px;
            border-left: 1px solid {p['border']};
        }}
        QSpinBox::down-button, QDoubleSpinBox::down-button {{
            subcontrol-origin: border; subcontrol-position: bottom right; width: 16px;
            border-left: 1px solid {p['border']};
        }}
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({arrows['up']}); width: 10px; height: 10px; }}
        QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({arrows['down']}); width: 10px; height: 10px; }}
        """
        return f"""
        QWidget {{
            background: {p['bg']};
            color: {p['text']};
            font-size: 9pt;
            selection-background-color: {accent};
        }}
        QMainWindow, QStackedWidget, QWidget#ContentArea, QWidget#EquipmentPage, QWidget#SubmenuPage {{
            background: {p['bg']};
        }}
        QWidget#Sidebar, QWidget#SecondarySidebar {{
            background: {p['surface']};
        }}
        QWidget#Sidebar {{ border-right: 1px solid {p['border']}; }}
        QWidget#SecondarySidebar {{ border-right: 1px solid {p['border']}; }}
        QWidget#CriteriaPanel {{ border-right: 1px solid {p['border']}; }}
        QWidget#TopBar {{
            background: {p['surface']};
            border-bottom: 1px solid {p['border']};
        }}
        QPlainTextEdit#LogPane {{
            background: {p['surface_alt']};
            color: {p['text_dim']};
            border: 1px solid {p['border']};
            border-radius: 3px;
        }}
        QLabel#CriteriaHeading {{
            font-size: 10.5pt;
            font-weight: 600;
            color: {p['text_bright']};
        }}
        QToolButton#NavButton {{
            background: transparent;
            border: none;
            border-left: 3px solid transparent;
            color: {p['text_dim']};
            padding: 10px 2px 8px 2px;
        }}
        QToolButton#NavButton:hover {{
            color: {p['text_bright']};
            background: rgba(255, 255, 255, 15);
        }}
        QToolButton#NavButton:checked {{
            color: {accent};
            border-left: 3px solid {accent};
            background: rgba(255, 255, 255, 8);
        }}
        QToolButton#SecondaryNavButton {{
            background: transparent;
            border: none;
            border-left: 3px solid transparent;
            color: {p['text_dim']};
            padding: 8px 2px 6px 2px;
        }}
        QToolButton#SecondaryNavButton:hover {{
            color: {p['text_bright']};
            background: rgba(255, 255, 255, 12);
        }}
        QToolButton#SecondaryNavButton:checked {{
            color: {accent};
            border-left: 3px solid {accent};
            background: rgba(255, 255, 255, 6);
        }}
        QLabel#PageTitle {{
            font-size: 15.75pt;
            font-weight: 600;
            color: {p['text_bright']};
        }}
        QLabel#PageSubtitle {{
            color: {p['text_dim']};
        }}
        QStatusBar#StatusBar {{
            background: {p['surface']};
            color: {p['text_dim']};
            border-top: 1px solid {p['border']};
        }}
        QPushButton {{
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            border-radius: 3px;
            padding: 5px 12px;
        }}
        QPushButton:hover {{ border-color: {accent}; }}
        QPushButton#AccentButton {{
            background: {accent};
            color: {p['text_bright']};
            border: none;
            font-weight: 600;
        }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            border-radius: 3px;
            padding: 3px 6px;
        }}
        {spin_arrows}
        QRadioButton::indicator {{
            width: 12px;
            height: 12px;
            border-radius: 7px;
            border: 1px solid {p['text_dim']};
            background: {p['surface_alt']};
        }}
        QRadioButton::indicator:checked {{
            border-color: {accent};
            background: qradialgradient(cx: 0.5, cy: 0.5, radius: 0.5, fx: 0.5, fy: 0.5,
                stop: 0 {accent}, stop: 0.5 {accent}, stop: 0.6 {p['surface_alt']}, stop: 1 {p['surface_alt']});
        }}
        QFrame#DeviceSlotPanel {{
            border: 1px solid {p['border']};
            border-radius: 4px;
            background: {p['surface']};
        }}
        QTabWidget::pane {{ border: 1px solid {p['border']}; }}
        QTabBar::tab:selected {{ background: {accent}; color: {p['text_bright']}; }}
        QScrollBar:vertical {{
            background: {p['bg']};
            width: 10px;
        }}
        QScrollBar::handle:vertical {{
            background: {p['border']};
            border-radius: 4px;
            min-height: 24px;
        }}
        QToolTip {{
            background: {p['surface']};
            color: {p['text']};
            border: 1px solid {p['border']};
        }}
        """

    def _apply(self) -> None:
        """Apply theme to the Qt application stylesheet (no-op when Qt unavailable)."""
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is None:
                return
            app.setStyleSheet(self.stylesheet())
            if getattr(app, "_galileo_button_painter", None) is None:
                app._galileo_button_painter = _make_button_painter(self)
                app.installEventFilter(app._galileo_button_painter)
            from PySide6.QtWidgets import QPushButton
            for widget in app.allWidgets():
                if isinstance(widget, QPushButton):
                    widget.update()  # item views shadow update() with an index overload
        except ImportError:
            pass


class LayoutManager:
    """Persists imaging-tab panel layouts across restarts (UI-020), in the shared database.

    Layouts are ``app_settings`` rows (namespace ``panel_layouts``, one key per panel id). With no
    database available they are still held in memory for the session. *legacy_path* is an old
    ``panel_layouts.json`` to import once (default: the one in the config folder); it is renamed
    ``*.migrated`` afterwards.
    """

    NAMESPACE = "panel_layouts"

    def __init__(self, legacy_path: Path | str | None = None) -> None:
        self._legacy_path = Path(legacy_path) if legacy_path else None
        self._data: dict = {}
        self._load()

    def save_layout(self, panel_id: str, layout: dict) -> None:
        from galileo.settings_store import set_setting
        self._data[panel_id] = layout
        set_setting(self.NAMESPACE, panel_id, layout)

    def load_layout(self, panel_id: str) -> dict:
        return dict(self._data.get(panel_id, {}))

    def _load(self) -> None:
        from galileo.settings_store import import_legacy_json, load_with_legacy
        if self._legacy_path is not None:
            self._data = import_legacy_json(self.NAMESPACE, self._legacy_path)
        else:
            self._data = load_with_legacy(self.NAMESPACE, "panel_layouts.json")
