# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Options section's per-section settings pages (Star Atlas/Planning, Imaging, Focus, Solve) and the catalog thumbnail pack download."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging

from ._common import _new_form_layout, _OBSTRUCTED_MESSAGE, QWidget
from ._threads import _ThumbnailPackThread

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowSettingsPagesMixin:
    def _build_star_atlas_settings_page(self: AppWindowState) -> QWidget:
        """Options > Star Atlas: upload a file of azimuth/altitude pairs describing the
        horizon obstructions at the current Observatory, or edit them point by point
        (SKY-040). They are kept in a table shown here, shaded on the Star Atlas by its
        "Horizon" checkbox, and (with Options > Planning) used to refuse slews into them."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (
            QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
            QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
        )
        from galileo.observatory import save_horizon_points
        from galileo.planning.visibility import parse_horizon_text

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(8)

        heading = QLabel("Star Atlas settings")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        subtitle = QLabel("Horizon obstructions")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)

        hint = QLabel(
            "Upload a text file with one “azimuth altitude” pair per line, or edit points directly "
            "in the table below (degrees; azimuth from north through east, 0–360; altitude 0–90). "
            "Each altitude is the height of the obstruction at that azimuth — the sky below it is "
            "blocked. The values are joined by straight lines, wrapping through north. Turn on "
            "“Horizon” on the Star Atlas to see them shaded.")
        hint.setObjectName("StatusHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        upload_btn = QPushButton("Upload horizon file…")
        upload_btn.setObjectName("AccentButton")
        clear_btn = QPushButton("Clear")
        clear_btn.setToolTip("Delete this Observatory's horizon obstruction table")
        add_point_btn = QPushButton("Add Point")
        add_point_btn.setToolTip("Add a new azimuth/altitude row to edit")
        remove_point_btn = QPushButton("Remove Selected")
        remove_point_btn.setToolTip("Remove the selected row(s)")
        buttons.addWidget(upload_btn)
        buttons.addWidget(clear_btn)
        buttons.addWidget(add_point_btn)
        buttons.addWidget(remove_point_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        status = QLabel("")
        status.setWordWrap(True)
        status.setObjectName("StatusHint")
        layout.addWidget(status)

        table = QTableWidget(0, 2)
        table.setHorizontalHeaderLabels(["Azimuth (°)", "Altitude (°)"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(table, 1)

        editing = False   # set while a table edit is being saved, so the rows are not rebuilt under the user

        def refresh(points: list) -> None:
            if editing:
                return
            table.blockSignals(True)
            table.setRowCount(len(points))
            for row, (az, alt) in enumerate(points):
                for col, value in enumerate((az, alt)):
                    item = QTableWidgetItem(f"{value:g}")
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    table.setItem(row, col, item)
            table.blockSignals(False)
            observatory = self._current_observatory
            if observatory is None:
                status.setText("Create an Observatory first — the horizon belongs to one.")
            elif points:
                status.setText(f"{len(points)} obstruction points for {observatory.name}.")
            else:
                status.setText(f"No horizon obstructions defined for {observatory.name}.")
            has_observatory = observatory is not None
            upload_btn.setEnabled(has_observatory)
            clear_btn.setEnabled(bool(points))
            add_point_btn.setEnabled(has_observatory)
            remove_point_btn.setEnabled(has_observatory and table.rowCount() > 0)

        def store(points: list) -> None:
            try:
                save_horizon_points(self._current_observatory, points)
            except Exception:
                logger.exception("Could not save the horizon obstructions")
                QMessageBox.warning(self._window, "Horizon", "Could not save the horizon — see the log.")
                return
            self._apply_horizon()

        def upload() -> None:
            path, _ = QFileDialog.getOpenFileName(
                self._window, "Upload horizon file", "", "Text files (*.txt *.csv *.hzn *.dat);;All files (*)")
            if not path:
                return
            try:
                with open(path, encoding="utf-8-sig") as f:
                    points = parse_horizon_text(f.read())
            except (OSError, UnicodeDecodeError) as exc:
                logger.exception("Could not read horizon file %s", path)
                QMessageBox.warning(self._window, "Horizon", f"Could not read {path}:\n{exc}")
                return
            except ValueError as exc:
                QMessageBox.warning(self._window, "Horizon", f"{path} is not a valid horizon file.\n\n{exc}")
                return
            store(points)
            self._window.statusBar().showMessage(f"Loaded {len(points)} horizon obstruction points.", 5000)

        def add_point() -> None:
            row = table.rowCount()
            table.blockSignals(True)   # nothing to save until a value is typed
            table.setRowCount(row + 1)
            for col in (0, 1):
                item = QTableWidgetItem("0")
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(row, col, item)
            table.blockSignals(False)
            remove_point_btn.setEnabled(True)
            table.editItem(table.item(row, 0))

        def remove_selected() -> None:
            for row in sorted({idx.row() for idx in table.selectedIndexes()}, reverse=True):
                table.removeRow(row)
            remove_point_btn.setEnabled(table.rowCount() > 0)
            save_edits()

        def save_edits(*_args) -> None:
            nonlocal editing
            if self._current_observatory is None:
                return
            points: list[tuple[float, float]] = []
            for row in range(table.rowCount()):
                az_item, alt_item = table.item(row, 0), table.item(row, 1)
                try:
                    az, alt = float(az_item.text() if az_item else ""), float(alt_item.text() if alt_item else "")
                except ValueError:
                    QMessageBox.warning(self._window, "Horizon",
                                         f"Row {row + 1}: azimuth and altitude must both be numbers.")
                    return
                if not (0.0 <= az <= 360.0) or not (0.0 <= alt <= 90.0):
                    QMessageBox.warning(self._window, "Horizon",
                                         f"Row {row + 1}: azimuth must be 0–360° and altitude 0–90° "
                                         f"(got {az:g}, {alt:g}).")
                    return
                points.append((az, alt))
            points.sort(key=lambda p: p[0])
            editing = True
            try:
                store(points)
            finally:
                editing = False
            status.setText(f"{len(points)} obstruction points for {self._current_observatory.name}.")
            clear_btn.setEnabled(bool(points))

        upload_btn.clicked.connect(upload)
        clear_btn.clicked.connect(lambda: store([]))
        add_point_btn.clicked.connect(add_point)
        remove_point_btn.clicked.connect(remove_selected)
        table.itemChanged.connect(save_edits)
        self._horizon_table_refresh = refresh
        refresh([])
        return page

    def _build_planning_settings_page(self: AppWindowState) -> QWidget:
        """Options > Planning: whether slews into the Star Atlas horizon
        obstructions are refused, and downloading the catalog image pack."""
        from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
        from galileo.planning.settings import load_planning_settings, save_planning_settings

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(8)

        heading = QLabel("Planning settings")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        settings = load_planning_settings()
        block = QCheckBox("Do not slew where obstructed (see Star Atlas)")
        block.setToolTip("Refuse any slew whose altitude/azimuth is below the horizon obstructions "
                         "defined under Options > Star Atlas.")
        block.setChecked(settings["block_obstructed_slews"])
        layout.addWidget(block)

        hint = QLabel(f"A refused slew reports “{_OBSTRUCTED_MESSAGE}”, whether it was asked for from "
                      "the Mount page, the Star Atlas, a sequence or plate solving. Needs a horizon "
                      "uploaded under Options > Star Atlas.")
        hint.setObjectName("StatusHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        def changed(checked: bool) -> None:
            settings["block_obstructed_slews"] = checked
            save_planning_settings(settings)
            self._apply_horizon()

        block.toggled.connect(changed)

        astro_heading = QLabel("Astrospheric")
        astro_heading.setObjectName("PageSubtitle")
        layout.addWidget(astro_heading)
        astro_row = QHBoxLayout()
        astro_row.addWidget(QLabel("API key"))
        astro_key = QLineEdit(settings["astrospheric_api_key"])
        astro_key.setEchoMode(QLineEdit.EchoMode.Password)
        astro_key.setPlaceholderText("Astrospheric API key")
        astro_key.setToolTip("Your Astrospheric Professional API key. Leave empty to turn the Astrospheric "
                             "line off in What's Up Tonight.")
        astro_row.addWidget(astro_key, 1)
        layout.addLayout(astro_row)
        astro_hint = QLabel("With a key, What's Up Tonight adds Astrospheric's hourly cloud, seeing, transparency, "
                            "temperature, dew point and wind forecast under the day/night bar (North America, Greenland, Iceland, Ireland "
                            "and the UK). Needs an Astrospheric Professional membership; each forecast "
                            "uses API credits.")
        astro_hint.setObjectName("StatusHint")
        astro_hint.setWordWrap(True)
        layout.addWidget(astro_hint)

        def save_key() -> None:
            value = astro_key.text().strip()
            if value == settings["astrospheric_api_key"]:
                return
            settings["astrospheric_api_key"] = value
            save_planning_settings(settings)
            self._window.statusBar().showMessage(
                "Astrospheric API key saved." if value else "Astrospheric API key cleared.", 5000)

        astro_key.editingFinished.connect(save_key)

        dss_heading = QLabel("DarkSkySites")
        dss_heading.setObjectName("PageSubtitle")
        layout.addWidget(dss_heading)
        dss_row = QHBoxLayout()
        dss_row.addWidget(QLabel("DarkSkySites API key"))
        dss_key = QLineEdit(settings["darkskysites_api_key"])
        dss_key.setEchoMode(QLineEdit.EchoMode.Password)
        dss_key.setPlaceholderText("DarkSkySites API key")
        dss_key.setToolTip("Your darkskysites.com API key (a free key is enough). Leave empty to turn the "
                           "Bortle / SQM line off in What's Up Tonight.")
        dss_row.addWidget(dss_key, 1)
        layout.addLayout(dss_row)
        dss_hint = QLabel("With a key, What's Up Tonight shows the selected Observatory's modelled Bortle class "
                          "and zenith sky brightness (SQM) from darkskysites.com. Create a free key in your "
                          "account on that site; one lookup is made per Observatory per day.")
        dss_hint.setObjectName("StatusHint")
        dss_hint.setWordWrap(True)
        layout.addWidget(dss_hint)

        def save_dss_key() -> None:
            value = dss_key.text().strip()
            if value == settings["darkskysites_api_key"]:
                return
            settings["darkskysites_api_key"] = value
            save_planning_settings(settings)
            self._window.statusBar().showMessage(
                "DarkSkySites API key saved." if value else "DarkSkySites API key cleared.", 5000)

        dss_key.editingFinished.connect(save_dss_key)

        images_heading = QLabel("Catalog images")
        images_heading.setObjectName("PageSubtitle")
        layout.addWidget(images_heading)
        images_row = QHBoxLayout()
        images_btn = QPushButton("Download Catalog Images")
        images_btn.setToolTip(
            "Downloads one ZIP of survey thumbnails for the whole catalog from galileo-imaging.com and "
            "unpacks it, so What's Up Tonight and Targets show pictures.")
        images_btn.clicked.connect(lambda: self._download_thumbnail_pack(page))
        images_row.addWidget(images_btn)
        images_row.addStretch(1)
        layout.addLayout(images_row)
        images_hint = QLabel(
            "What's Up Tonight shows thumbnails only if they are on this computer. This fetches them all in "
            "one download (a single ZIP from galileo-imaging.com) instead of one request per object. "
            "Images you already have are kept; run it again after an update to add new ones.")
        images_hint.setObjectName("StatusHint")
        images_hint.setWordWrap(True)
        layout.addWidget(images_hint)

        layout.addStretch(1)
        return page

    def _download_thumbnail_pack(self: AppWindowState, parent: QWidget) -> None:
        """Options > Planning's "Download Catalog Images" button (SKY-080): downloads the
        catalog thumbnail pack — one ZIP from galileo-imaging.com — and unpacks it into the
        thumbnail cache, via `_ThumbnailPackThread` behind a cancellable progress dialog (the
        same worker-thread/`QProgressDialog` pattern `galileo.ui.library.download_dialog` uses)."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox, QProgressDialog

        progress_dialog = QProgressDialog("Connecting to galileo-imaging.com…", "Cancel", 0, 0, parent)
        progress_dialog.setWindowTitle("Download Catalog Images")
        progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        progress_dialog.setMinimumDuration(0)
        progress_dialog.setValue(0)
        progress_dialog.show()

        worker = _ThumbnailPackThread(parent)
        self._thumbnail_pack_worker = worker  # keep a live reference so it isn't GC'd mid-run

        def on_progress(phase: str, done: int, total: int) -> None:
            progress_dialog.setMaximum(max(total, 0))
            progress_dialog.setValue(done)
            if phase == "Downloading":
                progress_dialog.setLabelText(
                    f"Downloading the image pack: {done / 1e6:.0f} of {total / 1e6:.0f} MB" if total
                    else f"Downloading the image pack: {done / 1e6:.0f} MB")
            else:
                progress_dialog.setLabelText(f"Unpacking images: {done:,} / {total:,}")

        def on_finished(added: int) -> None:
            progress_dialog.close()
            self._window.statusBar().showMessage(
                f"Catalog images: {added:,} new image(s) installed." if added
                else "Catalog images: nothing new to install.", 8000)
            self._thumbnail_pack_worker = None

        def on_failed(message: str) -> None:
            progress_dialog.close()
            QMessageBox.critical(parent, "Download Catalog Images Failed", message)
            self._thumbnail_pack_worker = None

        worker.progress.connect(on_progress, Qt.ConnectionType.QueuedConnection)
        worker.finished_ok.connect(on_finished, Qt.ConnectionType.QueuedConnection)
        worker.failed.connect(on_failed, Qt.ConnectionType.QueuedConnection)
        progress_dialog.canceled.connect(worker.stop)
        worker.start()

    def _build_imaging_settings_page(self: AppWindowState) -> QWidget:
        """Options > Imaging: the FITS sample format (BITPIX) saved frames are written in (IMG-170)
        and how much neighbouring mosaic panes overlap (FRAME-040)."""
        from PySide6.QtWidgets import (
            QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
        )
        from galileo.imaging_settings import (
            MOSAIC_OVERLAP_RANGE, MOSAIC_SETTLE_RANGE, default_local_save_folder, load_imaging_settings,
            save_imaging_settings,
        )
        from galileo.metadata import BITPIX_AUTO, BITPIX_CHOICES

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(8)

        heading = QLabel("Imaging settings")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        form = _new_form_layout()
        form.setSpacing(8)
        layout.addLayout(form)

        # Label -> stored value. "Auto" writes unsigned 16-bit where the data fits and 32-bit
        # float otherwise — the pre-existing, still the default, behaviour.
        labels = {
            BITPIX_AUTO: "Auto (recommended)",
            8: "8 (unsigned integer)",
            16: "16 (unsigned integer)",
            32: "32 (signed integer)",
            -32: "-32 (floating point)",
        }
        bitpix_combo = QComboBox()
        for value in BITPIX_CHOICES:
            bitpix_combo.addItem(labels[value], value)
        bitpix_combo.setToolTip(
            "The pixel format frames are saved in — Save Frame, Auto-Save to Library and Save Stack "
            "on the Imaging tab (IMG-170). Auto picks the smallest of these that fits each frame "
            "without losing data. A fixed value writes every frame in that one format instead, for "
            "downstream tools that expect one consistent format; values outside its range are clipped "
            "and a float is rounded to the nearest integer. Every value here is one other astronomy "
            "software actually reads — Galileo never writes a 64-bit FITS, which ASTAP and Tenmon "
            "both refuse as an unsupported sample format."
        )
        settings = load_imaging_settings()
        idx = bitpix_combo.findData(settings["bitpix"])
        bitpix_combo.setCurrentIndex(max(idx, 0))
        form.addRow("Desired BITPIX", bitpix_combo)

        overlap_spin = QDoubleSpinBox()
        overlap_spin.setRange(*MOSAIC_OVERLAP_RANGE)
        overlap_spin.setDecimals(1)
        overlap_spin.setSuffix(" %")
        overlap_spin.setValue(settings["mosaic_overlap_pct"])
        overlap_spin.setToolTip(
            "How much neighbouring panes of a mosaic overlap, as a percentage of a pane (FRAME-040). "
            "Used by the Framing Assistant opened from the Imaging tab and from a Session's Image block."
        )
        form.addRow("Mosaic pane overlap", overlap_spin)

        settle_spin = QDoubleSpinBox()
        settle_spin.setRange(*MOSAIC_SETTLE_RANGE)
        settle_spin.setDecimals(1)
        settle_spin.setSingleStep(1.0)
        settle_spin.setSuffix(" s")
        settle_spin.setValue(settings["mosaic_settle_s"])
        settle_spin.setToolTip(
            "How long to wait after the mount reports a mosaic re-slew finished, before the next exposure "
            "starts. A mount stops reporting that it is slewing while it is still settling, and a frame "
            "begun then is blurred. Increase it if the first frame of each pane is smeared."
        )
        form.addRow("Mosaic settle time", settle_spin)

        folder_edit = QLineEdit(settings["local_save_folder"])
        folder_edit.setPlaceholderText(str(default_local_save_folder()))
        folder_edit.setToolTip(
            "Where Save Local and Both (the Imaging screen's Save Mode) write frames (IMG-250). Leave "
            "empty for the default shown.")
        browse_btn = QPushButton("Browse…")
        folder_row = QWidget()
        folder_layout = QHBoxLayout(folder_row)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder_layout.addWidget(folder_edit, 1)
        folder_layout.addWidget(browse_btn)
        form.addRow("Local save folder", folder_row)

        hint = QLabel(
            "Applies to frames the Imaging tab saves. Frames captured for plate solving always use "
            "whichever of these formats best fits, regardless of this setting, since that is about "
            "what the solver can read rather than a preference."
        )
        hint.setObjectName("StatusHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

        def store(key: str, value) -> None:
            # Read fresh: the Imaging screen's Save Mode writes the same settings.
            settings.update(load_imaging_settings())
            settings[key] = value
            save_imaging_settings(settings)

        def folder_changed() -> None:
            store("local_save_folder", folder_edit.text().strip())

        def browse() -> None:
            start = folder_edit.text().strip() or str(default_local_save_folder())
            chosen = QFileDialog.getExistingDirectory(page, "Local save folder", start)
            if chosen:
                folder_edit.setText(chosen)
                folder_changed()

        def changed(index: int) -> None:
            store("bitpix", bitpix_combo.itemData(index))
            # Take effect on every Pier's already-built ImagingService, not only on
            # the next launch — this is a single app-wide setting, not per-Pier.
            for service in getattr(self, "_imaging_services", {}).values():
                service.bitpix = settings["bitpix"]

        def overlap_changed(value: float) -> None:
            from galileo.planning.framing import MosaicSettings
            settings["mosaic_overlap_pct"] = value
            MosaicSettings.instance().set_pane_overlap_pct(value)   # remembers it too

        def settle_changed(value: float) -> None:
            store("mosaic_settle_s", value)
            for service in getattr(self, "_imaging_services", {}).values():
                service.mosaic_settle_s = None      # re-read at the next mosaic capture

        bitpix_combo.currentIndexChanged.connect(changed)
        overlap_spin.valueChanged.connect(overlap_changed)
        settle_spin.valueChanged.connect(settle_changed)
        folder_edit.editingFinished.connect(folder_changed)
        browse_btn.clicked.connect(browse)
        return page

    def _build_focus_settings_page(self: AppWindowState) -> QWidget:
        """Options > Focus: the current Pier's saved autofocus defaults
        (step size, points, exposure, binning, backlash, settle time — FOC-070), which seed the
        Focus screen's own controls. Scoped per Pier, like the Equipment
        pages' saved device configuration."""
        from dataclasses import replace

        from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QLabel, QSpinBox, QVBoxLayout, QWidget
        from galileo.observatory import get_autofocus_params, save_autofocus_params

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(8)

        heading = QLabel("Focus settings")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        status = QLabel("")
        status.setWordWrap(True)
        status.setObjectName("StatusHint")
        layout.addWidget(status)

        form = QFormLayout()
        form.setSpacing(8)
        layout.addLayout(form)

        step_spin = QSpinBox()
        step_spin.setRange(1, 100000)
        step_spin.setSuffix(" steps")
        step_spin.setToolTip("Focuser steps between successive exposures during a sweep.")
        form.addRow("Step size", step_spin)

        points_spin = QSpinBox()
        points_spin.setRange(3, 41)
        points_spin.setToolTip("Number of exposures across the sweep, centred on the current position.")
        form.addRow("Number of points", points_spin)

        exposure_spin = QDoubleSpinBox()
        exposure_spin.setRange(0.01, 600.0)
        exposure_spin.setDecimals(2)
        exposure_spin.setSuffix(" s")
        exposure_spin.setToolTip("Exposure time of each frame measured during a sweep.")
        form.addRow("Exposure time", exposure_spin)

        binning_spin = QSpinBox()
        binning_spin.setRange(1, 4)
        binning_spin.setToolTip("Camera binning (both axes) of each sweep exposure; 1 is unbinned.")
        form.addRow("Binning", binning_spin)

        backlash_spin = QSpinBox()
        backlash_spin.setRange(0, 100000)
        backlash_spin.setSuffix(" steps")
        backlash_spin.setToolTip(
            "How far below its target the focuser goes before moving out to it, to take up backlash. "
            "0 uses twice the step size during autofocus and filter offsets.")
        form.addRow("Backlash compensation", backlash_spin)

        settle_time_spin = QDoubleSpinBox()
        settle_time_spin.setRange(0.0, 60.0)
        settle_time_spin.setDecimals(1)
        settle_time_spin.setSingleStep(0.5)
        settle_time_spin.setSuffix(" s")
        settle_time_spin.setToolTip("Pause after the focuser stops before the next exposure.")
        form.addRow("Settle time", settle_time_spin)

        hint = QLabel("Applies to the next autofocus run started from the Focus screen, whether "
                      "started there or by a session trigger. Saved per Pier.")
        hint.setObjectName("StatusHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

        fields = {
            "step_size": step_spin, "num_points": points_spin, "exposure_s": exposure_spin,
            "binning": binning_spin, "backlash_compensation": backlash_spin, "settle_s": settle_time_spin,
        }

        def refresh() -> None:
            pier = self._current_pier
            params = get_autofocus_params(pier)
            for name, widget in fields.items():
                widget.blockSignals(True)
                widget.setValue(getattr(params, name))
                widget.blockSignals(False)
                widget.setEnabled(pier is not None)
            status.setText(f"Editing defaults for Pier {pier.name!r}." if pier is not None
                           else "Select a Pier first — these settings are saved per Pier.")

        def store(name: str, value) -> None:
            """Save the one field that changed: the Focus screen edits the same record."""
            if self._current_pier is None:
                return
            save_autofocus_params(self._current_pier,
                                  replace(get_autofocus_params(self._current_pier), **{name: value}))
            focus_state = self._device_pages.get("focus")
            if focus_state is not None:
                focus_state["reload"]()
            self._window.statusBar().showMessage(f"Saved Focus settings for Pier {self._current_pier.name!r}.", 4000)

        for name, widget in fields.items():
            widget.setKeyboardTracking(False)
            widget.valueChanged.connect(lambda value, name=name: store(name, value))
        self._focus_settings_refresh = refresh
        refresh()
        return page

    def _build_solve_settings_page(self: AppWindowState) -> QWidget:
        """Options > Solve: the current Pier's saved solver defaults —
        an ASTAP executable-path override, field-of-view hint, search radius
        and downsample factor (PLT-060), plus the solver backend (ASTAP, or one a plugin adds:
        tetra3, astrometry.net, Skyshot). Scoped per Pier, like Options > Focus."""
        from dataclasses import replace

        from PySide6.QtWidgets import (
            QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
            QPushButton, QSpinBox, QVBoxLayout, QWidget,
        )
        from galileo.observatory import (
            get_solver_backend,
            get_solver_settings,
            save_solver_backend,
            save_solver_settings,
        )
        from galileo.platesolve import all_backends

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(8)

        heading = QLabel("Solve settings")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        status = QLabel("")
        status.setWordWrap(True)
        status.setObjectName("StatusHint")
        layout.addWidget(status)

        form = QFormLayout()
        form.setSpacing(8)
        layout.addLayout(form)

        backend_combo = QComboBox()

        def fill_backends() -> None:
            backend_combo.clear()
            for key, label in all_backends().items():
                backend_combo.addItem(label, key)

        fill_backends()
        backend_combo.setToolTip("Which solver the application uses by default: ASTAP, or one added by a "
                                 "plugin (tetra3, astrometry.net, Skyshot).")
        form.addRow("Solver", backend_combo)

        exe_row = QHBoxLayout()
        exe_edit = QLineEdit()
        exe_edit.setPlaceholderText("Auto-detected if left blank")
        exe_edit.setToolTip("Path to the ASTAP executable. Leave blank to auto-detect it on PATH "
                            "or in its usual install location.")
        browse_btn = QPushButton("Browse…")
        exe_row.addWidget(exe_edit, 1)
        exe_row.addWidget(browse_btn)
        form.addRow("ASTAP executable", exe_row)

        fov_spin = QDoubleSpinBox()
        fov_spin.setRange(0.0, 60.0)
        fov_spin.setDecimals(2)
        fov_spin.setSuffix(" °")
        fov_spin.setSpecialValueText("Auto (from optical train)")
        fov_spin.setToolTip("Field-of-view hint given to the solver. 0 derives it from the active "
                            "optical train's focal length and pixel size instead of a fixed value.")
        form.addRow("Field-of-view hint", fov_spin)

        radius_spin = QDoubleSpinBox()
        radius_spin.setRange(0.5, 180.0)
        radius_spin.setDecimals(1)
        radius_spin.setSuffix(" °")
        radius_spin.setToolTip("The solver searches only within this radius of the hinted position.")
        form.addRow("Search radius", radius_spin)

        downsample_spin = QSpinBox()
        downsample_spin.setRange(0, 8)
        downsample_spin.setSpecialValueText("Auto")
        downsample_spin.setToolTip("Downsample the frame by this factor before solving, for a faster "
                                   "but less precise solve. Auto lets the solver choose; 1 solves at full resolution.")
        form.addRow("Downsample", downsample_spin)

        astap_args_edit = QLineEdit()
        astap_args_edit.setPlaceholderText("e.g. -d /path/to/star/database -s 500")
        astap_args_edit.setToolTip("Extra command-line options sent to ASTAP, after the ones Galileo adds. "
                                   "An option repeated here replaces Galileo's own. -f and -o cannot be changed.")
        form.addRow("ASTAP options", astap_args_edit)

        def browse() -> None:
            path, _ = QFileDialog.getOpenFileName(self._window, "ASTAP executable")
            if path:
                exe_edit.setText(path)
                store_executable()

        browse_btn.clicked.connect(browse)

        hint = QLabel("Applies to solves started from the Solve screen. Saved per Pier.")
        hint.setObjectName("StatusHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addStretch(1)

        def refresh() -> None:
            pier = self._current_pier
            executable, params = get_solver_settings(pier)
            exe_edit.setText(executable)
            for name, spin in spins.items():
                spin.blockSignals(True)
                spin.setValue(getattr(params, name))
                spin.blockSignals(False)
            astap_args_edit.setText(params.extra_args)
            backend_combo.setCurrentIndex(max(backend_combo.findData(get_solver_backend(pier)), 0))
            status.setText(f"Editing defaults for Pier {pier.name!r}." if pier is not None
                           else "Select a Pier first — these settings are saved per Pier.")
            for widget in (backend_combo, exe_edit, browse_btn, fov_spin, radius_spin, downsample_spin,
                           astap_args_edit):
                widget.setEnabled(pier is not None)

        spins = {"fov_hint_deg": fov_spin, "search_radius_deg": radius_spin, "downsample": downsample_spin}

        def saved() -> None:
            solve_page = self._device_pages.get("solve")
            if solve_page is not None:
                solve_page["reload"]()
            self._window.statusBar().showMessage(f"Saved Solve settings for Pier {self._current_pier.name!r}.", 4000)

        # Each control saves only its own value: the Solve screen edits the same records.
        def store(**changes) -> None:
            if self._current_pier is None:
                return
            executable, params = get_solver_settings(self._current_pier)
            new_executable = changes.pop("executable", executable)
            new_params = replace(params, **changes)
            if (new_executable, new_params) != (executable, params):
                save_solver_settings(self._current_pier, new_executable, new_params)
                saved()

        def store_executable() -> None:
            store(executable=exe_edit.text().strip())

        def store_backend(_index: int) -> None:
            if self._current_pier is not None:
                save_solver_backend(self._current_pier, backend_combo.currentData())
                saved()

        exe_edit.editingFinished.connect(store_executable)
        astap_args_edit.editingFinished.connect(lambda: store(extra_args=astap_args_edit.text().strip()))
        for name, spin in spins.items():
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda value, name=name: store(**{name: value}))
        backend_combo.activated.connect(store_backend)   # user picks only, not the relisting below

        def refresh_choices() -> None:
            """Relist the solvers after a plugin change, leaving the other fields as they are."""
            chosen = backend_combo.currentData()
            saved = get_solver_backend(self._current_pier)
            fill_backends()
            # ASTAP is also what shows when the saved solver was missing, so prefer the saved one then.
            index = backend_combo.findData(saved if chosen == "astap" else chosen)
            if index < 0:
                index = backend_combo.findData(saved)
            backend_combo.setCurrentIndex(max(index, 0))

        self._solve_settings_refresh = refresh
        self._solve_choices_refresh = refresh_choices
        refresh()
        return page
