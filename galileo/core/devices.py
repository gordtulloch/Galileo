# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Device abstraction layer — ports and adapters core (ARCH-010 … ARCH-080).

This module defines the abstract device interfaces ("ports") that all device
backends must implement, plus the DevicePool registry that holds live device
connections per Pier.  No INDI, Alpaca, or Qt dependency lives here.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, cast

from galileo.core.capabilities import ConnectionState, DeviceCapabilities
from galileo.core.monitor import ConnectionMonitor as ConnectionMonitor  # re-exported so importers find it here
from galileo.core.switches import (  # re-exported: the switch panel model and profile types live in galileo.core.switches
    FlatSwitch as FlatSwitch,
    ProfileChannel as ProfileChannel,
    ProfileSensor as ProfileSensor,
    SwitchChannel as SwitchChannel,
    SwitchGroup as SwitchGroup,
    SwitchPanel as SwitchPanel,
    SwitchProfile as SwitchProfile,
    SwitchProfileRegistry as SwitchProfileRegistry,
    SwitchSensor as SwitchSensor,
)

if TYPE_CHECKING:
    from galileo.bus import EventBus

logger = logging.getLogger(__name__)

# Concurrency model identifier (SDD §2.3); the executor itself is galileo.core.compute.
CONCURRENCY_MODEL = "ProcessPoolExecutor"


class DeviceCategory(StrEnum):
    """Supported device categories, one per hardware type."""
    CAMERA = "Camera"
    MOUNT = "Mount"
    FILTER_WHEEL = "FilterWheel"
    FOCUSER = "Focuser"
    ROTATOR = "Rotator"
    GUIDER = "Guider"
    SWITCH = "Switch"
    FLAT_PANEL = "FlatPanel"
    WEATHER_STATION = "WeatherStation"
    DOME = "Dome"
    SAFETY_MONITOR = "SafetyMonitor"
    AUX = "Aux"


class DeviceBackend(ABC):
    """Abstract base class (port) for all device backends.

    Every INDI, Alpaca, or plugin adapter for a specific device category
    must subclass this and implement the four abstract methods.
    """

    # Registry: DeviceCategory → list[type[DeviceBackend]]
    registered_backends: ClassVar[dict[DeviceCategory, list[type[DeviceBackend]]]] = defaultdict(list)

    backend: str = "unknown"  # overridden by each concrete adapter class
    device_type: str  # every concrete adapter sets this in __init__ (its DeviceCategory.value)

    def __init__(self, *args: Any, **kwargs: Any) -> None:  # noqa: B027 -- permissive port constructor
        """Connection details (``host``, ``port``, ``device_name``, ...) are adapter-specific.

        The port declares a permissive constructor so code that instantiates a class obtained from
        ``get_adapter_class(category)`` type-checks; each concrete adapter defines its own signature.
        """

    @abstractmethod
    async def connect(self) -> None:
        """Open the connection to the device."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close the connection to the device."""

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """True when the device is currently connected."""

    @abstractmethod
    def get_capabilities(self) -> DeviceCapabilities:
        """Return the device's advertised capabilities."""

    def get_properties(self) -> dict:
        """Return the device's current raw properties as a flat dict."""
        return {}

    async def list_available_devices(self, category: DeviceCategory) -> list[str]:
        """Names of the *category* devices this backend's server offers (the INDI and Alpaca bases override it)."""
        return []

    async def set_property(self, name: str, value: object) -> None:  # noqa: B027 -- optional hook, no-op by design
        """Set a raw device property by name.

        Optional: the default does nothing, for backends with no writable raw properties
        (the INDI and Alpaca bases override it).
        """

    async def get_driver_info(self) -> dict[str, str | None]:
        """Identify the driver behind this device, for the Equipment pages'
        "Driver info" / "Driver version" display.

        Returns ``name``, ``description``, ``driver_info`` and
        ``driver_version`` (each ``None`` if the driver doesn't report it).
        Both real transports allow this *before* the device is connected
        (ASCOM's ``DriverInfo``/``DriverVersion`` and INDI's ``DRIVER_INFO``
        are readable while disconnected), so a page can show it as soon as
        a device is picked from a scan. Backends that cannot report driver
        details return an empty dict.
        """
        return {}


