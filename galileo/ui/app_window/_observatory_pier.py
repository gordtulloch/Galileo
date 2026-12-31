# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Top bar Observatory/Pier selection (load/create/switch) and the per-Pier pointing/tracking polling that follows a Pier switch."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from galileo.ui.qt_helpers import need
from typing import TYPE_CHECKING, Any

import logging

from galileo import features
from contextlib import nullcontext

from ._common import _new_form_layout, _NEW_OBSERVATORY_LABEL, _NEW_PIER_LABEL
from ._threads import _GeocodeThread, _MountPositionThread, _ResumeTrackingThread

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowObservatoryPierMixin:
    def _load_observatories(self: AppWindowState) -> None:
        """Populate the Observatory combo from persisted records (settings
        survive restarts — see galileo.observatory.list_observatories)."""
        from galileo.observatory import list_observatories

        combo = self._observatory_combo
        try:
            records = list_observatories()
        except Exception:
            logger.exception("Could not load saved Observatories")
            records = []

        combo.blockSignals(True)
        for record in records:
            self._observatories[record.name] = record
            combo.insertItem(combo.count() - 1, record.name)
        combo.blockSignals(False)

        if records:
            combo.setCurrentIndex(0)
            self._select_observatory(records[0])
        else:
            self._refresh_pier_combo()

    def _prompt_new_name(self: AppWindowState, title: str, label_text: str, initial: str = "") -> str | None:
        """Modal Name / OK / Cancel dialog used for New Pier and Edit Pier."""
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QLineEdit, QDialogButtonBox

        dialog = QDialog(self._window)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(label_text))
        name_edit = QLineEdit(initial)
        layout.addWidget(name_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        name_edit.setFocus()
        name_edit.selectAll()

        if dialog.exec() == QDialog.DialogCode.Accepted:
            name = name_edit.text().strip()
            return name or None
        return None

    def _prompt_new_observatory(self: AppWindowState, record: Any = None) -> dict | None:
        """Modal Name/Lat/Long/Elevation/Timezone/Physical Address/Owner/Notification dialog
        for New Observatory — or, given an existing *record*, Edit Observatory with its
        saved values filled in. Returns every ``ObservatoryRecord`` field, or None if cancelled."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (
            QDialog, QVBoxLayout, QLineEdit, QDoubleSpinBox, QDialogButtonBox, QComboBox,
            QHBoxLayout, QLabel, QPushButton,
        )

        dialog = QDialog(self._window)
        dialog.setWindowTitle("Edit Observatory" if record is not None else "New Observatory")
        outer = QVBoxLayout(dialog)
        form = _new_form_layout()
        outer.addLayout(form)

        name_edit = QLineEdit()
        form.addRow("Name", name_edit)

        lat_edit = QDoubleSpinBox()
        lat_edit.setRange(-90.0, 90.0)
        lat_edit.setDecimals(6)
        form.addRow("Latitude", lat_edit)

        long_edit = QDoubleSpinBox()
        long_edit.setRange(-180.0, 180.0)
        long_edit.setDecimals(6)
        form.addRow("Longitude", long_edit)

        elevation_edit = QDoubleSpinBox()
        elevation_edit.setRange(-500.0, 9000.0)
        elevation_edit.setDecimals(1)
        elevation_edit.setSuffix(" m")
        form.addRow("Elevation (m)", elevation_edit)

        # Country first, then only that country's zones (a full ~600-entry list is slow to
        # build). Editable so typing filters; a saved zone outside the list is kept as text.
        from galileo.timezones import countries, country_of_zone, zones_for_country

        country_combo = QComboBox()
        country_combo.setEditable(True)
        country_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        country_names = countries()
        for code, cname in sorted(country_names.items(), key=lambda kv: kv[1]):
            country_combo.addItem(cname, code)
        country_combo.setCurrentIndex(-1)
        need(country_combo.lineEdit()).setPlaceholderText("Type to find a country")
        form.addRow("Country", country_combo)

        tz_edit = QComboBox()
        tz_edit.setEditable(True)
        tz_edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        need(tz_edit.lineEdit()).setPlaceholderText("e.g. America/Toronto")

        def _fill_zones() -> None:
            idx = country_combo.findText(country_combo.currentText(), Qt.MatchFlag.MatchFixedString)
            if idx < 0:
                return
            tz_edit.clear()
            tz_edit.addItems(zones_for_country(country_combo.itemData(idx)))
            tz_edit.setCurrentIndex(0 if tz_edit.count() == 1 else -1)

        country_combo.activated.connect(lambda _i: _fill_zones())
        need(country_combo.lineEdit()).editingFinished.connect(_fill_zones)
        form.addRow("Timezone", tz_edit)

        address_edit = QLineEdit()
        address_edit.setPlaceholderText("Town, region, country - then Look Up")
        lookup_btn = QPushButton("Look Up")
        lookup_btn.setToolTip(
            "Find the latitude, longitude, elevation and timezone of this address (or, if it is empty, "
            "the Observatory's name) through Open-Meteo's geocoding service. Needs an internet connection.")
        lookup_btn.setProperty("helpKey", "look up")
        address_row = QHBoxLayout()
        address_row.addWidget(address_edit, 1)
        address_row.addWidget(lookup_btn)
        form.addRow("Physical Address", address_row)
        lookup_status = QLabel("")
        lookup_status.setObjectName("StatusHint")
        lookup_status.setWordWrap(True)
        form.addRow("", lookup_status)

        def apply_lookup(found: dict) -> None:
            lookup_btn.setEnabled(True)
            if not found:
                lookup_status.setText("Nothing found for that place (or no internet connection). "
                                      "Try just the town and region, or enter the coordinates by hand.")
                return
            lat_edit.setValue(found["latitude"])
            long_edit.setValue(found["longitude"])
            if found.get("elevation") is not None:
                elevation_edit.setValue(found["elevation"])
            zone = found.get("timezone") or ""
            code = country_of_zone(zone)
            if code in country_names:
                country_combo.setCurrentIndex(country_combo.findData(code))
                _fill_zones()
            tz_edit.setCurrentText(zone)
            lookup_status.setText(f"Found {found.get('name') or 'the place'}: {found['latitude']:.4f}, "
                                  f"{found['longitude']:.4f}, {zone}. Check it, then press OK.")

        def look_up() -> None:
            query = address_edit.text().strip() or name_edit.text().strip()
            if not query:
                lookup_status.setText("Enter an address (or the Observatory's name) to look up.")
                return
            lookup_btn.setEnabled(False)
            lookup_status.setText("Looking up...")
            thread = _GeocodeThread(query, dialog)
            thread.found.connect(apply_lookup, Qt.ConnectionType.QueuedConnection)
            thread.start()

        lookup_btn.clicked.connect(look_up)

        owner_edit = QLineEdit()
        form.addRow("Owner", owner_edit)

        notif_combo = QComboBox()
        notif_combo.addItems(["None", "Email", "Text", "Both"])

        email_edit = QLineEdit()
        email_edit.setPlaceholderText("e.g. observer@example.com")

        cell_edit = QLineEdit()
        cell_edit.setPlaceholderText("e.g. +1-555-555-5555")

        # Held back (PLUG-260): the rows are left out, and the unshown fields keep any saved values.
        if features.is_enabled("notifications"):
            form.addRow("Notification Type", notif_combo)
            form.addRow("Email Address", email_edit)
            form.addRow("Cell Number", cell_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        outer.addWidget(buttons)
        name_edit.setFocus()

        if record is not None:
            name_edit.setText(record.name or "")
            lat_edit.setValue(record.latitude or 0.0)
            long_edit.setValue(record.longitude or 0.0)
            elevation_edit.setValue(record.elevation_m or 0.0)
            saved_code = country_of_zone(record.timezone or "")
            if saved_code in country_names:
                country_combo.setCurrentIndex(country_combo.findData(saved_code))
                _fill_zones()
            tz_edit.setCurrentText(record.timezone or "")
            address_edit.setText(record.physical_address or "")
            owner_edit.setText(record.owner or "")
            notif_combo.setCurrentText(record.notification_type or "None")
            email_edit.setText(record.email_address or "")
            cell_edit.setText(record.cell_number or "")

        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        for lookup_thread in dialog.findChildren(_GeocodeThread):
            lookup_thread.wait(12000)       # never destroy the dialog under a running lookup
        if not accepted:
            return None
        name = name_edit.text().strip()
        if not name:
            return None
        notif_type = notif_combo.currentText()
        return {
            "name": name,
            "latitude": lat_edit.value(),
            "longitude": long_edit.value(),
            "elevation_m": elevation_edit.value(),
            "timezone": tz_edit.currentText().strip() or None,
            "physical_address": address_edit.text().strip() or None,
            "owner": owner_edit.text().strip() or None,
            "notification_type": notif_type if notif_type != "None" else None,
            "email_address": email_edit.text().strip() or None,
            "cell_number": cell_edit.text().strip() or None,
        }

    def _on_observatory_activated(self: AppWindowState, index: int) -> None:
        from galileo.observatory import create_observatory

        combo = self._observatory_combo
        if combo.itemText(index) == _NEW_OBSERVATORY_LABEL:
            fields = self._prompt_new_observatory()
            if fields and fields["name"] not in self._observatories:
                try:
                    observatory = create_observatory(**fields)
                except Exception:
                    logger.exception("Could not save new Observatory %r", fields["name"])
                    combo.setCurrentIndex(self._index_of_current_observatory(combo))
                    return
                self._observatories[observatory.name] = observatory
                combo.insertItem(combo.count() - 1, observatory.name)
                combo.setCurrentIndex(combo.count() - 2)
                self._select_observatory(observatory)
                # A new Observatory has no Piers yet, so nothing else would hand its site to the Star Atlas.
                refresh_star_atlas_site = getattr(self, "_star_atlas_refresh_site", None)
                if refresh_star_atlas_site is not None:
                    refresh_star_atlas_site()
                self._apply_horizon()
            else:
                combo.setCurrentIndex(self._index_of_current_observatory(combo))
        else:
            self._select_observatory(self._observatories[combo.itemText(index)])

    def _index_of_current_observatory(self: AppWindowState, combo) -> int:
        if self._current_observatory is None:
            return combo.count() - 1
        idx = combo.findText(self._current_observatory.name)
        return idx if idx >= 0 else combo.count() - 1

    def _on_edit_observatory_clicked(self: AppWindowState) -> None:
        """Pencil-button next to the Observatory selector: edit every saved field of
        the current Observatory, renaming it in the selector if the name changed."""
        from PySide6.QtWidgets import QMessageBox
        from galileo.observatory import update_observatory

        observatory = self._current_observatory
        if observatory is None:
            return
        fields = self._prompt_new_observatory(observatory)
        if not fields:
            return
        old_name = observatory.name
        if fields["name"] != old_name and fields["name"] in self._observatories:
            QMessageBox.warning(self._window, "Edit Observatory",
                                f"An Observatory named “{fields['name']}” already exists.")
            return
        try:
            update_observatory(observatory, **fields)
        except Exception:
            logger.exception("Could not save Observatory %r", old_name)
            QMessageBox.warning(self._window, "Edit Observatory", "Could not save this Observatory.")
            return

        if observatory.name != old_name:
            self._observatories.pop(old_name, None)
            self._observatories[observatory.name] = observatory
            combo = self._observatory_combo
            idx = combo.findText(old_name)
            if idx >= 0:
                combo.setItemText(idx, observatory.name)
        # Location and horizon feed the Star Atlas and the slew guard.
        refresh_star_atlas_site = getattr(self, "_star_atlas_refresh_site", None)
        if refresh_star_atlas_site is not None:
            refresh_star_atlas_site()
        self._apply_horizon()

    def _on_delete_observatory_clicked(self: AppWindowState) -> None:
        """Delete-button next to the Observatory selector: confirms, then
        permanently removes the current Observatory and every Pier under it
        (cascading at the schema level, see ``galileo.observatory.delete_observatory``)."""
        from PySide6.QtWidgets import QMessageBox
        from galileo.observatory import delete_observatory, list_piers

        observatory = self._current_observatory
        if observatory is None:
            return
        try:
            pier_count = len(list_piers(observatory))
        except Exception:
            pier_count = 0
        detail = f" and its {pier_count} Pier(s)" if pier_count else ""
        reply = QMessageBox.question(
            self._window, "Delete Observatory",
            f"Permanently delete Observatory “{observatory.name}”{detail}? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_observatory(observatory)
        except Exception:
            logger.exception("Could not delete Observatory %r", observatory.name)
            QMessageBox.warning(self._window, "Delete Observatory", "Could not delete this Observatory.")
            return

        self._observatories.pop(observatory.name, None)
        combo = self._observatory_combo
        idx = combo.findText(observatory.name)
        if idx >= 0:
            combo.blockSignals(True)
            combo.removeItem(idx)
            combo.blockSignals(False)
        self._current_observatory = None
        remaining = [combo.itemText(i) for i in range(combo.count()) if combo.itemText(i) != _NEW_OBSERVATORY_LABEL]
        if remaining:
            combo.setCurrentIndex(combo.findText(remaining[0]))
            self._select_observatory(self._observatories[remaining[0]])
        else:
            self._refresh_pier_combo()

    def _select_observatory(self: AppWindowState, observatory) -> None:
        self._current_observatory = observatory
        self._current_pier = None
        try:                                    # a headless engine starts on the Observatory last used (HEAD-140)
            from galileo.engine.config import remember_observatory
            remember_observatory(observatory.name)
        except Exception:
            logger.debug("Could not record the last Observatory", exc_info=True)
        self._refresh_pier_combo()

    def _refresh_pier_combo(self: AppWindowState) -> None:
        from galileo.observatory import list_piers

        combo = self._pier_combo
        combo.blockSignals(True)
        combo.clear()
        if self._current_observatory is not None:
            try:
                piers = list_piers(self._current_observatory)
            except Exception:
                logger.exception("Could not load saved Piers for Observatory %r", self._current_observatory.name)
                piers = []
            for pier in piers:
                combo.addItem(pier.name)
            combo.addItem(_NEW_PIER_LABEL)
            combo.setEnabled(True)
            if piers:
                combo.setCurrentIndex(0)
                self._current_pier = piers[0]
        else:
            combo.setEnabled(False)
        combo.blockSignals(False)
        self._on_pier_changed()

    def _on_pier_activated(self: AppWindowState, index: int) -> None:
        from galileo.observatory import create_pier, list_piers

        combo = self._pier_combo
        if combo.itemText(index) == _NEW_PIER_LABEL:
            name = self._prompt_new_name("New Pier", "Pier name:")
            existing = {p.name for p in list_piers(self._current_observatory)}
            if name and name not in existing:
                try:
                    pier = create_pier(self._current_observatory, name)
                except Exception:
                    logger.exception("Could not save new Pier %r", name)
                    combo.setCurrentIndex(self._index_of_current_pier(combo))
                    return
                combo.insertItem(combo.count() - 1, name)
                combo.setCurrentIndex(combo.count() - 2)
                self._current_pier = pier
            else:
                combo.setCurrentIndex(self._index_of_current_pier(combo))
                return
        else:
            self._current_pier = next(
                p for p in list_piers(self._current_observatory) if p.name == combo.itemText(index)
            )
        self._on_pier_changed()

    def _index_of_current_pier(self: AppWindowState, combo) -> int:
        if self._current_pier is None:
            return combo.count() - 1
        idx = combo.findText(self._current_pier.name)
        return idx if idx >= 0 else combo.count() - 1

    def _on_edit_pier_clicked(self: AppWindowState) -> None:
        """Pencil-button next to the Pier selector: rename the current Pier."""
        from PySide6.QtWidgets import QMessageBox
        from galileo.observatory import list_piers, rename_pier

        pier = self._current_pier
        if pier is None:
            return
        name = self._prompt_new_name("Edit Pier", "Pier name:", pier.name)
        if not name or name == pier.name:
            return
        if name in {p.name for p in list_piers(self._current_observatory)}:
            QMessageBox.warning(self._window, "Edit Pier", f"A Pier named “{name}” already exists.")
            return
        old_name = pier.name
        try:
            rename_pier(pier, name)
        except Exception:
            logger.exception("Could not rename Pier %r", old_name)
            QMessageBox.warning(self._window, "Edit Pier", "Could not save this Pier.")
            return
        combo = self._pier_combo
        idx = combo.findText(old_name)
        if idx >= 0:
            combo.setItemText(idx, name)

    def _on_delete_pier_clicked(self: AppWindowState) -> None:
        """Delete-button next to the Pier selector: confirms, then permanently
        removes the current Pier (its device configs/optical tubes/autofocus
        and solver settings cascade at the schema level, see
        ``galileo.observatory.delete_pier``)."""
        from PySide6.QtWidgets import QMessageBox
        from galileo.observatory import delete_pier

        pier = self._current_pier
        if pier is None:
            return
        reply = QMessageBox.question(
            self._window, "Delete Pier",
            f"Permanently delete Pier “{pier.name}”? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_pier(pier)
        except Exception:
            logger.exception("Could not delete Pier %r", pier.name)
            QMessageBox.warning(self._window, "Delete Pier", "Could not delete this Pier.")
            return

        self._current_pier = None
        self._refresh_pier_combo()

    def _startup_autoconnect_allowed(self: AppWindowState) -> bool:
        """Whether the Pier selected when Galileo started should auto-connect its
        configured devices — the top bar's "Connect on Startup" checkbox for that
        Pier. Only consulted by each Equipment page's very first auto-connect
        attempt, at page-build time (there is no other point at which "the app is
        starting up" is distinguishable from a user-initiated Pier switch, which
        always auto-connects regardless of this setting)."""
        return bool(getattr(self._current_pier, "connect_on_startup", True))

    #: While an ordered connect runs, the Startup Sequence number being connected (EQP-100); else ``None``.
    _connect_level: int | None = None
    _connect_orders: Mapping[tuple[str, str], int] = MappingProxyType({})
    #: Devices the screens have connected so far; an ordered connect pauses only after a number that added to it.
    _devices_connected: int = 0

    def _autoconnect_due(self: AppWindowState, category: str, slot: str = "primary") -> bool:
        """Whether a page with several device slots should connect *slot* now: always, except during an ordered
        connect, where only at the slot's own Startup Sequence number."""
        from galileo.observatory import DEFAULT_STARTUP_ORDER
        level = self._connect_level
        return level is None or self._connect_orders.get((category, slot), DEFAULT_STARTUP_ORDER) == level

    def _autoconnect_in_order(self: AppWindowState, run=None, skip: tuple[str, ...] = ()) -> None:
        """Run the Equipment pages' auto-connects for the current Pier by Startup Sequence, 1 first (EQP-100).
        *run* is called as ``run(page_id, autoconnect)`` in place of calling ``autoconnect()``."""
        from galileo.observatory import DEFAULT_STARTUP_ORDER, startup_orders
        from galileo.notices import connecting_devices
        from galileo.ui import startup_progress

        connectors = [(page_id, state["autoconnect"]) for page_id, state in self._device_pages.items()
                      if state.get("autoconnect") is not None and page_id not in skip]
        try:
            orders = startup_orders(self._current_pier)
        except Exception:
            logger.exception("Could not read the Startup Sequence; connecting in screen order")
            orders = {}
        levels = {}
        for page_id, _ in connectors:
            categories = ("weather", "safety_monitor") if page_id == "weather" else (page_id,)
            levels[page_id] = ({n for (category, _slot), n in orders.items() if category in categories}
                               or {DEFAULT_STARTUP_ORDER})
        self._connect_orders = orders
        with connecting_devices() as batch, startup_progress.single_line("Connecting devices…"):
            before = self._devices_connected
            self._connect_levels(connectors, levels, run)
            # The screens' own connects post no event, so the batch is told by the count.
            batch["connected"] = batch["connected"] or self._devices_connected > before
        if batch["connected"] and hasattr(self, "_window"):
            self._window.statusBar().showMessage("Connecting devices… complete.", 4000)

    def _connect_levels(self: AppWindowState, connectors: list, levels: dict, run) -> None:
        """The connects of :meth:`_autoconnect_in_order`, one Startup Sequence number after another."""
        from galileo import connect_status
        from galileo.observatory import startup_settle_s
        from ._parallel_connect import preconnect, release_unused

        settle = False
        try:
            for level in sorted(set().union(*levels.values())):
                if settle:
                    connect_status.run(connect_status.settle(startup_settle_s()))
                before = self._devices_connected
                self._connect_level = level
                preconnect(self, level)
                try:
                    for page_id, connect in connectors:
                        if level not in levels[page_id]:
                            continue
                        if run is None:
                            connect()
                        else:
                            run(page_id, connect)
                finally:
                    release_unused(self)
                settle = self._devices_connected > before
        finally:
            self._connect_level = None

    def open_control_panel_on_startup(self: AppWindowState) -> None:
        """Preload Equipment > Control Panel at start-up with the INDI server set up for the selected Pier
        (its own, else one saved on another Equipment page) and connect it. The screen shown stays the
        Dashboard. Does nothing when the Pier has no INDI server."""
        state = self._device_pages.get("aux")
        if state is None or self._current_pier is None:
            return
        try:
            from galileo.observatory import find_indi_server
            found = find_indi_server(self._current_pier)
        except Exception:
            logger.exception("Could not read the saved INDI server")
            return
        if found is None:
            return
        reload = state.get("reload")
        if reload is not None:
            reload()                    # fill the server field from the Pier's configuration
        if state.get("server") is None:
            auto = state.get("autoconnect")
            if auto is not None and self._startup_autoconnect_allowed():
                auto()

    def _pier_is_connected(self: AppWindowState) -> bool:
        """Whether any device registered for the current Pier is currently
        connected — decides whether the top bar shows Connect or Disconnect."""
        for state in self._device_pages.values():
            if state.get("observatory_scoped"):
                continue            # the Observatory's safety devices are not this Pier's
            is_connected = state.get("connected")
            if is_connected is not None and is_connected():
                return True
        return False

    def _pier_has_connected_devices(self: AppWindowState, pier) -> bool:
        """Whether *pier* — selected or not — has any live device connection. The Equipment pages
        keep each Pier's connections when another Pier is selected, so this reads the page's own
        record for that Pier (``adapter_for``), not the displayed state. Only reads dictionaries,
        so the Dashboard may call it from its worker thread."""
        from galileo.current_object import pier_key
        key = pier_key(pier)
        for state in list(self._device_pages.values()):
            adapter_for = state.get("adapter_for")
            if adapter_for is not None and adapter_for(key) is not None:
                return True
        return False

    def _connect_all_pier_devices(self: AppWindowState) -> None:
        """Top bar Connect button: attempt every registered Equipment page's
        auto-connect for the current Pier (skips any slot already connected,
        same as a Pier switch). Shows the same progress splash as a Pier switch,
        since each device connection blocks the UI."""
        from galileo.ui import startup_progress

        pier_name = self._current_pier.name if self._current_pier is not None else None
        window_shown = bool(getattr(self._window, "isVisible", lambda: False)())
        connectors = [(page_id, state["autoconnect"]) for page_id, state in self._device_pages.items()
                      if state.get("autoconnect") is not None]
        progress = startup_progress.transient_progress(len(connectors) + 1) if window_shown else nullcontext(False)
        with progress:
            startup_progress.report(f"Connecting Pier {pier_name}" if pier_name else "Connecting Pier")
            def announce(page_id: str, connect) -> None:
                startup_progress.report(f"Connecting {page_id} devices")
                connect()

            self._autoconnect_in_order(announce)
        self._adopt_held_devices()
        self._refresh_pier_connect_controls()

    def _adopt_held_devices(self: AppWindowState) -> None:
        """Make the device service hold what the screens connected for the current Pier, so the Control Surface (the
        phone) sees it without a separate connect."""
        if self._current_pier is None:
            return
        from galileo import desktop_devices
        try:
            desktop_devices.adopt_held(self._current_pier, self._device_pages,
                                       getattr(self, "_camera_backends", None))
        except Exception:
            logger.exception("Could not hand the connected devices to the device service")

    def _disconnect_all_pier_devices(self: AppWindowState) -> None:
        """Top bar Disconnect button: tear down every registered Equipment
        page's live connection for the current Pier."""
        for state in self._device_pages.values():
            if state.get("observatory_scoped"):
                continue            # shared with the Observatory's other Piers; has its own Disconnect
            disconnect = state.get("disconnect")
            if disconnect is not None:
                disconnect()
        self._refresh_pier_connect_controls()

    def _refresh_pier_connect_controls(self: AppWindowState) -> None:
        """Sync the top bar's "Connect on Startup" checkbox and Connect/Disconnect
        button to the current Pier — called on every Pier switch, after a bulk
        connect/disconnect, and on a short timer so a connection made or dropped
        elsewhere (a per-device panel, a Save-triggered auto-connect) still shows."""
        pier = self._current_pier
        check = self._pier_connect_startup_check
        check.blockSignals(True)
        check.setChecked(bool(getattr(pier, "connect_on_startup", True)))
        check.blockSignals(False)
        check.setEnabled(pier is not None)

        self._adopt_held_devices()
        for state in self._device_pages.values():
            sync = state.get("sync_connect")
            if sync is not None:
                sync()

        btn = self._pier_connect_btn
        btn.setEnabled(pier is not None)
        btn.setText("Disconnect" if self._pier_is_connected() else "Connect")
        self._pier_autoconfigure_btn.setEnabled(pier is not None)

    def _on_pier_connect_startup_toggled(self: AppWindowState, checked: bool) -> None:
        if self._current_pier is None:
            return
        from galileo.observatory import set_pier_connect_on_startup
        try:
            set_pier_connect_on_startup(self._current_pier, checked)
        except Exception:
            logger.exception("Could not save Connect on Startup for Pier %r", self._current_pier.name)

    def _on_pier_connect_clicked(self: AppWindowState) -> None:
        if self._current_pier is None:
            return
        if self._pier_is_connected():
            self._disconnect_all_pier_devices()
        else:
            self._connect_all_pier_devices()

    def _on_pier_changed(self: AppWindowState) -> None:
        """Reload every built Equipment page's fields for the newly selected
        Pier, then re-attempt each page's auto-connect (currently the Camera
        and Focuser pages') for it. Reload happens for all pages first so a
        page that auto-connects never does so against another page's stale
        fields.

        Every step is timed and the total logged, slowest steps first, since
        a Pier switch blocks the UI until the last device has connected."""
        import time

        from ._assistant_dialog import hide_assistants_on_pier_change, refresh_assistant_buttons
        from galileo.current_object import pier_key
        from galileo.notices import set_selected_pier
        set_selected_pier(pier_key(self._current_pier))      # NOTE-080: before this Pier's devices connect
        hide_assistants_on_pier_change(self)
        refresh_assistant_buttons(self)

        self._observatory_edit_btn.setEnabled(self._current_observatory is not None)
        self._observatory_delete_btn.setEnabled(self._current_observatory is not None)
        self._pier_edit_btn.setEnabled(self._current_pier is not None)
        self._pier_delete_btn.setEnabled(self._current_pier is not None)

        from galileo.ui import startup_progress

        pier_name = self._current_pier.name if self._current_pier is not None else None
        window_shown = bool(getattr(self._window, "isVisible", lambda: False)())
        autoconnect_count = sum(1 for s in self._device_pages.values() if s.get("autoconnect") is not None)
        total = len(self._device_pages) + autoconnect_count + 10
        timings: list[tuple[str, float]] = []

        def timed(label: str, fn, message: str | None = None) -> None:
            startup_progress.report(message or label)
            start = time.perf_counter()
            try:
                fn()
            finally:
                timings.append((label, time.perf_counter() - start))

        switch_start = time.perf_counter()
        # The progress splash pumps the Qt event loop, so periodic timers (mount limit guard, pointing
        # poll) would otherwise fire mid-switch against half-reloaded pages and create worker QThreads
        # re-entrantly (access violation in the faulthandler log). They check this flag and skip.
        self._pier_switching = True
        try:
            # A switch blocks the UI until the last device has connected, so show the same progress splash as
            # start-up (a no-op when start-up's own is already up, or before the window is shown).
            progress = startup_progress.transient_progress(total) if window_shown else nullcontext(False)
            with progress:
                startup_progress.report(f"Switching to Pier {pier_name}" if pier_name else "Switching Pier")
                for page_id, state in self._device_pages.items():
                    timed(f"{page_id} reload", state["reload"], f"Loading {page_id} settings")
                self._autoconnect_in_order(lambda page_id, autoconnect: timed(
                    f"{page_id} autoconnect", autoconnect, f"Connecting {page_id} devices"))
                timed("optics combo", self._refresh_optics_combo, "Selecting optical train")
                # Auto-connects above pushed the optics before the combo settled on this
                # Pier's tube; re-send now that the active tube is the new Pier's.
                timed("push optics to devices", self._push_context_to_devices, "Sending optics to devices")
                timed("camera combo", self._refresh_camera_combo, "Selecting camera")
                timed("camera imaging defaults", self._apply_camera_imaging_defaults, "Applying camera defaults")
                timed("imaging filters", self._refresh_imaging_filters, "Loading filters")
                timed("dark masters", self._refresh_dark_availability, "Looking for dark masters")
                timed("current object", self._refresh_current_object, "Restoring current target")
                refresh_star_atlas_site = getattr(self, "_star_atlas_refresh_site", None)
                if refresh_star_atlas_site is not None:
                    timed("star atlas site", refresh_star_atlas_site, "Updating star atlas site")
                timed("horizon", self._apply_horizon, "Applying horizon")
                for refresh_name in ("_focus_settings_refresh", "_solve_settings_refresh"):
                    refresh = getattr(self, refresh_name, None)
                    if refresh is not None:
                        timed(refresh_name.strip("_").replace("_", " "), refresh)
        finally:
            self._pier_switching = False
        self._log_pier_switch_timings(time.perf_counter() - switch_start, timings)
        self._refresh_pier_connect_controls()

    def _notice_pier_names(self: AppWindowState) -> set[str]:
        """What the selected Pier is called in a notice (its key or its name), for the pop-up filter (NOTE-080)."""
        from galileo.current_object import pier_key

        pier = self._current_pier
        return set() if pier is None else {str(pier_key(pier)), str(pier.name)}

    def _log_pier_switch_timings(self: AppWindowState, total: float, timings: list[tuple[str, float]]) -> None:
        """Log how long a Pier switch took, with its steps slowest first (steps
        under 10 ms are left out of the INFO line and only logged at DEBUG)."""
        pier_name = self._current_pier.name if self._current_pier is not None else None
        ranked = sorted(timings, key=lambda t: t[1], reverse=True)
        notable = ", ".join(f"{label} {secs:.2f}s" for label, secs in ranked if secs >= 0.01)
        logger.info("Pier switch to %r took %.2fs: %s", pier_name, total, notable or "no step over 10 ms")
        for label, secs in ranked:
            logger.debug("Pier switch step %s: %.4fs", label, secs)

    def _apply_horizon(self: AppWindowState) -> None:
        """Load the current Observatory's horizon obstruction table and hand it to
        everything that uses it: the Star Atlas shading, the Options > Star Atlas
        table, and the slew guard the mount adapters consult (together with the
        site, and the Options > Planning switch)."""
        from galileo.core.slew_guard import get_slew_guard, set_slew_guard_enabled
        from galileo.current_object import pier_key
        from galileo.observatory import list_horizon_points
        from galileo.planning.settings import load_planning_settings
        from galileo.planning.visibility import HorizonProfile

        observatory = getattr(self, "_current_observatory", None)
        points: list = []
        if observatory is not None:
            try:
                points = list_horizon_points(observatory)
            except Exception:
                logger.exception("Could not load the horizon obstructions for Observatory %r", observatory.name)
        horizon = HorizonProfile(points) if points else None

        # Per-Pier: this Observatory's horizon/site belongs to whichever Pier is
        # current, not to every mount adapter everywhere — two Piers in different
        # Observatories must not share one guard. "Do not slew where obstructed"
        # is a single app-wide setting though, so it applies to every Pier's guard.
        set_slew_guard_enabled(bool(load_planning_settings()["block_obstructed_slews"]))
        guard = get_slew_guard(pier_key(self._current_pier))
        guard.horizon = horizon
        guard.latitude = getattr(observatory, "latitude", None)
        guard.longitude = getattr(observatory, "longitude", None)

        set_atlas_horizon = getattr(self, "_star_atlas_set_horizon", None)
        if set_atlas_horizon is not None:
            set_atlas_horizon(horizon)
        refresh_table = getattr(self, "_horizon_table_refresh", None)
        if refresh_table is not None:
            refresh_table(points)

    def pier_markers(self: AppWindowState) -> list:
        """A telescope reticle for each Pier in the current Observatory (SKYMAP-090).

        A Pier whose mount Galileo has read reports where it is actually pointing, so its reticle
        moves across the sky as it slews; its current object is shown as the target it is heading
        for. A Pier with no reading falls back to its current object's position, labelled as the
        target rather than the telescope. Only the selected Pier's mount is connected at a time
        (the Equipment pages reconnect on every Pier change), so the other Piers normally show
        their target alone."""
        from galileo.current_object import get_current_objects, pier_key
        from galileo.observatory import list_piers

        if self._current_observatory is None:
            return []
        try:
            piers = list_piers(self._current_observatory)
        except Exception:
            logger.exception("Could not load the Piers for the Star Atlas markers")
            return []

        objects = get_current_objects()
        current_id = getattr(self._current_pier, "id", None)
        fov = self._current_pier_fov()
        markers = []
        for pier in piers:
            target = objects.get(pier)
            target_point = {"ra_deg": target.ra_deg, "dec_deg": target.dec_deg} if target is not None else None
            pointing = self._pier_pointing.get(pier_key(pier))
            if pointing is not None:
                label = f"{pier.name} → {target.name}" if target is not None else pier.name
                if pointing.get("slewing"):
                    label += " (slewing)"
                markers.append({"ra_deg": pointing["ra_deg"], "dec_deg": pointing["dec_deg"],
                                "label": label, "slewing": bool(pointing.get("slewing")),
                                "target": target_point})
            elif target_point is not None:
                markers.append({**target_point, "label": f"{pier.name} → {target.name if target is not None else '?'}", "slewing": False})
            else:
                continue
            if fov is not None and pier.id == current_id:
                markers[-1]["fov"] = fov     # only the current Pier's train is known (SKYMAP-050)
        return markers

    def atlas_current_objects(self: AppWindowState) -> list[dict]:
        """The current object of each Pier in the current Observatory, as Star Atlas object dicts, so the Atlas plots
        what was chosen with Select on Search or What's Up Tonight (or by a click) whatever its catalog (SKYMAP-130)."""
        from galileo.current_object import get_current_objects
        from galileo.observatory import list_piers

        if self._current_observatory is None:
            return []
        try:
            piers = list_piers(self._current_observatory)
        except Exception:
            logger.exception("Could not load the Piers for the Star Atlas current objects")
            return []
        objects = get_current_objects()
        out = []
        for pier in piers:
            cur = objects.get(pier)
            if cur is not None:
                out.append({"name": cur.name, "designation": cur.designation, "type": cur.kind or "Other",
                            "ra_deg": cur.ra_deg, "dec_deg": cur.dec_deg})
        return out

    def _current_pier_fov(self: AppWindowState) -> dict | None:
        """The current Pier's field of view, from the Imaging tab's active optical tube and camera
        (the same ``FramingAssistant`` geometry the Framing dialog uses, FRAME-010), or ``None`` while
        either is not configured enough to know it."""
        from galileo.planning.framing import FramingAssistant

        try:
            tube = self.active_optical_tube()
            if tube is None or not getattr(tube, "focal_length_mm", None):
                return None
            profile = self._imaging_optical_profile()
            camera = profile["piers"][0]["optical_trains"][0]["camera"]
            if not all(camera.get(key) for key in ("sensor_width_px", "sensor_height_px", "pixel_size_um")):
                return None
            fov = FramingAssistant.from_profile(profile).compute_fov()
        except Exception:
            logger.exception("Could not work out the field of view for the Star Atlas")
            return None
        return {"width_deg": fov.width_deg, "height_deg": fov.height_deg, "rotation_deg": 0.0}

    def _poll_pier_pointing(self: AppWindowState, on_done=None) -> None:
        """Read the connected mount's position off the Qt UI thread and remember it for the Star
        Atlas reticles (SKYMAP-090). One poll at a time; a mount that can't be read is forgotten,
        so its reticle falls back to the Pier's target rather than freezing where it last was."""
        from galileo.current_object import pier_key

        if getattr(self, "_pier_switching", False):     # pages are mid-reload; the next poll will do
            return
        mount = (self._device_pages.get("mount") or {}).get("adapter")
        key = pier_key(self._current_pier)
        if mount is None or key is None:
            if self._pier_pointing.pop(key, None) is not None and on_done is not None:
                on_done()
            return
        if self._pier_poll_threads.get(key) is not None:
            return

        def done(status) -> None:
            pointing = None
            if status:
                ra_hours, dec = status.get("right_ascension"), status.get("declination")
                if ra_hours is not None and dec is not None:
                    from galileo.platesolve import mount_frame_to_j2000
                    ra_deg, dec_deg = mount_frame_to_j2000(ra_hours * 15.0, dec, status.get("equatorial_system"))
                    pointing = {"ra_deg": ra_deg, "dec_deg": dec_deg, "slewing": bool(status.get("slewing")),
                                "at_park": bool(status.get("at_park"))}
            if pointing is None:
                self._pier_pointing.pop(key, None)
            else:
                self._pier_pointing[key] = pointing
            if on_done is not None:
                on_done()

        from PySide6.QtCore import Qt
        # Explicitly queued: `done` and `finished` touch widgets and Qt objects, so they must run on
        # the UI thread, never on the worker that emits `position`.
        thread = _MountPositionThread(mount, self._window)
        thread.position.connect(done, Qt.ConnectionType.QueuedConnection)

        def finished() -> None:
            # Release the thread only once run() has really returned — `done` fires
            # while it is still unwinding, and dropping it then can destroy a live QThread.
            self._pier_poll_threads.pop(key, None)
            thread.deleteLater()

        thread.finished.connect(finished, Qt.ConnectionType.QueuedConnection)
        self._pier_poll_threads[key] = thread
        thread.start()

    def _track_when_slew_finishes(self: AppWindowState, mount, target=None, pier=None, then=None) -> None:
        """Once the slew that was just started finishes, track at the rate the target needs
        (EQP-MNT-050) — solar for the Sun, lunar for the Moon, sidereal for everything else.

        Waiting for a slew can take minutes, so it happens on a worker thread. With no *target*
        given (the Mount page's own coordinate slews, which name nothing) the Pier's current
        object stands in, since that is what the user last said they were working on. *pier*
        identifies which Pier this slew belongs to (defaults to whichever is current when
        called) so a second Pier's slew doesn't have to wait for this one's tracking-resume. *then*,
        if given, is called on the UI thread once the mount has settled and tracking is on (not
        if it never settled) — Goto and Centre uses it to start the plate solve."""
        from galileo.current_object import pier_key

        if mount is None:
            return
        pier = pier if pier is not None else self._current_pier
        key = pier_key(pier)
        if self._tracking_threads.get(key) is not None:
            return          # this Pier's slew already has one waiting; the later one wins by finishing later
        target = target if target is not None else self.current_object()

        def done(rate: str) -> None:
            self._tracking_threads.pop(key, None)
            if rate:
                self._window.statusBar().showMessage(f"Slew finished — tracking at the {rate} rate.", 5000)
                if then is not None:
                    then()

        def failed(message: str) -> None:
            self._tracking_threads.pop(key, None)
            logger.error("Could not start tracking after the slew: %s", message)
            self._window.statusBar().showMessage("Slew finished, but tracking could not be started — see log.", 8000)

        from PySide6.QtCore import Qt
        thread = _ResumeTrackingThread(mount, target, self._window)
        thread.done.connect(done, Qt.ConnectionType.QueuedConnection)
        thread.failed.connect(failed, Qt.ConnectionType.QueuedConnection)
        self._tracking_threads[key] = thread
        thread.start()
