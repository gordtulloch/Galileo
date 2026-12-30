# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The Library section's own submenu/settings pages and the Equipment section's device-category submenu."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ._common import EQUIPMENT_CATEGORIES, OPTIONS_SECTION, LIBRARY_ITEMS, QWidget
from ._widgets import _NavColumn
from galileo import features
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
        items = [item for item in LIBRARY_ITEMS if features.is_screen_enabled(item[0])]
        return self._build_submenu_page(
            items, {item_id: (lambda item_id=item_id: screens.page(item_id)) for item_id, _l, _i in items},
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

        layout.addWidget(secondary)
        layout.addWidget(device_stack, 1)

        # Connect only now that every device page exists, so that the Startup Sequence can order them (EQP-100).
        # The Guiding page is not one of them: it connects to PHD2 itself as it is built.
        if self._startup_autoconnect_allowed():
            self._autoconnect_in_order(skip=("guider",))

        return page
