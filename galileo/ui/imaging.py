# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Imaging tab service — preview, statistics, manual capture (IMG-010 … IMG-100)."""

from __future__ import annotations

import asyncio
import datetime
import inspect
import logging
import math
import threading
import time
from pathlib import Path

from galileo import capture_log
from galileo.core.compute import run_cpu, run_cpu_sync
from galileo.dark_master import dark_for_frame, flat_for_frame, subtract
from galileo.current_object import safe_file_stem
from galileo.debayer import BAYER_PATTERNS, DEFAULT_PATTERN, debayer, superpixel
from galileo.frame_display import display_queue
from galileo.histogram_stretch import (
    DEFAULT_STRETCH_LEVEL,
    Source,
    StretchParams,
    autostretch,
    prepare,
    render,
)
from galileo.livestack import LIVE_STACK_MIN_FRAMES, LIVE_STACK_QUEUE_LIMIT, LiveStacker, MosaicStacker
from galileo.processing import get_processing_service

logger = logging.getLogger(__name__)

DEFAULT_GAIN = 110      # what the Imaging page's Gain field starts at (IMG-150)
UNKNOWN_OBJECT = "Unknown"   # what the Imaging page's Object field shows when nothing is selected
DEFAULT_OFFSET = 0      # what the Imaging page's Offset field starts at (IMG-150)

PORTRAIT = "portrait"
LANDSCAPE = "landscape"

NUDGE_DIRECTIONS = ("N", "S", "E", "W")


def frame_orientation(data) -> str:
    """``"portrait"`` if *data* is taller than it is wide, else ``"landscape"``
    (a square frame, or no frame yet, counts as landscape)."""
    if data is None or getattr(data, "ndim", 0) < 2:
        return LANDSCAPE
    height, width = data.shape[0], data.shape[1]
    return PORTRAIT if height > width else LANDSCAPE


def format_ra_hms(ra_deg: float) -> str:
    """Right ascension in degrees as ``HH MM SS.s`` (the ``OBJCTRA`` card's format)."""
    seconds = round((ra_deg % 360.0) / 15.0 * 3600.0, 1)
    seconds %= 24 * 3600
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{int(hours):02d} {int(minutes):02d} {secs:04.1f}"


def format_dec_dms(dec_deg: float) -> str:
    """Declination in degrees as ``+DD MM SS`` (the ``OBJCTDEC`` card's format)."""
    sign = "-" if dec_deg < 0 else "+"
    total = round(abs(dec_deg) * 3600.0)
    degrees, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{sign}{int(degrees):02d} {int(minutes):02d} {int(secs):02d}"


def nudge_command(direction: str, rate: float, reversed_axes: tuple = (False, False)) -> tuple[int, float]:
    """The ``(axis, signed rate)`` for ``mount.move_axis`` that moves the mount *direction* at *rate* deg/s.
    ``N``/``S`` drive the secondary (Dec) axis and ``E``/``W`` the primary (RA) axis; *reversed_axes* is
    the Mount page's (primary, secondary) "reversed" pair. Used by the hold-to-move N/S/E/W pads, which
    send this on press and a zero rate on the same axis on release."""
    direction = direction.upper()
    if direction not in NUDGE_DIRECTIONS:
        raise ValueError(f"Unknown nudge direction {direction!r}")
    axis = 1 if direction in ("N", "S") else 0
    sign = 1.0 if direction in ("N", "E") else -1.0
    if reversed_axes[axis]:
        sign = -sign
    return axis, sign * abs(rate)


def exact_object_match(objects, name: str):
    """The catalog object whose name or designation is *name*, ignoring case and spaces ("m31" is
    "M 31", but not "M 310"), or ``None``."""
    wanted = "".join(name.split()).lower()
    if not wanted:
        return None
    for obj in objects:
        if any("".join(str(n).split()).lower() == wanted for n in (obj.primary_name, *obj.designations)):
            return obj
    return None

#: A colour frame whose longer side is over this many pixels is previewed at half resolution until the
#: view is zoomed in (IMG-110). Smaller frames debayer quickly enough to be done in full.
HALF_PREVIEW_OVER_PIXELS = 2000


