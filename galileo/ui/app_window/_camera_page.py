# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Equipment > Camera device-category page."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging

from ._autosave import install_autosave
from ._common import make_startup_order_spin
from galileo.observatory import startup_order_of
from ._common import _parse_alpaca_device_number, _DEFAULT_PORTS, QWidget, ServerEdit, apply_session_connection, share_session_connection
from galileo.camera_cooling import DEFAULT_TARGET_C, cooling_target
from galileo.device_ops import DeviceOps, scan_devices
import contextlib

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowCameraPageMixin:
    def _build_camera_page(self: AppWindowState) -> QWidget:
        """Camera device-category page: one shared Driver/Server/Port
        connection plus any number of independently configured camera
        panels — a Primary imaging camera, always present, and additional
        non-guide cameras (e.g. a Seestar S30 Pro's wide-field camera) added
        one at a time via the "+" button next to the heading, each sharing
        the connection above but otherwise a separate device. Panels live in
        a scroll area since the list has no fixed upper bound."""
        from PySide6.QtWidgets import (
            QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QTableWidget,
            QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QPushButton, QHeaderView,
            QScrollArea, QMessageBox, QCheckBox,
        )
        from ._common import _new_form_layout

        page = QWidget()
        page.setObjectName("CameraPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        heading_row = QHBoxLayout()
        heading = QLabel("Camera")
        heading.setObjectName("PageTitle")
        heading_row.addWidget(heading)
        add_camera_btn = QPushButton("+")
        add_camera_btn.setObjectName("AccentButton")
        add_camera_btn.setFixedWidth(28)
        add_camera_btn.setToolTip(
            "Add another camera sharing this connection (e.g. a Seestar "
            "S30 Pro's second, wide-field camera)."
        )
        heading_row.addWidget(add_camera_btn)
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

        # --- N independent camera panels, sharing the connection above -----
        # A scroll area since the panel count has no fixed upper bound (the
        # connection table and log pane below all stay fixed
        # in place while this area scrolls internally). Scan results aren't
        # shown here — they go to the log pane below and populate each
        # panel's Device combo directly (see run_scan/_refresh_slot_choices).
        panels: list[dict] = []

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

        def _build_camera_panel(removable: bool) -> dict:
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

            pixel_size = QDoubleSpinBox()
            pixel_size.setRange(0.0, 50.0)
            pixel_size.setDecimals(3)
            pixel_size.setSuffix(" µm")
            form.addRow("Pixel size", pixel_size)

            sensor_w = QSpinBox()
            sensor_w.setRange(0, 20000)
            sensor_w.setSuffix(" px")
            form.addRow("Sensor width", sensor_w)

            sensor_h = QSpinBox()
            sensor_h.setRange(0, 20000)
            sensor_h.setSuffix(" px")
            form.addRow("Sensor height", sensor_h)

            sensor_name = QLineEdit()
            sensor_name.setReadOnly(True)
            sensor_name.setPlaceholderText("—")
            form.addRow("Sensor name", sensor_name)

            osc_check = QCheckBox("One-shot colour (OSC)")
            osc_check.setToolTip(
                "Tick for a colour camera. The Imaging screen's Filter is then fixed at OSC, so lights and "
                "flats are recorded with the same filter and matched."
            )
            form.addRow(osc_check)

            from galileo.debayer import BAYER_PATTERNS
            bayer_combo = QComboBox()
            bayer_combo.addItems(BAYER_PATTERNS)
            bayer_combo.setToolTip(
                "The layout of a one-shot-colour sensor's colour-filter mosaic, read from the top-left "
                "2x2 pixels (RGGB is the most common). Used by the Imaging tab's Debayer option; "
                "if the colours look wrong, try another. Ignored for a monochrome camera."
            )
            form.addRow("Bayer pattern", bayer_combo)

            max_well_depth = QSpinBox()
            max_well_depth.setRange(0, 1_000_000)
            max_well_depth.setSuffix(" e-")
            max_well_depth.setSpecialValueText("—")
            max_well_depth.setToolTip(
                "This sensor's full-well capacity in electrons, from its datasheet. "
                "Used by the Flat Assistant to compute a safe target ADU level; "
                "leave at 0 if unknown."
            )
            form.addRow("Max well depth", max_well_depth)

            default_gain = QSpinBox()
            default_gain.setRange(0, 100000)
            default_gain.setSpecialValueText("—")
            default_gain.setToolTip(
                "Gain the Imaging page starts with whenever this camera (or its Pier) is selected. "
                "Leave at — to keep the Imaging page's own default."
            )
            form.addRow("Default gain", default_gain)

            default_offset = QSpinBox()
            default_offset.setRange(0, 100000)
            default_offset.setSpecialValueText("—")
            default_offset.setToolTip(
                "Offset the Imaging page starts with whenever this camera (or its Pier) is selected. "
                "Leave at — to keep the Imaging page's own default."
            )
            form.addRow("Default offset", default_offset)

            cool_check = QCheckBox("Cool on connect")
            cool_check.setToolTip(
                "When ticked, this camera's cooler is switched on as soon as it connects, cooling to the "
                "temperature beside this box. Saved as soon as you change it."
            )
            cool_target = QDoubleSpinBox()
            cool_target.setRange(-60.0, 40.0)
            cool_target.setDecimals(1)
            cool_target.setSuffix(" °C")
            cool_target.setValue(DEFAULT_TARGET_C)
            cool_target.setProperty("helpKey", "cooling temperature")
            cool_target.setToolTip(
                "The sensor temperature Cool on connect cools to. It is the same value as the Imaging page's "
                "Target. Saved when you leave the field."
            )
            cool_row = QHBoxLayout()
            cool_row.addWidget(cool_check)
            cool_row.addWidget(cool_target)
            cool_row.addStretch(1)
            form.addRow(cool_row)

            download_btn = QPushButton("Download Info")
            download_btn.setToolTip(
                "Live-query this device's pixel size and sensor dimensions "
                "over its own connection (works today for Alpaca/ASCOM "
                "devices; INDI support depends on the driver)."
            )
            form.addRow(download_btn)

            return {
                "frame": frame, "title_label": title_label, "remove_btn": remove_btn,
                "connect_btn": connect_btn,
                "device": device_combo, "startup_order": startup_spin, "apply_driver_info": apply_driver_info,
                "pixel_size": pixel_size,
                "sensor_w": sensor_w, "sensor_h": sensor_h, "sensor_name": sensor_name,
                "is_osc": osc_check, "bayer": bayer_combo, "max_well_depth": max_well_depth,
                "default_gain": default_gain, "default_offset": default_offset, "download": download_btn,
                "cool_on_connect": cool_check, "cool_target": cool_target,
            }

        def _renumber_panels() -> None:
            for i, panel in enumerate(panels):
                panel["title_label"].setText("Primary Camera" if i == 0 else f"Camera {i + 1}")

        def _remove_panel(panel: dict) -> None:
            if panel not in panels or panel is panels[0]:
                return
            panels.remove(panel)
            panel["frame"].setParent(None)
            panel["frame"].deleteLater()
            _renumber_panels()

        # The most recent scan's results, kept so a camera panel added *after*
        # scanning (e.g. the user scans, sees a second device, then clicks
        # "+" to add a panel for it) starts with that device already
        # selectable, instead of an empty, unpopulated combo.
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

        def _add_panel() -> dict:
            panel = _build_camera_panel(removable=len(panels) > 0)
            panels.append(panel)
            panels_layout.insertWidget(panels_layout.count() - 1, panel["frame"])
            _renumber_panels()
            _populate_device_combo(panel["device"], last_scanned_devices)
            if panel["remove_btn"] is not None:
                panel["remove_btn"].clicked.connect(lambda: (_remove_panel(panel), autosave.trigger()))
            panel["connect_btn"].clicked.connect(lambda: _toggle_clicked(panel))
            _sync_panel_button(panel)
            panel["download"].clicked.connect(lambda: _download_info(panel))
            panel["device"].activated.connect(lambda _index: _lookup_panel_driver_info(panel))
            return panel

        def _set_panel_count(count: int) -> None:
            count = max(count, 1)
            while len(panels) < count:
                _add_panel()
            while len(panels) > count:
                _remove_panel(panels[-1])

        add_camera_btn.clicked.connect(_add_panel)

        def _refresh_slot_choices(devices: list[str]) -> None:
            last_scanned_devices[:] = devices
            for panel in panels:
                _populate_device_combo(panel["device"], devices)

        def run_scan() -> None:
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()
            driver = driver_combo.currentText()
            from galileo.core.devices import DeviceCategory
            devices = scan_devices(DeviceCategory.CAMERA, driver, server, port)
            if devices is None:
                self._window.statusBar().showMessage("Camera scan failed — see log.", 6000)
                _refresh_slot_choices([])
                return
            if devices:
                logger.info(
                    "Detected %d %s camera device(s) at %s:%s: %s",
                    len(devices), driver, server, port, ", ".join(devices),
                )
                self._window.statusBar().showMessage(f"Found {len(devices)} camera device(s) — see log.", 4000)
            else:
                logger.info("No %s camera devices found at %s:%s.", driver, server, port)
                self._window.statusBar().showMessage(f"No {driver} camera devices found at {server}:{port}.", 4000)
            _refresh_slot_choices(devices)

        scan_btn.clicked.connect(run_scan)

        def _lookup_panel_driver_info(panel: dict) -> None:
            """Show the driver of the device just picked in *panel*, without connecting it."""
            from galileo.core.devices import DeviceCategory
            panel["apply_driver_info"](self._lookup_driver_info(
                DeviceCategory.CAMERA, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), panel["device"].currentText().strip(),
            ))

        def _show_connected_driver_info(panel: dict, slot_label: str) -> None:
            """Fill *panel*'s driver info from its live, just-connected backend."""
            adapter = self._camera_backends.get(slot_label)
            if adapter is None:
                return
            info = DeviceOps(lambda: adapter).driver_info()
            if info is not None:
                panel["apply_driver_info"](info)

        def _connect_clicked(panel: dict) -> None:
            """Manually connect one camera panel — previously the Camera page
            had no way to do this at all: a device only ever got connected by
            ``autoconnect_page()`` at page build or Pier switch, so a camera
            just configured and saved stayed "not connected" (Imaging tab
            included) until one of those happened to run again."""
            device_name = panel["device"].currentText().strip()
            if not device_name:
                QMessageBox.information(self._window, "No device selected", "Select a camera device first.")
                return
            index = panels.index(panel)
            slot_label = "primary camera" if index == 0 else f"camera {index + 1}"
            self._connect_camera_device(
                slot_label, driver_combo.currentText(), server_edit.text().strip() or "localhost",
                port_spin.value(), device_name,
            )
            _show_connected_driver_info(panel, slot_label)

        def _slot_label_for(panel: dict) -> str:
            index = panels.index(panel)
            return "primary camera" if index == 0 else f"camera {index + 1}"

        def _sync_panel_button(panel: dict) -> None:
            panel["connect_btn"].setText("Disconnect" if _slot_label_for(panel) in self._camera_backends else "Connect")

        def _sync_connect_buttons() -> None:
            for panel in panels:
                _sync_panel_button(panel)

        def _disconnect_panel(panel: dict) -> None:
            import asyncio
            slot_label = _slot_label_for(panel)
            adapter = self._camera_backends.pop(slot_label, None)
            if adapter is None:
                return
            try:
                asyncio.run(adapter.disconnect())
            except Exception:
                logger.exception("Could not disconnect %s", slot_label)
            self._refresh_camera_combo()
            self._window.statusBar().showMessage(f"Disconnected {slot_label}.", 4000)

        def _toggle_clicked(panel: dict) -> None:
            if _slot_label_for(panel) in self._camera_backends:
                _disconnect_panel(panel)
            else:
                _connect_clicked(panel)
            _sync_panel_button(panel)

        def _is_same_camera(live, driver: str, server: str, port: int, device_name: str) -> bool:
            """Whether the connected backend *live* is the camera the panel now names."""
            if (getattr(live, "host", None), getattr(live, "port", None)) != (server, port):
                return False
            if driver == "INDI":
                return getattr(live, "device_name", None) == device_name
            return getattr(live, "device_number", None) == (_parse_alpaca_device_number(device_name) or 0)

        def _download_info(panel: dict) -> None:
            device_name = panel["device"].currentText().strip()
            if not device_name:
                QMessageBox.information(self._window, "No device selected", "Select a camera device first.")
                return
            driver = driver_combo.currentText()
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()

            import asyncio
            from galileo.core.devices import DeviceCategory
            live = self._camera_backends.get(_slot_label_for(panel))
            try:
                if live is not None and _is_same_camera(live, driver, server, port, device_name):
                    # Ask over the live connection: opening a second one and closing it again would
                    # disconnect the camera itself (Alpaca's Connected is per device, not per client).
                    adapter = None
                elif driver == "INDI":
                    from galileo.adapters.indi import get_adapter_class
                    adapter = get_adapter_class(DeviceCategory.CAMERA)(
                        host=server, port=port, device_name=device_name,
                    )
                else:
                    from galileo.adapters.alpaca import get_adapter_class
                    kwargs = {}
                    device_number = _parse_alpaca_device_number(device_name)
                    if device_number is not None:
                        kwargs["device_number"] = device_number
                    adapter = get_adapter_class(DeviceCategory.CAMERA)(host=server, port=port, **kwargs)

                async def _fetch():
                    if adapter is None:
                        return await live.get_sensor_info()
                    await adapter.connect()
                    try:
                        return await adapter.get_sensor_info()
                    finally:
                        await adapter.disconnect()

                info = asyncio.run(_fetch())
            except Exception:
                logger.exception(
                    "Could not download sensor info for %r at %s:%s", device_name, server, port
                )
                self._window.statusBar().showMessage(
                    f"Could not download info for {device_name!r} — see log.", 6000
                )
                return

            if info.get("pixel_size_um") is not None:
                panel["pixel_size"].setValue(float(info["pixel_size_um"]))
            if info.get("sensor_width_px") is not None:
                panel["sensor_w"].setValue(int(info["sensor_width_px"]))
            if info.get("sensor_height_px") is not None:
                panel["sensor_h"].setValue(int(info["sensor_height_px"]))
            panel["sensor_name"].setText(str(info.get("sensor_name") or ""))
            self._window.statusBar().showMessage(f"Downloaded sensor info for {device_name!r}.", 4000)

        def download_all_info() -> None:
            """AutoConfigure (EQP-080): Download Info for every connected camera panel, then save."""
            downloaded = False
            for panel in panels:
                if panel["device"].currentText().strip() and _slot_label_for(panel) in self._camera_backends:
                    _download_info(panel)
                    downloaded = True
            if downloaded:
                save_camera_config()

        footer_row = QHBoxLayout()
        footer_row.addStretch(1)
        from ._common import add_delete_button
        add_delete_button(self, footer_row, "camera", "camera", lambda: self._device_pages.get("camera"))
        layout.addLayout(footer_row)

        def _slot_for_index(i: int) -> str:
            return "primary" if i == 0 else f"camera_{i + 1}"

        def save_camera_config() -> None:
            if self._current_pier is None:
                self._window.statusBar().showMessage(
                    "Select an Observatory and Pier to save equipment settings.", 4000
                )
                return

            from galileo.observatory import save_device_config, delete_device_config, list_device_config_slots
            driver = driver_combo.currentText()
            server = server_edit.text().strip()
            port = port_spin.value()

            used_slots = set()
            for i, panel in enumerate(panels):
                slot = _slot_for_index(i)
                used_slots.add(slot)
                save_device_config(
                    self._current_pier, "camera", driver=driver, server=server, port=port,
                    device_name=panel["device"].currentText().strip() or None, slot=slot,
                    startup_order=panel["startup_order"].value(),
                    pixel_size_um=panel["pixel_size"].value() or None,
                    sensor_width_px=panel["sensor_w"].value() or None,
                    sensor_height_px=panel["sensor_h"].value() or None,
                    sensor_name=panel["sensor_name"].text().strip() or None,
                    bayer_pattern=panel["bayer"].currentText(),
                    is_osc=panel["is_osc"].isChecked(),
                    max_well_depth=panel["max_well_depth"].value() or None,
                    default_gain=panel["default_gain"].value() or None,
                    default_offset=panel["default_offset"].value() or None,
                    cool_on_connect=panel["cool_on_connect"].isChecked(),
                    cool_target_c=panel["cool_target"].value(),
                )

            # Prune slots from cameras that were since removed from the page.
            for stale_slot in set(list_device_config_slots(self._current_pier, "camera")) - used_slots:
                delete_device_config(self._current_pier, "camera", slot=stale_slot)

            logger.info(
                "Saved camera settings for Pier %r: %s %s:%s, device(s): %s",
                self._current_pier.name, driver, server, port,
                ", ".join(p["device"].currentText().strip() or "(none)" for p in panels),
            )
            self._window.statusBar().showMessage(
                f"Saved camera settings for Pier {self._current_pier.name!r}.", 4000
            )
            # A newly configured camera previously stayed "not connected"
            # (Imaging tab included) until the next Pier switch or page
            # rebuild, since nothing but those two ever called autoconnect —
            # A save is exactly when a device becomes connectable, so attempt
            # it now too. autoconnect_page() skips slots already connected,
            # so this doesn't disrupt an unrelated panel's live connection.
            autoconnect_page()
            self._apply_camera_imaging_defaults()

        autosave = install_autosave(page, save_camera_config)

        def _load_panel(panel: dict, cfg) -> None:
            combo = panel["device"]
            combo.blockSignals(True)
            if cfg is not None and cfg.device_name and combo.findText(cfg.device_name) < 0:
                combo.addItem(cfg.device_name)
            combo.setCurrentText(cfg.device_name if cfg is not None and cfg.device_name else "")
            combo.blockSignals(False)
            panel["startup_order"].setValue(startup_order_of(cfg))
            panel["pixel_size"].setValue(cfg.pixel_size_um if cfg is not None and cfg.pixel_size_um else 0.0)
            panel["sensor_w"].setValue(cfg.sensor_width_px if cfg is not None and cfg.sensor_width_px else 0)
            panel["sensor_h"].setValue(cfg.sensor_height_px if cfg is not None and cfg.sensor_height_px else 0)
            panel["sensor_name"].setText(cfg.sensor_name if cfg is not None and cfg.sensor_name else "")
            panel["is_osc"].setChecked(bool(cfg is not None and cfg.is_osc))
            from galileo.debayer import BAYER_PATTERNS, DEFAULT_PATTERN
            saved_pattern = cfg.bayer_pattern if cfg is not None else DEFAULT_PATTERN
            panel["bayer"].setCurrentText(saved_pattern if saved_pattern in BAYER_PATTERNS else DEFAULT_PATTERN)
            panel["max_well_depth"].setValue(
                cfg.max_well_depth if cfg is not None and cfg.max_well_depth else 0
            )
            panel["default_gain"].setValue(cfg.default_gain if cfg is not None and cfg.default_gain else 0)
            panel["default_offset"].setValue(cfg.default_offset if cfg is not None and cfg.default_offset else 0)
            panel["cool_on_connect"].setChecked(bool(cfg is not None and cfg.cool_on_connect))
            panel["cool_target"].setValue(cooling_target(cfg))
            # Filled by autoconnect (below) or when a device is next picked —
            # not looked up here, so a Pier switch never waits on the network.
            panel["apply_driver_info"](None)

        def show_cool_target(slot: str, target_c: float) -> None:
            """A Target set on the Imaging page, so that the next save here does not put the old value back."""
            for i, panel in enumerate(panels):
                if _slot_for_index(i) == slot:
                    panel["cool_target"].setValue(target_c)

        def reload_page() -> None:
            from galileo.observatory import get_device_config, list_device_config_slots

            # self._camera_backends is now the CURRENT Pier's own dict (see the
            # property in _core.py) — switching Piers means it's simply a
            # different dict, so there's nothing to drop here: a Pier's camera
            # (even one mid-capture) stays connected under its own dict when
            # another Pier is selected, and reappears untouched on switching back.
            # autoconnect_page() below only connects a slot that isn't in it yet.

            saved_slots: list[str] = []
            if self._current_pier is not None:
                try:
                    saved_slots = list_device_config_slots(self._current_pier, "camera")
                except Exception:
                    logger.exception("Could not load saved camera config")

            extra_count = 0
            for slot in saved_slots:
                if slot.startswith("camera_"):
                    with contextlib.suppress(ValueError):
                        extra_count = max(extra_count, int(slot.rsplit("_", 1)[1]) - 1)
            _set_panel_count(1 + extra_count)

            primary_cfg = None
            if self._current_pier is not None:
                try:
                    primary_cfg = get_device_config(self._current_pier, "camera", slot="primary")
                except Exception:
                    logger.exception("Could not load saved camera config")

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
                    get_device_config(self._current_pier, "camera", slot=_slot_for_index(i))
                    if self._current_pier is not None else None
                )
                _load_panel(panel, cfg)

        def autoconnect_page() -> None:
            for i, panel in enumerate(panels):
                device_name = panel["device"].currentText().strip()
                if not device_name or not self._autoconnect_due("camera", _slot_for_index(i)):
                    continue
                slot_label = "primary camera" if i == 0 else f"camera {i + 1}"
                if slot_label in self._camera_backends:
                    # Already connected — called from more than just page-build/
                    # Pier-switch now (also after a save), so this must be safe to
                    # call again without disrupting an unrelated panel's live
                    # connection (or this one's, mid-exposure).
                    continue
                self._connect_camera_device(
                    slot_label, driver_combo.currentText(), server_edit.text().strip(),
                    port_spin.value(), device_name,
                )
                _show_connected_driver_info(panel, slot_label)

        def disconnect_page() -> None:
            """Pier-level Disconnect button: tear down every connected camera slot for this Pier."""
            for slot_label, adapter in list(self._camera_backends.items()):
                DeviceOps(lambda adapter=adapter: adapter).disconnect(slot_label)
                del self._camera_backends[slot_label]
            reload_page()
            self._refresh_camera_combo()
            self._window.statusBar().showMessage("Camera(s) disconnected.", 4000)

        state = {
            "reload": reload_page, "autoconnect": autoconnect_page, "disconnect": disconnect_page,
            "connected": lambda: bool(self._camera_backends), "sync_connect": _sync_connect_buttons,
        }
        state["show_cool_target"] = show_cool_target
        state["download_info"] = download_all_info
        self._device_pages["camera"] = state
        reload_page()

        return page
