# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Solve screen (PLT-070): plate solving, with the frame being solved and its results on show.

Laid out after the reference solve screen (assets/samples/solve.png): the solver controls,
telescope and solution coordinates and capture options down the left; the frame being solved
above a table of solutions and a plot of their error on the right; a timestamped log along
the bottom. The log along the bottom is the application's live log tail, as on the Equipment
screens; the workflow's progress reaches it through the ordinary logger.

The page shows *every* solve, not only the ones started from its own buttons: it listens for
``SolveStartedEvent``/``SolveCompleteEvent`` on the event bus, which ``PlateSolver`` publishes
for each solve. Bus handlers run on whichever thread is solving, so they only gather data
there and hand it to the UI thread by signal — no widget is touched off it.

While the page is not on screen it does no work on the UI: no image is decoded or drawn, the
mount is not polled, the log tail is not refreshed, no widget changes. The results themselves are still recorded (they are a
few numbers), and the page catches up from them when it is shown again.
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import logging
import threading
import time

import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QWidget,
)

from galileo.bus import SolveCompleteEvent, SolveStartedEvent, get_bus
from galileo.current_object import get_current_objects
from galileo.library.core.location import ensure_local
from galileo.observatory import make_pier_solver
from galileo.platesolve import (
    PlateSolver,
    SolveAction,
    SolveSettings,
    SolveWorkflow,
    angular_offset_arcsec,
    j2000_to_mount_frame,
    mount_frame_to_j2000,
    nearest_object_name,
)
from galileo.polaralign import POLAR_SETTLE_S, PolarAlignProgress, PolarAlignSettings, PolarAlignWorkflow, format_angle, format_distance, setup_steps
from galileo.polaralign_settings import load_target_arcsec, save_target_arcsec
from galileo.ui.dark_label import show_dark_availability
from galileo.ui.solve_library_picker import LibraryFrameDialog
from galileo.ui.solve_widgets import (  # noqa: F401  (re-exported: these used to live in this module)
    SolveErrorPlot,
    SolveImageView,
    SolveRow,
    _nice_step,
)
from galileo.ui.solve_build import (  # noqa: F401  (re-exported: constants/helpers that used to live in this module)
    SolveBuildMixin,
    _heading_box,
    _value_label,
)
from galileo.ui.solve_results import (
    SolveResultsMixin,
    _ARCSEC_PER_RAD_UM_MM,
)

logger = logging.getLogger(__name__)

_MAX_PREVIEW_PX = 2400          # larger frames are shown subsampled; the solver always gets the full frame
_MOUNT_POLL_MS = 3000
_POLAR_GOOD_ARCSEC = 60.0        # polar error readout: green below this,
_POLAR_FAIR_ARCSEC = 300.0       # amber below this, red above