# ---------------------------------------------------------------------------
# Category-specific backend protocols
#
# Every concrete adapter (galileo.adapters.indi / .alpaca / a plugin) implements
# far more than the four DeviceBackend abstract methods — the category-specific
# surface (start_exposure, slew_to_coordinates, move_to_angle, ...) that its
# *Controller counterpart below actually drives. DeviceBackend itself can't
# declare those, since they differ per category; these Protocols let each
# *Controller narrow its self._backend to what it actually calls, via cast(),
# without weakening DeviceBackend's own shared abstract interface.
# ---------------------------------------------------------------------------

class _CameraBackend(Protocol):
    async def start_exposure(self, *, duration: float, gain: int, offset: int,
                              binning: int, frame_type: str) -> None: ...
    async def abort_exposure(self) -> None: ...
    async def set_temperature(self, temp_c: float) -> None: ...
    def get_temperature(self) -> float: ...
    def get_cooler_power(self) -> float: ...
    async def warm_up(self) -> None: ...


class _MountBackend(Protocol):
    async def slew_to_coordinates(self, *, ra: float, dec: float) -> None: ...
    async def abort_slew(self) -> None: ...
    async def park(self) -> None: ...
    async def unpark(self) -> None: ...
    async def set_park_position(self) -> None: ...
    async def set_tracking(self, *, enabled: bool) -> None: ...
    async def set_tracking_rate(self, *, ra_rate_arcsec_s: float, dec_rate_arcsec_s: float) -> None: ...
    async def sync_to_coordinates(self, *, ra: float, dec: float) -> None: ...


class _FilterWheelBackend(Protocol):
    filter_names: list[str]
    async def move_to(self, position: int) -> None: ...


class _FocuserBackend(Protocol):
    position: int
    temperature: float
    async def move_to(self, position: int) -> None: ...
    async def move_by(self, steps: int) -> None: ...


class _RotatorBackend(Protocol):
    async def move_to_angle(self, angle: float) -> None: ...


class _FlatPanelBackend(Protocol):
    async def open_cover(self) -> None: ...
    async def close_cover(self) -> None: ...
    async def light_on(self) -> None: ...
    async def light_off(self) -> None: ...
    async def set_brightness(self, level: int) -> None: ...


class _WeatherBackend(Protocol):
    async def poll(self) -> None: ...


class _DomeBackend(Protocol):
    async def slew_to_azimuth(self, azimuth: float) -> None: ...
    async def open_shutter(self) -> None: ...
    async def close_shutter(self) -> None: ...
    async def park(self) -> None: ...
    async def unpark(self) -> None: ...
    async def abort_slew(self) -> None: ...


class _SafetyMonitorBackend(Protocol):
    is_safe: bool
    async def poll(self) -> None: ...


class _SwitchBackend(Protocol):
    async def set_switch(self, name: str, value: object) -> None: ...
    # The structured view (EQP-SW-030…140). Backends that cannot build one (the Kasa, Relay and
    # SwitchBot plugin adapters) simply do not define these; SwitchController falls back to the flat view.
    async def get_panel(self) -> SwitchPanel: ...
    async def set_channel(
        self, channel_id: str, *, on: bool | None = None, duty: float | None = None,
        volts: float | None = None, value: float | None = None,
    ) -> None: ...


# ---------------------------------------------------------------------------
# Aux (miscellaneous driver) property model — EQP-AUX-010
#
# Unlike every other category, Aux has no fixed set of named properties: it
# exists to control whatever a driver defines for itself, so the port here is
# a generic, driver-described property model rather than typed methods like
# slew_to_coordinates/move_to. An INDI adapter builds this straight from the
# driver's own property vectors (one group per INDI "group", i.e. tab); an
# Alpaca adapter builds it from ASCOM's own generic-device interface,
# ISwitchV2 (the one Alpaca DeviceType meant for arbitrary/auxiliary
# hardware), as a single "Switches" group.
# ---------------------------------------------------------------------------

@dataclass
class AuxElement:
    """One value within an Aux property — e.g. a switch vector's individual
    On/Off member, or a number vector's single value. *min*/*max*/*step* are
    only meaningful for a ``"number"`` property's elements."""
    name: str
    label: str
    value: Any = None
    min: float | None = None
    max: float | None = None
    step: float | None = None


