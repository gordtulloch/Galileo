# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Equipment > Focuser device-category page."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging

from ._autosave import install_autosave
from ._common import make_startup_order_spin
from galileo.observatory import startup_order_of
from ._threads import _CallThread, poll_status
from ._common import _new_form_layout, _when_visible, _DEFAULT_PORTS, QWidget, ServerEdit, apply_session_connection, share_session_connection
from galileo.focuser_settings import (
    MODE_ABSOLUTE, MODE_PULSE, MODES, PULSE_MIDDLE, PULSE_RANGE_MAX, FocuserSettings,
)
import contextlib
from galileo.desktop_devices import PierAdapters
from galileo.device_ops import FAILED, DeviceOps, scan_devices
from galileo.focuser_ops import (
    FocuserOps, clear_travel_limits, describe_status, log_transitions, set_travel_limit,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowFocuserPageMixin:
    def _build_focuser_page(self: AppWindowState) -> QWidget:
        """Focuser device-category page: one shared Driver/Server/Port
        connection plus any number of independently configured focuser
        panels (a telescope can expose more than one focuser). Each panel is
        its own live status screen — Is Moving/Is Settling, Max Increment,
        Max Step, Position (current/target), Temperature Compensation, and
        Temperature — refreshed on a timer once connected, mirroring the
        Camera page's shared-connection/scroll-area/scan-to-log pattern."""
        from PySide6.QtWidgets import (
            QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QTableWidget,
            QComboBox, QSpinBox, QPushButton, QCheckBox, QHeaderView,
            QScrollArea, QMessageBox,
        )
        from PySide6.QtCore import Qt, QTimer

        page = QWidget()
        page.setObjectName("FocuserPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        heading_row = QHBoxLayout()
        heading = QLabel("Focuser")
        heading.setObjectName("PageTitle")
        heading_row.addWidget(heading)
        add_focuser_btn = QPushButton("+")
        add_focuser_btn.setObjectName("AccentButton")
        add_focuser_btn.setFixedWidth(28)
        add_focuser_btn.setProperty("helpKey", "add another device")
        add_focuser_btn.setToolTip("Add another focuser sharing this connection.")
        heading_row.addWidget(add_focuser_btn)
        heading_row.addStretch(1)
        layout.addLayout(heading_row)

        # --- shared connection row (one Driver/Server/Port for every panel) -
        table = QTableWidget(1, 4)
        table.setHorizontalHeaderLabels(["Driver", "Server", "Port", ""])
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.setMaximumHeight(70)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)

        driver_combo = QComboBox()
        driver_combo.addItems(["Alpaca", "INDI"])
        table.setCellWidget(0, 0, driver_combo)

        server_edit = ServerEdit()
        server_edit.setPlaceholderText("FQDN or IP, e.g. seestar.local or 192.168.1.50")
        server_edit.setMaxLength(40)
        table.setCellWidget(0, 1, server_edit)

        port_spin = QSpinBox()
        port_spin.setRange(1, 65535)
        port_spin.setValue(_DEFAULT_PORTS["Alpaca"])
        port_spin.setToolTip(
            "Alpaca has no single standard port — 32323 for a Seestar's "
            "Alpaca bridge, 11111 for ASCOM Remote/simulators, or whatever "
            "your device's own driver documents."
        )

        def _apply_default_port(driver_name: str) -> None:
            port_spin.setValue(_DEFAULT_PORTS.get(driver_name, _DEFAULT_PORTS["Alpaca"]))

        driver_combo.currentTextChanged.connect(_apply_default_port)
        share_session_connection(self, driver_combo, server_edit, port_spin)
        table.setCellWidget(0, 2, port_spin)

        scan_btn = QPushButton("Scan")
        scan_btn.setObjectName("AccentButton")
        table.setCellWidget(0, 3, scan_btn)

        layout.addWidget(table)

        # --- N independent focuser panels, sharing the connection above ----
        panels: list[dict] = []
        # This Pier's connected focusers, by slot (see _slot_for_index below),
        # persisting across a Pier switch — panel["adapter"] is just "whichever
        # Pier is displayed right now"'s adapter for that slot.
        from galileo.core.devices import DeviceCategory as _Category
        adapters_by_pier = PierAdapters(_Category.FOCUSER, nested=True)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        panels_container = QWidget()
        panels_layout = QVBoxLayout(panels_container)
        panels_layout.setContentsMargins(0, 0, 0, 0)
        panels_layout.setSpacing(10)
        panels_layout.addStretch(1)
        scroll_area.setWidget(panels_container)
        layout.addWidget(scroll_area, 1)

        def _build_focuser_panel(removable: bool) -> dict:
            frame = QFrame()
            frame.setObjectName("DeviceSlotPanel")
            outer = QVBoxLayout(frame)

            header = QHBoxLayout()
            title_label = QLabel()
            title_label.setObjectName("CriteriaHeading")
            header.addWidget(title_label)
            header.addStretch(1)
            connect_btn = QPushButton("Connect")
            header.addWidget(connect_btn)
            remove_btn = None
            if removable:
                remove_btn = QPushButton("Remove")
                header.addWidget(remove_btn)
            outer.addLayout(header)

            form = _new_form_layout()
            outer.addLayout(form)

            device_combo = QComboBox()
            device_combo.setEditable(True)
            device_combo.addItem("")
            form.addRow("Device", device_combo)
            startup_spin = make_startup_order_spin()
            form.addRow("Startup Sequence", startup_spin)

            driver_info_row, apply_driver_info = self._build_driver_info_row()
            form.addRow(driver_info_row)

            # Absolute: the driver reports and accepts positions. Pulse: it can only run its motor
            # for N ms, so Galileo keeps the position itself (see galileo.focuser_settings).
            mode_combo = QComboBox()
            mode_combo.addItems(list(MODES))
            mode_combo.setToolTip(
                "Absolute: the focuser reports and accepts positions. Pulse: the focuser can only be run "
                "for a number of milliseconds, so Galileo tracks its position itself."
            )
            form.addRow("Mode", mode_combo)

            # Rows below are only shown in Pulse mode.
            pulse_widgets: list = []

            def _pulse_only_row(label: str, field) -> None:
                label_widget = QLabel(label)
                form.addRow(label_widget, field)
                pulse_widgets.extend([label_widget, field])

            pulse_note = QLabel(
                "A pulse focuser cannot report where it is. Before first use, move it by hand (or with "
                "the Focus screen's In/Out buttons) to the middle of its travel, then press Reset to "
                "middle. Galileo remembers the position from then on, including across restarts."
            )
            pulse_note.setWordWrap(True)

            reset_middle_btn = QPushButton(f"Reset to middle ({PULSE_MIDDLE})")
            reset_middle_btn.setToolTip(
                "Confirm the focuser is at the middle of its travel and set Galileo's position to "
                f"{PULSE_MIDDLE} (the middle of the 0–{PULSE_RANGE_MAX} pulse range)."
            )
            reset_middle_btn.setProperty("helpKey", "reset to middle")
            pulse_setup = QWidget()
            pulse_setup_layout = QVBoxLayout(pulse_setup)
            pulse_setup_layout.setContentsMargins(0, 0, 0, 0)
            pulse_setup_layout.addWidget(pulse_note)
            pulse_setup_layout.addWidget(reset_middle_btn, 0, Qt.AlignmentFlag.AlignLeft)
            _pulse_only_row("Pulse set-up", pulse_setup)

            is_moving_value = QLabel("—")
            form.addRow("Is Moving", is_moving_value)

            is_settling_value = QLabel("—")
            form.addRow("Is Settling", is_settling_value)

            max_increment_value = QLabel("—")
            form.addRow("Max Increment", max_increment_value)

            max_step_value = QLabel("—")
            form.addRow("Max Step", max_step_value)

            position_value = QLabel("—")
            form.addRow("Position (current)", position_value)

            target_row = QHBoxLayout()
            target_position = QSpinBox()
            target_position.setRange(0, 1_000_000)
            target_row.addWidget(target_position, 1)
            move_btn = QPushButton("Move")
            target_row.addWidget(move_btn)
            form.addRow("Position (target)", target_row)

            # Guard-rails against the physical stops: move the focuser to each end of its safe
            # travel and press the matching Set; moves are then kept between the two.
            travel_min_row = QHBoxLayout()
            travel_min_value = QLabel("—")
            travel_min_row.addWidget(travel_min_value, 1)
            travel_min_btn = QPushButton("Set Min")
            travel_min_btn.setToolTip("Remember the focuser's current position as the lowest position moves may reach.")
            travel_min_btn.setProperty("helpKey", "set min")
            travel_min_row.addWidget(travel_min_btn)
            form.addRow("Minimum Travel", travel_min_row)

            travel_max_row = QHBoxLayout()
            travel_max_value = QLabel("—")
            travel_max_row.addWidget(travel_max_value, 1)
            travel_max_btn = QPushButton("Set Max")
            travel_max_btn.setToolTip("Remember the focuser's current position as the highest position moves may reach.")
            travel_max_btn.setProperty("helpKey", "set max")
            travel_max_row.addWidget(travel_max_btn)
            travel_clear_btn = QPushButton("Clear")
            travel_clear_btn.setToolTip("Remove both travel limits.")
            travel_clear_btn.setProperty("helpKey", "clear travel limits")
            travel_max_row.addWidget(travel_clear_btn)
            form.addRow("Maximum Travel", travel_max_row)

            emergency_row = QHBoxLayout()
            emergency_value = QLabel("—")
            emergency_row.addWidget(emergency_value, 1)
            emergency_set_btn = QPushButton("Set")
            emergency_set_btn.setToolTip("Remember this focuser's current position as its emergency focus.")
            emergency_set_btn.setProperty("helpKey", "emergency focus set")
            emergency_row.addWidget(emergency_set_btn)
            emergency_btn = QPushButton("Move")
            emergency_btn.setToolTip("Move the focuser to the saved emergency focus position.")
            emergency_btn.setProperty("helpKey", "emergency focus")
            emergency_row.addWidget(emergency_btn)
            form.addRow("Emergency Focus", emergency_row)

            temp_comp_check = QCheckBox("Enabled")
            form.addRow("Temperature Compensation", temp_comp_check)

            temperature_value = QLabel("—")
            form.addRow("Temperature", temperature_value)

            return {
                "frame": frame, "title_label": title_label, "remove_btn": remove_btn,
                "connect_btn": connect_btn, "device": device_combo, "startup_order": startup_spin,
                "apply_driver_info": apply_driver_info,
                "mode_combo": mode_combo, "pulse_widgets": pulse_widgets,
                "reset_middle_btn": reset_middle_btn, "settings": FocuserSettings(),
                "travel_min_value": travel_min_value, "travel_max_value": travel_max_value,
                "travel_min_btn": travel_min_btn, "travel_max_btn": travel_max_btn,
                "travel_clear_btn": travel_clear_btn,
                "is_moving_value": is_moving_value, "is_settling_value": is_settling_value,
                "max_increment_value": max_increment_value, "max_step_value": max_step_value,
                "position_value": position_value, "target_position": target_position,
                "move_btn": move_btn, "emergency_value": emergency_value,
                "emergency_btn": emergency_btn,
                "emergency_set_btn": emergency_set_btn, "temp_comp_check": temp_comp_check,
                "temperature_value": temperature_value, "adapter": None,
                "_last_is_moving": None, "_last_is_settling": None,
            }

        def _renumber_panels() -> None:
            for i, panel in enumerate(panels):
                panel["title_label"].setText("Primary Focuser" if i == 0 else f"Focuser {i + 1}")

        def _remove_panel(panel: dict) -> None:
            if panel not in panels or panel is panels[0]:
                return
            panels.remove(panel)
            panel["frame"].setParent(None)
            panel["frame"].deleteLater()
            _renumber_panels()

        last_scanned_devices: list[str] = []

        def _populate_device_combo(combo: QComboBox, devices: list[str]) -> None:
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("")
            for name in devices:
                combo.addItem(name)
            if current and combo.findText(current) < 0:
                combo.addItem(current)
            idx = combo.findText(current)
            combo.setCurrentIndex(max(idx, 0))
            combo.blockSignals(False)

        def _ops(panel: dict) -> FocuserOps:
            return FocuserOps(lambda: panel.get("adapter"))

        def _apply_status(panel: dict, status: dict) -> None:
            view = describe_status(status)
            panel["is_moving_value"].setText(view.is_moving)
            panel["is_settling_value"].setText(view.is_settling)
            panel["max_increment_value"].setText(view.max_increment)
            panel["max_step_value"].setText(view.max_step)
            panel["position_value"].setText(view.position)
            if view.position_value is not None and not panel["target_position"].hasFocus():
                panel["target_position"].blockSignals(True)
                panel["target_position"].setValue(view.position_value)
                panel["target_position"].blockSignals(False)
            if view.temp_comp is not None:
                panel["temp_comp_check"].blockSignals(True)
                panel["temp_comp_check"].setChecked(view.temp_comp)
                panel["temp_comp_check"].blockSignals(False)
            panel["temperature_value"].setText(view.temperature)

        def _refresh_panel_status(panel: dict, again: bool = False) -> None:
            label = panel["title_label"].text()

            def show(status: dict) -> None:
                panel["_last_is_moving"], panel["_last_is_settling"] = log_transitions(
                    label, status, (panel["_last_is_moving"], panel["_last_is_settling"]),
                    panel["target_position"].value())
                _apply_status(panel, status)

            poll_status(page, panel, lambda a: FocuserOps(lambda: a).status(label), show, again=again)

        def _show_mode(panel: dict) -> None:
            pulse = panel["mode_combo"].currentText() == MODE_PULSE
            for widget in panel["pulse_widgets"]:
                widget.setVisible(pulse)

        def _show_travel(panel: dict) -> None:
            settings = panel["settings"]
            panel["travel_min_value"].setText("—" if settings.travel_min is None else str(settings.travel_min))
            panel["travel_max_value"].setText("—" if settings.travel_max is None else str(settings.travel_max))

        def _sync_mode_availability() -> None:
            """Pulse needs INDI's FOCUS_TIMER; an ASCOM/Alpaca focuser has no timed-move equivalent."""
            indi = driver_combo.currentText() == "INDI"
            for panel in panels:
                combo = panel["mode_combo"]
                item = combo.model().item(combo.findText(MODE_PULSE))
                if item is not None:
                    item.setEnabled(indi)
                if not indi and combo.currentText() == MODE_PULSE:
                    combo.setCurrentText(MODE_ABSOLUTE)

        driver_combo.currentTextChanged.connect(lambda _name: _sync_mode_availability())

        def _persist(panel: dict, what: str) -> None:
            """Write the panel's mode/position/limits to the saved focuser now, or say they last only
            for this session until a focuser has been saved on the Pier."""
            from galileo.observatory import save_focuser_settings
            slot = _slot_for_index(panels.index(panel))
            try:
                saved = self._current_pier is not None and save_focuser_settings(
                    self._current_pier, panel["settings"], slot,
                )
            except Exception:
                logger.exception("Could not save the focuser settings")
                saved = False
            if not saved:
                self._window.statusBar().showMessage(
                    f"{what} applied for this session only — pick the focuser in Device to keep it.", 6000,
                )

        def _retain_position(panel: dict, pier, slot: str, position: int) -> None:
            """A pulse focuser moved: remember where it now is so a restart doesn't start from scratch."""
            from galileo.observatory import set_focuser_position
            panel["settings"].position = position
            if pier is None:
                return
            try:
                set_focuser_position(pier, position, slot)
            except Exception:
                logger.exception("Could not retain the focuser position %s", position)

        def _mode_changed(panel: dict) -> None:
            panel["settings"].mode = panel["mode_combo"].currentText()
            _show_mode(panel)
            adapter = panel.get("adapter")
            if adapter is not None and hasattr(adapter, "configure"):
                adapter.configure(panel["settings"])
                _refresh_panel_status(panel)

        def _apply_travel_to_adapter(panel: dict) -> None:
            _ops(panel).apply_travel(panel["settings"])

        def _set_travel_clicked(panel: dict, which: str) -> None:
            if panel.get("adapter") is None:
                QMessageBox.information(self._window, "Not connected", "Connect this focuser first.")
                return
            _refresh_panel_status(panel)
            position = _ops(panel).position()
            problem = set_travel_limit(panel["settings"], which, position)
            if problem:
                QMessageBox.warning(self._window, "Travel limits", problem)
                return
            logger.info("Focuser %s: %s travel set to %s", panel["title_label"].text(), which, position)
            _apply_travel_to_adapter(panel)
            _show_travel(panel)
            _persist(panel, "Travel limit")

        def _clear_travel_clicked(panel: dict) -> None:
            clear_travel_limits(panel["settings"])
            logger.info("Focuser %s: travel limits cleared", panel["title_label"].text())
            _apply_travel_to_adapter(panel)
            _show_travel(panel)
            _persist(panel, "Travel limits")

        def _reset_middle_clicked(panel: dict) -> None:
            answer = QMessageBox.question(
                self._window, "Reset to middle",
                "Is the focuser at the middle of its travel right now?\n\n"
                f"Galileo will take this as position {PULSE_MIDDLE} (of 0–{PULSE_RANGE_MAX}). Positions "
                "and the Minimum/Maximum Travel set earlier were measured from the old origin, so set "
                "them again afterwards.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            logger.info("Focuser %s: position reset to the middle (%s)", panel["title_label"].text(), PULSE_MIDDLE)
            panel["settings"].position = PULSE_MIDDLE
            adapter = panel.get("adapter")
            if adapter is not None and hasattr(adapter, "set_position"):
                adapter.set_position(PULSE_MIDDLE)   # also retains it through the position listener
                _refresh_panel_status(panel)
            _persist(panel, "Position")

        def _do_connect(panel: dict, device_name: str, slot_label: str) -> None:
            from galileo.core.devices import DeviceCategory
            pier, slot = self._current_pier, _slot_for_index(panels.index(panel))

            def _configure(new_adapter) -> None:
                if hasattr(new_adapter, "configure"):
                    new_adapter.configure(panel["settings"])
                if hasattr(new_adapter, "position_listener"):
                    new_adapter.position_listener = lambda pos: _retain_position(panel, pier, slot, pos)

            adapter = self._connect_device_adapter(
                DeviceCategory.FOCUSER, driver_combo.currentText(),
                server_edit.text().strip() or "localhost", port_spin.value(), device_name,
                configure=_configure, slot=slot,
            )
            if adapter is None:
                self._window.statusBar().showMessage(f"Could not connect to {slot_label} {device_name!r} — see log.", 6000)
                return
            from galileo.current_object import pier_key
            panel["adapter"] = adapter
            adapters_by_pier.setdefault(pier_key(self._current_pier), {})[_slot_for_index(panels.index(panel))] = adapter
            self._window.statusBar().showMessage(f"Connected to {slot_label} {device_name!r}.", 4000)
            info = _ops(panel).driver_info()
            if info is not None:
                panel["apply_driver_info"](info)
            _refresh_panel_status(panel)

        def _lookup_panel_driver_info(panel: dict) -> None:
            """Show the driver of the device just picked in *panel*, without connecting it."""
            from galileo.core.devices import DeviceCategory
            panel["apply_driver_info"](self._lookup_driver_info(
                DeviceCategory.FOCUSER, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), panel["device"].currentText().strip(),
            ))

        def _connect_clicked(panel: dict) -> None:
            device_name = panel["device"].currentText().strip()
            if not device_name:
                QMessageBox.information(self._window, "No device selected", "Select a focuser device first.")
                return
            _do_connect(panel, device_name, panel["title_label"].text())

        def _sync_panel_button(panel: dict) -> None:
            panel["connect_btn"].setText("Disconnect" if panel.get("adapter") is not None else "Connect")

        def _sync_connect_buttons() -> None:
            from galileo.current_object import pier_key
            connected = adapters_by_pier.get(pier_key(self._current_pier), {})
            for i, panel in enumerate(panels):
                panel["connect_btn"].setText("Disconnect" if connected.get(_slot_for_index(i)) is not None else "Connect")

        def _disconnect_panel(panel: dict) -> None:
            from galileo.current_object import pier_key
            slot = _slot_for_index(panels.index(panel))
            key = pier_key(self._current_pier)
            adapter = adapters_by_pier.get(key, {}).get(slot)
            adapters_by_pier.setdefault(key, {}).pop(slot, None)
            if adapter is not None:
                DeviceOps(lambda: adapter).disconnect("focuser")
            panel["adapter"] = None
            _apply_status(panel, {})
            panel["apply_driver_info"](None)
            self._window.statusBar().showMessage(f"{panel['title_label'].text()} disconnected.", 4000)

        def _toggle_clicked(panel: dict) -> None:
            if panel.get("adapter") is not None:
                _disconnect_panel(panel)
            else:
                _connect_clicked(panel)
            _sync_panel_button(panel)

        def _move_in_background(panel: dict, target: int) -> None:
            """Move *panel*'s focuser to *target* on a worker thread: the move lasts until the focuser stops."""
            if panel.get("moving") is not None:
                self._window.statusBar().showMessage("The focuser is still moving.", 4000)
                return
            adapter = panel.get("adapter")
            thread = _CallThread(lambda: FocuserOps(lambda: adapter).move_to(target), self._window)

            def moved(outcome) -> None:
                panel["moving"] = None
                if panel not in panels:
                    return
                panel["move_btn"].setEnabled(True)
                if outcome.kind == FAILED:
                    self._window.statusBar().showMessage(outcome.message, 6000)
                _show_emergency(panel)
                if outcome.ok:
                    _refresh_panel_status(panel, again=True)

            thread.done.connect(moved, Qt.ConnectionType.QueuedConnection)
            panel["moving"] = thread
            panel["move_btn"].setEnabled(False)
            panel["emergency_btn"].setEnabled(False)
            thread.start()

        def _move_clicked(panel: dict) -> None:
            if panel.get("adapter") is None:
                QMessageBox.information(self._window, "Not connected", "Connect this focuser first.")
                return
            target = panel["target_position"].value()
            logger.info("Focuser %s: move requested to position %s", panel["title_label"].text(), target)
            _move_in_background(panel, target)

        def _show_emergency(panel: dict) -> None:
            from galileo.observatory import get_emergency_focus
            try:
                position = get_emergency_focus(self._current_pier, _slot_for_index(panels.index(panel)))
            except Exception:
                logger.exception("Could not read the emergency focus position")
                position = None
            panel["emergency_value"].setText("—" if position is None else str(position))
            panel["emergency_btn"].setEnabled(position is not None)

        def _emergency_clicked(panel: dict) -> None:
            from galileo.observatory import get_emergency_focus
            adapter = panel.get("adapter")
            if adapter is None:
                QMessageBox.information(self._window, "Not connected", "Connect this focuser first.")
                return
            position = get_emergency_focus(self._current_pier, _slot_for_index(panels.index(panel)))
            if position is None:
                return
            panel["target_position"].setValue(position)
            logger.info("Focuser %s: moving to emergency focus position %s", panel["title_label"].text(), position)
            _move_in_background(panel, position)

        def _emergency_set_clicked(panel: dict) -> None:
            from galileo.observatory import set_emergency_focus
            adapter = panel.get("adapter")
            if adapter is None:
                QMessageBox.information(self._window, "Not connected", "Connect this focuser first.")
                return
            if self._current_pier is None or not set_emergency_focus(
                self._current_pier, int(adapter.position), _slot_for_index(panels.index(panel)),
            ):
                QMessageBox.information(
                    self._window, "Focuser not saved yet",
                    "Select a Pier and pick this focuser in Device so it is saved; the emergency focus is kept with its settings.",
                )
                return
            logger.info("Focuser %s: emergency focus saved at position %s", panel["title_label"].text(), adapter.position)
            _show_emergency(panel)

        def _temp_comp_toggled(panel: dict, checked: bool) -> None:
            _ops(panel).set_temp_comp(checked)

        def _add_panel() -> dict:
            panel = _build_focuser_panel(removable=len(panels) > 0)
            panels.append(panel)
            panels_layout.insertWidget(panels_layout.count() - 1, panel["frame"])
            _renumber_panels()
            _populate_device_combo(panel["device"], last_scanned_devices)
            if panel["remove_btn"] is not None:
                panel["remove_btn"].clicked.connect(lambda: (_remove_panel(panel), autosave.trigger()))
            panel["connect_btn"].clicked.connect(lambda: _toggle_clicked(panel))
            _sync_panel_button(panel)
            panel["device"].activated.connect(lambda _index: _lookup_panel_driver_info(panel))
            panel["move_btn"].clicked.connect(lambda: _move_clicked(panel))
            panel["emergency_btn"].clicked.connect(lambda: _emergency_clicked(panel))
            panel["emergency_set_btn"].clicked.connect(lambda: _emergency_set_clicked(panel))
            panel["mode_combo"].currentTextChanged.connect(lambda _text: _mode_changed(panel))
            panel["reset_middle_btn"].clicked.connect(lambda: _reset_middle_clicked(panel))
            panel["travel_min_btn"].clicked.connect(lambda: _set_travel_clicked(panel, "min"))
            panel["travel_max_btn"].clicked.connect(lambda: _set_travel_clicked(panel, "max"))
            panel["travel_clear_btn"].clicked.connect(lambda: _clear_travel_clicked(panel))
            _show_mode(panel)
            _sync_mode_availability()
            _show_emergency(panel)
            panel["temp_comp_check"].toggled.connect(lambda checked: _temp_comp_toggled(panel, checked))
            return panel

        def _set_panel_count(count: int) -> None:
            count = max(count, 1)
            while len(panels) < count:
                _add_panel()
            while len(panels) > count:
                _remove_panel(panels[-1])

        add_focuser_btn.clicked.connect(_add_panel)

        def _refresh_slot_choices(devices: list[str]) -> None:
            last_scanned_devices[:] = devices
            for panel in panels:
                _populate_device_combo(panel["device"], devices)

        def run_scan() -> None:
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()
            driver = driver_combo.currentText()
            from galileo.core.devices import DeviceCategory
            devices = scan_devices(DeviceCategory.FOCUSER, driver, server, port)
            if devices is None:
                self._window.statusBar().showMessage("Focuser scan failed — see log.", 6000)
                _refresh_slot_choices([])
                return
            if devices:
                logger.info(
                    "Detected %d %s focuser device(s) at %s:%s: %s",
                    len(devices), driver, server, port, ", ".join(devices),
                )
                self._window.statusBar().showMessage(f"Found {len(devices)} focuser device(s) — see log.", 4000)
            else:
                logger.info("No %s focuser devices found at %s:%s.", driver, server, port)
                self._window.statusBar().showMessage(f"No {driver} focuser devices found at {server}:{port}.", 4000)
            _refresh_slot_choices(devices)

        scan_btn.clicked.connect(run_scan)

        footer_row = QHBoxLayout()
        footer_row.addStretch(1)
        from ._common import add_delete_button
        add_delete_button(self, footer_row, "focuser", "focuser", lambda: self._device_pages.get("focuser"))
        layout.addLayout(footer_row)

        def _slot_for_index(i: int) -> str:
            return "primary" if i == 0 else f"focuser_{i + 1}"

        def save_focuser_config() -> None:
            if self._current_pier is None:
                self._window.statusBar().showMessage(
                    "Select an Observatory and Pier to save equipment settings.", 4000
                )
                return

            from galileo.observatory import (
                save_device_config, delete_device_config, list_device_config_slots, save_focuser_settings,
            )
            driver = driver_combo.currentText()
            server = server_edit.text().strip()
            port = port_spin.value()

            used_slots = set()
            for i, panel in enumerate(panels):
                slot = _slot_for_index(i)
                used_slots.add(slot)
                save_device_config(
                    self._current_pier, "focuser", driver=driver, server=server, port=port,
                    device_name=panel["device"].currentText().strip() or None, slot=slot,
                    startup_order=panel["startup_order"].value(),
                )
                panel["settings"].mode = panel["mode_combo"].currentText()
                save_focuser_settings(self._current_pier, panel["settings"], slot)

            for stale_slot in set(list_device_config_slots(self._current_pier, "focuser")) - used_slots:
                delete_device_config(self._current_pier, "focuser", slot=stale_slot)

            logger.info(
                "Saved focuser settings for Pier %r: %s %s:%s, device(s): %s",
                self._current_pier.name, driver, server, port,
                ", ".join(p["device"].currentText().strip() or "(none)" for p in panels),
            )
            self._window.statusBar().showMessage(
                f"Saved focuser settings for Pier {self._current_pier.name!r}.", 4000
            )

        autosave = install_autosave(page, save_focuser_config)

        def _load_panel(panel: dict, cfg, slot: str) -> None:
            combo = panel["device"]
            combo.blockSignals(True)
            if cfg is not None and cfg.device_name and combo.findText(cfg.device_name) < 0:
                combo.addItem(cfg.device_name)
            combo.setCurrentText(cfg.device_name if cfg is not None and cfg.device_name else "")
            combo.blockSignals(False)
            panel["startup_order"].setValue(startup_order_of(cfg))
            from galileo.current_object import pier_key
            from galileo.observatory import get_focuser_settings
            try:
                panel["settings"] = get_focuser_settings(self._current_pier, slot)
            except Exception:
                logger.exception("Could not load the saved focuser mode and travel limits")
                panel["settings"] = FocuserSettings()
            panel["mode_combo"].blockSignals(True)
            panel["mode_combo"].setCurrentText(panel["settings"].mode)
            panel["mode_combo"].blockSignals(False)
            _show_mode(panel)
            _show_travel(panel)
            adapter = adapters_by_pier.get(pier_key(self._current_pier), {}).get(slot)
            panel["adapter"] = adapter
            _show_emergency(panel)
            if adapter is not None:
                _refresh_panel_status(panel)
            else:
                _apply_status(panel, {})
                panel["apply_driver_info"](None)  # refilled on connect / device pick

        def reload_page() -> None:
            from galileo.observatory import get_device_config, list_device_config_slots

            saved_slots: list[str] = []
            if self._current_pier is not None:
                try:
                    saved_slots = list_device_config_slots(self._current_pier, "focuser")
                except Exception:
                    logger.exception("Could not load saved focuser config")

            extra_count = 0
            for slot in saved_slots:
                if slot.startswith("focuser_"):
                    with contextlib.suppress(ValueError):
                        extra_count = max(extra_count, int(slot.rsplit("_", 1)[1]) - 1)
            _set_panel_count(1 + extra_count)

            primary_cfg = None
            if self._current_pier is not None:
                try:
                    primary_cfg = get_device_config(self._current_pier, "focuser", slot="primary")
                except Exception:
                    logger.exception("Could not load saved focuser config")

            driver_combo.blockSignals(True)
            server_edit.blockSignals(True)
            port_spin.blockSignals(True)
            try:
                if primary_cfg is not None:
                    idx = driver_combo.findText(primary_cfg.driver)
                    if idx >= 0:
                        driver_combo.setCurrentIndex(idx)
                    server_edit.setText(primary_cfg.server)
                    port_spin.setValue(primary_cfg.port)
                else:
                    apply_session_connection(self, driver_combo, server_edit, port_spin)
            finally:
                driver_combo.blockSignals(False)
                server_edit.blockSignals(False)
                port_spin.blockSignals(False)

            for i, panel in enumerate(panels):
                cfg = primary_cfg if i == 0 else (
                    get_device_config(self._current_pier, "focuser", slot=_slot_for_index(i))
                    if self._current_pier is not None else None
                )
                _load_panel(panel, cfg, _slot_for_index(i))
            _sync_mode_availability()

        def autoconnect_page() -> None:
            from galileo.current_object import pier_key
            connected = adapters_by_pier.get(pier_key(self._current_pier), {})
            for i, panel in enumerate(panels):
                device_name = panel["device"].currentText().strip()
                if (device_name and connected.get(_slot_for_index(i)) is None
                        and self._autoconnect_due("focuser", _slot_for_index(i))):
                    _do_connect(panel, device_name, panel["title_label"].text())

        def _refresh_all_panels() -> None:
            for panel in panels:
                _refresh_panel_status(panel)

        status_timer = QTimer(page)
        status_timer.timeout.connect(_when_visible(page, _refresh_all_panels))
        status_timer.start(2000)

        def connected_adapter():
            # The first connected focuser — what the Focus page drives.
            return next((p["adapter"] for p in panels if p.get("adapter") is not None), None)

        def disconnect_page() -> None:
            """Pier-level Disconnect button: tear down every connected focuser panel for this Pier."""
            from galileo.current_object import pier_key
            connected = adapters_by_pier.pop(pier_key(self._current_pier), {})
            for adapter in connected.values():
                DeviceOps(lambda adapter=adapter: adapter).disconnect("focuser")
            for panel in panels:
                panel["adapter"] = None
                _apply_status(panel, {})
                panel["apply_driver_info"](None)
            self._window.statusBar().showMessage("Focuser(s) disconnected.", 4000)

        def adapter_for(key):
            # Any Pier's first connected focuser (primary slot first), by pier_key.
            connected = adapters_by_pier.get(key) or {}
            return connected.get("primary") or next(iter(connected.values()), None)

        def adapter_for_slot(slot):
            # The displayed Pier's connected focuser in *slot* ("primary", "focuser_2", …).
            from galileo.current_object import pier_key
            return (adapters_by_pier.get(pier_key(self._current_pier)) or {}).get(slot)

        state = {
            "reload": reload_page, "autoconnect": autoconnect_page, "get_adapter": connected_adapter,
            "adapter_for": adapter_for, "adapter_for_slot": adapter_for_slot,
            "disconnect": disconnect_page, "connected": lambda: connected_adapter() is not None,
            "sync_connect": _sync_connect_buttons,
        }
        self._device_pages["focuser"] = state
        reload_page()

        return page
