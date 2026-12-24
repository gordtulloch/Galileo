# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Builds the Solve page's controls (left column, tabs, polar-alignment tab, log pane)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QFrame, QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QProgressBar, QPushButton, QRadioButton, QSpinBox, QSplitter, QTableWidget, QTabWidget, QVBoxLayout, QWidget
from galileo.platesolve import SolveAction
from galileo.polaralign import DEFAULT_TARGET_ARCSEC, MAX_TARGET_ARCSEC, MIN_TARGET_ARCSEC
from galileo.ui._image_view import build_zoom_toolbar
from galileo.ui.frame_layout import FrameLayoutChoice
from galileo.ui.solve_widgets import PolarTargetPlot, SolveErrorPlot, SolveImageView


def _heading_box(title: str) -> tuple[QGroupBox, QVBoxLayout]:
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(8, 6, 8, 8)
    layout.setSpacing(4)
    return box, layout


def _value_label() -> QLabel:
    label = QLabel("—")
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget as _MixinBase  # type checkers see a widget (it is mixed into one)
else:
    _MixinBase = object




class SolveBuildMixin(_MixinBase):
    """Builds the Solve page's controls (left column, tabs, polar-alignment tab, log pane)."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any:
            """Type checking only: the attributes this mixin uses are supplied by the class it is mixed into."""

    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 12)
        root.setSpacing(12)

        self._root = root
        root.addWidget(self._build_left_column())

        # Two boxes the layout can arrange: the frame (with its zoom toolbar) and the results
        # (tabs and log). Landscape stacks them in the right column; portrait puts the results
        # beside the controls and the frame in its own full-height column (see _apply_orientation).
        self._right = QWidget()
        self._right_layout = QVBoxLayout(self._right)
        self._right_layout.setContentsMargins(0, 0, 0, 0)
        self._right_layout.setSpacing(8)
        self._image_box = QWidget()
        upper = QVBoxLayout(self._image_box)
        upper.setContentsMargins(0, 0, 0, 0)
        self.image_view = SolveImageView()
        self._zoom_toolbar = self._build_image_tools()
        upper.addLayout(self._zoom_toolbar)
        upper.addWidget(self.image_view, 1)
        self._results_box = QWidget()
        lower = QVBoxLayout(self._results_box)
        lower.setContentsMargins(0, 0, 0, 0)
        lower.setSpacing(8)
        lower.addWidget(self._build_tabs(), 1)
        self._right_layout.addWidget(self._image_box, 3)
        self._right_layout.addWidget(self._results_box, 2)
        root.addWidget(self._right, 1)
        self.layout_choice = FrameLayoutChoice(self, self._image_box, self._apply_orientation)
        self._zoom_toolbar.insertWidget(1, self.layout_choice.button)     # beside Fit

    def _apply_orientation(self, orientation: str) -> None:
        """Landscape: the frame above the results, right of the controls. Portrait: the results
        beside the controls and the frame in its own full-height column at the right."""
        from galileo.ui.imaging import PORTRAIT
        for box in (self._image_box, self._results_box):
            self._right_layout.removeWidget(box)
            self._root.removeWidget(box)
        if orientation == PORTRAIT:
            self._root.removeWidget(self._right)
            self._right.setVisible(False)
            self._root.addWidget(self._results_box, 1)
            self._root.addWidget(self._image_box)
        else:
            self._right.setVisible(True)
            self._root.addWidget(self._right, 1)
            self._right_layout.addWidget(self._image_box, 3)
            self._right_layout.addWidget(self._results_box, 2)
        self._image_box.setVisible(True)
        self._results_box.setVisible(True)
        self._arrange_results(orientation == PORTRAIT)

    def _arrange_results(self, portrait: bool) -> None:
        """Landscape: the results table left of the error plot. Portrait: the plot on top
        with the table beneath it, since the column is narrow and tall."""
        splitter, table_box, plot = self._results_splitter, self._results_table_box, self.error_plot
        splitter.setOrientation(Qt.Orientation.Vertical if portrait else Qt.Orientation.Horizontal)
        splitter.insertWidget(0, plot if portrait else table_box)
        splitter.insertWidget(1, table_box if portrait else plot)
        splitter.setStretchFactor(0, 2 if portrait else 3)
        splitter.setStretchFactor(1, 3 if portrait else 2)

    def _build_left_column(self) -> QWidget:
        column = QWidget()
        column.setFixedWidth(330)
        box = QVBoxLayout(column)
        self._left_layout = box
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)

        # The column scrolls, so its boxes never make the whole window too tall for the screen.
        scroll = QScrollArea()
        scroll.setFixedWidth(342)    # the column plus room for the scroll bar
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        title = QLabel("Solve")
        title.setObjectName("PageTitle")
        box.addWidget(title)

        # Solver Control ---------------------------------------------------
        control, layout = _heading_box("Solver Control")
        self.capture_btn = QPushButton("Capture && Solve")
        self.capture_btn.setObjectName("AccentButton")
        self.capture_btn.setToolTip(
            "Take an exposure with the selected camera, solve it, then do the Solver Action below.")
        self.capture_btn.clicked.connect(self.capture_and_solve)
        layout.addWidget(self.capture_btn)
        self.load_btn = QPushButton("Load && Slew…")
        self.load_btn.setToolTip("Solve a frame from the Library or disk and slew the mount to where it points.")
        load_menu = QMenu(self.load_btn)
        self.load_library_action = load_menu.addAction("From the Library…")
        self.load_library_action.triggered.connect(self.load_from_library)
        self.load_disk_action = load_menu.addAction("From disk…")
        self.load_disk_action.triggered.connect(self.load_from_disk)
        self.load_btn.setMenu(load_menu)
        layout.addWidget(self.load_btn)
        stop_row = QHBoxLayout()
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self.stop)
        stop_row.addWidget(self.stop_btn, 1)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setProperty("helpKey", "busy")
        self.busy.setTextVisible(False)
        self.busy.setFixedSize(46, 12)
        stop_row.addWidget(self.busy)
        layout.addLayout(stop_row)
        self.exposure_box = QWidget()
        exposure_layout = QVBoxLayout(self.exposure_box)
        exposure_layout.setContentsMargins(0, 0, 0, 0)
        exposure_layout.setSpacing(2)
        self.exposure_label = QLabel()
        self.exposure_label.setProperty("helpKey", "exposure progress")
        self.exposure_bar = QProgressBar()
        self.exposure_bar.setProperty("helpKey", "exposure progress")
        self.exposure_bar.setTextVisible(False)
        self.exposure_bar.setFixedHeight(12)
        exposure_layout.addWidget(self.exposure_label)
        exposure_layout.addWidget(self.exposure_bar)
        self.exposure_box.setVisible(False)
        layout.addWidget(self.exposure_box)
        box.addWidget(control)

        # Solver Action ----------------------------------------------------
        action, layout = _heading_box("Solver Action")
        self.action_radios = {
            SolveAction.SYNC: QRadioButton("Sync"),
            SolveAction.SLEW_TO_TARGET: QRadioButton("Slew to Target"),
            SolveAction.NOTHING: QRadioButton("Nothing"),
        }
        self.action_radios[SolveAction.SYNC].setToolTip("Tell the mount where it is really pointing.")
        self.action_radios[SolveAction.SLEW_TO_TARGET].setToolTip(
            "Slew to the target, then solve, sync and slew again until within Accuracy. The target is the "
            "Pier's current object (picked in the Star Atlas); with none, it is where the mount was "
            "pointing when Capture & Solve began.")
        self.action_radios[SolveAction.NOTHING].setToolTip("Only solve; leave the mount alone.")
        self.action_radios[SolveAction.SLEW_TO_TARGET].setChecked(True)
        for radio in self.action_radios.values():
            layout.addWidget(radio)
        self.target_label = QLabel()
        self.target_label.setProperty("helpKey", "target")
        self.target_label.setWordWrap(True)
        layout.addWidget(self.target_label)
        self.auto_centre_check = QCheckBox("Auto-Centre")
        self.auto_centre_check.setToolTip(
            "Capture, solve and centre on the Pier's current object now, then again every Auto-Centre Cadence, "
            "whatever Solver Action is chosen above. Uses the camera and mount, so a pass is skipped while a session "
            "or the Imaging screen is capturing, and the option is disabled (and unticked) while guiding runs.")
        self.auto_centre_check.toggled.connect(self._on_auto_centre_toggled)
        layout.addWidget(self.auto_centre_check)
        cadence_row = QHBoxLayout()
        cadence_row.addWidget(QLabel("Auto-Centre Cadence:"))
        self.auto_centre_cadence = QSpinBox()
        self.auto_centre_cadence.setRange(1, 720)
        self.auto_centre_cadence.setValue(2)
        self.auto_centre_cadence.setSuffix(" min")
        self.auto_centre_cadence.setToolTip("Minutes between Auto-Centre solves.")
        self.auto_centre_cadence.valueChanged.connect(self._on_auto_centre_cadence_changed)
        cadence_row.addWidget(self.auto_centre_cadence)
        cadence_row.addStretch(1)
        layout.addLayout(cadence_row)
        box.addWidget(action)

        # Telescope Coordinates --------------------------------------------
        scope, layout = _heading_box("Telescope Coordinates (JNow)")
        grid = QGridLayout()
        grid.addWidget(QLabel("RA:"), 0, 0)
        self.scope_ra = QLineEdit()
        self.scope_ra.setReadOnly(True)
        grid.addWidget(self.scope_ra, 0, 1)
        grid.addWidget(QLabel("Accuracy:"), 0, 2)
        self.accuracy_spin = QSpinBox()
        self.accuracy_spin.setRange(1, 3600)
        self.accuracy_spin.setValue(30)
        self.accuracy_spin.setSuffix("″")
        self.accuracy_spin.setFixedWidth(84)
        self.accuracy_spin.setToolTip("Slew to Target repeats until the solution is within this many arcseconds of the target.")
        self.accuracy_spin.valueChanged.connect(lambda value: (self.error_plot.set_ring(float(value))))
        grid.addWidget(self.accuracy_spin, 0, 3)
        grid.addWidget(QLabel("DE:"), 1, 0)
        self.scope_dec = QLineEdit()
        self.scope_dec.setReadOnly(True)
        grid.addWidget(self.scope_dec, 1, 1)
        grid.addWidget(QLabel("Settle:"), 1, 2)
        self.settle_spin = QSpinBox()
        self.settle_spin.setRange(0, 60000)
        self.settle_spin.setSingleStep(100)
        self.settle_spin.setValue(1500)
        self.settle_spin.setSuffix(" ms")
        self.settle_spin.setFixedWidth(84)
        self.settle_spin.setToolTip("How long to wait after a slew before taking the next frame.")
        grid.addWidget(self.settle_spin, 1, 3)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        box.addWidget(scope)

        # Solution Coordinates ---------------------------------------------
        solution, layout = _heading_box("Solution Coordinates (JNow)")
        grid = QGridLayout()
        self.solution: dict[str, QLabel] = {key: _value_label() for key in
                                            ("ra", "dec", "err", "pix", "pa", "fov", "ratio", "fl", "fnum")}
        self.solution["ratio"].setToolTip("The solved pixel scale divided by the scale the optical train predicts.")
        for row, cells in enumerate((("RA:", "ra", "DE:", "dec"), ("Err:", "err", None, None),
                                     ("Pix:", "pix", "PA:", "pa"), ("FOV:", "fov", "R:", "ratio"),
                                     ("FL:", "fl", "F/:", "fnum"))):
            grid.addWidget(QLabel(cells[0]), row, 0)
            if cells[2] is None:
                grid.addWidget(self.solution[cells[1]], row, 1, 1, 3)
            else:
                grid.addWidget(self.solution[cells[1]], row, 1)
                grid.addWidget(QLabel(cells[2]), row, 2)
                grid.addWidget(self.solution[cells[3]], row, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)
        box.addWidget(solution)

        # Capture Options --------------------------------------------------
        options, layout = _heading_box("Plate Solve Capture Options")
        form = QFormLayout()
        self.exposure_spin = QDoubleSpinBox()
        self.exposure_spin.setRange(0.001, 600.0)
        self.exposure_spin.setDecimals(2)
        self.exposure_spin.setValue(5.0)
        self.exposure_spin.setSuffix(" s")
        form.addRow("Exp:", self.exposure_spin)
        self.bin_combo = QComboBox()
        self.bin_combo.addItems(["1x1", "2x2", "3x3", "4x4"])
        self.bin_combo.setToolTip("Camera binning for solve frames. Binning makes stars brighter and the frame smaller, "
                                  "so it solves faster.")
        form.addRow("Bin:", self.bin_combo)
        self.gain_spin = QSpinBox()
        self.gain_spin.setRange(0, 100000)
        self.gain_spin.setSpecialValueText("Camera")
        self.gain_spin.setToolTip("Gain for solve frames (the ISO value for a DSLR). Camera leaves it as configured.")
        form.addRow("Gain/ISO:", self.gain_spin)
        self.filter_combo = QComboBox()
        self.filter_combo.addItem("Current")
        self.filter_combo.setToolTip("Filter to solve through. The first entry names the filter in the beam now and leaves the wheel "
            "where it is; pick another to move the wheel there first.")
        form.addRow("Filter:", self.filter_combo)
        layout.addLayout(form)
        self.subtract_dark_check = QCheckBox("Subtract dark")
        self.subtract_dark_check.setToolTip(
            "Subtract the Library's dark master from each frame before it is solved and shown, when one exists "
            "for this camera and optics at the same exposure and binning. Your own files are not changed. The line "
            "under the picture says which master was used, or why none was. "
            "Ticked for you when a matching master is available; your own choice is kept for that setup.")
        self.dark_available_label = QLabel()
        self.dark_available_label.setProperty("helpKey", "subtract dark")
        dark_row = QHBoxLayout()
        dark_row.addWidget(self.subtract_dark_check)
        dark_row.addWidget(self.dark_available_label)
        dark_row.addStretch(1)
        layout.addLayout(dark_row)
        box.addWidget(options)

        # Solver Mode ------------------------------------------------------
        mode, layout = _heading_box("Solver Mode")
        mode_row = QHBoxLayout()
        self.astap_radio = QRadioButton("ASTAP")
        self.astap_radio.setChecked(True)
        self.astap_radio.setToolTip("The local ASTAP solver; works with no internet connection.")
        mode_row.addWidget(self.astap_radio)
        self._mode_backends = {self.astap_radio: "astap"}
        self._mode_row = mode_row
        self._plugin_radios: dict[str, QRadioButton] = {}
        self._add_plugin_modes()
        layout.addLayout(mode_row)
        box.addWidget(mode)

        box.addStretch(1)
        scroll.setWidget(column)
        return scroll

    def _add_plugin_modes(self) -> list[QRadioButton]:
        """Bring the plugin solvers' buttons (PLUG-220), e.g. Skyshot, in line with what is offered
        now: drop those that have gone, add those that are new. Returns the new buttons."""
        from galileo.platesolve import SolverBackendRegistry
        offered = SolverBackendRegistry.offered()
        for key in [k for k, r in self._plugin_radios.items() if offered.get(k) != r.text()]:
            radio = self._plugin_radios.pop(key)
            del self._mode_backends[radio]
            self._mode_row.removeWidget(radio)
            radio.setParent(None)
            radio.deleteLater()
        added = []
        for key, label in offered.items():
            if key in self._plugin_radios:
                continue
            radio = QRadioButton(label)
            radio.setToolTip(f"{label}, added by a plugin. Set it up under its own page in Options.")
            self._mode_row.addWidget(radio)
            self._mode_backends[radio] = key
            self._plugin_radios[key] = radio
            added.append(radio)
        return added

    def _build_image_tools(self) -> QHBoxLayout:
        self.frame_label = QLabel("No frame yet")
        self.frame_label.setProperty("helpKey", "frame")
        self.image_view.setProperty("helpKey", "frame")
        return build_zoom_toolbar(self.image_view, self.frame_label)

    def _build_tabs(self) -> QTabWidget:
        tabs = QTabWidget()

        results = QWidget()
        layout = QVBoxLayout(results)
        layout.setContentsMargins(6, 6, 6, 6)
        intro = QLabel("The results of each solve, from Capture & Solve, Load & Slew, or any other part of Galileo, appear below.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._results_splitter = splitter
        left = QWidget()
        self._results_table_box = left
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 6)
        self.table.setObjectName("TransparentList")   # shows the content-area picture (theme.py)
        self.table.setProperty("helpKey", "solution results")
        self.table.setHorizontalHeaderLabels(["RA", "DEC", "Obj Name", "Result", "dRA", "dDE"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setWordWrap(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        left_box.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        self.clear_results_btn = QPushButton("Clear")
        self.clear_results_btn.setToolTip("Remove every result.")
        self.clear_results_btn.clicked.connect(self.clear_results)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setToolTip("Remove the selected results.")
        self.remove_btn.clicked.connect(self.remove_selected)
        self.save_btn = QPushButton("Save…")
        self.save_btn.setToolTip("Save the results as a CSV file.")
        self.save_btn.clicked.connect(self.save_results)
        for button in (self.clear_results_btn, self.remove_btn, self.save_btn):
            buttons.addWidget(button)
        buttons.addStretch(1)
        left_box.addLayout(buttons)
        splitter.addWidget(left)

        self.error_plot = SolveErrorPlot()
        self.error_plot.setProperty("helpKey", "error plot")
        splitter.addWidget(self.error_plot)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)
        tabs.addTab(results, "Solution Results")

        polar = self._build_polar_tab()
        tabs.addTab(polar, "Polar Alignment")
        return tabs

    def _build_polar_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 6, 6, 6)
        self.polar_stage = QLabel("")
        self.polar_stage.setProperty("helpKey", "polar alignment steps")
        layout.addWidget(self.polar_stage)
        self.polar_setup = QLabel("")
        self.polar_setup.setWordWrap(True)
        self.polar_setup.setProperty("helpKey", "before you start")
        layout.addWidget(self.polar_setup)

        controls = QHBoxLayout()
        self.polar_start_btn = QPushButton("Start Polar Alignment")
        self.polar_start_btn.setObjectName("AccentButton")
        self.polar_start_btn.setToolTip("Uses the exposure under Plate Solve Capture Options. Stop ends it.")
        self.polar_start_btn.clicked.connect(self.start_polar_alignment)
        controls.addWidget(self.polar_start_btn)
        self.polar_end_btn = QPushButton("End Alignment")
        self.polar_end_btn.setToolTip("Abort the polar alignment run now.")
        self.polar_end_btn.setEnabled(False)
        self.polar_end_btn.clicked.connect(self.end_polar_alignment)
        controls.addWidget(self.polar_end_btn)
        self.polar_verify_btn = QPushButton("Verify")
        self.polar_verify_btn.setToolTip("Measure the polar axis afresh. Do not touch the adjusters while it runs.")
        self.polar_verify_btn.setEnabled(False)
        self.polar_verify_btn.clicked.connect(self.verify_polar_alignment)
        controls.addWidget(self.polar_verify_btn)
        controls.addWidget(QLabel("Rotate:"))
        self.polar_step_spin = QSpinBox()
        self.polar_step_spin.setRange(10, 30)
        self.polar_step_spin.setValue(30)
        self.polar_step_spin.setSuffix("°")
        self.polar_step_spin.setToolTip("How far the mount turns in RA between the four measuring positions. Smaller turns give noisier results.")
        controls.addWidget(self.polar_step_spin)
        self.polar_direction = QComboBox()
        self.polar_direction.addItem("East", "east")
        self.polar_direction.addItem("West", "west")
        self.polar_direction.setProperty("helpKey", "direction")
        self.polar_direction.setToolTip("Which way the RA axis turns. Pick the side with clear sky and room before a mount limit.")
        controls.addWidget(self.polar_direction)
        controls.addWidget(QLabel("Target accuracy:"))
        self.polar_target_spin = QSpinBox()
        self.polar_target_spin.setRange(int(MIN_TARGET_ARCSEC), int(MAX_TARGET_ARCSEC))
        self.polar_target_spin.setValue(int(DEFAULT_TARGET_ARCSEC))
        self.polar_target_spin.setSingleStep(15)
        self.polar_target_spin.setSuffix("″")
        self.polar_target_spin.setProperty("helpKey", "target accuracy")
        self.polar_target_spin.setToolTip("How close to the pole you want the polar axis. Takes effect at the next start.")
        self.polar_target_spin.valueChanged.connect(self._on_polar_target_changed)
        controls.addWidget(self.polar_target_spin)
        self.polar_refraction = QCheckBox("Refraction")
        self.polar_refraction.setChecked(True)
        self.polar_refraction.setToolTip(
            "Allow for the atmosphere raising stars, so the mount is aimed where it must point to see them. The "
            "target stays the geometric pole.")
        controls.addWidget(self.polar_refraction)
        self.polar_from_zenith = QCheckBox("Slew from Zenith")
        self.polar_from_zenith.setChecked(False)
        self.polar_from_zenith.setToolTip(
            "Checked: slew to the zenith, solve there to confirm the mount's position, then move to the measuring "
            "position. Unchecked: solve where the mount points now (syncing it if wrong), then turn in RA for the second and third positions.")
        controls.addWidget(self.polar_from_zenith)
        controls.addStretch(1)
        layout.addLayout(controls)

        self.polar_status = QLabel("Not started.")
        self.polar_status.setProperty("helpKey", "polar alignment status")
        self.polar_status.setWordWrap(True)
        layout.addWidget(self.polar_status)
        self.polar_total = QLabel("—")
        self.polar_total.setProperty("helpKey", "total error")
        font = self.polar_total.font()
        font.setPointSize(font.pointSize() + 8)
        font.setBold(True)
        self.polar_total.setFont(font)
        layout.addWidget(self.polar_total)
        self.polar_reading = QLabel("")
        self.polar_reading.setWordWrap(True)
        self.polar_reading.setProperty("helpKey", "reading")
        layout.addWidget(self.polar_reading)
        self.polar_verify_note = QLabel("")
        self.polar_verify_note.setWordWrap(True)
        self.polar_verify_note.setProperty("helpKey", "verify advice")
        self.polar_verify_note.setVisible(False)
        layout.addWidget(self.polar_verify_note)
        self.polar_warning = QLabel("")
        self.polar_warning.setWordWrap(True)
        self.polar_warning.setProperty("helpKey", "pointing warning")
        self.polar_warning.setStyleSheet("color: #e0c030;")
        self.polar_warning.setVisible(False)
        layout.addWidget(self.polar_warning)
        self.polar_azimuth = QLabel("")
        self.polar_altitude = QLabel("")
        self.polar_azimuth.setProperty("helpKey", "left / right")
        self.polar_altitude.setProperty("helpKey", "up / down")
        for label in (self.polar_azimuth, self.polar_altitude):
            big = label.font()
            big.setPointSize(big.pointSize() + 5)
            label.setFont(big)
            layout.addWidget(label)
        self.polar_target_hint = QLabel("")
        self.polar_target_hint.setWordWrap(True)
        self.polar_target_hint.setProperty("helpKey", "polar target")
        layout.addWidget(self.polar_target_hint)
        self.polar_target = PolarTargetPlot()
        self.polar_target.setProperty("helpKey", "polar target")
        self.polar_target.setToolTip(
            "The circle is where the mount's polar axis points now; the X is the celestial pole. Turn the altitude "
            "and azimuth adjusters to bring the X into the circle.")
        layout.addWidget(self.polar_target, 1)
        return tab

