# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Window shell: construction, top bar container, primary nav sidebar, menu actions, and the generic submenu/placeholder page builders."""

from __future__ import annotations

from galileo.ui.later import call_later
from galileo.ui.processing_page import ProcessingSettingsPage
from galileo.ui.qt_helpers import need
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, cast

from ._common import _NEW_OBSERVATORY_LABEL, _MANUAL_URL, PRIMARY_SECTIONS, OPTIONS_ITEMS, OPTIONS_SECTION, PLANNING_ITEMS, SCIENCE_ITEMS, _HAS_QT, QWidget
from ._widgets import _NavColumn
from galileo import community, features
from galileo.ui.help import SCREEN_PROPERTY, HelpController, tag_help_screen
from galileo.ui import fonts
if _HAS_QT:
    from galileo.ui.screen_fit import ElidedComboBox, PageStack, install_screen_fit, scroll_sidebar, scroll_when_too_small, size_to_current_page

logger = logging.getLogger(__name__)

_PAYPAL_URL = ("https://www.paypal.com/donate/?business=gord.tulloch%40gmail.com"
               "&amp;no_recurring=0&amp;item_name=Support+Starseekers.ca&amp;currency_code=USD")

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState
    from galileo.planning.sky_atlas import SkyAtlas
    from ._threads import _ThumbnailPackThread


# Primary sections whose first show is slow enough to warrant the progress panel: id -> label.
_SLOW_SECTIONS = {"planning": "Planning (computing tonight's sky)"}


