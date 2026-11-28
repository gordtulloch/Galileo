# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Star Atlas (planetarium) page."""

from __future__ import annotations

from galileo.ui.qt_helpers import take_widget
from typing import TYPE_CHECKING

import logging

from ._common import _when_visible, _POINTING_POLL_MS, _SLEWING_POLL_MS, QWidget

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowStarAtlasPageMixin:
    def _build_star_atlas_page(self: AppWindowState) -> QWidget:
        """Star Atlas page: a basic planetarium (``galileo.ui.star_atlas``) with
        the time, site and display controls in the left panel and the sky view
        filling the rest. The site follows the selected Pier's Observatory."""
        import calendar
        import datetime as dt
        from PySide6.QtCore import QDateTime, Qt, QTimer
        from PySide6.QtWidgets import (
            QCheckBox, QDateTimeEdit, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout,
            QLabel, QLineEdit, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget,
        )
        from galileo.planning.sky_atlas import DSO_CATALOGS
        from galileo.ui.star_atlas import (
            StarAtlasView, format_dec, format_ra, load_display_prefs, save_display_prefs,
        )

        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        criteria, form = self._build_criteria_panel("Sky View")
        view = StarAtlasView()
        for attr, value in load_display_prefs().items():
            setattr(view, attr, set(value) if attr == "dso_catalogs" else value)

        find_edit = QLineEdit()
        find_edit.setPlaceholderText("e.g. Vega, Jupiter, M31")
        form.addRow("Find", find_edit)

        when_edit = QDateTimeEdit()
        when_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        when_edit.setTimeSpec(Qt.TimeSpec.LocalTime)
        when_edit.setToolTip("Date and time shown, in local time.")
        when_edit.setProperty("helpKey", "time local")
        # The label sits on its own line so the field has the panel's full
        # width — beside the label it was too narrow to show the whole time.
        form.addRow(QLabel("Time (Local)"))
        form.addRow(when_edit)

        step_row = QHBoxLayout()
        step_buttons = []
        for label, delta in (("−1d", dt.timedelta(days=-1)), ("−1h", dt.timedelta(hours=-1)),
                             ("+1h", dt.timedelta(hours=1)), ("+1d", dt.timedelta(days=1))):
            btn = QPushButton(label)
            btn.setToolTip(f"Step the time by {label.replace('−', '-')}")
            btn.setProperty("helpKey", "step time")
            step_row.addWidget(btn)
            step_buttons.append((btn, delta))
        form.addRow(step_row)

        live_check = QCheckBox("Live (follow the clock)")
        live_check.setChecked(True)
        form.addRow(live_check)

        lat_spin = QDoubleSpinBox()
        lat_spin.setRange(-90.0, 90.0)
        lat_spin.setDecimals(4)
        lat_spin.setSuffix("° N")
        lon_spin = QDoubleSpinBox()
        lon_spin.setRange(-180.0, 180.0)
        lon_spin.setDecimals(4)
        lon_spin.setSuffix("° E")
        form.addRow("Latitude", lat_spin)
        form.addRow("Longitude", lon_spin)

        mag_spin = QDoubleSpinBox()
        mag_spin.setRange(0.0, 7.0)
        mag_spin.setDecimals(1)
        mag_spin.setSingleStep(0.5)
        mag_spin.setValue(view.mag_limit)
        form.addRow("Star magnitude limit", mag_spin)

        dso_mag_spin = QDoubleSpinBox()
        dso_mag_spin.setRange(0.0, 16.0)
        dso_mag_spin.setDecimals(1)
        dso_mag_spin.setValue(view.dso_mag_limit)
        form.addRow("Deep-sky magnitude limit", dso_mag_spin)

        toggles = (("Sky survey", "show_background"), ("Coordinate grid", "show_grid"), ("Constellation boundaries", "show_boundaries"),
                   ("Constellation outlines", "show_lines"),
                   ("Abbreviate constellation names", "abbreviate_constellations"),
                   ("Deep-sky objects", "show_dsos"),
                   ("Sun, Moon && planets", "show_bodies"), ("Labels", "show_labels"),
                   ("Ground", "show_ground"), ("Daylight sky", "daylight_sky"),
                   ("Horizon", "show_horizon"),
                   ("Telescope markers", "show_pier_markers"), ("Field of view", "show_fov"),
                   ("Comets", "show_comets"), ("Asteroids", "show_asteroids"), ("Satellites", "show_satellites"))
        for text, attr in toggles:
            box = QCheckBox(text)
            box.setChecked(getattr(view, attr))
            box.toggled.connect(lambda checked, a=attr: (view.set_option(a, checked), save_display_prefs(view)))
            form.addRow(box)

        view.setProperty("helpKey", "sky map")
        status = QLabel("Loading catalogs…")
        status.setObjectName("StatusHint")
        status.setWordWrap(True)
        form.addRow(status)

        # Deep-sky catalogs: the "+" adds one to the map, each listed catalog has a "×" to remove it.
        catalogs_header = QHBoxLayout()
        catalogs_header.addWidget(QLabel("Catalogs"))
        catalogs_header.addStretch(1)
        add_catalog_btn = QToolButton()
        add_catalog_btn.setText("+")
        add_catalog_btn.setToolTip("Add a deep-sky catalog to the map")
        add_catalog_btn.setProperty("helpKey", "add catalog")
        catalogs_header.addWidget(add_catalog_btn)
        form.addRow(catalogs_header)
        catalog_rows = QVBoxLayout()
        catalog_rows.setSpacing(2)
        form.addRow(catalog_rows)

        def refresh_catalog_rows() -> None:
            while catalog_rows.count():
                w = take_widget(catalog_rows)
                if w is not None:
                    w.deleteLater()
            counts = view.dso_catalog_counts()
            for cat in DSO_CATALOGS:
                if cat not in view.dso_catalogs:
                    continue
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.addWidget(QLabel(f"{cat} ({counts[cat]:,})" if counts else cat))
                row_layout.addStretch(1)
                remove = QToolButton()
                remove.setText("×")
                remove.setToolTip(f"Remove {cat} from the map")
                remove.setProperty("helpKey", "remove catalog")
                remove.clicked.connect(lambda _=False, c=cat: set_catalogs(view.dso_catalogs - {c}))
                row_layout.addWidget(remove)
                catalog_rows.addWidget(row)
            add_catalog_btn.setEnabled(any(c not in view.dso_catalogs for c in DSO_CATALOGS))

        def set_catalogs(chosen) -> None:
            view.set_dso_catalogs(chosen)
            save_display_prefs(view)
            refresh_catalog_rows()

        def show_catalog_menu() -> None:
            menu = QMenu(add_catalog_btn)
            for cat in DSO_CATALOGS:
                if cat not in view.dso_catalogs:
                    menu.addAction(cat, lambda c=cat: set_catalogs(view.dso_catalogs | {c}))
            menu.exec(add_catalog_btn.mapToGlobal(add_catalog_btn.rect().bottomLeft()))

        add_catalog_btn.clicked.connect(show_catalog_menu)
        refresh_catalog_rows()

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(24, 20, 24, 20)

        heading = QLabel("Star Atlas")
        heading.setObjectName("PageTitle")
        content_layout.addWidget(heading)

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(view, 1)

        details = QFrame()
        details.setObjectName("DeviceSlotPanel")
        details.setFixedWidth(230)
        details_layout = QVBoxLayout(details)
        details_form = QFormLayout()
        detail_values = {}
        for key, label in (("name", "Name"), ("type", "Type"), ("mag", "Magnitude"), ("const", "Constellation"),
                           ("ra", "RA (J2000)"), ("dec", "Dec (J2000)"), ("alt", "Altitude"), ("az", "Azimuth")):
            value = QLabel("—")
            value.setWordWrap(True)
            detail_values[key] = value
            details_form.addRow(label, value)
        details_layout.addLayout(details_form)

        action_row = QVBoxLayout()      # one full-width button per row, so no label is clipped
        action_row.setSpacing(6)
        detail_goto_btn = QPushButton("Goto")
        detail_goto_btn.setToolTip("Slew the current Pier's mount to this object")
        detail_centre_btn = QPushButton("Goto and Centre")
        detail_centre_btn.setToolTip(
            "Slew the current Pier's mount to this object, then plate solve (using the Solve screen's "
            "settings) to centre it")
        detail_sync_btn = QPushButton("Sync")
        detail_sync_btn.setToolTip("Tell the current Pier's mount it is pointing at this object")
        detail_session_btn = QPushButton("Add to Session")
        detail_session_btn.setToolTip("Create a new session pre-populated with a Target block for this object")
        for btn in (detail_goto_btn, detail_centre_btn, detail_sync_btn, detail_session_btn):
            btn.setEnabled(False)
            action_row.addWidget(btn)
        # Not tied to the selected object: it parks or unparks the Pier's mount, whichever is next.
        detail_park_btn = QPushButton("Park")
        detail_park_btn.setEnabled(False)
        action_row.addWidget(detail_park_btn)
        details_layout.addLayout(action_row)

        hint = QLabel("Click an object to identify it. Double-click to centre and track it. "
                      "Drag to pan, scroll to zoom. Right-click to Goto/Sync an object, "
                      "or Goto any point in the sky.")
        hint.setObjectName("StatusHint")
        hint.setWordWrap(True)
        details_layout.addWidget(hint)
        details_layout.addStretch(1)
        body.addWidget(details)
        content_layout.addLayout(body, 1)

        layout.addWidget(criteria)
        layout.addWidget(content, 1)

        # --- wiring -----------------------------------------------------------

        def show_object(obj: dict) -> None:
            from galileo.planning.sky_atlas import constellation_for
            detail_values["name"].setText(obj["name"] + (f" ({obj['designation']})" if obj.get("designation") else ""))
            detail_values["type"].setText(obj["type"])
            detail_values["mag"].setText(f"{obj['mag']:.1f}" if obj["mag"] < 90.0 else "—")
            try:
                detail_values["const"].setText(constellation_for(obj["ra_deg"], obj["dec_deg"]))
            except Exception:
                logger.exception("Could not compute constellation for %s", obj["name"])
                detail_values["const"].setText("—")
            detail_values["ra"].setText(format_ra(obj["ra_deg"]))
            detail_values["dec"].setText(format_dec(obj["dec_deg"]))
            refresh_altaz()

        def refresh_altaz() -> None:
            obj = view.selected
            if obj is None:
                return
            alt, az = view._altaz_of(obj)
            detail_values["alt"].setText(f"{alt:.1f}°" + ("  (below horizon)" if alt < 0 else ""))
            detail_values["az"].setText(f"{az:.1f}°")

        def find_object() -> None:
            query = find_edit.text().strip()
            if not query:
                view.set_found([])          # an empty Find clears what the last one plotted
                return
            matches = view.find_matches(query)
            if not matches:
                view.set_found([])
                self._window.statusBar().showMessage(f"Nothing called {query!r} in the loaded catalogs.", 6000)
                return
            # Every candidate is plotted as an object, so the right one can be seen and clicked to designate it;
            # the best match is selected and centred to begin with.
            view.set_found(matches)
            obj = matches[0]
            view.select(obj)
            view.center_on(obj)
            if len(matches) > 1:
                self._window.statusBar().showMessage(
                    f"{len(matches)} objects match {query!r}, all plotted: click the one you mean.", 8000)
            if obj["alt"] < 0:
                self._window.statusBar().showMessage(f"{obj['name']} is below the horizon at this time and place.", 6000)

        def set_view_time() -> None:
            view.set_time(when_edit.dateTime().toUTC().toPython().replace(tzinfo=None))

        def on_time_edited() -> None:
            live_check.setChecked(False)
            set_view_time()

        def on_step(delta: dt.timedelta) -> None:
            live_check.setChecked(False)
            when_edit.setDateTime(when_edit.dateTime().addSecs(int(delta.total_seconds())))  # -> dateTimeChanged

        def on_live(live: bool) -> None:
            when_edit.setEnabled(not live)
            for btn, _ in step_buttons:
                btn.setEnabled(not live)
            view.set_live(live)

        def sync_time_field() -> None:
            when_edit.blockSignals(True)
            when_edit.setDateTime(QDateTime.fromSecsSinceEpoch(
                calendar.timegm(view.when.replace(second=0, microsecond=0).timetuple()), Qt.TimeSpec.LocalTime))
            when_edit.blockSignals(False)

        def set_site() -> None:
            view.set_location(lat_spin.value(), lon_spin.value())
            if view.selected is not None:
                refresh_altaz()

        def refresh_site() -> None:
            """Take latitude/longitude from the selected Pier's Observatory."""
            # From the Observatory, not the Pier: a brand-new Observatory has no Piers yet, and its
            # coordinates must reach the sky view all the same.
            observatory = getattr(self, "_current_observatory", None)
            if observatory is None:
                return
            try:
                lat = observatory.latitude if observatory.latitude is not None else lat_spin.value()
                lon = observatory.longitude if observatory.longitude is not None else lon_spin.value()
            except Exception:
                logger.exception("Could not read the Observatory's site coordinates")
                return
            for spin, value in ((lat_spin, lat), (lon_spin, lon)):
                spin.blockSignals(True)
                spin.setValue(value)
                spin.blockSignals(False)
            view.elevation_m = float(observatory.elevation_m or 0.0)     # satellites are close enough to care
            view.set_location(lat, lon)
            if lat < 0:
                view.center_on_altaz(40.0, 0.0)   # look north from the southern hemisphere

        find_edit.returnPressed.connect(find_object)
        when_edit.dateTimeChanged.connect(lambda _dt: on_time_edited())
        for btn, delta in step_buttons:
            btn.clicked.connect(lambda _checked=False, d=delta: on_step(d))
        live_check.toggled.connect(on_live)
        lat_spin.editingFinished.connect(set_site)
        lon_spin.editingFinished.connect(set_site)
        mag_spin.valueChanged.connect(lambda v: view.set_option("mag_limit", v))
        dso_mag_spin.valueChanged.connect(lambda v: view.set_option("dso_mag_limit", v))
        view.objectSelected.connect(show_object)
        view.objectSelected.connect(self._set_current_object)

        def on_selection_changed(obj) -> None:
            has_obj = obj is not None
            # A satellite crosses the sky in minutes: there is nothing to slew to, sync on or plan.
            targetable = has_obj and obj.get("type") != "Satellite"
            detail_goto_btn.setEnabled(targetable)
            detail_centre_btn.setEnabled(targetable)
            detail_sync_btn.setEnabled(targetable)
            detail_session_btn.setEnabled(targetable)
            if not has_obj:
                for key in detail_values:
                    detail_values[key].setText("—")

        view.selectionChanged.connect(on_selection_changed)

        from galileo.mount_ops import MountOps as _MountOps
        panel_mount_ops = _MountOps(lambda: (self._device_pages.get("mount") or {}).get("adapter"))
        park_state = {"at_park": False}

        def refresh_park_button() -> None:
            """Label the button for what it will do: Park when the mount is unparked, Unpark when parked.
            The park state comes from the same off-thread mount poll as the telescope reticles (SKYMAP-090),
            so this never reads the mount on the UI thread. Disabled, with the reason, when no mount is
            connected; a mount that doesn't say is offered as Park."""
            from galileo.current_object import pier_key
            connected = (self._device_pages.get("mount") or {}).get("adapter") is not None
            pointing = self._pier_pointing.get(pier_key(self._current_pier)) or {}
            park_state["at_park"] = bool(connected and pointing.get("at_park"))
            verb = "Unpark" if park_state["at_park"] else "Park"
            detail_park_btn.setText(verb)
            detail_park_btn.setEnabled(connected)
            detail_park_btn.setToolTip(f"{verb} the current Pier's mount" if connected
                                       else "No mount is connected — connect it on Equipment > Mount")

        def on_park_clicked() -> None:
            verb = "Unpark" if park_state["at_park"] else "Park"
            outcome = panel_mount_ops.unpark() if park_state["at_park"] else panel_mount_ops.park()
            if outcome.ok:
                self._window.statusBar().showMessage(f"Mount {verb.lower()} requested.", 4000)
            else:
                self._window.statusBar().showMessage(f"{verb}: {outcome.message or 'failed — see log.'}", 6000)
            self._poll_pier_pointing(on_done=refresh_markers)     # re-read soon, so the label follows

        detail_park_btn.clicked.connect(on_park_clicked)
        detail_goto_btn.clicked.connect(
            lambda: self._mount_to_object("goto", view.selected) if view.selected is not None else None)
        detail_centre_btn.clicked.connect(
            lambda: self._mount_to_object("goto", view.selected, then_solve=True) if view.selected is not None else None)
        detail_sync_btn.clicked.connect(
            lambda: self._mount_to_object("sync", view.selected) if view.selected is not None else None)
        detail_session_btn.clicked.connect(
            lambda: self._add_to_session(view.selected["name"], view.selected["ra_deg"], view.selected["dec_deg"])
            if view.selected is not None else None)

        def show_context_menu(obj, global_pos, sky_point=None) -> None:
            menu = QMenu(view)
            goto = menu.addAction("Goto")
            goto.setToolTip("Slew the current Pier's mount to this object or sky position")
            goto_centre = menu.addAction("Goto and Centre")
            goto_centre.setToolTip(
                "Slew the current Pier's mount to this object or sky position, then plate solve "
                "(using the Solve screen's settings) to centre it")
            sync = menu.addAction("Sync")
            sync.setToolTip("Tell the current Pier's mount it is pointing at this object")
            menu.addSeparator()
            add_to_session = menu.addAction("Add to Session")
            add_to_session.setToolTip(
                "Create a new session pre-populated with a Target block for this object (SES-160). "
                "A plain click only selects it — this is the explicit way to build a session from it."
            )
            # Keep the object on Planning > Targets, which also plots it on every Star Atlas (SKYMAP-120). Offered for
            # fixed objects only: a planet or comet moves, so a saved position would be wrong tomorrow.
            savable = obj is not None and obj.get("kind") in ("dso", "star")
            already = savable and any(t.primary_name.lower() == obj["name"].lower() for t in view.saved_targets)
            save_target = menu.addAction("Remove from Targets" if already else "Save to Targets")
            save_target.setEnabled(bool(savable))
            save_target.setToolTip(
                "Take this object off the Targets list" if already else
                "Keep this object on Planning > Targets; saved targets are always plotted on the Star Atlas"
                if savable else "Only stars and deep-sky objects can be saved: planets, comets and satellites move")
            menu.addSeparator()
            # Park when the scope is unparked, Unpark when it is parked. Always present so it can be found;
            # disabled (with the reason) when no mount is connected. A mount that doesn't report its park
            # state is offered as "Park".
            from galileo.mount_ops import MountOps
            mount_ops = MountOps(lambda: (self._device_pages.get("mount") or {}).get("adapter"))
            mount_status = mount_ops.status()
            at_park = bool((mount_status or {}).get("at_park"))
            logger.info("Star Atlas menu: mount status %s, at_park=%s",
                        "unavailable" if mount_status is None else "read", at_park)
            menu.addSeparator()
            park_action = menu.addAction("Unpark" if at_park else "Park")
            park_action.setEnabled(mount_status is not None)
            park_action.setToolTip(
                ("Unpark" if at_park else "Park") + " the current Pier's mount" if mount_status is not None
                else "No mount is connected — connect it on Equipment > Mount")

            def do_park() -> None:
                outcome = mount_ops.unpark() if at_park else mount_ops.park()
                verb = "Unpark" if at_park else "Park"
                if outcome.ok:
                    self._window.statusBar().showMessage(f"Mount {verb.lower()} requested.", 4000)
                else:
                    self._window.statusBar().showMessage(
                        f"{verb}: {outcome.message or 'failed — see log.'}", 6000)

            park_action.triggered.connect(do_park)
            is_satellite = obj is not None and obj.get("type") == "Satellite"
            goto.setEnabled((obj is not None or sky_point is not None) and not is_satellite)
            goto_centre.setEnabled(goto.isEnabled())
            sync.setEnabled(obj is not None and not is_satellite)
            add_to_session.setEnabled(obj is not None and not is_satellite)

            def do_goto(then_solve: bool = False) -> None:
                if obj is not None:
                    self._mount_to_object("goto", obj, then_solve=then_solve)
                    return
                if sky_point is None:
                    return
                from PySide6.QtWidgets import QInputDialog
                default_name = f"RA {format_ra(sky_point['ra_deg'])} / Dec {format_dec(sky_point['dec_deg'])}"
                name, ok = QInputDialog.getText(
                    view, "Goto Sky Position", "Target name:", text=default_name)
                if not ok or not name.strip():
                    return
                self._mount_to_object("goto", {
                    "name": name.strip(),
                    "ra_deg": sky_point["ra_deg"], "dec_deg": sky_point["dec_deg"],
                    "alt": sky_point["alt"], "az": sky_point["az"],
                }, then_solve=then_solve)

            goto.triggered.connect(lambda: do_goto())
            goto_centre.triggered.connect(lambda: do_goto(True))
            sync.triggered.connect(lambda: self._mount_to_object("sync", obj))
            add_to_session.triggered.connect(
                lambda: self._add_to_session(obj["name"], obj["ra_deg"], obj["dec_deg"])
            )

            def do_save_target() -> None:
                from galileo.planning.sky_atlas import DeepSkyObject, ObjectType
                try:
                    kind = ObjectType(obj.get("type", "Other"))
                except ValueError:
                    kind = ObjectType.OTHER
                designations = [d.strip() for d in str(obj.get("designation") or "").split(",") if d.strip()]
                target = DeepSkyObject(
                    primary_name=obj["name"], designations=designations, ra_deg=float(obj["ra_deg"]),
                    dec_deg=float(obj["dec_deg"]), object_type=kind,
                    magnitude=float(obj.get("mag", 99.0)), size_arcmin=float(obj.get("size_arcmin") or 0.0))
                if already:
                    self._remove_saved_target(target)
                else:
                    self._save_target(target)       # publishes SavedTargetsChangedEvent, which replots the atlas

            save_target.triggered.connect(do_save_target)
            menu.exec(global_pos)

        view.contextMenuRequested.connect(show_context_menu)
        view.viewChanged.connect(lambda: (sync_time_field() if live_check.isChecked() else None, refresh_altaz()))
        def show_catalog_status(stars: int, dsos: int) -> None:
            text = f"{stars:,} stars · {dsos:,} deep-sky objects"
            offline = stars < 200 or dsos == 0 or len(view._bounds) == 0 or len(view._lines) == 0
            if offline:
                text += (" (offline — connect to the internet once to load the full star and"
                         " deep-sky catalogs, constellation boundaries and outlines)")
            status.setText(text)
            refresh_catalog_rows()

        view.catalogsLoaded.connect(show_catalog_status)

        def show_minor_status(kind: str, count: int) -> None:
            if count == 0:
                self._window.statusBar().showMessage(
                    f"No {kind.lower()} elements available - connect to the internet once to download them.", 8000)

        view.minorBodiesLoaded.connect(show_minor_status)

        # Telescope reticles (SKYMAP-090). The mount is polled only while this page is on
        # screen, and more often while a slew is running so the reticle keeps up with it.
        def refresh_markers() -> None:
            view.set_pier_markers(self.pier_markers())
            view.set_current_objects(self.atlas_current_objects())      # SKYMAP-130
            refresh_park_button()

        def poll_markers() -> None:
            view.reload_saved_targets()       # a target saved on another node arrives by replication, not the bus
            self._poll_pier_pointing(on_done=refresh_markers)
            slewing = any(m.get("slewing") for m in view.pier_markers)
            marker_timer.setInterval(_SLEWING_POLL_MS if slewing else _POINTING_POLL_MS)

        marker_timer = QTimer(page)
        marker_timer.timeout.connect(_when_visible(page, poll_markers))
        marker_timer.start(_POINTING_POLL_MS)

        self._star_atlas_refresh_site = refresh_site
        self._star_atlas_reload_catalogs = view.load_catalogs
        self._star_atlas_set_horizon = view.set_horizon
        self._star_atlas_refresh_markers = refresh_markers
        refresh_markers()
        refresh_site()
        sync_time_field()
        on_live(True)
        view.load_catalogs()
        view.refresh_minor_bodies()           # downloads elements for whichever of these were left switched on
        return page
