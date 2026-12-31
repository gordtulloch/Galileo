# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Planning > Search's "Add Object Manually" dialog (SKY-140)."""

from __future__ import annotations

import logging

from galileo.derotation import parse_sexagesimal

logger = logging.getLogger(__name__)


def parse_position(ra_text: str, dec_text: str) -> tuple[float, float]:
    """(RA, Dec) in degrees from RA typed in hours and Dec in degrees, each as ``h m s`` / ``d m s``
    (spaces or colons) or one decimal number. Raises ``ValueError`` with a message for the user."""
    values = []
    for label, text, lowest, highest in (("RA", ra_text, 0.0, 24.0), ("Dec", dec_text, -90.0, 90.0)):
        parts = text.replace(":", " ").split()
        try:
            value = parse_sexagesimal(text)
            if len(parts) > 3 or any(not 0 <= float(p) < 60 for p in parts[1:]):
                raise ValueError
        except ValueError:
            raise ValueError(f"{label} is not a coordinate.") from None
        if not (lowest <= value <= highest) or (label == "RA" and value == highest):
            raise ValueError(f"{label} must be between {lowest:g} and {highest:g}.")
        values.append(value)
    return values[0] * 15.0, values[1]


def open_add_object_dialog(parent, atlas, name: str = ""):
    """Ask for an object's details and store it in *atlas*; returns it, or ``None`` if cancelled."""
    from PySide6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit,
    )

    from galileo.planning.sky_atlas import ObjectType

    dialog = QDialog(parent)
    dialog.setWindowTitle("Add Object Manually")
    dialog.setMinimumWidth(360)
    form = QFormLayout(dialog)

    name_edit = QLineEdit(name)
    form.addRow("Name", name_edit)
    ra_edit = QLineEdit()
    ra_edit.setPlaceholderText("hours, e.g. 05 34 31.9")
    form.addRow("RA (J2000)", ra_edit)
    dec_edit = QLineEdit()
    dec_edit.setPlaceholderText("degrees, e.g. +22 00 52")
    form.addRow("Dec (J2000)", dec_edit)
    type_combo = QComboBox()
    for t in ObjectType:
        type_combo.addItem(t.value)
    type_combo.setCurrentText(ObjectType.OTHER.value)
    form.addRow("Object type", type_combo)
    magnitude = QDoubleSpinBox()
    magnitude.setRange(-30.0, 99.0)
    magnitude.setValue(99.0)
    magnitude.setToolTip("99 means unknown.")
    form.addRow("Magnitude", magnitude)
    size = QDoubleSpinBox()
    size.setRange(0.0, 6000.0)
    size.setSuffix(" arcmin")
    size.setToolTip("0 means unknown.")
    form.addRow("Size", size)

    message = QLabel("")
    message.setObjectName("StatusHint")
    message.setWordWrap(True)
    form.addRow(message)

    added: list = []

    def save() -> None:
        try:
            ra_deg, dec_deg = parse_position(ra_edit.text(), dec_edit.text())
            added.append(atlas.add_manual_object(
                name_edit.text(), ra_deg, dec_deg, ObjectType(type_combo.currentText()),
                magnitude.value(), size.value()))
        except ValueError as exc:
            message.setText(str(exc))
            return
        except Exception:
            logger.exception("Could not add %r", name_edit.text())
            message.setText("Could not save the object — see the log.")
            return
        dialog.accept()

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(save)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)

    return added[0] if dialog.exec() == QDialog.DialogCode.Accepted and added else None
