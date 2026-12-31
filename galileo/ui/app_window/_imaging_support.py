# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Shared helpers the Imaging page and session/scheduler frame-capture paths both need: device-connection state, FITS header context, and mount slew-to-object handling."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging
import threading

from ._parallel_connect import take_prepared
from ._threads import run_off_ui

from galileo.exceptions import MountLimitError, MountParkedError, SlewObstructedError
from galileo.notices import WARNING, post_notice

from ._common import _camera_slot_label, _camera_backend_key_for_slot, _parse_alpaca_device_number, _PARKED_MESSAGE, _OBSTRUCTED_MESSAGE

logger = logging.getLogger(__name__)

_push_lock = threading.Lock()      # serialises _push_context_to_devices

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowImagingSupportMixin:
    def camera_not_connected_message(self: AppWindowState) -> str:
        """Why a screen can't capture: which camera the top-bar selector is on, and what to do."""
        from galileo.observatory import get_device_config
        name = _camera_slot_label(self._active_camera_slot)
        if self._current_pier is not None:
            try:
                cfg = get_device_config(self._current_pier, "camera", slot=self._active_camera_slot)
            except Exception:
                cfg = None
            if cfg is None:
                return (f"No {name} is configured for this Pier. Set one up on Equipment > Camera, "
                        "then choose it in the Camera selector at the top of the window.")
            if cfg.device_name:
                name = f"{name} ({cfg.device_name})"
        return (f"{name} is selected but not connected. Connect it on Equipment > Camera, or pick "
                "another camera in the Camera selector at the top of the window.")

    def _imaging_frame_context(self: AppWindowState, pier=None, camera_slot: str | None = None) -> dict:
        """What the Imaging page knows about the rig, as FITS header values for
        ``ImagingService.frame_context`` (IMG-150): telescope and camera, optics, the site, where the
        mount is pointing and what it is aiming at, and the focuser position. Whatever can't be found
        is left out; nothing here may stop a capture.

        *pier* defaults to the selected Pier. For any other Pier (a scheduled session running on
        a Pier that is not on screen, OBS-140) its own devices are used, with its primary camera
        and first optical tube since the top-bar selectors only describe the selected Pier.

        *camera_slot* names the camera whose details go in the header; a session passes its own,
        otherwise it is the top-bar selection (selected Pier) or the primary camera."""
        import asyncio
        from galileo.current_object import get_current_objects, pier_key
        from galileo.ui.imaging import format_dec_dms, format_ra_hms

        selected = self._current_pier
        pier = selected if pier is None else pier
        key = pier_key(pier)
        is_selected = key == pier_key(selected)
        camera_slot = camera_slot or (self._active_camera_slot if is_selected else "primary")

        context: dict = {}
        tube = self.active_optical_tube(pier)
        if tube is not None:
            context.update(telescope=tube.name, focal_length_mm=tube.focal_length_mm or None,
                           aperture_mm=tube.aperture_mm or None)
        camera_backend = self._camera_backends_by_pier.get(key, {}).get(_camera_backend_key_for_slot(camera_slot))
        camera_cfg = None
        if pier is not None:
            from galileo.observatory import get_device_config
            try:
                camera_cfg = get_device_config(pier, "camera", slot=camera_slot)
            except Exception:
                logger.exception("Could not load the camera's configuration for the FITS header")
        if camera_cfg is not None:
            context.update(instrument=camera_cfg.device_name or camera_cfg.sensor_name,
                           pixel_size_x_um=camera_cfg.pixel_size_um, pixel_size_y_um=camera_cfg.pixel_size_um,
                           bayer_pattern=camera_cfg.bayer_pattern)
        context.setdefault("instrument", getattr(camera_backend, "device_name", None))

        site_lat = site_long = None
        if pier is not None:
            try:
                observatory = pier.observatory
                site_lat, site_long = observatory.latitude, observatory.longitude
                context.update(site=observatory.name, observer=observatory.owner)
            except Exception:
                logger.exception("Could not read the Observatory for the FITS header")

        pointing = None
        mount_page = self._device_pages.get("mount") or {}
        mount = mount_page.get("adapter") if is_selected else (mount_page.get("adapter_for") or (lambda _k: None))(key)
        if mount is not None:
            try:
                status = asyncio.run(mount.get_status()) or {}
                ra_hours, dec = status.get("right_ascension"), status.get("declination")
                if ra_hours is not None and dec is not None:
                    from galileo.platesolve import mount_frame_to_j2000
                    pointing = mount_frame_to_j2000(ra_hours * 15.0, dec, status.get("equatorial_system"))
                context["pier_side"] = status.get("side_of_pier")
                if site_lat is None:
                    site_lat, site_long = status.get("site_latitude"), status.get("site_longitude")
            except Exception:
                logger.warning("Could not read the mount's position for the FITS header", exc_info=True)
        context.update(site_lat_deg=site_lat, site_long_deg=site_long)

        target = get_current_objects().get(pier)
        if target is not None:
            context.update(objctra=format_ra_hms(target.ra_deg), objctdec=format_dec_dms(target.dec_deg))
        aim = pointing or ((target.ra_deg, target.dec_deg) if target is not None else None)
        if aim is not None:
            context.update(ra_deg=aim[0], dec_deg=aim[1])

        focuser_page = self._device_pages.get("focuser") or {}
        focuser = (focuser_page.get("get_adapter") or (lambda: None))() if is_selected else (
            focuser_page.get("adapter_for") or (lambda _k: None))(key)
        position = getattr(focuser, "position", None)
        if isinstance(position, int) and position > 0:
            context["focus_position"] = position
        return {key: value for key, value in context.items() if value not in (None, "")}

    def _mount_to_object(self: AppWindowState, action: str, obj: dict, then_solve: bool = False) -> bool:
        """Point the current Pier's mount at a Star Atlas *obj*: ``"goto"`` slews
        to it, ``"sync"`` tells the mount it is already pointing there. With
        *then_solve*, a goto is followed by a plate solve once the slew has
        finished (Goto and Centre). Uses the
        connection made on the Equipment > Mount page (which is reset whenever
        the Pier changes) and reports the outcome on the status bar. Returns
        whether the command was sent."""
        import asyncio
        import datetime as dt
        from galileo.planning import star_atlas as sa

        verb = "Goto" if action == "goto" else "Sync"
        adapter = (self._device_pages.get("mount") or {}).get("adapter")
        if adapter is None:
            logger.warning("Mount %s to %s not sent: no mount is connected", action, obj["name"])
            self._window.statusBar().showMessage(
                f"{verb}: no mount is connected — connect it on Equipment > Mount.", 6000)
            return False
        if obj["alt"] < 0:
            logger.warning("Mount %s to %s not sent: it is below the horizon (alt %.1f°)", action, obj["name"], obj["alt"])
            if action == "goto":
                post_notice("slew.below_horizon", "Slew target is below the horizon",
                            f"{obj['name']} is at Alt {obj['alt']:.1f}°. The slew was not sent.", WARNING)
            self._window.statusBar().showMessage(
                f"{verb}: {obj['name']} is below the horizon at this time and place.", 6000)
            return False
        ra_deg, dec_deg = obj["ra_deg"], obj["dec_deg"]      # the atlas holds J2000
        try:
            if (asyncio.run(adapter.get_status()) or {}).get("equatorial_system") != "J2000":
                # Every other mount takes coordinates of date (JNow).
                jd = sa.julian_date(dt.datetime.now(dt.UTC).replace(tzinfo=None))
                ra_deg, dec_deg = (float(v) for v in sa.precess_from_j2000(ra_deg, dec_deg, jd))
            if action == "goto":
                asyncio.run(adapter.slew_to_coordinates(ra_deg, dec_deg))
            else:
                asyncio.run(adapter.sync_to_coordinates(ra_deg, dec_deg))
        except MountParkedError:
            self._window.statusBar().showMessage(f"{verb}: {_PARKED_MESSAGE}", 6000)
            return False
        except SlewObstructedError:
            self._window.statusBar().showMessage(f"{verb}: {_OBSTRUCTED_MESSAGE}", 6000)
            return False
        except MountLimitError as exc:
            self._window.statusBar().showMessage(f"{verb}: {exc}", 8000)
            return False
        except Exception:
            logger.exception("Mount %s to %s failed", action, obj["name"])
            self._window.statusBar().showMessage(f"{verb} to {obj['name']} failed — see log.", 6000)
            return False
        logger.info("Mount: %s to %s (RA %.4fh Dec %.4f°)", action, obj["name"], ra_deg / 15.0, dec_deg)
        self._window.statusBar().showMessage(
            f"Slewing the mount to {obj['name']}." if action == "goto" else f"Mount synced to {obj['name']}.", 4000)
        if action == "goto":
            # IMG-140: where the mount was sent is now the current object. Without this the solve that follows
            # (Goto and Centre, Auto-Centre) would slew straight back to the previously selected one.
            if self._current_pier is not None:
                self._set_current_object(obj)
            self._track_when_slew_finishes(adapter, obj, then=self._solve_after_goto if then_solve else None)
        return True

    def _solve_after_goto(self: AppWindowState) -> None:
        """Start the Solve page's capture-and-solve once a Goto and Centre slew has settled."""
        start = (self._device_pages.get("solve") or {}).get("capture_and_solve")
        if start is None:
            return
        self._window.statusBar().showMessage("Slew finished — starting plate solve.", 4000)
        start()

    def _connect_device_adapter(
        self: AppWindowState, category, driver: str, server: str, port: int, device_name: str, configure=None,
        slot: str = "primary",
    ):
        """Instantiate and connect one device backend for *category*, or
        return ``None`` (having logged why) on failure. Shared by any
        Equipment page that needs a live per-device connection — the
        Camera page's auto-connect and the Focuser page's per-panel Connect
        and status polling. *configure*, if given, is called with the new
        adapter just before it connects (the Focuser page applies its saved
        mode and travel limits that way). *slot* names the device's place on the Pier
        (the Focuser's second panel is ``focuser_2``); it matters only when devices are
        held in the device service (see ``galileo.desktop_devices``)."""
        from galileo import connect_status, desktop_devices
        from galileo.notices import note_connect_failure
        from galileo.ui import startup_progress
        target = f"{device_name or category} at {server}:{port}"
        startup_progress.begin_detail(f"Connecting to {target}")
        try:
            found, adapter = take_prepared(self, category, driver, server, port, device_name)
            if found:                            # connected with the others of its Startup Sequence number
                if adapter is None:
                    raise RuntimeError("it did not connect (see above)")
                if configure is not None:
                    configure(adapter)
            elif not self._server_reachable(server, port):
                raise RuntimeError(f"{server}:{port} did not answer")
            elif desktop_devices.enabled() and self._current_pier is not None:
                adapter = desktop_devices.connect(self._current_pier, category, slot, driver, server, port,
                                                  device_name, configure)
                if adapter is None:
                    raise RuntimeError("the device service could not connect it")
            else:
                adapter = self._make_adapter(category, driver, server, port, device_name)
                if configure is not None:
                    configure(adapter)
                connect_status.run(adapter.connect())
        except Exception:
            logger.exception("Could not connect %s %r at %s:%s", category, device_name, server, port)
            startup_progress.end_detail(f"Failed to connect to {target}", False)
            note_connect_failure(device_name or str(category))
            return None
        startup_progress.end_detail(f"Connected to {target}", True)
        self._devices_connected += 1
        self._push_context_to_devices([adapter])
        return adapter

    def _server_reachable(self: AppWindowState, server: str, port: int) -> bool:
        """Quick TCP probe (2 s) before a device connect. A Pier switch connects every device of the Pier on the UI
        thread, and an unreachable host that drops packets makes each one wait out the full connect timeout (10 s for
        INDI) — a Pier with nine devices on one such host froze the window for over a minute. During a switch the
        answer is remembered per server so only the first device pays; outside one every connect is probed afresh.
        A localhost/empty server is not probed (the adapters report their own errors there)."""
        import socket
        if not server or not port:
            return True
        cache = self.__dict__.setdefault("_probe_cache", {})
        if not getattr(self, "_pier_switching", False):
            cache.clear()
        key = (server, int(port))
        if key in cache:
            return cache[key]
        try:
            with socket.create_connection(key, timeout=2.0):
                ok = True
        except OSError:
            ok = False
            logger.warning("%s:%s is not reachable; skipping its devices for now", server, port)
        if getattr(self, "_pier_switching", False):
            cache[key] = ok
        return ok

    @staticmethod
    def _make_adapter(category, driver: str, server: str, port: int, device_name: str):
        """Instantiate (without connecting) the INDI or Alpaca backend for one
        scanned device. *device_name* is the scan-result label: an INDI device
        name, or an Alpaca ``"Name (#N)"`` label carrying the device number."""
        if driver == "INDI":
            from galileo.adapters.indi import get_adapter_class
            return get_adapter_class(category)(host=server, port=port, device_name=device_name)
        from galileo.adapters.alpaca import get_adapter_class
        kwargs = {}
        device_number = _parse_alpaca_device_number(device_name)
        if device_number is not None:
            kwargs["device_number"] = device_number
        return get_adapter_class(category)(host=server, port=port, **kwargs)

    @staticmethod
    def _make_aux_server_panel(server: str, port: int):
        """A not-yet-connected server-level INDI browser for the Aux page (EQP-AUX-020)."""
        from galileo.adapters.indi import IndiServerPanel
        return IndiServerPanel(host=server, port=port)

    def _lookup_driver_info(self: AppWindowState, category, driver: str, server: str, port: int, device_name: str) -> dict:
        """Read one device's driver name/version *without connecting it* (see
        ``DeviceBackend.get_driver_info``), for the Equipment pages' "Driver
        info" row as soon as a device is picked. Returns ``{}`` if no device is
        chosen or the lookup fails (logged; the row then shows a dash)."""
        if not device_name:
            return {}
        import asyncio
        try:
            adapter = self._make_adapter(category, driver, server or "localhost", port, device_name)
            return asyncio.run(adapter.get_driver_info()) or {}
        except Exception:
            logger.exception("Could not read driver info for %r at %s:%s", device_name, server, port)
            return {}

    @staticmethod
    def _build_driver_info_row() -> tuple:
        """The "Driver info" / "Driver version" pair every Equipment page
        shows (laid out as on the Filter Wheel page). Returns ``(layout,
        apply)`` where ``apply(info)`` fills it from a ``get_driver_info()``
        dict — a dash for anything missing, or for ``None``/``{}`` when
        nothing is known yet."""
        from PySide6.QtWidgets import QHBoxLayout, QFormLayout, QLabel

        row = QHBoxLayout()
        info_form = QFormLayout()
        info_value = QLabel("—")
        info_form.addRow("Driver info", info_value)
        row.addLayout(info_form)
        version_form = QFormLayout()
        version_value = QLabel("—")
        version_form.addRow("Driver version", version_value)
        row.addLayout(version_form)
        row.addStretch(1)

        def apply(info: dict | None) -> None:
            info = info or {}
            info_value.setText(info.get("driver_info") or "—")
            version_value.setText(info.get("driver_version") or "—")

        return row, apply

    def _push_context_to_devices(self: AppWindowState, adapters=None) -> None:
        """Send the current UTC time, the Observatory's location and the active optical
        tube's focal length and aperture to INDI devices (every connected one by default).
        Done on connect and when the optics selection changes. Best effort: never stops
        a connect or an optics change."""
        import asyncio
        site = {}
        pier = self._current_pier
        if pier is not None:
            try:
                obs = pier.observatory
                site = {"latitude": obs.latitude, "longitude": obs.longitude,
                            "elevation": getattr(obs, "elevation_m", None)}
            except Exception:
                logger.exception("Could not read the Observatory location to send to the devices")
        def optics_of(tube) -> dict:
            return {"focal_length_mm": getattr(tube, "focal_length_mm", 0.0) or 0.0,
                    "aperture_mm": getattr(tube, "aperture_mm", 0.0) or 0.0}

        tube = self.active_optical_tube()
        optics = optics_of(tube)
        # A device associated with a tube on the Optics page (a guide camera behind its own
        # guide scope) gets that tube's optics, not the selected tube's.
        owned: dict[str, dict] = {}
        if pier is not None:
            try:
                from galileo.observatory import get_device_config, list_optical_tubes
                for owner in list_optical_tubes(pier):
                    for key in owner.associated:
                        category, _, slot = key.partition(":")
                        cfg = get_device_config(pier, category, slot=slot)
                        if cfg is not None and cfg.device_name:
                            owned[cfg.device_name] = optics_of(owner)
            except Exception:
                logger.exception("Could not work out which optical tube each device sits behind")
        if adapters is None:
            adapters = list(self._camera_backends.values())
            adapters += [page.get("adapter") for page in self._device_pages.values()
                         if isinstance(page, dict)]
        sends = [(adapter, {**site, **owned.get(getattr(adapter, "device_name", None), optics)})
                 for adapter in adapters if adapter is not None and hasattr(adapter, "push_context")]
        # Devices on the same INDI servers that Galileo doesn't drive (a PHD2-owned guide camera).
        servers = {(a.host, a.port) for a in adapters if getattr(a, "backend", "") == "indi"}
        per_device = {name: (o["focal_length_mm"], o["aperture_mm"]) for name, o in owned.items()}

        def send() -> None:
            with _push_lock:             # one push at a time: a slow mount driver refuses overlapping commands
                for adapter, context in sends:
                    try:
                        asyncio.run(adapter.push_context(**context))
                    except Exception:
                        logger.exception("Could not push context to %r", getattr(adapter, "device_name", adapter))
                if servers:
                    from galileo.adapters.indi._base import push_optics_to_server
                    for host, port in servers:
                        try:
                            asyncio.run(push_optics_to_server(host, port, optics["focal_length_mm"],
                                                              optics["aperture_mm"], per_device))
                        except Exception:
                            logger.exception("Could not push optics to the INDI server at %s:%s", host, port)

        if sends or servers:             # a slow mount driver takes up to 15 s a step: never on the UI thread
            run_off_ui(self._window, object(), send)

    def _connect_camera_device(self: AppWindowState, slot_label: str, driver: str, server: str, port: int, device_name: str) -> None:
        """Connect one camera device — shared by the Camera page's Primary
        and any additional camera panels, which share a connection
        (driver/server/port) but are otherwise independent devices, each
        connected separately."""
        from galileo.core.devices import DeviceCategory
        slot = "primary" if slot_label.lower().startswith("primary") else slot_label.lower().replace(" ", "_")
        adapter = self._connect_device_adapter(DeviceCategory.CAMERA, driver, server, port, device_name, slot=slot)
        if adapter is None:
            self._window.statusBar().showMessage(
                f"Could not connect to saved {slot_label} {device_name!r} — see log.", 6000
            )
            return
        self._camera_backends[slot_label] = adapter
        self._refresh_camera_combo()      # the selector shows which cameras are connected
        self._window.statusBar().showMessage(f"Connected to {slot_label} {device_name!r}.", 4000)
        self._start_cooling_on_connect(slot, adapter)

    def _start_cooling_on_connect(self: AppWindowState, slot: str, adapter) -> None:
        """EQP-CAM-050: start the cooler of a just-connected camera whose *Cool on connect* is saved on, and
        tick the Imaging page's Cooler on box to match."""
        import asyncio
        from galileo.camera_cooling import cool_on_connect
        try:
            target = asyncio.run(cool_on_connect(self._current_pier, slot, adapter))
        except Exception:
            logger.exception("Could not start cooling the camera in slot %r", slot)
            self._window.statusBar().showMessage("Camera connected, but cooling could not be started — see log.", 8000)
            return
        if target is None:
            return
        self._window.statusBar().showMessage(f"Camera connected; cooling to {target:g} °C.", 6000)
        ui = self.__dict__.get("_imaging_ui")
        if ui and slot == self._active_camera_slot:      # the box shows the selected camera's cooler
            ui["cooler_check"].blockSignals(True)         # already sent; ticking must not send it again
            ui["cooler_check"].setChecked(True)
            ui["cooler_check"].blockSignals(False)
