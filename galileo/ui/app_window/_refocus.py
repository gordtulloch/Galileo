# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Refocus dialog, opened from the Imaging page's Refocus button (IMG-230), and the glue that lets a
running capture series autofocus between exposures."""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING

from galileo.refocus import (
    SOURCE_LABELS, RefocusMonitor, RefocusSettings, load_refocus_settings, save_refocus_settings,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ._state import AppWindowState


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


class AppWindowRefocusMixin:
    def _refocus_sources(self: AppWindowState, service, key) -> dict:
        """Devices that can report a temperature right now: ``{source id: reader}``, each reader returning
        °C or ``None``. Read from the capture thread, so they only use values the adapters already hold."""
        def camera() -> float | None:
            return service._sensor_temperature()

        def focuser() -> float | None:
            adapter = ((self._device_pages.get("focuser") or {}).get("adapter_for") or (lambda _k: None))(key)
            if adapter is None:
                return None
            value = _number(getattr(adapter, "temperature", None))
            if value is None:
                getter = getattr(adapter, "get_temperature", None)
                value = _number(getter()) if callable(getter) else None
            return value

        def weather() -> float | None:
            getter = (self._device_pages.get("weather") or {}).get("get_latest_readings")
            return _number((getter() if getter else {}).get("temperature"))

        readers = {"camera": camera, "focuser": focuser, "weather": weather}
        available = {}
        for source, reader in readers.items():
            try:
                if reader() is not None:
                    available[source] = reader
            except Exception:
                logger.debug("Temperature source %s is not available", source, exc_info=True)
        return available

    def _attach_refocus(self: AppWindowState, service) -> None:
        """Wire *service* to the Pier's saved Refocus settings before a capture starts. The monitor is kept
        while the settings are unchanged, so a looping capture keeps its frame count and temperature baseline."""
        from galileo.current_object import pier_key
        key = pier_key(self._current_pier)
        settings = load_refocus_settings(str(key))
        if not settings.active:
            service.refocus_monitor = service.refocus_runner = service.temperature_reader = None
            return
        if service.refocus_monitor is None or service.refocus_monitor.settings != settings:
            service.refocus_monitor = RefocusMonitor(settings)
        pier = self._current_pier

        def read_temperature() -> float | None:
            reader = self._refocus_sources(service, key).get(settings.temp_source)
            return reader() if reader is not None else None

        async def run_autofocus(reason: str) -> bool:
            from galileo.autofocus import AutofocusService
            from galileo.dark_master import rig_names
            from galileo.observatory import get_autofocus_params, get_filter_offset_steps
            focuser = ((self._device_pages.get("focuser") or {}).get("adapter_for") or (lambda _k: None))(key)
            if focuser is None:
                raise RuntimeError("no focuser is connected (Equipment > Focuser)")
            params = get_autofocus_params(pier)
            af = AutofocusService(
                camera=service._camera, focuser=focuser, exposure_s=params.exposure_s, binning=params.binning,
                backlash_compensation=params.backlash_compensation, pier_key=key,
                filter_offsets=get_filter_offset_steps(pier), gain=service.gain or None,
                settle_s=params.settle_s, rig=rig_names(pier, service._camera),
                offset=service.offset or None)
            af._current_position = int(getattr(focuser, "position", 0) or 0)
            result = await af.run(step_size=params.step_size, num_points=params.num_points)
            return bool(result.success)

        service.refocus_runner = run_autofocus
        service.temperature_reader = read_temperature

    def _open_refocus_dialog(self: AppWindowState, service) -> None:
        """Choose when a running capture refocuses on its own: after a temperature change, when HFR climbs
        past a threshold, and/or every N exposures. Saved per Pier and used by the next Capture or Loop."""
        from PySide6.QtWidgets import (
            QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout, QLabel,
            QSpinBox, QVBoxLayout,
        )
        from galileo.current_object import pier_key
        from galileo.ui.help import tag_help_screen

        key = pier_key(self._current_pier)
        settings = load_refocus_settings(str(key))
        sources = self._refocus_sources(service, key)

        dialog = tag_help_screen(QDialog(self._window), "imaging.refocus")
        dialog.setWindowTitle("Refocus")
        outer = QVBoxLayout(dialog)
        intro = QLabel("Run an autofocus automatically between exposures when any ticked condition is met. "
                       "It uses the autofocus settings in Options > Focus and the connected focuser.")
        intro.setWordWrap(True)
        outer.addWidget(intro)
        grid = QGridLayout()
        outer.addLayout(grid)

        temp_check = QCheckBox("Temperature change of")
        temp_check.setChecked(settings.temp_enabled)
        temp_check.setToolTip("Refocus when the chosen temperature has moved this far from where it was at the last focus.")
        temp_spin = QDoubleSpinBox()
        temp_spin.setRange(0.1, 50.0)
        temp_spin.setDecimals(1)
        temp_spin.setSingleStep(0.5)
        temp_spin.setSuffix(" °C")
        temp_spin.setValue(settings.temp_delta_c)
        source_combo = QComboBox()
        for source, reader in sources.items():
            source_combo.addItem(f"{SOURCE_LABELS[source]} ({reader():.1f} °C)", source)
        if not sources:
            source_combo.addItem("No device reports a temperature", "")
        elif settings.temp_source in sources:
            source_combo.setCurrentIndex(source_combo.findData(settings.temp_source))
        source_combo.setEnabled(bool(sources))
        source_combo.setToolTip("The device whose temperature is watched. Only devices connected and reporting a "
                                "temperature are listed: the camera sensor, the focuser, the weather station.")
        grid.addWidget(temp_check, 0, 0)
        grid.addWidget(temp_spin, 0, 1)
        grid.addWidget(QLabel("from"), 0, 2)
        grid.addWidget(source_combo, 0, 3)

        hfr_check = QCheckBox("HFR above")
        hfr_check.setChecked(settings.hfr_enabled)
        hfr_check.setToolTip("Measure the HFR (half-flux radius, in pixels) of every frame and refocus when it "
                             "exceeds this value. Frames with too few stars are ignored.")
        hfr_spin = QDoubleSpinBox()
        hfr_spin.setRange(0.5, 50.0)
        hfr_spin.setDecimals(2)
        hfr_spin.setSingleStep(0.1)
        hfr_spin.setValue(settings.hfr_threshold)
        grid.addWidget(hfr_check, 1, 0)
        grid.addWidget(hfr_spin, 1, 1)

        frames_check = QCheckBox("Every")
        frames_check.setChecked(settings.frames_enabled)
        frames_check.setToolTip("Refocus after this many light exposures since the last focus.")
        frames_spin = QSpinBox()
        frames_spin.setRange(1, 999)
        frames_spin.setSuffix(" exposures")
        frames_spin.setValue(settings.frames_every)
        grid.addWidget(frames_check, 2, 0)
        grid.addWidget(frames_spin, 2, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        outer.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        chosen = RefocusSettings(
            temp_enabled=temp_check.isChecked() and bool(source_combo.currentData()),
            temp_delta_c=temp_spin.value(), temp_source=source_combo.currentData() or settings.temp_source,
            hfr_enabled=hfr_check.isChecked(), hfr_threshold=hfr_spin.value(),
            frames_enabled=frames_check.isChecked(), frames_every=frames_spin.value())
        save_refocus_settings(str(key), chosen)
        self._attach_refocus(service)
        if service._camera is not None and chosen.active and not (self._device_pages.get("focuser") or {}).get("connected", lambda: False)():
            self._window.statusBar().showMessage("Refocus is set, but no focuser is connected (Equipment > Focuser).", 6000)
        else:
            self._window.statusBar().showMessage(
                "Refocus is on — it applies to the next Capture or Loop." if chosen.active else "Refocus is off.", 5000)
