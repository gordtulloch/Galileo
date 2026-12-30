# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Constants and small helper functions shared by app_window's mixin modules: the optional PySide6 imports (``_HAS_QT``), the primary/secondary nav menu definitions, per-driver defaults, and the handful of pure functions (label/format helpers) several pages use."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

logger = logging.getLogger(__name__)

_offset_move_lock = threading.Lock()

# How often the Star Atlas re-reads a mount's position for its reticle (SKYMAP-090).
_POINTING_POLL_MS = 3000
_SLEWING_POLL_MS = 1000

_PARKED_MESSAGE = "The mount is parked — unpark it first."
_OBSTRUCTED_MESSAGE = "Unable to slew to that area, it is obstructed"

# The Targets page's click-to-enlarge full-image overlay (SKY-080): fetched
# at this pixel size — over the same field of view the small result-tile
# thumbnail uses, just far more pixels of it — rather than upscaling the
# already-small 150px thumbnail, which would just look blurry this large.
_FULL_IMAGE_SIZE_PX = 640   # == galileo.planning.sky_atlas.FULL_IMAGE_SIZE_PX (the size the thumbnail pack carries)

# Derived from this repository's own git remote — the docs/ folder doubles as
# the online manual until a dedicated documentation site exists.
_MANUAL_URL = "https://github.com/gordtulloch/Galileo/tree/main/docs"

if TYPE_CHECKING:
    # mypy sees the real Qt types (PySide6 is a declared dependency); the fallback below is runtime-only.
    from PySide6.QtCore import QThread, Signal
    from PySide6.QtWidgets import QDialog, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QWidget
    _HAS_QT = True
else:
    try:
        from PySide6.QtCore import QThread, Signal
        from PySide6.QtWidgets import QDialog, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QWidget
        _HAS_QT = True
    except ImportError:
        _HAS_QT = False
        QThread = QDialog = QFormLayout = QLabel = QLineEdit = QPlainTextEdit = QWidget = None

        def Signal(*_args, **_kwargs):  # headless stand-in: signals are simply absent
            return None

# Base classes for the Qt widgets/threads defined in this package: the Qt class when PySide6 is present,
# ``object`` when it is not (so the modules still import headless). mypy only ever sees the Qt class.
if TYPE_CHECKING:
    _QThreadBase = QThread
    _QDialogBase = QDialog
    _QWidgetBase = QWidget
    _QLabelBase = QLabel
    _QPlainTextEditBase = QPlainTextEdit
    _QLineEditBase = QLineEdit
else:
    _QThreadBase = QThread if _HAS_QT else object
    _QDialogBase = QDialog if _HAS_QT else object
    _QWidgetBase = QWidget if _HAS_QT else object
    _QLabelBase = QLabel if _HAS_QT else object
    _QPlainTextEditBase = QPlainTextEdit if _HAS_QT else object
    _QLineEditBase = QLineEdit if _HAS_QT else object

_NEW_OBSERVATORY_LABEL = "New Observatory…"
_NEW_PIER_LABEL = "New Pier…"

# Per-driver default port shown in the Equipment device pages' Port field.
# Alpaca has no single standard port across devices — 11111 is the common
# ASCOM Remote/simulator default, but the project's own reference hardware
# (PSD §6.8: a Seestar S30 and S30 Pro) exposes its Alpaca bridge on 32323,
# so that's the more useful default here; either way this is only a
# starting value, editable in the UI (a wrong port surfaces as a "connection
# actively refused" error, not a silent failure).
_DEFAULT_PORTS = {"Alpaca": 32323, "INDI": 7624}


# (section_id, label, icon_name)
PRIMARY_SECTIONS = [
    ("dashboard", "Dashboard", "dashboard"),
    ("star_atlas", "Star Atlas", "star_atlas"),
    ("planning", "Planning", "sky_atlas"),
    ("imaging", "Imaging", "imaging"),
    ("guiding", "Guiding", "guider"),
    ("focus", "Focus", "focus"),
    ("solve", "Solve", "solve"),
    ("library", "Library", "library"),
    ("science", "Science", "variable_stars"),
    ("equipment", "Equipment", "equipment"),
]

