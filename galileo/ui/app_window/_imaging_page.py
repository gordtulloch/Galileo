# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Imaging page: live preview, histogram window, manual capture and mosaic capture."""

from __future__ import annotations

from galileo.ui.later import call_later
from galileo import capture_log
from galileo.ui.dark_label import show_calibration_availability
from galileo.ui.qt_helpers import layout_widget
from typing import TYPE_CHECKING, Any

import logging

from ._common import _camera_backend_key_for_slot, _new_form_layout, _OBSTRUCTED_MESSAGE, _PARKED_MESSAGE, QWidget
from ._hold_to_move import HoldToMove, combo_rate, combo_rate_index
from ._threads import _PreviewRenderer, _CaptureThread, _MosaicCaptureThread, _AnnotateThread, unpark_in_background

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowImagingPageMixin:
    def _build_imaging_page(self: AppWindowState) -> QWidget:
        """Imaging tab (IMG-010 … IMG-100): a live, pan/zoomable auto-stretch
        preview with a Histogram window, plus manual single-exposure capture —
        modeled on the classic CCD-capture-tool
        split of capture settings on the left against preview/progress
        on the right (see assets/samples/ccd.png). Sequencing itself lives
        in the separate Sequence section; this page is for live preview and
        one-off manual shots, not a queue."""
        from PySide6.QtWidgets import (
            QWidget, QVBoxLayout, QHBoxLayout, QLabel, QGroupBox,
            QComboBox, QDoubleSpinBox, QSpinBox, QPushButton, QCheckBox, QProgressBar,
            QFrame, QFileDialog, QMessageBox, QGridLayout, QScrollArea, QMenu, QSlider, QDialog, QLineEdit,
        )
        from PySide6.QtCore import Qt, QTimer, QObject, QEvent

        from galileo.livestack import LIVE_STACK_MIN_FRAMES
        from galileo.rotator_ops import RotatorOps
        from ._threads import send_command
        from galileo.ui._image_view import ImagePreviewView, build_zoom_toolbar
        from galileo.ui.histogram_window import HistogramWindow
        from galileo.ui.help import tag_help_screen
        from galileo.ui.imaging import (
            UNKNOWN_OBJECT, exact_object_match, DEFAULT_GAIN, DEFAULT_OFFSET, ImagingService, PORTRAIT,
        )
        from galileo.ui.frame_layout import label_orientation_button, orientation_button, toggled_override

        page = QWidget()
        page.setObjectName("ImagingPage")
        root = QHBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- left: capture + view settings ----------------------------------
        # In a scroll area because the panel also holds, for a
        # portrait frame, the progress bar (IMG-120).
        settings_scroll = QScrollArea()
        settings_scroll.setFixedWidth(300)
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        settings_panel = QFrame()
        settings_panel.setObjectName("ImagingSettingsPanel")
        settings_scroll.setWidget(settings_panel)
        settings_layout = QVBoxLayout(settings_panel)
        settings_layout.setContentsMargins(16, 16, 16, 16)
        settings_layout.setSpacing(10)

        heading = QLabel("Imaging")
        heading.setObjectName("PageTitle")
        settings_layout.addWidget(heading)

        # The object the frames are of: follows the Pier's current object ("Unknown" when there is none)
        # until the user types over it. Written to the OBJECT card and used in file names.
        object_edit = QLineEdit(UNKNOWN_OBJECT)
        object_edit.setToolTip("The object being imaged, written to each frame's OBJECT header. Follows the "
                               "selected object (Star Atlas, Targets); type a name to make it the current object.")
        object_form = _new_form_layout()
        object_form.addRow("Object", object_edit)
        settings_layout.addLayout(object_form)

        capture_group = QGroupBox("Capture Settings")
        capture_form = _new_form_layout(capture_group)

        exposure_spin = QDoubleSpinBox()
        exposure_spin.setRange(0.001, 3600.0)
        exposure_spin.setDecimals(3)
        exposure_spin.setValue(5.0)
        exposure_spin.setSuffix(" s")
        capture_form.addRow("Exposure", exposure_spin)

        quantity_spin = QSpinBox()
        quantity_spin.setRange(1, 9999)
        quantity_spin.setValue(1)
        quantity_spin.setToolTip("How many frames Capture takes, one after another, with these settings (IMG-150).")
        capture_form.addRow("Quantity", quantity_spin)

        gain_spin = QSpinBox()
        gain_spin.setRange(0, 100000)
        gain_spin.setValue(DEFAULT_GAIN)
        gain_spin.setToolTip("Camera gain for each exposure. 0 leaves the camera as it is configured (IMG-150).")
        capture_form.addRow("Gain", gain_spin)

        offset_spin = QSpinBox()
        offset_spin.setRange(0, 100000)
        offset_spin.setValue(DEFAULT_OFFSET)
        offset_spin.setToolTip("Camera offset for each exposure. 0 leaves the camera as it is configured (IMG-150).")
        capture_form.addRow("Offset", offset_spin)

        bin_x_spin, bin_y_spin = QSpinBox(), QSpinBox()
        for spin, axis in ((bin_x_spin, "X"), (bin_y_spin, "Y")):
            spin.setRange(1, 8)
            spin.setValue(1)
            spin.setPrefix(f"{axis} ")
            spin.setToolTip(f"{axis} binning for each exposure; 1 is unbinned (IMG-150).")
        bin_row = QWidget()
        bin_layout = QHBoxLayout(bin_row)
        bin_layout.setContentsMargins(0, 0, 0, 0)
        bin_layout.addWidget(bin_x_spin)
        bin_layout.addWidget(bin_y_spin)
        capture_form.addRow("Binning", bin_row)

        from galileo.imaging_settings import UPLOAD_MODES, load_imaging_settings, save_imaging_settings
        upload_combo = QComboBox()
        for value, label in UPLOAD_MODES.items():
            upload_combo.addItem(label, value)
        upload_combo.setCurrentIndex(upload_combo.findData(load_imaging_settings()["upload_mode"]))
        upload_combo.setToolTip(
            "Where captured frames go (IMG-250). Save Local writes each one into the local save folder "
            "(Options > Imaging) and the Library takes it from there; Download brings it straight to "
            "Galileo; Both does that and keeps a copy in the folder.")
        capture_form.addRow("Save Mode", upload_combo)

        def upload_changed(index: int) -> None:
            settings = load_imaging_settings()
            settings["upload_mode"] = upload_combo.itemData(index)
            save_imaging_settings(settings)

        upload_combo.currentIndexChanged.connect(upload_changed)

        frame_type_combo = QComboBox()
        frame_type_combo.addItems(["Light", "Dark", "Flat", "Bias"])
        capture_form.addRow("Type", frame_type_combo)

        filter_combo = QComboBox()
        filter_combo.setEditable(True)
        filter_combo.setToolTip(
            "The filters of the filter wheel associated with the selected optics "
            "(Equipment > Optics). Connect the wheel on Equipment > Filter Wheel to fill this in."
        )
        capture_form.addRow("Filter", filter_combo)
        self._imaging_filter_combo = filter_combo
        self._refresh_imaging_filters()
        filter_combo.activated.connect(self._on_imaging_filter_activated)

        use_offsets_check = QCheckBox("Use Filter Offsets")
        use_offsets_check.setToolTip(
            "When the filter changes — here, on Equipment > Filter Wheel, or in a session — move the focuser "
            "by the difference between the two filters' offsets, so you don't have to refocus. The offsets come "
            "from the Filter Offsets assistant on the Focus screen; on by default once you have run it. "
            "Remembered for this Pier.")
        capture_form.addRow(use_offsets_check)
        self._imaging_use_offsets_check = use_offsets_check
        self._refresh_use_filter_offsets()
        use_offsets_check.toggled.connect(self._on_use_filter_offsets_toggled)

        settings_layout.addWidget(capture_group)

        cooling_group = QGroupBox("Camera Cooling")
        cooling_form = _new_form_layout(cooling_group)
        camera_temp_label = QLabel("—")
        camera_temp_label.setToolTip("The camera's sensor temperature and, when it reports one, the cooler power.")
        cooling_form.addRow("Camera Temp", camera_temp_label)
        target_temp_spin = QDoubleSpinBox()
        target_temp_spin.setRange(-60.0, 40.0)
        target_temp_spin.setDecimals(1)
        target_temp_spin.setValue(-10.0)
        target_temp_spin.setSuffix(" °C")
        target_temp_spin.setKeyboardTracking(False)     # a typed value counts once, not digit by digit
        target_temp_spin.setToolTip("The sensor temperature to cool to. Applied when Cooler on is ticked, "
                                    "and again if you change it while the cooler is on. Remembered for this camera.")
        cooling_form.addRow("Target", target_temp_spin)
        cooler_check = QCheckBox("Cooler on")
        cooler_check.setToolTip("Switch the camera's cooler on (cooling to Target) or off.")
        cooling_form.addRow(cooler_check)
        # Its own small window, opened by the Cooling button beside Refocus. Modeless, so the temperature
        # can be watched while the preview and the rest of the screen stay usable.
        cooling_dialog = QDialog(self._window)
        cooling_dialog.setObjectName("CoolingDialog")
        cooling_dialog.setWindowTitle("Camera Cooling")
        cooling_dialog.setWindowFlag(Qt.WindowType.Tool, True)
        cooling_dialog.setModal(False)
        cooling_dialog.setMinimumWidth(300)
        cooling_dialog_layout = QVBoxLayout(cooling_dialog)
        cooling_dialog_layout.setContentsMargins(12, 32, 12, 12)      # room for the ? button
        cooling_dialog_layout.addWidget(cooling_group)
        tag_help_screen(cooling_dialog, "imaging.cooling")

        mosaic_indicator = QLabel("")
        mosaic_indicator.setProperty("helpKey", "mosaic")
        mosaic_indicator.setObjectName("StatusHint")
        mosaic_indicator.setWordWrap(True)
        mosaic_indicator.setVisible(False)
        settings_layout.addWidget(mosaic_indicator)

        def _red_button_style(name: str) -> str:
            return (f"QPushButton#{name} {{ background-color: #c62828; color: white; font-weight: bold; "
                    "border: 1px solid #8e0000; border-radius: 4px; }"
                    f"QPushButton#{name}:hover {{ background-color: #e53935; }}"
                    f"QPushButton#{name}:pressed {{ background-color: #8e0000; }}")

        capture_row = QHBoxLayout()
        capture_btn = QPushButton("Capture")
        capture_btn.setObjectName("AccentButton")
        capture_btn.ensurePolished()
        capture_btn.setMinimumSize(capture_btn.sizeHint() * 2)     # the main action: twice the usual size
        capture_row.addWidget(capture_btn)          # not stretched across the panel
        loop_stop_column = QVBoxLayout()            # stacked, so the row fits the settings panel
        loop_btn = QPushButton("Loop")
        loop_btn.setToolTip("Capture repeatedly: as soon as one Quantity-frame run finishes, start the next. "
                            "Stop ends the loop.")
        loop_stop_column.addWidget(loop_btn)
        stop_capture_btn = QPushButton("Stop")
        stop_capture_btn.setToolTip("Abandon the exposure in progress and take no more frames.")
        stop_capture_btn.setEnabled(False)
        stop_capture_btn.setObjectName("CaptureStopButton")
        stop_capture_btn.setStyleSheet(
            _red_button_style("CaptureStopButton") + "QPushButton#CaptureStopButton { padding: 6px 14px; }"
            "QPushButton#CaptureStopButton:disabled { background-color: #6d3535; color: #c9b4b4; }")
        loop_stop_column.addWidget(stop_capture_btn)
        capture_row.addLayout(loop_stop_column)
        capture_row.addStretch(1)
        settings_layout.addLayout(capture_row)

        clear_mosaic_btn = QPushButton("Clear Mosaic")
        clear_mosaic_btn.setToolTip("Discard the active mosaic (IMG-180) and go back to capturing a single frame.")
        clear_mosaic_btn.setVisible(False)
        settings_layout.addWidget(clear_mosaic_btn)

        save_frame_btn = QPushButton("Save Frame…")
        save_frame_btn.setToolTip("Save the currently displayed frame to disk as a FITS file, with all the "
                                  "header cards Galileo can fill in (IMG-100, IMG-150).")
        save_frame_btn.setEnabled(False)
        settings_layout.addWidget(save_frame_btn)

        save_stack_btn = QPushButton("Save Stack…")
        save_stack_btn.setToolTip("Save the live stack to the Library or to a FITS file (IMG-160).")
        save_stack_btn.setEnabled(False)
        settings_layout.addWidget(save_stack_btn)

        auto_save_check = QCheckBox("Auto-Save to Library")
        from galileo.settings_store import get_setting, set_setting
        auto_save_check.setChecked(bool(get_setting("imaging_page", "auto_save_to_library", True)))
        auto_save_check.toggled.connect(lambda on: set_setting("imaging_page", "auto_save_to_library", on))
        auto_save_check.setToolTip(
            "Write each captured frame to a scratch folder and register it in the Library, which files it "
            "in the repository — it then appears on Library > Images (IMG-150). Needs the repository folder "
            "set in Options > Library. Your choice is remembered.")
        settings_layout.addWidget(auto_save_check)

        view_group = QGroupBox("View")
        view_form = _new_form_layout(view_group)

        live_stack_check = QCheckBox("Live Stack")
        live_stack_check.setToolTip(
            f"Build the frames of one Capture into a single image instead of each replacing the last "
            f"(IMG-160): every frame is aligned to the first and added to a running mean, so the preview, "
            f"statistics and histogram improve as the run goes on. Applies to runs of "
            f"{LIVE_STACK_MIN_FRAMES} frames or more. Each frame still goes to the Library on its own; "
            f"use Save Stack for the stacked image.")
        view_form.addRow(live_stack_check)

        debayer_check = QCheckBox("Debayer")
        debayer_check.setToolTip(
            "Show the preview in colour by debayering the camera's mosaic (IMG-110). Ticked automatically "
            "when the camera reports a Bayer pattern; tick or untick it to override. If the camera does not "
            "report a pattern, the one saved on Equipment > Camera is used. Only the preview changes — "
            "statistics, the histogram and saved frames keep the raw data.")
        view_form.addRow(debayer_check)

        subtract_dark_check = QCheckBox("Calibrate")
        subtract_dark_check.setToolTip(
            "Calibrate with the Library's master frames for this camera and optics. The preview and the frame "
            "given to the solver (Annotate) have the matching dark (same exposure and binning) taken off; Live Stack "
            "and mosaic stacks are also divided by the matching flat. The status line says which dark was used, or "
            "why none was. Each frame saved on its own stays raw. Ticked for you when a matching dark is available; "
            "your own choice is kept for that setup.")
        dark_available_label = QLabel()
        dark_available_label.setProperty("helpKey", "calibrate")
        dark_row = QHBoxLayout()
        dark_row.addWidget(subtract_dark_check)
        dark_row.addWidget(dark_available_label)
        dark_row.addStretch(1)
        view_form.addRow(dark_row)

        settings_layout.addWidget(view_group)

        tools_group = QGroupBox("Tools")
        tools_group_layout = QVBoxLayout(tools_group)
        tools_group_layout.setSpacing(6)
        tools_group.setVisible(False)
        settings_layout.addWidget(tools_group)

        nudge_group = QGroupBox("Mount Nudge")
        nudge_layout = QVBoxLayout(nudge_group)
        nudge_grid = QGridLayout()
        nudge_north_btn, nudge_west_btn = QPushButton("↑"), QPushButton("←")
        nudge_stop_btn = QPushButton("Stop")
        nudge_east_btn, nudge_south_btn = QPushButton("→"), QPushButton("↓")
        nudge_dir_buttons = {"N": nudge_north_btn, "S": nudge_south_btn, "E": nudge_east_btn, "W": nudge_west_btn,
                             "NW": QPushButton("↖"), "NE": QPushButton("↗"),
                             "SW": QPushButton("↙"), "SE": QPushButton("↘")}
        for _key, btn in nudge_dir_buttons.items():
            btn.setProperty("helpKey", "n s e w")
            btn.setToolTip({"N": "North", "S": "South", "E": "East", "W": "West"}.get(_key, _key))
        for btn in (*nudge_dir_buttons.values(), nudge_stop_btn):
            btn.setObjectName("AccentButton")
            btn.setFixedSize(44, 44)            # all one size, so the pad's columns are evenly spaced
            btn.setStyleSheet("padding: 0px;")  # the theme's side padding would clip "Stop" at this width
        nudge_stop_btn.setObjectName("NudgeStopButton")
        nudge_stop_btn.setStyleSheet(_red_button_style("NudgeStopButton") +
                                     "QPushButton#NudgeStopButton { padding: 0px; }")
        nudge_grid.setSpacing(8)
        nudge_grid.addWidget(nudge_north_btn, 0, 1)
        nudge_grid.addWidget(nudge_west_btn, 1, 0)
        nudge_grid.addWidget(nudge_stop_btn, 1, 1)
        nudge_grid.addWidget(nudge_east_btn, 1, 2)
        nudge_grid.addWidget(nudge_south_btn, 2, 1)
        for key, (row, col) in {"NW": (0, 0), "NE": (0, 2), "SW": (2, 0), "SE": (2, 2)}.items():
            nudge_grid.addWidget(nudge_dir_buttons[key], row, col)
        nudge_grid.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        nudge_layout.addLayout(nudge_grid)
        nudge_form = _new_form_layout()
        nudge_rate_combo = QComboBox()
        from galileo.mount_limits import JOG_RATE_LEVELS
        for level, rate in JOG_RATE_LEVELS.items():
            nudge_rate_combo.addItem(str(level), rate)
        nudge_rate_combo.setCurrentIndex(6)
        nudge_rate_combo.setToolTip("How fast the mount moves while a button is held. Matches the Mount page's Rate: "
                                    "the driver's own slew rates for an INDI mount, otherwise levels 1 (slowest) to 9.")
        nudge_form.addRow("Speed", nudge_rate_combo)
        nudge_layout.addLayout(nudge_form)
        nudge_group.setToolTip(
            "Nudge the telescope while exposing (IMG-130): hold a button to move the mount, release to stop. "
            "Uses the mount connected on Equipment > Mount, with the same axis directions as its jog pad."
        )
        # The nudge pad lives in a small modeless tool dialog that floats above the main window, so
        # it frees the settings column yet stays usable while watching the preview. It deliberately
        # stays open when the user moves to another screen, until they close it.
        mount_control_btn = QPushButton("Mount Control")
        mount_control_btn.setToolTip("Open the mount nudge pad in a small window that stays open "
                                     "while you use other screens (IMG-130).")
        nudge_dialog = QDialog(self._window)
        nudge_dialog.setObjectName("MountControlDialog")
        nudge_dialog.setWindowTitle("Mount Control")
        nudge_dialog.setWindowFlag(Qt.WindowType.Tool, True)
        nudge_dialog.setModal(False)
        nudge_dialog_layout = QVBoxLayout(nudge_dialog)
        nudge_dialog_layout.addWidget(nudge_group)

        # Mount actions beside the pad, so a night's housekeeping doesn't need the Mount screen.
        mount_actions_group = QGroupBox("Mount")
        mount_actions_grid = QGridLayout(mount_actions_group)
        mount_action_buttons = {
            "park": QPushButton("Park"), "home": QPushButton("Home"),
            "track_on": QPushButton("Track On"), "track_off": QPushButton("Track Off"),
            "flip": QPushButton("Do Meridian Flip"),
        }
        mount_action_buttons["flip"].setToolTip(
            "Flip the mount to the other side of the pier: it slews to where it is pointing now, then "
            "resumes tracking. Only do this once the target has crossed the meridian.")
        for i, key in enumerate(("park", "home", "track_on", "track_off")):
            mount_actions_grid.addWidget(mount_action_buttons[key], i // 2, i % 2)
        mount_actions_grid.addWidget(mount_action_buttons["flip"], 2, 0, 1, 2)
        emergency_stop_btn = QPushButton("EMERGENCY STOP")
        emergency_stop_btn.setObjectName("EmergencyStopButton")
        emergency_stop_btn.setMinimumHeight(40)
        emergency_stop_btn.setStyleSheet(_red_button_style("EmergencyStopButton"))
        emergency_stop_btn.setToolTip(
            "Stop all mount motion immediately: aborts a slew in progress and halts both axes. "
            "Tracking is left as it is.")
        mount_actions_grid.addWidget(emergency_stop_btn, 3, 0, 1, 2)
        nudge_dialog_layout.addWidget(mount_actions_group)

        def _show_mount_control() -> None:
            nudge_dialog.show()
            nudge_dialog.raise_()
            nudge_dialog.activateWindow()

        mount_control_btn.clicked.connect(_show_mount_control)

        rotator_group = QGroupBox("Rotator")
        rotator_layout = QVBoxLayout(rotator_group)
        rotator_row = QHBoxLayout()
        rotation_spin = QDoubleSpinBox()
        rotation_spin.setRange(0.0, 359.99)
        rotation_spin.setDecimals(2)
        rotation_spin.setSuffix("°")
        rotation_spin.setToolTip("Target rotation angle for the rotator connected on Equipment > Rotator.")
        rotation_spin.setProperty("helpKey", "rotation")
        rotation_set_btn = QPushButton("Set")
        rotation_set_btn.setObjectName("AccentButton")
        rotation_set_btn.setProperty("helpKey", "rotation set")
        rotator_row.addWidget(QLabel("Rotation"))
        rotator_row.addWidget(rotation_spin, 1)
        rotator_row.addWidget(rotation_set_btn)
        rotator_layout.addLayout(rotator_row)
        settings_layout.insertWidget(settings_layout.indexOf(capture_group) + 1, rotator_group)   # under Capture Settings

        settings_layout.addStretch(1)

        # A column between the settings and the preview, used only for a portrait
        # frame (IMG-120): it takes the width the narrow preview leaves free and
        # holds the progress bar, View and Tools,
        # so the preview keeps the full height of the page.
        dock_panel = QWidget()
        dock_layout = QVBoxLayout(dock_panel)
        dock_layout.setContentsMargins(8, 16, 8, 16)
        dock_layout.setSpacing(6)
        dock_layout.addStretch(1)
        dock_panel.setVisible(False)

        # --- right: live preview, progress ------------------------
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(24, 20, 24, 20)
        content_layout.setSpacing(10)

        preview_view = ImagePreviewView()
        preview_view.setObjectName("ImagingPreview")
        preview_view.setProperty("helpKey", "preview")
        annotate_btn = QPushButton("Annotate")
        annotate_btn.setCheckable(True)
        annotate_btn.setEnabled(False)
        annotate_btn.setToolTip(
            "Label catalogued stars and deep-sky objects on the preview (IMG-200): plate-solves "
            "the displayed frame and overlays a circle and name at each one found, from Galileo's "
            "bundled star/DSO catalogs — needs a solver configured (Options > Solver), same as "
            "the Solve screen. While on, Save Frame and Save Stack write the annotated view as a "
            "PNG in place of the raw FITS (IMG-210); annotated frames are never added to the "
            "Library, whichever way a frame reaches it (IMG-220)."
        )
        photometry_btn = QPushButton("Photometry")
        photometry_btn.setCheckable(True)
        photometry_btn.setEnabled(False)
        photometry_btn.setToolTip(
            "Label the variable stars and AAVSO comparison stars in the frame (IMG-270): plate-solves it, as "
            "Annotate does, and looks them up online. Needs the VSTarget plugin."
        )
        framing_btn = QPushButton("Framing…")
        framing_btn.setToolTip("Open the Framing Assistant against the selected optical train: compute the "
                               "field of view, or define and run a mosaic grid directly from this tab "
                               "(IMG-180, FRAME-070).")
        flats_btn = QPushButton("Flats…")
        flats_btn.setToolTip(
            "Open the Flats Assistant (CAL-060): captures a set of flat frames, automatically "
            "for Sky Flats — checks local twilight, slews the mount to a star-poor patch of sky "
            "and converges each exposure on the camera's Max Well Depth (CAL-070)."
        )
        darks_btn = QPushButton("Darks…")
        darks_btn.setToolTip(
            "Open the Darks Assistant: capture one dark frame at each exposure length in a "
            "comma-separated list, saving each to the Library."
        )
        refocus_btn = QPushButton("Refocus")
        refocus_btn.setToolTip(
            "Choose when a running capture refocuses on its own (IMG-230): after a temperature change "
            "(from the device you pick), when a frame's HFR rises above a limit, and/or every set number "
            "of exposures. Needs a connected focuser; applies to the next Capture or Loop."
        )
        cooling_btn = QPushButton("Cooling")
        cooling_btn.setToolTip("Camera cooling (EQP-CAM-050): the sensor temperature, the Target to cool to "
                               "and the cooler switch.")
        self._assistant_buttons = {"flats": flats_btn, "darks": darks_btn}
        annotate_status = QLabel("")
        annotate_status.setObjectName("StatusHint")
        annotate_status.setWordWrap(True)
        zoom_toolbar = build_zoom_toolbar(preview_view, label=annotate_status)
        orientation_btn = orientation_button()       # IMG-120
        zoom_toolbar.insertWidget(zoom_toolbar.indexOf(annotate_status) + 1, orientation_btn)   # beside Fit
        crosshair_btn = QPushButton("Crosshair")
        crosshair_btn.setCheckable(True)
        crosshair_btn.setToolTip(
            "Overlay a diagonal crosshair and a target circle on the preview to mark the centre "
            "of the frame. Display only — saved frames are unaffected."
        )
        crosshair_btn.toggled.connect(preview_view.set_crosshair)
        zoom_toolbar.insertWidget(zoom_toolbar.indexOf(annotate_status) + 1, crosshair_btn)   # beside Fit
        histogram_btn = QPushButton("Histogram")
        histogram_btn.setCheckable(True)
        histogram_btn.setToolTip(
            "Open the Histogram window: stretch the preview and set its shadows, midtones and "
            "highlights (IMG-240). Display only — saved frames are unaffected."
        )
        zoom_toolbar.insertWidget(zoom_toolbar.indexOf(crosshair_btn) + 1, histogram_btn)   # beside Crosshair
        more_btn = QPushButton("More")
        more_btn.setToolTip(
            "Flat panel: Park/Unpark the cover and turn the LED on or off. Switch channels you ticked Show on "
            "imaging on Equipment > Switches: a power port on or off, a dew heater on or off and its power in percent.")
        more_menu = QMenu(more_btn)
        more_btn.setMenu(more_menu)
        zoom_toolbar.insertWidget(0, more_btn)
        zoom_toolbar.insertWidget(0, mount_control_btn)
        zoom_toolbar.insertWidget(0, cooling_btn)
        zoom_toolbar.insertWidget(0, refocus_btn)
        zoom_toolbar.insertWidget(0, darks_btn)
        zoom_toolbar.insertWidget(0, flats_btn)
        zoom_toolbar.insertWidget(0, framing_btn)
        zoom_toolbar.insertWidget(0, photometry_btn)
        zoom_toolbar.insertWidget(0, annotate_btn)
        content_layout.addLayout(zoom_toolbar)
        content_layout.addWidget(preview_view, 1)

        progress_widget = QWidget()   # a widget, not a bare layout, so it can move with the rest (IMG-120)
        progress_row = QHBoxLayout(progress_widget)
        progress_row.setContentsMargins(0, 0, 0, 0)
        status_label = QLabel("Idle")
        status_label.setWordWrap(True)
        progress_row.addWidget(status_label)
        progress_bar = QProgressBar()
        progress_bar.setRange(0, 1000)
        progress_bar.setProperty("helpKey", "progress")
        status_label.setProperty("helpKey", "progress")
        progress_bar.setValue(0)
        progress_bar.setTextVisible(False)
        progress_row.addWidget(progress_bar, 1)

        settings_dock_row = QWidget()
        settings_dock_row_layout = QHBoxLayout(settings_dock_row)
        settings_dock_row_layout.setContentsMargins(0, 0, 0, 0)
        settings_dock_row_layout.setSpacing(0)
        settings_dock_row_layout.addWidget(settings_scroll)
        settings_dock_row_layout.addWidget(dock_panel, 1)

        left_column = QWidget()
        left_column_layout = QVBoxLayout(left_column)
        left_column_layout.setContentsMargins(0, 0, 0, 0)
        left_column_layout.setSpacing(0)
        left_column_layout.addWidget(settings_dock_row, 1)
        root.addWidget(left_column)
        left_column_index = root.indexOf(left_column)
        root.addWidget(content, 1)

        # --- landscape / portrait layout (IMG-120) -----------------------------
        # Landscape: preview on top of the right side, progress
        # beneath it. Portrait: the preview is a full-height column one third of
        # the page wide, with the progress bar in the column to its left, beside
        # the settings.
        secondary_widgets = (progress_widget,)
        layout_state = {"orientation": None}
        unlimited_width = 16777215   # QWIDGETSIZE_MAX

        def _fit_preview_width() -> None:
            """Portrait: the preview column is a third of the page's width."""
            if layout_state["orientation"] == PORTRAIT:
                content.setFixedWidth(max(1, page.width() // 3))
            else:
                content.setMinimumWidth(0)
                content.setMaximumWidth(unlimited_width)

        def _fit_settings_width() -> None:
            """300 px, or wider when the controls need it: their minimum widths differ between Qt
            versions, platforms and fonts, and the column never scrolls sideways."""
            needed = (settings_panel.minimumSizeHint().width()
                      + settings_scroll.verticalScrollBar().sizeHint().width())
            settings_scroll.setFixedWidth(max(300, needed))

        def _apply_orientation(service) -> None:
            orientation = service.orientation
            if orientation == layout_state["orientation"]:
                return
            layout_state["orientation"] = orientation
            label_orientation_button(orientation_btn, orientation)
            portrait = orientation == PORTRAIT
            for widget in (*secondary_widgets, view_group, tools_group):
                content_layout.removeWidget(widget)
                dock_layout.removeWidget(widget)
                settings_layout.removeWidget(widget)
            if portrait:
                # The rest follow, above the column's trailing stretch; View and Tools
                # sit under the progress bar.
                for i, widget in enumerate((*secondary_widgets, view_group, tools_group)):
                    dock_layout.insertWidget(i, widget)
                    widget.setVisible(True)
            else:
                back_at = settings_layout.count() - 1      # back to the end, above the trailing stretch
                settings_layout.insertWidget(back_at, view_group)
                settings_layout.insertWidget(back_at + 1, tools_group)
                for widget in secondary_widgets:
                    content_layout.addWidget(widget)
                    widget.setVisible(True)
            # Move Annotate / Framing / Flats / Darks between the zoom toolbar (landscape)
            # and the Tools panel under View (portrait — IMG-120).
            for btn in (annotate_btn, photometry_btn, framing_btn, flats_btn, darks_btn, refocus_btn, cooling_btn,
                        mount_control_btn):
                zoom_toolbar.removeWidget(btn)
                tools_group_layout.removeWidget(btn)
            if portrait:
                tools_group_layout.addWidget(annotate_btn)
                tools_group_layout.addWidget(photometry_btn)
                tools_group_layout.addWidget(framing_btn)
                tools_group_layout.addWidget(flats_btn)
                tools_group_layout.addWidget(darks_btn)
                tools_group_layout.addWidget(refocus_btn)
                tools_group_layout.addWidget(cooling_btn)
                tools_group_layout.addWidget(mount_control_btn)
                tools_group.setVisible(True)
            else:
                zoom_toolbar.insertWidget(0, mount_control_btn)
                zoom_toolbar.insertWidget(0, cooling_btn)
                zoom_toolbar.insertWidget(0, refocus_btn)
                zoom_toolbar.insertWidget(0, darks_btn)
                zoom_toolbar.insertWidget(0, flats_btn)
                zoom_toolbar.insertWidget(0, framing_btn)
                zoom_toolbar.insertWidget(0, photometry_btn)
                zoom_toolbar.insertWidget(0, annotate_btn)
                tools_group.setVisible(False)
            _sync_photometry_button()       # moving a button between layouts shows it again
            dock_panel.setVisible(portrait)
            # Landscape: dock is hidden, so left_column collapses to just Settings'
            # fixed width and content (stretch 1) takes the rest. Portrait: content is
            # pinned to a fixed width below (_fit_preview_width), so giving left_column
            # a stretch too makes it — not empty space — absorb everything left over.
            root.setStretch(left_column_index, 1 if portrait else 0)
            content_layout.setContentsMargins(*((8, 8, 8, 8) if portrait else (24, 20, 24, 20)))
            _fit_preview_width()
            _apply_user_layout()
            _fit_settings_width()

        # --- user panel layout (UI-020) -----------------------------------------
        from galileo.ui.imaging_layout import ImagingLayoutStore
        layout_store = ImagingLayoutStore()
        try:
            user_layout = layout_store.load()
        except Exception:
            logger.debug("Could not load the imaging panel layout", exc_info=True)
            from galileo.ui.imaging_layout import ImagingLayout
            user_layout = ImagingLayout()
        panel_widgets = {
            "view": (view_group,), "progress": (progress_widget,),
        }
        widget_panel = {w: pid for pid, ws in panel_widgets.items() for w in ws}

        def _apply_user_layout() -> None:
            """Reorder the panels inside whichever column holds them, and hide the ones
            the user switched off. Runs after every orientation change."""
            rank = {pid: i for i, pid in enumerate(user_layout.order)}
            for lay in (settings_layout, content_layout, dock_layout):
                slots, present = [], []
                for i in range(lay.count()):
                    w = layout_widget(lay, i)
                    if w is not None and w in widget_panel and not (lay is dock_layout and w is view_group):
                        slots.append(i)
                        present.append(w)
                if len(present) < 2:
                    continue
                wanted = sorted(dict.fromkeys(present), key=lambda w: (rank[widget_panel[w]], present.index(w)))
                for w in present:
                    lay.removeWidget(w)
                for slot, w in zip(slots, wanted, strict=True):
                    lay.insertWidget(slot, w)
            for pid, widgets in panel_widgets.items():
                for w in widgets:
                    w.setVisible(user_layout.is_visible(pid))

        def _save_user_layout() -> None:
            try:
                layout_store.save(user_layout)
            except OSError:
                logger.warning("Could not save the imaging panel layout", exc_info=True)

        class _PageResizeWatcher(QObject):
            def eventFilter(self, obj, event):
                if event.type() in (QEvent.Show, QEvent.Resize):
                    _fit_settings_width()       # the theme's styles are applied by now
                if event.type() == QEvent.Resize:
                    _fit_preview_width()
                elif event.type() == QEvent.Hide:
                    histogram_dialog.hide()
                return False

        resize_watcher = _PageResizeWatcher(page)
        page.installEventFilter(resize_watcher)

        # --- wiring -----------------------------------------------------------
        import contextlib
        import threading
        from PySide6.QtCore import Signal as Signal_

        object_state = {"shown": None}      # the current object's name the field last followed

        def _refresh_object_field() -> None:
            """Follow the Pier's current object. A new selection replaces anything typed over the old one;
            the same object leaves the user's override alone."""
            current = self.current_object()
            name = current.name if current is not None and current.name else UNKNOWN_OBJECT
            if name != object_state["shown"]:
                object_state["shown"] = name
                object_edit.setText(name)

        def _object_name() -> str:
            """The name entered on the page (never blank — "Unknown" when cleared)."""
            _refresh_object_field()     # the current object may have changed without the page being told
            return object_edit.text().strip() or UNKNOWN_OBJECT

        # A name typed here becomes the Pier's current object (IMG-140), which needs coordinates, so it is
        # looked up: exactly in the offline catalog at once, else online (Simbad) on a worker thread.
        class _ObjectResolved(QObject):
            found = Signal_(str, object, object)     # (typed name, DeepSkyObject or None, Pier key)

        object_resolved = _ObjectResolved(page)
        looked_up = {"name": None}

        def _make_current(name: str, match, key) -> None:
            from galileo.current_object import pier_key
            if key != pier_key(self._current_pier) or object_edit.text().strip() != name:
                return      # the user has moved on while the lookup ran
            if match is None:
                looked_up["name"] = None      # allow another try (e.g. once back online)
                self._window.statusBar().showMessage(
                    f"{name!r} was not found in the catalogs: it names the frames, but the current object "
                    "is unchanged.", 8000)
                return
            self._set_current_object({"name": name, "ra_deg": match.ra_deg, "dec_deg": match.dec_deg,
                                      "designation": match.primary_name})

        object_resolved.found.connect(_make_current, Qt.ConnectionType.QueuedConnection)

        def _resolve_online(atlas, name: str, key) -> None:
            import asyncio
            match = None
            try:
                results = asyncio.run(atlas.search_online(name))
                match = exact_object_match(results, name)
                if match is None and results and not atlas.search(name):
                    match = results[0]      # Simbad answers one name with that object, under its own spelling
            except Exception:
                logger.info("Could not look up %r", name, exc_info=True)
            with contextlib.suppress(RuntimeError):     # the page may already be gone
                object_resolved.found.emit(name, match, key)

        def _object_entered() -> None:
            from galileo.current_object import pier_key
            name = object_edit.text().strip() or UNKNOWN_OBJECT
            object_edit.setText(name)
            current = self.current_object()
            if name == UNKNOWN_OBJECT or (current is not None and current.name == name):
                return
            key = pier_key(self._current_pier)
            if looked_up["name"] == (name, key):
                return
            looked_up["name"] = (name, key)
            try:
                atlas = self._shared_sky_atlas()
                match = exact_object_match(atlas.search(""), name)
            except Exception:
                logger.warning("Could not search the catalog for %r", name, exc_info=True)
                return
            if match is not None:
                _make_current(name, match, key)
            else:
                threading.Thread(target=_resolve_online, args=(atlas, name, key), daemon=True).start()

        object_edit.editingFinished.connect(_object_entered)

        # The current object can also change from elsewhere (a session, a remote client): show it as it happens.
        # The bus handler runs on the publisher's thread, so a queued signal moves the update to the UI thread.
        class _ObjectChanged(QObject):
            changed = Signal_()

        from galileo.bus import CurrentObjectChangedEvent, get_bus as _get_bus
        object_changed = _ObjectChanged(page)
        object_changed.changed.connect(_refresh_object_field, Qt.ConnectionType.QueuedConnection)

        def _on_object_changed(_event) -> None:
            with contextlib.suppress(RuntimeError):     # the page may already be gone
                object_changed.changed.emit()

        _get_bus().subscribe(CurrentObjectChangedEvent, _on_object_changed)
        page.destroyed.connect(lambda *_: _get_bus().unsubscribe(CurrentObjectChangedEvent, _on_object_changed))
        self._imaging_refresh_object = _refresh_object_field
        _refresh_object_field()

        def _selected_camera_backend():
            # Reads the top-bar Camera selector (shown only when the current
            # Pier has more than one configured camera) fresh each time,
            # rather than caching it at page-build time.
            key = _camera_backend_key_for_slot(self._active_camera_slot)
            return self._camera_backends.get(key)

        def _current_service() -> ImagingService:
            """The currently-selected Pier's own ImagingService, created on first
            use — one per Pier (not one for the whole window) so two Piers can
            each have their own capture in flight without sharing mutable state
            like stop_requested, library_ids or current_frame."""
            from galileo.current_object import pier_key
            key = pier_key(self._current_pier)
            svc = self._imaging_services.get(key)
            if svc is None:
                svc = self._imaging_services[key] = ImagingService(camera=_selected_camera_backend())
            return svc

        _current_service()   # create the initially-selected Pier's service right away, as before

        def _sync_debayer_fallback(service) -> None:
            """Give the service the Bayer pattern saved on the camera's Equipment page, for when the
            camera itself does not report one but the user ticks Debayer."""
            service.fallback_bayer_pattern = None
            if self._current_pier is None:
                return
            from galileo.observatory import get_device_config
            try:
                cfg = get_device_config(self._current_pier, "camera", slot=self._active_camera_slot)
            except Exception:
                logger.exception("Could not read the camera's saved Bayer pattern")
                return
            service.fallback_bayer_pattern = cfg.bayer_pattern if cfg is not None else None

        def _sync_debayer_check(service) -> None:
            """Show whether the displayed Pier's preview is debayered: automatic until the user overrides."""
            debayer_check.blockSignals(True)
            debayer_check.setChecked(service.debayer_enabled)
            debayer_check.blockSignals(False)

        def _debayer_toggled(checked: bool) -> None:
            service = _current_service()
            _sync_debayer_fallback(service)
            service.set_debayer_override(checked, rebuild=False)
            _render_stretch_preview()

        def _subtract_dark_toggled(checked: bool) -> None:
            service = _current_service()
            if not service.frame_context:
                service.frame_context = self._imaging_frame_context()   # telescope/camera names for the lookup
            service.set_subtract_dark(checked, rebuild=False)
            status_label.setText(service.preview_note)
            _render_stretch_preview()

        dark_choice: dict = {"setup": None}      # (telescope, camera, exposure, binning) the dark label describes
        dark_overrides: dict = {}                # that setup -> the user's own tick/untick of Calibrate

        def _dark_rig() -> tuple:
            """Telescope and camera names as saved frames carry them. Not ``_imaging_frame_context``,
            which also reads the mount and so must not run each time Exposure changes."""
            tube = self.active_optical_tube()
            cfg = None
            if self._current_pier is not None:
                from galileo.observatory import get_device_config
                try:
                    cfg = get_device_config(self._current_pier, "camera", slot=self._active_camera_slot)
                except Exception:
                    logger.exception("Could not read the camera's configuration for the dark master")
            if cfg is not None:
                instrument = cfg.device_name or cfg.sensor_name
            else:
                instrument = getattr(_selected_camera_backend(), "device_name", None)
            return getattr(tube, "name", None), instrument

        def _refresh_dark_available(*_args) -> None:
            """Say whether a dark master matches the optics, camera and Exposure now set, and tick
            Calibrate to match unless the user has chosen otherwise for that setup. Leaves the
            status line alone, so a capture's countdown is not overwritten."""
            service = _current_service()
            telescope, instrument = _dark_rig()
            exposure, binning = exposure_spin.value(), bin_x_spin.value()
            available = show_calibration_availability(dark_available_label, telescope, instrument, exposure,
                                                      filter_combo.currentText().strip(), binning, binning)
            dark_choice["setup"] = (telescope, instrument, exposure, binning)
            wanted = dark_overrides.get(dark_choice["setup"], available)
            subtract_dark_check.blockSignals(True)
            subtract_dark_check.setChecked(wanted)
            subtract_dark_check.blockSignals(False)
            if wanted != service.subtract_dark:
                service.set_subtract_dark(wanted, rebuild=False)
                _render_stretch_preview()

        def _subtract_dark_clicked(checked: bool) -> None:
            if dark_choice["setup"] is not None:
                dark_overrides[dark_choice["setup"]] = checked

        def _refresh_preview(service) -> None:
            _sync_debayer_check(service)
            subtract_dark_check.blockSignals(True)
            subtract_dark_check.setChecked(service.subtract_dark)
            subtract_dark_check.blockSignals(False)
            if histogram_dialog.isVisible():
                histogram_dialog.refresh()
            data = service.display_preview
            if data is None:
                # This Pier has no frame yet: don't leave the previously shown Pier's on screen. A frame
                # still being drawn keeps what is there until it is ready.
                if not service.display_pending():
                    preview_view.clear_image()
                _refresh_annotate_status(service)
                return
            preview_view.show_array(data, service.display_scale)
            _refresh_annotate_status(service)
            _sync_resolution(service)

        def _sync_resolution(service) -> None:
            """Draw every pixel only while the view is zoomed in far enough to show them (IMG-110)."""
            if service.set_full_resolution(preview_view.needs_full_resolution()):
                _render_stretch_preview(service)

        def _refresh_annotate_status(service) -> None:
            if not service.overlay_wanted:
                annotate_status.setText("")
            elif service._annotated_frame is service.current_frame and service.annotated_preview is not None:
                annotate_status.setText(service.annotate_note)
            elif service._annotated_frame is service.current_frame:
                annotate_status.setText(service.annotate_note or "No catalogued objects found.")
            else:
                annotate_status.setText("Frame changed — click Annotate or Photometry again to re-solve.")

        # Debayer + stretch takes seconds on a large frame, so it renders on a worker thread
        # (numpy releases the GIL, so a thread is enough — NFR-PERF-020).
        def _preview_rendered(service, rendered, superseded) -> None:
            if service.apply_preview(rendered, superseded_ok=superseded) and service is _current_service():
                _refresh_preview(service)
                status_label.setText(service.preview_note)

        preview_renderer = _PreviewRenderer(_preview_rendered, page)
        self._imaging_preview_renderer = preview_renderer

        # Annotate (IMG-200): a fresh plate solve is only started when there is no valid overlay
        # already cached for the frame on screen, so re-checking the box after a capture that
        # hasn't changed anything doesn't re-solve for nothing.
        annotate_threads: set = set()
        self._imaging_annotate_threads = annotate_threads

        preview_view.on_zoom = lambda: _sync_resolution(_current_service())

        def _sync_photometry_button() -> None:
            """Only there while a plugin (VSTarget) can label the stars; plugins come and go at run time."""
            from galileo.annotate import has_photometry_source
            available = has_photometry_source()
            if not available and photometry_btn.isChecked():
                photometry_btn.setChecked(False)
            photometry_btn.setVisible(available)

        class _OnShow(QObject):
            def eventFilter(self, _watched, event) -> bool:
                if event.type() == QEvent.Type.Show:
                    _sync_photometry_button()
                return False

        page.installEventFilter(_OnShow(page))

        def _start_annotate(service) -> None:
            from galileo.observatory import make_pier_solver
            solver = make_pier_solver(self._current_pier)
            annotate_status.setText("Solving…")
            annotate_btn.setEnabled(False)
            photometry_btn.setEnabled(False)
            thread = _AnnotateThread(service, solver, page)

            def _on_done() -> None:
                annotate_btn.setEnabled(service.current_frame is not None)
                photometry_btn.setEnabled(service.current_frame is not None)
                if service is _current_service():
                    _refresh_preview(service)
                    if service.save_preview is None:
                        # Nothing to show or save — don't leave the toggle on for a dead overlay
                        # (the IMG-050 mistake this feature must not repeat).
                        note = service.annotate_note
                        for button in (annotate_btn, photometry_btn):
                            button.setChecked(False)
                        service.set_overlays(annotate=False, photometry=False)
                        annotate_status.setText(note)          # say why there is nothing to show

            thread.done.connect(_on_done, Qt.ConnectionType.QueuedConnection)
            thread.finished.connect(lambda: annotate_threads.discard(thread))
            thread.finished.connect(thread.deleteLater)
            annotate_threads.add(thread)
            thread.start()

        def _overlay_toggled(_checked: bool) -> None:
            service = _current_service()
            annotate, photometry = annotate_btn.isChecked(), photometry_btn.isChecked()
            if (annotate, photometry) == (service.annotate_enabled, service.photometry_enabled):
                return
            service.set_overlays(annotate=annotate, photometry=photometry)
            if not service.overlay_wanted:
                _refresh_preview(service)
                return
            if service.current_frame is None:
                annotate_status.setText("Capture or load a frame first.")
                annotate_btn.setChecked(False)
                photometry_btn.setChecked(False)
                service.set_overlays(annotate=False, photometry=False)
                return
            _start_annotate(service)

        annotate_btn.toggled.connect(_overlay_toggled)
        photometry_btn.toggled.connect(_overlay_toggled)
        _sync_photometry_button()

        def _render_stretch_preview(service=None) -> None:
            service = service or _current_service()
            if service.current_frame is not None:
                preview_renderer.request(service)

        # The Histogram window (IMG-190, IMG-240): stretch slider, points and histogram.
        histogram_dialog = HistogramWindow(_current_service, _render_stretch_preview, self._window)
        tag_help_screen(histogram_dialog, "imaging.histogram")

        def _histogram_toggled(on: bool) -> None:
            if not on:
                histogram_dialog.hide()
                return
            histogram_dialog.show()
            histogram_dialog.raise_()
            histogram_dialog.activateWindow()
            if _current_service().stretch_source() is None:
                _render_stretch_preview()       # a frame not yet rendered: count it now

        histogram_btn.toggled.connect(_histogram_toggled)
        histogram_dialog.shown_changed.connect(histogram_btn.setChecked)

        debayer_check.toggled.connect(_debayer_toggled)
        subtract_dark_check.toggled.connect(_subtract_dark_toggled)
        subtract_dark_check.clicked.connect(_subtract_dark_clicked)
        exposure_spin.valueChanged.connect(_refresh_dark_available)
        bin_x_spin.valueChanged.connect(_refresh_dark_available)
        filter_combo.currentTextChanged.connect(_refresh_dark_available)    # flats go by filter

        def _toggle_orientation(_checked: bool = False) -> None:
            service = _current_service()
            service.set_manual_orientation(toggled_override(service.orientation, service.detected_orientation))
            _apply_orientation(service)

        orientation_btn.clicked.connect(_toggle_orientation)

        # --- mount nudge (IMG-130) ---------------------------------------------
        # Hold a button to move, release to stop (as KStars' mount motion pad does).
        def _nudge_mount_adapter():
            return (self._device_pages.get("mount") or {}).get("adapter")

        def _nudge_reversed() -> tuple:
            getter = (self._device_pages.get("mount") or {}).get("axis_reversed")
            return getter() if getter is not None else (False, False)

        nudge_motion = HoldToMove(_nudge_mount_adapter, lambda: combo_rate(nudge_rate_combo),
                                  _nudge_reversed, page,
                                  get_rate_index=lambda: combo_rate_index(nudge_rate_combo))
        nudge_rate_combo.currentIndexChanged.connect(lambda _i: nudge_motion.rate_combo_changed(nudge_rate_combo))
        nudge_state = {"controller": nudge_motion}

        def _nudge_failed(message: str) -> None:
            if "parked" in message.lower():
                self._window.statusBar().showMessage(_PARKED_MESSAGE, 6000)
            else:
                self._window.statusBar().showMessage("Nudge failed — see log.", 6000)

        nudge_motion.failed.connect(_nudge_failed, Qt.ConnectionType.QueuedConnection)

        def _nudge_pressed(direction: str) -> None:
            if _nudge_mount_adapter() is None:
                self._window.statusBar().showMessage("Connect the mount on Equipment > Mount to nudge it.", 4000)

        for direction, btn in nudge_dir_buttons.items():
            nudge_motion.attach(btn, direction)
            btn.pressed.connect(lambda d=direction: _nudge_pressed(d))

        # Park / Unpark / Home / Tracking / Meridian Flip: the Mount page's own commands (galileo.mount_ops).
        from galileo.mount_ops import LIMIT as _LIMIT, MountOps, NOT_CONNECTED as _NOT_CONNECTED
        from galileo.mount_ops import OBSTRUCTED as _OBSTRUCTED, PARKED as _PARKED
        mount_ops = MountOps(_nudge_mount_adapter)

        def _mount_outcome(outcome) -> bool:
            """Tell the person how a mount command went (in the status bar); True when it worked."""
            if outcome.ok:
                return True
            if outcome.kind == _NOT_CONNECTED:
                message = "Connect the mount on Equipment > Mount first."
            elif outcome.kind == _PARKED:
                message = _PARKED_MESSAGE
            elif outcome.kind == _OBSTRUCTED:
                message = _OBSTRUCTED_MESSAGE
            else:
                message = outcome.message or "The mount command failed — see log."
            self._window.statusBar().showMessage(message, 8000 if outcome.kind == _LIMIT else 6000)
            return False

        def _mount_command(run, then) -> None:
            """Run one :class:`MountOps` command off the UI thread; *then* (adapter, Pier) on success."""
            adapter = _nudge_mount_adapter()
            if adapter is None:
                _mount_outcome(run(mount_ops))      # reports "not connected"
                return
            pier = self._current_pier
            pinned = MountOps(lambda: adapter)

            def done(outcome) -> None:
                if _mount_outcome(outcome):
                    then(adapter, pier)

            send_command(self._window, nudge_dialog, ("command", id(adapter)), lambda: run(pinned), done)

        def _mount_action(run, done: str) -> None:
            def then(_adapter, _pier) -> None:
                self._window.statusBar().showMessage(done, 4000)
                self._poll_pier_pointing(on_done=_refresh_park_button)     # re-read, so the park label follows

            _mount_command(run, then)

        def _do_meridian_flip() -> None:
            if _nudge_mount_adapter() is None:
                _mount_outcome(mount_ops.meridian_flip())      # reports "not connected"
                return
            answer = QMessageBox.question(
                self._window, "Meridian flip",
                "Flip the mount to the other side of the pier now? "
                "It will slew to its current position "
                "and then resume tracking. Make sure the target has crossed the meridian and the cables are clear.")
            if answer != QMessageBox.StandardButton.Yes:
                return
            def flipping(adapter, pier) -> None:
                self._window.statusBar().showMessage("Meridian flip started; tracking resumes when the slew ends.", 6000)
                self._track_when_slew_finishes(adapter, pier=pier)

            _mount_command(lambda m: m.meridian_flip(), flipping)

        buttons = mount_action_buttons

        # One Park / Unpark button, labelled for what it will do. The park state comes from the
        # off-thread mount poll, so the mount is never read on the UI thread.
        park_state = {"at_park": False}

        def _refresh_park_button() -> None:
            from galileo.current_object import pier_key
            pointing = self._pier_pointing.get(pier_key(self._current_pier)) or {}
            park_state["at_park"] = bool(_nudge_mount_adapter() is not None and pointing.get("at_park"))
            verb = "Unpark" if park_state["at_park"] else "Park"
            buttons["park"].setText(verb)
            buttons["park"].setToolTip(f"{verb} the current Pier's mount")

        def _poll_park_state() -> None:
            if nudge_dialog.isVisible():
                _refresh_park_button()
                self._poll_pier_pointing(on_done=_refresh_park_button)

        def _park_or_unpark() -> None:
            adapter = _nudge_mount_adapter()
            if park_state["at_park"] and adapter is not None:
                def _unparked(outcome) -> None:
                    if _mount_outcome(outcome):
                        self._window.statusBar().showMessage("Mount unparked.", 4000)
                    self._poll_pier_pointing(on_done=_refresh_park_button)

                unpark_in_background(adapter, _unparked)
                return
            if park_state["at_park"]:
                _mount_action(lambda m: m.unpark(), "Mount unparked.")    # says "not connected"
            else:
                _mount_action(lambda m: m.park(), "Parking the mount.")

        park_timer = QTimer(nudge_dialog)
        park_timer.timeout.connect(_poll_park_state)
        park_timer.start(2000)
        mount_control_btn.clicked.connect(_poll_park_state)     # right label as soon as the window opens
        _refresh_park_button()
        buttons["park"].clicked.connect(_park_or_unpark)
        buttons["home"].clicked.connect(lambda: _mount_action(lambda m: m.find_home(), "Finding home."))
        buttons["track_on"].clicked.connect(
            lambda: _mount_action(lambda m: m.set_tracking(True), "Tracking on."))
        buttons["track_off"].clicked.connect(
            lambda: _mount_action(lambda m: m.set_tracking(False), "Tracking off."))
        buttons["flip"].clicked.connect(_do_meridian_flip)

        def _emergency_stop() -> None:
            """Halt everything the mount is doing: held jogs first, then any slew in progress."""
            if _nudge_mount_adapter() is None:
                self._window.statusBar().showMessage("Connect the mount on Equipment > Mount first.", 4000)
                return
            try:
                nudge_motion.stop_all()
                nudge_motion.flush()
            except Exception:
                logger.exception("Emergency stop: could not halt the jog axes")
            if _mount_outcome(mount_ops.abort_slew()):
                self._window.statusBar().showMessage("Emergency stop: mount motion halted.", 6000)

        emergency_stop_btn.clicked.connect(_emergency_stop)

        nudge_stop_btn.clicked.connect(nudge_motion.stop_all)

        # --- rotator rotation field ----------------------------------------------
        def _rotator_adapter():
            return (self._device_pages.get("rotator") or {}).get("adapter")

        def _rotation_set_clicked() -> None:
            adapter = _rotator_adapter()
            if adapter is None:
                self._window.statusBar().showMessage("Connect the rotator on Equipment > Rotator first.", 4000)
                return
            angle = rotation_spin.value()

            def moved(outcome) -> None:
                if not outcome.ok:
                    self._window.statusBar().showMessage("Rotator move failed — see log.", 6000)
                    return
                logger.info("Imaging: rotator moving to %.2f°", angle)
                self._window.statusBar().showMessage(f"Rotator moving to {angle:.2f}°.", 4000)

            send_command(self._window, rotation_set_btn, ("command", id(adapter)),
                         lambda: RotatorOps(lambda: adapter).run("move_to_angle", angle, action="move"), moved)

        rotation_set_btn.clicked.connect(_rotation_set_clicked)

        self._imaging_ui = {
            "settings_panel": settings_panel, "dock_panel": dock_panel,
            "left_column": left_column, "page": page,
            "fit_preview_width": _fit_preview_width, "content": content, "preview": preview_view,
            "histogram_dialog": histogram_dialog, "histogram_button": histogram_btn, "progress": progress_widget,
            "orientation_button": orientation_btn,
            "apply_orientation": lambda: _apply_orientation(_current_service()), "layout_state": layout_state,
            "quantity": quantity_spin, "gain": gain_spin, "offset": offset_spin, "bin_x": bin_x_spin, "bin_y": bin_y_spin, "auto_save": auto_save_check,
            "target_temp": target_temp_spin, "cooler_check": cooler_check,
            "cooling_button": cooling_btn, "cooling_dialog": cooling_dialog,
            "more_button": more_btn, "more_menu": more_menu, "capture_button": capture_btn, "loop_button": loop_btn, "stop_button": stop_capture_btn, "status": status_label,
            "annotate_button": annotate_btn, "photometry_button": photometry_btn, "annotate_status": annotate_status,
            "object_edit": object_edit, "nudge_group": nudge_group, "nudge_dialog": nudge_dialog, "mount_actions": mount_action_buttons, "emergency_stop": emergency_stop_btn, "mount_ops": mount_ops, "mount_control_btn": mount_control_btn, "nudge_buttons": nudge_dir_buttons, "nudge_stop": nudge_stop_btn,
            "nudge_rate": nudge_rate_combo,
            "nudge_state": nudge_state,
        }
        # A mount connected before this page was built: show its driver's slew rates now.
        _mount_sync = (self._device_pages.get("mount") or {}).get("sync_manual_motion")
        if _mount_sync is not None:
            _mount_sync()

        def _is_displayed(key) -> bool:
            from galileo.current_object import pier_key
            return key == pier_key(self._current_pier)

        # A running session captures through its own ImagingService, so the screen has to be told
        # when one of its frames lands. The bus handler runs on the session's thread; a queued signal
        # moves the repaint onto the UI thread.
        from PySide6.QtCore import Signal
        from galileo.bus import FrameCapturedEvent, FrameDisplayReadyEvent, get_bus

        class _SessionFrames(QObject):
            arrived = Signal(object, object)
            drawn = Signal(object)          # a captured frame's preview is ready (NFR-PERF-040)

        session_frames = _SessionFrames(page)

        def _session_frame_arrived(key, service) -> None:
            if not _is_displayed(key):
                return
            _refresh_preview(service)
            _apply_orientation(service)
            save_frame_btn.setEnabled(service.current_frame is not None)
            annotate_btn.setEnabled(service.current_frame is not None)
            photometry_btn.setEnabled(service.current_frame is not None)
            _paint_session_status(key)
            # A flats run reports its own frames (CAL-110), unless a capture or a session owns the line.
            if (service.status_text and self._imaging_capture_threads.get(key) is None
                    and _session_status(key) is None):
                status_label.setText(service.status_text)
                status_label.setToolTip(service.status_text)
                if service.series_total:
                    progress_bar.setValue(int(service.series_done / service.series_total * 1000))

        session_frames.arrived.connect(_session_frame_arrived, Qt.ConnectionType.QueuedConnection)

        def _on_frame_captured(event) -> None:
            session_frames.arrived.emit(event.pier, event.service)

        get_bus().subscribe(FrameCapturedEvent, _on_frame_captured)
        page.destroyed.connect(lambda _=None: get_bus().unsubscribe(FrameCapturedEvent, _on_frame_captured))

        def _preview_drawn(service) -> None:
            shown = (_is_displayed(service.pier_key) if service.pier_key is not None
                     else service is _current_service())
            if shown:
                _refresh_preview(service)

        session_frames.drawn.connect(_preview_drawn, Qt.ConnectionType.QueuedConnection)

        def _on_preview_ready(event) -> None:
            session_frames.drawn.emit(event.service)

        get_bus().subscribe(FrameDisplayReadyEvent, _on_preview_ready)
        page.destroyed.connect(lambda _=None: get_bus().unsubscribe(FrameDisplayReadyEvent, _on_preview_ready))
        self._imaging_session_frames = session_frames

        def _refresh_library_images() -> None:
            images = getattr(getattr(self, "_library_screens", None), "images", None)
            if images is None:
                return              # the Library hasn't been opened yet; it reads the catalog when it is
            try:
                images.load_fits_data()
            except Exception:
                logger.exception("Could not refresh Library > Images")

        def _series_summary(service) -> str:
            done, total = service.series_done, service.series_total
            text = ("Stopped" if service.stop_requested else "Complete") + (f" — {done} of {total} frames" if total > 1 or service.stop_requested else "")
            if service.preview_note:
                text += f" — {service.preview_note}"
            if service.auto_save_to_library:
                added = len(service.library_ids)
                text += f" — {added} added to the Library" if added else " — none added to the Library"
                if service.library_note:
                    text += f". {service.library_note}"
            if service.active_stacker.summary:
                text += f" — {service.active_stacker.summary}"
            return text

        session_shown: dict = {}      # Pier key -> the status line is showing its session's progress

        def _session_status(key) -> str | None:
            """What the session running on this Pier is doing, or ``None`` when no session is running there."""
            from galileo.session_exec import RunState
            from galileo.ui.session_runner import get_session_controller
            entry = get_session_controller(self).progress_snapshot().get(key)
            if entry is None:
                return None
            progress, name = entry
            bits = ["Session" + (f" '{name}'" if name else ""), "paused" if progress.state == RunState.PAUSED else "running"]
            if progress.block_total:
                bits.append(f"block {progress.block_index} of {progress.block_total}")
            if progress.frames_total:
                bits.append(f"frame {progress.frames_done} of {progress.frames_total}")
            text = " · ".join(bits)
            return f"{text} — {progress.message}" if progress.message else text

        def _paint_session_status(key=None) -> None:
            """Show the displayed Pier's session progress on the status line, unless a capture started from
            this screen owns it."""
            from galileo.current_object import pier_key
            key = pier_key(self._current_pier) if key is None else key
            if not _is_displayed(key) or self._imaging_capture_threads.get(key) is not None:
                return
            text = _session_status(key)
            if text is None:
                if session_shown.pop(key, False):      # the session has ended: back to this screen's own state
                    _paint_capture_state(_current_service(), key)
                return
            session_shown[key] = True
            status_label.setText(text)
            status_label.setToolTip(text)
            service = _current_service()
            if service.series_total:
                progress_bar.setValue(int(service.series_done / service.series_total * 1000))

        from galileo.ui.session_runner import get_session_controller
        _session_controller = get_session_controller(self)
        _session_controller.changed.connect(_paint_session_status)

        def _forget_session_status(_=None) -> None:
            import contextlib
            with contextlib.suppress(RuntimeError, TypeError):      # the controller is already gone
                _session_controller.changed.disconnect(_paint_session_status)

        page.destroyed.connect(_forget_session_status)

        def _paint_capture_state(service, key) -> None:
            """Repaint this page's preview/buttons from *service*'s own
            stored state — used both when a Pier's live capture-thread signal
            fires while it's the one displayed, and when switching TO a Pier
            (running or idle) so its controls catch up immediately."""
            if not _is_displayed(key):
                return
            _refresh_preview(service)
            _apply_orientation(service)
            save_frame_btn.setEnabled(service.current_frame is not None)
            save_stack_btn.setEnabled(service.stack_frame_count > 0)
            for button, on in ((annotate_btn, service.annotate_enabled), (photometry_btn, service.photometry_enabled)):
                button.blockSignals(True)
                button.setChecked(on)
                button.blockSignals(False)
            annotate_btn.setEnabled(service.current_frame is not None)
            photometry_btn.setEnabled(service.current_frame is not None)
            running = self._imaging_capture_threads.get(key) is not None
            capture_btn.setEnabled(not running)
            loop_btn.setEnabled(not running)
            stop_capture_btn.setEnabled(running)
            if running:
                total, done = service.series_total, service.series_done
                progress_bar.setValue(int(done / total * 1000) if total else 0)
                status_label.setText(f"Frame {done + 1} of {total} — capturing…" if total > 1 else "Capturing…")
            else:
                progress_bar.setValue(1000 if service.series_done else 0)
                status_label.setText(_series_summary(service) if service.series_done or service.stop_requested else "Idle")
                _paint_session_status(key)

        def _refresh_mosaic_indicator() -> None:
            # IMG-180: makes it visible, before Capture is pressed, that a mosaic is active and
            # Capture will run the whole thing rather than a single frame (reported as missing —
            # a plain "Capture" button gave no hint a mosaic was about to be shot pane by pane).
            service = _current_service()
            mosaic = service.active_mosaic
            active = mosaic is not None
            mosaic_indicator.setVisible(active)
            clear_mosaic_btn.setVisible(active)
            if active:
                mosaic_indicator.setText(
                    f"Mosaic active — {mosaic.cols}×{mosaic.rows} panels ({mosaic.total_panels} total). "
                    "Capture will slew to and expose every pane in turn, Quantity exposures each."
                )
                capture_btn.setText("Capture Mosaic")
                capture_btn.setToolTip(
                    "Slew to and expose every pane of the active mosaic in turn, Quantity exposures "
                    "at each, in pane-major order (IMG-180, FRAME-090). Clear Mosaic returns to a "
                    "single frame.")
                quantity_spin.setToolTip(
                    "How many exposures Capture takes at each pane before re-slewing to the next (IMG-180).")
            else:
                capture_btn.setText("Capture")
                capture_btn.setToolTip(
                    "Take Quantity frames one after another with these settings, independent of any "
                    "running sequence (IMG-070, IMG-150).")
                quantity_spin.setToolTip(
                    "How many frames Capture takes, one after another, with these settings (IMG-150).")

        def _clear_mosaic() -> None:
            _current_service().active_mosaic = None
            _refresh_mosaic_indicator()
            self._window.statusBar().showMessage("Mosaic cleared — Capture will take a single frame.", 4000)

        clear_mosaic_btn.clicked.connect(_clear_mosaic)
        _refresh_mosaic_indicator()

        looping: set = set()        # Pier keys whose capture restarts itself when it finishes

        def do_capture(loop: bool = False) -> None:
            from galileo.current_object import pier_key
            service = _current_service()
            key = pier_key(self._current_pier)
            looping.discard(key)
            service._camera = _selected_camera_backend()
            if service._camera is None:
                QMessageBox.information(
                    self._window, "No camera connected", self.camera_not_connected_message(),
                )
                return
            if self._imaging_filter_threads.get(key) is not None:
                self._window.statusBar().showMessage("Wait for the filter wheel and focuser to finish moving.", 4000)
                return
            if self._imaging_capture_threads.get(key) is not None:
                capture_log.note(service, "CAPTURE refused, the previous capture has not finished")
                self._window.statusBar().showMessage("A capture is already running on this Pier.", 4000)
                return

            mosaic_mode = service.active_mosaic is not None
            if mosaic_mode:
                service._mount = _nudge_mount_adapter()
                if service._mount is None:
                    QMessageBox.information(
                        self._window, "No mount connected",
                        "Capturing a mosaic needs a connected mount to move between panes — connect "
                        "one on Equipment > Mount, or use Clear Mosaic to take a single frame instead.",
                    )
                    return

            if loop:
                looping.add(key)
            service.object_name = _object_name()
            duration = exposure_spin.value()
            quantity = quantity_spin.value()
            frame_type = frame_type_combo.currentText()
            filter_name = filter_combo.currentText().strip()
            service.gain = gain_spin.value()
            service.offset = offset_spin.value()
            service.binning, service.binning_y = bin_x_spin.value(), bin_y_spin.value()
            service.auto_save_to_library = auto_save_check.isChecked()
            self._attach_refocus(service)
            service.live_stack_enabled = live_stack_check.isChecked()
            service.frame_context = self._imaging_frame_context()
            _sync_debayer_fallback(service)

            # Everything below is scoped to THIS capture (service/key fixed above) —
            # so a second capture started on a different Pier gets its own countdown,
            # its own QTimer and its own signal handlers, none of it shared with this
            # one. Each handler only paints the shared widgets if this Pier is still
            # the one displayed; either way it always updates *service*'s own state,
            # which is what a later switch back to this Pier repaints from.
            countdown: dict[str, Any] = {"timer": None, "start": 0.0, "duration": 0.0, "frame": 1, "total": 1}

            def _tick_countdown() -> None:
                # A tick from a capture that has ended (or been replaced) must not paint.
                if not _is_displayed(key) or self._imaging_capture_threads.get(key) is not countdown.get("thread"):
                    return
                import time
                elapsed = time.monotonic() - countdown["start"]
                remaining = max(0.0, countdown["duration"] - elapsed)
                fraction = min(1.0, elapsed / countdown["duration"]) if countdown["duration"] else 1.0
                frame, total = countdown["frame"], countdown["total"]
                progress_bar.setValue(int((frame - 1 + fraction) / total * 1000))
                prefix = f"Frame {frame} of {total} — " if total > 1 else ""
                status_label.setText(f"{prefix}Exposing… {remaining:0.1f}s left" if remaining > 0 else f"{prefix}Downloading…")

            def on_slew_started(index: int, total: int) -> None:
                # Mosaic capture only (IMG-180): the re-slew to each pane can take as long as an
                # exposure, so it gets its own status text rather than looking like a stall.
                if _is_displayed(key):
                    status_label.setText(f"Slewing to pane {index} of {total}…")

            def on_frame_started(frame: int, total: int) -> None:
                import time
                countdown["start"], countdown["frame"], countdown["total"] = time.monotonic(), frame, total

            def on_frame_done(_frame: int, _total: int) -> None:
                # Each frame is shown as it arrives, not only the last one of a series.
                if not _is_displayed(key):
                    return
                _refresh_preview(service)
                _apply_orientation(service)
                save_frame_btn.setEnabled(service.current_frame is not None)
                save_stack_btn.setEnabled(service.stack_frame_count > 0)
                annotate_btn.setEnabled(service.current_frame is not None)
                photometry_btn.setEnabled(service.current_frame is not None)

            def _end_capture(restarting: bool = False) -> None:
                capture_log.note(service, "screen told the capture has ended (loop restarting: %s)", restarting)
                self._imaging_capture_threads.pop(key, None)
                # Always stop this capture's countdown timer, displayed or not: left running it keeps
                # painting the finished capture's last "Frame N of N" over the next capture's status.
                timer = countdown["timer"]
                if timer is not None:
                    timer.stop()
                    countdown["timer"] = None
                if not _is_displayed(key) or restarting:
                    return      # a looping capture restarts at once: leave Stop live, Capture/Loop off
                capture_btn.setEnabled(True)
                loop_btn.setEnabled(True)
                stop_capture_btn.setEnabled(False)

            def on_capture_finished() -> None:
                restart = key in looping and not service.stop_requested and _is_displayed(key)
                _end_capture(restarting=restart)
                summary = _series_summary(service)
                if service.library_ids:
                    _refresh_library_images()
                if _is_displayed(key):
                    progress_bar.setValue(1000)
                    save_stack_btn.setEnabled(service.stack_frame_count > 0)
                    status_label.setText(summary)
                    status_label.setToolTip(summary)
                    on_frame_done(0, 0)
                self._window.statusBar().showMessage(summary, 6000)
                if key in looping:
                    if not restart:
                        looping.discard(key)
                    else:
                        # Stop pressed before this fires removes the key, so it must not restart.
                        def _restart() -> None:
                            if key in looping:
                                do_capture(loop=True)
                            if self._imaging_capture_threads.get(key) is None:
                                _end_capture()      # stopped, or do_capture bailed out: release the buttons
                        call_later(page, 0, _restart)

            def on_capture_failed(message: str) -> None:
                looping.discard(key)
                _end_capture()
                logger.error("Manual capture failed: %s", message)
                if service.library_ids:
                    _refresh_library_images()
                if _is_displayed(key):
                    status_label.setText("Idle")
                    progress_bar.setValue(0)
                self._window.statusBar().showMessage("Capture failed — see log.", 6000)

            if _is_displayed(key):
                import time
                countdown.update(start=time.monotonic(), duration=duration, frame=1, total=quantity)
                capture_btn.setEnabled(False)
                loop_btn.setEnabled(False)
                stop_capture_btn.setEnabled(True)
                progress_bar.setValue(0)
                status_label.setToolTip("")
                _tick_countdown()

            timer = QTimer(page)
            timer.timeout.connect(_tick_countdown)
            timer.start(100)
            countdown["timer"] = timer

            # These handlers paint widgets and edit shared state, and the signals are emitted from the
            # worker thread. A closure connected without a type can run on the emitting thread, so with
            # two Piers capturing at once two threads would touch the UI together — queue them onto the
            # UI thread.
            queued = Qt.ConnectionType.QueuedConnection
            if mosaic_mode:
                solver = None
                if service.live_stack_enabled:
                    # Solving each pane's first frame places it on the mosaic canvas by the sky, not
                    # by where the mount was told to point. No usable solver just means planned places.
                    try:
                        from galileo.observatory import make_pier_solver
                        solver = make_pier_solver(self._current_pier)
                    except Exception:
                        logger.info("No plate solver for placing mosaic panes; using planned positions.",
                                    exc_info=True)
                thread = _MosaicCaptureThread(service, quantity, duration, filter_name, frame_type, page,
                                              solver=solver)
                thread.slew_started.connect(on_slew_started, queued)
            else:
                thread = _CaptureThread(service, quantity, duration, filter_name, frame_type, page)
            thread.frame_started.connect(on_frame_started, queued)
            thread.frame_done.connect(on_frame_done, queued)
            thread.finished_ok.connect(on_capture_finished, queued)
            thread.failed.connect(on_capture_failed, queued)
            self._imaging_capture_threads[key] = thread
            countdown["thread"] = thread
            capture_log.note(service, "%s pressed: quantity=%d object=%r", "LOOP" if loop else "CAPTURE", quantity,
                             service.object_name)
            thread.start()
            _tick_countdown()

        capture_btn.clicked.connect(lambda: do_capture())
        loop_btn.clicked.connect(lambda: do_capture(loop=True))

        def stop_capture() -> None:
            # Stops whichever Pier is currently displayed's own capture — a
            # different Pier's in-flight capture is untouched.
            from galileo.current_object import pier_key
            looping.discard(pier_key(self._current_pier))
            service = _current_service()
            capture_log.note(service, "STOP pressed: capture thread alive: %s",
                             self._imaging_capture_threads.get(pier_key(self._current_pier)) is not None)
            service.request_stop()
            status_label.setText("Stopping…")
            camera = service._camera
            if camera is not None:
                import asyncio
                try:
                    asyncio.run(camera.abort_exposure())
                except Exception as exc:
                    logger.exception("Could not abort the exposure")
                    capture_log.note(service, "camera ABORT FAILED: %s: %s", type(exc).__name__, exc)
                else:
                    capture_log.note(service, "camera abort sent")

        stop_capture_btn.clicked.connect(stop_capture)

        def stop_every_capture() -> None:       # every Pier, for a protective stop (the host aborts the cameras)
            looping.clear()
            for service in list(getattr(self, "_imaging_services", {}).values()):
                service.request_stop()
            nudge_motion.stop_all()

        from galileo.ui.safety_host import register_stopper
        register_stopper(self, "imaging", stop_every_capture)

        # --- Camera cooling: live temperature readout, target and cooler switch ---------------
        # Device calls run on a short-lived worker thread (an Alpaca poll is an HTTP round trip) and
        # hand the result back to the UI thread through a queued signal.
        from PySide6.QtCore import Signal as _Signal

        class _CoolingBridge(QObject):
            state = _Signal(object)        # dict from read_cooling(), or None when unavailable
            failed = _Signal(str)

        cooling_bridge = _CoolingBridge(page)
        cooling_busy = threading.Event()

        def _cooling_worker(camera, action) -> None:
            import asyncio

            async def run():
                if action is not None:
                    await action(camera)
                return await camera.read_cooling()
            try:
                try:
                    info = asyncio.run(run())
                except Exception as exc:
                    logger.debug("Camera cooling call failed", exc_info=True)
                    cooling_bridge.failed.emit(str(exc))
                else:
                    cooling_bridge.state.emit(info)
            except RuntimeError:
                logger.debug("Imaging screen closed before the cooling reading arrived")
            finally:
                cooling_busy.clear()

        def _cooling_call(action=None) -> None:
            camera = _selected_camera_backend()
            if camera is None or not hasattr(camera, "read_cooling") or cooling_busy.is_set():
                if action is None:
                    camera_temp_label.setText("—")
                return
            cooling_busy.set()
            threading.Thread(target=_cooling_worker, args=(camera, action), daemon=True).start()

        def _on_cooling_state(info) -> None:
            import math
            temp = info.get("temperature")
            text = "—" if temp is None or math.isnan(temp) else f"{temp:.1f} °C"
            if info.get("power"):
                text += f"  ({info['power']:.0f}% power)"
            camera_temp_label.setText(text)
            on = info.get("cooler_on")
            if on is not None and on != cooler_check.isChecked():
                cooler_check.blockSignals(True)
                cooler_check.setChecked(on)
                cooler_check.blockSignals(False)

        def _on_cooling_failed(message: str) -> None:
            self._window.statusBar().showMessage(f"Camera cooling: {message}", 6000)

        cooling_bridge.state.connect(_on_cooling_state, Qt.ConnectionType.QueuedConnection)
        cooling_bridge.failed.connect(_on_cooling_failed, Qt.ConnectionType.QueuedConnection)

        def _apply_cooler(on: bool) -> None:
            target = target_temp_spin.value()

            async def action(camera):
                if on:
                    await camera.set_temperature(target)    # also switches the cooler on (INDI)
                await camera.set_cooler(on)
            _cooling_call(action)

        cooler_check.toggled.connect(_apply_cooler)

        def _retarget() -> None:
            if cooler_check.isChecked():
                _apply_cooler(True)

        target_temp_spin.editingFinished.connect(_retarget)

        def _remember_target(value: float) -> None:     # EQP-CAM-050: what Cool on connect cools to
            if self._current_pier is None:
                return
            from galileo.observatory import set_camera_cool_target
            try:
                set_camera_cool_target(self._current_pier, self._active_camera_slot, value)
            except Exception:
                logger.exception("Could not save the camera's cooling target")
            show = (self._device_pages.get("camera") or {}).get("show_cool_target")
            if show is not None:
                show(self._active_camera_slot, value)

        target_temp_spin.valueChanged.connect(_remember_target)
        self._apply_camera_imaging_defaults()           # show the selected camera's saved Target

        cooling_timer = QTimer(page)
        cooling_timer.timeout.connect(lambda: _cooling_call())
        cooling_timer.start(5000)

        def _show_cooling() -> None:
            cooling_dialog.show()
            cooling_dialog.raise_()
            cooling_dialog.activateWindow()
            _cooling_call()                       # a current reading at once, not at the next tick

        cooling_btn.clicked.connect(_show_cooling)
        call_later(page, 500, _cooling_call)

        def _populate_more_menu() -> None:
            """Rebuild the More menu from the connected switch device: one row per channel ticked Show on
            imaging (EQP-SW-150) — a toggle, plus a percentage for a dew heater."""
            from PySide6.QtWidgets import QWidgetAction
            from galileo.core.devices import DeviceCategory
            from galileo.current_object import pier_key
            from galileo.desktop_devices import PierAdapters
            from galileo.imaging_switches import shown_channels
            from galileo.switch_ops import SwitchOps

            more_menu.clear()

            def note(text: str) -> None:
                action = more_menu.addAction(text)
                action.setEnabled(False)

            key = pier_key(self._current_pier)

            # Flat panel: Park/Unpark (by the cover's state; none on an Observatory Panel) and LED On/Off.
            panel_page = self._device_pages.get("flat_panel") or {}
            panel_for = panel_page.get("adapter_for")
            panel = (panel_for(key) if panel_for else None) or PierAdapters(DeviceCategory.FLAT_PANEL).get(key)
            if panel is not None:
                from galileo.simple_device_ops import FlatPanelOps, describe_flat_panel
                panel_ops = FlatPanelOps(lambda: panel)
                view = describe_flat_panel(panel_ops.status("the flat panel") or {})

                def panel_done(outcome) -> None:
                    if not outcome.ok:
                        self._window.statusBar().showMessage(outcome.message or "Flat panel is not connected.", 6000)

                def panel_run(method: str, action: str, *args) -> None:
                    send_command(self._window, self._window, ("command", id(panel)),
                                 lambda: panel_ops.run(method, *args, action=action), panel_done)

                if panel_page.get("panel_type") != "Observatory Panel":
                    if view.cover == "Parked":
                        more_menu.addAction("Unpark").triggered.connect(lambda _c=False: panel_run("open_cover", "unpark"))
                    else:
                        more_menu.addAction("Park").triggered.connect(lambda _c=False: panel_run("close_cover", "park"))
                if view.light == "On":
                    more_menu.addAction("LED Off").triggered.connect(lambda _c=False: panel_run("light_off", "light off"))
                else:
                    more_menu.addAction("LED On").triggered.connect(lambda _c=False: panel_run("light_on", "light on"))

                def set_brightness() -> None:
                    from PySide6.QtWidgets import QDialogButtonBox
                    dialog = QDialog(self._window)
                    dialog.setWindowTitle("Set Brightness")
                    box = QVBoxLayout(dialog)
                    box.addWidget(QLabel("Flat panel brightness"))
                    row = QHBoxLayout()
                    slider = QSlider(Qt.Orientation.Horizontal)
                    slider.setRange(0, 1000)
                    entry = QSpinBox()
                    entry.setRange(0, 1000)
                    slider.valueChanged.connect(entry.setValue)
                    entry.valueChanged.connect(slider.setValue)
                    entry.setValue(view.brightness or 0)
                    row.addWidget(slider, 1)
                    row.addWidget(entry)
                    box.addLayout(row)
                    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    buttons.accepted.connect(dialog.accept)
                    buttons.rejected.connect(dialog.reject)
                    box.addWidget(buttons)
                    if dialog.exec() != QDialog.DialogCode.Accepted:
                        return
                    panel_run("set_brightness", "set brightness", entry.value())

                more_menu.addAction("Set Brightness…").triggered.connect(lambda _c=False: set_brightness())
                more_menu.addSeparator()

            adapter_for = (self._device_pages.get("switch") or {}).get("adapter_for")   # the Switches page's connection
            adapter = (adapter_for(key) if adapter_for else None) or PierAdapters(DeviceCategory.SWITCH).get(key)
            if adapter is None:
                return note("No switch device connected (Equipment > Switches)")
            ops = SwitchOps(lambda: adapter)
            result = ops.read_panel()
            if result is None or result.error:
                return note(result.error if result is not None else "No switch device connected")
            channels = shown_channels(result.panel, key)
            if not channels:
                return note("Tick Show on imaging for a channel on Equipment > Switches")

            def write(channel, then=None, owner=None, **kwargs) -> None:
                def done(outcome) -> None:
                    if not outcome.ok:
                        self._window.statusBar().showMessage(outcome.message, 8000)
                    if then is not None:
                        then(outcome.ok)

                send_command(self._window, owner or self._window, ("write", id(adapter), channel.id),
                             lambda: ops.set_channel(channel, **kwargs), done)

            def confirm_off(label: str) -> bool:
                from galileo.ui.session_runner import get_session_controller
                try:
                    running = key in get_session_controller(self).run_snapshot()
                except Exception:
                    running = False
                if not running:
                    return True
                return QMessageBox.question(
                    self._window, "Switch off during a session",
                    f"A session is running on this Pier. Switch off {label!r}?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

            for channel in channels:
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(8, 2, 8, 2)
                row_layout.addWidget(QLabel(channel.label), 1)
                enabled = channel.writable and channel.available
                toggle = QPushButton("On" if channel.on else "Off")
                toggle.setCheckable(True)
                toggle.setChecked(bool(channel.on))
                toggle.setEnabled(enabled)
                toggle.setObjectName("AccentButton" if channel.on else "")

                def clicked(checked: bool, channel=channel, toggle=toggle) -> None:
                    if not checked and not confirm_off(channel.label):
                        toggle.setChecked(True)
                        return
                    def written(ok: bool) -> None:
                        if not ok:
                            toggle.setChecked(not checked)
                            return
                        toggle.setText("On" if checked else "Off")
                        toggle.setObjectName("AccentButton" if checked else "")
                        toggle.style().unpolish(toggle)
                        toggle.style().polish(toggle)

                    write(channel, then=written, owner=toggle, on=checked)

                toggle.clicked.connect(clicked)
                row_layout.addWidget(toggle)
                if channel.kind == "dew":
                    duty = QSpinBox()
                    duty.setRange(0, 100)
                    duty.setSuffix(" %")
                    duty.setValue(round(channel.duty or 0))
                    duty.setEnabled(enabled)
                    set_btn = QPushButton("Set")
                    set_btn.setEnabled(enabled)
                    set_btn.clicked.connect(lambda _c=False, channel=channel, duty=duty: write(channel, duty=float(duty.value())))
                    row_layout.addWidget(duty)
                    row_layout.addWidget(set_btn)
                widget_action = QWidgetAction(more_menu)
                widget_action.setDefaultWidget(row)
                more_menu.addAction(widget_action)

        more_menu.aboutToShow.connect(_populate_more_menu)

        def _open_framing() -> None:
            self._open_framing_dialog(_current_service())
            _refresh_mosaic_indicator()

        framing_btn.clicked.connect(_open_framing)

        def _open_flats() -> None:
            self._open_flats_dialog(_current_service())

        flats_btn.clicked.connect(_open_flats)

        def _open_darks() -> None:
            self._open_darks_dialog()

        darks_btn.clicked.connect(_open_darks)
        refocus_btn.clicked.connect(lambda: self._open_refocus_dialog(_current_service()))

        def save_frame() -> None:
            service = _current_service()
            if service.current_frame is None:
                return
            service.object_name = _object_name()
            path, _ = QFileDialog.getSaveFileName(
                self._window, "Save Frame", service.suggested_filename(), service.save_file_filter,
            )
            if not path:
                return
            try:
                service.save_current_frame(path)
            except Exception:
                logger.exception("Could not save frame to %s", path)
                self._window.statusBar().showMessage("Could not save frame — see log.", 6000)
                return
            logger.info("Saved frame to %s", path)
            self._window.statusBar().showMessage(f"Saved frame to {path}.", 4000)

        save_frame_btn.clicked.connect(save_frame)

        def save_stack_to_file() -> None:
            service = _current_service()
            path, _ = QFileDialog.getSaveFileName(
                self._window, "Save Stack", service.stack_filename(), service.save_file_filter,
            )
            if not path:
                return
            try:
                service.save_stack(path)
            except Exception:
                logger.exception("Could not save the stack to %s", path)
                self._window.statusBar().showMessage("Could not save the stack — see log.", 6000)
                return
            logger.info("Saved the stack of %d frames to %s", service.stack_frame_count, path)
            self._window.statusBar().showMessage(f"Saved the stack to {path}.", 4000)

        def save_stack_to_library() -> None:
            service = _current_service()
            service.object_name = _object_name()
            try:
                file_id = service.save_stack_to_library()
            except Exception:
                logger.exception("Could not add the stack to the Library")
                self._window.statusBar().showMessage("Could not add the stack to the Library — see log.", 6000)
                return
            if file_id:
                _refresh_library_images()
                message = f"Added the stack of {service.stack_frame_count} frames to the Library."
                if service.library_note:
                    message += f" {service.library_note}"
                self._window.statusBar().showMessage(message, 6000)
            else:
                self._window.statusBar().showMessage(
                    service.library_note or "The stack was not added to the Library — see log.", 8000)

        def save_stack() -> None:
            """Ask where the stack should go — the Library files it in the repository, a file
            puts it wherever the user says."""
            if _current_service().stack_frame_count == 0:
                return
            menu = QMenu(page)
            to_library = menu.addAction("Save to Library")
            to_file = menu.addAction("Save to File…")
            to_library.triggered.connect(save_stack_to_library)
            to_file.triggered.connect(save_stack_to_file)
            menu.exec(save_stack_btn.mapToGlobal(save_stack_btn.rect().bottomLeft()))

        save_stack_btn.clicked.connect(save_stack)
        self._imaging_ui.update({
            "live_stack": live_stack_check, "debayer": debayer_check, "subtract_dark": subtract_dark_check, "exposure": exposure_spin, "dark_available": dark_available_label,
            "refresh_dark_available": _refresh_dark_available, "save_stack_button": save_stack_btn,
            "save_stack_to_library": save_stack_to_library, "save_stack_to_file": save_stack_to_file,
        })

        def _reload_for_pier() -> None:
            """Repaint this page for the newly-current Pier (registered below into
            self._device_pages, so a Pier switch's existing reload fan-out in
            _observatory_pier.py picks it up automatically) — whether it's idle,
            mid-capture, or just finished, without disturbing any other Pier's
            own in-flight capture."""
            from galileo.current_object import pier_key
            service = _current_service()
            key = pier_key(self._current_pier)
            _refresh_mosaic_indicator()
            _paint_capture_state(service, key)

        self._device_pages["imaging"] = {"reload": _reload_for_pier}

        _apply_orientation(_current_service())
        return page
