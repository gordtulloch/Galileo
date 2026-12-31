# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Alpaca adapter(s): camera."""

from __future__ import annotations

import asyncio
import json
import logging
import struct
import urllib.parse

from galileo.adapters.alpaca._base import _TRANSPORT_ERRORS, AlpacaAdapter
from galileo.core.capabilities import DeviceCapabilities
from galileo.core.devices import DeviceCategory
from galileo.exceptions import DeviceError
from galileo.net import http_request, urlopen_http

logger = logging.getLogger(__name__)

# ImageBytes, Alpaca's binary image transfer: a header of 11 little-endian 32-bit integers
# (MetadataVersion, ErrorNumber, ClientTransactionID, ServerTransactionID, DataStart,
# ImageElementType, TransmissionElementType, Rank, Dimension1..3), then the pixels, last index fastest.
_IMAGEBYTES = "application/imagebytes"
_HEADER = struct.Struct("<11i")
# TransmissionElementType -> numpy dtype
_ELEMENT_DTYPES = {1: "<i2", 2: "<i4", 3: "<f8", 4: "<f4", 5: "<u8", 6: "u1", 7: "<i8", 8: "<u2", 9: "<u4"}


def _decode_imagebytes(body: bytes):
    """``(error, image)`` from an ImageBytes response: *error* is ``(number, message)`` or ``None``.
    The image is in the type it was transmitted in (a 16-bit camera stays 16-bit), rows first."""
    import numpy as np
    if len(body) < _HEADER.size:
        raise DeviceError(f"ImageBytes response is too short ({len(body)} bytes).")
    version, error, _, _, start, _, element, rank, *dims = _HEADER.unpack_from(body)
    if version != 1:
        raise DeviceError(f"Unsupported ImageBytes metadata version {version}.")
    if error:
        return (error, body[start:].decode("utf-8", "replace")), None
    dtype = _ELEMENT_DTYPES.get(element)
    if dtype is None or rank not in (2, 3):
        raise DeviceError(f"Unsupported ImageBytes image (element type {element}, rank {rank}).")
    shape = tuple(dims[:rank])
    count = int(np.prod(shape, dtype=np.int64))
    if min(shape) <= 0 or start < _HEADER.size or len(body) - start < count * np.dtype(dtype).itemsize:
        raise DeviceError(f"ImageBytes response is truncated or malformed (dimensions {shape}).")
    pixels = np.frombuffer(body, dtype=dtype, count=count, offset=start).reshape(shape)
    # ASCOM sends columns (X first). The copy is in row order, writable and in native byte order.
    return None, np.array(pixels.swapaxes(0, 1), dtype=pixels.dtype.newbyteorder("="), order="C")