OPTIONS_SECTION = ("options", "Options", "options")

# Options opens onto one settings page per primary section, in the same order,
# after General (application-wide settings), plus a few other Options-only entries —
# "plugins" is the in-app Plugin Manager (PLUG-030/PLUG-060).
OPTIONS_ITEMS = [("general", "General", "options"), ("processing", "Processing", "library"), *PRIMARY_SECTIONS, ("notifications", "Notifications", "notifications"),
                 ("connect_link", "Connect Link", "connect_link"),
                 ("connect_link_outreach", "Outreach", "connect_link"), ("plugins", "Plugins", "plugins")]

# Sections that open onto a secondary menu of their own, like Equipment does:
# section_id -> [(item_id, label, icon_name)].
# "whats_up" is deliberately first (WUT-070): a ranked recommendation layer
# on top of Targets' catalog, not a replacement for it — see
# galileo.planning.recommend and _whats_up_page.py.
PLANNING_ITEMS = [
    ("whats_up", "What's Up Tonight", "whats_up"),
    ("search", "Search", "sky_atlas"),
    ("targets", "Targets", "sky_atlas"),
    ("sessions", "Sessions", "sequencer"),
    ("schedule", "Schedule", "schedule"),
    ("history", "History", "sessions"),
]
# Science has no built-in items: every entry comes from an installed plugin (VSTarget adds
# "VS Targets"), and the whole Science section is hidden while none is installed.
SCIENCE_ITEMS: list[tuple[str, str, str]] = []
# The Library is AstroFiler's screens: the image catalog, the imaging sessions
# built from it, header-value mappings, duplicate/merge clean-up, and cloud
# backup. Its settings are under Options > Library.
LIBRARY_ITEMS = [
    ("images", "Images", "images"),
    ("sessions", "Sessions", "sessions"),
    ("calibration", "Calibration", "calibration"),
    ("masters", "Masters", "masters"),
    ("mappings", "Mappings", "mappings"),
    ("dedup", "Dedup", "dedup"),
    ("merge", "Merge Objects", "merge"),
    ("cloud", "Cloud", "cloud"),
]

# Primary sections that work with one of the Pier's optical tubes, and so show
# the top bar's Optics selector. Framing is a contextual dialog opened from
# Imaging (FRAME-070), not its own section, so it isn't listed here — the
# Optics selector it needs is already visible while Imaging itself is open.
_OPTICS_SECTIONS = ("imaging", "solve", "focus")

# Primary sections that take frames from one of the Pier's cameras, and so show
# the top bar's Camera selector (when the Pier has more than one).
# The camera selector appears wherever the optics selector does: an optical train is the tube
# *and* the camera it feeds, so a screen that needs one needs the other.
_CAMERA_SECTIONS = _OPTICS_SECTIONS

EQUIPMENT_CATEGORIES = [
    ("camera", "Camera", "camera"),
    ("mount", "Mount", "mount"),
    ("filter_wheel", "Filter Wheel", "filter_wheel"),
    ("focuser", "Focuser", "focuser"),
    ("rotator", "Rotator", "rotator"),
    ("optics", "Optics", "optics"),
    ("switch", "Switches", "switch"),
    ("flat_panel", "Flat Panel", "flat_panel"),
    ("weather", "Safety", "safety"),
    ("dome", "Dome", "dome"),
    ("aux", "Control Panel", "aux"),
]


def _category_enum_map() -> dict:
    from galileo.core.devices import DeviceCategory
    return {
        "camera": DeviceCategory.CAMERA,
        "mount": DeviceCategory.MOUNT,
        "filter_wheel": DeviceCategory.FILTER_WHEEL,
        "focuser": DeviceCategory.FOCUSER,
        "rotator": DeviceCategory.ROTATOR,
        "guider": DeviceCategory.GUIDER,
        "switch": DeviceCategory.SWITCH,
        "flat_panel": DeviceCategory.FLAT_PANEL,
        "weather": DeviceCategory.WEATHER_STATION,
        "dome": DeviceCategory.DOME,
        "aux": DeviceCategory.AUX,
    }


