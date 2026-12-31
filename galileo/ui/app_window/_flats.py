# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Flats Assistant dialog (CAL-060/CAL-070), opened from the Imaging page's Flats button."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import logging

from ._assistant_dialog import (
    _AssistantDialog, new_masters_check, refresh_assistant_buttons, register_assistant, reopen_assistant,
    start_masters,
)
from ._common import _camera_backend_key_for_slot, _new_form_layout
from ._threads import _FlatsThread

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ._state import AppWindowState


class _FlatsDialog(_AssistantDialog):
    """Modeless; ESC, the title bar's X and the Close button hide it rather than close it
    while a flats run is going — the run on its background ``_FlatsThread`` is still
    updating this dialog's widgets through connected signals, so it must not be destroyed."""


class AppWindowFlatsMixin:
    def _flats_observing_location(self: AppWindowState, pier=None):
        """The Pier's (default: the selected one's) Observatory as a
        ``galileo.planning.visibility.ObservingLocation`` — needed for Sky
        Flats' twilight check and its East-vantage-point slew (CAL-070).
        ``None`` if no Pier is selected or its Observatory has no
        latitude/longitude set yet (Planning > the Observatory's own fields)."""
        pier = self._current_pier if pier is None else pier
        if pier is None:
            return None
        try:
            observatory = pier.observatory
        except Exception:
            return None
        if observatory.latitude is None or observatory.longitude is None:
            return None
        from galileo.planning.visibility import ObservingLocation
        return ObservingLocation(
            name=observatory.name, latitude=observatory.latitude, longitude=observatory.longitude,
            elevation_m=getattr(observatory, "elevation_m", None) or 0.0,
        )

    def _open_flats_dialog(self: AppWindowState, service) -> None:
        """Open the Flats Assistant (CAL-060): Flat Method (Sky Flats /
        Observatory Panel / Flat Panel), an Exposure field left blank to
        calculate it, Number of Frames, a Filter field (with an All option
        that repeats the run for every filter, CAL-020), an Average/Median
        ADU Method, and an Exposure Increment step.

        Sky Flats (CAL-070) checks the sky is currently within local
        dawn/dusk twilight, slews the mount to a star-poor vantage point in
        the East and turns tracking off, then adaptively converges each
        frame's exposure toward 50% of the camera's Max Well Depth
        (Equipment > Camera) before saving it. Flat Panel and Observatory
        Panel (CAL-090) run ``CalibrationService.run_panel_flats_all_filters``;
        Flat Panel is only selectable while a flat panel is connected. The
        run is off-thread (``_FlatsThread``); a ``FlatCalibrationError`` is
        shown to the user.

        The dialog is modeless and per Pier: Hide (or switching Piers) removes it from the
        screen while the run continues, and the Flats… button reopens it with live progress."""
        from PySide6.QtWidgets import (
            QCheckBox, QComboBox, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout,
            QLabel, QMessageBox, QPushButton, QSpinBox, QVBoxLayout,
        )
        from galileo.calibration import ADU_METHODS, FLAT_METHODS, CalibrationService
        from galileo.current_object import pier_key

        key = pier_key(self._current_pier)
        if reopen_assistant(self, "flats", key):
            return

        camera = self._camera_backends.get(_camera_backend_key_for_slot(self._active_camera_slot))
        if camera is None:
            QMessageBox.information(self._window, "No camera connected", self.camera_not_connected_message())
            return

        from galileo.ui.help import tag_help_screen
        dialog = tag_help_screen(_FlatsDialog(self._window), "imaging.flats")
        dialog.setWindowTitle("Flats Assistant")
        register_assistant(self, "flats", key, dialog)
        pier_name = getattr(self._current_pier, "name", "") or "this Pier"
        outer = QVBoxLayout(dialog)
        form = _new_form_layout()
        outer.addLayout(form)

        method_combo = QComboBox()
        method_combo.addItems(FLAT_METHODS)
        form.addRow("Flat Method", method_combo)

        exposure_spin = QDoubleSpinBox()
        exposure_spin.setRange(0.001, 3600.0)
        exposure_spin.setDecimals(3)
        exposure_spin.setSuffix(" s")
        exposure_spin.setToolTip(
            "The exposure the run starts from. A panel's exposure is never allowed to climb above 5 times "
            "this (the panel is made brighter instead), so start near what normally works. After a "
            "successful run the final exposure is saved here for this Pier and flat method."
        )
        form.addRow("Initial Exposure", exposure_spin)

        led_spin = QSpinBox()
        led_spin.setRange(1, 255)
        led_spin.setToolTip(
            "Flat Panel only: the panel brightness (1-255) the run starts at; the light is switched on at "
            "this level and confirmed on before the first exposure. After a successful run the final level "
            "is saved here for this Pier."
        )
        form.addRow("Initial LED Level", led_spin)

        cover_spin = QDoubleSpinBox()
        cover_spin.setRange(0.0, 300.0)
        cover_spin.setDecimals(1)
        cover_spin.setSuffix(" s")
        cover_spin.setToolTip(
            "Flat Panel only: an extra pause after the cover is reported closed, before the light is switched "
            "on and the first exposure starts. Raise it if the first frame is taken with the cover not fully "
            "closed (some panels report closed while still moving)."
        )
        form.addRow("Cover Close Delay", cover_spin)

        count_spin = QSpinBox()
        count_spin.setRange(1, 999)
        count_spin.setValue(10)
        form.addRow("Number of Frames", count_spin)

        filter_combo = QComboBox()
        wheel = self._active_filter_wheel()
        filter_names = [str(n) for n in (getattr(wheel, "filter_names", None) or [])] if wheel is not None else []
        filter_combo.addItem("All")
        filter_combo.addItems(filter_names)
        filter_combo.setToolTip(
            "All repeats the run for every filter in turn, cycling the filter wheel (CAL-020)."
            if filter_names else "No filter wheel connected — Sky Flats will run with no filter selection."
        )
        form.addRow("Filter", filter_combo)

        adu_method_combo = QComboBox()
        adu_method_combo.addItems(ADU_METHODS)
        form.addRow("Method", adu_method_combo)

        dark_flats_check = QCheckBox("Take dark flats afterwards")
        dark_flats_check.setToolTip(
            "After the flats, take the same number of dark frames per filter at that filter's final flat "
            "exposure, with the same gain and binning and at the sensor's temperature then, filed in the "
            "Library as dark flats for calibrating the flats. The sensor must see no light: a Flat Panel is "
            "switched off with its cover closed; for any other method the scope must already be capped "
            "(or the camera's shutter must close for dark frames)."
        )
        form.addRow("", dark_flats_check)

        masters_check = new_masters_check()
        form.addRow("", masters_check)

        status_label = QLabel("")
        status_label.setObjectName("StatusHint")
        status_label.setWordWrap(True)
        outer.addWidget(status_label)

        fields = (method_combo, exposure_spin, count_spin, filter_combo, adu_method_combo, led_spin, cover_spin, dark_flats_check,
                  masters_check)

        button_row = QHBoxLayout()
        start_btn = QPushButton("Start")
        start_btn.setObjectName("AccentButton")
        button_row.addWidget(start_btn)
        stop_btn = QPushButton("Stop")
        stop_btn.setEnabled(False)
        button_row.addWidget(stop_btn)
        button_row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        button_row.addWidget(buttons)
        outer.addLayout(button_row)

        run_state: dict[str, Any] = {"service": None, "method": "Sky Flats", "count": 0}

        from galileo.observatory import (
            configured_flat_method, get_flats_cover_settle, get_flats_start, set_flats_cover_settle,
            set_flats_start,
        )

        def load_start_values(*_) -> None:
            """The Pier's saved starting exposure/LED level for the chosen method (defaults if none yet)."""
            exposure, level = get_flats_start(self._current_pier, method_combo.currentText())
            exposure_spin.setValue(exposure)
            led_spin.setValue(level)
            led_spin.setEnabled(method_combo.currentText() == "Flat Panel" and not dialog.running)
            cover_spin.setEnabled(method_combo.currentText() == "Flat Panel" and not dialog.running)

        def _connected_flat_panel():
            return (self._device_pages.get("flat_panel") or {}).get("adapter")

        # Flat Panel needs a connected panel device (CAL-090); disable that entry otherwise.
        panel_index = method_combo.findText("Flat Panel")
        if panel_index >= 0 and _connected_flat_panel() is None:
            item = method_combo.model().item(panel_index)
            if item is not None:
                item.setEnabled(False)
                item.setToolTip("Connect a flat panel on Equipment > Flat Panel to use this method.")

        def set_running(running: bool) -> None:
            dialog.running = running
            start_btn.setEnabled(not running)
            stop_btn.setEnabled(running)
            for field in fields:
                field.setEnabled(not running)
            led_spin.setEnabled(not running and method_combo.currentText() == "Flat Panel")
            cover_spin.setEnabled(not running and method_combo.currentText() == "Flat Panel")
            # While a run is going the dialog can only be hidden, never closed.
            buttons.button(QDialogButtonBox.StandardButton.Close).setText("Hide" if running else "Close")
            refresh_assistant_buttons(self)

        def on_filter_start(filter_name: str, index: int, total: int) -> None:
            status_label.setText(f"Filter {filter_name or '(none)'} ({index} of {total})…")

        def on_frame_done(filter_name: str, frame_index: int, frame_total: int) -> None:
            status_label.setText(
                f"Filter {filter_name or '(none)'}: frame {frame_index} of {frame_total} captured."
            )
            if not dialog.isVisible():
                self._window.statusBar().showMessage(
                    f"Flats ({pier_name}): filter {filter_name or '(none)'}, "
                    f"frame {frame_index} of {frame_total} captured.", 3000,
                )

        def finished(results) -> None:
            total_frames = sum(r.frames_captured for r in results)
            summary = f"{run_state['method']} done — {total_frames} frame(s) captured."
            svc = run_state["service"]
            complete = (bool(results) and svc is not None and not svc.stop_requested
                        and all(r.frames_captured >= run_state["count"] for r in results))
            if complete:
                # A good run: start the next one from where this one ended up.
                last = results[-1]
                level = last.final_brightness if run_state["method"] == "Flat Panel" else None
                try:
                    set_flats_start(self._current_pier, run_state["method"], last.final_exposure_s, level)
                    logger.info("Flats: saved start values for %s: exposure %.4g s, LED level %s",
                                run_state["method"], last.final_exposure_s, level)
                    if method_combo.currentText() == run_state["method"]:
                        load_start_values()
                except Exception:
                    logger.exception("Could not save the flats start values")
            ids = list(run_state["frames"].library_ids)
            if masters_check.isChecked() and ids and not svc.stop_requested:
                stop_btn.setEnabled(False)          # the capture is over; the dialog still only hides
                status_label.setText(f"{summary} Creating masters…")
                self._flats_threads[key] = start_masters(
                    self, ids, lambda text: status_label.setText(f"{summary} {text}…"),
                    lambda message: end_run(f"{summary} {message}"))
                return
            end_run(summary)

        def end_run(summary: str) -> None:
            self._flats_threads.pop(key, None)
            set_running(False)
            status_label.setText(summary)
            self._window.statusBar().showMessage(f"{summary} ({pier_name})", 6000)
            images = getattr(getattr(self, "_library_screens", None), "images", None)
            if images is not None:
                try:
                    images.load_fits_data()
                except Exception:
                    logger.exception("Could not refresh Library > Images after a flats run")

        def failed(message: str) -> None:
            self._flats_threads.pop(key, None)
            set_running(False)
            name = run_state["method"]
            logger.error("%s failed: %s", name, message)
            status_label.setText(f"Failed: {message}")
            self._window.statusBar().showMessage(f"{name} failed on {pier_name} — see log.", 6000)
            # A modal message box would lock out every other Pier; bring the dialog back instead
            # (when the user is on this Pier), where the status line shows the error.
            if pier_key(self._current_pier) == key:
                reopen_assistant(self, "flats", key)

        def start() -> None:
            method = method_combo.currentText()
            run_state["method"] = method
            panel = _connected_flat_panel()
            if method == "Flat Panel" and panel is None:
                QMessageBox.warning(
                    self._window, "No flat panel connected",
                    "Flat Panel flats need a connected flat panel (Equipment > Flat Panel).",
                )
                return

            location = None
            if method == "Sky Flats":
                location = self._flats_observing_location()
                from galileo.planning.visibility import is_twilight
                if location is None or not is_twilight(location):
                    QMessageBox.warning(
                        self._window, "Outside twilight",
                        "Sky Flats only works during local dawn or dusk twilight — the sky is either "
                        "still bright (daylight) or already fully dark right now. Set the Observatory's "
                        "latitude/longitude if this looks wrong.",
                    )
                    return

            camera_cfg = None
            try:
                from galileo.observatory import get_device_config
                camera_cfg = get_device_config(self._current_pier, "camera", slot=self._active_camera_slot)
            except Exception:
                logger.exception("Could not load the camera's configuration for %s", method)
            max_well_depth = camera_cfg.max_well_depth if camera_cfg is not None else None
            if not max_well_depth:
                QMessageBox.warning(
                    self._window, "No Max Well Depth set",
                    f"{method} needs the camera's Max Well Depth set on Equipment > Camera to work "
                    "out the target ADU (exposure, or panel brightness for a Flat Panel).",
                )
                return

            dark_flats = dark_flats_check.isChecked()
            if dark_flats and method != "Flat Panel":
                answer = QMessageBox.question(
                    self._window, "Dark flats need a dark sensor",
                    f"{method} has no panel to switch off. Dark flats are only valid if no light reaches the "
                    "sensor — cap the scope (or use a camera whose shutter closes for dark frames) before "
                    "they start, which is after the flats.\n\nTake dark flats anyway?",
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return

            mount = (self._device_pages.get("mount") or {}).get("adapter")
            from galileo.ui.imaging import ImagingService
            frames = ImagingService(camera=camera)
            frames.auto_save_to_library = True
            frames.pier_key = key       # announces each flat, so the Imaging preview (and remote clients) show it
            frames.frame_context = self._imaging_frame_context()
            frames.scratch_dir = service._scratch_folder() / "flats"
            svc = CalibrationService(
                camera=camera, filter_wheel=wheel, flat_panel=panel if method == "Flat Panel" else None,
                mount=mount, output_dir=frames.scratch_dir,
                frames=frames, pier_name=getattr(self._current_pier, "name", "") or "",
            )
            run_state["service"] = svc
            run_state["frames"] = frames
            from galileo.ui.safety_host import register_stopper
            register_stopper(self, f"flats assistant {key}", svc.request_stop)

            filter_selected = filter_combo.currentText()
            filters = None if filter_selected == "All" else [filter_selected]
            exposure_s = exposure_spin.value()
            run_state["count"] = count_spin.value()
            set_flats_cover_settle(self._current_pier, cover_spin.value())
            # Smallest exposure step while hunting: a tenth of the starting exposure.
            increment_s = max(0.001, exposure_s * 0.1)

            thread = _FlatsThread(
                svc, filters, count_spin.value(), max_well_depth, location,
                adu_method_combo.currentText(), exposure_s, increment_s, self._window,
                method=method, dark_flats=dark_flats,
                initial_brightness=led_spin.value() if method == "Flat Panel" else None,
                cover_settle_s=cover_spin.value() if method == "Flat Panel" else None,
            )
            # Parented to the window, not the dialog: the dialog is deleted when closed idle, which
            # must never take a thread that is still returning from run() down with it.
            thread.finished.connect(thread.deleteLater)
            from PySide6.QtCore import Qt
            thread.filter_started.connect(on_filter_start, Qt.ConnectionType.QueuedConnection)
            thread.frame_done.connect(on_frame_done, Qt.ConnectionType.QueuedConnection)
            thread.finished_ok.connect(finished, Qt.ConnectionType.QueuedConnection)
            thread.failed.connect(failed, Qt.ConnectionType.QueuedConnection)
            self._flats_threads[key] = thread
            set_running(True)
            status_label.setText("Starting…")
            thread.start()

        def stop() -> None:
            svc = run_state["service"]
            if svc is not None:
                svc.request_stop()
            status_label.setText("Stopping after the current frame…")

        # Default to the flat panel set up on Equipment > Flat Panel (a Flat Panel needs it connected).
        configured = configured_flat_method(self._current_pier)
        if configured == "Observatory Panel" or (configured == "Flat Panel" and _connected_flat_panel() is not None):
            method_combo.setCurrentText(configured)
        cover_spin.setValue(get_flats_cover_settle(self._current_pier))
        method_combo.currentIndexChanged.connect(load_start_values)
        load_start_values()
        start_btn.clicked.connect(start)
        stop_btn.clicked.connect(stop)
        buttons.rejected.connect(dialog.reject)

        dialog.show()