class AppWindowCoreMixin:
    def __init__(self) -> None:
        if not _HAS_QT:
            return

        fonts.load()    # before anything is styled
        from galileo.ui.theme import ThemeManager
        self._theme = ThemeManager()
        self._nav_columns: list[_NavColumn] = []
        self._observatories: dict[str, object] = {}
        self._current_observatory = None
        self._current_pier = None
        self._device_pages: dict[str, dict] = {}
        # One ObservatoryScheduler per Pier, shared by Planning > Sessions (Schedule/Run/Deschedule)
        # and Planning > Schedule (the timeline view) — both must see the same jobs.
        self._schedulers: dict[str, object] = {}
        # Camera connections, keyed by Pier so two Piers can each have their own
        # connected (and possibly capturing) camera at once — see _camera_backends
        # property below. Slot label ("primary camera", "camera 2", ...) -> adapter,
        # per Pier key.
        self._camera_backends_by_pier: dict = {}
        # Per-Pier ImagingService instances and their in-flight capture threads —
        # see _imaging_page.py's _current_service()/_current_capture_thread(). One
        # ImagingService per Pier so two Piers can capture at once without their
        # mutable state (stop_requested, library_ids, current_frame, ...) colliding.
        self._imaging_services: dict = {}
        self._imaging_capture_threads: dict = {}
        self._imaging_filter_threads: dict = {}
        self._flats_threads: dict = {}
        self._darks_threads: dict = {}
        # The modeless Darks/Flats Assistant dialogs, {("darks"|"flats", pier key): dialog}, and the
        # Imaging page buttons that reopen them — see _assistant_dialog.py.
        self._assistant_dialogs: dict = {}
        self._assistant_buttons: dict = {}
        self._thumbnail_pack_worker: _ThumbnailPackThread | None = None
        # A single persistent SkyAtlas instance, lazily created — see _shared_sky_atlas().
        self._sky_atlas: SkyAtlas | None = None
        # Where each Pier's telescope is pointing, for the Star Atlas reticles (SKYMAP-090):
        # {pier key: {"ra_deg", "dec_deg", "slewing"}}, refreshed by polling the connected mount.
        self._pier_pointing: dict = {}
        self._pier_poll_threads: dict = {}
        self._tracking_threads: dict = {}     # per-Pier: waits for a slew to end, then starts tracking (EQP-MNT-050)
        # Per-Observatory weather-reading trend history for the Safety Monitor
        # screen's graphs (EQP-SAFE-020): {observatory id: [(unix timestamp,
        # readings dict), ...]}, capped in _weather_page.py's _record_reading.
        # Populated whenever either the Weather or Safety Monitor page polls
        # the connected weather station while it is the one on screen.
        self._weather_history_by_observatory: dict = {}
        self._current_primary_section = "dashboard"
        self._active_camera_slot: str = "primary"
        self._active_optics_position: int = 0

        from galileo.ui.startup_progress import report as _progress, single_line
        _progress("Discovering plugins")
        from galileo.plugins import PluginManager
        self._plugin_manager = PluginManager()
        self._plugin_manager.initialize_from_disk()

        with single_line("Building user interface"):       # one splash line for all of it (NOTE-090)
            self._build_window()

    def _build_window(self) -> None:
        """The main window, its top bar, screens and theme."""
        from PySide6.QtWidgets import QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QStatusBar
        from galileo import __version__
        self._window = QMainWindow()
        from galileo.ui import connect_progress
        connect_progress.install(self._window)
        self._window.setWindowTitle(f"Galileo {__version__}")
        self._window.resize(1400, 900)
        cast("AppWindowState", self)._install_quit_dialog_hook()
        self._help = HelpController(self._window, _MANUAL_URL)

        # Event notices float over the top-right of the window (NOTE-010); they replace the per-screen log panes.
        from galileo.ui.notice_toast import install_notice_toasts
        from galileo.ui.theme import Theme
        self._notice_toasts = install_notice_toasts(
            self._window, lambda: self._theme.palette(), lambda: self._theme.current_theme == Theme.RED,
            cast("AppWindowState", self)._notice_pier_names)

        # Set up before the Equipment page is built below, since building it
        # can immediately show a camera auto-connect result there.
        status_bar = QStatusBar()
        status_bar.setObjectName("StatusBar")
        status_bar.showMessage("Galileo ready — no equipment connected")
        self._window.setStatusBar(status_bar)
        from galileo.ui.thumbnail_progress import ThumbnailProgress
        ThumbnailProgress(status_bar)        # shows itself while a plugin works on thumbnails (PLUG-270)

        central = QWidget()
        central.setObjectName("ContentArea")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(cast("AppWindowState", self)._build_top_bar())

        body = QWidget()
        root = QHBoxLayout(body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._primary_stack, primary_sidebar = cast("AppWindowState", self)._build_primary_nav()
        self._primary_nav = primary_sidebar
        cast("AppWindowState", self)._apply_horizon()     # the top bar picked the Observatory before the pages existed
        # Sidebar and pages scroll separately, so a tall sidebar never scrolls the page on a short screen.
        root.addWidget(scroll_sidebar(primary_sidebar))
        size_to_current_page(self._primary_stack)
        root.addWidget(scroll_when_too_small(self._primary_stack), 1)
        outer.addWidget(body, 1)

        self._window.setCentralWidget(central)
        install_screen_fit(self._window)
        self._plugin_manager.site_provider = cast("AppWindowState", self)._plugin_site_location
        self._plugin_manager.pier_provider = cast("AppWindowState", self)._plugin_current_pier
        cast("AppWindowState", self)._build_plugin_docks()
        self._plugin_manager.add_change_listener(cast("AppWindowState", self)._on_plugins_changed)

        self._theme.set_theme(self._theme.current_theme)  # applies the stylesheet

    @property
    def _camera_backends(self: AppWindowState) -> dict:
        """The currently-selected Pier's own camera-adapter dict (slot label ->
        adapter), created on first use. Every reader/writer elsewhere just treats
        this as "the" dict, but each Pier gets its own — so connecting Pier B's
        camera never disturbs Pier A's, and switching back to a Pier with a live
        (possibly capturing) camera finds it exactly as it left it."""
        from galileo.current_object import pier_key
        return self._camera_backends_by_pier.setdefault(pier_key(self._current_pier), {})

    @property
    def _imaging_service(self: AppWindowState):
        """The currently-selected Pier's own ImagingService, created (with no
        camera set yet) on first use — so this is always available, including
        for a Pier selected by setting self._current_pier directly rather than
        through a full Pier switch. The real per-Pier storage is
        self._imaging_services; see _imaging_page.py's _current_service(), which
        also fills in the currently selected camera backend when it creates one
        during page-build or a real Pier switch."""
        from galileo.current_object import pier_key
        from galileo.ui.imaging import ImagingService
        key = pier_key(self._current_pier)
        svc = self._imaging_services.get(key)
        if svc is None:
            svc = self._imaging_services[key] = ImagingService()
        return svc

    def show(self: AppWindowState) -> None:
        if _HAS_QT and hasattr(self, "_window"):
            self._window.showMaximized()

    def show_hidden_until_painted(self: AppWindowState) -> None:
        """Map the window fully transparent with a dark backing, so the platform's white default never flashes.

        Pair with :meth:`reveal`, which fades it in once Qt has painted it (the splash stays up meanwhile).
        """
        if not (_HAS_QT and hasattr(self, "_window")):
            return
        from PySide6.QtGui import QColor, QPalette
        window = self._window
        pal = window.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(20, 24, 32))
        window.setPalette(pal)
        window.setAutoFillBackground(True)
        window.setWindowOpacity(0.0)
        window.showMaximized()

    def reveal(self: AppWindowState) -> None:
        """Make a window shown by :meth:`show_hidden_until_painted` visible."""
        if _HAS_QT and hasattr(self, "_window"):
            self._window.setWindowOpacity(1.0)

    def _build_top_bar(self: AppWindowState) -> QWidget:
        from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QCheckBox
        from PySide6.QtCore import QTimer

        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(fonts.taller(42))
        self._top_bar = bar
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 4, 14, 4)
        layout.setSpacing(8)

        layout.addWidget(QLabel("Observatory:"))
        self._observatory_combo = ElidedComboBox()
        self._observatory_combo.addItem(_NEW_OBSERVATORY_LABEL)
        self._observatory_combo.activated.connect(self._on_observatory_activated)
        layout.addWidget(self._observatory_combo)

        self._observatory_edit_btn = QPushButton("✎")
        self._observatory_edit_btn.setFixedWidth(26)
        self._observatory_edit_btn.setEnabled(False)
        self._observatory_edit_btn.setStyleSheet("QPushButton { padding: 0px; } QPushButton:disabled { color: #888888; }")
        self._observatory_edit_btn.setToolTip("Edit this Observatory")
        self._observatory_edit_btn.clicked.connect(self._on_edit_observatory_clicked)
        layout.addWidget(self._observatory_edit_btn)

        self._observatory_delete_btn = QPushButton("X")
        self._observatory_delete_btn.setFixedWidth(26)
        self._observatory_delete_btn.setEnabled(False)
        self._observatory_delete_btn.setStyleSheet(
            "QPushButton { color: #e74c3c; font-weight: bold; padding: 0px; } "
            "QPushButton:disabled { color: #888888; }"
        )
        self._observatory_delete_btn.setToolTip("Delete this Observatory and every Pier under it")
        self._observatory_delete_btn.clicked.connect(self._on_delete_observatory_clicked)
        layout.addWidget(self._observatory_delete_btn)

        layout.addSpacing(16)

        self._pier_label = QLabel("Pier:")
        layout.addWidget(self._pier_label)
        self._pier_combo = ElidedComboBox()
        self._pier_combo.setEnabled(False)
        self._pier_combo.activated.connect(self._on_pier_activated)
        layout.addWidget(self._pier_combo)

        self._pier_edit_btn = QPushButton("✎")
        self._pier_edit_btn.setFixedWidth(26)
        self._pier_edit_btn.setEnabled(False)
        self._pier_edit_btn.setStyleSheet("QPushButton { padding: 0px; } QPushButton:disabled { color: #888888; }")
        self._pier_edit_btn.setToolTip("Rename this Pier")
        self._pier_edit_btn.clicked.connect(self._on_edit_pier_clicked)
        layout.addWidget(self._pier_edit_btn)

        self._pier_delete_btn = QPushButton("X")
        self._pier_delete_btn.setFixedWidth(26)
        self._pier_delete_btn.setEnabled(False)
        self._pier_delete_btn.setStyleSheet(
            "QPushButton { color: #e74c3c; font-weight: bold; padding: 0px; } "
            "QPushButton:disabled { color: #888888; }"
        )
        self._pier_delete_btn.setToolTip("Delete this Pier")
        self._pier_delete_btn.clicked.connect(self._on_delete_pier_clicked)
        layout.addWidget(self._pier_delete_btn)

        # Whether this Pier's configured devices should auto-connect when
        # Galileo starts, instead of every Pier always doing so — with it
        # unchecked, the Connect/Disconnect button lets the user bring the
        # Pier's devices up (or down) by hand instead.
        self._pier_connect_startup_check = QCheckBox("Connect on Startup")
        self._pier_connect_startup_check.setEnabled(False)
        self._pier_connect_startup_check.setToolTip(
            "Automatically connect this Pier's configured devices when Galileo starts."
        )
        self._pier_connect_startup_check.toggled.connect(self._on_pier_connect_startup_toggled)
        layout.addWidget(self._pier_connect_startup_check)

        self._pier_connect_btn = QPushButton("Connect")
        self._pier_connect_btn.setEnabled(False)
        self._pier_connect_btn.setToolTip("Connect every configured device for this Pier.")
        self._pier_connect_btn.clicked.connect(self._on_pier_connect_clicked)
        layout.addWidget(self._pier_connect_btn)

        self._pier_autoconfigure_btn = QPushButton("AutoConfigure")
        self._pier_autoconfigure_btn.setEnabled(False)
        self._pier_autoconfigure_btn.setToolTip(
            "Find this Pier's equipment on an INDI or Alpaca server, then save and connect it.")
        self._pier_autoconfigure_btn.clicked.connect(self._on_autoconfigure_clicked)
        layout.addWidget(self._pier_autoconfigure_btn)

        layout.addSpacing(16)

        # Which of the selected Pier's optical tubes (defined on the Equipment >
        # Optics page) this screen is working with. Only shown on the screens
        # that depend on the optics — Imaging and Solve — see _OPTICS_SECTIONS.
        self._optics_label = QLabel("Optics:")
        self._optics_label.setVisible(False)
        layout.addWidget(self._optics_label)
        self._optics_combo = ElidedComboBox()
        self._optics_combo.setVisible(False)
        self._optics_combo.activated.connect(self._on_optics_activated)
        layout.addWidget(self._optics_combo)

        layout.addSpacing(16)

        # Only shown on the screens that capture frames — Imaging and Solve —
        # and only when the selected Pier has more than one configured camera
        # (e.g. a Seestar S30 Pro's primary + wide-field second camera) — with
        # a single camera there's nothing to choose between, so it stays out
        # of the way.
        self._camera_label = QLabel("Camera:")
        self._camera_label.setVisible(False)
        layout.addWidget(self._camera_label)
        self._camera_combo = ElidedComboBox()
        self._camera_combo.setVisible(False)
        self._camera_combo.activated.connect(self._on_camera_activated)
        layout.addWidget(self._camera_combo)

        layout.addStretch(1)

        # The selected Pier's current object (IMG-140): whatever was last picked in the Star Atlas.
        self._current_object_label = QLabel()
        self._current_object_label.setObjectName("CurrentObjectLabel")
        self._current_object_label.setMinimumWidth(1)   # clipped rather than widening the window
        self._current_object_label.setToolTip(
            "The current object of this Pier, set by selecting an item in the Star Atlas. Captured frames "
            "are named after it, and Solve's Slew to Target slews to it.")
        layout.addWidget(self._current_object_label)
        self._refresh_current_object()

        self._load_observatories()

        # Keeps the Connect/Disconnect button's label in sync with whatever
        # connected (or dropped) a device outside the top bar -- a per-panel
        # Connect click, a Save-triggered auto-connect, or a Pier switch.
        pier_connect_timer = QTimer(self._window)
        pier_connect_timer.timeout.connect(self._refresh_pier_connect_controls)
        pier_connect_timer.start(2000)

        return bar

    def _build_primary_nav(self: AppWindowState):
        from galileo.ui.startup_progress import report, single_line
        from galileo.ui import stall_monitor
        from galileo.ui.theme import BackgroundStack
        stack = BackgroundStack(self._theme)   # paints assets/images/background.jpg behind the pages
        stack.setObjectName("PrimaryStack")

        _pm = getattr(self, "_plugin_manager", None)
        _has_science = self._science_page_content()[2]

        page_builders = {
            "equipment": self._build_equipment_page,
            "star_atlas": self._build_star_atlas_page,
            "planning": lambda: self._build_submenu_page(
                [i for i in PLANNING_ITEMS if features.is_screen_enabled(i[0])], {"whats_up": self._build_whats_up_page,
                                  "search": self._build_sky_atlas_page,
                                  "targets": lambda: self._build_sky_atlas_page(saved_mode=True),
                                  "sessions": self._build_sessions_page,
                                  "schedule": self._build_schedule_page,
                                  "history": self._build_history_page}, help_prefix="planning"),
            "science": self._build_science_page,
            "library": self._build_library_page,
            "imaging": self._build_imaging_page,
            "guiding": self._build_guider_page,
            "focus": self._build_focus_page,
            "solve": self._build_solve_page,
            "dashboard": self._build_dashboard_page,
        }

        # Plugins that declared panel_level = "top" get their own sidebar icon (PLUG-130).
        top_sections = self._register_plugin_top_sections(page_builders)

        with single_line("Building screens…"):      # one splash line for all of them (NOTE-090)
            pages: dict[str, QWidget] = {}
            self._primary_pages = pages
            self._science_nav = None
            for section_id, label, _icon_name in [*PRIMARY_SECTIONS, *top_sections]:
                report(f"Building {label} screen")
                builder = page_builders.get(section_id)
                page = builder() if builder else self._build_placeholder_page(label)
                tag_help_screen(page, section_id)
                pages[section_id] = page
                stack.addWidget(page)
                if section_id == "science":
                    self._science_nav = getattr(page, "_secondary_nav", None)
            self._plugin_top_built = dict(self._plugin_top_plugins)

            option_builders: dict[str, Callable[[], QWidget]] = {
                item_id: (lambda label=label: self._build_placeholder_page(f"{label} settings"))
                for item_id, label, _icon in OPTIONS_ITEMS
            }
            option_builders["general"] = self._build_general_settings_page
            option_builders["processing"] = ProcessingSettingsPage
            option_builders["library"] = self._build_library_settings_page
            option_builders["star_atlas"] = self._build_star_atlas_settings_page
            option_builders["planning"] = self._build_planning_settings_page
            option_builders["imaging"] = self._build_imaging_settings_page
            option_builders["focus"] = self._build_focus_settings_page
            option_builders["solve"] = self._build_solve_settings_page
            option_builders["equipment"] = self._build_equipment_settings_page
            option_builders["guiding"] = self._build_guiding_settings_page
            option_builders["science"] = self._build_science_settings_page
            option_builders["notifications"] = self._build_notifications_settings_page
            option_builders["connect_link"] = self._build_connect_link_settings_page
            option_builders["connect_link_outreach"] = self._build_outreach_settings_page
            option_builders["plugins"] = self._build_plugins_settings_page
            # Plugins that offer an options page (PLUG-170) get an item after Plugins.
            options_items = [item for item in OPTIONS_ITEMS if features.is_screen_enabled(item[0])]
            # Option items and the plugin instance each was built from, so a live install, update or
            # removal (PLUG-190) only touches what changed.
            self._plugin_options_built: dict[str, Any] = {}
            if _pm is not None:
                for _op in _pm.get_ui_registry().get_options_plugins():
                    _oid = f"plugin.{_op.name}"
                    options_items.append((_oid, _op.options_label, "plugins"))
                    option_builders[_oid] = (
                        lambda _p=_op: self._build_plugin_options_page(_p)
                    )
                    self._plugin_options_built[_oid] = _op
            report("Building Options screens")
            options_page = self._build_submenu_page(options_items, option_builders, help_prefix="options")
            tag_help_screen(options_page, "options")
            self._options_page = options_page
            # A plugin's options page is reached from the gear on its tile under Options > Plugins, not
            # from this menu, which would otherwise fill up with one item per plugin.
            for _oid in self._plugin_options_built:
                options_page._secondary_nav.hide_item(_oid)
            pages[OPTIONS_SECTION[0]] = options_page
            stack.addWidget(options_page)

        def _on_section_selected(section_id: str) -> None:
            self._current_primary_section = section_id
            stall_monitor.note(f"switched to {section_id}")
            # Planning computes the night's day/night bands and starts forecast fetches as it is shown, which
            # takes a noticeable moment: show the same progress panel as a Pier switch.
            from contextlib import nullcontext
            from galileo.ui import startup_progress
            slow = section_id in _SLOW_SECTIONS and bool(self._window.isVisible())
            with (startup_progress.transient_progress(1) if slow else nullcontext(False)):
                if slow:
                    startup_progress.report(f"Opening {_SLOW_SECTIONS[section_id]}")
                stack.setCurrentWidget(pages[section_id])
            # The library is about the whole catalog, not any one Pier's equipment.
            for widget in (self._pier_label, self._pier_combo, self._pier_edit_btn, self._pier_delete_btn,
                           self._pier_connect_startup_check, self._pier_connect_btn, self._pier_autoconfigure_btn):
                widget.setVisible(section_id != "library")
            self._refresh_optics_combo()
            self._refresh_camera_combo()
            self._refresh_imaging_filters()
            self._refresh_dark_availability()

        # Equipment is a one-time-per-session setup step rather than a screen
        # you switch to and from while working, so it's pinned at the bottom
        # of the sidebar next to Options instead of sitting among the
        # screens above the stretch.
        equipment_section = next(s for s in PRIMARY_SECTIONS if s[0] == "equipment")
        sidebar_items = [s for s in PRIMARY_SECTIONS if s[0] != "equipment"] + top_sections
        sidebar = _NavColumn(
            object_name="Sidebar",
            button_object_name="NavButton",
            items=sidebar_items,
            bottom_items=[equipment_section, OPTIONS_SECTION],
            icon_size=26,
            button_min_height=64,
            accent=self._theme.accent_color,
            dim_color=self._theme.palette()["text_dim"],
            on_select=_on_section_selected,
            power_action=self._request_quit,
            utility_actions=[
                ("theme", "Cycle theme (light / dark / red night-vision)", self._toggle_theme),
                ("help", "Help — F1 for this screen, Shift+F1 then click a control for help on it",
                 self._help.help_for_screen),
                ("manual", "Open online manual", self._open_manual),
                ("community", "Community & support — ask a question, report a problem, suggest a feature",
                 self._show_community_menu),
                ("log", "View Log — this run's log file, with level filter and search", self._show_log_viewer),
                ("about", "About Galileo", self._show_about),
            ],
            initial_selection="dashboard",
        )
        self._nav_columns.append(sidebar)
        if not _has_science:
            sidebar.hide_item("science")
            options_page._secondary_nav.hide_item("science")
        stack.setCurrentWidget(pages["dashboard"])
        self._primary_stack_widget = stack
        return stack, sidebar

    def _science_page_content(self: AppWindowState) -> tuple[list, dict, bool]:
        """``(items, builders, has_science)`` for the Science submenu: the plugin panels placed
        there (PLUG-070), since Science has no content of its own."""
        pm = getattr(self, "_plugin_manager", None)
        plugin_items: list[tuple[str, str, str]] = []
        builders: dict = {}
        primary_labels: set[str] = set()
        if pm is not None:
            for panel in pm.get_ui_registry().get_science_panels():
                sid = panel.plugin.name
                builders[sid] = lambda _p=panel.plugin, _lbl=panel.label: self._build_plugin_page(_p, _lbl)
                plugin_items.append((sid, panel.label, "plugins"))
                if panel.level in ("primary", "science"):
                    primary_labels.add(panel.label)
        # Drop SCIENCE_ITEMS stubs whose labels a plugin panel already provides, so installing
        # a plugin doesn't create a duplicate entry alongside the static stub.
        items = [item for item in SCIENCE_ITEMS if item[1] not in primary_labels] + plugin_items
        return items, builders, bool(items)

    def _build_science_page(self: AppWindowState) -> QWidget:
        items, builders, has_science = self._science_page_content()
        if has_science:
            return self._build_submenu_page(items, builders, help_prefix="science")
        return self._build_placeholder_page("Science", "Install a science plugin under Options > Plugins.")

    def _register_plugin_top_sections(self: AppWindowState, page_builders: dict) -> list[tuple[str, str, str]]:
        """One ``(section_id, label, icon_name)`` per plugin with ``panel_level = "top"`` (PLUG-130).
        Adds each page builder to *page_builders* and the plugin's icon painter to the icon set."""
        from galileo.ui import icons
        pm = getattr(self, "_plugin_manager", None)
        # section id -> the plugin instance its sidebar entry was built from
        self._plugin_top_plugins: dict[str, Any] = {}
        if pm is None:
            return []
        sections: list[tuple[str, str, str]] = []
        for panel in pm.get_ui_registry().get_top_level_panels():
            plugin = panel.plugin
            section_id = f"plugin.{plugin.name}"
            icon_name = "plugins"
            try:
                painter_fn = plugin.panel_icon_painter()
            except Exception:
                logger.exception("Plugin %r icon painter failed; using the generic icon", plugin.name)
                painter_fn = None
            if painter_fn is not None:
                icon_name = section_id
                icons.ICONS[icon_name] = painter_fn
            page_builders[section_id] = lambda _p=plugin, _l=panel.label: self._build_plugin_page(_p, _l)
            sections.append((section_id, panel.label, icon_name))
            self._plugin_top_plugins[section_id] = plugin
        return sections

    # --- Live plugin changes (PLUG-190) -----------------------------------

    def _on_plugins_changed(self: AppWindowState) -> None:
        """A plugin was installed, updated or removed: bring the sidebar, Science and Options
        menus and the dock panes in line with what is loaded now, without a restart. Deferred to
        the event loop because the Options > Plugins page that triggered it is itself a page
        this may rebuild around."""
        call_later(self._window, 0, self._sync_plugin_ui)

    def _sync_plugin_ui(self: AppWindowState) -> None:
        pm = getattr(self, "_plugin_manager", None)
        if pm is None or getattr(self, "_primary_pages", None) is None:
            return
        for step in (self._sync_science_page, self._sync_plugin_top_sections,
                     self._sync_plugin_options_items, self._sync_plugin_docks,
                     self._sync_plugin_dashboard, self._sync_equipment_panels, self._sync_solver_choices):
            try:
                step()
            except Exception:
                logger.exception("Updating the plugin UI failed in %s", step.__name__)

    def _sync_solver_choices(self: AppWindowState) -> None:
        """Offer the plate-solvers plugins provide now (PLUG-220) on Solve and Options > Solve."""
        solve = self._device_pages.get("solve")
        if solve is not None:
            solve["refresh_solver_modes"]()
        refresh = getattr(self, "_solve_choices_refresh", None)
        if refresh is not None:
            refresh()

    def _sync_science_page(self: AppWindowState) -> None:
        """Rebuild the Science submenu from the panels loaded now (it holds nothing but plugins)."""
        pages = self._primary_pages
        stack = self._primary_stack_widget
        old = pages["science"]
        was_current = stack.currentWidget() is old
        new = self._build_science_page()
        tag_help_screen(new, "science")
        old_nav = getattr(old, "_secondary_nav", None)
        if old_nav in self._nav_columns:
            self._nav_columns.remove(old_nav)
        index = stack.indexOf(old)
        stack.removeWidget(old)
        old.deleteLater()
        stack.insertWidget(index, new)
        pages["science"] = new
        self._science_nav = getattr(new, "_secondary_nav", None)
        if was_current:
            stack.setCurrentWidget(new)

        has_science = self._science_page_content()[2]
        options_nav = self._options_page._secondary_nav
        for nav in (self._primary_nav, options_nav):
            if has_science:
                nav.show_item("science")
            else:
                nav.hide_item("science")
        if not has_science and self._current_primary_section == "science":
            self._primary_nav.select("dashboard")

    def _sync_plugin_top_sections(self: AppWindowState) -> None:
        """Add, replace or remove the sidebar entries of plugins with ``panel_level = "top"``."""
        pages = self._primary_pages
        stack = self._primary_stack_widget
        sidebar = self._primary_nav
        builders: dict = {}
        wanted = {sid: (label, icon) for sid, label, icon in self._register_plugin_top_sections(builders)}
        built = getattr(self, "_plugin_top_built", {})
        current = dict(self._plugin_top_plugins)   # section id -> plugin instance now loaded
        for sid in [s for s in built if s not in wanted or built[s] is not current.get(s)]:
            if self._current_primary_section == sid:
                sidebar.select("dashboard")
            sidebar.remove_item(sid)
            page = pages.pop(sid, None)
            if page is not None:
                stack.removeWidget(page)
                page.deleteLater()
        for sid, (label, icon) in wanted.items():
            if sid in pages:
                continue
            page = builders[sid]()
            tag_help_screen(page, sid)
            pages[sid] = page
            stack.addWidget(page)
            sidebar.add_item(sid, label, icon)
        self._plugin_top_built = current

    def _sync_plugin_options_items(self: AppWindowState) -> None:
        """Add, replace or remove the Options pages plugins offer (PLUG-170)."""
        options = self._options_page
        current = {f"plugin.{p.name}": p for p in self._plugin_manager.get_ui_registry().get_options_plugins()}
        built = self._plugin_options_built
        for oid in [o for o in built if o not in current or built[o] is not current[o]]:
            options._remove_subpage(oid)
        for oid, plugin in current.items():
            if not options._has_subpage(oid):
                options._add_subpage(oid, plugin.options_label, "plugins",
                                     lambda _p=plugin: self._build_plugin_options_page(_p))
                options._secondary_nav.hide_item(oid)   # reached from the gear on its Plugins tile
        self._plugin_options_built = current

    def _plugin_options_id(self: AppWindowState, plugin_name: str) -> str | None:
        """The Options page id (``plugin.<class name>``) of the plugin installed as *plugin_name*, or
        None if it offers none. *plugin_name* is the manifest name Options > Plugins lists, which can
        differ from the plugin class's own ``name`` (``allskycam`` loads ``AllSkyCamPlugin``) and can
        cover several classes. Asks the registry, not ``_plugin_options_built``: a plugin installed
        or reloaded live is in the registry at once, but the menu sync that fills
        ``_plugin_options_built`` is deferred and the Installed tab redraws before it runs."""
        pm = getattr(self, "_plugin_manager", None)
        if pm is None:
            return None
        names = set(pm.class_names(plugin_name)) | {plugin_name}
        for p in pm.get_ui_registry().get_options_plugins():
            if p.name in names:
                return f"plugin.{p.name}"
        return None

    def _plugin_has_options(self: AppWindowState, plugin_name: str) -> bool:
        """Whether the plugin offers an Options page (so its Plugins tile gets a gear)."""
        return self._plugin_options_id(plugin_name) is not None

    def _open_plugin_options(self: AppWindowState, plugin_name: str) -> None:
        """Jump to a plugin's options page (the gear on its tile under Options > Plugins)."""
        oid = self._plugin_options_id(plugin_name)
        if oid is None:
            return
        if not self._options_page._has_subpage(oid):
            self._sync_plugin_options_items()   # a live install whose deferred sync has not run yet
        self._primary_nav.select(OPTIONS_SECTION[0])
        self._options_page._secondary_nav.select(oid)

    def _sync_plugin_docks(self: AppWindowState) -> None:
        """Create the dock panes of newly loaded plugins and delete those of plugins that went."""
        docks = getattr(self, "_plugin_docks", None)
        if docks is None:
            return
        live = {p.name: p for p in self._plugin_manager.get_ui_registry().get_dock_plugins()}
        for name in [n for n, d in docks.items() if live.get(n) is not self._plugin_dock_owners.get(n)]:
            dock = docks.pop(name)
            self._plugin_dock_owners.pop(name, None)
            self._window.removeDockWidget(dock)
            dock.deleteLater()
        self._build_plugin_docks()

    def _sync_plugin_dashboard(self: AppWindowState) -> None:
        sync = (getattr(self, "_device_pages", {}).get("dashboard") or {}).get("sync_plugins")
        if sync is not None:
            sync()

    def _build_plugin_options_page(self: AppWindowState, plugin: Any) -> QWidget:
        """The page a plugin offers under Options (PLUG-170); a placeholder if it fails to build."""
        try:
            page = plugin.build_options_page()
        except Exception:
            logger.exception("Plugin %r options page failed to build", plugin.name)
            page = None
        if page is None:
            return self._build_placeholder_page(plugin.options_label)
        if getattr(plugin, "dashboard_label", ""):
            page = self._with_publish_on_dashboard(plugin, page)
        # Its help is the plugin's own screen file, the same one its main page uses.
        return tag_help_screen(page, f"plugin.{plugin.name}")

    def _with_publish_on_dashboard(self: AppWindowState, plugin: Any, page: QWidget) -> QWidget:
        """Add the "Publish on Dashboard" box (OBS-150) under a plugin's Options page, for a plugin
        that has something to show there. It applies as soon as it is ticked."""
        from PySide6.QtWidgets import QCheckBox, QVBoxLayout

        from galileo.plugins import is_published_on_dashboard, set_published_on_dashboard

        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)
        box = QCheckBox("Publish on Dashboard")
        box.setChecked(is_published_on_dashboard(plugin))
        box.setToolTip(f"Show {plugin.dashboard_label} above the Pier timelines on the Dashboard.")

        def toggled(checked: bool) -> None:
            set_published_on_dashboard(plugin, checked)
            dashboard = (getattr(self, "_device_pages", {}).get("dashboard") or {}).get("sync_plugins")
            if dashboard is not None:
                dashboard()

        box.toggled.connect(toggled)
        layout.addWidget(box)
        layout.addStretch(1)  # keep the box under the plugin's fields, not at the window bottom
        return wrapper

    def _build_plugin_docks(self: AppWindowState) -> None:
        """A QDockWidget per plugin that offers a dock pane (PLUG-140). Each starts closed unless the
        plugin asks otherwise, and the plugin hears about every open/close."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDockWidget
        pm = getattr(self, "_plugin_manager", None)
        if pm is None:
            return
        # Idempotent: also called after a live plugin change (PLUG-190), when only the docks of
        # plugins that are new (or were replaced by a new version) are created.
        if not hasattr(self, "_plugin_docks"):
            self._plugin_docks: dict[str, QDockWidget] = {}
            self._plugin_dock_owners: dict[str, Any] = {}
        for plugin in pm.get_ui_registry().get_dock_plugins():
            if plugin.name in self._plugin_docks:
                continue
            try:
                content = plugin.build_dock_widget()
            except Exception:
                logger.exception("Plugin %r dock pane failed to build", plugin.name)
                continue
            if content is None:
                continue
            dock = QDockWidget(plugin.dock_label, self._window)
            dock.setObjectName(f"PluginDock.{plugin.name}")
            dock.setWidget(content)
            dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
            self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            dock.setVisible(bool(plugin.dock_initially_visible()))

            # visibilityChanged(False) also fires when the whole main window closes or minimises, which
            # is not the user closing the pane -- report whether the dock itself was hidden instead.
            def _on_visibility(_visible: bool, _p=plugin, _dock=dock) -> None:
                try:
                    _p.on_dock_visibility_changed(not _dock.isHidden())
                except Exception:
                    logger.exception("Plugin %r raised in on_dock_visibility_changed", _p.name)

            dock.visibilityChanged.connect(_on_visibility)
            self._plugin_docks[plugin.name] = dock
            self._plugin_dock_owners[plugin.name] = plugin
        pm.dock_controller = self._set_plugin_dock_visible

    def _set_plugin_dock_visible(self: AppWindowState, plugin_name: str, visible: bool) -> None:
        dock = getattr(self, "_plugin_docks", {}).get(plugin_name)
        if dock is not None:
            dock.setVisible(visible)

    def _plugin_site_location(self: AppWindowState):
        """The selected Observatory as an ``ObservingLocation`` for plugins (PLUG-160), or ``None``."""
        obs = getattr(self, "_current_observatory", None)
        if obs is None or getattr(obs, "latitude", None) is None or getattr(obs, "longitude", None) is None:
            return None
        from galileo.planning.visibility import ObservingLocation
        return ObservingLocation(
            name=getattr(obs, "name", ""), latitude=obs.latitude, longitude=obs.longitude,
            elevation_m=getattr(obs, "elevation_m", None) or 0.0,
            timezone=getattr(obs, "timezone", None) or "UTC",
        )

    def _plugin_current_pier(self: AppWindowState):
        """The selected Pier and its optical tubes as a ``PierInfo`` for plugins (PLUG-230), or ``None``."""
        pier = getattr(self, "_current_pier", None)
        if pier is None:
            return None
        from galileo.observatory import list_optical_tubes
        from galileo.plugins import PierInfo, PierTelescope

        obs = getattr(self, "_current_observatory", None)
        return PierInfo(
            name=pier.name, observatory=getattr(obs, "name", "") or "", key=str(pier.id),
            telescopes=tuple(
                PierTelescope(t.name, t.focal_length_mm, t.aperture_mm) for t in list_optical_tubes(pier) if t.name
            ),
        )

    def _request_quit(self: AppWindowState) -> None:
        from PySide6.QtWidgets import QApplication
        self._show_quit_dialog_once()
        need(QApplication.instance()).quit()

    def _show_quit_dialog_once(self: AppWindowState) -> None:
        """Farewell dialog, shown at most once per run however the app is quit."""
        if getattr(self, "_quit_dialog_shown", False):
            return
        self._quit_dialog_shown = True
        self._confirm_quit_dialog()

    def _install_quit_dialog_hook(self: AppWindowState) -> None:
        """Show the farewell dialog when the window's close button is used too."""
        from PySide6.QtCore import QEvent, QObject

        owner = self

        class _CloseWatcher(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Close:
                    owner._show_quit_dialog_once()
                return False

        self._close_watcher = _CloseWatcher(self._window)
        self._window.installEventFilter(self._close_watcher)

    def _toggle_theme(self: AppWindowState) -> None:
        from galileo.ui.theme import Theme
        _CYCLE = {Theme.LIGHT: Theme.DARK, Theme.DARK: Theme.RED, Theme.RED: Theme.LIGHT}
        new_theme = _CYCLE.get(self._theme.current_theme, Theme.LIGHT)
        from contextlib import nullcontext

        from galileo.ui import startup_progress

        # Restyling every screen takes a noticeable moment, so show the same progress splash as a Pier switch.
        window_shown = bool(getattr(self._window, "isVisible", lambda: False)())
        progress = startup_progress.transient_progress(2) if window_shown else nullcontext(False)
        with progress:
            startup_progress.report(f"Switching to the {new_theme.name.title()} theme — redrawing screens")
            self._theme.set_theme(new_theme)
            startup_progress.report("Refreshing icons")
            p = self._theme.palette()
            for column in self._nav_columns:
                column.refresh_icons(dim_color=p["text_dim"], accent=self._theme.accent_color)

    def _open_manual(self: AppWindowState) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(_MANUAL_URL))

    def _show_community_menu(self: AppWindowState) -> None:
        """Pop up the Community & support menu at the pointer (SUP-010)."""
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self._window)
        menu.addAction("Ask the community…", lambda: self._open_url(community.ask_url()))
        menu.addAction("Browse discussions", lambda: self._open_url(community.DISCUSSIONS_URL))
        menu.addAction("Suggest a feature…", lambda: self._open_url(community.idea_url()))
        menu.addSeparator()
        menu.addAction("Report a problem…",
                       lambda: self._open_url(community.report_problem_url(self._help.current_screen_id())))
        menu.exec(QCursor.pos())

    def _open_url(self: AppWindowState, url: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(url))

    def _show_log_viewer(self: AppWindowState) -> None:
        """Open (or raise) the non-modal log viewer window."""
        from galileo.ui.log_viewer import LogViewerDialog
        dialog = getattr(self, "_log_viewer", None)
        if dialog is None:
            dialog = self._log_viewer = LogViewerDialog(self._window)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        dialog.reload()

    def _show_about(self: AppWindowState) -> None:
        self._exec_about_box("About Galileo", farewell=False)

    def _confirm_quit_dialog(self: AppWindowState) -> None:
        """Show the farewell dialog (same layout as About, plus a "Do not show
        this again" checkbox) unless the user has switched it off."""
        from galileo import __version__
        from galileo.settings_store import get_setting
        # The choice is remembered per version: a new release shows the dialog again.
        if get_setting("ui", "hide_quit_dialog_version", "") == __version__:
            return
        self._exec_about_box("Support Us", farewell=True)

    def _exec_about_box(self: AppWindowState, title: str, *, farewell: bool) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QPalette
        from PySide6.QtWidgets import QMessageBox
        accent = self._theme.accent_color
        box = QMessageBox(self._window)
        # Qt's default link colour is dark purple once visited, unreadable on dark themes.
        pal = box.palette()
        pal.setColor(QPalette.ColorRole.Link, QColor(accent))
        pal.setColor(QPalette.ColorRole.LinkVisited, QColor(accent))
        box.setPalette(pal)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.RichText)
        patreon = (f"<a href='https://www.patreon.com/starseekersca' style='color:{accent}'>"
                   f"https://www.patreon.com/starseekersca</a>")
        if farewell:
            # Inline size: the theme stylesheet overrides box.setFont(), so set it in the HTML.
            base = box.font().pointSizeF()
            if base <= 0:
                base = 10.0
            size = base + 4
            box.setText(
                f"<div style='font-size:{size:g}pt'>"
                f"<p>This is a "
                f"<a href='https://starseekers.ca' style='color:{accent}'>Starseekers.ca</a> project, "
                f"providing free open-source software to the amateur astronomer.</p>"
                f"<p>We hope you have enjoyed using this software. If you have found it useful, "
                f"please consider supporting us through our Patreon page at {patreon}.</p>"
                f"<p>One-time contributions can also be made via "
                f"<a href='{_PAYPAL_URL}' style='color:{accent}'>Paypal</a>.</p>"
                f"<p>This application is a labour of love but it costs real money to maintain the "
                f"website, developer licenses, and test equipment. Please support us so we can "
                f"continue developing new software!</p>"
                f"</div>"
            )
        else:
            self._set_about_text(box, accent)
        self._finish_about_box(box, farewell)

    def _set_about_text(self: AppWindowState, box, accent: str) -> None:
        from galileo import __version__
        from galileo.copyright import COPYRIGHT_NOTICE, LICENSE_NOTICE
        intro = "<p>Cross-platform astrophotography imaging suite, built on INDI and ASCOM Alpaca.</p>"
        box.setText(
            f"<h3>Galileo {__version__}</h3>"
            f"{intro}"
            f"<p style='font-size:large'>A <a href='https://starseekers.ca' style='color:{accent}'>Starseekers.ca</a> "
            f"project &mdash; software for the amateur astronomer.</p>"
            f"<p>This application is a labour of love but it costs real money to maintain the "
            f"web site, developer licenses, and test equipment. We welcome your support at our "
            f"Patreon site <a href='https://www.patreon.com/starseekersca' style='color:{accent}'>"
            f"https://www.patreon.com/starseekersca</a></p>"
            f"<p>{COPYRIGHT_NOTICE}<br>{LICENSE_NOTICE}</p>"
            f"<p>Background image: <a href='https://www.nasa.gov' style='color:{accent}'>NASA</a></p>"
        )

    def _finish_about_box(self: AppWindowState, box, farewell: bool) -> None:
        """Add the logo (and, for Support Us, the checkbox beneath it), then run the box."""
        from pathlib import Path
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QSpacerItem
        logo = Path(__file__).resolve().parents[3] / "assets" / "images" / "starseekers.png"
        pixmap = QPixmap(str(logo))
        if not pixmap.isNull():
            box.setIconPixmap(pixmap.scaledToWidth(
                320, Qt.TransformationMode.SmoothTransformation))
        dont_show = None
        if farewell:
            dont_show = QCheckBox("Do not show this again")
            box.setCheckBox(dont_show)
            grid = box.layout()
            if isinstance(grid, QGridLayout):
                # QMessageBox puts the checkbox under the text; move it under the logo.
                grid.removeWidget(dont_show)
                grid.addWidget(dont_show, 2, 0, Qt.AlignmentFlag.AlignHCenter)
                grid.setHorizontalSpacing(60)     # wide gutter between logo and text
                # Centre the text vertically against the logo (which spans rows 0-1).
                text = box.findChild(QLabel, "qt_msgbox_label")
                if text is not None:
                    grid.removeWidget(text)
                    grid.addWidget(text, 0, 1, 2, 1,
                                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                # Slightly wider than natural so the text isn't squeezed into a narrow column.
                width = int(box.sizeHint().width() * 0.9375)
                grid.addItem(QSpacerItem(width, 0), grid.rowCount(), 0, 1, grid.columnCount())
        box.exec()
        if dont_show is not None and dont_show.isChecked():
            from galileo import __version__
            from galileo.settings_store import set_setting
            set_setting("ui", "hide_quit_dialog_version", __version__)

    def _build_submenu_page(
        self: AppWindowState, items: list, builders: dict, help_prefix: str = "",
    ) -> QWidget:
        """A primary section with a secondary icon menu down its left edge
        (the same layout as Equipment): one page per ``(id, label, icon)`` in
        ``items``, built by ``builders[id]`` or, if none is given, a
        placeholder."""
        from PySide6.QtWidgets import QWidget, QHBoxLayout

        page = QWidget()
        page.setObjectName("SubmenuPage")
        if help_prefix == "library":
            page.setProperty("pictureViews", True)   # its trees/text boxes show the background picture (theme.py)
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        stack = PageStack()
        subpages: dict[str, QWidget] = {}

        def build_subpage(item_id: str, label: str, builder) -> QWidget:
            sub = builder() if builder else self._build_placeholder_page(label)
            if help_prefix and sub.property(SCREEN_PROPERTY) is None:   # a page may carry its own help id
                tag_help_screen(sub, f"{help_prefix}.{item_id}")
            subpages[item_id] = sub
            stack.addWidget(sub)
            return sub

        for item_id, label, _icon in items:
            build_subpage(item_id, label, builders.get(item_id))

        secondary = _NavColumn(
            object_name="SecondarySidebar",
            button_object_name="SecondaryNavButton",
            items=items,
            bottom_items=[],
            icon_size=20,
            button_min_height=52,
            accent=self._theme.accent_color,
            dim_color=self._theme.palette()["text_dim"],
            on_select=lambda item_id: stack.setCurrentWidget(subpages[item_id]),
        )
        self._nav_columns.append(secondary)
        page._secondary_nav = secondary
        stack.setCurrentWidget(subpages[items[0][0]])

        def add_subpage(item_id: str, label: str, icon: str, builder) -> None:
            """Add an item and its page after the existing ones (a plugin installed live)."""
            if item_id in subpages:
                return
            build_subpage(item_id, label, builder)
            secondary.add_item(item_id, label, icon)

        def remove_subpage(item_id: str) -> None:
            sub = subpages.pop(item_id, None)
            if sub is None:
                return
            if stack.currentWidget() is sub and subpages:
                first = next(iter(subpages))
                stack.setCurrentWidget(subpages[first])
                if secondary.has_item(first):
                    secondary.select(first)
            secondary.remove_item(item_id)
            stack.removeWidget(sub)
            sub.deleteLater()

        size_to_current_page(stack)   # a tall subpage must not make the short ones scroll
        page._add_subpage = add_subpage
        page._remove_subpage = remove_subpage
        page._has_subpage = lambda item_id: item_id in subpages

        layout.addWidget(scroll_sidebar(secondary))
        layout.addWidget(stack, 1)
        return page

    def _build_plugin_page(self: AppWindowState, plugin, label: str) -> QWidget:
        """Build one plugin's panel, isolating a faulty plugin from the rest of
        the app (PLUG-040, ARCH-060). ``build_page()`` runs arbitrary
        third-party code — and, being imported lazily, can still raise
        ImportError/SyntaxError here long after the plugin loaded cleanly — so a
        failure must leave Galileo startable rather than aborting nav construction."""
        try:
            return plugin.build_page() or self._build_placeholder_page(label)
        except Exception:
            logger.exception("Plugin panel %r failed to build", label)
            return self._build_placeholder_page(
                label,
                "This plugin panel failed to load — see the log for details. "
                "Reinstall or remove the plugin in Options › Plugins.",
            )

    def _build_general_settings_page(self: AppWindowState) -> QWidget:
        """Options > General: settings for the application as a whole (UI-040)."""
        from ._autosave import Debounce
        from PySide6.QtWidgets import (
            QFormLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget,
        )

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("General")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        size_spin = QSpinBox()
        size_spin.setRange(fonts.MINIMUM, fonts.MAXIMUM)
        size_spin.setSuffix(" pt")
        size_spin.setValue(fonts.size())
        size_spin.setToolTip("The size of Galileo's text (UI-040).")
        form.addRow("Font size", size_spin)
        from galileo import annotate
        annotation_spin = QSpinBox()
        annotation_spin.setRange(annotate.MIN_LABEL_SIZE, annotate.MAX_LABEL_SIZE)
        annotation_spin.setSuffix(" px")
        annotation_spin.setValue(annotate.label_size())
        annotation_spin.setToolTip("The size of the Annotate and Photometry labels on the Imaging screen (IMG-280).")
        form.addRow("Annotation text size", annotation_spin)
        annotation_spin.valueChanged.connect(annotate.set_label_size)
        reset_btn = QPushButton("Reset to default")
        reset_btn.setToolTip("Go back to the default font size for this computer.")
        buttons = QHBoxLayout()
        buttons.addWidget(reset_btn)
        form.addRow("", buttons)
        layout.addLayout(form)

        note = QLabel("A few labels and buttons pick up a new size after Galileo restarts.")
        note.setObjectName("PageSubtitle")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        # Restyling every screen is slow, so it waits for the box to settle rather than following each step.
        def _apply() -> None:
            value = size_spin.value()
            if value == fonts.size():
                return
            if value == fonts.default_size():
                fonts.reset()                  # keep following the computer's default
            elif not fonts.set_size(value):
                logger.warning("The font size could not be saved")
            self._apply_font_size()

        size_spin.setKeyboardTracking(False)
        size_spin.valueChanged.connect(Debounce(page, _apply).poke)
        reset_btn.clicked.connect(lambda: size_spin.setValue(fonts.default_size()))
        return page

    def _apply_font_size(self: AppWindowState) -> None:
        """Restyle for the current font size and resize the bars that hold text."""
        from PySide6.QtWidgets import QToolButton

        self._theme.set_theme(self._theme.current_theme)
        self._top_bar.setFixedHeight(fonts.taller(42))
        for column in self._window.findChildren(_NavColumn):
            column.setFixedWidth(fonts.nav_width())
            for button in column.findChildren(QToolButton):
                height = button.property("designHeight")
                if height:
                    button.setMinimumHeight(fonts.taller(int(height)))
            area = column.parentWidget().parentWidget()     # column -> viewport -> scroll area
            if area is not None and area.objectName() == "SidebarScroll":
                area.setFixedWidth(fonts.nav_width())

    def _build_placeholder_page(
        self: AppWindowState,
        title: str,
        subtitle_text: str = "This panel is not implemented yet.",
    ) -> QWidget:
        from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(6)

        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

        subtitle = QLabel(subtitle_text)
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        layout.addStretch(1)
        return page
