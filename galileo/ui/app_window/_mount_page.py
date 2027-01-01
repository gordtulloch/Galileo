# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Equipment > Mount device-category page."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import logging
import os

from galileo.desktop_devices import PierAdapters
from galileo.mount_ops import (
    LIMIT, NOT_CONNECTED, OBSTRUCTED, PARKED, MountOps, connect_mount, describe_status, scan_mounts, target_alt_az,
    target_ra_dec,
)

from ._hold_to_move import HoldToMove, combo_rate, combo_rate_index, sync_rate_combo
from ._autosave import install_autosave
from ._common import add_startup_order
from galileo.observatory import startup_order_of
from ._parallel_connect import take_prepared
from ._threads import is_unparking, poll_status, send_command, unpark_in_background
from ._common import _when_visible, _DEFAULT_PORTS, _PARKED_MESSAGE, _OBSTRUCTED_MESSAGE, QLabel, QWidget, ServerEdit, apply_session_connection, share_session_connection

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


_DIAGONAL_ARROWS = {"NW": "↖", "NE": "↗", "SW": "↙", "SE": "↘"}


class AppWindowMountPageMixin:
    def _build_mount_page(self: AppWindowState) -> QWidget:
        """Mount device-category page: a live ASCOM/INDI status display
        (Name/Description/Driver info/version, Site latitude/longitude/
        elevation, Sidereal time, Epoch, time-to-meridian, Right Ascension/
        Declination, Altitude/Azimuth, Side of Pier, Tracking — EQP-MNT-020)
        plus manual RA/Dec and Alt/Az coordinate slewing, tracking-rate
        selection, N/S/E/W jog with Stop, Home/Park, and axis-reversal
        controls (EQP-MNT-010), matching the field set of the reference
        Mount layout (assets/samples/mount.png) laid out with this
        app's own Driver/Server/Port/Scan connection convention rather than
        its icon toolbar."""
        from PySide6.QtWidgets import (
            QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGridLayout, QFrame,
            QLabel, QTableWidget, QComboBox, QSpinBox, QDoubleSpinBox,
            QPushButton, QCheckBox, QHeaderView, QMessageBox, QScrollArea, QGroupBox,
        )
        from PySide6.QtCore import QSize, Qt, QTimer

        page = QWidget()
        page.setObjectName("MountPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Mount")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        # --- connection row --------------------------------------------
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

        # --- status (left) + manual coordinates/control (right), scrollable
        # so a shorter window scrolls just this region rather than clipping
        # the Settings/Log below it (which stay fixed at the bottom of
        # the page, always visible, matching the Camera/Focuser pages).
        main_content = QWidget()
        main_row = QHBoxLayout(main_content)
        main_row.setContentsMargins(0, 0, 0, 0)
        main_row.setSpacing(24)

        status_frame = QFrame()
        status_frame.setObjectName("DeviceSlotPanel")
        status_row = QHBoxLayout(status_frame)
        form_left = QFormLayout()
        form_right = QFormLayout()
        status_row.addLayout(form_left)
        status_row.addLayout(form_right)

        def _status_row(form: QFormLayout, label: str) -> QLabel:
            value = QLabel("—")
            form.addRow(label, value)
            return value

        name_value = _status_row(form_left, "Name")
        description_value = _status_row(form_left, "Description")
        driver_info_value = _status_row(form_left, "Driver info")
        site_latitude_value = _status_row(form_left, "Site latitude")
        site_elevation_value = _status_row(form_left, "Site elevation")
        sidereal_time_value = _status_row(form_left, "Sidereal time")
        right_ascension_value = _status_row(form_left, "Right Ascension")
        altitude_value = _status_row(form_left, "Altitude")
        side_of_pier_value = _status_row(form_left, "Side of pier")

        driver_version_value = _status_row(form_right, "Driver version")
        site_longitude_value = _status_row(form_right, "Site longitude")
        epoch_value = _status_row(form_right, "Epoch")
        meridian_in_value = _status_row(form_right, "Meridian in")
        declination_value = _status_row(form_right, "Declination")
        azimuth_value = _status_row(form_right, "Azimuth")
        tracking_value = _status_row(form_right, "Tracking")

        left_col = QVBoxLayout()
        left_col.addWidget(status_frame)

        # --- Meridian Flip + Limits (EQP-MNT-060 / EQP-MNT-070) --------------
        flip_box = QGroupBox("Meridian Flip")
        flip_layout = QVBoxLayout(flip_box)
        flip_row = QHBoxLayout()
        flip_check = QCheckBox("Flip if HA >:")
        flip_check.setToolTip(
            "While the mount is tracking, flip it to the other side of the pier once the target is "
            "this far past the meridian."
        )
        flip_ha_spin = QDoubleSpinBox()
        flip_ha_spin.setRange(0.0, 90.0)
        flip_ha_spin.setDecimals(2)
        flip_ha_spin.setValue(5.0)
        flip_ha_spin.setProperty("helpKey", "flip if ha")
        flip_row.addWidget(flip_check)
        flip_row.addWidget(flip_ha_spin)
        flip_row.addWidget(QLabel("deg"))
        flip_row.addStretch(1)
        flip_layout.addLayout(flip_row)
        flip_state_label = QLabel("Meridian flip inactive (flip not requested)")
        flip_layout.addWidget(flip_state_label)
        pier_side_label = QLabel("Pier Side: —")
        flip_layout.addWidget(pier_side_label)
        left_col.addWidget(flip_box)

        limits_box = QGroupBox("Limits")
        limits_layout = QVBoxLayout(limits_box)
        alt_row = QHBoxLayout()
        alt_limits_check = QCheckBox("Enable Alt limits")
        alt_tracking_only_check = QCheckBox("Tracking only")
        alt_tracking_only_check.setToolTip(
            "Only enforce the altitude limits while tracking; a slew in progress is not interrupted. "
            "A slew command whose target is outside the limits is still refused."
        )
        alt_row.addWidget(alt_limits_check)
        alt_row.addStretch(1)
        alt_row.addWidget(alt_tracking_only_check)
        limits_layout.addLayout(alt_row)
        alt_form = QFormLayout()
        min_alt_spin = QDoubleSpinBox()
        min_alt_spin.setRange(-90.0, 90.0)
        min_alt_spin.setDecimals(2)
        min_alt_spin.setValue(0.0)
        max_alt_spin = QDoubleSpinBox()
        max_alt_spin.setRange(-90.0, 90.0)
        max_alt_spin.setDecimals(2)
        max_alt_spin.setValue(90.0)
        alt_form.addRow("Min. Alt:", min_alt_spin)
        alt_form.addRow("Max. Alt:", max_alt_spin)
        limits_layout.addLayout(alt_form)
        ha_limits_check = QCheckBox("Enable HA limits")
        limits_layout.addWidget(ha_limits_check)
        ha_form = QFormLayout()
        max_ha_spin = QDoubleSpinBox()
        max_ha_spin.setRange(0.0, 12.0)
        max_ha_spin.setDecimals(2)
        max_ha_spin.setValue(2.0)
        ha_form.addRow("Max. HA (hours):", max_ha_spin)
        limits_layout.addLayout(ha_form)
        left_col.addWidget(limits_box)
        left_col.addStretch(1)

        main_row.addLayout(left_col, 1)

        controls_col = QVBoxLayout()
        controls_col.setSpacing(4)

        coords_heading = QLabel("Manual Coordinates")
        coords_heading.setObjectName("CriteriaHeading")
        controls_col.addWidget(coords_heading)

        def _hms_spins() -> tuple:
            h = QSpinBox()
            h.setRange(0, 23)
            h.setSuffix(" h")
            m = QSpinBox()
            m.setRange(0, 59)
            m.setSuffix(" m")
            s = QDoubleSpinBox()
            s.setRange(0.0, 59.999)
            s.setDecimals(1)
            s.setSuffix(" s")
            return h, m, s

        def _dms_spins() -> tuple:
            d = QSpinBox()
            d.setRange(-359, 359)
            d.setSuffix(" d")
            m = QSpinBox()
            m.setRange(0, 59)
            m.setSuffix(" m")
            s = QSpinBox()
            s.setRange(0, 59)
            s.setSuffix(" s")
            return d, m, s

        ra_h, ra_m, ra_s = _hms_spins()
        dec_d, dec_m, dec_s = _dms_spins()
        alt_d, alt_m, alt_s = _dms_spins()
        az_d, az_m, az_s = _dms_spins()

        # Single-spaced, one row each, with each row's own Slew button
        # beside it (rather than one button spanning two rows) — keeps
        # this block as short as possible so the N/S/E/W jog pad below
        # has room without the whole page needing to scroll.
        coords_grid = QGridLayout()
        coords_grid.setVerticalSpacing(4)

        def _coord_row(row: int, label: str, spins: tuple) -> QPushButton:
            coords_grid.addWidget(QLabel(label), row, 0)
            for i, spin in enumerate(spins):
                coords_grid.addWidget(spin, row, 1 + i)
            slew_btn = QPushButton("Slew")
            slew_btn.setObjectName("AccentButton")
            coords_grid.addWidget(slew_btn, row, 1 + len(spins))
            return slew_btn

        ra_slew_btn = _coord_row(0, "Target RA", (ra_h, ra_m, ra_s))
        dec_slew_btn = _coord_row(1, "Target Dec", (dec_d, dec_m, dec_s))
        alt_slew_btn = _coord_row(2, "Target Alt", (alt_d, alt_m, alt_s))
        az_slew_btn = _coord_row(3, "Target Az", (az_d, az_m, az_s))
        controls_col.addLayout(coords_grid)

        controls_col.addSpacing(8)

        manual_heading = QLabel("Manual control")
        manual_heading.setObjectName("CriteriaHeading")
        controls_col.addWidget(manual_heading)

        tracking_rate_row = QHBoxLayout()
        set_rate_btn = QPushButton("Set tracking rate")
        set_rate_btn.setObjectName("AccentButton")
        tracking_rate_row.addWidget(set_rate_btn)
        tracking_rate_combo = QComboBox()
        tracking_rate_combo.addItems(["Sidereal", "Lunar", "Solar", "King"])
        tracking_rate_combo.setProperty("helpKey", "tracking rate")
        tracking_rate_row.addWidget(tracking_rate_combo)
        tracking_rate_row.addStretch(1)
        controls_col.addLayout(tracking_rate_row)

        tracking_onoff_row = QHBoxLayout()
        tracking_on_btn = QPushButton("Tracking On")
        tracking_on_btn.setObjectName("AccentButton")
        tracking_off_btn = QPushButton("Tracking Off")
        tracking_status_value = QLabel("Tracking: —")
        tracking_onoff_row.addWidget(tracking_on_btn)
        tracking_onoff_row.addWidget(tracking_off_btn)
        tracking_onoff_row.addWidget(tracking_status_value)
        tracking_onoff_row.addStretch(1)
        controls_col.addLayout(tracking_onoff_row)

        pad_row = QHBoxLayout()
        pad_grid = QGridLayout()
        north_btn = QPushButton("↑")
        west_btn = QPushButton("←")
        stop_btn = QPushButton("Stop")
        east_btn = QPushButton("→")
        south_btn = QPushButton("↓")
        for btn, tip in ((north_btn, "North"), (west_btn, "West"), (stop_btn, ""), (east_btn, "East"), (south_btn, "South")):
            btn.setObjectName("AccentButton")
            btn.setFixedSize(44, 44)
            if tip:
                btn.setProperty("helpKey", "n s e w")
                btn.setToolTip(tip)
        pad_grid.addWidget(north_btn, 0, 1)
        pad_grid.addWidget(west_btn, 1, 0)
        pad_grid.addWidget(stop_btn, 1, 1)
        pad_grid.addWidget(east_btn, 1, 2)
        pad_grid.addWidget(south_btn, 2, 1)
        diagonal_btns = {}
        for key, (row, col) in {"NW": (0, 0), "NE": (0, 2), "SW": (2, 0), "SE": (2, 2)}.items():
            diagonal_btns[key] = btn = QPushButton(_DIAGONAL_ARROWS[key])
            btn.setToolTip(key)
            btn.setObjectName("AccentButton")
            btn.setFixedSize(44, 44)
            btn.setProperty("helpKey", "n s e w")
            pad_grid.addWidget(btn, row, col)
        pad_row.addLayout(pad_grid)
        pad_row.addStretch(1)
        home_park_col = QVBoxLayout()
        home_btn = QPushButton("Home")
        park_btn = QPushButton("Park")
        park_btn.setObjectName("AccentButton")
        unpark_btn = QPushButton("Unpark")
        set_home_btn = QPushButton("Set Home Position")
        set_home_btn.setToolTip("Make the mount's present position its home reference. Separate from the park position.")
        set_park_btn = QPushButton("Set Park Position")
        set_park_btn.setToolTip("Make the mount's present position its park position.")
        park_status_value = QLabel("Park status: —")
        home_park_col.addWidget(home_btn)
        home_park_col.addWidget(set_home_btn)
        home_park_col.addWidget(park_btn)
        home_park_col.addWidget(unpark_btn)
        home_park_col.addWidget(set_park_btn)
        home_park_col.addWidget(park_status_value)
        home_park_col.addStretch(1)
        pad_row.addLayout(home_park_col)
        controls_col.addLayout(pad_row)

        rates_form = QFormLayout()
        rates_form.setVerticalSpacing(2)
        from galileo.mount_limits import JOG_RATE_LEVELS
        jog_rate_combo = QComboBox()
        for level, rate_value in JOG_RATE_LEVELS.items():
            jog_rate_combo.addItem(str(level), rate_value)
        jog_rate_combo.setCurrentIndex(4)
        jog_rate_combo.setToolTip("How fast the N/S/E/W buttons move the mount. With an INDI mount this lists "
                                  "the driver's own slew rates; otherwise levels 1 (slowest) to 9 (fastest).")
        rates_form.addRow("Rate", jog_rate_combo)
        jog_rate_combo.setMinimumWidth(180)
        controls_col.addLayout(rates_form)

        reversed_row = QHBoxLayout()
        primary_reversed_check = QCheckBox("Primary reversed")
        secondary_reversed_check = QCheckBox("Secondary reversed")
        primary_reversed_check.setToolTip("Reverse the east/west buttons. With an INDI driver that has this setting, "
                                          "this shows the driver's own setting and changes it there.")
        secondary_reversed_check.setToolTip("Reverse the north/south buttons. With an INDI driver that has this setting, "
                                            "this shows the driver's own setting and changes it there.")
        reversed_row.addWidget(primary_reversed_check)
        reversed_row.addWidget(secondary_reversed_check)
        reversed_row.addStretch(1)
        controls_col.addLayout(reversed_row)

        controls_col.addStretch(1)
        main_row.addLayout(controls_col, 1)

        main_scroll = QScrollArea()
        main_scroll.setWidgetResizable(True)
        main_scroll.setFrameShape(QFrame.Shape.NoFrame)
        main_scroll.setWidget(main_content)
        layout.addWidget(main_scroll, 1)

        state: dict = {"adapter": None, "at_park": None}
        # This Pier's mount adapter persists here across a Pier switch, keyed by
        # pier_key() — state["adapter"] is just "whichever Pier is displayed right
        # now"'s adapter, kept in sync with this on every reload (see reload_page()).
        from galileo.core.devices import DeviceCategory as _Category
        adapters_by_pier = PierAdapters(_Category.MOUNT)
        ops = MountOps(lambda: state.get("adapter"))      # every command to the displayed Pier's mount (galileo.mount_ops)

        import time as _time
        from galileo.mount_limits import MountLimits

        FLIP_COOLDOWN_S = 600.0         # don't re-attempt a flip the driver didn't carry out
        NOTE_SHOW_S = 120.0
        guard_state: dict = {"thread": None, "last_flip": None, "note": None}

        def _current_limits() -> MountLimits:
            return MountLimits(
                flip_enabled=flip_check.isChecked(), flip_ha_deg=flip_ha_spin.value(),
                alt_limits_enabled=alt_limits_check.isChecked(),
                min_alt=min_alt_spin.value(), max_alt=max_alt_spin.value(),
                alt_tracking_only=alt_tracking_only_check.isChecked(),
                ha_limits_enabled=ha_limits_check.isChecked(), max_ha_hours=max_ha_spin.value(),
            )

        limit_widgets = (flip_check, alt_limits_check, alt_tracking_only_check, ha_limits_check,
                         flip_ha_spin, min_alt_spin, max_alt_spin, max_ha_spin)

        def _show_limits(limits: MountLimits) -> None:
            for widget, value in (
                (flip_check, limits.flip_enabled), (alt_limits_check, limits.alt_limits_enabled),
                (alt_tracking_only_check, limits.alt_tracking_only), (ha_limits_check, limits.ha_limits_enabled),
            ):
                widget.setChecked(bool(value))
            spins: list[tuple[Any, float]] = [
                (flip_ha_spin, limits.flip_ha_deg), (min_alt_spin, limits.min_alt),
                (max_alt_spin, limits.max_alt), (max_ha_spin, limits.max_ha_hours),
            ]
            for widget, value in spins:
                widget.setValue(float(value))

        def _update_flip_label(tracking: bool | None = None) -> None:
            note = guard_state["note"]
            if note is not None and _time.monotonic() - note[1] < NOTE_SHOW_S:
                flip_state_label.setText(note[0])
            elif not flip_check.isChecked():
                flip_state_label.setText("Meridian flip inactive (flip not requested)")
            elif tracking:
                flip_state_label.setText(f"Meridian flip armed — flips at HA > {flip_ha_spin.value():.2f} deg")
            else:
                flip_state_label.setText("Meridian flip requested — waiting for the mount to track")

        def _limits_changed(*_args) -> None:
            """Apply the page's limits to this Pier's slew guard right away, so slews are
            checked against what is on screen (saving only makes them survive a restart)."""
            from galileo.core.slew_guard import get_slew_guard
            from galileo.current_object import pier_key
            for widget, enabled in (
                (alt_tracking_only_check, alt_limits_check.isChecked()),
                (min_alt_spin, alt_limits_check.isChecked()), (max_alt_spin, alt_limits_check.isChecked()),
                (max_ha_spin, ha_limits_check.isChecked()), (flip_ha_spin, flip_check.isChecked()),
            ):
                widget.setEnabled(enabled)
            get_slew_guard(pier_key(self._current_pier)).limits = _current_limits()
            _update_flip_label(state.get("tracking"))

        def _flip_toggled(*_args) -> None:
            guard_state["note"] = None
            _limits_changed()

        for check in (alt_limits_check, ha_limits_check, alt_tracking_only_check):
            check.toggled.connect(_limits_changed)
        flip_check.toggled.connect(_flip_toggled)
        for spin in (flip_ha_spin, min_alt_spin, max_alt_spin, max_ha_spin):
            spin.valueChanged.connect(_limits_changed)

        live_guard_threads: set = set()

        def _guard_tick() -> None:
            """Every few seconds, off the UI thread: stop the mount if it is outside its limits
            while tracking or slewing, and flip it when a requested flip is due."""
            if getattr(self, "_pier_switching", False):     # pages are mid-reload; next tick will do
                return
            adapter = state.get("adapter")
            limits = _current_limits()
            if adapter is None or guard_state["thread"] is not None:
                return
            if not (limits.flip_enabled or limits.alt_limits_enabled or limits.ha_limits_enabled):
                return
            last_flip = guard_state["last_flip"]
            if last_flip is not None and _time.monotonic() - last_flip < FLIP_COOLDOWN_S:
                import dataclasses
                limits = dataclasses.replace(limits, flip_enabled=False)
            from galileo.ui.safety_host import safety_holding
            if safety_holding(self):          # no automatic flip while unsafe or a stop is in force
                import dataclasses
                limits = dataclasses.replace(limits, flip_enabled=False)
            from ._threads import _MountGuardThread
            # Unparented (guard_state holds the reference) and deleted when finished, so a thread
            # object isn't left behind as a child of the window every tick.
            thread = _MountGuardThread(adapter, limits)
            # Queued: _guard_done updates widgets, so it must run on the UI thread, not the worker's.
            thread.finished_with.connect(_guard_done, Qt.ConnectionType.QueuedConnection)
            # _guard_done clears guard_state["thread"] while run() may still be returning, so hold
            # the thread until it has really finished; dropping it earlier destroys a running QThread.
            live_guard_threads.add(thread)
            thread.finished.connect(lambda t=thread: live_guard_threads.discard(t))
            thread.finished.connect(thread.deleteLater)
            guard_state["thread"] = thread
            thread.start()

        def _guard_done(result: dict) -> None:
            guard_state["thread"] = None
            status = result.get("status")
            if status:
                _apply_status(status)
            reasons = "; ".join(result.get("reasons") or ())
            kind = result.get("kind")
            if kind == "stopped":
                message = f"Mount stopped — {reasons}."
                logger.warning("Mount: %s", message)
                guard_state["note"] = (message, _time.monotonic())
                self._window.statusBar().showMessage(message, 10000)
            elif kind == "flipped":
                guard_state["last_flip"] = _time.monotonic()
                if result.get("error"):
                    message = "Meridian flip failed — see log."
                    logger.error("Mount: meridian flip failed: %s", result["error"])
                else:
                    message = "Meridian flip completed."
                    logger.info("Mount: meridian flip completed (%s)", reasons)
                guard_state["note"] = (message, _time.monotonic())
                self._window.statusBar().showMessage(message, 8000)
            elif result.get("error"):
                logger.error("Mount limit monitor error: %s", result["error"])
            _update_flip_label(bool(status.get("tracking")) if status else None)

        def _axis_reversed() -> tuple:
            """Directions the UI itself must reverse. When the driver has the setting it applies it to the
            motion commands, so reversing here as well would undo it."""
            if state.get("driver_reversal"):
                return (False, False)
            return (primary_reversed_check.isChecked(), secondary_reversed_check.isChecked())

        def _sync_manual_motion(status: dict) -> None:
            """Mirror the driver's slew rates and axis reversal (the Imaging nudge pad's Speed too)."""
            from galileo.mount_limits import JOG_RATE_LEVELS
            jog_levels = [(str(level), rate) for level, rate in JOG_RATE_LEVELS.items()]
            sync_rate_combo(jog_rate_combo, status, jog_levels, 4)
            nudge_combo = (getattr(self, "_imaging_ui", None) or {}).get("nudge_rate")
            if nudge_combo is not None:
                sync_rate_combo(nudge_combo, status,
                                [(str(level), rate) for level, rate in JOG_RATE_LEVELS.items()], 6)
            state["last_status"] = status
            driver_reversed = status.get("axis_reversed")
            state["driver_reversal"] = driver_reversed is not None
            if driver_reversed is not None:
                for check, value in zip((primary_reversed_check, secondary_reversed_check), driver_reversed, strict=False):
                    if check.isChecked() != bool(value):
                        check.blockSignals(True)
                        check.setChecked(bool(value))
                        check.blockSignals(False)

        def _apply_status(status: dict) -> None:
            view = describe_status(status)
            for label, text in (
                (name_value, view.name), (description_value, view.description),
                (driver_info_value, view.driver_info), (driver_version_value, view.driver_version),
                (site_latitude_value, view.site_latitude), (site_longitude_value, view.site_longitude),
                (site_elevation_value, view.site_elevation), (epoch_value, view.epoch),
                (sidereal_time_value, view.sidereal_time), (right_ascension_value, view.right_ascension),
                (declination_value, view.declination), (altitude_value, view.altitude),
                (azimuth_value, view.azimuth), (side_of_pier_value, view.side_of_pier),
                (tracking_value, view.tracking), (meridian_in_value, view.meridian_in),
            ):
                label.setText(text)
            pier_side_label.setText(view.pier_side)
            state["tracking"] = view.tracking_flag
            _update_flip_label(state["tracking"])
            state["at_park"] = view.at_park
            park_status_value.setText(view.park_status)
            park_btn.setEnabled(view.park_enabled)
            unpark_btn.setEnabled(view.unpark_enabled and not is_unparking(state.get("adapter")))
            _sync_manual_motion(status)
            tracking_status_value.setText(view.tracking_status)

        def _refresh_status(again: bool = False) -> None:
            poll_status(page, state, lambda a: MountOps(lambda: a).status(), _apply_status, again=again)

        def _do_connect(device_name: str) -> None:
            from galileo.core.slew_guard import get_slew_guard
            from galileo.current_object import pier_key
            driver = driver_combo.currentText()
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()
            from galileo.ui import startup_progress
            target = f"Mount {device_name!r} at {server}:{port}"
            startup_progress.begin_detail(f"Connecting to {target}")
            from galileo.core.devices import DeviceCategory
            found, adapter = take_prepared(self, DeviceCategory.MOUNT, driver, server, port, device_name)
            if not found:
                adapter = connect_mount(self._make_adapter, driver, server, port, device_name,
                                        self._current_observatory, pier=self._current_pier)
            if adapter is None:
                startup_progress.end_detail(f"Failed to connect to {target}", False)
                from galileo.notices import note_connect_failure
                note_connect_failure(device_name)
                self._window.statusBar().showMessage(f"Could not connect to Mount {device_name!r} — see log.", 6000)
                return
            startup_progress.end_detail(f"Connected to {target}", True)
            self._devices_connected += 1
            # Give the driver the active tube's focal length and aperture
            # (TELESCOPE_INFO) — the mount page doesn't go through
            # _connect_device_adapter, which does this for other devices.
            self._push_context_to_devices([adapter])
            # Bind this adapter to its own Pier's slew guard (not whichever
            # Observatory happens to be selected elsewhere), so obstruction
            # checks stay correct even if a different Pier's horizon is
            # current by the time this mount actually slews.
            adapter.slew_guard = get_slew_guard(pier_key(self._current_pier))
            state["adapter"] = adapter
            adapters_by_pier[pier_key(self._current_pier)] = adapter
            self._window.statusBar().showMessage(f"Connected to Mount {device_name!r}.", 4000)
            _refresh_status()

        def _connect_clicked() -> None:
            device_name = device_combo.currentText().strip()
            if not device_name:
                QMessageBox.information(self._window, "No device selected", "Select a mount device first.")
                return
            _do_connect(device_name)

        from ._connect_toggle import install_connect_toggle
        from galileo.current_object import pier_key as _pier_key
        state["sync_connect"] = install_connect_toggle(
            connect_btn, lambda: adapters_by_pier.get(_pier_key(self._current_pier)) is not None,
            _connect_clicked, lambda: state["disconnect"](),
        )

        def run_scan() -> None:
            server = server_edit.text().strip() or "localhost"
            port = port_spin.value()
            driver = driver_combo.currentText()
            devices = scan_mounts(driver, server, port)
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
                    "Detected %d %s mount device(s) at %s:%s: %s",
                    len(devices), driver, server, port, ", ".join(devices),
                )
                self._window.statusBar().showMessage(f"Found {len(devices)} mount device(s) — see log.", 4000)
            else:
                logger.info("No %s mount devices found at %s:%s.", driver, server, port)
                self._window.statusBar().showMessage(f"No {driver} mount devices found at {server}:{port}.", 4000)

        scan_btn.clicked.connect(run_scan)

        def _report(outcome) -> bool:
            """Tell the person how a mount command went; ``True`` when it worked."""
            if outcome.ok:
                return True
            if outcome.kind == NOT_CONNECTED:
                QMessageBox.information(self._window, "Not connected", "Connect the mount first.")
            elif outcome.kind == PARKED:
                self._window.statusBar().showMessage(_PARKED_MESSAGE, 6000)
            elif outcome.kind == OBSTRUCTED:
                self._window.statusBar().showMessage(_OBSTRUCTED_MESSAGE, 6000)
            elif outcome.kind == LIMIT:
                self._window.statusBar().showMessage(outcome.message, 8000)
            else:
                self._window.statusBar().showMessage(outcome.message, 6000)
            return False

        def _command(run, then=None) -> None:
            """Run one :class:`MountOps` command off the UI thread and report it; *then* (with the adapter) on
            success."""
            adapter = state.get("adapter")
            if adapter is None:
                _report(run(ops))            # says "not connected"
                return
            pier = self._current_pier
            pinned = MountOps(lambda: adapter)

            def done(outcome) -> None:
                if _report(outcome) and then is not None:
                    then(adapter, pier)

            send_command(self._window, page, ("command", id(adapter)), lambda: run(pinned), done)

        def _slew_started(adapter, pier) -> None:
            self._track_when_slew_finishes(adapter, pier=pier)

        def _changed(_adapter, _pier) -> None:
            _refresh_status(again=True)

        def _slew_radec_clicked() -> None:
            ra_hours, dec_deg = target_ra_dec((ra_h.value(), ra_m.value(), ra_s.value()),
                                              (dec_d.value(), dec_m.value(), dec_s.value()))
            _command(lambda m: m.slew_to_coordinates(ra_hours, dec_deg), _slew_started)

        ra_slew_btn.clicked.connect(_slew_radec_clicked)
        dec_slew_btn.clicked.connect(_slew_radec_clicked)

        def _slew_altaz_clicked() -> None:
            alt_deg, az_deg = target_alt_az((alt_d.value(), alt_m.value(), alt_s.value()),
                                            (az_d.value(), az_m.value(), az_s.value()))
            _command(lambda m: m.slew_to_altaz(alt_deg, az_deg), _slew_started)

        alt_slew_btn.clicked.connect(_slew_altaz_clicked)
        az_slew_btn.clicked.connect(_slew_altaz_clicked)

        # Hold a button to move, release to stop (as KStars' mount motion pad does).
        from galileo.ui.safety_host import register_stopper
        register_stopper(self, "mount jog", lambda: jog_motion.stop_all())
        jog_motion = HoldToMove(
            lambda: state.get("adapter"), lambda: combo_rate(jog_rate_combo), _axis_reversed, page,
            get_rate_index=lambda: combo_rate_index(jog_rate_combo),
            is_parked=lambda: bool(state.get("at_park")))
        state["jog_controller"] = jog_motion
        jog_rate_combo.currentIndexChanged.connect(lambda _i: jog_motion.rate_combo_changed(jog_rate_combo))

        def _reversed_toggled(axis: int, checked: bool) -> None:
            """Reversal the driver owns is set in the driver, so every INDI client sees it."""
            if state.get("adapter") is None or not state.get("driver_reversal"):
                return
            _command(lambda m: m.set_axis_reversed(axis, checked))

        primary_reversed_check.toggled.connect(lambda checked: _reversed_toggled(0, checked))
        secondary_reversed_check.toggled.connect(lambda checked: _reversed_toggled(1, checked))

        def _jog_failed(message: str) -> None:
            if "parked" in message.lower():
                self._window.statusBar().showMessage(_PARKED_MESSAGE, 6000)
            else:
                self._window.statusBar().showMessage(f"The mount would not move: {message}", 8000)

        jog_motion.failed.connect(_jog_failed, Qt.ConnectionType.QueuedConnection)
        for direction, btn in (("N", north_btn), ("S", south_btn), ("E", east_btn), ("W", west_btn),
                               *diagonal_btns.items()):
            jog_motion.attach(btn, direction)

        def _stop_clicked() -> None:
            if state.get("adapter") is None:
                return
            jog_motion.stop_all()
            try:
                jog_motion.flush()
            except Exception:
                logger.exception("Mount stop failed")
            ops.abort_slew()

        stop_btn.clicked.connect(_stop_clicked)

        def _home_clicked() -> None:
            _command(lambda m: m.find_home(), _changed)

        home_btn.clicked.connect(_home_clicked)

        def _park_clicked() -> None:
            _command(lambda m: m.park(), _changed)

        park_btn.clicked.connect(_park_clicked)

        def _unpark_clicked() -> None:
            adapter = state.get("adapter")
            if adapter is None:
                _report(ops.unpark())            # says "not connected"
                return

            def unparked(outcome) -> None:
                if _report(outcome):
                    _refresh_status(again=True)

            if unpark_in_background(adapter, unparked):
                unpark_btn.setEnabled(False)

        unpark_btn.clicked.connect(_unpark_clicked)

        def _set_park_clicked() -> None:
            def done(_adapter, _pier) -> None:
                self._window.statusBar().showMessage("Park position set to the current position.", 6000)
                QMessageBox.information(self._window, "Park position set",
                                        "The mount's current position is now its park position.")

            _command(lambda m: m.set_park_position(), done)

        set_park_btn.clicked.connect(_set_park_clicked)

        def _set_home_clicked() -> None:
            def done(_adapter, _pier) -> None:
                self._window.statusBar().showMessage("Home position set to the current position.", 6000)
                QMessageBox.information(self._window, "Home position set",
                                        "The mount's current position is now its home position.")

            _command(lambda m: m.set_home_position(), done)

        set_home_btn.clicked.connect(_set_home_clicked)

        def _set_tracking_clicked(enabled: bool) -> None:
            _command(lambda m: m.set_tracking(enabled), _changed)

        tracking_on_btn.clicked.connect(lambda: _set_tracking_clicked(True))
        tracking_off_btn.clicked.connect(lambda: _set_tracking_clicked(False))

        def _set_tracking_rate_clicked() -> None:
            rate = tracking_rate_combo.currentText()
            _command(lambda m: m.set_tracking_rate(rate))

        set_rate_btn.clicked.connect(_set_tracking_rate_clicked)

        footer_row = QHBoxLayout()
        footer_row.addStretch(1)
        from ._common import add_delete_button
        add_delete_button(self, footer_row, "mount", "mount", lambda: self._device_pages.get("mount"))
        layout.addLayout(footer_row)

        # Every labelled button gets the same size (the square N/S/E/W jog pad keeps its own).
        text_buttons = [scan_btn, connect_btn, ra_slew_btn, dec_slew_btn, alt_slew_btn, az_slew_btn,
                        set_rate_btn, tracking_on_btn, tracking_off_btn,
                        home_btn, set_home_btn, park_btn, unpark_btn, set_park_btn]
        # Extra width because sizeHint can under-measure the longest label under the app stylesheet (clipped text).
        uniform = QSize(max(b.sizeHint().width() for b in text_buttons) + 24,
                        max(b.sizeHint().height() for b in text_buttons))
        for b in text_buttons:
            b.setFixedSize(uniform)

        def save_mount_config() -> None:
            if self._current_pier is None:
                self._window.statusBar().showMessage(
                    "Select an Observatory and Pier to save equipment settings.", 4000
                )
                return
            from galileo.observatory import save_device_config
            save_device_config(
                self._current_pier, "mount",
                driver=driver_combo.currentText(), server=server_edit.text().strip(),
                port=port_spin.value(), device_name=device_combo.currentText().strip() or None, startup_order=startup_spin.value(),
                mount_limits=_current_limits(),
            )
            logger.info(
                "Saved mount settings for Pier %r: %s %s:%s, device: %s",
                self._current_pier.name, driver_combo.currentText(), server_edit.text().strip(),
                port_spin.value(), device_combo.currentText().strip() or "(none)",
            )
            self._window.statusBar().showMessage(
                f"Saved mount settings for Pier {self._current_pier.name!r}.", 4000
            )

        install_autosave(page, save_mount_config)

        def reload_page() -> None:
            cfg = None
            if self._current_pier is not None:
                from galileo.observatory import get_device_config
                try:
                    cfg = get_device_config(self._current_pier, "mount")
                except Exception:
                    logger.exception("Could not load saved mount config")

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
            from galileo.current_object import pier_key
            from galileo.observatory import mount_limits_from_config
            guard_state["note"] = None
            guard_state["last_flip"] = None
            for widget in limit_widgets:
                widget.blockSignals(True)
            try:
                _show_limits(mount_limits_from_config(cfg))
            finally:
                for widget in limit_widgets:
                    widget.blockSignals(False)
            _limits_changed()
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
            """Pier-level Disconnect button: tear down this Pier's mount connection."""
            from galileo.current_object import pier_key
            adapter = adapters_by_pier.pop(pier_key(self._current_pier), None)
            if adapter is None:
                return
            MountOps(lambda: adapter).disconnect()
            state["adapter"] = None
            _apply_status({})
            self._window.statusBar().showMessage("Mount disconnected.", 4000)

        status_timer = QTimer(page)
        status_timer.timeout.connect(_when_visible(page, _refresh_status))
        status_timer.start(2000)

        # Unlike the status display above, the limit/flip monitor must keep watching while another
        # page (Imaging, Sessions) is in front, so it is not gated on this page being visible.
        guard_timer = QTimer(page)
        guard_timer.timeout.connect(_guard_tick)
        if not os.environ.get("GALILEO_DISABLE_MOUNT_GUARD"):     # diagnostic switch for crash hunting
            guard_timer.start(5000)

        state["reload"] = reload_page
        state["autoconnect"] = autoconnect_page
        state["disconnect"] = disconnect_page
        state["connected"] = lambda: state.get("adapter") is not None
        # The jog pad's axis reversal, so the Imaging page's nudge pad points the same way.
        state["axis_reversed"] = _axis_reversed
        state["sync_manual_motion"] = lambda: _sync_manual_motion(state.get("last_status") or {})
        state["adapter_for"] = adapters_by_pier.get      # any Pier's mount, by pier_key (multi-Pier sessions)
        self._device_pages["mount"] = state
        reload_page()

        return page
