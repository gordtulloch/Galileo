# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Equipment > Rotator device-category page."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging

from ._autosave import install_autosave
from ._common import add_startup_order
from galileo.observatory import startup_order_of
from ._common import _when_visible, _DEFAULT_PORTS, QLabel, QWidget, ServerEdit, apply_session_connection, share_session_connection
from galileo.desktop_devices import PierAdapters
from ._threads import poll_status, send_command
from galileo.device_ops import UNSUPPORTED, disconnect_all, scan_devices
from galileo.rotator_ops import RotatorOps, describe_status

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowRotatorPageMixin:
    def _build_rotator_page(self: AppWindowState) -> QWidget:
        """Rotator device-category page: the Driver/Server/Port/Scan + Device/Connect line
        of every Equipment page, then backlash and the rotator's live position with
        Goto/Reverse/Set-as-zero (EQP-ROT-010). Field derotation is not part of the
        initial release; its calculations remain in ``galileo.derotation``."""
        from PySide6.QtWidgets import (
            QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel,
            QTableWidget, QComboBox, QSpinBox, QDoubleSpinBox,
            QPushButton, QCheckBox, QHeaderView, QMessageBox, QScrollArea,
            QSlider,
        )
        from PySide6.QtCore import QTimer, Qt

        page = QWidget()
        page.setObjectName("RotatorPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Rotator")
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

        # --- rotator controls -------------------------------------------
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

        main_content = QWidget()
        main_row = QHBoxLayout(main_content)
        main_row.setContentsMargins(0, 0, 0, 0)
        main_row.setSpacing(24)

        left_frame, left = _panel()

        # Backlash
        left.addWidget(_heading("Backlash"))
        backlash_row = QHBoxLayout()
        backlash_slider = QSlider(Qt.Orientation.Horizontal)
        backlash_slider.setRange(0, 1000)  # tenths of a step: 0.0 – 100.0
        backlash_value = QLabel("0.0")
        backlash_ok = QPushButton("OK")
        backlash_ok.setObjectName("AccentButton")
        backlash_ok.setProperty("helpKey", "backlash ok")
        backlash_slider.setProperty("helpKey", "backlash")
        backlash_value.setProperty("helpKey", "backlash")
        backlash_row.addWidget(backlash_slider, 1)
        backlash_row.addWidget(backlash_value)
        backlash_row.addWidget(backlash_ok)
        left.addLayout(backlash_row)
        backlash_slider.valueChanged.connect(lambda v: backlash_value.setText(f"{v / 10:.1f}"))

        # Position
        left.addWidget(_heading("Virtual Mechanical Position"))
        position_value = QLabel("—")
        position_value.setProperty("helpKey", "virtual mechanical position")
        position_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        big = position_value.font()
        big.setPointSize(big.pointSize() + 8)
        big.setBold(True)
        position_value.setFont(big)
        left.addWidget(position_value)
        position_detail = QLabel("")
        position_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(position_detail)

        goto_row = QHBoxLayout()
        goto_spin = QDoubleSpinBox()
        goto_spin.setRange(0.0, 359.99)
        goto_spin.setDecimals(2)
        goto_spin.setSuffix("°")
        goto_spin.setProperty("helpKey", "goto position")
        goto_btn = QPushButton("Goto")
        goto_btn.setObjectName("AccentButton")
        goto_row.addWidget(goto_spin, 1)
        goto_row.addWidget(goto_btn)
        left.addLayout(goto_row)
        goto_hint = QLabel("(0 – 359.99)")
        goto_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(goto_hint)

        reverse_check = QCheckBox("Reverse")
        reverse_check.setToolTip("Reverse the rotator's direction of travel.")
        left.addWidget(reverse_check)
        zero_btn = QPushButton("Set Current Position as Zero")
        zero_btn.setToolTip("Declare the rotator's current physical position to be 0°.")
        left.addWidget(zero_btn)

        left.addStretch(1)
        main_row.addWidget(left_frame, 1)
        main_row.addStretch(1)      # half the page wide, not stretched across it

        main_scroll = QScrollArea()
        main_scroll.setWidgetResizable(True)
        main_scroll.setFrameShape(QFrame.Shape.NoFrame)
        main_scroll.setWidget(main_content)
        layout.addWidget(main_scroll, 1)

        state: dict = {"adapter": None, "position": None}
        from galileo.core.devices import DeviceCategory as _Category
        adapters_by_pier = PierAdapters(_Category.ROTATOR)
        device_controls = (backlash_slider, backlash_ok, goto_spin, goto_btn, reverse_check, zero_btn)

        # --- device actions ---------------------------------------------
        def _call(method: str, *args, action: str, then, failed=None) -> None:
            """Run one adapter command off the UI thread; *then* on success, else report it (and call *failed*)."""
            adapter = state.get("adapter")
            if adapter is None:
                QMessageBox.information(self._window, "Not connected", "Connect the rotator first.")
                if failed is not None:
                    failed()
                return

            def done(outcome) -> None:
                if outcome.ok:
                    then()
                    return
                self._window.statusBar().showMessage(outcome.message, 8000 if outcome.kind == UNSUPPORTED else 6000)
                if failed is not None:
                    failed()

            key = (method if method == "abort_slew" else "command", id(adapter))
            sent = send_command(self._window, page, key,
                                lambda: RotatorOps(lambda: adapter).run(method, *args, action=action), done)
            if not sent and failed is not None:
                failed()

        def _apply_status(status: dict) -> None:
            view = describe_status(status)
            connected = view.connected
            if connected:  # an empty status is "not connected": keep what a device pick looked up
                apply_driver_info(status)
            for widget in device_controls:
                widget.setEnabled(connected)
            state["position"] = view.position
            position_value.setText(view.position_text)
            position_detail.setText(view.detail)
            if view.reverse is not None:
                reverse_check.blockSignals(True)
                reverse_check.setChecked(view.reverse)
                reverse_check.blockSignals(False)
            backlash_slider.setEnabled(connected and view.backlash_supported)
            backlash_ok.setEnabled(connected and view.backlash_supported)
            backlash_slider.setToolTip(view.backlash_tip)
            backlash_ok.setToolTip(view.backlash_tip)
            if view.backlash is not None and not backlash_slider.isSliderDown():
                backlash_slider.blockSignals(True)
                backlash_slider.setValue(round(view.backlash * 10))
                backlash_slider.blockSignals(False)
                backlash_value.setText(f"{view.backlash:.1f}")
            if connected:
                zero_btn.setEnabled(view.can_sync)
            if view.goto_hint:
                goto_hint.setText(view.goto_hint)

        def _refresh_status(again: bool = False, then=None) -> None:
            def show(status: dict) -> None:
                _apply_status(status)
                if then is not None:
                    then(status)

            poll_status(page, state, lambda a: RotatorOps(lambda: a).status("the rotator"), show, again=again)

        def _goto_clicked() -> None:
            angle = goto_spin.value()
            _call("move_to_angle", angle, action="move", then=lambda: logger.info("Rotator: moving to %.2f°", angle))

        def _reverse_toggled(checked: bool) -> None:
            def revert() -> None:
                reverse_check.blockSignals(True)
                reverse_check.setChecked(not checked)
                reverse_check.blockSignals(False)

            _call("set_reverse", checked, action="reverse", failed=revert,
                  then=lambda: logger.info("Rotator: reverse %s", "on" if checked else "off"))

        def _zero_clicked() -> None:
            def zeroed() -> None:
                logger.info("Rotator: current position set as zero")
                _refresh_status(again=True)

            _call("sync_position", 0.0, action="sync", then=zeroed)

        def _backlash_ok() -> None:
            value = backlash_slider.value() / 10.0
            _call("set_backlash", value, action="backlash",
                  then=lambda: logger.info("Rotator: backlash set to %.1f", value))

        goto_btn.clicked.connect(_goto_clicked)
        reverse_check.toggled.connect(_reverse_toggled)
        zero_btn.clicked.connect(_zero_clicked)
        backlash_ok.clicked.connect(_backlash_ok)

        # --- connection: connect / scan ----------------------------------
        def _do_connect(device_name: str) -> None:
            from galileo.core.devices import DeviceCategory
            adapter = self._connect_device_adapter(
                DeviceCategory.ROTATOR, driver_combo.currentText(),
                server_edit.text().strip() or "localhost", port_spin.value(), device_name,
            )
            if adapter is None:
                self._window.statusBar().showMessage(f"Could not connect to Rotator {device_name!r} — see log.", 6000)
                return
            from galileo.current_object import pier_key
            state["adapter"] = adapter
            adapters_by_pier[pier_key(self._current_pier)] = adapter
            self._window.statusBar().showMessage(f"Connected to Rotator {device_name!r}.", 4000)
            def start_goto_here(status: dict) -> None:
                if status.get("position") is not None:
                    goto_spin.setValue(min(status["position"], 359.99))

            _refresh_status(then=start_goto_here)

        def _connect_clicked() -> None:
            device_name = device_combo.currentText().strip()
            if not device_name:
                QMessageBox.information(self._window, "No device selected", "Select a rotator device first.")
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
                DeviceCategory.ROTATOR, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), device_combo.currentText().strip(),
            ))

        device_combo.activated.connect(lambda _index: _device_picked())

        def run_scan() -> None:
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()
            driver = driver_combo.currentText()
            from galileo.core.devices import DeviceCategory
            devices = scan_devices(DeviceCategory.ROTATOR, driver, server, port)
            if devices is None:
                self._window.statusBar().showMessage("Rotator scan failed — see log.", 6000)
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
                    "Detected %d %s rotator device(s) at %s:%s: %s",
                    len(devices), driver, server, port, ", ".join(devices),
                )
                self._window.statusBar().showMessage(f"Found {len(devices)} rotator device(s) — see log.", 4000)
            else:
                logger.info("No %s rotator devices found at %s:%s.", driver, server, port)
                self._window.statusBar().showMessage(f"No {driver} rotator devices found at {server}:{port}.", 4000)

        scan_btn.clicked.connect(run_scan)

        # --- footer: Log ------------------------------------------
        footer_row = QHBoxLayout()
        footer_row.addStretch(1)
        from ._common import add_delete_button
        add_delete_button(self, footer_row, "rotator", "rotator", lambda: self._device_pages.get("rotator"))
        layout.addLayout(footer_row)

        def save_rotator_config() -> None:
            if self._current_pier is None:
                self._window.statusBar().showMessage(
                    "Select an Observatory and Pier to save equipment settings.", 4000
                )
                return
            from galileo.observatory import save_device_config
            save_device_config(
                self._current_pier, "rotator",
                driver=driver_combo.currentText(), server=server_edit.text().strip(),
                port=port_spin.value(), device_name=device_combo.currentText().strip() or None, startup_order=startup_spin.value(),
            )
            logger.info(
                "Saved rotator settings for Pier %r: %s %s:%s, device: %s",
                self._current_pier.name, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), device_combo.currentText().strip() or "(none)",
            )
            self._window.statusBar().showMessage(
                f"Saved rotator settings for Pier {self._current_pier.name!r}.", 4000
            )

        install_autosave(page, save_rotator_config)

        def reload_page() -> None:
            cfg = None
            if self._current_pier is not None:
                from galileo.observatory import get_device_config
                try:
                    cfg = get_device_config(self._current_pier, "rotator")
                except Exception:
                    logger.exception("Could not load saved rotator config")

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
            """Pier-level Disconnect button: tear down this Pier's rotator connection."""
            from galileo.current_object import pier_key
            adapter = adapters_by_pier.pop(pier_key(self._current_pier), None)
            if adapter is None:
                return
            disconnect_all([adapter], "Rotator")
            state["adapter"] = None
            _apply_status({})
            self._window.statusBar().showMessage("Rotator disconnected.", 4000)

        status_timer = QTimer(page)
        status_timer.timeout.connect(_when_visible(page, _refresh_status))
        status_timer.start(2000)

        state["reload"] = reload_page
        state["autoconnect"] = autoconnect_page
        state["disconnect"] = disconnect_page
        state["connected"] = lambda: state.get("adapter") is not None
        state["adapter_for"] = adapters_by_pier.get      # any Pier's rotator, by pier_key (multi-Pier sessions)
        self._device_pages["rotator"] = state
        reload_page()

        return page