class ImagingService:
    """Domain-layer service for the imaging tab; no PySide6 dependency."""

    def __init__(self, camera=None, output_dir: Path | str = ".") -> None:
        self._camera = camera
        self._output_dir = Path(output_dir)
        self.pier_key = None   # set on a session's service so its frames reach the Imaging screen
        self.current_frame = None
        self.current_preview = None
        # Statistics and histogram of ``_analysed_frame``, worked out off the UI thread as each frame
        # arrives (NFR-PERF-020) so the page only has to read them.
        self.frame_stats: dict | None = None
        self.frame_histogram: dict | None = None
        self._analysed_frame = None
        self.last_saved_array = None
        self.last_saved_path: Path | None = None
        self.zoom_factor: float = 1.0
        self.pan_offset: tuple[int, int] = (0, 0)
        self.capture_status: str = "idle"
        self._panel_layout: dict = {}
        self._capture_status: str = "idle"
        # Debayering (IMG-110) only changes the preview; current_frame stays the camera's raw mosaic.
        # The camera says whether it is a colour one (``bayer_pattern`` is its mosaic layout, or
        # None for mono), and a colour camera's preview is always debayered.
        self.bayer_pattern: str | None = None
        self.camera_max_adu: float | None = None      # the camera's largest pixel value, when it says
        # The View > Debayer checkbox: None = automatic (follow ``bayer_pattern``); True/False = the
        # user's override. When forced on for a camera that reports no pattern, ``fallback_bayer_pattern``
        # (the pattern saved on the camera's Equipment page) is used.
        self.debayer_override: bool | None = None
        self.fallback_bayer_pattern: str | None = None
        self.debayer_note: str = ""                # what the last preview did, for the UI to show
        # Set while the view is zoomed in far enough to need every pixel (see HALF_PREVIEW_OVER_PIXELS).
        self.full_resolution: bool = False
        self._shown_frame = None                   # the frame current_preview was drawn from
        self._display_seq = 0                      # newest frame asked to be displayed
        self._displayed_seq = 0                    # newest one that has been
        self._display_lock = threading.Lock()
        # The View > Calibrate checkbox: when ticked and the Library holds a dark master for this
        # camera and optics (same exposure and binning), the preview shows the frame with it subtracted.
        # Preview-only, like debayering: current_frame, statistics, histogram and saved files stay raw.
        # The master is looked up on the calling thread (see resolve_dark_master) because previews
        # render on worker threads and the database is not touched from them.
        self.subtract_dark: bool = False
        self.dark_note: str = ""                   # whether a dark was used, or why not, for the UI to show
        self._dark_data = None                     # the dark master being subtracted, if any
        self._stack_result = None                  # the live stack as last shown
        self._subtracted_stack = None              # the stack/mosaic frame that already has darks taken off
        self._stack_dark = False                   # Calibrate as it was when the running series began
        self._stack_dark_name = ""                 # the master the stack's frames had taken off
        self._stack_flat_name = ""                 # ...and the flat they were divided by
        self._stack_tail = None                    # the task stacking the latest frame taken up
        self._stack_waiting = 0                    # frames taken up and not yet stacked
        # Auto-stretch strength (IMG-190), set by the slider above the histogram. Preview-only —
        # never affects current_frame, frame_stats, frame_histogram or a saved file.
        self.stretch_level: int = DEFAULT_STRETCH_LEVEL
        self.stretch_linked = False                             # autostretch colour channels together
        self.stretch_manual: list[StretchParams] | None = None  # set by hand in place of the autostretch
        self._stretch_cache: tuple | None = None                # (inputs, prepared source, note)
        self._preview_generation: int = 0          # bumped by each display-setting change; stale renders are dropped
        # The Pier's current object (IMG-140): names saved frames and is written to their OBJECT keyword.
        self.object_name: str = ""
        # Page layout (IMG-120): follows the frame's shape unless the user picks one.
        self.manual_orientation: str | None = None
        # Capture settings and header context (IMG-150). Gain/offset 0 means "leave the camera
        # as configured".
        self.gain: int = 0
        self.offset: int = 0
        self.binning: int = 1                  # X binning; only passed to the camera when above 1, as the Solve screen does
        self.binning_y: int = 1                # Y binning (IMG-150); the Imaging page sets it independently of X
        self.frame_context: dict = {}          # what the page knows about the rig: telescope, site, ...
        self.last_shot: dict = {}              # when and how the frame in ``current_frame`` was taken
        # Series capture and Library auto-save (IMG-150).
        self.auto_save_to_library: bool = True
        self.library_registrar = None          # anything with register_capture(path) -> id | None
        self.scratch_dir: Path | None = None
        self.series_total: int = 0
        self.series_done: int = 0
        self.stop_requested: bool = False
        # Automatic refocus (IMG-230), set by the Imaging page's Refocus dialog: the monitor decides when,
        # ``refocus_runner(reason)`` runs the autofocus and returns whether it succeeded, and
        # ``temperature_reader()`` gives the chosen source's temperature in °C (or None).
        self.refocus_monitor = None
        self.refocus_runner = None
        self.temperature_reader = None
        self.last_hfr: float | None = None     # HFR of the latest frame, measured only while HFR monitoring is on
        self.library_ids: list = []          # catalog ids of the frames added by the last series
        self.library_note: str = ""            # why a frame did not (fully) reach the Library, for the UI
        self.status_text: str = ""             # status line for frames handed in by present_frame (CAL-110)
        # Live stacking (IMG-160): each frame is registered onto the first and added to a running
        # mean, so the displayed image builds up instead of each exposure replacing the last.
        self.live_stack_enabled: bool = False
        self.stacker: LiveStacker = get_processing_service().live_stacker()
        # A mosaic capture's stack (IMG-180): each pane's own running stack composited onto one
        # canvas at its grid position, fresh per mosaic capture — None until the first one runs.
        self.mosaic_stacker: MosaicStacker | None = None
        self.stack_started = None              # when the stack's first sub began, for its DATE-OBS
        # The latest single exposure of a series, kept when a live stack replaces ``current_frame`` with the stack,
        # so a remote viewer can show the sub and the stack separately; and when the exposure under way began.
        self.last_sub_frame = None
        self.exposure_started_at: float | None = None      # time.time() while exposing, else None
        self.exposure_seconds: float = 0.0
        # The FITS sample format saved frames are written in (IMG-170, Options > Imaging).
        # "auto" (the default) is the pre-existing behaviour; loaded fresh per instance so a
        # changed setting takes effect on the next screen build rather than needing a restart.
        from galileo.imaging_settings import load_imaging_settings
        self.bitpix: int | str = load_imaging_settings()["bitpix"]
        # Where the frame being captured is to be saved (IMG-250), re-read from the settings at each capture.
        self.upload_mode = "download"
        self.local_folder: Path | None = None
        self._driver_file: Path | None = None      # what the camera itself saved for that frame
        # Framing Assistant (IMG-180): a mosaic defined and run directly from this tab.
        self.active_mosaic = None
        self.mosaic_settle_s: float | None = None   # None: use Options > Imaging at capture time
        self._mount = None      # set by the page (Equipment > Mount's adapter) before a mosaic capture

        # Annotation overlay (IMG-200 … IMG-220): labels catalogued stars/DSOs on the preview from
        # a plate solve of ``current_frame``. Never touches current_frame/current_preview, frame_stats
        # or the Library paths (_auto_save_to_library, save_stack_to_library) — those always take the
        # raw frame/stack directly, regardless of annotate_enabled (IMG-220).
        self.annotate_enabled: bool = False
        self.last_solve = None                  # the platesolve.SolveResult behind annotated_preview
        self.annotated_preview = None            # RGB uint8 overlay, or None if none/stale
        self._annotated_frame = None             # identity of current_frame annotated_preview was built for
        self.annotate_note: str = ""             # status text for the Imaging page's Annotate hint
        self.photometry_enabled: bool = False    # also label variable and comparison stars (IMG-270)
        self._solved_frame = None                # the frame last_solve is of, so a second button doesn't re-solve

    # --- Annotation (IMG-200 … IMG-220) ------------------------------------

    async def solve_current_frame(self, solver):
        """Plate-solve ``current_frame`` with *solver*, updating ``last_solve`` — the plumbing
        shared between Annotate (IMG-200, via :meth:`annotate_current_frame`) and the Framing
        Assistant's Determine Rotation control (FRAME-100), which reads back
        ``last_solve.rotation_deg`` when neither a rotator nor an earlier solve already gives it
        the frame's position angle. Caller is responsible for checking ``current_frame`` is set
        first — this assumes it is."""
        import tempfile
        from pathlib import Path

        from galileo.platesolve import _write_frame
        path = Path(tempfile.gettempdir()) / "galileo_solve_current.fits"
        frame = self._dark_subtracted(self.current_frame, self.subtract_dark)
        await asyncio.to_thread(_write_frame, frame, path, self.frame_metadata())
        self.last_solve = await solver.solve(path)
        return self.last_solve

    async def annotate_current_frame(self, solver) -> None:
        """Plate-solve ``current_frame`` with *solver* and build the labelled overlay from the
        solution and Galileo's bundled star/DSO catalogs (`galileo.annotate`). Solving happens
        here — not reused from the Solve screen — so Annotate works on whatever is on screen
        without a separate solve step first. Sets ``annotated_preview``/``last_solve``/
        ``annotate_note``; ``current_frame`` and ``current_preview`` are never touched."""
        from galileo import annotate
        await asyncio.to_thread(self.wait_for_display)
        frame, preview = self.current_frame, self.current_preview
        if frame is not None and preview is not None and self._shown_frame is frame \
                and preview.shape[:2] != frame.shape[:2]:
            # The solution is in full-frame pixels, so the labels go on a full-resolution picture.
            preview, _note = await asyncio.to_thread(self._render_preview, frame, True)
        if frame is None or preview is None:
            self.annotate_note = "Capture or load a frame first."
            return
        if self._solved_frame is not frame:
            await self.solve_current_frame(solver)
            self._solved_frame = frame if getattr(self.last_solve, "success", False) else None
        height, width = preview.shape[0], preview.shape[1]
        objects, notes = [], []
        if self.annotate_enabled or not self.photometry_enabled:
            objects += annotate.find_annotations(self.last_solve, width, height)
            if not objects:
                notes.append(annotate._no_objects_note(self.last_solve))
        if self.photometry_enabled:
            stars, note = await annotate.photometry_annotations(
                self.last_solve, width, height, frame=frame, metadata=await self._measuring_metadata(),
                max_adu=self.camera_max_adu)
            objects = annotate.without_covered(objects, stars) + stars
            if note:
                notes.append(note)
        overlay = annotate.render_annotations(preview, objects) if objects else None
        if objects:
            notes.insert(0, f"{len(objects)} object{'' if len(objects) == 1 else 's'} labelled.")
        self.annotated_preview, self._annotated_frame = overlay, frame
        self.annotate_note = " ".join(dict.fromkeys(notes))

    @property
    def overlay_wanted(self) -> bool:
        return self.annotate_enabled or self.photometry_enabled

    def set_overlays(self, *, annotate: bool, photometry: bool) -> None:
        """Choose which labels the preview shows. A change makes the overlay stale; the solution is kept."""
        if (annotate, photometry) != (self.annotate_enabled, self.photometry_enabled):
            self.annotate_enabled, self.photometry_enabled = annotate, photometry
            self.annotated_preview = self._annotated_frame = None

    def set_annotate_enabled(self, enabled: bool) -> None:
        """Turn the Annotate overlay on or off. Turning it on does not itself solve or render —
        the page starts that (off the UI thread, since solving is an external process) via
        :meth:`annotate_current_frame` when there is no current overlay to show yet."""
        self.annotate_enabled = enabled

    @property
    def display_preview(self):
        """What the Imaging page should show: the annotated overlay when Annotate is on and
        still valid for ``current_frame``, else the plain auto-stretch preview."""
        if self.overlay_wanted and self._annotated_frame is self.current_frame and self.annotated_preview is not None:
            return self.annotated_preview
        return self.current_preview

    @property
    def save_preview(self):
        """The annotated overlay Save Frame/Save Stack should write instead of raw FITS, or
        ``None`` when Annotate is off or stale for ``current_frame`` (IMG-210) — never read by
        the Library paths, which always save the raw frame/stack regardless (IMG-220)."""
        if self.overlay_wanted and self._annotated_frame is self.current_frame:
            return self.annotated_preview
        return None

    @property
    def save_file_filter(self) -> str:
        """The Save Frame/Save Stack file dialog's filter: PNG while an annotated overlay is
        what will actually be written (IMG-210), else the ordinary FITS filter."""
        return "PNG files (*.png)" if self.save_preview is not None else "FITS files (*.fits *.fit)"

    # --- Framing Assistant (IMG-180, FRAME-070) ---------------------------

    def open_framing_assistant(self, profile=None):
        """Open a Framing Assistant against this tab's own optical train
        (FRAME-070's Imaging-tab entry point) — *profile* is the active Pier's
        optical-train data, when known, else reference defaults are used."""
        from galileo.planning.framing import open_from_imaging_tab
        return open_from_imaging_tab(self, profile=profile)

    def run_mosaic_from_framing(self, assistant) -> None:
        """Adopt *assistant*'s defined mosaic as this tab's active capture
        target (IMG-180, traces to FRAME-090) — a mosaic attaches as one unit,
        per FRAME-050."""
        self.active_mosaic = assistant.mosaic

    # --- Naming (IMG-140) ------------------------------------------------

    @property
    def file_stem(self) -> str:
        """What saved frames are called: the current object's name, else ``frame``."""
        return safe_file_stem(self.object_name) or "frame"

    def suggested_filename(self) -> str:
        """A name for the frame being saved, e.g. ``M_31_20260921T213045.fits`` — ``.png`` while
        Annotate will save the labelled overlay instead of the raw frame (IMG-210)."""
        ext = "png" if self.save_preview is not None else "fits"
        return f"{self.file_stem}_{datetime.datetime.now().astimezone():%Y%m%dT%H%M%S}.{ext}"

    # --- FITS header (IMG-150) --------------------------------------------

    def frame_metadata(self) -> dict:
        """Every header value known for the frame in ``current_frame``, keyed as
        ``galileo.metadata.FitsMetadataWriter`` expects: the rig (``frame_context``, filled in by the
        page), the shot (exposure, times, gain, filter, frame type) and the sensor temperature.
        Includes each card the Library builds file and folder names from — ``IMAGETYP``, ``OBJECT``,
        ``TELESCOP``, ``INSTRUME``, ``FILTER``, ``DATE-OBS``, ``EXPTIME``, ``XBINNING``, ``YBINNING``
        and ``CCD-TEMP`` — wherever they can be known."""
        meta = {key: value for key, value in self.frame_context.items() if value not in (None, "")}
        meta["software"] = "Galileo"
        # The Library's own placeholder, so a frame is never filed under a blank telescope or camera.
        meta.setdefault("telescope", "Unknown")
        meta.setdefault("instrument", "Unknown")
        shot = self.last_shot
        if shot:
            frame_type = shot["frame_type"]
            meta.update(frame_type=frame_type, exposure_s=shot["duration"],
                        date_obs_utc=_fits_time(shot["started"]), date_end_utc=_fits_time(shot["ended"]))
            if shot.get("gain") is not None:
                meta["gain"] = shot["gain"]
            if shot.get("offset") is not None:
                meta["offset"] = shot["offset"]
            meta.setdefault("binning_x", self.binning)
            meta.setdefault("binning_y", self.binning_y)
            # Only light frames are of the object; the Library files calibration frames under their type.
            if frame_type.lower().startswith("light"):
                if self.object_name:
                    meta["object"] = self.object_name
            else:
                meta.pop("object", None)
            # Light and flat frames are filed by filter; the Library's own name for "none" is OSC.
            if not frame_type.lower().startswith(("dark", "bias")):
                meta["filter"] = shot["filter"] or "OSC"
        elif self.object_name:
            meta["object"] = self.object_name
        temperature = self._sensor_temperature()
        if temperature is not None:
            meta["ccd_temp_c"] = temperature
        return meta

    def _sensor_temperature(self) -> float | None:
        """The camera's sensor temperature in °C, or ``None`` if it can't say."""
        getter = getattr(self._camera, "get_temperature", None)
        if getter is None:
            return None
        try:
            value = getter()
        except Exception:
            return None
        return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None

    # --- Series capture and Library auto-save (IMG-150) ------------------

    def request_stop(self) -> None:
        """Ask a running series to end after the frame in progress (the caller aborts that exposure)."""
        self.stop_requested = True
        capture_log.note(self, "STOP requested")

    async def capture_series(
        self,
        count: int,
        duration: float,
        filter_name: str = "",
        frame_type: str = "Light",
        on_frame_start=None,
        on_frame_done=None,
    ) -> list:
        """:meth:`_capture_series`, recorded in the capture log (LOG-080)."""
        with capture_log.capture_run(self, "series", max(1, int(count)), duration, filter_name, frame_type):
            return await self._capture_series(count, duration, filter_name, frame_type, on_frame_start, on_frame_done)

    async def _capture_series(
        self,
        count: int,
        duration: float,
        filter_name: str = "",
        frame_type: str = "Light",
        on_frame_start=None,
        on_frame_done=None,
    ) -> list:
        """Take *count* frames one after another with the settings given (and ``gain``), showing each
        as it arrives and — when ``auto_save_to_library`` is on — adding each to the Library before the
        next exposure starts. Returns the catalog ids of the frames added. *on_frame_start* and
        *on_frame_done* are called with ``(index, count)`` from the thread running this coroutine.
        A stop (``request_stop``) ends the series.

        With live stacking on and more than two frames asked for (IMG-160), each frame is instead
        registered onto the first and added to a running mean, which becomes the displayed frame —
        so the preview, statistics and histogram follow the stack as it builds. Each individual sub
        still goes to the Library; the stack is saved separately with Save Stack."""
        count = max(1, int(count))
        self.stop_requested = False
        self.series_total, self.series_done = count, 0
        self.library_ids, self.library_note = [], ""
        self.last_sub_frame = None
        # Only a run of more than two frames stacks; below that there is nothing to build up.
        stacking = self.live_stack_enabled and count >= LIVE_STACK_MIN_FRAMES
        if stacking:
            self._stack_dark, self._stack_dark_name, self._stack_flat_name = self.subtract_dark, "", ""
            self.stacker.reset()
            self.stack_started = None
            self._stack_result, self._stack_tail, self._stack_waiting = None, None, 0
        from galileo.notices import SUCCESS, clear_series_progress, post_notice, set_series_progress
        try:
            for index in range(1, count + 1):
                if self.stop_requested:
                    break
                set_series_progress(index, count)
                if on_frame_start is not None:
                    on_frame_start(index, count)
                capture_log.frame(self, "exposing", index)
                try:
                    await self.capture_and_preview(duration, filter_name, frame_type, gain=self.gain or None,
                                                   offset=self.offset or None, analyse=False)
                except Exception as exc:
                    if self.stop_requested:
                        capture_log.frame(self, f"ended by Stop ({exc})", index)
                        break
                    raise
                self.series_done = index
                capture_log.frame(self, "received", index)
                self.last_sub_frame = self.current_frame
                # The sub is what goes to the Library; the stack is kept separately and saved on request.
                self._save_captured_frame(index)
                # When stacking, it's the stack that gets shown and measured, not each sub.
                if stacking:
                    await self._queue_stack_frame()
                else:
                    await self._queue_new_frame()
                    self._announce_frame()
                if on_frame_done is not None:
                    on_frame_done(index, count)
                if frame_type == "Light":
                    await self._refocus_if_due(self.last_sub_frame)
        finally:
            if stacking:
                await self._finish_stacking()
            clear_series_progress()
        if count > 1 and not self.stop_requested and self.series_done == count:
            label = f"{duration:g} s {frame_type}" + (f", {filter_name}" if filter_name else "")
            post_notice("exposure.series_complete", "Exposures complete", f"{count} of {count} done: {label}", SUCCESS,
                        pier=self._notice_pier())
        return list(self.library_ids)

    async def _refocus_if_due(self, frame) -> None:
        """Between exposures (IMG-230): measure the frame's HFR when that trigger is on, read the chosen
        temperature, and run the autofocus if the monitor says one is due. A failure here is logged and
        never ends the series."""
        monitor, runner = self.refocus_monitor, self.refocus_runner
        if monitor is None or runner is None or not monitor.settings.active or self.stop_requested or frame is None:
            return
        from galileo.notices import WARNING, post_notice
        try:
            hfr, stars = None, 0
            if monitor.settings.hfr_enabled:
                from galileo.core.compute import run_cpu
                from galileo.star_measure import measure_stars
                # every frame, off the UI thread (SEP holds the GIL)
                measured = await run_cpu(measure_stars, frame, **self.measure_options())
                hfr, stars = measured.hfr, measured.stars_used
                self.last_hfr = hfr
            temperature = self._read_refocus_temperature(monitor)
            reason = monitor.check(hfr, stars, temperature)
            if reason is None:
                return
            logger.info("Refocusing: %s.", reason)
            post_notice("imaging.refocus", "Refocusing", reason, pier=self._notice_pier())
            ok = await runner(reason)
            monitor.reset(self._read_refocus_temperature(monitor))
            if not ok:
                post_notice("imaging.refocus_failed", "Refocus failed",
                            "Autofocus did not find a focus position; capture continues at the old one.", WARNING,
                            pier=self._notice_pier())
        except Exception:
            logger.exception("Automatic refocus check failed")
            monitor.reset(None)

    def _notice_pier(self) -> str:
        """The Pier this service's notices belong to (NOTE-080): the session's, else the camera's."""
        if self.pier_key is not None:
            return str(self.pier_key)
        value = getattr(self._camera, "notice_pier", "")
        return value if isinstance(value, str) else ""

    def _read_refocus_temperature(self, monitor) -> float | None:
        if not monitor.settings.temp_enabled or self.temperature_reader is None:
            return None
        try:
            value = self.temperature_reader()
        except Exception:
            logger.debug("Could not read the refocus temperature source", exc_info=True)
            return None
        return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None

    async def present_frame(self, data, duration: float, filter_name: str, frame_type: str, started,
                            *, save: bool = True, status: str = "") -> None:
        """Take a frame exposed by someone else (a flats run, CAL-110) as if captured here: when
        *save* is set (and ``auto_save_to_library``) file it in the Library with the full header, then
        show it and announce it to the Imaging screen. *status* starts that screen's status line."""
        actual = await self._read_gain_offset()
        self.last_shot = {"started": started, "ended": datetime.datetime.now(datetime.UTC),
                          "duration": float(duration), "frame_type": frame_type, "filter": filter_name,
                          "gain": actual["gain"], "offset": actual["offset"]}
        self.current_frame = self.last_saved_array = data
        self.library_note = ""
        if save and self.auto_save_to_library:
            self.series_done += 1
            self._auto_save_to_library(self.series_done)
            added = len(self.library_ids)
            status += f" — {added} added to the Library" if added else " — none added to the Library"
            if self.library_note:
                status += f". {self.library_note}"
        self.status_text = status
        await self._queue_new_frame()
        self._announce_frame()

    def _announce_frame(self) -> None:
        """Tell the Imaging screen a frame is ready, when this service was made for a session (it has
        a ``pier_key``; the screen's own services show their frames through the capture thread)."""
        if self.pier_key is None:
            return
        from galileo.bus import FrameCapturedEvent, get_bus
        try:
            get_bus().publish(FrameCapturedEvent("imaging", pier=self.pier_key, service=self))
        except Exception:
            logger.exception("Could not announce the captured frame")

    # --- Mosaic capture (IMG-180, FRAME-090) ------------------------------

    async def capture_mosaic(
        self,
        exposures_per_pane: int,
        duration: float,
        filter_name: str = "",
        frame_type: str = "Light",
        on_slew_start=None,
        on_frame_start=None,
        on_frame_done=None,
        settle_s: float | None = None,
        solver=None,
    ) -> list:
        """:meth:`_capture_mosaic`, recorded in the capture log (LOG-080)."""
        panes = len(self.active_mosaic.panels) if self.active_mosaic is not None else 0
        with capture_log.capture_run(self, "mosaic", panes * max(1, int(exposures_per_pane)), duration, filter_name,
                                     frame_type):
            return await self._capture_mosaic(exposures_per_pane, duration, filter_name, frame_type, on_slew_start,
                                              on_frame_start, on_frame_done, settle_s, solver)

    async def _capture_mosaic(
        self,
        exposures_per_pane: int,
        duration: float,
        filter_name: str = "",
        frame_type: str = "Light",
        on_slew_start=None,
        on_frame_start=None,
        on_frame_done=None,
        settle_s: float | None = None,
        solver=None,
    ) -> list:
        """Capture ``active_mosaic`` (set by :meth:`run_mosaic_from_framing`): one exposure per
        pane per pass, in the pane-major order ``galileo.planning.framing.mosaic_capture_order``
        returns, re-slewing the mount to each pane's centre before its exposure — the re-slew
        *is* the dither between passes, so no separate guider-dither command is sent. Needs a
        mount (set on ``_mount``, mirroring how the page refreshes ``_camera``) and a defined
        ``active_mosaic``; raises ``ValueError`` without either. *on_slew_start* is called with
        ``(index, count)`` before each re-slew, mirroring *on_frame_start*/*on_frame_done*
        around each exposure. Returns the catalog ids of the frames added, across every pane —
        stopping (``request_stop``) ends the series after the exposure in progress, same as
        ``capture_series``.

        With live stacking on (IMG-160/IMG-180), each pane's frame is registered onto that pane's
        own running stack and composited into a mosaic-sized canvas at its position on the sky,
        which becomes the displayed frame — so the preview (and its statistics/histogram) show the whole
        mosaic's extent filling in pane by pane, rather than one pane's own frame at a time. Unlike
        :meth:`capture_series`, this has no minimum-frame-count gate: a mosaic's point is the
        panes' geometry, not building signal-to-noise on one pointing, so it composites from the
        very first exposure. Each individual sub still goes to the Library; the mosaic composite
        is saved separately with Save Stack, same as a single-pointing stack.

        Given a plate *solver*, each pane's first frame is solved in the background, aimed at the
        pane's planned centre, and the solution places that pane where the sky says it is (and
        sets the canvas's orientation and scale from the first one), correcting for the mount's
        pointing error, a flipped camera or a rotated field; unsolved panes stay at their planned
        places. The finished canvas is trimmed to the panes that were captured."""
        if self.active_mosaic is None:
            raise ValueError("No mosaic is defined — define one from the Framing Assistant first.")
        if self._mount is None:
            raise ValueError("No mount is connected — a mosaic capture needs one to move between panes.")

        from galileo.planning.framing import mosaic_capture_order
        from galileo.planning.star_atlas import julian_date, precess_from_j2000
        from galileo.tracking import wait_for_slew
        import datetime as _dt

        if settle_s is None:
            settle_s = self.mosaic_settle_s
        if settle_s is None:
            from galileo.imaging_settings import load_imaging_settings
            settle_s = load_imaging_settings()["mosaic_settle_s"]
        mosaic = self.active_mosaic
        panels = {p.pane_index: p for p in mosaic.panels}
        steps = mosaic_capture_order(mosaic, max(1, int(exposures_per_pane)))
        count = len(steps)
        self.stop_requested = False
        self.series_total, self.series_done = count, 0
        self.library_ids, self.library_note = [], ""

        stacking = self.live_stack_enabled
        solving = stacking and solver is not None
        if stacking:
            self._stack_dark, self._stack_dark_name, self._stack_flat_name = self.subtract_dark, "", ""
            from galileo.mosaic_place import MosaicSky
            self.mosaic_stacker = get_processing_service().mosaic_stacker(mosaic.cols, mosaic.rows, mosaic.overlap_pct,
                                                sky=MosaicSky.from_mosaic(mosaic))
            self.stack_started = None
        solve_tasks: list = []
        solve_lock = asyncio.Lock()
        solve_queued: set[int] = set()

        try:
            for index, step in enumerate(steps, start=1):
                if self.stop_requested:
                    break
                if step.requires_reslew:
                    if on_slew_start is not None:
                        on_slew_start(index, count)
                    pane = panels[step.pane_index]
                    ra_deg, dec_deg = pane.ra_deg, pane.dec_deg
                    if (await self._mount.get_status() or {}).get("equatorial_system") != "J2000":
                        jd = julian_date(_dt.datetime.now(_dt.UTC).replace(tzinfo=None))
                        ra_deg, dec_deg = (float(v) for v in precess_from_j2000(ra_deg, dec_deg, jd))
                    await self._mount.slew_to_coordinates(ra_deg, dec_deg)
                    await wait_for_slew(self._mount)
                    await self._settle_after_slew(settle_s)
                    if self.stop_requested:
                        break
                from galileo.notices import set_series_progress
                set_series_progress(index, count)
                if on_frame_start is not None:
                    on_frame_start(index, count)
                capture_log.frame(self, "exposing", index)
                try:
                    await self.capture_and_preview(duration, filter_name, frame_type, gain=self.gain or None,
                                                   offset=self.offset or None, analyse=False)
                except Exception as exc:
                    if self.stop_requested:
                        capture_log.frame(self, f"ended by Stop ({exc})", index)
                        break
                    raise
                self.series_done = index
                capture_log.frame(self, "received", index)
                # The sub is what goes to the Library; the mosaic composite is kept separately.
                self._save_captured_frame(index)
                if solving and step.pane_index not in solve_queued and self.current_frame is not None:
                    solve_queued.add(step.pane_index)
                    pane = panels[step.pane_index]
                    solve_tasks.append(asyncio.ensure_future(self._solve_mosaic_pane(
                        step.pane_index, self._dark_subtracted(self.current_frame, self._stack_dark),
                        (pane.ra_deg, pane.dec_deg), solver, solve_lock)))
                # When stacking, it's the mosaic composite that gets shown and measured, not each pane's sub.
                if stacking:
                    await self._stack_current_mosaic_pane(step.pane_index)
                else:
                    await self._queue_new_frame()
                self._announce_frame()
                if on_frame_done is not None:
                    on_frame_done(index, count)
        except BaseException:
            await self._finish_mosaic(solve_tasks, cancel=True, show=False)
            raise
        finally:
            from galileo.notices import clear_series_progress
            clear_series_progress()
        await self._finish_mosaic(solve_tasks, cancel=self.stop_requested)
        if count > 1 and not self.stop_requested and self.series_done == count:
            from galileo.notices import SUCCESS, post_notice
            post_notice("exposure.series_complete", "Exposures complete", f"{count} of {count} done", SUCCESS,
                            pier=self._notice_pier())
        return list(self.library_ids)

    async def _solve_mosaic_pane(self, pane_index: int, frame, centre: tuple[float, float], solver, lock) -> None:
        """Plate-solve a pane's first frame, aimed at *centre* (J2000), and hand the solution to the
        mosaic stacker so the pane is placed where the sky says it is rather than where the mount
        was told to point. One solve at a time; a failure just leaves the pane at its planned place."""
        import tempfile
        from pathlib import Path

        from galileo.platesolve import _write_frame
        path = Path(tempfile.gettempdir()) / f"galileo_solve_mosaic_{pane_index}.fits"
        async with lock:
            try:
                await asyncio.to_thread(_write_frame, frame, path, self.frame_metadata())
                result = await solver.solve(path, hint=centre)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Mosaic pane %d could not be solved; it stays at its planned place.",
                               pane_index, exc_info=True)
                return
        if not result.success or result.ra_deg is None or result.dec_deg is None:
            logger.info("Mosaic pane %d was not solved (%s); it stays at its planned place.",
                        pane_index, result.failure_reason or "no solution")
            return
        if self.mosaic_stacker is not None:
            self.mosaic_stacker.set_pane_solution(pane_index, result.ra_deg, result.dec_deg, result.cd)

    async def _finish_mosaic(self, solve_tasks: list, cancel: bool, show: bool = True) -> None:
        """End of a mosaic capture: let the pane solves finish (or drop them when stopped or failed),
        then show the composite trimmed to the panes that were captured."""
        if cancel:
            for task in solve_tasks:
                task.cancel()
        if solve_tasks:
            await asyncio.gather(*solve_tasks, return_exceptions=True)
        stacker = self.mosaic_stacker
        if not show or stacker is None or not stacker.places_by_sky or not stacker.frames:
            return
        canvas = stacker.finish()
        if canvas is not None:
            self.current_frame = canvas
            if self._stack_dark_name:
                self._subtracted_stack = canvas
            self._queue_display(redraw=True)
            self._announce_frame()

    async def _settle_after_slew(self, seconds: float) -> None:
        """Let the mount stop ringing after a re-slew before the next exposure begins. Ends early
        when Stop is pressed."""
        import asyncio
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(0.0, seconds)
        while not self.stop_requested and (remaining := deadline - loop.time()) > 0:  # noqa: ASYNC110 - Stop is a plain flag
            await asyncio.sleep(min(0.25, remaining))

    async def _stack_current_mosaic_pane(self, pane_index: int) -> None:
        """Add the frame just captured to pane *pane_index*'s own running stack within the active
        mosaic composite, and show the whole composited canvas in the frame's place — so the
        preview, statistics and histogram track the growing mosaic rather than just that pane."""
        assert self.mosaic_stacker is not None  # noqa: S101 -- type narrowing
        if self.stack_started is None:
            self.stack_started = self.last_shot.get("started")
        await self._detect_bayer_pattern()       # before the frame is prepared: a colour one is debayered
        canvas = await self.mosaic_stacker.add_async(pane_index, self._frame_for_stack(),
                                                      self.last_shot.get("duration", 0.0))
        if canvas is not None:
            self.current_frame = canvas
            if self._stack_dark_name:
                self._subtracted_stack = canvas
            self._queue_display(redraw=True)       # the canvas is the same array, filled further

    async def _queue_stack_frame(self) -> None:
        """Take the frame just captured up for the live stack, without keeping the next exposure waiting
        (IMG-160). When stacking has fallen :data:`LIVE_STACK_QUEUE_LIMIT` frames behind, it is passed over."""
        import asyncio
        if self.stack_started is None:
            self.stack_started = self.last_shot.get("started")
        sub = self.current_frame
        await self._detect_bayer_pattern()
        if sub is None or self._stack_waiting >= LIVE_STACK_QUEUE_LIMIT:
            if sub is not None:
                self.stacker.skipped += 1
                logger.info("Live stack: still busy with earlier frames; this one was skipped.")
        else:
            prepare = self._stack_preparation(sub)
            self._stack_waiting += 1
            self._stack_tail = asyncio.create_task(
                self._stack_frame(self._stack_tail, prepare, self.last_shot.get("duration", 0.0)))
        if self._stack_result is not None:
            self.current_frame = self._stack_result        # the screen keeps showing the stack, not the sub

    async def _stack_frame(self, previous, prepare, duration: float) -> None:
        """Calibrate one frame and add it to the stack, after the one before it, and show the result."""
        import asyncio
        try:
            if previous is not None:
                await previous
            frame = await asyncio.to_thread(prepare)
            await self.stacker.add_async(frame, duration)
            stacked = self.stacker.result
            if stacked is None:
                return
            self.current_frame = self._stack_result = stacked
            if self._stack_dark_name:
                self._subtracted_stack = stacked
            self._queue_display()
            self._announce_frame()
        except Exception:
            logger.exception("Could not add a frame to the live stack")
            self.stacker.rejected += 1
        finally:
            self._stack_waiting -= 1

    async def _finish_stacking(self) -> None:
        """Wait for the frames taken up, then let go of what aligned them."""
        import asyncio
        tail, self._stack_tail = self._stack_tail, None
        if tail is not None:
            await tail
        await asyncio.to_thread(self.stacker.close)
        if self._stack_result is not None:
            self.current_frame = self._stack_result

    # --- The stack (IMG-160, IMG-180) --------------------------------------

    @property
    def active_stacker(self) -> LiveStacker | MosaicStacker:
        """Whichever stack currently holds frames: the mosaic composite from the most recent
        mosaic capture, or the single-pointing stack from ``capture_series``, whichever has data.
        A mosaic capture always takes priority once it has started one, since ``capture_series``
        and ``capture_mosaic`` are never run at once and the mosaic composite is what a mosaic's
        Save Stack should mean."""
        if self.mosaic_stacker is not None and self.mosaic_stacker.frames:
            return self.mosaic_stacker
        return self.stacker

    @property
    def stack_frame_count(self) -> int:
        return self.active_stacker.frames

    def stack_metadata(self) -> dict:
        """The header for the stack: the last sub's, with the exposure cards describing the stack —
        ``EXPTIME`` stays the single-sub exposure (which is what the Library files by), with the
        integration time in ``EXPTOTAL`` and the number of frames in ``NCOMBINE``."""
        meta = self.frame_metadata()
        meta["frames_combined"] = self.active_stacker.frames
        meta["total_exposure_s"] = self.active_stacker.total_exposure_s
        if self._stack_dark_name:
            meta["dark_master"] = self._stack_dark_name
        if self._stack_flat_name:
            meta["flat_master"] = self._stack_flat_name
        meta.update(getattr(self.active_stacker, "engine_cards", {}))
        if self.stack_started is not None:
            meta["date_obs_utc"] = _fits_time(self.stack_started)      # the stack covers from the first sub
        return meta

    def save_stack(self, path: Path | str) -> None:
        """Write the stack to *path*: the annotated overlay as PNG while Annotate has one current
        for it (IMG-210), else plain FITS with the stack's own header (IMG-160)."""
        if self.active_stacker.result is None:
            raise ValueError("There is no stack to save.")
        overlay = self.save_preview
        if overlay is not None:
            _save_png(overlay, Path(path))
            return
        _save_fits(self.active_stacker.result, Path(path), self.object_name, self.stack_metadata(), self.bitpix)

    def stack_filename(self) -> str:
        """A name for the stack, e.g. ``M_31_stack_12x30s_20260921T213045.fits`` — ``.png`` while
        Annotate will save the labelled overlay instead (IMG-210). Only for Save Stack's own file
        dialog — the Library always uses :meth:`_stack_fits_filename` (IMG-220)."""
        ext = "png" if self.save_preview is not None else "fits"
        return self._stack_fits_filename(ext)

    def _stack_fits_filename(self, ext: str = "fits") -> str:
        exposure = self.last_shot.get("duration", 0.0)
        return (f"{self.file_stem}_stack_{self.active_stacker.frames}x{exposure:g}s_"
                f"{datetime.datetime.now().astimezone():%Y%m%dT%H%M%S}.{ext}")

    def save_stack_to_library(self) -> str | None:
        """Write the stack to the scratch folder and register it in the Library, which files it in
        the repository. Always the raw stack as FITS, regardless of Annotate (IMG-220) — returns
        its catalog id, or ``None`` if it was not registered (the reason is in ``library_note``)."""
        if self.active_stacker.result is None:
            raise ValueError("There is no stack to save.")
        self.library_note = ""
        meta = self.stack_metadata()
        if not meta.get("object"):
            meta["object"] = "Unknown"
            self.library_note = "No current object, so the stack was filed under 'Unknown'."
        path = self._scratch_folder() / self._stack_fits_filename()
        _save_fits(self.active_stacker.result, path, self.object_name, meta, self.bitpix)
        if not path.exists():
            self.library_note = "The stack could not be written to the scratch folder — see the log."
            return None
        registrar = self.library_registrar
        if registrar is None:
            from galileo.library.registrar import LibraryRegistrar
            registrar = self.library_registrar = LibraryRegistrar()
        file_id = registrar.register_capture(path)
        if not file_id:
            self.library_note = f"The stack was not added to the Library and is at {path} — see the log."
        return file_id

    def _scratch_folder(self) -> Path:
        if self.scratch_dir is not None:
            return Path(self.scratch_dir)
        from galileo.library.config import get_temp_folder
        return Path(get_temp_folder()) / "galileo-capture"

    def _save_captured_frame(self, index: int) -> None:
        """Save the frame just captured as the upload mode asks (IMG-250) and add it to the Library.

        ``local`` writes it to the local save folder and the Library takes it from there; ``both``
        also leaves a copy in that folder; ``download`` goes by way of the scratch folder. A file the
        camera itself saved is replaced by Galileo's own, which has the full header."""
        kept = False
        if self.upload_mode == "both" or (self.upload_mode == "local" and not self.auto_save_to_library):
            copy = self._write_frame_file(self._local_folder(), index)
            kept = copy is not None
            self.last_saved_path = copy or self.last_saved_path
        if self.auto_save_to_library:
            written = self._auto_save_to_library(index)
            kept = kept or (self.upload_mode == "local" and written)
        if kept and self._driver_file is not None:
            try:
                Path(self._driver_file).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove the camera's copy %s", self._driver_file, exc_info=True)
            self._driver_file = None

    def _local_folder(self) -> Path:
        from galileo.imaging_settings import default_local_save_folder
        return self.local_folder or default_local_save_folder()

    def _write_frame_file(self, folder: Path, index: int) -> Path | None:
        """Write the current frame, with its full header, into *folder*; ``None`` if it couldn't be."""
        meta = self.frame_metadata()
        frame_type = meta.get("frame_type", "Light")
        if frame_type.lower().startswith("light") and not meta.get("object"):
            meta["object"] = "Unknown"          # the Library can't file a light frame without one
            self.library_note = "No current object, so frames were filed under 'Unknown' — pick one in the Star Atlas."
        stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S")
        stem = safe_file_stem(meta.get("object")) or self.file_stem
        path = folder / f"{stem}_{frame_type}_{stamp}_{index:03d}.fits"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            _save_fits(self.current_frame, path, self.object_name, meta, self.bitpix)
        except OSError:
            logger.exception("Could not write %s", path)
        if not path.exists():
            self.library_note = f"The frame could not be written to {folder} — see the log."
            return None
        return path

    def _auto_save_to_library(self, index: int) -> bool:
        """Write the current frame to the local save folder (``local`` upload mode) or the scratch
        folder, and register it in the Library, which moves it into the repository. A frame that
        can't be registered stays where it was written (``last_saved_path``) and ``library_note``
        says why. Returns whether the file was written."""
        local = self.upload_mode == "local" and self.scratch_dir is None
        path = self._write_frame_file(self._local_folder() if local else self._scratch_folder(), index)
        if path is None:
            return False
        registrar = self.library_registrar
        if registrar is None:
            from galileo.library.registrar import LibraryRegistrar
            registrar = self.library_registrar = LibraryRegistrar()
        file_id = registrar.register_capture(path)
        if file_id:
            self.library_ids.append(file_id)
        else:
            self.last_saved_path = path
            self.library_note = f"The frame was not added to the Library and is at {path} — see the log."
        return True

    # --- Layout orientation (IMG-120) ------------------------------------

    @property
    def detected_orientation(self) -> str:
        """The current frame's own orientation, whatever the user chose."""
        return frame_orientation(self.current_frame)

    @property
    def orientation(self) -> str:
        """The orientation the page should be laid out for: the user's choice
        if they made one, else the current frame's."""
        return self.manual_orientation or self.detected_orientation

    def set_manual_orientation(self, orientation: str | None) -> None:
        """Force ``"portrait"`` or ``"landscape"``; ``None`` (or anything else)
        goes back to following the frame."""
        self.manual_orientation = orientation if orientation in (PORTRAIT, LANDSCAPE) else None

    # --- Capture ---------------------------------------------------------

    async def capture_and_preview(
        self,
        duration: float,
        filter_name: str = "",
        frame_type: str = "Light",
        save_dir: Path | str | None = None,
        gain: int | None = None,
        offset: int | None = None,
        analyse: bool = True,
    ) -> None:
        """Expose, download, stretch, and cache the current frame (IMG-010 … IMG-030).

        ``analyse=False`` skips the preview, statistics and histogram, for a caller that is about
        to replace the frame anyway (a live stack shows the stack, not the sub)."""

        self._capture_status = "exposing"
        self.capture_status = "exposing"

        started = datetime.datetime.now(datetime.UTC)
        options = {}
        if gain:
            options["gain"] = int(gain)
        if offset:
            options["offset"] = int(offset)
        if self.binning > 1 or self.binning_y > 1:
            options["binning"] = int(self.binning)
            options["binning_y"] = int(self.binning_y)
        from galileo.imaging_settings import load_imaging_settings, local_save_folder
        settings = load_imaging_settings()
        self.upload_mode, self.local_folder = settings["upload_mode"], local_save_folder(settings)
        self._driver_file = None
        camera_saves = getattr(self._camera, "supports_upload_mode", False) is True
        if camera_saves and self.upload_mode != "download":
            options["upload"] = self.upload_mode
            options["upload_dir"] = str(self.local_folder.resolve())
        self.exposure_started_at, self.exposure_seconds = time.time(), float(duration)
        try:
            await self._camera.start_exposure(duration=duration, frame_type=frame_type, **options)
            data = await self._camera.get_image_array()
            if camera_saves:
                self._driver_file = self._camera.last_upload_file
            actual = await self._read_gain_offset()
        finally:
            self.exposure_started_at = None
        self.last_shot = {"started": started, "ended": datetime.datetime.now(datetime.UTC),
                          "duration": float(duration), "frame_type": frame_type,
                          "filter": filter_name,
                          # What the camera says it used (0 included); what was asked for only if it can't say.
                          "gain": actual["gain"] if actual["gain"] is not None else (int(gain) if gain else None),
                          "offset": actual["offset"] if actual["offset"] is not None
                          else (int(offset) if offset else None)}

        self.current_frame = data
        self.last_saved_array = data
        self._announce_flat_adu(data, frame_type, duration, filter_name)
        await self._announce_frame_taken(data)
        # A live stack built in the background may have put itself in current_frame during that wait (IMG-160);
        # the caller saves current_frame as this exposure's sub.
        self.current_frame = data

        if data is not None and analyse:
            if self.subtract_dark:
                self.resolve_dark_master()   # the new frame may need a different dark (exposure changed)
            await self._detect_bayer_pattern()
            await self._analyse_current_frame()

        self._capture_status = "preview_ready"
        self.capture_status = "preview_ready"

        if save_dir is not None:
            out_dir = Path(save_dir)
            p = out_dir / f"{self.file_stem}_{datetime.datetime.now(datetime.UTC).strftime('%H%M%S')}.fits"
            # A full-frame FITS write takes long enough to stall the event loop, so do it on a worker
            # thread; the metadata is read here, on the loop, before the thread starts.
            metadata = self.frame_metadata()

            def _write() -> None:
                out_dir.mkdir(parents=True, exist_ok=True)
                _save_fits(data, p, self.object_name, metadata, self.bitpix)

            await asyncio.to_thread(_write)
            self.last_saved_path = p

    async def _announce_frame_taken(self, data) -> None:
        """Publish :class:`~galileo.bus.FrameTakenEvent` (IMG-270). Never costs the capture anything if it fails."""
        from galileo.bus import FrameTakenEvent, get_bus

        if data is None:
            return
        try:
            bus = get_bus()
            if not bus.has_subscribers(FrameTakenEvent):
                return
            metadata = await self._measuring_metadata()
            bus.publish(FrameTakenEvent("imaging", frame=data, metadata=metadata, max_adu=self.camera_max_adu))
        except Exception:
            logger.exception("Could not announce the frame taken")

    async def _measuring_metadata(self) -> dict:
        """What a plugin needs to measure a frame: :meth:`frame_metadata`, with the colour pattern of a raw frame."""
        await self._detect_bayer_pattern()
        metadata = self.frame_metadata()
        pattern = self.bayer_pattern or (self.fallback_bayer_pattern if self.debayer_override else None)
        if pattern and self.binning <= 1 and self.binning_y <= 1:
            metadata["bayer_pattern"] = pattern
        return metadata

    async def _read_gain_offset(self) -> dict:
        """The camera's own gain and offset after an exposure; ``None`` for either it can't report."""
        result = {"gain": None, "offset": None}
        reader = getattr(self._camera, "read_gain_offset", None)
        if not inspect.iscoroutinefunction(reader):
            return result
        try:
            values = await reader()
        except Exception:
            logger.warning("Could not read the camera's gain and offset back", exc_info=True)
            return result
        for key in result:
            value = values.get(key)
            if isinstance(value, (int, float)) and math.isfinite(value):
                result[key] = int(value) if float(value).is_integer() else float(value)
        return result

    def _announce_flat_adu(self, data, frame_type: str, duration: float, filter_name: str) -> None:
        """Pop up the average ADU of a flat taken here, so exposure can be judged without opening
        the statistics. Flat darks are not flats, and a frame with no data says nothing."""
        lowered = frame_type.lower()
        if data is None or not lowered.startswith("flat") or "dark" in lowered:
            return
        try:
            import numpy as np
            mean = float(np.mean(data))
        except Exception:
            logger.exception("Could not average the flat frame")
            return
        from galileo.notices import post_notice
        what = f"{duration:g} s" + (f", {filter_name}" if filter_name else "")
        post_notice("imaging.flat_adu", "Flat taken", f"Average ADU {mean:.0f} ({what})", "info",
                    pier=self._notice_pier())

    async def capture_single(self, duration: float, filter_name: str = "", frame_type: str = "Light"):
        """Manual single-exposure capture independent of any sequence (IMG-070)."""
        await self._camera.start_exposure(duration=duration, frame_type=frame_type)
        data = await self._camera.get_image_array()
        self.current_frame = data
        return data

    # --- Debayer (IMG-110) -----------------------------------------------

    @property
    def debayer_enabled(self) -> bool:
        """Whether the preview is debayered: automatically for a one-shot-colour camera, unless the
        user overrides it either way. The raw frame — what statistics, the histogram and Save Frame
        use — is never changed."""
        if self.debayer_override is not None:
            return self.debayer_override
        return self.bayer_pattern is not None

    def set_debayer_override(self, enabled: bool | None, rebuild: bool = True) -> None:
        """Force the preview debayered (True) or not (False), or ``None`` to go back to automatic."""
        self.debayer_override = enabled
        self._preview_generation += 1
        if rebuild:
            self._rebuild_preview()

    def measure_options(self) -> dict:
        """What the star measurement needs to know about the frames this service captures: the colour
        mosaic (not when binned), the camera's largest value and the matching dark master."""
        options: dict = {}
        binned = self.binning > 1 or self.binning_y > 1
        pattern = self.bayer_pattern
        if pattern is None and self.debayer_override:     # the user says it is colour and it reports nothing
            from galileo.debayer import DEFAULT_PATTERN
            pattern = self.fallback_bayer_pattern or DEFAULT_PATTERN
        if pattern and not binned:
            options["bayer_pattern"] = pattern
        if self.camera_max_adu:
            options["saturation"] = self.camera_max_adu
        if self.last_shot and self.current_frame is not self._subtracted_stack:
            from galileo.dark_master import dark_path_for
            rig = (self.frame_context.get("telescope"), self.frame_context.get("instrument"))
            path = dark_path_for(rig, self.last_shot.get("duration"), self.binning, self.binning_y)
            if path:
                options["dark_path"] = path
        return options

    async def _detect_bayer_pattern(self) -> None:
        """Ask the camera whether it is a colour one, and set :attr:`bayer_pattern` to match. Its largest
        pixel value is read at the same time, for the star measurement."""
        from galileo.star_measure import camera_measure_options
        self.camera_max_adu = (await camera_measure_options(self._camera)).get("saturation")
        getter = getattr(self._camera, "get_bayer_pattern", None)
        pattern = None
        if getter is not None:
            try:
                pattern = await getter()
            except Exception:
                logger.debug("Could not read the camera's Bayer pattern", exc_info=True)
        self.set_bayer_pattern(pattern if isinstance(pattern, str) else None, rebuild=False)

    def render_preview(self) -> tuple | None:
        """Render the preview for the current frame and display settings, without showing it.
        Safe to call from a worker thread: it only reads the service. Returns an opaque result for
        :meth:`apply_preview`, or ``None`` if there is no frame."""
        generation, frame = self._preview_generation, self.current_frame
        if frame is None:
            return None
        preview, note = self._render_preview(frame)
        return generation, frame, preview, note

    def apply_preview(self, rendered: tuple | None, superseded_ok: bool = False) -> bool:
        """Show a preview from :meth:`render_preview`, unless the frame or display settings have
        changed since it was started (a newer render is on its way). Returns whether it was used.
        *superseded_ok* shows it anyway if the frame is the same, for a caller that renders one at a
        time and already has the newer one queued, so the preview follows a slider while it moves."""
        if rendered is None:
            return False
        generation, frame, preview, note = rendered
        if frame is not self.current_frame or (generation != self._preview_generation and not superseded_ok):
            return False
        self.current_preview, self.debayer_note, self._shown_frame = preview, note, frame
        return True

    def set_stretch(self, level: int, rebuild: bool = True) -> None:
        """Autostretch the preview at the stretch slider's strength (0..100, IMG-190), replacing any
        points set by hand. Re-renders at once unless ``rebuild`` is false — the Imaging page passes
        false and renders on a worker thread (:meth:`render_preview` / :meth:`apply_preview`), since
        this takes seconds on a large frame (NFR-PERF-020)."""
        self.stretch_level = max(0, min(100, int(level)))
        self.stretch_manual = None
        self._stretch_changed(rebuild)

    def set_stretch_params(self, params: list, rebuild: bool = True) -> None:
        """Stretch with these points, one :class:`StretchParams` per colour channel (IMG-240)."""
        self.stretch_manual = list(params)
        self._stretch_changed(rebuild)

    def set_stretch_linked(self, linked: bool, rebuild: bool = True) -> None:
        """Autostretch the colour channels together (keeps the colour) or each on its own."""
        self.stretch_linked = bool(linked)
        self.stretch_manual = None
        self._stretch_changed(rebuild)

    def stretch_source(self) -> Source | None:
        """What the preview on screen was stretched from, for its histogram. ``None`` until a frame
        has been rendered; never does the work itself, so it is safe on the UI thread."""
        cache = self._stretch_cache
        # While a newer frame is still being drawn, the histogram stays with the picture on screen.
        if cache is None or (cache[0][0] is not self.current_frame and cache[0][0] is not self._shown_frame):
            return None
        return cache[1]

    def stretch_params(self, source: Source | None = None) -> list:
        """The points in use on *source* (default: the frame on screen), one set per channel."""
        source = source if source is not None else self.stretch_source()
        channels = len(source.histograms) if source is not None else 1
        if self.stretch_manual is not None:
            return (self.stretch_manual + [self.stretch_manual[-1]] * channels)[:channels]
        if source is None:
            return [StretchParams()]
        return autostretch(source.histograms, self.stretch_level, self.stretch_linked)

    def _stretch_changed(self, rebuild: bool) -> None:
        self._preview_generation += 1
        if rebuild:
            self._rebuild_preview()

    def set_bayer_pattern(self, pattern: str | None, rebuild: bool = True) -> None:
        """Set the mosaic layout used to debayer (``RGGB``, ``GRBG``, ``GBRG``
        or ``BGGR``), re-rendering the current frame unless ``rebuild`` is
        false (e.g. just before a capture, which replaces it anyway).
        Anything else — ``None`` or a bad value — means a mono camera: no debayering."""
        pattern = (pattern or "").strip().upper()
        pattern = pattern if pattern in BAYER_PATTERNS else None
        if pattern != self.bayer_pattern:        # asked at every capture, so only a change outdates a render
            self.bayer_pattern = pattern
            self._preview_generation += 1
        if rebuild:
            self._rebuild_preview()

    def _rebuild_preview(self) -> None:
        """Rebuild the 8-bit preview from ``current_frame``, debayered if asked to."""
        if self.current_frame is not None:
            self.current_preview, self.debayer_note = self._render_preview(self.current_frame)
            self._shown_frame = self.current_frame

    # --- Dark subtraction ---------------------------------------------------

    @property
    def preview_note(self) -> str:
        """What the last preview did (debayer, dark subtraction), as one line for the status text."""
        return " ".join(n for n in (self.debayer_note, self.dark_note) if n)

    def set_subtract_dark(self, enabled: bool, rebuild: bool = True) -> None:
        """Turn dark-master subtraction of the preview on or off, looking the master up now."""
        self.subtract_dark = bool(enabled)
        self.resolve_dark_master()
        self._preview_generation += 1
        if rebuild:
            self._rebuild_preview()

    def _lookup_dark(self, frame) -> tuple:
        """``(dark or None, note)`` for *frame*, taken as the last shot was."""
        meta = self.frame_metadata()
        dark, note = dark_for_frame(meta.get("telescope"), meta.get("instrument"), self.last_shot.get("duration"),
                                    meta.get("binning_x", 1), meta.get("binning_y", 1), frame.shape)
        return dark, note.replace("Subtract dark:", "Calibrate:")     # this screen's name for the box

    def _dark_subtracted(self, frame, wanted: bool):
        """*frame* with its dark master taken off, for the solver or a stack, when *wanted* and one fits;
        else *frame*. A stack that already had darks taken off is left alone. Saved subs stay raw."""
        if not wanted or frame is None or frame is self._subtracted_stack or not self.last_shot:
            return frame
        return subtract(frame, self._lookup_dark(frame)[0])

    def _frame_for_stack(self):
        """The sub just captured, as it goes into the live stack or mosaic."""
        return None if self.current_frame is None else self._stack_preparation(self.current_frame)()

    def _stack_preparation(self, frame):
        """What turns the sub *frame* into what is stacked: dark and flat calibrated (while the run subtracts
        darks) and, for a colour camera, debayered. The masters are looked up now, on the calling thread; the
        returned function only does the arithmetic, so it can run on any thread."""
        dark = flat = None
        if self._stack_dark and self.last_shot:
            dark, note = self._lookup_dark(frame)
            self.dark_note = note
            if dark is not None:
                self._stack_dark_name = note.partition("(")[2].rpartition(")")[0] or "dark master"
                meta = self.frame_metadata()
                flat = name = None
                if str(meta.get("frame_type") or "Light").lower().startswith("light"):
                    flat, name = flat_for_frame(meta.get("telescope"), meta.get("instrument"), meta.get("filter"),
                                                meta.get("binning_x", 1), meta.get("binning_y", 1), frame.shape)
                if flat is not None:
                    self._stack_flat_name = name
        binned = self.binning > 1 or self.binning_y > 1
        pattern = None
        if self.debayer_enabled and not binned and getattr(frame, "ndim", 0) == 2:
            pattern = self.bayer_pattern or self.fallback_bayer_pattern or DEFAULT_PATTERN

        def prepare():
            prepared = frame if dark is None else subtract(frame, dark)
            if flat is not None and flat.shape == prepared.shape:
                prepared = prepared / flat
            return prepared if pattern is None else debayer(prepared, pattern)

        return prepare

    def resolve_dark_master(self) -> bool:
        """Find the dark master for the camera and optics of the frame on screen and load it, setting
        :attr:`dark_note` to say what happened. Call from the UI/event-loop thread, not a render thread.

        A master matches when it was made with the same telescope and camera as the frame, at the same
        binning and an exposure within 1% of it. Returns whether a master will be subtracted."""
        self._dark_data = None
        if not self.subtract_dark:
            self.dark_note = ""
            return False
        frame = self.current_frame
        shot = self.last_shot
        if frame is not None and frame is self._subtracted_stack:
            self.dark_note = f"Dark subtracted from the stacked frames ({self._stack_dark_name})."
            return False
        if frame is None or not shot:
            self.dark_note = "Calibrate: capture a frame first." if frame is None else \
                "Calibrate: the frame's exposure is unknown."
            return False
        data, note = self._lookup_dark(frame)
        self.dark_note = note
        if data is None:
            return False
        self._dark_data = data
        return True

    def _render_preview(self, data, full: bool | None = None) -> tuple:
        """``(preview, debayer note)`` for *data*: the 8-bit stretch, debayered if asked to. A large
        colour frame comes out at half resolution unless *full* (default: :attr:`full_resolution`)."""
        dark = self._dark_data if self.subtract_dark and data is not self._subtracted_stack else None
        if dark is not None and getattr(data, "shape", None) != dark.shape:
            dark = None
        pattern = (self.bayer_pattern or self.fallback_bayer_pattern or DEFAULT_PATTERN) \
            if self.debayer_enabled else None
        # Subtracting, debayering and counting are done once per frame, so moving the slider is quick.
        full = self.full_resolution if full is None else full
        half = (pattern is not None and not full and getattr(data, "ndim", 0) == 2
                and max(data.shape) > HALF_PREVIEW_OVER_PIXELS)
        inputs = (data, dark, pattern, half)
        cache = self._stretch_cache
        if cache is None or cache[0][0] is not data or cache[0][1] is not dark or cache[0][2:] != (pattern, half):
            shown, note = data, ""
            if dark is not None:
                # Subtract on the raw mosaic, before debayering, as calibration does.
                shown = subtract(shown, dark)
            if half:
                shown, note = superpixel(shown, pattern), f"Debayered ({pattern})."
            elif pattern is not None:
                shown, note = self._debayered(shown)
            cache = self._stretch_cache = (inputs, prepare(shown), note)
        _inputs, source, note = cache
        return render(source, self.stretch_params(source)), note

    async def _analyse_current_frame(self) -> None:
        """Build the preview, statistics and histogram for ``current_frame``, all off the UI thread
        and at the same time (NFR-PERF-020).

        The statistics include SEP star detection, which holds the GIL for seconds on a full frame,
        so they go to the CPU worker pool. The preview and histogram are numpy, which releases the
        GIL, so a thread is enough for them and saves copying the frame to another process."""
        frame = self.current_frame
        if frame is None:
            return
        (preview, note), stats, histogram = await asyncio.gather(
            asyncio.to_thread(self._render_preview, frame),
            run_cpu(_compute_stats, frame, self.measure_options()),
            asyncio.to_thread(_compute_histogram, frame),
        )
        self._display_seq += 1
        self._displayed_seq = self._display_seq     # anything still queued is older than this
        self.current_preview, self.debayer_note, self._shown_frame = preview, note, frame
        self.frame_stats, self.frame_histogram, self._analysed_frame = stats, histogram, frame

    # --- Display in the background (NFR-PERF-040) -------------------------

    @property
    def _display_key(self):
        return self.pier_key if self.pier_key is not None else id(self)

    async def _queue_new_frame(self) -> None:
        """Hand a frame just captured to the background, so the next exposure can start."""
        if self.current_frame is None:
            return
        if self.subtract_dark:
            self.resolve_dark_master()   # the new frame may need a different dark (exposure changed)
        await self._detect_bayer_pattern()
        self._queue_display()

    def _queue_display(self, redraw: bool = False) -> None:
        """Draw ``current_frame``'s preview, then work out its statistics and histogram, on a worker
        thread. *redraw* is for a frame array that has been changed in place."""
        frame = self.current_frame
        if frame is None:
            return
        if redraw:
            self._stretch_cache = None
        self._display_seq += 1
        seq = self._display_seq
        display_queue.submit(self._display_key, lambda: self._display_frame(frame, seq))

    def _display_frame(self, frame, seq: int) -> None:
        for _attempt in range(3):       # again if the stretch or debayer settings change meanwhile
            generation = self._preview_generation
            preview, note = self._render_preview(frame)
            if generation == self._preview_generation:
                break
        with self._display_lock:
            if seq <= self._displayed_seq:
                return
            self.current_preview, self.debayer_note, self._shown_frame = preview, note, frame
        from galileo.bus import FrameDisplayReadyEvent, get_bus
        get_bus().publish(FrameDisplayReadyEvent("imaging", service=self))
        stats = run_cpu_sync(_compute_stats, frame, self.measure_options())
        histogram = _compute_histogram(frame)
        with self._display_lock:
            if seq <= self._displayed_seq:
                return
            self._displayed_seq = seq
            self.frame_stats, self.frame_histogram, self._analysed_frame = stats, histogram, frame

    def display_pending(self) -> bool:
        """Whether a captured frame is still being prepared for display."""
        return display_queue.busy(self._display_key)

    def wait_for_display(self, timeout: float | None = None) -> None:
        """Block until the preview, statistics and histogram of the frames captured so far are ready."""
        display_queue.wait(self._display_key, timeout)

    @property
    def display_scale(self) -> int:
        """How many frame pixels each pixel of ``display_preview`` covers: 2 for a half-resolution
        preview, else 1."""
        preview, frame = self.display_preview, self._shown_frame
        if preview is None or preview is not self.current_preview or frame is None:
            return 1
        return max(1, round(frame.shape[1] / preview.shape[1]))

    def set_full_resolution(self, full: bool) -> bool:
        """Ask for previews with every pixel (the view is zoomed in) or not. Returns whether that
        changed; the caller then re-renders."""
        full = bool(full)
        if full == self.full_resolution:
            return False
        self.full_resolution = full
        self._preview_generation += 1
        return True

    def _debayered(self, data) -> tuple:
        """``(image, note)``: *data* debayered with ``bayer_pattern``, or
        unchanged with a note saying why not. Wrong colours mean the pattern
        set on the camera's Equipment page doesn't match the sensor."""
        if data.ndim != 2:
            return data, "Frame is already colour — not debayered."
        pattern = self.bayer_pattern or self.fallback_bayer_pattern or DEFAULT_PATTERN
        return debayer(data, pattern), f"Debayered ({pattern})."

    # --- Statistics (IMG-040) --------------------------------------------

    def get_frame_stats(self) -> dict:
        """Statistics for ``current_frame``: the ones worked out when it arrived, or, for a frame
        that didn't come through the capture pipeline, computed now."""
        if self.current_frame is None:
            return {}
        if self.frame_stats is not None and self._analysed_frame is self.current_frame:
            return self.frame_stats
        if self.display_pending():
            return self.frame_stats or {}       # the last frame's, rather than making the caller wait
        return _compute_stats(self.current_frame, self.measure_options())

    # --- Histogram (IMG-030) ---------------------------------------------

    def get_histogram(self) -> dict:
        if self.current_frame is None:
            return {"bins": [], "counts": []}
        if self.frame_histogram is not None and self._analysed_frame is self.current_frame:
            return self.frame_histogram
        if self.display_pending():
            return self.frame_histogram or {"bins": [], "counts": []}
        return _compute_histogram(self.current_frame)

    # --- View controls (IMG-060) -----------------------------------------

    def set_zoom(self, factor: float) -> None:
        self.zoom_factor = factor

    def set_pan_offset(self, dx: int, dy: int) -> None:
        self.pan_offset = (dx, dy)

    def reset_view(self) -> None:
        self.zoom_factor = 1.0
        self.pan_offset = (0, 0)

    # --- Panel layout (IMG-080) ------------------------------------------

    def set_panel_layout(self, layout: dict) -> None:
        self._panel_layout = dict(layout)

    def get_panel_layout(self) -> dict:
        return dict(self._panel_layout)

    # --- Save current frame (IMG-100) ------------------------------------

    def save_current_frame(self, path: Path | str) -> None:
        """Write ``current_frame`` to *path*: the annotated overlay as PNG while Annotate has one
        current for it (IMG-210), else plain FITS as before."""
        overlay = self.save_preview
        if overlay is not None:
            _save_png(overlay, Path(path))
            return
        _save_fits(self.current_frame, Path(path), self.object_name, self.frame_metadata(), self.bitpix)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _auto_stretch(data, stretch_level: int = DEFAULT_STRETCH_LEVEL):
    """An 8-bit autostretched preview of *data* — ``(height, width)`` for a single plane,
    ``(height, width, 3)`` for colour, each plane stretched on its own (IMG-190)."""
    try:
        if data is None:
            return None
        source = prepare(data)
        return render(source, autostretch(source.histograms, stretch_level))
    except Exception:
        logger.debug("Could not stretch a preview", exc_info=True)
        return None