_CATEGORY_ENUM = _category_enum_map()


def _camera_slot_label(slot: str) -> str:
    """Friendly name for a camera DeviceConfigRecord slot id, matching the
    Camera page's own panel numbering (_build_camera_page's _renumber_panels:
    "Primary Camera" for slot "primary", "Camera N" for slot "camera_N")."""
    if slot == "primary":
        return "Primary Camera"
    if slot.startswith("camera_"):
        return f"Camera {slot.rsplit('_', 1)[1]}"
    return slot


def _camera_backend_key_for_slot(slot: str) -> str:
    """Map a camera DeviceConfigRecord slot id to its ``_camera_backends``
    dict key, which uses the Camera page's own auto-connect slot labels
    ("primary camera", "camera 2", ...) rather than the DB slot id."""
    if slot == "primary":
        return "primary camera"
    if slot.startswith("camera_"):
        return f"camera {slot.rsplit('_', 1)[1]}"
    return slot


def _device_association_label(category: str, slot: str, device_name: str | None) -> str:
    """Display label for a saved device in the Optics page's "Associated"
    list — e.g. ``Camera 2: ZWO ASI120MM`` — built from its category, slot
    (see ``DeviceConfigRecord``) and the device name picked on its own page."""
    category_label = next(
        (label for cat_id, label, _ in EQUIPMENT_CATEGORIES if cat_id == category),
        # Guiding is a top-level section now, but its device is still saved under the "guider" category.
        "Guider" if category == "guider" else category,
    )
    if slot == "primary":
        name = category_label
    elif slot.rsplit("_", 1)[-1].isdigit():
        name = f"{category_label} {slot.rsplit('_', 1)[-1]}"
    else:
        name = f"{category_label} ({slot})"
    return f"{name}: {device_name or 'no device selected'}"


def _optical_tube_label(tube, index: int) -> str:
    """Top-bar Optics selector entry for a saved optical tube: its name (or
    "Optical Tube N", matching the Optics page's panel title, if unnamed),
    plus focal length and focal ratio when both dimensions are set."""
    label = tube.name or f"Optical Tube {index + 1}"
    if tube.focal_length_mm and tube.aperture_mm:
        label += f" — {tube.focal_length_mm:g} mm f/{tube.focal_length_mm / tube.aperture_mm:.1f}"
    return label


def _parse_alpaca_device_number(device_name: str | None) -> int | None:
    """Extract the Alpaca device number from a scan-result label such as
    "ZWO ASI294MM Pro (#0)" (see AlpacaAdapter.list_available_devices)."""
    if not device_name:
        return None
    import re
    match = re.search(r"\(#(\d+)\)\s*$", device_name)
    return int(match.group(1)) if match else None


from galileo.coordinate_format import format_dms as _format_dms  # noqa: E402,F401  (kept under the old names)
from galileo.coordinate_format import format_hms as _format_hms  # noqa: E402,F401


def guard_loopback_edit(edit) -> None:
    """Refuse a loopback address in the PHD2 host field (GUIDE-100). When the user finishes
    editing, ``localhost``, ``127.x.x.x``, ``::1`` and ``0.0.0.0`` are cleared with a message asking for the
    machine's real host name or LAN address, so a stored address means the same machine on every node."""
    from galileo.net import loopback_message

    def check() -> None:
        message = loopback_message(edit.text())
        if message:
            from PySide6.QtWidgets import QMessageBox
            edit.clear()
            QMessageBox.warning(edit.window(), "Use the machine's real address", message)

    def flag(text: str) -> None:
        # A stored (or half-typed) loopback address is marked, not silently changed.
        message = loopback_message(text)
        edit.setToolTip(message)
        edit.setStyleSheet("border: 1px solid #c0392b;" if message else "")

    edit.textChanged.connect(flag)
    edit.editingFinished.connect(check)