@dataclass
class AuxProperty:
    """One driver-defined control — an INDI property vector, or one Alpaca
    ISwitchV2 channel. *kind* decides how the Aux page renders it:
    ``"switch"`` as a button per element, ``"number"`` as a slider/spinbox
    with a Set button, ``"text"`` as a line edit with a Set button, ``"light"``
    as a read-only state indicator."""
    name: str
    label: str
    kind: str  # "text" | "number" | "switch" | "light"
    group: str
    perm: str = "rw"  # "ro" | "wo" | "rw"
    rule: str = ""    # switch vectors only: "OneOfMany" | "AtMostOne" | "AnyOfMany"
    state: str = "Idle"  # "Idle" | "Ok" | "Busy" | "Alert"
    elements: list[AuxElement] = field(default_factory=list)


@dataclass
class AuxPropertyGroup:
    """One tab of the Aux control panel — an INDI property group, or the
    single "Switches" group an Alpaca Switch device produces."""
    name: str
    properties: list[AuxProperty] = field(default_factory=list)


class _AuxBackend(Protocol):
    async def get_property_groups(self) -> list[AuxPropertyGroup]: ...
    async def write_property(self, name: str, values: dict[str, Any]) -> None: ...


class AuxServerPanel(Protocol):
    """Server-level counterpart of the Aux backend (EQP-AUX-020): one connection to an INDI server
    that exposes *every* device it reports, each as property groups, without connecting any device's
    hardware. The Aux page renders one tab per device from it, like the EKOS INDI Control Panel."""

    async def list_devices(self) -> list[str]: ...
    async def get_all_property_groups(self) -> dict[str, list[AuxPropertyGroup]]: ...
    async def write_property(self, device: str, name: str, values: dict[str, Any]) -> None: ...
    async def disconnect(self) -> None: ...


# ---------------------------------------------------------------------------
# Device pool
# ---------------------------------------------------------------------------

class DevicePool:
    """Container for all device backend instances belonging to one Pier.

    Satisfies ARCH-080 (one pool per Pier) and ARCH-060 (fault isolation).
    """

    def __init__(self, pier_name: str = "default", event_bus: EventBus | None = None) -> None:
        self.pier_name = pier_name
        self._event_bus = event_bus
        self._devices: dict[str, DeviceBackend] = {}

    def register(self, backend: DeviceBackend) -> None:
        """Add *backend* to this pool, keyed on its ``device_type``."""
        self._devices[backend.device_type] = backend

    def get(self, category: str | DeviceCategory) -> DeviceBackend | None:
        """Return the device for *category*, or ``None`` if not registered."""
        key = category.value if isinstance(category, DeviceCategory) else str(category)
        return self._devices.get(key)

    def get_properties(self, device_name: str) -> dict:
        """Return properties for the named device; returns {} on error (ARCH-060)."""
        device = self._devices.get(device_name)
        if device is None:
            for candidate in self._devices.values():
                if getattr(candidate, "name", None) == device_name:
                    device = candidate
                    break
        if device is None:
            return {}
        try:
            return device.get_properties()
        except Exception:
            logger.exception("Error reading properties from device %r", device_name)
            return {}

    def poll_all(self) -> None:
        """Refresh all devices; a failing device does not block others (ARCH-060)."""
        for name, device in list(self._devices.items()):
            try:
                device.get_properties()
            except Exception:
                logger.exception("Device %r raised an exception during poll; skipping", name)

    async def connect_all(self) -> None:
        """Connect all registered devices concurrently."""
        await asyncio.gather(
            *(dev.connect() for dev in self._devices.values()),
            return_exceptions=True,
        )


# ---------------------------------------------------------------------------
# Device controller (thin wrapper over a backend)
# ---------------------------------------------------------------------------

_pending_property_writes: set[asyncio.Task] = set()


async def _await(awaitable) -> None:
    """Adapt any awaitable to a coroutine, which is what ``create_task``/``asyncio.run`` need."""
    await awaitable


