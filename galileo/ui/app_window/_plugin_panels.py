# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Plugin panels on Equipment pages, rebuilt when plugins are installed, updated or removed (PLUG-190)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from galileo.ui.help import SCREEN_PROPERTY

if TYPE_CHECKING:
    from ._state import AppWindowState

logger = logging.getLogger(__name__)


class AppWindowPluginPanelsMixin:
    def _on_equipment_panels(self: AppWindowState, category: str, rebuild: Callable[[list[Any]], None]) -> None:
        """Call *rebuild* with the plugin panels of *category* now, and again whenever they change."""
        if not hasattr(self, "_equipment_panel_slots"):
            self._equipment_panel_slots: list[list[Any]] = []
        slot: list[Any] = [category, None, rebuild]     # category, plugins shown, rebuild
        self._equipment_panel_slots.append(slot)
        self._sync_equipment_panels()

    def _sync_equipment_panels(self: AppWindowState) -> None:
        pm = getattr(self, "_plugin_manager", None)
        if pm is None:
            return
        for slot in getattr(self, "_equipment_panel_slots", []):
            category, shown, rebuild = slot
            panels = pm.get_ui_registry().get_equipment_panels(category)
            plugins = [panel.plugin for panel in panels]
            if shown is not None and len(shown) == len(plugins) and all(a is b for a, b in zip(shown, plugins, strict=True)):
                continue                                # unrelated plugin change: keep what is on screen
            slot[1] = plugins
            rebuild(panels)

    def _equipment_plugin_page(self: AppWindowState, panel: Any) -> Any:
        """One plugin's panel. Its controls are documented in the plugin's own help file: the property
        is set rather than calling ``tag_help_screen``, which would add a second "?" button."""
        from galileo import help as help_content

        page = self._build_plugin_page(panel.plugin, panel.label)
        screen = f"plugin.{panel.plugin.name}"
        if help_content.load(screen) is not None:
            page.setProperty(SCREEN_PROPERTY, screen)
        return page

    def _equipment_panel_box(self: AppWindowState, category: str) -> Any:
        """A widget holding the plugin panels of *category* one under another; hidden when there are none."""
        from PySide6.QtWidgets import QVBoxLayout, QWidget

        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)

        def rebuild(panels: list[Any]) -> None:
            while column.count():
                item = column.takeAt(0)
                old = item.widget() if item is not None else None
                if old is not None:
                    old.setParent(None)
                    old.deleteLater()
            for panel in panels:
                column.addWidget(self._equipment_plugin_page(panel))
            box.setVisible(bool(panels))

        self._on_equipment_panels(category, rebuild)
        return box