DEFAULT_SERVER = "localhost"


class ServerEdit(_QLineEditBase):
    """An Equipment page's Server field. It shows ``localhost`` until it is overridden (PROF-130), and knows
    whether it still holds that default, which a saved or typed ``localhost`` does not."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.is_default = False
        self.textEdited.connect(lambda _text: setattr(self, "is_default", False))
        self.set_default()

    def setText(self, text: str) -> None:
        self.is_default = False
        super().setText(text)

    def set_default(self) -> None:
        self.setText(DEFAULT_SERVER)
        self.is_default = True


def _session_connection_fields(window) -> list:
    fields = getattr(window, "_session_connection_fields", None)
    if fields is None:
        fields = []
        window._session_connection_fields = fields
    return fields


def apply_session_connection(window, driver_combo, server_edit, port_spin) -> None:
    """Fill an equipment page's connection fields for a device with nothing saved (PROF-140): the Driver,
    Server and Port last entered on any equipment page this session, or the page's defaults if none has been.
    *driver_combo* is ``None`` on a page that has no Driver choice (the INDI-only Aux page), which takes the
    shared server only when it is an INDI one. Leaves the signals as the caller set them."""
    remembered = getattr(window, "_session_connection", None)
    drivers = ([driver_combo.itemText(i) for i in range(driver_combo.count())] if driver_combo is not None
               else ["INDI"])
    remembered = _pier_server(window, drivers, remembered) or remembered
    if remembered is not None and remembered[0] in drivers:
        driver, server, port = remembered
        if driver_combo is not None:
            driver_combo.setCurrentIndex(drivers.index(driver))
        server_edit.setText(server)
        port_spin.setValue(port)
        return
    if driver_combo is not None:
        driver_combo.setCurrentIndex(0)
    server_edit.set_default()
    port_spin.setValue(_DEFAULT_PORTS.get(drivers[0], _DEFAULT_PORTS["Alpaca"]))


def _pier_server(window, drivers, remembered) -> tuple[str, str, int] | None:
    """The INDI server a plugin runs for the selected Pier (PLUG-250). It takes the place of a remembered server on
    this computer, which may be another Pier's; a remembered Alpaca or remote server is left alone."""
    pier = getattr(window, "_current_pier", None)
    if pier is None or "INDI" not in drivers:
        return None
    if remembered is not None and (remembered[0] != "INDI" or remembered[1] not in ("localhost", "127.0.0.1")):
        return None
    from galileo.observatory import offered_indi_server
    found = offered_indi_server(pier)
    return ("INDI", *found) if found else None


def share_session_connection(window, driver_combo, server_edit, port_spin) -> None:
    """Make an equipment page's Driver/Server/Port the session's shared connection (PROF-140). When the user
    enters a server (or changes the Driver or Port next to one), that connection is remembered for the rest of
    the session and copied straight into every other equipment page whose Server is still the default or empty; pages
    loaded later get it through :func:`apply_session_connection`. Pages with a saved device are not touched.
    Nothing is written to the database: it lasts until Galileo closes."""
    fields = _session_connection_fields(window)
    entry = (driver_combo, server_edit, port_spin)
    fields.append(entry)

    def record(*_args) -> None:
        if getattr(window, "_applying_session_connection", False):
            return
        server = server_edit.text().strip()
        if not server or server_edit.is_default:
            return
        driver = driver_combo.currentText() if driver_combo is not None else "INDI"
        window._session_connection = (driver, server, port_spin.value())
        _fill_empty_pages(window, entry)

    server_edit.editingFinished.connect(record)
    port_spin.valueChanged.connect(record)
    if driver_combo is not None:
        driver_combo.currentTextChanged.connect(record)