class DeviceController:
    """Wraps a *DeviceBackend* with error handling and event publication."""

    def __init__(self, backend: DeviceBackend, event_bus: EventBus | None = None) -> None:
        self._backend = backend
        self._event_bus = event_bus

    @property
    def is_connected(self) -> bool:
        return self._backend.is_connected

    def connection_state(self) -> ConnectionState:
        if getattr(self._backend, "has_error", False):
            return ConnectionState.ERROR
        if self._backend.is_connected:
            return ConnectionState.CONNECTED
        return ConnectionState.DISCONNECTED

    def get_properties(self) -> dict:
        raw = self._backend.get_properties()
        return raw if isinstance(raw, dict) else {}

    def set_property(self, name: str, value: object) -> None:
        """Set a backend property. Backends may implement this as a coroutine; from a running event
        loop it is scheduled (fire-and-forget, as this method is synchronous), otherwise it is run
        to completion here. Failures are logged — a bad property write must not raise into the
        caller, but must not vanish either."""
        import inspect
        result = self._backend.set_property(name, value)
        if not inspect.isawaitable(result):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            try:
                asyncio.run(_await(result))
            except Exception:
                logger.exception("Setting device property %r failed", name)
            return
        # The loop only keeps a weak reference to a task, so hold one until it finishes — otherwise
        # the write can be garbage-collected mid-flight — and report its failure rather than losing it.
        task = loop.create_task(_await(result))
        _pending_property_writes.add(task)

        def _done(finished: asyncio.Task) -> None:
            _pending_property_writes.discard(finished)
            if not finished.cancelled() and finished.exception() is not None:
                logger.error("Setting device property %r failed", name, exc_info=finished.exception())

        task.add_done_callback(_done)

    async def connect(self) -> None:
        from galileo.bus import DeviceConnectedEvent, DeviceErrorEvent
        import datetime
        try:
            await self._backend.connect()
            if self._event_bus:
                self._event_bus.publish(
                    DeviceConnectedEvent(
                        source=getattr(self._backend, "name", ""),
                        timestamp=datetime.datetime.now(datetime.UTC).isoformat(),
                    )
                )
        except Exception as exc:
            if self._event_bus:
                self._event_bus.publish(
                    DeviceErrorEvent(
                        source=getattr(self._backend, "name", ""),
                        timestamp=datetime.datetime.now(datetime.UTC).isoformat(),
                        error=str(exc),
                    )
                )
            raise

    async def disconnect(self) -> None:
        await self._backend.disconnect()


# ---------------------------------------------------------------------------
# Property inspector
# ---------------------------------------------------------------------------

class DevicePropertyInspector:
    """Exposes all raw device properties for diagnostic/expert use (EQP-060)."""

    def __init__(self, backend: DeviceBackend) -> None:
        self._backend = backend

    def get_all_raw_properties(self) -> dict:
        return self._backend.get_properties()


# ---------------------------------------------------------------------------
# Specialised controllers (thin layer over DeviceController)
# ---------------------------------------------------------------------------

class CameraController(DeviceController):
    """Controls a camera device (EQP-CAM-010 … EQP-CAM-040)."""

    async def start_exposure(self, duration: float, gain: int = 0, offset: int = 0,
                              binning: int = 1, frame_type: str = "Light", **options: Any) -> None:
        """*options* carries the extras only some backends take (``upload``/``upload_dir``, see
        :attr:`supports_upload_mode`)."""
        await cast(_CameraBackend, self._backend).start_exposure(
            duration=duration, gain=gain, offset=offset,
            binning=binning, frame_type=frame_type, **options,
        )

    @property
    def supports_upload_mode(self) -> bool:
        """Whether the camera itself can save a frame to a folder instead of sending it (IMG-250)."""
        return getattr(self._backend, "supports_upload_mode", False) is True

    @property
    def last_upload_file(self):
        """The file the camera itself saved for the last exposure, or ``None``."""
        return getattr(self._backend, "last_upload_file", None)

    async def abort_exposure(self) -> None:
        await cast(_CameraBackend, self._backend).abort_exposure()

    async def read_gain_offset(self) -> dict:
        reader = getattr(self._backend, "read_gain_offset", None)
        return await reader() if reader is not None else {"gain": None, "offset": None}

    async def get_image_array(self):
        return await self._backend.get_image_array()

    async def set_target_temperature(self, temp_c: float) -> None:
        await cast(_CameraBackend, self._backend).set_temperature(temp_c)

    def get_temperature(self) -> float:
        return cast(_CameraBackend, self._backend).get_temperature()

    def get_cooler_power(self) -> float:
        return cast(_CameraBackend, self._backend).get_cooler_power()

    async def warm_up(self) -> None:
        await cast(_CameraBackend, self._backend).warm_up()


