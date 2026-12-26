# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""What's Up Tonight page (WUT-010 … WUT-100): a ranked recommendation layer
on top of the Targets page's catalog, not a second catalog or search screen."""

from __future__ import annotations

from galileo.ui.qt_helpers import take_widget
from typing import TYPE_CHECKING

import concurrent.futures
import logging
import threading

from ._common import QWidget
from ._widgets import _AltitudeChart, _AstrosphericStrip, _ClickableThumbnail, _DayNightBandChart

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState

# Bounds the (cheap, magnitude/type-only) pre-filter passed into
# galileo.planning.recommend.compute_observability, which -- unlike
# SkyAtlas.filter's own magnitude/type/catalog checks -- calls
# astropy's altitude_chart per object; the same "bound before the
# expensive per-object computation" precedent _planning_page.py's own
# up-to-200-shown cap already sets, just applied earlier here since
# ranking (unlike a plain search) always touches every pre-filtered object.
_MAX_CANDIDATES = 300
_MAX_SHOWN = 50

class AppWindowWhatsUpPageMixin:
    def _build_whats_up_page(self: AppWindowState) -> QWidget:
        """What's Up Tonight — one ranked tile per recommended object, reusing
        the Targets page's own tile/action-button pattern (``_build_sky_atlas_page``,
        Section 4.8) rather than a new one: a "why this ranking" line
        (``Recommendation.reasons``, WUT-020), a confidence badge shown only
        when inputs were incomplete (WUT-030), a prior-integration annotation
        when the Library has one (WUT-050, display only — never affects
        ordering), and the same Select / Slew To / Add to Session buttons
        (WUT-060). An observing-date picker (WUT-090, default today) and a
        weather/aurora/smoke advisory summary line (WUT-100, shown only for
        today — see ``_fetch_advisories`` below) sit in the criteria panel."""
        from PySide6.QtWidgets import (
            QApplication, QCheckBox, QDateEdit, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
            QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
        )
        from PySide6.QtCore import Qt, QDate, QEventLoop

        _CARD_THUMB_PX = 44
        _CARD_CHART_SIZE = (260, 74)
        _TILE_WIDTH_FRACTION = 0.55
        _TILE_MIN_WIDTH_PX = 460

        def _current_location():
            """Same convention as the Targets page (``_planning_page.py``):
            the active Observatory's location, or ``None`` with none
            configured/no lat-long set yet."""
            obs = getattr(self, "_current_observatory", None)
            if obs is None or getattr(obs, "latitude", None) is None or getattr(obs, "longitude", None) is None:
                return None
            from galileo.planning.visibility import ObservingLocation
            loc = ObservingLocation(
                name=getattr(obs, "name", ""), latitude=obs.latitude, longitude=obs.longitude,
                elevation_m=getattr(obs, "elevation_m", None) or 0.0,
                timezone=getattr(obs, "timezone", None) or "UTC",
            )
            from galileo.observatory import list_horizon_points
            try:
                points = list_horizon_points(obs)
            except Exception:
                points = []
            if points:
                from galileo.planning.visibility import HorizonProfile
                loc.set_horizon(HorizonProfile(points=list(points)))
            return loc

        def _optical_train_for_fit():
            """The active optical tube (Equipment > Optics, PROF-100) plus
            its associated camera's sensor geometry (a ``DeviceConfigRecord``,
            PROF-120), bridged into the plain ``OpticalTrain`` shape
            ``galileo.planning.recommend`` expects (WUT-010) — keeps that
            domain-core module decoupled from the Optics/DeviceConfig
            persistence models, consistent with the ports-and-adapters rule
            (no persistence import in domain core)."""
            tube = self.active_optical_tube()
            if tube is None:
                return None
            from galileo.equipment.profiles import OpticalTrain
            camera_dict: dict = {}
            camera_slot = next(
                (key.split(":", 1)[1] for key in (getattr(tube, "associated", None) or [])
                 if key.startswith("camera:")),
                None,
            )
            if camera_slot and self._current_pier is not None:
                from galileo.observatory import get_device_config
                try:
                    cfg = get_device_config(self._current_pier, "camera", slot=camera_slot)
                except Exception:
                    cfg = None
                if cfg is not None:
                    camera_dict = {
                        "pixel_size_um": cfg.pixel_size_um or 0.0,
                        "sensor_width_px": cfg.sensor_width_px or 0,
                        "sensor_height_px": cfg.sensor_height_px or 0,
                    }
            return OpticalTrain(
                name=getattr(tube, "name", "") or "",
                focal_length_mm=getattr(tube, "focal_length_mm", 0.0) or 0.0,
                aperture_mm=getattr(tube, "aperture_mm", 0.0) or 0.0,
                camera=camera_dict,
            )

        def _imager_fov_arcmin(train) -> tuple[float, float] | None:
            """The active train's imaged field of view (width, height, arcmin)
            from the same plate-scale/sensor-geometry inputs
            ``recommend._fit_for_train`` already uses for its field-of-view
            fit check (WUT-010) — display only, not fed back into ranking.
            ``None`` with no train, or no camera pixel-size/sensor-geometry
            configured for it, so the caller can show a clear "not
            configured" message instead of a bogus 0′ × 0′."""
            if train is None:
                return None
            plate_scale = getattr(train, "plate_scale_arcsec_px", 0.0)
            camera = getattr(train, "camera", None) or {}
            width_px = camera.get("sensor_width_px", 0)
            height_px = camera.get("sensor_height_px", 0)
            if not (plate_scale and width_px and height_px):
                return None
            return (width_px * plate_scale / 60.0, height_px * plate_scale / 60.0)

        def _fetch_advisories(night_date: str) -> tuple[dict | None, float | None, float | None]:
            """Weather forecast / aurora Kp / smoke AQI for *night_date*
            (WUT-100), each ``None`` when unavailable. Only fetched for
            today: the forecast, NOAA Kp (``SAFE-090``) and NOAA HMS smoke
            (``SAFE-100``) clients all report current conditions only — so
            any other date is simply "unavailable for this date," which is
            exactly WUT-030's existing missing-data degradation, not a
            special case. Reuses ``galileo.safety.SafetyMonitorService``
            (not a second weather/aurora/smoke path). Passes this
            page's own Observatory location into ``get_forecast_advisory``
            (fixed alongside this docstring — it previously called the
            client with no coordinates at all, silently fetching the
            Gulf-of-Guinea forecast, lat/lon 0,0, for every Observatory)."""
            import datetime as _dt
            if night_date != _dt.date.today().isoformat():  # noqa: DTZ011 -- local calendar date by design
                return None, None, None
            location = _current_location()
            if location is None:
                return None, None, None
            import asyncio
            from galileo.safety import NoaaKpClient, NoaaSmokeClient, OpenMeteoClient, SafetyMonitorService
            service = SafetyMonitorService()
            service.set_forecast_client(OpenMeteoClient())
            service.set_kp_client(NoaaKpClient())
            service.set_smoke_client(NoaaSmokeClient(location.latitude, location.longitude))
            try:
                forecast = asyncio.run(service.get_forecast_advisory(location.latitude, location.longitude))
            except Exception:
                logger.debug("Weather forecast advisory unavailable", exc_info=True)
                forecast = None
            try:
                aurora = asyncio.run(service.get_aurora_advisory())
            except Exception:
                logger.debug("Aurora advisory unavailable", exc_info=True)
                aurora = None
            try:
                smoke = asyncio.run(service.get_smoke_advisory())
            except Exception:
                logger.debug("Smoke advisory unavailable", exc_info=True)
                smoke = None
            return forecast, aurora, smoke

        def _weather_summary_text(forecast: dict | None) -> str:
            """A short cloud-cover/precipitation/wind summary from the raw
            Open-Meteo forecast blob (``OpenMeteoClient.get_forecast``'s
            hourly arrays over the ``forecast_days=1`` window), instead of
            just "available" — a planning aid only (`SAFE-050`), so this
            never affects ranking, only what the advisory line says. Degrades
            to "no data"/"no usable detail" on anything missing or malformed
            rather than raising, matching this whole advisory path's
            never-block-ranking contract."""
            if not forecast:
                return "Weather: no data for this date"
            try:
                hourly = forecast.get("hourly") or {}
                cloud = [v for v in (hourly.get("cloudcover") or []) if v is not None]
                precip = [v for v in (hourly.get("precipitation") or []) if v is not None]
                wind = [v for v in (hourly.get("windspeed_10m") or []) if v is not None]
            except Exception:
                logger.debug("Could not parse weather forecast for summary", exc_info=True)
                return "Weather: available (no usable detail)"
            if not (cloud or precip or wind):
                return "Weather: available (no usable detail)"
            bits = []
            if cloud:
                bits.append(f"cloud cover avg {sum(cloud) / len(cloud):.0f}% (peak {max(cloud):.0f}%)")
            if precip:
                bits.append(f"precip total {sum(precip):.1f}mm")
            if wind:
                bits.append(f"wind up to {max(wind):.0f} km/h")
            return "Weather: " + ", ".join(bits)

        def _aurora_summary_text(kp: float | None) -> str:
            """Kp index plus its standard activity-level band (0-9 scale:
            quiet below 3, unsettled/active 3-5, storm at/above 5) — a fixed
            reference table, not a Galileo-specific judgment call."""
            if kp is None:
                return "Aurora: no data for this date"
            if kp < 3.0:
                level = "quiet"
            elif kp < 5.0:
                level = "unsettled/active"
            else:
                level = "storm"
            return f"Aurora Kp {kp:.1f} ({level})"

        def _smoke_summary_text(aqi: float | None) -> str:
            """Smoke/transparency AQI plus its standard EPA category band."""
            if aqi is None:
                return "Smoke: no data for this date"
            if aqi <= 50:
                level = "good"
            elif aqi <= 100:
                level = "moderate"
            elif aqi <= 150:
                level = "unhealthy for sensitive groups"
            elif aqi <= 200:
                level = "unhealthy"
            elif aqi <= 300:
                level = "very unhealthy"
            else:
                level = "hazardous"
            return f"Smoke AQI {aqi:.0f} ({level})"

        def _confidence_tooltip(rec) -> str:
            o = rec.observability
            missing = []
            if not o.horizon_applied:
                missing.append("no horizon profile configured for this location")
            if not o.weather_available:
                missing.append("no weather forecast for this date")
            from galileo.planning.recommend import AURORA_SMOKE_SOURCES_WIRED
            if AURORA_SMOKE_SOURCES_WIRED and not o.aurora_available:
                missing.append("no aurora estimate for this date")
            if AURORA_SMOKE_SOURCES_WIRED and not o.smoke_available:
                missing.append("no smoke/transparency estimate for this date")
            if o.moon_separation_deg is None:
                missing.append("Moon position unavailable")
            return "Reduced confidence — " + "; ".join(missing) if missing else "All inputs available."

        def _slew_to_result(obj, then_solve: bool = False) -> None:
            """Same technique as the Targets page's own Slew To (SKYMAP-060):
            a fresh below-horizon guard computed for *now*, not for the
            selected planning date — slewing always happens now, regardless
            of which night was being planned."""
            location = _current_location()
            if location is None:
                self._window.statusBar().showMessage(
                    "Slew To needs the Observatory's latitude/longitude set (top bar).", 5000)
                return
            import datetime as _dt
            from galileo.planning import star_atlas as sa
            jd = sa.julian_date(_dt.datetime.now(_dt.UTC))
            lst = sa.local_sidereal_deg(jd, location.longitude)
            ra_of_date, dec_of_date = sa.precess_from_j2000(obj.ra_deg, obj.dec_deg, jd)
            alt, _az = sa.equatorial_to_horizontal(ra_of_date, dec_of_date, lst, location.latitude)
            target = obj.as_sequence_target()
            target["alt"] = float(alt)
            self._mount_to_object("goto", target, then_solve=then_solve)

        def _add_result_to_new_session(obj) -> None:
            self._add_to_session(obj.primary_name, obj.ra_deg, obj.dec_deg)

        def _build_tile(rank: int, rec, chart: dict | None) -> tuple[QWidget, QLabel]:
            obj = rec.obj
            card = QWidget()
            card.setObjectName("ResultTile")
            card.setStyleSheet("QWidget#ResultTile { border: 1px solid white; border-radius: 4px; }")
            row = QHBoxLayout(card)
            row.setContentsMargins(6, 4, 6, 4)
            row.setSpacing(8)

            left_col = QVBoxLayout()
            left_col.setSpacing(2)

            top_row = QHBoxLayout()
            top_row.setSpacing(6)
            thumb_label = _ClickableThumbnail()
            thumb_label.setFixedSize(_CARD_THUMB_PX, _CARD_THUMB_PX)
            thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb_label.setObjectName("DeviceSlotPanel")
            thumb_label.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb_label.setToolTip("Click for a full-size view.")
            thumb_label.clicked.connect(lambda o=obj: self._show_full_image(o))
            top_row.addWidget(thumb_label)
            name_label = QLabel(f"#{rank}  {obj.primary_name} · {obj.object_type.value}")
            name_label.setObjectName("PageSubtitle")
            name_label.setWordWrap(True)
            top_row.addWidget(name_label, 1)
            if rec.confidence.value == "reduced":
                badge = QLabel("Reduced confidence")
                badge.setObjectName("StatusHint")
                badge.setToolTip(_confidence_tooltip(rec))
                top_row.addWidget(badge)
            left_col.addLayout(top_row)

            mag_text = f"mag {obj.magnitude:.1f}" if obj.magnitude < 90.0 else "mag unknown"
            size_text = f"  ·  {obj.size_arcmin:.1f}′" if obj.size_arcmin > 0 else ""
            try:
                from galileo.planning.sky_atlas import constellation_for
                constellation_text = f"  ·  {constellation_for(obj.ra_deg, obj.dec_deg)}"
            except Exception:
                constellation_text = ""
            subtitle = QLabel(f"{mag_text}{size_text}{constellation_text}  ·  best {rec.observability.max_altitude_deg:.0f}° tonight")
            subtitle.setObjectName("StatusHint")
            subtitle.setWordWrap(True)
            left_col.addWidget(subtitle)

            reasons_label = QLabel("Why: " + "; ".join(rec.reasons))
            reasons_label.setObjectName("StatusHint")
            reasons_label.setWordWrap(True)
            left_col.addWidget(reasons_label)

            if rec.prior_integration_hours is not None:
                prior_label = QLabel(f"{rec.prior_integration_hours:.1f}h already integrated")
                prior_label.setObjectName("StatusHint")
                left_col.addWidget(prior_label)

            left_col.addStretch(1)
            row.addLayout(left_col, 1)

            chart_widget = _AltitudeChart()
            chart_widget.setFixedSize(*_CARD_CHART_SIZE)
            if chart is not None and chart.get("altitudes"):
                chart_widget.set_data(chart["times"], chart["altitudes"], chart.get("sun_altitudes"),
                                     chart.get("horizon_altitudes"))
            row.addWidget(chart_widget)

            button_col = QVBoxLayout()
            button_col.setSpacing(4)
            select_btn = QPushButton("Select")
            select_btn.setToolTip("Make this the Pier's current object (IMG-140) and add it to the target list.")
            select_btn.clicked.connect(lambda _=None, o=obj: self._select_result(o))
            button_col.addWidget(select_btn)

            slew_btn = QPushButton("Slew To")
            slew_btn.setToolTip("Immediately slew the connected mount to this object.")
            slew_btn.clicked.connect(lambda _=None, o=obj: _slew_to_result(o))
            button_col.addWidget(slew_btn)

            centre_btn = QPushButton("Goto and Centre")
            centre_btn.setToolTip("Slew the connected mount to this object, then plate-solve and "
                                  "re-centre on it.")
            centre_btn.clicked.connect(lambda _=None, o=obj: _slew_to_result(o, then_solve=True))
            button_col.addWidget(centre_btn)

            session_btn = QPushButton("Add to Session")
            session_btn.setToolTip("Create a new session pre-populated with a Target block for this object (SES-160).")
            session_btn.clicked.connect(lambda _=None, o=obj: _add_result_to_new_session(o))
            button_col.addWidget(session_btn)

            save_btn = QPushButton("Save")
            save_btn.setToolTip("Keep this object on the Planning > Targets list.")
            save_btn.clicked.connect(lambda _=None, o=obj: self._save_target(o))
            button_col.addWidget(save_btn)
            button_col.addStretch(1)

            button_width = max(b.sizeHint().width() for b in (select_btn, slew_btn, centre_btn, session_btn, save_btn))
            for b in (select_btn, slew_btn, centre_btn, session_btn, save_btn):
                b.setFixedWidth(button_width)
            row.addLayout(button_col)

            return card, thumb_label

        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        criteria, form = self._build_criteria_panel("What's Up Tonight")

        date_edit = QDateEdit()
        date_edit.setCalendarPopup(True)
        date_edit.setDate(QDate.currentDate())
        date_edit.setToolTip(
            "Plan a night other than tonight (WUT-090) — sky state is recomputed for this date; "
            "weather/aurora/smoke advisories (WUT-100) are only available for today."
        )
        form.addRow("Observing date", date_edit)

        max_mag = QDoubleSpinBox()
        max_mag.setRange(-5.0, 30.0)
        max_mag.setValue(14.0)
        max_mag.setToolTip("Pre-filter before ranking, so a full 10,000+-object catalog isn't ranked every time.")
        form.addRow("Max candidate magnitude", max_mag)

        min_altitude = QDoubleSpinBox()
        min_altitude.setRange(0.0, 90.0)
        min_altitude.setValue(20.0)
        min_altitude.setSuffix(" °")
        form.addRow("Min. altitude", min_altitude)

        # Stacked, not side by side — see _planning_page.py's identical fix:
        # three checkboxes abreast don't fit this panel's fixed 260px width
        # once AllNonFixedFieldsGrow forces this field widget that narrow.
        catalog_checks: dict = {}
        catalog_row = QVBoxLayout()
        catalog_row.setSpacing(2)
        try:
            from galileo.planning.sky_atlas import DSO_CATALOGS
            for cat in DSO_CATALOGS:
                cb = QCheckBox(cat)
                catalog_checks[cat] = cb
                catalog_row.addWidget(cb)
        except ImportError:
            pass
        catalog_row_widget = QWidget()
        catalog_row_widget.setLayout(catalog_row)
        catalog_row_widget.setToolTip("None checked = every catalog.")
        form.addRow("Catalog", catalog_row_widget)

        rank_btn = QPushButton("Rank Tonight")
        rank_btn.setObjectName("AccentButton")
        form.addRow(rank_btn)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(24, 20, 24, 20)

        heading = QLabel("What's Up Tonight")
        heading.setObjectName("PageTitle")
        content_layout.addWidget(heading)

        band_col = QVBoxLayout()
        band_col.setSpacing(2)

        day_night_chart = _DayNightBandChart()
        day_night_chart.setProperty("helpKey", "day night band")
        band_col.addWidget(day_night_chart)

        astro_strip = _AstrosphericStrip()
        astro_strip.setProperty("helpKey", "astrospheric forecast")
        astro_strip.setVisible(False)
        band_col.addWidget(astro_strip)
        astro_status = QLabel("")
        astro_status.setObjectName("StatusHint")
        astro_status.setWordWrap(True)
        astro_status.setVisible(False)
        band_col.addWidget(astro_status)

        legend_grid = QGridLayout()
        legend_grid.setContentsMargins(4, 2, 4, 4)
        legend_grid.setHorizontalSpacing(18)
        legend_grid.setVerticalSpacing(1)
        legend_widget = QWidget()
        legend_widget.setLayout(legend_grid)
        band_col.addWidget(legend_widget)

        sky_label = QLabel("")
        sky_label.setObjectName("StatusHint")
        sky_label.setWordWrap(True)
        sky_label.setTextFormat(Qt.TextFormat.RichText)
        sky_label.setOpenExternalLinks(True)
        sky_label.setProperty("helpKey", "sky brightness")
        sky_label.setVisible(False)
        band_col.addWidget(sky_label)

        content_layout.addLayout(band_col)

        sky_state = {"generation": 0}

        running_threads: set = set()

        def _hold_thread(thread) -> None:
            """Keep a fetch thread referenced until it finishes. Replacing a single attribute dropped the
            wrapper of a still-running QThread when the page was refreshed (build, then Show), which crashed
            inside shiboken."""
            running_threads.add(thread)
            thread.finished.connect(lambda t=thread: running_threads.discard(t))

        def _refresh_sky_brightness(location) -> None:
            """Bortle class and zenith SQM for the active Observatory from darkskysites.com, fetched off the UI
            thread. Hidden with no key or no location; shows the reason on failure. Carries the "DarkSkySites.com"
            credit the free tier requires."""
            from html import escape
            from PySide6.QtCore import QThread, Signal
            from galileo.planning import darksky
            from galileo.planning.settings import load_planning_settings

            sky_state["generation"] += 1
            generation = sky_state["generation"]
            key = load_planning_settings()["darkskysites_api_key"]
            if location is None or not key:
                sky_label.setVisible(False)
                return
            credit = f' &nbsp;<i>Data: <a href="{darksky.SITE_URL}">DarkSkySites.com</a></i>'
            sky_label.setText("Loading sky brightness…" + credit)
            sky_label.setVisible(True)

            class _SkyFetch(QThread):
                done = Signal(object, str)

                def run(self) -> None:
                    value, error = darksky.fetch_sky_brightness(key, location.latitude, location.longitude)
                    self.done.emit(value, error)

            def on_done(value, error) -> None:
                if generation != sky_state["generation"]:
                    return   # the location changed while this was in flight
                if value is None:
                    sky_label.setText(f"Sky brightness: {escape(error)}." + credit)
                    return
                name = escape(getattr(location, "name", "") or "this Observatory")
                detail = f" ({escape(value.description)})" if value.description else ""
                sky_label.setText(
                    f"Sky at {name}: <b>Bortle {value.bortle}</b>{detail}, estimated SQM "
                    f"<b>{value.sqm:.2f}</b> mag/arcsec² (modelled).{credit}")

            thread = _SkyFetch(page)
            thread.done.connect(on_done, Qt.ConnectionType.QueuedConnection)
            _hold_thread(thread)   # keep it alive until it finishes (a refresh may start another meanwhile)
            thread.start()

        astro_state = {"generation": 0}

        def _refresh_astrospheric(location, window_start, window_end) -> None:
            """Fetch Astrospheric (with a key), NOAA Kp and NOAA smoke off the UI thread and draw them as rows of
            cells under the day/night bar. Aurora/smoke need no key; an Astrospheric failure shows its reason."""
            from PySide6.QtCore import QThread, Signal
            from galileo.planning import astrospheric
            from galileo.planning.settings import load_planning_settings

            astro_state["generation"] += 1
            generation = astro_state["generation"]
            astro_strip.setVisible(False)
            key = load_planning_settings()["astrospheric_api_key"]
            if window_start is None:
                astro_status.setVisible(False)
                return
            astro_status.setText("Loading hourly forecast…")
            astro_status.setVisible(True)

            class _Fetch(QThread):
                done = Signal(object, str)

                def run(self) -> None:
                    from galileo.planning import sky_conditions
                    import datetime as _dt
                    hours: dict = {}
                    error = ""
                    if key:
                        data, error = astrospheric.fetch_forecast(key, location.latitude, location.longitude)
                        hours = astrospheric.hourly(data) if data else {}
                    hours["Aurora"] = sky_conditions.fetch_kp_cells()
                    smoke: list = []
                    if window_start.astimezone().date() == _dt.datetime.now().astimezone().date():
                        smoke = sky_conditions.fetch_smoke_cell(
                            location.latitude, location.longitude, window_start, window_end)
                    if not smoke:
                        # Always show the row: one grey "no data" cell across the night (value None).
                        smoke = [(window_start.astimezone(_dt.UTC), None, "#666666",
                                  (window_end - window_start).total_seconds() / 3600.0)]
                    hours["Smoke"] = smoke
                    self.done.emit(hours, error)

            def on_done(hours, error) -> None:
                if generation != astro_state["generation"]:
                    return   # the date/location changed while this was in flight
                astro_strip.set_data(hours, window_start, window_end)
                if not astro_strip.isVisible():
                    astro_status.setText(f"Astrospheric: {error}" if error else "No forecast hours fall inside this night.")
                    return
                notes = ["Hourly forecast: Astrospheric (cloud, seeing, transparency, temperature, dew point, "
                         "wind), NOAA Kp (aurora, 3-hour) and NOAA smoke rating (today)."]
                if not key:
                    notes = ["Aurora (NOAA Kp, 3-hour) and smoke (NOAA, today). Enter an Astrospheric API key in "
                             "Options > Planning for the hourly cloud, seeing and weather rows."]
                elif error:
                    notes.append(f"Astrospheric: {error}")
                astro_status.setText(" ".join(notes))

            thread = _Fetch(page)
            thread.done.connect(on_done, Qt.ConnectionType.QueuedConnection)
            _hold_thread(thread)   # keep it alive until it finishes (a refresh may start another meanwhile)
            thread.start()

        def _refresh_day_night_band() -> None:
            """Recomputed independently of Rank Tonight (WUT-110) — this graphic
            reflects the selected date/location alone, not the magnitude/altitude/
            catalog ranking criteria, so it updates as soon as either changes rather
            than waiting for a rank run."""
            from galileo.planning.visibility import day_night_bands

            while legend_grid.count():
                w = take_widget(legend_grid)
                if w is not None:
                    w.deleteLater()

            location = _current_location()
            if location is None:
                day_night_chart.set_data({})
                astro_state["generation"] += 1
                astro_strip.setVisible(False)
                astro_status.setVisible(False)
                _refresh_sky_brightness(None)
                placeholder = QLabel("Set the active Observatory's latitude/longitude (top bar) "
                                      "to show day/night for this date.")
                placeholder.setObjectName("StatusHint")
                placeholder.setWordWrap(True)
                legend_grid.addWidget(placeholder, 0, 0)
                return

            night_date = date_edit.date().toString(Qt.DateFormat.ISODate)
            day_data = day_night_bands(location, night_date)
            day_night_chart.set_data(day_data)
            _refresh_astrospheric(location, day_night_chart._window_start, day_night_chart._window_end)
            _refresh_sky_brightness(location)

            def _fmt(iso: str) -> str:
                import datetime as _dt
                return _dt.datetime.fromisoformat(iso).strftime("%H:%M")

            segments_by_label: dict[str, list] = {}
            for seg in day_data.get("segments") or []:
                segments_by_label.setdefault(seg["label"], []).append(seg)
            totals = day_data.get("totals_hours") or {}

            col = 0
            for label, color in _DayNightBandChart._BAND_COLORS.items():
                swatch = QFrame()
                swatch.setFixedSize(10, 10)
                swatch.setStyleSheet(f"background-color: {color}; border: 1px solid #555;")
                name_label = QLabel(label)
                name_label.setObjectName("StatusHint")
                header_row = QHBoxLayout()
                header_row.setSpacing(4)
                header_row.addWidget(swatch)
                header_row.addWidget(name_label)
                header_row.addStretch(1)
                header_widget = QWidget()
                header_widget.setLayout(header_row)
                legend_grid.addWidget(header_widget, 0, col)

                ranges = "\n".join(f"{_fmt(seg['start'])} – {_fmt(seg['end'])}" for seg in segments_by_label.get(label, []))
                ranges_label = QLabel(ranges or "—")
                ranges_label.setObjectName("StatusHint")
                legend_grid.addWidget(ranges_label, 1, col)

                total_minutes = round(totals.get(label, 0.0) * 60)
                hours, minutes = divmod(total_minutes, 60)
                total_label = QLabel(f"Total: {hours:02d}:{minutes:02d}")
                total_label.setObjectName("StatusHint")
                legend_grid.addWidget(total_label, 2, col)
                col += 1

            noon = day_data.get("solar_noon")
            midnight = day_data.get("solar_midnight")
            if noon or midnight:
                marker_col = QVBoxLayout()
                marker_col.setSpacing(2)
                if noon is not None:
                    noon_row = QHBoxLayout()
                    noon_row.setSpacing(4)
                    noon_swatch = QFrame()
                    noon_swatch.setFixedSize(10, 2)
                    noon_swatch.setStyleSheet(f"background-color: {_DayNightBandChart._NOON_COLOR};")
                    noon_row.addWidget(noon_swatch)
                    noon_row.addWidget(QLabel(f"Solar noon {_fmt(noon)}"))
                    marker_col.addLayout(noon_row)
                if midnight is not None:
                    midnight_row = QHBoxLayout()
                    midnight_row.setSpacing(4)
                    midnight_swatch = QFrame()
                    midnight_swatch.setFixedSize(10, 2)
                    midnight_swatch.setStyleSheet(f"background-color: {_DayNightBandChart._MIDNIGHT_COLOR};")
                    midnight_row.addWidget(midnight_swatch)
                    midnight_row.addWidget(QLabel(f"Solar midnight {_fmt(midnight)}"))
                    marker_col.addLayout(midnight_row)
                marker_widget = QWidget()
                marker_widget.setLayout(marker_col)
                marker_widget.setObjectName("StatusHint")
                legend_grid.addWidget(marker_widget, 0, col, 3, 1, Qt.AlignmentFlag.AlignTop)

        fov_label = QLabel("")
        fov_label.setProperty("helpKey", "field of view fit")
        fov_label.setObjectName("StatusHint")
        fov_label.setWordWrap(True)
        content_layout.addWidget(fov_label)

        advisory_label = QLabel("")
        advisory_label.setProperty("helpKey", "advisories")
        advisory_label.setObjectName("StatusHint")
        advisory_label.setWordWrap(True)
        content_layout.addWidget(advisory_label)

        image_note_label = QLabel("")
        image_note_label.setProperty("helpKey", "image note")
        image_note_label.setObjectName("StatusHint")
        image_note_label.setWordWrap(True)
        content_layout.addWidget(image_note_label)

        results = QListWidget()
        results.setObjectName("TransparentList")   # shows the content-area background picture (theme.py)
        results.setProperty("helpKey", "results")
        results.setSpacing(4)
        results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content_layout.addWidget(results, 1)

        def _tile_row(card: QWidget):
            from PySide6.QtCore import QSize
            width = max(_TILE_MIN_WIDTH_PX, int(results.viewport().width() * _TILE_WIDTH_FRACTION))
            card.setFixedWidth(width)
            row_container = QWidget()
            row_layout = QHBoxLayout(row_container)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(card)
            row_layout.addStretch(1)
            return row_container, QSize(results.viewport().width(), card.sizeHint().height())

        def _show_searching_dialog(count: int):
            """Small modal-less notice naming how many objects are being ranked (no progress bar)."""
            from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout
            dlg = QDialog(self._window)
            dlg.setWindowTitle("What's Up Tonight")
            dlg.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
            dlg.setWindowModality(Qt.WindowModality.WindowModal)
            box = QVBoxLayout(dlg)
            label = QLabel(f"Analyzing {count} objects that meet criteria…")
            label.setContentsMargins(24, 16, 24, 16)
            box.addWidget(label)
            dlg.show()
            return dlg

        def _off_ui_thread(work):
            """Run *work* on a worker thread and return what it returns, painting the window meanwhile (ranking takes
            about ten seconds). Clicks and keys wait until it has finished."""
            future: concurrent.futures.Future = concurrent.futures.Future()

            def run() -> None:
                try:
                    future.set_result(work())
                except BaseException as exc:
                    future.set_exception(exc)

            threading.Thread(target=run, name="whats-up-rank", daemon=True).start()
            while not future.done():
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
                concurrent.futures.wait([future], timeout=0.02)
            return future.result()

        ranking = {"busy": False}

        def run_rank() -> None:
            if ranking["busy"]:
                return
            ranking["busy"] = True
            rank_btn.setEnabled(False)
            try:
                _rank()
            finally:
                ranking["busy"] = False
                rank_btn.setEnabled(True)

        def _rank() -> None:
            searching_dlg = None
            results.clear()
            fov_label.setText("")
            advisory_label.setText("")
            image_note_label.setText("")
            _refresh_day_night_band()
            self._window.statusBar().showMessage("Ranking…")
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                from galileo.planning.sky_atlas import SkyAtlas
                from galileo.planning.recommend import rank_tonight
                from galileo.library import prior_integration_hours

                location = _current_location()
                if location is None:
                    results.addItem("Set the active Observatory's latitude/longitude (top bar) first.")
                    self._window.statusBar().showMessage(
                        "What's Up Tonight needs an Observatory location.", 6000)
                    return

                night_date = date_edit.date().toString(Qt.DateFormat.ISODate)
                selected_catalogs = {cat for cat, cb in catalog_checks.items() if cb.isChecked()} or None
                magnitude_limit, altitude_limit = max_mag.value(), min_altitude.value()

                def find_candidates():
                    # Single stars aren't imaging targets here (double stars are); drop them before the cap.
                    from galileo.planning.sky_atlas import ObjectType
                    atlas = SkyAtlas()
                    found = atlas.filter(max_magnitude=magnitude_limit, catalogs=selected_catalogs)
                    found = [o for o in found if o.object_type != ObjectType.STAR]
                    return atlas, sorted(found, key=lambda o: not o.user_added)[:_MAX_CANDIDATES]  # searched objects first

                atlas, candidates = _off_ui_thread(find_candidates)
                searching_dlg = _show_searching_dialog(len(candidates))

                forecast, aurora, smoke = _off_ui_thread(lambda: _fetch_advisories(night_date))
                if forecast or aurora is not None or smoke is not None:
                    parts = [
                        _weather_summary_text(forecast),
                        _aurora_summary_text(aurora),
                        _smoke_summary_text(smoke),
                    ]
                    advisory_label.setText("  ·  ".join(parts))
                else:
                    advisory_label.setText(
                        "Weather/aurora/smoke advisories are only available for today's date.")

                train = _optical_train_for_fit()
                fov = _imager_fov_arcmin(train)
                if fov is not None:
                    train_name = getattr(train, "name", "") or "active train"
                    fov_label.setText(f"Ranking for {train_name}'s field of view: {fov[0]:.1f}′ × {fov[1]:.1f}′")
                elif train is not None:
                    fov_label.setText(
                        f"{getattr(train, 'name', '') or 'Active train'}: no camera pixel size/sensor "
                        "geometry configured — field-of-view fit not evaluated.")
                else:
                    fov_label.setText("No active optical train — field-of-view fit not evaluated.")
                recommendations = _off_ui_thread(lambda: rank_tonight(
                    location, train, candidates, forecast=forecast, night_date=night_date,
                    aurora_estimate=aurora, smoke_estimate=smoke,
                    library_lookup=lambda o: prior_integration_hours(o.primary_name),
                    min_altitude_deg=altitude_limit,
                ))
            except Exception:
                logger.exception("What's Up Tonight ranking failed")
                results.addItem("Ranking failed — see log for details.")
                self._window.statusBar().showMessage("What's Up Tonight ranking failed — see log.", 6000)
                return
            finally:
                if searching_dlg is not None:
                    searching_dlg.close()
                QApplication.restoreOverrideCursor()

            if not recommendations:
                results.addItem("Nothing observable tonight matches the current criteria.")
                self._window.statusBar().showMessage("No candidates found.", 4000)
                return

            shown = recommendations[:_MAX_SHOWN]
            self._window.statusBar().showMessage(
                f"Ranked {len(recommendations)} candidate(s) — showing the top {len(shown)}.", 4000)

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            charts: list = [None] * len(shown)
            try:
                charts = _off_ui_thread(
                    lambda: atlas.altitude_charts_batch([r.obj for r in shown], location, night_date))
            except Exception:
                logger.debug("Could not batch-compute altitude charts for What's Up Tonight", exc_info=True)
            finally:
                QApplication.restoreOverrideCursor()

            thumb_labels = []
            for rank, (rec, chart) in enumerate(zip(shown, charts, strict=True), start=1):
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, rec.obj)
                card, thumb_label = _build_tile(rank, rec, chart)
                row_container, size_hint = _tile_row(card)
                item.setSizeHint(size_hint)
                results.addItem(item)
                results.setItemWidget(item, row_container)
                thumb_labels.append(thumb_label)

            # Cached thumbnails only (a plain disk read) — this screen never downloads
            # images: fetching them per ranking run made it very slow to load. Images
            # are pre-loaded from Options > Planning (Download Catalog Images) or
            # by browsing the Targets page.
            from galileo.planning.sky_atlas import _cached_thumbnail, _thumbnail_field_arcmin
            from PySide6.QtGui import QPixmap

            loaded = 0
            for rec, thumb_label in zip(shown, thumb_labels, strict=True):
                obj = rec.obj
                field_arcmin = _thumbnail_field_arcmin(obj.size_arcmin)
                data = _cached_thumbnail(obj.ra_deg, obj.dec_deg, field_arcmin, field_arcmin)
                pixmap = QPixmap()
                if data and pixmap.loadFromData(data) and not pixmap.isNull():
                    thumb_label.setPixmap(pixmap.scaled(
                        _CARD_THUMB_PX, _CARD_THUMB_PX,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
                    ))
                    loaded += 1
            if loaded == len(shown):
                image_note_label.setText(f"Images: all {loaded} loaded from the local cache.")
            elif loaded:
                image_note_label.setText(
                    f"Images: {loaded} of {len(shown)} loaded from the local cache; the rest are not "
                    "downloaded here — load them in Options > Planning (Download Catalog Images).")
            else:
                image_note_label.setText(
                    "Images: none loaded — this screen does not download images. Load them in "
                    "Options > Planning (Download Catalog Images) to see them here.")

        rank_btn.clicked.connect(run_rank)
        date_edit.dateChanged.connect(lambda _=None: _refresh_day_night_band())
        _refresh_day_night_band()

        # Re-run whenever the screen is shown, so a newly entered Astrospheric key or a changed
        # Observatory location takes effect without restarting.
        from PySide6.QtCore import QEvent, QObject

        from contextlib import nullcontext
        window = self._window

        class _ShowWatcher(QObject):
            def eventFilter(self, obj, event) -> bool:
                if event.type() == QEvent.Type.Show:
                    from galileo.ui import startup_progress
                    with startup_progress.transient_progress(1) if window.isVisible() else nullcontext(False):
                        startup_progress.report("Computing tonight's sky")
                        _refresh_day_night_band()
                return False

        self._whats_up_show_watcher = _ShowWatcher(page)
        page.installEventFilter(self._whats_up_show_watcher)

        layout.addWidget(criteria)
        layout.addWidget(content, 1)
        return page