def _fill_empty_pages(window, source) -> None:
    from shiboken6 import isValid   # ships with PySide6; drops the fields of pages that have been deleted

    fields = _session_connection_fields(window)
    fields[:] = [f for f in fields if all(w is None or isValid(w) for w in f)]
    window._applying_session_connection = True
    try:
        driver = window._session_connection[0]
        for entry in fields:
            combo = entry[0]
            compatible = combo.findText(driver) >= 0 if combo is not None else driver == "INDI"
            if entry is not source and compatible and (entry[1].is_default or not entry[1].text().strip()):
                apply_session_connection(window, *entry)
    finally:
        window._applying_session_connection = False


def _new_form_layout(parent: QWidget | None = None) -> QFormLayout:
    """QFormLayout with its field growth policy pinned to
    ``AllNonFixedFieldsGrow``. Qt's own default for this policy is
    style-dependent: on macOS it's ``FieldsStayAtSizeHint``, so a field
    widget (e.g. an editable device-select QComboBox) stays at its tiny
    size hint — a few characters wide — instead of filling the row, on
    Mac only. Every QFormLayout with a field meant to fill the row's width
    should be built through this rather than ``QFormLayout()``/``QFormLayout(parent)``
    directly. *parent* matches the ``QFormLayout(parent)`` form used to set a
    QGroupBox's layout in one call."""
    form = QFormLayout(parent) if parent is not None else QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def apply_filter_focus_offset(window, from_filter: str | None, to_filter: str) -> None:
    """Move the connected focuser by the delta between *to_filter* and
    *from_filter*'s saved offsets (Focus screen's Filter Offsets dialog,
    FOC-060), so a filter change made directly by the user — the Filter
    Wheel page's Change button, the Imaging page's Filter selector — doesn't
    lose focus without needing a full autofocus run.

    The move runs on a worker thread, registered as the Pier's filter change in
    progress so that a capture waits for the focuser to stop.

    A no-op if there's no focuser connected, no Pier selected, either filter has
    no measured offset, or *from_filter* is unknown (nothing to compare
    against) or unchanged."""
    if not from_filter or from_filter == to_filter or window._current_pier is None:
        return
    get_focuser = (window._device_pages.get("focuser") or {}).get("get_adapter")
    focuser = get_focuser() if get_focuser is not None else None
    if focuser is None:
        return
    from galileo.observatory import get_autofocus_params, get_filter_offset_steps, use_filter_offsets
    if not use_filter_offsets(window._current_pier):
        return
    offsets = get_filter_offset_steps(window._current_pier)
    if from_filter not in offsets or to_filter not in offsets:
        return
    from galileo.autofocus import AutofocusService
    from galileo.current_object import pier_key
    params = get_autofocus_params(window._current_pier)
    service = AutofocusService(
        focuser=focuser, backlash_compensation=params.backlash_compensation, filter_offsets=offsets,
        step_size=params.step_size, settle_s=params.settle_s)

    def move() -> None:
        import asyncio
        try:
            with _offset_move_lock:         # two quick filter changes must not both start from the same position
                service._current_position = int(getattr(focuser, "position", 0))
                asyncio.run(service.apply_filter_offset(from_filter, to_filter))
        except Exception:
            logger.exception("Could not apply filter focus offset (%s -> %s)", from_filter, to_filter)
            return
        logger.info("Filter focus offset applied: %s -> %s.", from_filter, to_filter)

    from PySide6.QtCore import Qt

    from ._threads import _CallThread
    key = pier_key(window._current_pier)
    thread = _CallThread(move, window._window)

    def done(_result) -> None:
        if window._imaging_filter_threads.get(key) is thread:
            window._imaging_filter_threads.pop(key)

    thread.done.connect(done, Qt.ConnectionType.QueuedConnection)
    window._imaging_filter_threads[key] = thread
    thread.start()


def _when_visible(page, refresh):
    """Wrap a status-poll callback so it only runs while ``page`` is on
    screen. The device pages poll their hardware on a timer, and each poll is
    a blocking call on the UI thread; polling a page nobody is looking at
    only makes the visible one sluggish."""
    def tick() -> None:
        if page.isVisible():
            refresh()
    return tick


