# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Equipment > Dome device-category page (EQP-DOME-010)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging

from ._autosave import install_autosave
from ._common import add_startup_order
from galileo.observatory import startup_order_of
from ._threads import _run_mount_coro, poll_status, run_off_ui, send_command, start_call
from ._common import _when_visible, _DEFAULT_PORTS, QWidget, ServerEdit, apply_session_connection, share_session_connection
from galileo.desktop_devices import PierAdapters
from galileo.device_ops import NOT_CONNECTED, disconnect_all, scan_devices
from galileo.dome_ops import DomeOps, describe_status, slave_status_text, slave_step, sync_to_mount

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState

_READY_COLOR = "#2ecc71"
_NOT_READY_COLOR = "#e74c3c"
_UNKNOWN_COLOR = "#888888"


class AppWindowDomePageMixin:
    def _build_dome_page(self: AppWindowState) -> QWidget:
        """Dome device-category page, modeled on the reference dome control
        screen (assets/samples/dome.png) but keeping this app's own
        Driver/Server/Port/Scan + Device/Connect connection row like every
        other Equipment page. Shutter state/azimuth with Open/Close/Park/Abort
        (EQP-DOME-010), plus an Observatory Status readiness summary that
        reflects this Dome connection alongside whatever the Weather page
        (EQP-WX-010/020, galileo.safety.evaluate_weather_safety) already
        knows for this Pier — read-only here, not a second weather
        connection or a new alerting subsystem."""
        from PySide6.QtWidgets import (
            QWidget, QVBoxLayout, QHBoxLayout, QFrame,
            QLabel, QTableWidget, QComboBox, QSpinBox,
            QPushButton, QHeaderView, QMessageBox,
        )
        from PySide6.QtCore import QTimer, Qt

        page = QWidget()
        page.setObjectName("DomePage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Dome")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        # --- connection row (same as every other Equipment page) --------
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

        device_row = QHBoxLayout()
        device_row.addWidget(QLabel("Device"))
        device_combo = QComboBox()
        device_combo.setEditable(True)
        device_combo.addItem("")
        device_row.addWidget(device_combo, 1)
        connect_btn = QPushButton("Connect")
        connect_btn.setObjectName("AccentButton")
        device_row.addWidget(connect_btn)
        startup_spin = add_startup_order(device_row)
        layout.addLayout(device_row)

        driver_info_row, apply_driver_info = self._build_driver_info_row()
        layout.addLayout(driver_info_row)

        def _heading(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("CriteriaHeading")
            return label

        def _panel() -> tuple:
            frame = QFrame()
            frame.setObjectName("DeviceSlotPanel")
            box = QVBoxLayout(frame)
            box.setSpacing(6)
            return frame, box

        # --- Shutter/Position (left) + Motion/Park (right) ----------------
        main_row = QHBoxLayout()
        main_row.setSpacing(16)

        left_frame, left = _panel()
        left.addWidget(_heading("Shutter"))
        shutter_value = QLabel("—")
        shutter_value.setProperty("helpKey", "shutter")
        shutter_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        big = shutter_value.font()
        big.setPointSize(big.pointSize() + 10)
        big.setBold(True)
        shutter_value.setFont(big)
        left.addWidget(shutter_value)
        azimuth_row = QHBoxLayout()
        azimuth_row.addWidget(QLabel("Azimuth"))
        azimuth_value = QLabel("—")
        azimuth_row.addWidget(azimuth_value, 1)
        left.addLayout(azimuth_row)
        left.addStretch(1)
        main_row.addWidget(left_frame, 1)

        right_frame, right = _panel()
        right.addWidget(_heading("Motion"))
        motion_row = QHBoxLayout()
        open_btn = QPushButton("Open")
        open_btn.setObjectName("AccentButton")
        close_btn = QPushButton("Close")
        motion_row.addWidget(open_btn)
        motion_row.addWidget(close_btn)
        right.addLayout(motion_row)

        park_row = QHBoxLayout()
        park_btn = QPushButton("Park")
        abort_btn = QPushButton("Abort")
        park_row.addWidget(park_btn)
        park_row.addWidget(abort_btn)
        right.addLayout(park_row)

        park_chip = QLabel("—")
        park_chip.setProperty("helpKey", "park status")
        park_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(park_chip)
        right.addStretch(1)
        main_row.addWidget(right_frame, 1)

        layout.addLayout(main_row)

        # --- Slaving (DOME-010/020/030) -------------------------------------
        from PySide6.QtWidgets import QCheckBox
        slave_frame, slave_box = _panel()
        slave_box.addWidget(_heading("Slaving"))
        slave_check = QCheckBox("Slave dome to mount")
        slave_check.setToolTip(
            "Follow the mount's azimuth while it tracks. Turn off for a dome driven by "
            "independent third-party slaving hardware or software."
        )
        slave_box.addWidget(slave_check)
        session_sync_check = QCheckBox("Open/close dome with sessions")
        session_sync_check.setToolTip(
            "Open the shutter when a session starts; close it and park the dome when it ends."
        )
        slave_box.addWidget(session_sync_check)
        slave_status = QLabel("—")
        slave_status.setProperty("helpKey", "slaving status")
        slave_box.addWidget(slave_status)
        sync_btn = QPushButton("Sync to mount")
        slave_box.addWidget(sync_btn)
        layout.addWidget(slave_frame)

        # --- Observatory Status (read-only, EQP-DOME-010 + EQP-WX-020) ----
        obs_frame = QFrame()
        obs_frame.setObjectName("DeviceSlotPanel")
        obs_box = QVBoxLayout(obs_frame)
        obs_box.setSpacing(6)
        obs_box.addWidget(_heading("Observatory Status"))

        def _status_row(label_text: str) -> tuple:
            row = QHBoxLayout()
            swatch = QLabel()
            swatch.setFixedSize(12, 12)
            row.addWidget(swatch)
            row.addWidget(QLabel(label_text))
            status_label = QLabel("—")
            row.addWidget(status_label, 1)
            obs_box.addLayout(row)
            return swatch, status_label

        dome_swatch, dome_status_label = _status_row("Dome")
        weather_swatch, weather_status_label = _status_row("Weather")

        ready_row = QHBoxLayout()
        ready_row.addStretch(1)
        ready_value = QLabel("—")
        ready_value.setProperty("helpKey", "observatory ready")
        ready_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ready_font = ready_value.font()
        ready_font.setBold(True)
        ready_value.setFont(ready_font)
        ready_row.addWidget(ready_value)
        obs_box.addLayout(ready_row)

        layout.addWidget(obs_frame)
        layout.addStretch(1)

        def _set_indicator(swatch: QLabel, status_label: QLabel, text: str, color: str) -> None:
            swatch.setStyleSheet(f"background-color: {color}; border: 1px solid #555; border-radius: 2px;")
            status_label.setText(text)

        def _refresh_observatory_status() -> None:
            """Read-only readiness summary: this Dome connection plus
            whatever the Weather page already knows for this Pier
            (EQP-WX-020) — no second weather connection, no new alerting."""
            dome_connected = state.get("adapter") is not None
            _set_indicator(
                dome_swatch, dome_status_label,
                "Connected" if dome_connected else "Not connected",
                _READY_COLOR if dome_connected else _UNKNOWN_COLOR,
            )

            weather_state = self._device_pages.get("weather") or {}
            weather_connected_fn = weather_state.get("connected")
            weather_connected = bool(weather_connected_fn and weather_connected_fn())
            weather_ready = True
            if not weather_connected:
                _set_indicator(weather_swatch, weather_status_label, "Not configured", _UNKNOWN_COLOR)
            else:
                evaluate = weather_state.get("evaluate")
                if evaluate:  # every Safety-screen device, not just the first tab
                    _any, weather_ready, violations = evaluate()
                else:
                    get_readings = weather_state.get("get_latest_readings")
                    get_rules = weather_state.get("get_rules")
                    readings = get_readings() if get_readings else {}
                    rules = [r for r in (get_rules() if get_rules else []) if r.safety_related]
                    from galileo.safety import evaluate_weather_safety
                    status = evaluate_weather_safety(readings, rules)
                    weather_ready, violations = status.is_safe, status.violations
                _set_indicator(
                    weather_swatch, weather_status_label,
                    "Safe" if weather_ready else "Unsafe — " + "; ".join(violations),
                    _READY_COLOR if weather_ready else _NOT_READY_COLOR,
                )

            ready = dome_connected and weather_ready
            ready_value.setText("Ready" if ready else "Not Ready")
            if ready:
                ready_color = _READY_COLOR
            elif dome_connected:
                ready_color = _NOT_READY_COLOR
            else:
                ready_color = _UNKNOWN_COLOR
            ready_value.setStyleSheet(f"color: {ready_color};")

        state: dict = {"adapter": None}
        from galileo.core.devices import DeviceCategory as _Category
        adapters_by_pier = PierAdapters(_Category.DOME)
        device_controls = (open_btn, close_btn, park_btn, abort_btn)
        services_by_pier: dict = {}

        # --- DomeService per Pier (DOME-010/020/030) ------------------------
        def _mount_adapter():
            return (self._device_pages.get("mount") or {}).get("adapter")

        def get_service():
            """This Pier's DomeService, created once a dome is connected and kept pointed at
            the Pier's current mount (so connect order doesn't matter). ``None`` without a dome."""
            from galileo.current_object import pier_key
            adapter = state.get("adapter")
            if adapter is None:
                return None
            key = pier_key(self._current_pier)
            service = services_by_pier.get(key)
            if service is None:
                from galileo.bus import get_bus
                from galileo.dome import DomeService
                service = DomeService(dome=adapter, mount=_mount_adapter(), event_bus=get_bus())
                services_by_pier[key] = service
            service.set_dome(adapter)
            service.set_mount(_mount_adapter())
            return service

        def service_for(key):
            """Any Pier's DomeService by ``pier_key`` (created if its dome is connected and no
            service exists yet), pointed at that Pier's own mount — for sessions running on a
            Pier that is not the selected one."""
            adapter = adapters_by_pier.get(key)
            if adapter is None:
                return None
            mount_for = (self._device_pages.get("mount") or {}).get("adapter_for")
            mount = mount_for(key) if mount_for else None
            service = services_by_pier.get(key)
            if service is None:
                from galileo.bus import get_bus
                from galileo.dome import DomeService
                service = DomeService(dome=adapter, mount=mount, event_bus=get_bus())
                services_by_pier[key] = service
            service.set_dome(adapter)
            service.set_mount(mount)
            return service

        def _sync_checks() -> None:
            service = get_service()
            for box, value in (
                (slave_check, bool(service and service.slaving_enabled)),
                (session_sync_check, bool(service and service.sequence_sync_enabled)),
            ):
                box.blockSignals(True)
                box.setChecked(value)
                box.blockSignals(False)
                box.setEnabled(service is not None)
            sync_btn.setEnabled(service is not None)

        def _update_slave_status() -> None:
            slave_status.setText(slave_status_text(get_service()))

        def _slave_toggled(checked: bool) -> None:
            service = get_service()
            if service is not None:
                service.set_slaving(checked)
                if checked:
                    service.last_slaved_azimuth = None
                logger.info("Dome: slaving %s", "enabled" if checked else "disabled")
            _update_slave_status()

        def _session_sync_toggled(checked: bool) -> None:
            service = get_service()
            if service is not None:
                service.set_sequence_sync(checked)
            _update_slave_status()

        def _sync_clicked() -> None:
            service = get_service()
            if service is None:
                return
            if _mount_adapter() is None:
                QMessageBox.information(self._window, "No mount", "Connect the mount first.")
                return
            def synced(outcome) -> None:
                if not outcome.ok:
                    self._window.statusBar().showMessage(outcome.message, 6000)
                    return
                _refresh_status(again=True)

            send_command(self._window, page, ("sync", id(service)), lambda: sync_to_mount(service), synced)

        slave_check.toggled.connect(_slave_toggled)
        session_sync_check.toggled.connect(_session_sync_toggled)
        sync_btn.clicked.connect(_sync_clicked)

        def _slave_tick() -> None:
            service = get_service()
            if service is None or not service.slaving_enabled:
                return
            from galileo.ui.safety_host import safety_holding
            if safety_holding(self):          # the dome does not move while a stop is in force
                return
            run_off_ui(page, ("slave", id(service)), lambda: slave_step(service), lambda _ok: _update_slave_status())

        # --- device status / actions --------------------------------------
        ops = DomeOps(lambda: state.get("adapter"))

        def _call(method: str, *args, action: str) -> bool:
            outcome = ops.run(method, *args, action=action)
            if outcome.ok:
                return True
            if outcome.kind == NOT_CONNECTED:
                QMessageBox.information(self._window, "Not connected", "Connect the dome first.")
            else:
                self._window.statusBar().showMessage(outcome.message, 6000)
            return False

        def _apply_status(status: dict) -> None:
            view = describe_status(status)
            if view.connected:  # an empty status is "not connected": keep what a device pick looked up
                apply_driver_info(status)
            for widget in device_controls:
                widget.setEnabled(view.connected)
            _hold_motion_controls()
            shutter_value.setText(view.shutter)
            azimuth_value.setText(view.azimuth)
            state["parked"] = view.parked
            park_btn.setText(view.park_button)
            park_chip.setText(view.park_chip)
            if view.at_park is None:
                park_chip.setStyleSheet("")
            else:
                chip_color = _READY_COLOR if view.at_park else _NOT_READY_COLOR
                park_chip.setStyleSheet(
                    f"background-color: {chip_color}; color: white; font-weight: bold; "
                    "padding: 3px 10px; border-radius: 3px;"
                )
            _refresh_observatory_status()
            _sync_checks()
            _update_slave_status()

        def _refresh_status(again: bool = False) -> None:
            if state.get("adapter") is None:
                _refresh_observatory_status()
                return
            poll_status(page, state, lambda a: DomeOps(lambda: a).status("the dome"), _apply_status, again=again)

        moving: set[int] = set()         # adapters (by id) with a command still running

        def _hold_motion_controls() -> None:
            """No second movement while one is running; Abort stays available."""
            if id(state.get("adapter")) in moving:
                for widget in (open_btn, close_btn, park_btn):
                    widget.setEnabled(False)

        def _move(method: str, action: str, done: str) -> None:
            """Run a dome command on a worker thread: a roll-off roof is waited for until it has stopped."""
            adapter = state.get("adapter")
            if adapter is None:
                QMessageBox.information(self._window, "Not connected", "Connect the dome first.")
                return
            if id(adapter) in moving:
                return

            def finished(outcome) -> None:
                moving.discard(id(adapter))
                if state.get("adapter") is adapter:
                    for widget in (open_btn, close_btn, park_btn):
                        widget.setEnabled(True)
                if outcome.ok:
                    logger.info("Dome: %s", done)
                else:
                    self._window.statusBar().showMessage(outcome.message, 6000)
                _refresh_status()

            moving.add(id(adapter))
            _hold_motion_controls()
            dome = DomeOps(lambda: adapter, run=_run_mount_coro)
            start_call(lambda: dome.run(method, action=action), finished)

        def _open_clicked() -> None:
            _move("open_shutter", "open", "shutter opened")

        def _close_clicked() -> None:
            _move("close_shutter", "close", "shutter closed")

        def _park_clicked() -> None:
            if state.get("parked"):
                _move("unpark", "unpark", "unparked")
            else:
                _move("park", "park", "parked")

        def _abort_clicked() -> None:
            if _call("abort_slew", action="abort"):
                logger.info("Dome: motion aborted")
                _refresh_status()

        open_btn.clicked.connect(_open_clicked)
        close_btn.clicked.connect(_close_clicked)
        park_btn.clicked.connect(_park_clicked)
        abort_btn.clicked.connect(_abort_clicked)

        # --- connection: connect / scan ------------------------------------
        def _do_connect(device_name: str) -> None:
            from galileo.core.devices import DeviceCategory
            adapter = self._connect_device_adapter(
                DeviceCategory.DOME, driver_combo.currentText(),
                server_edit.text().strip() or "localhost", port_spin.value(), device_name,
            )
            if adapter is None:
                self._window.statusBar().showMessage(f"Could not connect to Dome {device_name!r} — see log.", 6000)
                return
            from galileo.current_object import pier_key
            state["adapter"] = adapter
            adapters_by_pier[pier_key(self._current_pier)] = adapter
            self._window.statusBar().showMessage(f"Connected to Dome {device_name!r}.", 4000)
            _refresh_status()

        def _connect_clicked() -> None:
            device_name = device_combo.currentText().strip()
            if not device_name:
                QMessageBox.information(self._window, "No device selected", "Select a dome device first.")
                return
            _do_connect(device_name)

        from ._connect_toggle import install_connect_toggle
        from galileo.current_object import pier_key as _pier_key
        state["sync_connect"] = install_connect_toggle(
            connect_btn, lambda: adapters_by_pier.get(_pier_key(self._current_pier)) is not None,
            _connect_clicked, lambda: state["disconnect"](),
        )

        def _device_picked() -> None:
            """Show the driver of the device just picked, without connecting it."""
            from galileo.core.devices import DeviceCategory
            apply_driver_info(self._lookup_driver_info(
                DeviceCategory.DOME, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), device_combo.currentText().strip(),
            ))

        device_combo.activated.connect(lambda _index: _device_picked())

        def run_scan() -> None:
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()
            driver = driver_combo.currentText()
            from galileo.core.devices import DeviceCategory
            devices = scan_devices(DeviceCategory.DOME, driver, server, port)
            if devices is None:
                self._window.statusBar().showMessage("Dome scan failed — see log.", 6000)
                devices = []
            current = device_combo.currentText()
            device_combo.blockSignals(True)
            device_combo.clear()
            device_combo.addItem("")
            for name in devices:
                device_combo.addItem(name)
            if current and device_combo.findText(current) < 0:
                device_combo.addItem(current)
            idx = device_combo.findText(current)
            device_combo.setCurrentIndex(max(idx, 0))
            device_combo.blockSignals(False)
            if devices:
                logger.info(
                    "Detected %d %s dome device(s) at %s:%s: %s",
                    len(devices), driver, server, port, ", ".join(devices),
                )
                self._window.statusBar().showMessage(f"Found {len(devices)} dome device(s) — see log.", 4000)
            else:
                logger.info("No %s dome devices found at %s:%s.", driver, server, port)
                self._window.statusBar().showMessage(f"No {driver} dome devices found at {server}:{port}.", 4000)

        scan_btn.clicked.connect(run_scan)

        # --- footer: Log ---------------------------------------------
        footer_row = QHBoxLayout()
        footer_row.addStretch(1)
        from ._common import add_delete_button
        add_delete_button(self, footer_row, "dome", "dome", lambda: self._device_pages.get("dome"))
        layout.addLayout(footer_row)

        def save_dome_config() -> None:
            if self._current_pier is None:
                self._window.statusBar().showMessage(
                    "Select an Observatory and Pier to save equipment settings.", 4000
                )
                return
            from galileo.observatory import save_device_config
            save_device_config(
                self._current_pier, "dome",
                driver=driver_combo.currentText(), server=server_edit.text().strip(),
                port=port_spin.value(), device_name=device_combo.currentText().strip() or None, startup_order=startup_spin.value(),
            )
            logger.info(
                "Saved dome settings for Pier %r: %s %s:%s, device: %s",
                self._current_pier.name, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), device_combo.currentText().strip() or "(none)",
            )
            self._window.statusBar().showMessage(
                f"Saved dome settings for Pier {self._current_pier.name!r}.", 4000
            )

        install_autosave(page, save_dome_config)

        def reload_page() -> None:
            cfg = None
            if self._current_pier is not None:
                from galileo.observatory import get_device_config
                try:
                    cfg = get_device_config(self._current_pier, "dome")
                except Exception:
                    logger.exception("Could not load saved dome config")

            driver_combo.blockSignals(True)
            server_edit.blockSignals(True)
            port_spin.blockSignals(True)
            device_combo.blockSignals(True)
            try:
                device_combo.clear()
                device_combo.addItem("")
                startup_spin.setValue(startup_order_of(cfg))
                if cfg is not None:
                    idx = driver_combo.findText(cfg.driver)
                    if idx >= 0:
                        driver_combo.setCurrentIndex(idx)
                    server_edit.setText(cfg.server)
                    port_spin.setValue(cfg.port)
                    if cfg.device_name:
                        device_combo.addItem(cfg.device_name)
                        device_combo.setCurrentText(cfg.device_name)
                else:
                    apply_session_connection(self, driver_combo, server_edit, port_spin)
            finally:
                driver_combo.blockSignals(False)
                server_edit.blockSignals(False)
                port_spin.blockSignals(False)
                device_combo.blockSignals(False)

            apply_driver_info(None)  # refilled on connect / device pick

            from galileo.current_object import pier_key
            adapter = adapters_by_pier.get(pier_key(self._current_pier))
            state["adapter"] = adapter
            if adapter is not None:
                _refresh_status()
            else:
                _apply_status({})

        def autoconnect_page() -> None:
            from galileo.current_object import pier_key
            device_name = device_combo.currentText().strip()
            if device_name and adapters_by_pier.get(pier_key(self._current_pier)) is None:
                _do_connect(device_name)

        def disconnect_page() -> None:
            """Pier-level Disconnect button: tear down this Pier's dome connection."""
            from galileo.current_object import pier_key
            adapter = adapters_by_pier.pop(pier_key(self._current_pier), None)
            if adapter is None:
                return
            disconnect_all([adapter], "Dome")
            services_by_pier.pop(pier_key(self._current_pier), None)
            state["adapter"] = None
            _apply_status({})
            self._window.statusBar().showMessage("Dome disconnected.", 4000)

        def _tick() -> None:
            if state.get("adapter") is not None:
                _slave_tick()
                _refresh_status()
            else:
                _refresh_observatory_status()

        status_timer = QTimer(page)
        status_timer.timeout.connect(_when_visible(page, _tick))
        status_timer.start(2000)

        state["reload"] = reload_page
        state["autoconnect"] = autoconnect_page
        state["disconnect"] = disconnect_page
        state["get_service"] = get_service
        state["adapter_for"] = adapters_by_pier.get      # any Pier's dome, by pier_key (multi-Pier sessions)
        state["service_for"] = service_for               # any Pier's DomeService, by pier_key
        state["connected"] = lambda: state.get("adapter") is not None
        self._device_pages["dome"] = state
        reload_page()

        return page