class MountController(DeviceController):
    """Controls a mount device (EQP-MNT-010 … EQP-MNT-040)."""

    def get_status(self) -> dict:
        b = self._backend
        return {
            "ra": getattr(b, "ra", None),
            "dec": getattr(b, "dec", None),
            "altitude": getattr(b, "altitude", None),
            "azimuth": getattr(b, "azimuth", None),
            "pier_side": getattr(b, "pier_side", None),
            "is_tracking": getattr(b, "is_tracking", None),
            "is_slewing": getattr(b, "is_slewing", None),
        }

    async def slew_to_coordinates(self, ra: float, dec: float) -> None:
        await cast(_MountBackend, self._backend).slew_to_coordinates(ra=ra, dec=dec)

    async def abort_slew(self) -> None:
        await cast(_MountBackend, self._backend).abort_slew()

    async def park(self) -> None:
        await cast(_MountBackend, self._backend).park()

    async def unpark(self) -> None:
        await cast(_MountBackend, self._backend).unpark()

    async def set_park_position(self) -> None:
        await cast(_MountBackend, self._backend).set_park_position()

    async def set_tracking(self, enabled: bool) -> None:
        await cast(_MountBackend, self._backend).set_tracking(enabled=enabled)

    async def set_tracking_rate(self, ra_rate_arcsec_s: float, dec_rate_arcsec_s: float) -> None:
        await cast(_MountBackend, self._backend).set_tracking_rate(
            ra_rate_arcsec_s=ra_rate_arcsec_s,
            dec_rate_arcsec_s=dec_rate_arcsec_s,
        )

    async def sync_to_coordinates(self, ra: float, dec: float) -> None:
        await cast(_MountBackend, self._backend).sync_to_coordinates(ra=ra, dec=dec)


class FilterWheelController(DeviceController):
    """Controls a filter wheel (EQP-FW-010 … EQP-FW-020)."""

    def __init__(self, backend: DeviceBackend, event_bus=None) -> None:
        super().__init__(backend, event_bus)
        self._focus_offsets: dict[str, int] = {}

    def get_filter_names(self) -> list[str]:
        return list(cast(_FilterWheelBackend, self._backend).filter_names)

    async def move_to_filter(self, filter_name: str) -> None:
        backend = cast(_FilterWheelBackend, self._backend)
        idx = backend.filter_names.index(filter_name)
        await backend.move_to(idx)

    def set_focus_offset(self, filter_name: str, offset_steps: int) -> None:
        self._focus_offsets[filter_name] = offset_steps

    def get_focus_offset(self, filter_name: str) -> int:
        return self._focus_offsets.get(filter_name, 0)


class FocuserController(DeviceController):
    """Controls a focuser (EQP-FOC-010 … EQP-FOC-030)."""

    def __init__(self, backend: DeviceBackend, event_bus=None, backlash_steps: int = 0) -> None:
        super().__init__(backend, event_bus)
        self.backlash_steps = backlash_steps

    def get_position(self) -> int:
        return int(cast(_FocuserBackend, self._backend).position)

    def get_temperature(self) -> float:
        return float(cast(_FocuserBackend, self._backend).temperature)

    def _clamp_position(self, position: int) -> int:
        """Clamp *position* to the focuser's valid travel range, 0..MaxStep
        (EQP-FOC-030).

        A real ASCOM/Alpaca ``IFocuserV3`` driver is documented to hard-stop
        at these limits itself rather than raise, but INDI focuser drivers
        make no equivalent universal guarantee, and even where the hardware
        does protect itself, silently trusting a rejected/clamped move would
        leave this controller's cached position out of sync with reality.
        Clamping here — logged, not silent — is the one guard that applies
        the same way across both transports. ``max_step`` is read from
        whatever the connected backend reports (``None`` if the backend
        hasn't discovered it, e.g. before connecting), in which case only
        the 0 floor is enforced.
        """
        max_step = getattr(self._backend, "max_step", None)
        if not isinstance(max_step, (int, float)):
            max_step = None
        clamped = max(position, 0)
        if max_step is not None and clamped > max_step:
            clamped = int(max_step)
        if clamped != position:
            logger.warning(
                "Focuser move to %d is outside the valid travel range (0..%s); clamping to %d.",
                position, max_step, clamped,
            )
        return clamped

    async def move_to(self, position: int) -> None:
        position = self._clamp_position(position)
        backend = cast(_FocuserBackend, self._backend)
        if self.backlash_steps > 0:
            # Overshoot then return to apply backlash compensation
            overshoot = self._clamp_position(position - self.backlash_steps)
            await backend.move_to(overshoot)
        await backend.move_to(position)

    async def move_by(self, steps: int) -> None:
        current = self.get_position()
        target = self._clamp_position(current + steps)
        await cast(_FocuserBackend, self._backend).move_by(target - current)