class AlpacaCameraAdapter(AlpacaAdapter):
    def __init__(self, host: str = "localhost", port: int = 11111, **kwargs) -> None:
        super().__init__(DeviceCategory.CAMERA, host, port, **kwargs)
        self._exposure_s = 0.0
        # Aborts so far, and how many there had been when the current exposure started.
        self._aborts = 0
        self._aborts0 = 0

    # Allowed on top of the exposure time for readout and a slow Wi-Fi download.
    _IMAGE_MARGIN_S = 60.0
    _IMAGE_POLL_S = 0.5
    _CAMERA_ERROR = 5          # ASCOM CameraStates.cameraError

    def get_capabilities(self) -> DeviceCapabilities:
        return DeviceCapabilities(has_cooler=True, can_set_gain=True, can_bin=True)

    async def start_exposure(self, duration: float, gain: int = 0, frame_type: str = "Light", **kwargs) -> None:
        # gain 0 means "leave as configured", as for INDI. Not every camera has an adjustable gain,
        # and a refusal shouldn't cost the exposure.
        if gain:
            try:
                await self._put("gain", Gain=int(gain))
            except Exception:
                logger.warning("Could not set gain %s on %s; exposing with its current gain", gain, self.base_url)
        offset = int(kwargs.get("offset") or 0)      # was silently dropped, so the camera's own offset was used
        if offset:
            try:
                await self._put("offset", Offset=offset)
            except Exception:
                logger.warning("Could not set offset %s on %s; exposing with its current offset", offset, self.base_url)
        binning = int(kwargs.get("binning") or 1)
        binning_y = int(kwargs.get("binning_y") or binning)
        if (binning, binning_y) != getattr(self, "_binning", (1, 1)):
            try:
                await self._put("binx", BinX=binning)
                await self._put("biny", BinY=binning_y)
                self._binning = (binning, binning_y)
            except Exception:
                logger.warning("Could not set %sx%s binning on %s; exposing with its current binning",
                               binning, binning_y, self.base_url)
        # ASCOM's Light flag is False for frames taken with the shutter closed.
        dark = any(word in frame_type.lower() for word in ("dark", "bias"))
        self._aborts0 = self._aborts
        await self._put("startexposure", Duration=duration, Light=not dark)
        self._exposure_s = float(duration)

    async def read_gain_offset(self) -> dict:
        """The camera's current ``Gain`` and ``Offset``; ``None`` for one it does not have."""
        async def read(attribute: str):
            try:
                return await self._get(attribute)
            except Exception:
                return None
        return {"gain": await read("gain"), "offset": await read("offset")}

    async def abort_exposure(self) -> None:
        await self._put("abortexposure")
        self._aborts += 1       # no image will become ready, so get_image_array stops waiting for one

    async def get_image_array(self):
        """Wait for the exposure started by :meth:`start_exposure` to finish, then
        download it as a numpy array shaped ``(height, width)`` — ``(height,
        width, planes)`` for a colour camera. ``startexposure`` returns at once,
        so asking for ``imagearray`` straight away fails with "no image
        available" until the driver reports ``imageready``."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._exposure_s + self._IMAGE_MARGIN_S
        while True:
            ready = await self._get("imageready")
            if ready is None or ready:          # None: the driver can't say — just try the download
                break
            if self._aborts != self._aborts0:
                raise DeviceError(f"Alpaca Camera at {self.base_url}: the exposure was aborted.")
            if await self._get("camerastate") == self._CAMERA_ERROR:
                raise DeviceError(f"Alpaca Camera at {self.base_url} reported an error during the exposure.")
            if loop.time() > deadline:
                raise DeviceError(
                    f"Alpaca Camera at {self.base_url} did not finish a {self._exposure_s:g} s exposure "
                    f"within {self._IMAGE_MARGIN_S:g} s of its end.")
            await asyncio.sleep(self._IMAGE_POLL_S)
        image = await self._get_image(timeout=self._exposure_s + self._IMAGE_MARGIN_S)
        if image is None:
            raise DeviceError(f"Alpaca Camera at {self.base_url} returned no image data.")
        return image

    async def _get_image(self, timeout: float):  # noqa: ASYNC109 -- per-request HTTP timeout
        """Download ``imagearray`` as ``(height, width[, planes])``, or ``None`` if there is none.

        ImageBytes is asked for: it is many times smaller and faster to read than the JSON form,
        which a server without it sends instead."""
        await self._ensure_resolved()
        self._transaction_id += 1
        url = f"{self.base_url}/imagearray"
        params = {"ClientID": self._client_id, "ClientTransactionID": self._transaction_id}
        headers = {"Accept": f"{_IMAGEBYTES}, application/json"}
        try:
            try:
                import httpx  # type: ignore[import]
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.get(url, params=params, headers=headers)
                    resp.raise_for_status()
                    content_type, body = resp.headers.get("content-type", ""), resp.content
            except ImportError:
                def _fetch():
                    request = http_request(f"{url}?{urllib.parse.urlencode(params)}", headers=headers)
                    with urlopen_http(request, timeout) as r:
                        return r.headers.get("content-type", ""), r.read()
                content_type, body = await asyncio.to_thread(_fetch)
        except _TRANSPORT_ERRORS as exc:
            raise self._unreachable_error(exc) from exc
        # Unpacking a full frame takes long enough to stall the event loop.
        return await asyncio.to_thread(self._read_image, content_type, body)

    def _read_image(self, content_type: str, body: bytes):
        """The image in an ``imagearray`` response of either form."""
        import numpy as np
        if _IMAGEBYTES in content_type.lower():
            error, image = _decode_imagebytes(body)
            data = {} if error is None else {"ErrorNumber": error[0], "ErrorMessage": error[1]}
        else:
            data, image = json.loads(body), None
        if (data.get("ErrorNumber") or 0) == self._ASCOM_NOT_IMPLEMENTED:
            return None
        self._raise_on_alpaca_error(data, "imagearray")
        if image is None and data.get("Value") is not None:
            # ASCOM sends the image as columns (X first); numpy/FITS want rows (Y first).
            image = np.ascontiguousarray(np.asarray(data["Value"]).swapaxes(0, 1))
        return image

    async def set_temperature(self, temp_c: float) -> None:
        await self._put("setccdtemperature", SetCCDTemperature=temp_c)

    def get_temperature(self) -> float:
        """Sensor temperature in °C, or NaN when none has been read (nothing polls it yet)."""
        value = self._properties.get("CCD_TEMPERATURE")
        return float("nan") if value is None else float(value)

    def get_cooler_power(self) -> float:
        return float(self._properties.get("COOLER_POWER", 0.0))

    async def set_cooler(self, on: bool) -> None:
        """Switch the cooler on or off without touching the target temperature."""
        await self._put("cooleron", CoolerOn=bool(on))

    async def read_cooling(self) -> dict:
        """Poll the camera for its cooling state (see the INDI adapter for the keys). Each
        ASCOM property is optional, so one the driver lacks reads as unknown rather than failing."""
        async def read(attribute: str):
            try:
                return await self._get(attribute)
            except Exception:
                return None
        temperature = await read("ccdtemperature")
        power = await read("coolerpower")
        cooler_on = await read("cooleron")
        target = await read("setccdtemperature")
        if temperature is not None:
            self._properties["CCD_TEMPERATURE"] = temperature
        if power is not None:
            self._properties["COOLER_POWER"] = power
        return {
            "temperature": float("nan") if temperature is None else float(temperature),
            "power": 0.0 if power is None else float(power),
            "cooler_on": None if cooler_on is None else bool(cooler_on),
            "target": None if target is None else float(target),
        }

    async def warm_up(self) -> None:
        await self._put("cooleron", CoolerOn=False)

    async def get_max_adu(self) -> int | None:
        """The largest pixel value this camera reports (ASCOM ``MaxADU``), or ``None`` if it does not say."""
        try:
            return int(await self._get("maxadu")) or None
        except Exception:
            logger.debug("MaxADU not available from %s", self.base_url, exc_info=True)
            return None

    async def get_bayer_pattern(self) -> str | None:
        """The Bayer pattern of the frames this camera delivers, from the standard ASCOM
        ``SensorType`` (2 = RGGB mosaic) and ``BayerOffsetX/Y``, or ``None`` for a mono sensor
        or a camera that does not say."""
        from galileo.debayer import pattern_from_cfa
        try:
            if int(await self._get("sensortype")) != 2:
                return None
            return pattern_from_cfa(
                "RGGB", int(await self._get("bayeroffsetx") or 0), int(await self._get("bayeroffsety") or 0),
            )
        except Exception:
            logger.debug("SensorType not available from %s", self.base_url, exc_info=True)
            return None

    async def get_sensor_info(self) -> dict:
        """Live-query this camera's sensor configuration from the standard
        ASCOM Camera properties (PixelSizeX/Y, CameraXSize/YSize, SensorName)
        — the "Download Info" action on the Equipment Camera page. Every
        Alpaca-compliant camera exposes these, including a Seestar's second
        (wide-field) camera device, so no device-specific handling is needed
        here beyond already targeting the right device_number/base_url."""
        info: dict[str, float | int | str | None] = {
            "pixel_size_um": None, "sensor_width_px": None,
            "sensor_height_px": None, "sensor_name": None,
        }
        try:
            pixel_size_x = await self._get("pixelsizex")
            info["pixel_size_um"] = float(pixel_size_x) if pixel_size_x is not None else None
        except Exception:
            logger.exception("Could not read PixelSizeX from %s", self.base_url)
        try:
            width = await self._get("cameraxsize")
            height = await self._get("cameraysize")
            info["sensor_width_px"] = int(width) if width is not None else None
            info["sensor_height_px"] = int(height) if height is not None else None
        except Exception:
            logger.exception("Could not read CameraXSize/YSize from %s", self.base_url)
        try:
            info["sensor_name"] = await self._get("sensorname")
        except Exception:
            # SensorName is optional in the ASCOM spec — many drivers omit it.
            logger.debug("SensorName not available from %s", self.base_url)
        return info
