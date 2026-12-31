# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The top bar's AutoConfigure button and dialog (EQP-080): find the Pier's equipment on one server."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from galileo.autoconfigure import (
    AUTO_KINDS, IGNORE, PRIMARY, SECONDARY, Cancelled, apply_choices, detect, devices_from_roles,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ._state import AppWindowState


class AppWindowAutoConfigureMixin:
    def _on_autoconfigure_clicked(self: AppWindowState) -> None:
        """Top bar AutoConfigure: ask for a server and the equipment on it, detect each kind (asking which
        one where the server has several), then save and connect everything found."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (
            QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
            QMessageBox, QSpinBox, QVBoxLayout,
        )
        from galileo.ui.help import tag_help_screen
        from ._common import _DEFAULT_PORTS, DEFAULT_SERVER, ServerEdit

        pier = self._current_pier
        if pier is None:
            return

        dialog = tag_help_screen(QDialog(self._window), "autoconfigure")
        dialog.setWindowTitle(f"AutoConfigure — Pier {pier.name}")
        dialog.setModal(True)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(
            "Choose the server the equipment is connected to and tick what is present on it.\n"
            "Detect finds each device, asks which one where there are several, then saves and connects them."))

        form = QFormLayout()
        driver_combo = QComboBox()
        driver_combo.addItems(["INDI", "Alpaca"])
        server_edit = ServerEdit()
        port_spin = QSpinBox()
        port_spin.setRange(1, 65535)
        form.addRow("Driver", driver_combo)
        form.addRow("Server", server_edit)
        form.addRow("Port", port_spin)
        layout.addLayout(form)

        # Start from the Pier's saved server, else the connection last used this session.
        driver, server, port = "INDI", DEFAULT_SERVER, _DEFAULT_PORTS["INDI"]
        try:
            from galileo.observatory import find_indi_server
            found = find_indi_server(pier)
        except Exception:
            logger.exception("Could not read the Pier's saved INDI server")
            found = None
        remembered = getattr(self, "_session_connection", None)
        if found is not None:
            server, port = found
        elif remembered is not None:
            driver, server, port = remembered
        driver_combo.setCurrentText(driver)
        server_edit.setText(server)
        port_spin.setValue(port)
        driver_combo.currentTextChanged.connect(lambda name: port_spin.setValue(_DEFAULT_PORTS.get(name, port_spin.value())))

        checks = {}
        for kind in AUTO_KINDS:
            check = QCheckBox(kind.label)
            check.setChecked(kind.key in ("camera", "mount"))
            checks[kind.key] = check
            layout.addWidget(check)

        status = QLabel("")
        status.setWordWrap(True)
        layout.addWidget(status)

        buttons = QDialogButtonBox()
        detect_btn = buttons.addButton("Detect", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel_btn = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        detect_btn.setObjectName("AccentButton")
        layout.addWidget(buttons)

        run = {"busy": False, "cancelled": False}

        def cancel() -> None:
            if run["busy"]:
                run["cancelled"] = True          # takes effect at the next step
                status.setText("Cancelling…")
            else:
                dialog.reject()

        cancel_btn.clicked.connect(cancel)
        dialog.rejected.connect(lambda: run.__setitem__("cancelled", True))

        def choose(kind, names: list[str]):
            """Ask for a role for each of the several devices of *kind*: Primary, Secondary (where the Pier can
            have more than one) or Ignore. ``None`` when the person cancels."""
            from PySide6.QtWidgets import QButtonGroup, QGridLayout, QRadioButton
            roles = [PRIMARY, SECONDARY, IGNORE] if kind.multi else [PRIMARY, IGNORE]
            ask = QDialog(dialog)
            ask.setWindowTitle(f"Choose {kind.label}")
            box = QVBoxLayout(ask)
            box.addWidget(QLabel(f"The server has {len(names)} devices of this type. Give each a role."))
            grid = QGridLayout()
            groups: dict[str, QButtonGroup] = {}
            for col, role in enumerate(roles, start=1):
                grid.addWidget(QLabel(role), 0, col)
            for row, name in enumerate(names, start=1):
                grid.addWidget(QLabel(name), row, 0)
                group = groups[name] = QButtonGroup(ask)
                for col, role in enumerate(roles, start=1):
                    radio = QRadioButton()
                    radio.setProperty("role", role)
                    radio.setChecked(role == (PRIMARY if row == 1 else IGNORE))
                    group.addButton(radio)
                    grid.addWidget(radio, row, col)
            box.addLayout(grid)
            ok = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            box.addWidget(ok)
            ok.rejected.connect(ask.reject)

            def accept() -> None:
                picked = {n: g.checkedButton().property("role") for n, g in groups.items()}
                if devices_from_roles(picked) is None:
                    QMessageBox.information(ask, "AutoConfigure", "Choose at most one Primary, and a Primary "
                                            "if you choose any Secondary.")
                    return
                ask.accept()

            ok.accepted.connect(accept)
            if not ask.exec():
                return None
            return devices_from_roles({n: g.checkedButton().property("role") for n, g in groups.items()})

        def progress(text: str) -> None:
            status.setText(text)
            QApplication.processEvents()

        def do_detect() -> None:
            keys = [k for k, check in checks.items() if check.isChecked()]
            host = server_edit.text().strip()
            if not host:
                QMessageBox.information(dialog, "AutoConfigure", "Enter the server's name or address.")
                return
            if not keys:
                QMessageBox.information(dialog, "AutoConfigure", "Tick at least one kind of equipment.")
                return
            driver_name, port_no = driver_combo.currentText(), port_spin.value()
            run.update(busy=True, cancelled=False)
            detect_btn.setEnabled(False)
            dialog.setCursor(Qt.CursorShape.WaitCursor)
            try:
                result = detect(keys, driver_name, host, port_no, choose,
                                should_cancel=lambda: (QApplication.processEvents(), run["cancelled"])[1],
                                progress=progress)
            except Cancelled:
                status.setText("Cancelled — nothing was changed.")
                run["busy"] = False
                detect_btn.setEnabled(True)
                dialog.unsetCursor()
                return
            run["busy"] = False
            dialog.unsetCursor()
            try:
                saved = apply_choices(pier, driver_name, host, port_no, result.chosen)
            except Exception:
                logger.exception("AutoConfigure could not save the equipment for Pier %r", pier.name)
                QMessageBox.warning(dialog, "AutoConfigure", "Could not save the equipment — see log.")
                detect_btn.setEnabled(True)
                return
            dialog.accept()
            self._autoconfigure_connect(saved)
            lines = []
            for k in AUTO_KINDS:
                for i, name in enumerate(result.chosen.get(k.key, [])):
                    lines.append(f"{k.label}{' (secondary)' if i else ''}: {name}")
            if result.missing:
                lines.append("Not found: " + ", ".join(result.missing))
            if result.failed:
                lines.append("Could not scan (see log): " + ", ".join(result.failed))
            QMessageBox.information(self._window, "AutoConfigure",
                                    "\n".join(lines) if lines else "Nothing was detected.")

        detect_btn.clicked.connect(do_detect)
        dialog.exec()

    def _autoconfigure_connect(self: AppWindowState, keys: list[str]) -> None:
        """Make the Equipment pages show and connect what AutoConfigure saved: drop a page's old connection,
        reload it from the saved configuration, connect the Pier's devices, then run Download Info on the
        cameras so their pixel size and sensor dimensions are filled in."""
        for key in keys:
            state = self._device_pages.get(key) or {}
            disconnect, reload = state.get("disconnect"), state.get("reload")
            try:
                if disconnect is not None:
                    disconnect()
                if reload is not None:
                    reload()
            except Exception:
                logger.exception("AutoConfigure could not refresh the %s page", key)
        self._connect_all_pier_devices()
        download_info = (self._device_pages.get("camera") or {}).get("download_info")
        if "camera" in keys and download_info is not None:
            try:
                download_info()
            except Exception:
                logger.exception("AutoConfigure could not download the camera information")