class RotatorController(DeviceController):
    """Controls a rotator (EQP-ROT-010)."""

    def get_status(self) -> dict:
        return {
            "mechanical_angle": getattr(self._backend, "mechanical_angle", None),
            "sky_angle": getattr(self._backend, "sky_angle", None),
        }

    async def move_to_angle(self, angle: float) -> None:
        await cast(_RotatorBackend, self._backend).move_to_angle(angle)


class FlatPanelController(DeviceController):
    """Controls a flat panel (EQP-FP-010)."""

    async def open_cover(self) -> None:
        await cast(_FlatPanelBackend, self._backend).open_cover()

    async def close_cover(self) -> None:
        await cast(_FlatPanelBackend, self._backend).close_cover()

    async def light_on(self) -> None:
        await cast(_FlatPanelBackend, self._backend).light_on()

    async def light_off(self) -> None:
        await cast(_FlatPanelBackend, self._backend).light_off()

    async def set_brightness(self, level: int) -> None:
        await cast(_FlatPanelBackend, self._backend).set_brightness(level)

    def get_status(self) -> dict:
        return {
            "cover_state": getattr(self._backend, "cover_state", None),
            "is_light_on": getattr(self._backend, "is_light_on", None),
            "brightness": getattr(self._backend, "brightness", None),
        }


class WeatherController(DeviceController):
    """Controls a weather station (EQP-WX-010)."""

    def __init__(self, backend: DeviceBackend, event_bus=None, poll_interval_s: int = 60) -> None:
        super().__init__(backend, event_bus)
        self.poll_interval_s = poll_interval_s

    async def poll(self) -> None:
        await cast(_WeatherBackend, self._backend).poll()

    def get_readings(self) -> dict:
        b = self._backend
        return {
            "cloud_cover": getattr(b, "cloud_cover", None),
            "wind_speed": getattr(b, "wind_speed", None),
            "wind_gust": getattr(b, "wind_gust", None),
            "humidity": getattr(b, "humidity", None),
            "temperature": getattr(b, "temperature", None),
            "dew_point": getattr(b, "dew_point", None),
            "pressure": getattr(b, "pressure", None),
            "rain_rate": getattr(b, "rain_rate", None),
            "rain": getattr(b, "rain", None),
        }


class DomeController(DeviceController):
    """Controls a dome device (EQP-DOME-010)."""

    async def slew_to_azimuth(self, azimuth: float) -> None:
        await cast(_DomeBackend, self._backend).slew_to_azimuth(azimuth)

    async def open_shutter(self) -> None:
        await cast(_DomeBackend, self._backend).open_shutter()

    async def close_shutter(self) -> None:
        await cast(_DomeBackend, self._backend).close_shutter()

    async def park(self) -> None:
        await cast(_DomeBackend, self._backend).park()

    async def unpark(self) -> None:
        await cast(_DomeBackend, self._backend).unpark()

    async def abort_slew(self) -> None:
        await cast(_DomeBackend, self._backend).abort_slew()

    def get_status(self) -> dict:
        b = self._backend
        return {
            "azimuth": getattr(b, "azimuth", None),
            "shutter_state": getattr(b, "shutter_state", None),
            "is_at_park": getattr(b, "is_at_park", None),
        }


