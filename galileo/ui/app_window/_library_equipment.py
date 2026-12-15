# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The Library section's own submenu/settings pages and the Equipment section's device-category submenu."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ._common import EQUIPMENT_CATEGORIES, OPTIONS_SECTION, LIBRARY_ITEMS, QWidget
from ._widgets import _NavColumn
from galileo.ui.help import tag_help_screen

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowLibraryEquipmentMixin:
    def _build_library_page(self: AppWindowState) -> QWidget:
        """Library section: Images, Sessions, Calibration, Masters, Mappings, Dedup and Cloud — see
        ``galileo.ui.library.pages``. The screens read the whole catalog, so
        they are only built when the section is first opened."""
        from galileo.ui.library.pages import LibraryScreens

        screens = LibraryScreens(on_configure=self._open_library_settings)
        self._library_screens = screens
        return self._build_submenu_page(
            LIBRARY_ITEMS, {item_id: (lambda item_id=item_id: screens.page(item_id)) for item_id, _l, _i in LIBRARY_ITEMS},
            help_prefix="library")

    def _build_library_settings_page(self: AppWindowState) -> QWidget:
        """Options > Library: repository folders, cloud, compression, telescope
        credentials and the rest of ``library.ini`` — see
        ``galileo.ui.library.config_widget``."""
        from galileo.ui.library.config_widget import ConfigWidget
        return ConfigWidget()

    def _open_library_settings(self: AppWindowState) -> None:
        """Jump to Options > Library (e.g. from the Cloud page's Configure button)."""
        self._primary_nav.select(OPTIONS_SECTION[0])
        self._options_page._secondary_nav.select("library")

    def _build_equipment_page(self: AppWindowState) -> QWidget:
        from PySide6.QtWidgets import QWidget, QHBoxLayout, QStackedWidget

        page = QWidget()
        page.setObjectName("EquipmentPage")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        device_stack = QStackedWidget()
        device_pages = {}
        for cat_id, label, _icon in EQUIPMENT_CATEGORIES:
            if cat_id == "camera":
                page_widget = self._build_camera_page()
            elif cat_id == "focuser":
                page_widget = self._build_focuser_page()
            elif cat_id == "mount":
                page_widget = self._build_mount_page()
            elif cat_id == "filter_wheel":
                page_widget = self._build_filter_wheel_page()
            elif cat_id == "rotator":
                page_widget = self._build_rotator_page()
            elif cat_id == "flat_panel":
                page_widget = self._build_flat_panel_page()
            elif cat_id == "optics":
                page_widget = self._build_optics_page()
            elif cat_id == "aux":
                page_widget = self._build_aux_page()
            elif cat_id == "switch":
                page_widget = self._build_switch_page(label)
            elif cat_id == "weather":
                page_widget = self._build_weather_page()
            elif cat_id == "dome":
                page_widget = self._build_dome_page()
            else:
                page_widget = self._build_device_config_page(cat_id, label)
            tag_help_screen(page_widget, f"equipment.{cat_id}")
            device_pages[cat_id] = device_stack.addWidget(page_widget)

        secondary = _NavColumn(
            object_name="SecondarySidebar",
            button_object_name="SecondaryNavButton",
            items=EQUIPMENT_CATEGORIES,
            bottom_items=[],
            icon_size=20,
            button_min_height=52,
            accent=self._theme.accent_color,
            dim_color=self._theme.palette()["text_dim"],
            on_select=lambda cat_id: device_stack.setCurrentIndex(device_pages[cat_id]),
        )
        self._nav_columns.append(secondary)
        self._equipment_nav = secondary
        device_stack.setCurrentIndex(device_pages["camera"])

        def refresh_control_panel_button() -> None:
            """Show Control Panel only when the selected Pier has an INDI server configured or a plugin adds a tab
            to it: the page browses an INDI server, so otherwise there is nothing for it to show."""
            has_indi = False
            try:
                # A plugin with a tab on this page (INDI Server) must stay reachable with no INDI device yet:
                # it is how a user installs the server in the first place.
                pm = getattr(self, "_plugin_manager", None)
                has_indi = bool(pm is not None and pm.get_ui_registry().get_equipment_panels("aux"))
            except Exception:
                logger.exception("Could not check for Control Panel plugin tabs")
            if not has_indi and self._current_pier is not None:
                try:
                    from galileo.observatory import find_indi_server
                    has_indi = find_indi_server(self._current_pier) is not None
                except Exception:
                    logger.exception("Could not check for a configured INDI server")
            (secondary.show_item if has_indi else secondary.hide_item)("aux")
            if not has_indi and device_stack.currentIndex() == device_pages["aux"]:
                secondary.select("camera")

        self._refresh_control_panel_button = refresh_control_panel_button
        # Saving a device on another Equipment page can add the first INDI server, so look again whenever
        # the Equipment screen comes into view as well as on a Pier change.
        from PySide6.QtCore import QEvent, QObject

        class _ShowWatcher(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Show:
                    refresh_control_panel_button()
                return False

        watcher = _ShowWatcher(page)
        page.installEventFilter(watcher)
        refresh_control_panel_button()

        layout.addWidget(secondary)
        layout.addWidget(device_stack, 1)

        return page