def load_preview(path: str, bayer_pattern: str | None = None, subtract_dark: bool = False,
                 notes: list | None = None) -> np.ndarray | None:
    """The frame at *path* as an auto-stretched 8-bit array ``(h, w)`` or ``(h, w, 3)``, sub-sampled
    if very large. A mono mosaic is debayered first (a half-resolution superpixel debayer, before
    sub-sampling, which would otherwise destroy the mosaic) using the frame's own ``BAYERPAT``
    header if it has one, else *bayer_pattern* (what the camera reports). With *subtract_dark* the
    Library's dark master for the frame's own TELESCOP/INSTRUME/EXPTIME/binning headers is subtracted
    first (preview only — the solver always gets the file as it is), and what happened is appended to
    *notes*. ``None`` if it can't be read (the frame may be gone or half written)."""
    try:
        from astropy.io import fits

        from galileo.debayer import BAYER_PATTERNS, superpixel
        from galileo.ui.imaging import _auto_stretch
        with fits.open(path) as hdul:
            data = np.asarray(hdul[0].data)
            header = hdul[0].header
            header_pattern = str(header.get("BAYERPAT", "")).strip().upper()
        if header.get("DARKMAST"):                   # taken off before solving: not twice
            if notes is not None:
                notes.append(f"Dark subtracted ({header['DARKMAST']}).")
        elif subtract_dark:
            from galileo.dark_master import dark_for_frame, subtract
            exposure = header.get("EXPTIME", header.get("EXPOSURE"))
            dark, note = dark_for_frame(header.get("TELESCOP"), header.get("INSTRUME"), exposure,
                                        header.get("XBINNING", 1), header.get("YBINNING", 1), data.shape)
            if notes is not None:
                notes.append(note)
            data = subtract(data, dark)
        if data.ndim == 3:                           # FITS stores colour plane-first
            data = np.moveaxis(data[:3], 0, -1) if data.shape[0] >= 3 else data[0]
        pattern = header_pattern if header_pattern in BAYER_PATTERNS else bayer_pattern
        if pattern and data.ndim == 2:
            data = superpixel(data, pattern)
        step = max(1, max(data.shape[:2]) // _MAX_PREVIEW_PX)
        return _auto_stretch(data[::step, ::step])
    except Exception:
        logger.debug("Could not load %s for the Solve screen", path, exc_info=True)
        return None


def frame_size(path: str) -> tuple[int, int]:
    """``(width, height)`` in pixels from the FITS header alone, ``(0, 0)`` if unreadable."""
    try:
        from astropy.io import fits
        header = fits.getheader(path)
        return int(header["NAXIS1"]), int(header["NAXIS2"])
    except Exception:
        return 0, 0


_UNSET = object()


class _WheelByName:
    """Lets the solve workflow select a filter by name on a device adapter that moves by slot."""

    def __init__(self, wheel, names: list[str]) -> None:
        self._wheel, self._names = wheel, names

    async def move_to_filter(self, name: str) -> None:
        await self._wheel.move_to(self._names.index(name))


class SolvePage(SolveResultsMixin, SolveBuildMixin, QWidget):
    """The Solve section."""

    # Emitted from worker threads, received on the UI thread.
    solve_started = Signal(object)
    solve_finished = Signal(object)
    preview_ready = Signal(object)
    mount_position = Signal(object, object)
    run_finished = Signal(object)
    polar_progress = Signal(object, object)       # pier key, PolarAlignProgress
    exposure_changed = Signal(object, object, object)   # pier key, duration_s (None = ended), label

    def __init__(self, window) -> None:
        super().__init__()
        self.setObjectName("SolvePage")
        self._window = window
        # The results log and live preview are deliberately shared/global — this
        # page "shows every solve... not only the ones started from its own
        # buttons" (see the module docstring), and that doesn't change with two
        # Piers able to run concurrently. What DOES need to be per-Pier is which
        # Pier "owns" a run in progress, so starting one on a different Pier
        # doesn't stomp this Pier's own workflow/buttons, and vice versa.
        self._rows: list[SolveRow] = []
        self._workflows: dict = {}               # pier key -> the SolveWorkflow running there, if any
        self._running: dict = {}
        self._run_target_active: dict = {}       # pier key -> a workflow of ours owns that Pier's current target
        self._in_focus = False                   # read by worker threads; set only from showEvent/hideEvent
        self._latest_path: str | None = None
        self._shown_path: str | None = None
        self._loading_path: str | None = None
        self._preview_note = ""                  # what dark subtraction did to the frame on show, if it is on
        self._mount_busy: dict = {}
        self._dark_choice: tuple | None = None   # (telescope, camera, exposure, binning) the dark label describes
        self._dark_overrides: dict = {}          # that setup -> the user's own tick/untick of Subtract dark
        self._exposures: dict = {}               # pier key -> (monotonic start, duration_s, label) while exposing
        self._displayed_pier = _UNSET            # which Pier the results above belong to
        self.make_solver = self._default_solver  # replaced by tests

        self._exposure_timer = QTimer(self)
        self._exposure_timer.setInterval(100)
        self._exposure_timer.timeout.connect(self._tick_exposure)

        self._build()
        self._set_running(False)
        self.refresh_view()
        self.refresh_target()
        self._select_saved_backend()
        self.refresh_filters()
        self.show_polar_stage()
        self.refresh_polar_target()

        self.solve_started.connect(self._on_solve_started)
        self.solve_finished.connect(self._on_solve_finished)
        self.preview_ready.connect(self._on_preview_ready)
        self.subtract_dark_check.toggled.connect(self._on_subtract_dark_toggled)
        self.subtract_dark_check.clicked.connect(self._on_subtract_dark_clicked)
        self.exposure_spin.valueChanged.connect(lambda _=None: self.refresh_dark_available())
        self.bin_combo.currentIndexChanged.connect(lambda _=None: self.refresh_dark_available())
        for radio in self._mode_backends:
            radio.toggled.connect(self._on_backend_toggled)
        self.mount_position.connect(self._on_mount_position)
        self.run_finished.connect(self._on_run_finished)
        self.polar_progress.connect(self._on_polar_progress)
        self._polar_last: PolarAlignProgress | None = None      # the latest with a reading, for its age
        self._polar_age_timer = QTimer(self)
        self._polar_age_timer.setInterval(1000)
        self._polar_age_timer.timeout.connect(self._tick_polar_reading)
        self.exposure_changed.connect(self._on_exposure_changed)

        self._mount_timer = QTimer(self)
        self._mount_timer.timeout.connect(self.poll_mount)

        self._auto_centre_timer = QTimer(self)      # runs whether or not the page is on screen
        self._auto_centre_timer.timeout.connect(self._auto_centre_tick)

        bus = get_bus()
        self._bus_handlers = ((SolveStartedEvent, self._on_bus_started), (SolveCompleteEvent, self._on_bus_complete))
        for event_type, handler in self._bus_handlers:
            bus.subscribe(event_type, handler)
        self.destroyed.connect(lambda _=None, handlers=self._bus_handlers: self._unsubscribe(handlers))

    # --- Layout -----------------------------------------------------------


    # --- Focus ------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._in_focus = True
        self.refresh_target()
        if not self._running.get(self._pier_key()):
            self.show_polar_stage()                  # the site or the Pier may have changed
            self.refresh_polar_target()
        self.refresh_filters()
        self.refresh_view()
        self.refresh_dark_available()
        self._show_latest_frame()
        self.poll_mount()
        self._mount_timer.start(_MOUNT_POLL_MS)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._in_focus = False
        self._mount_timer.stop()

    def _pier_key(self):
        from galileo.current_object import pier_key
        return pier_key(self._window._current_pier)

    def current_object(self):
        """The selected Pier's current object (IMG-140), or ``None``."""
        return get_current_objects().get(self._window._current_pier)

    def refresh_target(self) -> None:
        """Say what Slew to Target will aim at."""
        obj = self.current_object()
        self.target_label.setText(
            f"Target: {obj.name}" if obj is not None
            else "Target: where the mount points when a run begins (pick an object in the Star Atlas to choose one)")

    def reload(self) -> None:
        """A different Pier was selected: its mount is not the one on show, and the
        Capture/Load/Stop buttons must reflect whether THIS Pier has its own run
        in progress — a different Pier's in-flight solve is untouched either way."""
        key = self._pier_key()
        previous, self._displayed_pier = self._displayed_pier, key
        if previous is not _UNSET and key != previous:
            # The results table, solution panel, error plot and preview are one shared view, so
            # they'd still be showing the previous Pier's solves; start the new Pier clean.
            # (Options > Solve also calls reload() with the Pier unchanged — that keeps them.)
            self._clear_for_pier_switch()
            self.auto_centre_check.setChecked(False)       # it was centring the previous Pier's mount
        self.refresh_target()
        self.refresh_auto_centre_enabled()
        self.scope_ra.clear()
        self.scope_dec.clear()
        self._set_running(self._running.get(key, False), key)
        self._tick_exposure()
        self._select_saved_backend()
        self.refresh_filters()
        if self.isVisible():
            self.refresh_view()
            self.refresh_dark_available()
            self.poll_mount()

    def _clear_for_pier_switch(self) -> None:
        """Drop every recorded solve and the preview. A solve still running keeps its row so its
        result has somewhere to land."""
        self._rows = [r for r in self._rows if r.status == "solving"]
        self._latest_path = self._rows[-1].fits_path if self._rows else None
        self._shown_path = None
        self._loading_path = None
        self.image_view.clear_image()
        if self.isVisible():
            self.refresh_view()

    def refresh_solver_modes(self) -> None:
        """A plugin was installed, updated, removed, enabled or disabled: update Solver Mode without
        a restart (PLUG-190, PLUG-220)."""
        for radio in self._add_plugin_modes():
            radio.toggled.connect(self._on_backend_toggled)
        if not any(radio.isChecked() for radio in self._mode_backends):
            self._restoring_backend = True       # the chosen solver has just gone
            try:
                self.astap_radio.setChecked(True)
            finally:
                self._restoring_backend = False
        self._select_saved_backend()

    def _select_saved_backend(self) -> None:
        """Preselect the Solver Mode saved for the current Pier in Options > Solve."""
        from galileo.observatory import get_solver_backend
        try:
            backend = get_solver_backend(self._window._current_pier)
        except Exception:
            logger.exception("Could not read the saved solver backend")
            return
        self._restoring_backend = True       # showing the saved choice is not a new choice to save
        try:
            for radio, name in self._mode_backends.items():
                if name == backend:
                    radio.setChecked(True)
        finally:
            self._restoring_backend = False

    def _on_backend_toggled(self, checked: bool) -> None:
        """Remember the Solver Mode picked here as the Pier's saved backend, so it is still
        selected next time (and is what Options > Solve shows)."""
        pier = self._window._current_pier
        if not checked or pier is None or getattr(self, "_restoring_backend", False):
            return
        from galileo.observatory import save_solver_backend
        try:
            backend = self._selected_backend()
            save_solver_backend(pier, backend)
        except Exception:
            logger.exception("Could not save the chosen solver backend")

    def _selected_backend(self) -> str:
        return next((name for radio, name in self._mode_backends.items() if radio.isChecked()), "astap")

    def _filter_wheel(self):
        return (self._window._device_pages.get("filter_wheel") or {}).get("adapter")

    @staticmethod
    def _wheel_names(wheel) -> list[str]:
        """The wheel's filter names. The connected device adapter holds them as ``filter_names``;
        a controller offers ``get_filter_names()``."""
        if wheel is None:
            return []
        try:
            names = getattr(wheel, "filter_names", None)
            if not isinstance(names, (list, tuple)) and callable(getattr(wheel, "get_filter_names", None)):
                names = wheel.get_filter_names()
            return [str(n) for n in (names or [])]
        except Exception:
            logger.debug("Could not read the filter names", exc_info=True)
            return []

    def refresh_filters(self) -> None:
        """List the filter wheel's filters in the Filter box, keeping the choice if it is still there.
        The first entry reads "Current (<filter in the beam>)" when the wheel reports its position."""
        wheel = self._filter_wheel()
        names = self._wheel_names(wheel)
        position = getattr(wheel, "position", None)
        current = names[position] if isinstance(position, int) and 0 <= position < len(names) else ""
        keep_current = self.filter_combo.currentIndex() <= 0
        chosen = self.filter_combo.currentText()
        self.filter_combo.clear()
        self.filter_combo.addItem(f"Current ({current})" if current else "Current")
        self.filter_combo.addItems(names)
        index = 0 if keep_current else self.filter_combo.findText(chosen)
        self.filter_combo.setCurrentIndex(max(index, 0))

    def _wheel_for_workflow(self):
        """What the solve workflow moves the wheel with: it asks for ``move_to_filter(name)``, which
        the device adapter lacks (it moves by slot number), so adapt it."""
        wheel = self._filter_wheel()
        if wheel is None or callable(getattr(wheel, "move_to_filter", None)):
            return wheel
        return _WheelByName(wheel, self._wheel_names(wheel))

    # --- Dark master ------------------------------------------------------

    def refresh_dark_available(self) -> None:
        """Say whether the Library holds a dark master for the selected optics and camera at the Exp
        and Bin set here, and tick Subtract dark to match unless the user has chosen otherwise for
        that setup. Does nothing while the screen is not on show."""
        if self.isVisible():
            self._apply_dark_availability()

    def _apply_dark_availability(self) -> None:
        meta = self._frame_metadata()      # the names the solve frame will be saved with
        telescope, instrument = meta.get("telescope"), meta.get("instrument")
        exposure, binning = self.exposure_spin.value(), self.bin_combo.currentIndex() + 1
        available = show_dark_availability(self.dark_available_label, telescope, instrument, exposure,
                                           binning, binning)
        self._dark_choice = (telescope, instrument, exposure, binning)
        self.subtract_dark_check.setChecked(self._dark_overrides.get(self._dark_choice, available))

    def _on_subtract_dark_clicked(self, checked: bool) -> None:
        """The user's own tick or untick: keep it for this setup."""
        if self._dark_choice is not None:
            self._dark_overrides[self._dark_choice] = checked

    # --- Bus (worker threads) ---------------------------------------------

    def _emit(self, name: str, *args) -> None:
        try:
            getattr(self, name).emit(*args)
        except RuntimeError:
            self._unsubscribe(self._bus_handlers)     # the page was deleted (its window closed)

    @staticmethod
    def _unsubscribe(handlers) -> None:
        bus = get_bus()
        for event_type, handler in handlers:
            bus.unsubscribe(event_type, handler)

    def _on_bus_started(self, event) -> None:
        self._emit("solve_started", {"path": event.fits_path})
        if self._in_focus:
            self._load_preview_async(event.fits_path)

    def _on_bus_complete(self, event) -> None:
        result = event.result
        payload = {
            "path": event.fits_path, "result": result, "size": frame_size(event.fits_path), "name": "",
            "pier_key": getattr(event, "pier_key", None),
        }
        if result.success:
            payload["name"] = nearest_object_name(result.ra_deg, result.dec_deg)
        self._emit("solve_finished", payload)

    def _load_preview_async(self, path: str) -> None:
        if path == self._loading_path:
            return
        self._loading_path = path
        camera = self._camera()
        subtract_dark = self.subtract_dark_check.isChecked()

        def work() -> None:
            # A colour camera's frames are shown debayered; the frame's own BAYERPAT header (read
            # in load_preview) wins over what the connected camera reports.
            from galileo.debayer import camera_pattern
            notes: list = []
            array = load_preview(path, camera_pattern(camera), subtract_dark, notes)
            self._emit("preview_ready", {"path": path, "array": array, "note": " ".join(notes)})
        threading.Thread(target=work, name="solve-preview", daemon=True).start()

    # --- UI-thread slots --------------------------------------------------

    def _on_solve_started(self, payload) -> None:
        self._rows.append(SolveRow(payload["path"]))
        self._latest_path = payload["path"]
        if self.isVisible():
            self.refresh_view()

    def _on_solve_finished(self, payload) -> None:
        row = next((r for r in reversed(self._rows) if r.fits_path == payload["path"] and r.status == "solving"), None)
        if row is None:                                   # a solve whose start we missed
            row = SolveRow(payload["path"])
            self._rows.append(row)
            self._latest_path = payload["path"]
        result = payload["result"]
        row.width_px, row.height_px = payload["size"]
        if result.success:
            row.status = "solved"
            row.ra_deg, row.dec_deg = result.ra_deg, result.dec_deg
            row.rotation_deg, row.scale_arcsec_px = result.rotation_deg, result.scale_arcsec_px
            row.name = payload["name"]
            # Attributed by the *originating* Pier's own workflow, not whichever Pier
            # happens to be displayed — a backgrounded Pier's run still gets its
            # target/error-offset filled in correctly even while another Pier's own
            # run (or none) is what the Solve screen currently shows.
            origin = payload.get("pier_key")
            workflow = self._workflows.get(origin)
            if self._run_target_active.get(origin) and workflow is not None and workflow.target is not None:
                row.target = workflow.target
                row.d_ra_arcsec, row.d_dec_arcsec = angular_offset_arcsec(row.ra_deg, row.dec_deg, *row.target)
        else:
            row.status = "failed"
            row.reason = result.failure_reason
        if self.isVisible():
            self.refresh_view()

    def _on_preview_ready(self, payload) -> None:
        if payload["path"] == self._loading_path:
            self._loading_path = None
        if payload["array"] is not None and self.isVisible() and payload["path"] == self._latest_path:
            self.image_view.show_array(payload["array"])
            self.layout_choice.set_frame(payload["array"])
            self._shown_path = payload["path"]
            self._preview_note = payload.get("note", "")
            self._update_frame_label()

    def _on_subtract_dark_toggled(self, _on: bool) -> None:
        """Redraw the frame on show with or without the dark master."""
        if not self.subtract_dark_check.isChecked():
            self._preview_note = ""
            self._update_frame_label()
        if self._latest_path and self.isVisible():
            self._loading_path = None
            self._load_preview_async(self._latest_path)

    def _on_mount_position(self, key, payload) -> None:
        """*payload* is the mount's position, or empty if there is no mount or it couldn't be read.
        *key* is the Pier that was current when the read started — a read for a Pier that
        isn't the one displayed any more is dropped rather than overwriting these fields."""
        self._mount_busy[key] = False
        if key != self._pier_key() or not self.isVisible():
            return
        if not payload:
            self.scope_ra.clear()
            self.scope_dec.clear()
            return
        from galileo.ui.app_window import _format_dms, _format_hms
        ra, dec = j2000_to_mount_frame(*mount_frame_to_j2000(payload["ra_deg"], payload["dec_deg"], payload["system"]), None)
        self.scope_ra.setText(_format_hms(ra / 15.0))
        self.scope_dec.setText(_format_dms(dec))

    def _on_run_finished(self, key) -> None:
        self._set_running(False, key)
        self._run_target_active[key] = False
        self.refresh_filters()      # a solve through another filter moved the wheel: show where it is now
        workflow = self._workflows.get(key)
        slewed_to = getattr(workflow, "slewed_to", None)
        if slewed_to is not None and key == self._pier_key():
            # Load & Slew: the mount now points at the loaded image's field, so it becomes the
            # Pier's current object — later solves and captures aim at it, not the previous one.
            ra, dec, name = slewed_to
            from galileo.ui.app_window import _format_dms, _format_hms
            self._window._set_current_object({
                "name": name or f"RA {_format_hms(ra / 15.0)} Dec {_format_dms(dec)}",
                "ra_deg": ra, "dec_deg": dec, "kind": "Solved image"})
            if workflow is not None:
                workflow.slewed_to = None

    # --- Rendering (only while visible) -----------------------------------


    # --- Optics -----------------------------------------------------------

    def _optics(self) -> tuple[float | None, float | None, float | None]:
        """``(focal length mm, aperture mm, camera pixel size µm)`` for the selected tube and camera;
        ``None`` for whatever isn't set."""
        tube = self._window.active_optical_tube()
        pixel_um = None
        pier = self._window._current_pier
        if pier is not None:
            from galileo.observatory import get_device_config
            try:
                cfg = get_device_config(pier, "camera", slot=self._window._active_camera_slot)
                pixel_um = cfg.pixel_size_um if cfg is not None else None
            except Exception:
                logger.exception("Could not load the camera's pixel size")
        return (getattr(tube, "focal_length_mm", None) or None, getattr(tube, "aperture_mm", None) or None,
                pixel_um or None)

    def _frame_metadata(self) -> dict:
        """What the solver should be told about the frames this page captures: the pixel size and
        focal length it can derive the image scale from, and the Bayer pattern of a one-shot-colour
        sensor. Anything not configured is left out rather than guessed at."""
        focal, aperture, pixel_um = self._optics()
        meta: dict = {"focal_length_mm": focal, "aperture_mm": aperture,
                      "pixel_size_x_um": pixel_um, "pixel_size_y_um": pixel_um,
                      "frame_type": "Light", "software": "Galileo"}
        tube = self._window.active_optical_tube()
        if tube is not None:
            meta["telescope"] = tube.name
        pier = self._window._current_pier
        if pier is not None:
            from galileo.observatory import get_device_config
            try:
                cfg = get_device_config(pier, "camera", slot=self._window._active_camera_slot)
            except Exception:
                logger.exception("Could not load the camera's configuration for the solve frame")
                cfg = None
            if cfg is not None:
                meta["instrument"] = cfg.device_name or cfg.sensor_name
                # The Bayer pattern is saved for every camera and defaults to RGGB, so it says
                # nothing about whether this sensor is actually colour. Claiming a mosaic a mono
                # camera does not have would only mislead the solver, so it is left out.
        return {key: value for key, value in meta.items() if value not in (None, "")}

    def _scale_hint(self) -> float | None:
        focal, _aperture, pixel_um = self._optics()
        return _ARCSEC_PER_RAD_UM_MM * pixel_um / focal if focal and pixel_um else None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        choice = getattr(self, "layout_choice", None)
        if choice is not None:
            choice.fit_width()

    # --- Devices ----------------------------------------------------------

    def _camera(self):
        from galileo.ui.app_window import _camera_backend_key_for_slot
        return self._window._camera_backends.get(_camera_backend_key_for_slot(self._window._active_camera_slot))

    def _mount(self):
        return (self._window._device_pages.get("mount") or {}).get("adapter")

    def poll_mount(self) -> None:
        """Read the mount's position on a worker thread (a blocking device call must never run on the UI thread)."""
        self.refresh_auto_centre_enabled()
        key = self._pier_key()
        mount = self._mount()
        if mount is None:
            self._on_mount_position(key, {})
            return
        if self._mount_busy.get(key) or self._running.get(key):      # a running workflow reads the mount itself
            return
        self._mount_busy[key] = True

        def work() -> None:
            payload = None
            try:
                status = asyncio.run(mount.get_status()) or {}
                if status.get("right_ascension") is not None and status.get("declination") is not None:
                    payload = {"ra_deg": status["right_ascension"] * 15.0, "dec_deg": status["declination"],
                               "system": status.get("equatorial_system")}
            except Exception:
                logger.debug("Could not read the mount position for the Solve screen", exc_info=True)
            self._emit("mount_position", key, payload or {})

        threading.Thread(target=work, name="solve-mount", daemon=True).start()

    # --- Running ----------------------------------------------------------

    def _default_solver(self) -> PlateSolver | None:
        backend = self._selected_backend()
        solver = make_pier_solver(self._window._current_pier, pier_key=self._pier_key(), backend=backend)
        if not solver.is_available():
            title = "ASTAP not found" if backend == "astap" else "Solver not ready"
            QMessageBox.information(self._window._window, title, solver.missing_message())
            return None
        return solver

    def _on_exposure_changed(self, key, duration, label) -> None:
        if duration is None:
            self._exposures.pop(key, None)
        else:
            self._exposures[key] = (time.monotonic(), float(duration), str(label))
        self._tick_exposure()

    def _tick_exposure(self) -> None:
        """Show the displayed Pier's exposure under the buttons: a bar filling over the exposure time, then
        'downloading' once the time is up and the frame is still on its way."""
        exposure = self._exposures.get(self._pier_key())
        self.exposure_box.setVisible(exposure is not None)
        if exposure is None:
            self._exposure_timer.stop()
            return
        started, duration, label = exposure
        elapsed = time.monotonic() - started
        self.exposure_bar.setRange(0, 1000)
        self.exposure_bar.setValue(int(min(elapsed / duration, 1.0) * 1000) if duration > 0 else 1000)
        if elapsed < duration:
            self.exposure_label.setText(f"{label}… {elapsed:.1f} / {duration:g} s")
        else:
            self.exposure_label.setText(f"{label}: downloading…")
        if not self._exposure_timer.isActive():
            self._exposure_timer.start()

    def _set_running(self, running: bool, key=None) -> None:
        key = key if key is not None else self._pier_key()
        self._running[key] = running
        if key != self._pier_key():
            return
        self.capture_btn.setEnabled(not running)
        self.load_btn.setEnabled(not running)
        self.polar_start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.polar_end_btn.setEnabled(running)
        if not running:
            self.polar_verify_btn.setEnabled(False)
            self.polar_verify_note.setVisible(False)
        self.busy.setVisible(running)
        if not running:
            self._exposures.pop(key, None)
            self._tick_exposure()

    def _selected_action(self) -> SolveAction:
        return next(action for action, radio in self.action_radios.items() if radio.isChecked())

    def _post(self, message: str) -> None:
        """The workflow's log callback — called on its thread. The log pane shows the application's
        log, so this is all it takes for a line to appear there."""
        logger.info("%s", message)

    def _begin(self, run, use_current_object: bool = False, make_workflow=None) -> None:
        # Re-entrancy is enforced by capture_and_solve()/load_from_*() (the
        # only production entry points), not here — matching the original
        # single-Pier code, where _begin() itself never checked _running either.
        key = self._pier_key()
        solver = self.make_solver()
        if solver is None:
            return
        workflow = self._workflows[key] = (make_workflow or SolveWorkflow)(
            solver, camera=self._camera(), mount=self._mount(), log=self._post,
            frame_metadata=self._frame_metadata(), filter_wheel=self._wheel_for_workflow())
        self._apply_dark_availability()      # the box may not have been refreshed if the screen is hidden
        workflow.library_dark = self.subtract_dark_check.isChecked()
        workflow.on_exposure = lambda duration, label, key=key: self._emit("exposure_changed", key, duration, label)
        obj = self.current_object() if use_current_object else None   # Load & Slew has its own idea of where to go
        if obj is not None:
            workflow.set_target(obj.ra_deg, obj.dec_deg, obj.name)
        self._run_target_active[key] = make_workflow is None      # a polar-alignment run has no target to measure against
        self._set_running(True, key)

        def work() -> None:
            # Not asyncio.run(): on exit that waits for every worker thread the run started (a solver
            # or camera call that cannot be interrupted), so after Stop the screen stayed "running" and
            # Start did nothing until they finished. The screen is released as soon as the run ends.
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(run(workflow))
            except Exception:
                logger.exception("Plate-solve run failed")
            finally:
                self._emit("run_finished", key)
                try:
                    pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                    for task in pending:
                        task.cancel()
                    if pending:
                        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                except Exception:
                    logger.debug("Could not clean up the solve run's loop", exc_info=True)
                loop.close()          # does not wait for abandoned worker threads
        threading.Thread(target=work, name="solve-run", daemon=True).start()

    def capture_and_solve(self) -> None:
        if self._running.get(self._pier_key()):
            return
        if self._camera() is None:
            QMessageBox.information(self._window._window, "No camera connected",
                                    self._window.camera_not_connected_message())
            return
        self._begin(lambda workflow: workflow.capture_and_solve(self._solve_settings(self._selected_action())),
                    use_current_object=True)

    def _solve_settings(self, action: SolveAction) -> SolveSettings:
        return SolveSettings(
            exposure_s=self.exposure_spin.value(), action=action,
            accuracy_arcsec=float(self.accuracy_spin.value()), settle_s=self.settle_spin.value() / 1000.0,
            scale_hint_arcsec_px=self._scale_hint(), binning=self.bin_combo.currentIndex() + 1,
            gain=self.gain_spin.value(),
            filter_name="" if self.filter_combo.currentIndex() <= 0 else self.filter_combo.currentText(),
        )

    # --- Auto-Centre ------------------------------------------------------

    def _on_auto_centre_toggled(self, on: bool) -> None:
        if on:
            self._auto_centre_timer.start(self.auto_centre_cadence.value() * 60000)
            self._auto_centre_tick()
        else:
            self._auto_centre_timer.stop()

    def _guiding_active(self, key) -> bool:
        """Is PHD2 guiding on this Pier? (``False`` when the Guider screen has not been opened.)"""
        try:
            service_for = (self._window._device_pages.get("guider") or {}).get("service_for")
            service = service_for(key) if service_for is not None else None
            return bool(service is not None and service.is_guiding)
        except Exception:
            logger.debug("Could not read the guiding state", exc_info=True)
            return False

    def _imaging_busy(self, key) -> str | None:
        """Why the camera is spoken for on this Pier — a session is running, or the Imaging screen is
        capturing — else ``None``."""
        try:
            from galileo.ui.session_runner import get_session_controller
            if key in get_session_controller(self._window).progress_snapshot():
                return "a session is running on this Pier"
        except Exception:
            logger.debug("Could not read the session state", exc_info=True)
        threads = getattr(self._window, "_imaging_capture_threads", None) or {}
        if threads.get(key) is not None:
            return "the Imaging screen is capturing on this Pier"
        return None

    def refresh_auto_centre_enabled(self) -> None:
        """Disable the Auto-Centre option while guiding runs on the displayed Pier (and untick it)."""
        guiding = self._guiding_active(self._pier_key())
        if guiding and self.auto_centre_check.isChecked():
            self.auto_centre_check.setChecked(False)
        self.auto_centre_check.setEnabled(not guiding)
        self.auto_centre_cadence.setEnabled(not guiding)

    def _on_auto_centre_cadence_changed(self, minutes: int) -> None:
        if self._auto_centre_timer.isActive():
            self._auto_centre_timer.start(minutes * 60000)

    def _auto_centre_tick(self) -> None:
        """Start a capture-and-solve that slews back to the current object, unless one is already
        running or the equipment isn't there. Nothing here may raise a dialog: it fires unattended."""
        key = self._pier_key()
        if self._guiding_active(key):
            # Slewing and exposing under a running guider would wreck both; it is switched off, not just
            # skipped, so it does not start again by itself the moment guiding stops.
            logger.info("Auto-Centre: guiding is running on this Pier; switching Auto-Centre off")
            self.auto_centre_check.setChecked(False)
            return
        busy = self._imaging_busy(key)
        if busy:
            logger.info("Auto-Centre: %s; skipping this pass", busy)
            return
        if self._running.get(key):
            logger.info("Auto-Centre: previous run still in progress; skipping this one")
            return
        if self._camera() is None or self._mount() is None:
            logger.warning("Auto-Centre skipped: it needs a connected camera and mount")
            return
        if self.current_object() is None:
            logger.warning("Auto-Centre skipped: no current object to centre on (pick one in the Star Atlas)")
            return
        logger.info("Auto-Centre: solving and centring on %s", self.current_object().name)
        self._begin(lambda workflow: workflow.capture_and_solve(self._solve_settings(SolveAction.SLEW_TO_TARGET)),
                    use_current_object=True)
        if not self._running.get(key):                    # no usable solver (the user has been told why)
            self.auto_centre_check.setChecked(False)

    def load_from_library(self) -> None:
        """Load & Slew on a frame chosen from the Library (one held on the Master is fetched first)."""
        if self._running.get(self._pier_key()):
            return
        dialog = LibraryFrameDialog(self._window._window, self._window._theme)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        frame = dialog.selected()
        if frame is None:
            return

        async def fetch():
            return await ensure_local(frame["id"])

        self._begin(lambda workflow: workflow.solve_fetched(fetch, slew=True))

    def load_from_disk(self) -> None:
        if self._running.get(self._pier_key()):
            return
        path, _ = QFileDialog.getOpenFileName(self._window._window, "Load & Slew", "", "FITS files (*.fits *.fit *.fts)")
        if not path:
            return
        self._begin(lambda workflow: workflow.solve_file(path, slew=True))

    def _site(self) -> tuple[float, float] | None:
        """``(latitude, longitude)`` of the Pier's Observatory, or ``None`` if it has none set. (Read from the record, not
        the mount: a device call here would block the UI thread.)"""
        try:
            observatory = self._window._current_pier.observatory
            if observatory.latitude is not None and observatory.longitude is not None:
                return float(observatory.latitude), float(observatory.longitude)
        except Exception:
            logger.debug("Could not read the Observatory's location", exc_info=True)
        return None

    def start_polar_alignment(self) -> None:
        key = self._pier_key()
        if self._running.get(key):
            return
        if self._camera() is None:
            QMessageBox.information(self._window._window, "No camera connected",
                                    self._window.camera_not_connected_message())
            return
        if self._mount() is None:
            QMessageBox.information(self._window._window, "No mount connected",
                                    "Polar alignment turns the mount to take its measurements, so it needs a connected mount.")
            return
        site = self._site()
        if site is None:
            QMessageBox.information(
                self._window._window, "Site location unknown",
                "Polar alignment needs the site's latitude and longitude. Set them on the Observatory.")
            return
        settings = PolarAlignSettings(
            exposure_s=self.exposure_spin.value(),
            settle_s=max(self.settle_spin.value() / 1000.0, POLAR_SETTLE_S),      # trailed stars do not solve
            scale_hint_arcsec_px=self._scale_hint(),
            step_deg=float(self.polar_step_spin.value()), direction=self.polar_direction.currentData(),
            refraction=self.polar_refraction.isChecked(),
            slew_from_zenith=self.polar_from_zenith.isChecked(),
            target_arcsec=float(self.polar_target_spin.value()))

        def make(solver, **kwargs):
            return PolarAlignWorkflow(solver, latitude=site[0], longitude=site[1],
                                      on_progress=lambda progress: self._emit("polar_progress", key, progress), **kwargs)

        self.polar_status.setText("Starting…")
        self.polar_total.setText("—")
        self.polar_total.setStyleSheet("")
        self._polar_last = None
        self.polar_reading.clear()
        self.polar_warning.clear()
        self.polar_warning.setVisible(False)
        self.polar_altitude.clear()
        self.polar_azimuth.clear()
        self.polar_target_hint.clear()
        self.polar_target.set_offset(None)
        self.polar_target.set_ring(settings.target_arcsec / 60.0)
        self.show_polar_stage("measuring")
        self._begin(lambda workflow: workflow.align(settings), make_workflow=make)

    def refresh_polar_target(self) -> None:
        """Show the target accuracy saved for the Pier on screen."""
        value = load_target_arcsec(self._pier_key())
        self.polar_target_spin.blockSignals(True)
        self.polar_target_spin.setValue(round(value))
        self.polar_target_spin.blockSignals(False)
        self.polar_target.set_ring(value / 60.0)

    def _on_polar_target_changed(self, value: int) -> None:
        save_target_arcsec(self._pier_key(), value)
        if not self._running.get(self._pier_key()):
            self.polar_target.set_ring(value / 60.0)

    def show_polar_stage(self, phase: str | None = None) -> None:
        """Which of the three steps the run is on, with the set-up checklist while it has not started."""
        current = {None: 0, "measuring": 1, "adjusting": 2}[phase]
        names = ("1. Set up", "2. Measure", "3. Adjust")
        self.polar_stage.setText("   ›   ".join(f"<b>{n}</b>" if i == current else n for i, n in enumerate(names)))
        self.polar_setup.setVisible(phase is None)
        if phase is None:
            site = self._site()
            steps = setup_steps(None if site is None else site[0])
            self.polar_setup.setText("\n".join(f"• {s}" for s in steps) + "\nThen press Start Polar Alignment.")

    def _on_polar_progress(self, key, progress: PolarAlignProgress) -> None:
        if key != self._pier_key():
            return
        self.show_polar_stage(progress.phase)
        if progress.phase == "measuring" and progress.step:
            self.polar_status.setText(f"Measuring ({progress.step} of {progress.steps}): {progress.message}")
        else:
            self.polar_status.setText(progress.message)
        self.polar_warning.setText("\n".join(progress.warnings))
        self.polar_warning.setVisible(bool(progress.warnings))
        self.polar_verify_btn.setEnabled(progress.can_verify)
        self.polar_verify_note.setText(f"Verify recommended: {progress.verify_reason}")
        self.polar_verify_note.setVisible(bool(progress.verify_reason))
        if progress.reading:
            self._polar_last = progress
            self._polar_age_timer.start()
            self._tick_polar_reading()
        error = progress.error
        if error is None:
            return
        quality, color = (("Good", "#31c24a") if error.total_arcsec < _POLAR_GOOD_ARCSEC
                          else ("Fair", "#e0c030") if error.total_arcsec < _POLAR_FAIR_ARCSEC else ("Poor", "#d63a3a"))
        spread = "" if error.uncertainty_arcsec is None else f" ± {format_distance(error.uncertainty_arcsec)}"
        self.polar_total.setText(f"{format_angle(error.total_arcsec)}{spread}  {quality}")
        self.polar_total.setStyleSheet(f"color: {color};")
        for label, guide in zip((self.polar_azimuth, self.polar_altitude), error.guides(), strict=True):
            label.setText(guide.text())
            label.setStyleSheet(f"color: {'#31c24a' if guide.done else '#e0c030'};")
        self.polar_target.set_offset(progress.target_offset)
        if error.aligned and not progress.stale:
            self.polar_status.setText("✓ Polar alignment complete. Tighten the mount, then press Verify to check it "
                                      "held, or End Alignment.")
        self.polar_target_hint.setText(
            "Turn the altitude and azimuth adjusters to bring the X (the pole) into the circle (where the axis points)."
            if progress.target_offset is not None else
            "This solver gives no field geometry, so the X and circle can't be drawn; follow the adjustments above.")

    def _tick_polar_reading(self) -> None:
        """Which reading the figures are, how old it is, and whether the latest attempt failed to replace it."""
        last = self._polar_last
        if last is None or last.measured_at is None:
            self._polar_age_timer.stop()
            return
        age = max(0, round((dt.datetime.now(dt.UTC) - last.measured_at).total_seconds()))
        text = f"Reading {last.reading}, taken {age} s ago."
        if last.stale:
            text = f"OUT OF DATE. {text} {last.problem}"
        elif not self._running.get(self._pier_key()):
            text = f"Reading {last.reading}. Alignment is not running, so this will not update."
            self._polar_age_timer.stop()
        self.polar_reading.setText(text)

    def stop(self) -> None:
        # Stops whichever Pier is currently displayed's own run — a different
        # Pier's in-flight solve is untouched.
        self.auto_centre_check.setChecked(False)          # Stop also ends the repeating solves
        workflow = self._workflows.get(self._pier_key())
        if workflow is not None:
            workflow.stop()

    def stop_for_safety(self) -> None:
        """End auto-centring, solves and polar alignment on every Pier (protective stop)."""
        self.auto_centre_check.setChecked(False)
        for workflow in list(self._workflows.values()):
            workflow.stop()

    def verify_polar_alignment(self) -> None:
        """The Verify button: measure the axis afresh within the run."""
        workflow = self._workflows.get(self._pier_key())
        if workflow is not None and workflow.request_verify():
            self.polar_verify_btn.setEnabled(False)
            self.polar_verify_note.setVisible(False)
            self.polar_status.setText("Verifying after this frame. Do not touch the adjusters.")

    def end_polar_alignment(self) -> None:
        """The Polar Alignment tab's End Alignment button: aborts the run, same as Stop."""
        self.polar_status.setText("Ending alignment…")
        self.stop()

    # --- Results ----------------------------------------------------------

    def clear_results(self) -> None:
        self._rows = [r for r in self._rows if r.status == "solving"]
        self.refresh_view()

    def remove_selected(self) -> None:
        drop = {index.row() for index in self.table.selectionModel().selectedRows()}
        self._rows = [r for i, r in enumerate(self._rows) if i not in drop or r.status == "solving"]
        self.refresh_view()

    def save_results(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self._window._window, "Save results", "solve-results.csv", "CSV files (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ra_deg_j2000", "dec_deg_j2000", "name", "solved", "d_ra_arcsec", "d_dec_arcsec",
                                 "rotation_deg", "scale_arcsec_px", "failure_reason", "fits_path"])
                for r in self._rows:
                    writer.writerow([r.ra_deg, r.dec_deg, r.name, r.status == "solved", r.d_ra_arcsec, r.d_dec_arcsec,
                                     r.rotation_deg, r.scale_arcsec_px, r.reason, r.fits_path])
        except OSError:
            logger.exception("Could not save the solve results to %s", path)
            self._window._window.statusBar().showMessage("Could not save the results — see log.", 6000)
            return
        self._window._window.statusBar().showMessage(f"Saved {len(self._rows)} results to {path}.", 4000)