def make_startup_order_spin():
    """The "Startup Sequence" field of an equipment record (EQP-100)."""
    from PySide6.QtWidgets import QSpinBox

    from galileo.observatory import DEFAULT_STARTUP_ORDER, STARTUP_ORDER_MAX, STARTUP_ORDER_MIN

    spin = QSpinBox()
    spin.setRange(STARTUP_ORDER_MIN, STARTUP_ORDER_MAX)
    spin.setValue(DEFAULT_STARTUP_ORDER)
    spin.setToolTip(f"The order devices are connected in: {STARTUP_ORDER_MIN} connects first, "
                    f"{STARTUP_ORDER_MAX} last. Give a power or USB hub a lower number than what is plugged into it.")
    spin.setProperty("helpKey", "startup sequence")
    return spin


def add_startup_order(row):
    """Add the "Startup Sequence" field to the end of a device row; returns its spin box."""
    from PySide6.QtWidgets import QLabel

    spin = make_startup_order_spin()
    row.addWidget(QLabel("Startup Sequence"))
    row.addWidget(spin)
    return spin


def add_delete_button(window, footer_row, cat_id: str, label: str, state_ref) -> None:
    """Put a Delete button at the right of an Equipment page's footer *footer_row*.

    It disconnects the page's device(s), forgets every saved configuration for
    *cat_id* on the current Pier, then reloads the page so it shows blank
    defaults — the same outcome as the Weather page's Delete. *state_ref* is a
    callable returning the page's state dict, because pages register it (with
    its ``reload``/``disconnect`` hooks) only after their footer is built.
    """
    from PySide6.QtWidgets import QMessageBox, QPushButton

    from ._autosave import Autosave

    btn = QPushButton("Delete")
    btn.setToolTip(f"Disconnect this {label.lower()} and forget its saved settings on the selected Pier.")
    footer_row.insertWidget(1, btn)  # after the stretch

    def _delete() -> None:
        pier = window._current_pier
        if pier is None:
            QMessageBox.warning(window._window, "No Pier selected", "Select a Pier first.")
            return
        if QMessageBox.question(
            window._window, f"Delete {label.lower()}",
            f"Disconnect this {label.lower()} and delete its saved settings for Pier {pier.name!r}?",
        ) != QMessageBox.StandardButton.Yes:
            return
        state = state_ref() or {}
        try:
            disconnect = state.get("disconnect")
            if disconnect is not None:
                disconnect()
            from galileo.observatory import delete_device_config, list_device_config_slots
            for slot in list_device_config_slots(pier, cat_id) or ["primary"]:
                delete_device_config(pier, cat_id, slot=slot)
            reload_page = state.get("reload")
            if reload_page is not None:
                # A page with nothing saved refills Driver/Server/Port from the session's shared
                # connection (PROF-140), which would make Delete look like it did nothing; hide it
                # for this reload so the page really comes back blank, then restore it for other pages.
                remembered = getattr(window, "_session_connection", None)
                window._session_connection = None
                try:
                    reload_page()
                finally:
                    window._session_connection = remembered
            # The cleared page is not an edit: don't let auto-save write it back.
            page = btn.parentWidget()
            while page is not None and not page.findChildren(Autosave):
                page = page.parentWidget()
            if page is not None:
                for autosave in page.findChildren(Autosave):
                    autosave.resync()
            sync_connect = state.get("sync_connect")
            if sync_connect is not None:
                sync_connect()
        except Exception:
            logger.exception("Could not delete %s settings for Pier %r", cat_id, pier.name)
            QMessageBox.warning(window._window, f"Delete {label.lower()}", f"Could not delete the {label.lower()}.")
            return
        logger.info("Deleted %s settings for Pier %r", cat_id, pier.name)
        window._window.statusBar().showMessage(f"Deleted {label.lower()} settings for Pier {pier.name!r}.", 4000)

    btn.clicked.connect(lambda _checked=False: _delete())