def _compute_stats(data, measure_options: dict | None = None) -> dict:
    try:
        import numpy as np
        from galileo.star_measure import measure_stars
        stars = measure_stars(data, **(measure_options or {}))
        d = data.astype(np.float32)
        return {
            "mean": float(np.mean(d)),
            "median": float(np.median(d)),
            "min": float(np.min(d)),
            "max": float(np.max(d)),
            "star_count": stars.stars_detected,
            "hfr": stars.hfr,
        }
    except Exception:
        return {"mean": 0, "median": 0, "min": 0, "max": 0, "star_count": 0, "hfr": None}


def _compute_histogram(data) -> dict:
    try:
        import numpy as np
        counts, bins = np.histogram(data.flatten(), bins=256)
        return {"bins": bins[:-1].tolist(), "counts": counts.tolist()}
    except Exception:
        return {"bins": [], "counts": []}


def _fits_time(moment: datetime.datetime) -> str:
    """*moment* (UTC) as a FITS date-time, to the millisecond."""
    moment = moment.astimezone(datetime.UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}"


def _save_fits(data, path: Path, object_name: str = "", metadata: dict | None = None,
               bitpix: int | str | None = None) -> None:
    """Write *data* to *path* as FITS with every card *metadata* provides (see
    ``galileo.metadata.FitsMetadataWriter``), plus ``OBJECT`` from *object_name* if the metadata has
    none. *bitpix* is the desired sample format (IMG-170); ``None``/``"auto"`` picks one automatically.
    Failures are logged, not raised, so callers check that the file exists."""
    try:
        from galileo.metadata import FitsMetadataWriter
        meta = dict(metadata or {})
        if getattr(data, "ndim", 0) == 3 and data.shape[-1] == 3:     # a colour stack: FITS wants planes first
            import numpy as np
            data = np.moveaxis(data, -1, 0)
            meta.pop("bayer_pattern", None)
        if object_name and "object" not in meta:
            meta["object"] = object_name
        FitsMetadataWriter(output_dir=path.parent).write(data, meta, filename=path.name, bitpix=bitpix)
    except Exception:
        logger.exception("Failed to save FITS frame to %s", path)


def _save_png(data, path: Path) -> None:
    """Write *data* — an annotated RGB ``uint8`` overlay (IMG-210) — as PNG. An annotated view is
    a rendered picture, not scientific pixel data, so it never goes through the FITS pipeline the
    raw frame/stack use: a colour FITS cube is legal but inconsistently read across tools (see
    ``galileo.platesolve.frame_for_solver``), which is exactly the kind of file this must not
    produce. *path* is redirected to a ``.png`` name if it wasn't already one — the Save Frame/
    Save Stack dialogs already default to one (``ImagingService.save_file_filter``), but a path
    typed in by hand may not be. Failures are logged, not raised, so callers check the file exists."""
    try:
        import numpy as np
        from PIL import Image
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            path = path.with_suffix(".png")
        Image.fromarray(np.asarray(data).astype(np.uint8), mode="RGB").save(path)
    except Exception:
        logger.exception("Failed to save annotated image to %s", path)
