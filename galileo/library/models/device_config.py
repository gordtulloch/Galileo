# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Persisted per-Pier device configuration (Equipment page Save button).

One record per (Pier, device category, slot) holds the driver/server/port and
the device name picked from the last scan, so the Equipment page's fields —
and the camera's auto-connect-at-startup behaviour — survive an application
restart. Distinct from ``galileo.equipment.profiles``' file-based named
profiles: this is the live "what is Pier X's camera right now" setting the
top bar's Observatory/Pier selectors already read and write against.

*slot* distinguishes multiple devices sharing one category and one physical
connection — currently only used by Camera, where any number of additional,
non-guide cameras (e.g. a Seestar S30 Pro's wide-field camera, exposed as a
second device on the same Alpaca/INDI server) can be added from the Camera
page's "+" control and are saved as slots ``"camera_2"``, ``"camera_3"``, …
alongside the always-present ``"primary"`` imaging camera. Every other
category always uses ``"primary"``.
"""

from __future__ import annotations

import peewee as pw

from galileo.library.models.base import BaseModel
from galileo.library.models.observatory import PierRecord

PRIMARY_SLOT = "primary"


class DeviceConfigRecord(BaseModel):
    """One saved device-category/slot configuration, scoped to its owning Pier."""

    pier = pw.ForeignKeyField(PierRecord, backref="device_configs", on_delete="CASCADE")
    category = pw.TextField()
    slot = pw.TextField(default=PRIMARY_SLOT)
    driver = pw.TextField()
    server = pw.TextField()
    port = pw.IntegerField()
    device_name = pw.TextField(null=True)
    # Startup Sequence (EQP-100): the order devices are connected in, 1 (first) to 10.
    startup_order = pw.IntegerField(default=5)
    # Camera-specific configuration, either typed in by hand or fetched live
    # from the device's own standard properties (ASCOM PixelSizeX/Y and
    # CameraXSize/YSize, or INDI's CCD_INFO vector) via a "Download Info"
    # button — see galileo.adapters.alpaca/indi's get_sensor_info().
    pixel_size_um = pw.FloatField(null=True)
    sensor_width_px = pw.IntegerField(null=True)
    sensor_height_px = pw.IntegerField(null=True)
    sensor_name = pw.TextField(null=True)
    # Layout of a one-shot-colour sensor's 2x2 colour-filter mosaic, used to
    # debayer the Imaging preview (IMG-110). Set by hand on the Camera page.
    bayer_pattern = pw.TextField(default="RGGB")
    is_osc = pw.BooleanField(default=False)     # one-shot colour: filter is "OSC" (EQP-CAM-060)
    # Full-well capacity in electrons, set by hand on the Camera page. Feeds
    # the Flat Assistant's target-ADU calculation (CAL-010).
    max_well_depth = pw.IntegerField(null=True)
    # Preferred gain/offset, set by hand on the Camera page; the Imaging page is initialised with
    # them when this camera (or its Pier) is selected. NULL = not set.
    default_gain = pw.IntegerField(null=True)
    default_offset = pw.IntegerField(null=True)
    # Camera-only (EQP-CAM-050): switch the cooler on as the camera connects (Camera page), and the
    # Target last set for it on the Imaging page (NULL = never set).
    cool_on_connect = pw.BooleanField(default=False)
    cool_target_c = pw.FloatField(null=True)
    # Flat-panel-only: "Flat Panel" (motorized cover + light, Alnitak
    # Flip-Flat style) or "Observatory Panel" (a fixed, light-only panel with
    # no motorized cover) -- the same two names galileo.calibration's
    # FLAT_METHODS uses for these sources on the Flats Assistant. Set by hand
    # on the Flat Panel page; toggles whether its Park/Unpark controls are
    # shown (EQP-FP-010).
    panel_type = pw.TextField(default="Flat Panel")
    # Focuser-only: the saved "emergency" position to return to when wildly out of focus (set on
    # the Focus screen or Equipment > Focuser); NULL = none saved. Per focuser (per slot).
    emergency_focus = pw.IntegerField(null=True)
    # Focuser-only (EQP-FOC-040/050): "Absolute" or "Pulse" (timed moves, no position readout), the
    # last known position (a pulse focuser's dead-reckoned one, kept across restarts), and the
    # user-calibrated travel limits that guard against the physical stops. NULL = not set.
    focuser_mode = pw.TextField(default="Absolute")
    focuser_position = pw.IntegerField(null=True)
    travel_min = pw.IntegerField(null=True)
    travel_max = pw.IntegerField(null=True)
    # Mount-only: the Mount page's "Meridian Flip" and "Limits" sections (EQP-MNT-060/070).
    flip_enabled = pw.BooleanField(default=False)
    flip_ha_deg = pw.FloatField(default=5.0)
    alt_limits_enabled = pw.BooleanField(default=False)
    min_alt = pw.FloatField(default=0.0)
    max_alt = pw.FloatField(default=90.0)
    alt_tracking_only = pw.BooleanField(default=False)
    ha_limits_enabled = pw.BooleanField(default=False)
    max_ha_hours = pw.FloatField(default=2.0)

    class Meta:
        table_name = "device_configs"
        indexes = ((("pier", "category", "slot"), True),)
