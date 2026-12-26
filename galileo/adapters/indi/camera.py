# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""INDI adapter(s) for camera devices."""

from __future__ import annotations

import asyncio
import logging
import socket
import sys
from pathlib import Path

from galileo.adapters import indi_client as ic
from galileo.adapters.indi._base import IndiAdapter
from galileo.core.capabilities import DeviceCapabilities
from galileo.core.devices import DeviceCategory
from galileo.exceptions import DeviceError, DevicePropertyError

logger = logging.getLogger(__name__)


class IndiCameraAdapter(IndiAdapter):
    """INDI camera adapter (EQP-CAM-010 … EQP-CAM-040), for drivers exposing
    the standard ``INDI::CCD`` properties."""

    _FRAME_TYPES = (("dark", "FRAME_DARK"), ("bias", "FRAME_BIAS"), ("flat", "FRAME_FLAT"))

    def __init__(self, host: str = "localhost", port: int = 7624, **kwargs) -> None:
        super().__init__(DeviceCategory.CAMERA, host, port, **kwargs)
        self._image_data = None
        self._blob_seq0 = 0
        self._exposure_s = 0.0
        # Aborts so far, and how many there had been when the current exposure started.
        self._aborts = 0
        self._aborts0 = 0
        # Saving on this machine (IMG-250). _shares_disk: None until an exposure has proved that the
        # driver's files appear here, then True or False, for the folder in _probed_dir.
        self._shares_disk: bool | None = None
        self._probed_dir = ""
        self._upload = "UPLOAD_CLIENT"
        self._path_seq0 = 0
        self.last_upload_file: Path | None = None

    supports_upload_mode = True

    def _server_is_this_machine(self) -> bool:
        """Whether a file the driver writes can be expected to appear in this machine's folders.
        Never on Windows: indiserver doesn't run natively there, so even "localhost" is WSL or a
        container, with different paths."""
        if sys.platform == "win32":
            return False
        host = self.host.lower().removesuffix(".local")
        if host in ("localhost", "::1", socket.gethostname().lower().removesuffix(".local")):
            return True
        return host.startswith("127.")

    def _on_connected(self) -> None:
        self._shares_disk = None
        # Without this the server never sends this client the image BLOB.
        self._c().enable_blob(self.device_name, "Also", "CCD1")

    def get_capabilities(self) -> DeviceCapabilities:
        if self._client is None:
            return DeviceCapabilities()
        binning = self._client.get_property(self.device_name, "CCD_BINNING")
        def max_bin(el):
            return int(binning.elements[el].max or 1) if binning and el in binning.elements else 1

        return DeviceCapabilities(
            has_cooler=self._has("CCD_TEMPERATURE"),
            can_set_gain=self._has("CCD_GAIN") or self._sw_or_num_gain() is not None,
            can_set_offset=self._has("CCD_OFFSET") or self._num("CCD_CONTROLS", "Offset") is not None,
            can_bin=binning is not None and binning.perm != "ro",
            max_bin_x=max_bin("HOR_BIN"),
            max_bin_y=max_bin("VER_BIN"),
            has_shutter=self._has("CCD_FRAME_TYPE"),
            sensor_width=int(self._num("CCD_INFO", "CCD_MAX_X") or 0),
            sensor_height=int(self._num("CCD_INFO", "CCD_MAX_Y") or 0),
            pixel_size_x=self._num("CCD_INFO", "CCD_PIXEL_SIZE_X") or self._num("CCD_INFO", "CCD_PIXEL_SIZE") or 0.0,
            pixel_size_y=self._num("CCD_INFO", "CCD_PIXEL_SIZE_Y") or self._num("CCD_INFO", "CCD_PIXEL_SIZE") or 0.0,
        )

    def _sw_or_num_gain(self) -> float | None:
        # Older drivers expose gain through the generic CCD_CONTROLS vector.
        return self._num("CCD_CONTROLS", "Gain")

    def _frame_type_element(self, frame_type: str) -> str:
        lowered = frame_type.lower()
        for needle, element in self._FRAME_TYPES:
            if needle in lowered:
                return element
        return "FRAME_LIGHT"

    def _prepare_transfer(self, upload: str = "download", upload_dir: str = "") -> None:
        """Make sure the finished frame reaches Galileo as an uncompressed FITS: sent to *this*
        client, or, when *upload* is ``local``/``both`` and the INDI server is on this machine,
        written by the driver into *upload_dir*. Until one exposure has shown that the driver's
        files really appear here, the frame is also sent, so none can be lost."""
        client = self._c()
        mode = "UPLOAD_CLIENT"
        if upload_dir != self._probed_dir:
            self._shares_disk, self._probed_dir = None, upload_dir
        if (upload in ("local", "both") and upload_dir and self._shares_disk is not False
                and self._server_is_this_machine()
                and all(self._has(p) for p in ("UPLOAD_MODE", "UPLOAD_SETTINGS", "CCD_FILE_PATH"))):
            Path(upload_dir).mkdir(parents=True, exist_ok=True)
            client.send_text(self.device_name, "UPLOAD_SETTINGS",
                             {"UPLOAD_DIR": upload_dir, "UPLOAD_PREFIX": "galileo_XXX"})
            mode = "UPLOAD_LOCAL" if upload == "local" and self._shares_disk else "UPLOAD_BOTH"
        self._upload = mode
        current = client.get_property(self.device_name, "UPLOAD_MODE")
        if current is not None and mode in current.elements:
            # Always sent: the cached switch may not yet show what the last exposure set.
            self._select("UPLOAD_MODE", mode)
        for prop, wanted in (("CCD_TRANSFER_FORMAT", "FORMAT_FITS"),
                             ("CCD_COMPRESSION", "CCD_RAW")):
            found = client.get_property(self.device_name, prop)
            if found is not None and not found.value(wanted) and wanted in found.elements:
                self._select(prop, wanted)

    async def start_exposure(self, duration: float, gain: int = 0, offset: int = 0,
                              binning: int = 1, frame_type: str = "Light", binning_y: int = 0,
                              upload: str = "download", upload_dir: str = "") -> None:
        self._log_interaction("start_exposure", duration=duration, gain=gain, offset=offset,
                               binning=binning, frame_type=frame_type)
        self._require("CCD_EXPOSURE")
        self._prepare_transfer(upload, upload_dir)
        # gain/offset default to 0 meaning "leave as configured" — a camera's
        # real gain is usually set by the user on the driver, and 0 is also
        # the signature's default, so only an explicit nonzero value is applied.
        if gain:
            if self._has("CCD_GAIN"):
                self._set_num("CCD_GAIN", {"GAIN": gain})
            elif self._sw_or_num_gain() is not None:
                self._set_num("CCD_CONTROLS", {"Gain": gain})
        if offset:
            if self._has("CCD_OFFSET"):
                self._set_num("CCD_OFFSET", {"OFFSET": offset})
            elif self._num("CCD_CONTROLS", "Offset") is not None:      # ZWO and similar drivers
                self._set_num("CCD_CONTROLS", {"Offset": offset})
            else:
                logger.warning("%s has no offset control; exposing without setting offset %s",
                               self.device_name, offset)
        binning_y = binning_y or binning
        if self._has("CCD_BINNING") and (self._num("CCD_BINNING", "HOR_BIN") != binning
                                          or self._num("CCD_BINNING", "VER_BIN") != binning_y):
            self._set_num("CCD_BINNING", {"HOR_BIN": binning, "VER_BIN": binning_y})
        if self._has("CCD_FRAME_TYPE"):
            self._select("CCD_FRAME_TYPE", self._frame_type_element(frame_type))
        self._exposure_s = float(duration)
        self._blob_seq0 = self._c().blob_seq(self.device_name, "CCD1")
        self._path_seq0 = self._c().blob_seq(self.device_name, "CCD_FILE_PATH")     # any property's update count
        self.last_upload_file = None
        self._aborts0 = self._aborts
        self._c().send_number(self.device_name, "CCD_EXPOSURE", {"CCD_EXPOSURE_VALUE": duration})

    async def read_gain_offset(self) -> dict:
        """The gain and offset the driver currently reports (``None`` where it has no such control), for
        the frame's header. The client only updates these from the driver, never from what was sent."""
        def first(*sources):
            for prop, element in sources:
                value = self._num(prop, element)
                if value is not None:
                    return value
            return None
        return {"gain": first(("CCD_GAIN", "GAIN"), ("CCD_CONTROLS", "Gain")),
                "offset": first(("CCD_OFFSET", "OFFSET"), ("CCD_CONTROLS", "Offset"))}

    async def abort_exposure(self) -> None:
        self._log_interaction("abort_exposure")
        self._set_sw("CCD_ABORT_EXPOSURE", {"ABORT": True})
        # An aborted exposure sends neither a frame nor an alert, so end the wait for one here.
        self._aborts += 1
        self._c().wake()

    def _aborted(self) -> bool:
        return self._aborts != self._aborts0

    async def get_image_array(self):
        """Wait for the exposure started by :meth:`start_exposure` to finish
        downloading, and return it as a numpy array (FITS is the only
        transfer format Galileo works with)."""
        client = self._c()
        name = self.device_name

        if self._upload == "UPLOAD_LOCAL":
            return await self._read_saved_file()

        def _ready() -> bool:
            return (client.blob_seq(name, "CCD1") > self._blob_seq0
                    or client.get_state(name, "CCD_EXPOSURE") == ic.ALERT
                    or self._aborted())

        # Exposure time plus generous margin for readout and a slow Wi-Fi download.
        await asyncio.to_thread(client.wait_for, _ready, self._exposure_s + 90.0, "the exposure to download", name)
        if client.blob_seq(name, "CCD1") <= self._blob_seq0:
            if self._aborted():
                raise DeviceError(f"INDI camera {name!r}: the exposure was aborted.")
            last = client.last_message(name) or "no message from driver"
            if self._upload == "UPLOAD_BOTH" and not self._shares_disk:
                self._shares_disk = False      # the driver may be unable to write the folder: download from now on
            raise DeviceError(f"INDI camera {name!r} exposure failed: {last}")
        blob = client.latest_blob(name, "CCD1")
        if blob is None:
            raise DeviceError(f"INDI camera {name!r} reported an image but sent no data.")
        self._image_data = await asyncio.to_thread(self._decode_fits, *blob)
        if self._upload == "UPLOAD_BOTH":
            self.last_upload_file = self._driver_file()
            self._shares_disk = self.last_upload_file is not None
            if not self._shares_disk:
                logger.info("INDI camera %r: its saved files don't appear on this machine; downloading instead.", name)
        return self._image_data

    def _driver_file(self) -> Path | None:
        """The file the driver reports having saved for this exposure, if it is readable here."""
        client = self._c()
        if client.blob_seq(self.device_name, "CCD_FILE_PATH") <= self._path_seq0:
            return None
        text = client.get_text(self.device_name, "CCD_FILE_PATH", "FILE_PATH")
        path = Path(text) if text else None
        return path if path is not None and path.is_file() else None

    async def _read_saved_file(self):
        """The frame the driver wrote to the local folder (nothing is sent over the connection)."""
        client = self._c()
        name = self.device_name

        def _ready() -> bool:
            return (client.blob_seq(name, "CCD_FILE_PATH") > self._path_seq0
                    or client.get_state(name, "CCD_EXPOSURE") == ic.ALERT
                    or self._aborted())

        await asyncio.to_thread(client.wait_for, _ready, self._exposure_s + 90.0, "the exposure to be saved", name)
        path = self._driver_file()
        if path is None and self._aborted():
            raise DeviceError(f"INDI camera {name!r}: the exposure was aborted.")
        if path is None:
            self._shares_disk = None           # check again with the next exposure
            last = client.last_message(name) or "no message from driver"
            raise DeviceError(f"INDI camera {name!r} did not save a readable image: {last}")
        data = await asyncio.to_thread(path.read_bytes)
        self._image_data = await asyncio.to_thread(self._decode_fits, data, path.suffix)
        self.last_upload_file = path
        return self._image_data

    @staticmethod
    def _decode_fits(data: bytes, fmt: str):
        if "fit" not in fmt.lower():
            raise DevicePropertyError(
                f"INDI camera sent an image in unsupported format {fmt!r}; Galileo needs FITS "
                "(set the driver's transfer format to FITS)."
            )
        import io

        from astropy.io import fits
        with fits.open(io.BytesIO(data), memmap=False) as hdul:
            return hdul[0].data      # memmap=False: already in memory, valid after the file closes

    async def set_temperature(self, temp_c: float) -> None:
        self._log_interaction("set_temperature", temp_c=temp_c)
        self._set_num("CCD_TEMPERATURE", {"CCD_TEMPERATURE_VALUE": temp_c})
        if self._has("CCD_COOLER") and not self._sw("CCD_COOLER", "COOLER_ON"):
            self._set_sw("CCD_COOLER", {"COOLER_ON": True, "COOLER_OFF": False})

    def get_temperature(self) -> float:
        """Sensor temperature in °C, or NaN if the driver reports none."""
        value = self._num("CCD_TEMPERATURE", "CCD_TEMPERATURE_VALUE")
        return float("nan") if value is None else value

    def get_cooler_power(self) -> float:
        return self._num("CCD_COOLER_POWER", "CCD_COOLER_VALUE") or 0.0

    async def set_cooler(self, on: bool) -> None:
        """Switch the cooler on or off without touching the target temperature."""
        self._log_interaction("set_cooler", on=on)
        if self._has("CCD_COOLER"):
            self._set_sw("CCD_COOLER", {"COOLER_ON": on, "COOLER_OFF": not on})

    async def read_cooling(self) -> dict:
        """Live cooling state: sensor ``temperature`` (°C, NaN if unknown), ``power`` (%),
        ``cooler_on`` (None if the driver has no cooler switch) and the ``target`` (°C or None)."""
        return {
            "temperature": self.get_temperature(),
            "power": self.get_cooler_power(),
            "cooler_on": self._sw("CCD_COOLER", "COOLER_ON") if self._has("CCD_COOLER") else None,
            "target": None,
        }

    async def warm_up(self) -> None:
        self._log_interaction("warm_up")
        self._set_sw("CCD_COOLER", {"COOLER_ON": False, "COOLER_OFF": True})

    async def get_sensor_info(self) -> dict:
        """Live-query this camera's sensor configuration from INDI's standard
        ``CCD_INFO`` property vector — the "Download Info" action on the
        Equipment Camera page. INDI has no separate sensor-model property, so
        ``sensor_name`` is the INDI device name, which drivers normally set to
        the camera model."""
        pixel = self._num("CCD_INFO", "CCD_PIXEL_SIZE") or self._num("CCD_INFO", "CCD_PIXEL_SIZE_X")
        width, height = self._num("CCD_INFO", "CCD_MAX_X"), self._num("CCD_INFO", "CCD_MAX_Y")
        return {
            "pixel_size_um": pixel,
            "sensor_width_px": int(width) if width else None,
            "sensor_height_px": int(height) if height else None,
            "sensor_name": self.device_name or None,
        }

    async def get_max_adu(self) -> int | None:
        """The largest pixel value this camera reports, from ``CCD_INFO``'s bits per pixel."""
        bits = self._num("CCD_INFO", "CCD_BITSPERPIXEL")
        return 2 ** int(bits) - 1 if bits and 0 < bits <= 32 else None

    async def get_bayer_pattern(self) -> str | None:
        """The Bayer pattern of the frames this camera delivers, from INDI's standard ``CCD_CFA``
        vector (``CFA_TYPE`` plus the ``CFA_OFFSET_X/Y`` of the first pixel), or ``None`` for a
        mono camera, which has no such vector."""
        from galileo.debayer import pattern_from_cfa

        def offset(name: str) -> int:
            try:
                return int(float(self._txt("CCD_CFA", name) or 0))
            except ValueError:
                return 0

        return pattern_from_cfa(self._txt("CCD_CFA", "CFA_TYPE"), offset("CFA_OFFSET_X"), offset("CFA_OFFSET_Y"))


class IndiCameraSimulator(IndiCameraAdapter):
    """Simulator camera backend for development without hardware (EQP-CAM-040).
    Fully offline — never opens a connection to an INDI server."""
    is_simulator = True
    device_type = "Camera"

    def __init__(self) -> None:
        super().__init__(host="localhost", port=7624, device_name="CCD Simulator")
        self._connected = True

    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    async def start_exposure(self, *args, **kwargs) -> None:
        pass

    async def abort_exposure(self) -> None:
        pass

    async def get_image_array(self):
        import numpy as np
        return np.zeros((1080, 1920), dtype=np.uint16)