class SafetyMonitorController(DeviceController):
    """Controls a safety monitor device (EQP-SAFE-010)."""

    def __init__(self, backend: DeviceBackend, event_bus=None) -> None:
        super().__init__(backend, event_bus)
        self._is_safe = True
        self._explanation = ""
        self.last_abort_trigger: str = ""

    @property
    def is_safe(self) -> bool:
        return self._is_safe

    @property
    def explanation(self) -> str:
        return self._explanation

    async def poll(self) -> None:
        from galileo.bus import SafetyUnsafeEvent
        import datetime

        backend = cast(_SafetyMonitorBackend, self._backend)
        await backend.poll()
        new_safe = backend.is_safe
        new_expl = getattr(self._backend, "explanation", "")

        if not new_safe and (self._is_safe or new_expl != self._explanation):
            if self._event_bus:
                self._event_bus.publish(
                    SafetyUnsafeEvent(
                        source=getattr(self._backend, "name", ""),
                        explanation=new_expl,
                        timestamp=datetime.datetime.now(datetime.UTC).isoformat(),
                    )
                )
            self.last_abort_trigger = f"SafetyMonitor:{getattr(self._backend, 'name', '')}"

        self._is_safe = new_safe
        self._explanation = new_expl


class GuiderController(DeviceController):
    """Exposes guider connect/start/stop/dither (EQP-GDR-010)."""

    def __init__(self, guiding_service=None) -> None:
        self._service = guiding_service

    @property
    def is_connected(self) -> bool:
        return getattr(self._service, "is_connected", False)

    async def start_guiding(self) -> None:
        await self._service.start_guiding()

    async def stop_guiding(self) -> None:
        await self._service.stop_guiding()

    async def dither(self) -> None:
        await self._service.dither()


def _implements(backend: object, method: str) -> bool:
    """Whether *backend*'s class defines *method* as a real coroutine function. Looked up on the class, not
    the instance, so a backend that only keeps a flat switch list — or a test double that answers every
    attribute — is not mistaken for one that can build a panel."""
    return inspect.iscoroutinefunction(getattr(type(backend), method, None))


class SwitchController(DeviceController):
    """Controls switch/relay devices (EQP-SW-010)."""

    def list_switches(self) -> list:
        """The flat view (EQP-SW-100): every switchable channel, addressed by a stable id, which is what
        ``set_switch`` takes. Unchanged for backends that only keep a ``switches`` list."""
        return list(getattr(self._backend, "switches", []))

    async def set_switch(self, name: str, value) -> None:
        await cast(_SwitchBackend, self._backend).set_switch(name, value)

    async def get_panel(self) -> SwitchPanel:
        """The structured panel (EQP-SW-030…140), or — for a backend that has none — a one-group panel
        built from its flat switch list, so the Switches page can show any Switch device."""
        backend = cast(_SwitchBackend, self._backend)
        if _implements(backend, "get_panel"):
            return await backend.get_panel()
        channels = [
            SwitchChannel(id=str(s.name), label=str(getattr(s, "label", "") or s.name),
                          on=None if getattr(s, "is_analog", False) else bool(getattr(s, "state", False)))
            for s in self.list_switches()
        ]
        return SwitchPanel(groups=[SwitchGroup(name="Switches", channels=channels)] if channels else [])

    async def set_channel(
        self, channel_id: str, *, on: bool | None = None, duty: float | None = None,
        volts: float | None = None, value: float | None = None,
    ) -> None:
        backend = cast(_SwitchBackend, self._backend)
        if _implements(backend, "set_channel"):
            await backend.set_channel(channel_id, on=on, duty=duty, volts=volts, value=value)
        elif on is not None:
            await backend.set_switch(channel_id, on)
        else:
            from galileo.exceptions import DevicePropertyError
            raise DevicePropertyError(f"This switch device cannot set {channel_id!r} to a level — it only switches on and off.")


class AuxController(DeviceController):
    """Controls a miscellaneous/auxiliary device (EQP-AUX-010): rather than a
    fixed set of typed operations, it exposes whatever properties the
    connected driver defines, grouped for a tabbed control panel."""

    async def get_property_groups(self) -> list[AuxPropertyGroup]:
        return await cast(_AuxBackend, self._backend).get_property_groups()

    async def write_property(self, name: str, values: dict[str, Any]) -> None:
        await cast(_AuxBackend, self._backend).write_property(name, values)
