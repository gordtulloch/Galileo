# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""INDI adapter behavior against a real-protocol fake INDI server.

Unlike the mock-based tests in ``test_eqp.py`` / ``test_ext.py`` (which use
``MagicMock`` device fixtures), these drive ``galileo.adapters.indi`` and the
native client in ``galileo.adapters.indi_client`` end to end over a loopback
TCP socket to ``tests/indi_fake_server.py``. They add coverage for the
requirements below (EQP-040, EQP-CAM-010/020, EQP-MNT-010, EQP-FW-010,
EQP-FOC-010, EXT-020/030) rather than introducing new TC IDs.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from galileo.adapters import indi, indi_client
from galileo.core.devices import DeviceCategory
from galileo.exceptions import DeviceConnectionError, DeviceError, DevicePropertyError, MountParkedError

from tests.indi_fake_server import IMAGE, FakeIndiServer, text_vec

CCD, MOUNT, WHEEL, FOCUSER = "CCD Simulator", "Telescope Simulator", "Filter Simulator", "Focuser Simulator"
ROTATOR = "Rotator Simulator"


@pytest.fixture
def server():
    srv = FakeIndiServer()
    yield srv
    srv.close()
    assert indi_client._registry == {}, "adapters leaked a shared INDI connection"


def make(cls, server, device):
    return cls(host="127.0.0.1", port=server.port, device_name=device)


def commands(server, device, prop):
    return [v for _, d, n, v in server.received if d == device and n == prop]


async def eventually(check, timeout=3.0):
    """Await ``check()`` (an async callable) until it returns something truthy, and return that."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = await check()
        if result:
            return result
        await asyncio.sleep(0.02)
    raise AssertionError("condition not met in time")


async def server_saw(predicate, timeout=3.0):
    """Wait for the fake server (which handles commands on its own threads) to have seen something."""
    async def _check():
        return predicate()
    await eventually(_check, timeout)


async def sent(server, device, prop, expected=None, exact=True, timeout=3.0):
    """Assert the *latest* command the fake server saw for ``device``/``prop`` matches ``expected``
    (exactly, or as a subset of its elements), polling because the server handles commands on its own threads."""
    def _matches():
        cmds = commands(server, device, prop)
        if not cmds:
            return False
        if expected is None:
            return True
        last = cmds[-1]
        return last == expected if exact else all(last.get(k) == v for k, v in expected.items())
    try:
        await server_saw(_matches, timeout)
    except AssertionError:
        raise AssertionError(f"{device}/{prop}: expected {expected!r} ({'exact' if exact else 'subset'}), "
                             f"server saw {commands(server, device, prop)!r}") from None


# --- number parsing --------------------------------------------------------

@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
def test_tc_eqp_mnt_010_parse_sexagesimal_numbers():
    """EQP-MNT-010: mounts report coordinates as INDI sexagesimal numbers, which must parse."""
    assert indi_client.parse_indi_number("12.5") == 12.5
    assert indi_client.parse_indi_number("6:30:00") == 6.5
    assert indi_client.parse_indi_number("-10:30:00") == -10.5
    assert indi_client.parse_indi_number("-0:30") == -0.5
    with pytest.raises(ValueError):
        indi_client.parse_indi_number("nope")


# --- discovery -------------------------------------------------------------

@pytest.mark.requirement("TC-EQP-040")
@pytest.mark.priority("MVP")
async def test_tc_eqp_040_scan_lists_devices_by_category(server):
    """EQP-040: list only the server's devices matching each category (by INDI driver interface)."""
    expected = {
        DeviceCategory.CAMERA: [CCD], DeviceCategory.MOUNT: [MOUNT],
        DeviceCategory.FILTER_WHEEL: [WHEEL], DeviceCategory.FOCUSER: [FOCUSER],
        DeviceCategory.ROTATOR: [ROTATOR], DeviceCategory.DOME: [], DeviceCategory.SAFETY_MONITOR: [],
    }
    for category, names in expected.items():
        adapter = indi.get_adapter_class(category)(host="127.0.0.1", port=server.port)
        assert await adapter.list_available_devices(category) == names, category


@pytest.mark.requirement("TC-EXT-030")
@pytest.mark.priority("MVP")
async def test_tc_ext_030_unreachable_server_reports_clear_error():
    """EXT-030: an unreachable INDI server surfaces as a DeviceConnectionError naming host:port."""
    adapter = indi.IndiCameraAdapter(host="127.0.0.1", port=1)  # nothing listens on port 1
    with pytest.raises(DeviceConnectionError, match=r"127\.0\.0\.1:1"):
        await adapter.list_available_devices(DeviceCategory.CAMERA)


# --- connection lifecycle --------------------------------------------------

@pytest.mark.requirement("TC-EQP-CAM-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_010_connect_disconnect_and_blob_enable(server):
    """EQP-CAM-010: connecting switches the INDI device on, enables image delivery, and disconnect reverses it."""
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    assert cam.is_connected and CCD in server.connected
    await server_saw(lambda: CCD in server.blob_enabled)
    await cam.disconnect()
    assert not cam.is_connected
    await server_saw(lambda: CCD not in server.connected)


@pytest.mark.requirement("TC-EQP-CAM-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_010_disconnect_leaves_other_clients_device_connected():
    """EQP-CAM-010: a device another client (e.g. Ekos) already connected must stay connected after our disconnect."""
    srv = FakeIndiServer(preconnected=(CCD,))
    try:
        cam = make(indi.IndiCameraAdapter, srv, CCD)
        await cam.connect()
        await cam.disconnect()
        await asyncio.sleep(0.3)  # long enough for a (wrong) DISCONNECT to have arrived
        assert CCD in srv.connected
        assert not any(v.get("DISCONNECT") == "On" for v in commands(srv, CCD, "CONNECTION"))
    finally:
        srv.close()


@pytest.mark.requirement("TC-EQP-CAM-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_010_unknown_device_name_is_rejected(server):
    """EQP-CAM-010: asking for a device the server doesn't have fails with the available names listed."""
    cam = make(indi.IndiCameraAdapter, server, "Nonexistent Camera")
    with pytest.raises(DeviceConnectionError, match="CCD Simulator"):
        await cam.connect()
    assert not cam.is_connected


@pytest.mark.requirement("TC-EQP-CAM-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_010_connect_requires_device_name(server):
    """EQP-CAM-010: connect() without a selected device is an explicit error, not a silent success."""
    cam = indi.IndiCameraAdapter(host="127.0.0.1", port=server.port)
    with pytest.raises(DeviceConnectionError, match="No INDI device selected"):
        await cam.connect()


@pytest.mark.requirement("TC-EXT-030")
@pytest.mark.priority("MVP")
async def test_tc_ext_030_devices_share_one_server_connection(server):
    """EXT-030: adapters for one server share a single TCP connection, closed when the last one disconnects."""
    cam, mount = make(indi.IndiCameraAdapter, server, CCD), make(indi.IndiMountAdapter, server, MOUNT)
    await cam.connect()
    await mount.connect()
    assert len(indi_client._registry) == 1 and cam._client is mount._client
    await cam.disconnect()
    assert mount.is_connected and len(indi_client._registry) == 1
    await mount.disconnect()


# --- camera ----------------------------------------------------------------

@pytest.mark.requirement("TC-EQP-CAM-020")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_020_exposure_downloads_fits_image(server):
    """EQP-CAM-020: an exposure is commanded with its frame settings and returns the decoded FITS pixels."""
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        await cam.start_exposure(duration=2.5, gain=120, binning=2, frame_type="Dark Frame")
        image = await cam.get_image_array()
        assert image.shape == IMAGE.shape and (image == IMAGE).all()

        await sent(server, CCD, "CCD_EXPOSURE", {"CCD_EXPOSURE_VALUE": "2.5"})
        await sent(server, CCD, "CCD_GAIN", {"GAIN": "120"})
        await sent(server, CCD, "CCD_BINNING", {"HOR_BIN": "2", "VER_BIN": "2"})
        await sent(server, CCD, "CCD_FRAME_TYPE", {"FRAME_DARK": "On"}, exact=False)
        # Images must be routed to this client, not saved on the server.
        await sent(server, CCD, "UPLOAD_MODE", {"UPLOAD_CLIENT": "On"}, exact=False)
    finally:
        await cam.disconnect()


@pytest.mark.requirement("TC-EQP-CAM-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_010_abort_ends_the_wait_for_the_frame(server):
    """EQP-CAM-010: aborting ends the wait at once (the driver sends no frame), and the next exposure works."""
    server.exposure_delay = 3.0
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        await cam.start_exposure(duration=60)
        waiting = asyncio.create_task(cam.get_image_array())
        await asyncio.sleep(0.2)                    # let it start waiting
        await cam.abort_exposure()
        with pytest.raises(DeviceError, match="aborted"):
            await asyncio.wait_for(waiting, 2.0)
        server.exposure_delay = 0.0
        await cam.start_exposure(duration=1)
        assert await cam.get_image_array() is not None
    finally:
        await cam.disconnect()


@pytest.mark.requirement("TC-EQP-CAM-020")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_020_second_exposure_waits_for_new_image(server):
    """EQP-CAM-020: get_image_array waits for the *new* frame rather than returning the previous one."""
    server.exposure_delay = 0.4
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        await cam.start_exposure(duration=1.0)
        await cam.get_image_array()
        await cam.start_exposure(duration=1.0)
        started = time.monotonic()
        await cam.get_image_array()
        assert time.monotonic() - started >= 0.3
    finally:
        await cam.disconnect()


@pytest.mark.requirement("TC-EQP-CAM-020")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_020_failed_exposure_raises(server):
    """EQP-CAM-020: a driver-reported exposure failure (Alert) raises instead of hanging until timeout."""
    from galileo.exceptions import DeviceError
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        await server_saw(lambda: CCD in server.blob_enabled)
        server.blob_enabled.discard(CCD)  # fake server alerts when the client never enabled BLOBs
        await cam.start_exposure(duration=1.0)
        with pytest.raises(DeviceError, match="exposure failed"):
            await cam.get_image_array()
    finally:
        await cam.disconnect()


@pytest.mark.requirement("TC-EQP-CAM-030")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_030_cooling_sensor_info_and_capabilities(server):
    """EQP-CAM-030: temperature, cooler control, sensor info and capabilities come from the live INDI properties."""
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        assert cam.get_temperature() == 12.5
        await cam.set_temperature(-10.0)
        await sent(server, CCD, "CCD_TEMPERATURE", {"CCD_TEMPERATURE_VALUE": "-10"})
        await sent(server, CCD, "CCD_COOLER", {"COOLER_ON": "On"}, exact=False)

        info = await cam.get_sensor_info()
        assert info == {"pixel_size_um": 4.63, "sensor_width_px": 4144,
                        "sensor_height_px": 2822, "sensor_name": CCD}

        caps = cam.get_capabilities()
        assert caps.has_cooler and caps.can_set_gain and caps.can_bin
        assert (caps.max_bin_x, caps.sensor_width) == (4, 4144)
    finally:
        await cam.disconnect()


@pytest.mark.requirement("TC-EQP-CAM-040")
@pytest.mark.priority("MVP")
async def test_tc_eqp_cam_040_simulator_stays_offline():
    """EQP-CAM-040: the simulator camera works with no INDI server at all."""
    sim = indi.IndiCameraSimulator()
    await sim.connect()
    await sim.start_exposure(duration=1.0)
    assert (await sim.get_image_array()).shape == (1080, 1920)
    assert sim.get_temperature() != sim.get_temperature()  # NaN: no live device
    await sim.disconnect()


# --- mount -----------------------------------------------------------------

@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_status_slew_park_and_tracking(server):
    """EQP-MNT-010: live status, slew (degrees -> hours), tracking and park map to standard telescope properties."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        status = await mount.get_status()
        assert status["right_ascension"] == 6.5 and status["declination"] == -10.5
        assert status["site_longitude"] == -10.0  # INDI 350°E -> ASCOM-style -10°
        assert status["side_of_pier"] == "West" and status["at_park"] is True
        assert status["tracking"] is False and status["sidereal_time"] == 5.5

        await mount.unpark()  # this fake mount starts parked, and a parked mount refuses to move
        await sent(server, MOUNT, "TELESCOPE_PARK", {"PARK": "Off", "UNPARK": "On"})

        async def _unparked():
            return not (await mount.get_status())["at_park"]

        await eventually(_unparked)

        await mount.slew_to_coordinates(ra=180.0, dec=45.0)
        await sent(server, MOUNT, "ON_COORD_SET", {"TRACK": "On"}, exact=False)
        await sent(server, MOUNT, "EQUATORIAL_EOD_COORD", {"RA": "12", "DEC": "45"})

        async def _arrived():
            s = await mount.get_status()
            return s if s["right_ascension"] == 12.0 else None

        assert (await eventually(_arrived))["declination"] == 45.0

        await mount.set_tracking(True)
        await sent(server, MOUNT, "TELESCOPE_TRACK_STATE", {"TRACK_ON": "On", "TRACK_OFF": "Off"})
        await mount.abort_slew()
        await sent(server, MOUNT, "TELESCOPE_ABORT_MOTION")
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_parked_mount_is_not_sent_movement_commands(server):
    """EQP-MNT-010: while parked, slews, jogs, find-home, sync and enabling tracking are all refused before
    anything is sent; stopping, disabling tracking and unparking still work."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        assert (await mount.get_status())["at_park"] is True
        for refused in (
            mount.slew_to_coordinates(ra=180.0, dec=45.0),
            mount.slew_to_altaz(alt=45.0, az=90.0),
            mount.move_axis(1, 0.5),
            mount.find_home(),
            mount.sync_to_coordinates(ra=180.0, dec=45.0),
            mount.set_tracking(True),
        ):
            with pytest.raises(MountParkedError, match="parked"):
                await refused
        await asyncio.sleep(0.1)
        for prop in ("EQUATORIAL_EOD_COORD", "HORIZONTAL_COORD", "TELESCOPE_MOTION_NS", "TELESCOPE_HOME",
                     "ON_COORD_SET", "TELESCOPE_TRACK_STATE"):
            assert commands(server, MOUNT, prop) == [], prop

        await mount.move_axis(1, 0.0)   # a stop is always allowed
        await sent(server, MOUNT, "TELESCOPE_MOTION_NS", {"MOTION_NORTH": "Off", "MOTION_SOUTH": "Off"})
        await mount.set_tracking(False)   # disabling tracking is always allowed
        await sent(server, MOUNT, "TELESCOPE_TRACK_STATE", {"TRACK_ON": "Off", "TRACK_OFF": "On"})
        await mount.abort_slew()
        await sent(server, MOUNT, "TELESCOPE_ABORT_MOTION")
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_home_and_park_positions_are_separate(server):
    """EQP-MNT-010: on a driver whose TELESCOPE_HOME has only SET/GO (LX200 OnStep), Home sends GO, Set Home
    sends SET, and Set Park Position sends PARK_CURRENT on the separate park option."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        await mount.unpark()

        async def _unparked():
            return not (await mount.get_status())["at_park"]

        await eventually(_unparked)
        await mount.find_home()
        await sent(server, MOUNT, "TELESCOPE_HOME", {"SET": "Off", "GO": "On"})
        await mount.set_home_position()
        await sent(server, MOUNT, "TELESCOPE_HOME", {"SET": "On", "GO": "Off"})
        await mount.set_park_position()
        await sent(server, MOUNT, "TELESCOPE_PARK_OPTION",
                   {"PARK_CURRENT": "On", "PARK_DEFAULT": "Off", "PARK_WRITE_DATA": "Off"})
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
@pytest.mark.parametrize("firmware", [None, "1.2.5"])
async def test_tc_eqp_mnt_010_refused_park_position_is_reported(server, firmware):
    """EQP-MNT-010: when the driver refuses to store the park position (ZWO AM5 before homing, say), Set Park
    Position fails with the driver's reason instead of reporting success."""
    reason = "[ERROR] Mount refused the park position: the mount has to be homed first."
    server.refusals["TELESCOPE_PARK_OPTION"] = reason
    if firmware:
        server.devices[MOUNT]["on_connect"].append(text_vec(MOUNT, "MOUNT_FIRMWARE", {"VERSION": firmware}))
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        await mount.unpark()

        async def _unparked():
            return not (await mount.get_status())["at_park"]

        await eventually(_unparked)
        with pytest.raises(DeviceError, match="homed first") as refused:
            await mount.set_park_position()
        assert f"mount firmware: {firmware or 'not reported by this driver'}" in str(refused.value)
        assert "INDI driver version:" in str(refused.value)
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-020")
@pytest.mark.priority("MVP")
def test_tc_eqp_mnt_020_jog_rate_on_numbered_slew_rates():
    """EQP-MNT-020: a driver with numbered slew-rate elements (LX200 OnStep: 0-9) still gets a jog speed
    chosen — slowest tier for guiding speeds, fastest for 10 deg/s — instead of being left at its default."""
    from galileo.mount_limits import JOG_RATE_LEVELS
    onstep = [str(i) for i in range(10)]
    pick = indi.IndiMountAdapter._slew_rate_element
    for level, rate in JOG_RATE_LEVELS.items():   # the Mount page's level n selects OnStep rate n
        assert pick(rate, onstep) == str(level)
    assert pick(5.0, onstep) == "9" and pick(1.0, onstep) == "8"   # the Imaging nudge pad's speeds
    standard = ["SLEW_GUIDE", "SLEW_CENTERING", "SLEW_FIND", "SLEW_MAX"]
    assert pick(10.0, standard) == "SLEW_MAX" and pick(0.1, standard) == "SLEW_CENTERING"


@pytest.mark.requirement("TC-EQP-MNT-020")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_020_jog_direction_and_rate(server):
    """EQP-MNT-020: move_axis picks direction from the rate's sign and a matching INDI slew rate; 0 stops."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        await mount.unpark()  # a parked mount refuses to jog

        async def _unparked():
            return not (await mount.get_status())["at_park"]

        await eventually(_unparked)
        await mount.move_axis(1, 0.5)  # secondary axis, positive = north, fast
        await sent(server, MOUNT, "TELESCOPE_SLEW_RATE", {"SLEW_FIND": "On"}, exact=False)
        await sent(server, MOUNT, "TELESCOPE_MOTION_NS", {"MOTION_NORTH": "On", "MOTION_SOUTH": "Off"})
        await mount.move_axis(1, 0.0)
        await sent(server, MOUNT, "TELESCOPE_MOTION_NS", {"MOTION_NORTH": "Off", "MOTION_SOUTH": "Off"})
        # This fake mount defines no TELESCOPE_MOTION_WE — unsupported ops say so.
        with pytest.raises(DevicePropertyError, match="TELESCOPE_MOTION_WE"):
            await mount.move_axis(0, 0.1)
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-020")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_020_driver_slew_rates_and_reversal_are_mirrored_and_set(server):
    """EQP-MNT-020: the jog pad offers the driver's own slew rates, selecting one is sent once and then
    move_axis leaves it alone, and axis reversal is read from and written to the driver."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        await mount.unpark()

        async def _unparked():
            return not (await mount.get_status())["at_park"]

        await eventually(_unparked)
        status = await mount.get_status()
        assert status["slew_rates"] == ["SLEW_GUIDE", "SLEW_CENTERING", "SLEW_FIND", "SLEW_MAX"]
        assert status["slew_rate_index"] == 0
        assert status["axis_reversed"] == (True, False)   # (primary = east/west, secondary = north/south)

        await mount.set_slew_rate(2)
        await sent(server, MOUNT, "TELESCOPE_SLEW_RATE", {"SLEW_FIND": "On"}, exact=False)
        await mount.move_axis(1, 0.001)   # would snap to SLEW_GUIDE if the choice were not kept
        await sent(server, MOUNT, "TELESCOPE_MOTION_NS", {"MOTION_NORTH": "On", "MOTION_SOUTH": "Off"})
        assert (await mount.get_status())["slew_rate_index"] == 2
        with pytest.raises(ValueError):
            await mount.set_slew_rate(9)

        await mount.set_axis_reversed(1, True)
        await sent(server, MOUNT, "TELESCOPE_REVERSE_MOTION", {"REVERSE_NS": "On", "REVERSE_EW": "On"})
    finally:
        await mount.disconnect()


# --- filter wheel / focuser --------------------------------------------------

@pytest.mark.requirement("TC-EQP-FW-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_fw_010_names_and_zero_based_position(server):
    """EQP-FW-010: filter names are read on connect; positions are 0-based here but 1-based on the wire."""
    wheel = make(indi.IndiFWAdapter, server, WHEEL)
    await wheel.connect()
    try:
        assert wheel.filter_names == ["L", "R", "Ha"] and wheel.position == 0
        await wheel.move_to(2)  # blocks until the slot change completes
        await sent(server, WHEEL, "FILTER_SLOT", {"FILTER_SLOT_VALUE": "3"})
        status = await wheel.get_status()
        assert status["position"] == 2 and status["filter_names"] == ["L", "R", "Ha"]
    finally:
        await wheel.disconnect()


@pytest.mark.requirement("TC-EQP-FW-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_fw_010_names_read_again_when_published_after_connect(server):
    """EQP-FW-010: a driver that publishes FILTER_NAME just after connect must not leave the names empty
    (the block dialogs' Filter box was intermittently blank)."""
    wheel = make(indi.IndiFWAdapter, server, WHEEL)
    await wheel.connect()
    try:
        wheel._filter_names = []          # as if the read at connect had run before the property existed
        assert wheel.filter_names == ["L", "R", "Ha"]
    finally:
        await wheel.disconnect()


@pytest.mark.requirement("TC-EQP-FW-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_fw_010_move_waits_for_a_slow_driver_to_acknowledge(server):
    """EQP-FW-010: ``move_to`` returns only once the change is done, even if the driver's Busy reply
    arrives late (a loaded machine or a slow network). Before the fix it saw the old Ok state and
    returned straight away, leaving ``position`` reading the old slot."""
    import time
    original = server._on_command

    def slow(sock, elem):
        if elem.get("name") == "FILTER_SLOT":
            time.sleep(0.4)
        original(sock, elem)

    server._on_command = slow
    wheel = make(indi.IndiFWAdapter, server, WHEEL)
    await wheel.connect()
    try:
        await wheel.move_to(2)
        status = await wheel.get_status()
        assert status["position"] == 2
        assert not wheel.is_moving
    finally:
        await wheel.disconnect()


@pytest.mark.requirement("TC-EQP-FOC-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_foc_010_absolute_relative_moves_and_limits(server):
    """EQP-FOC-010: absolute/relative moves use the standard properties; travel limits come from the driver."""
    focuser = make(indi.IndiFocuserAdapter, server, FOCUSER)
    await focuser.connect()
    try:
        assert (focuser.position, focuser.max_step, focuser.max_increment) == (5000, 60000, 2000)
        moving = asyncio.create_task(focuser.move_to(5200))

        async def _moving():
            s = await focuser.get_status()
            return s if s["is_moving"] else None

        await eventually(_moving)          # the fake reports Busy briefly, like a real move
        await moving                       # which move_to waits out
        await sent(server, FOCUSER, "ABS_FOCUS_POSITION", {"FOCUS_ABSOLUTE_POSITION": "5200"})
        status = await focuser.get_status()
        assert not status["is_moving"]
        assert status["temperature"] == 8.25 and status["position"] == 5200

        await focuser.move_by(-150)
        await sent(server, FOCUSER, "FOCUS_MOTION", {"FOCUS_INWARD": "On", "FOCUS_OUTWARD": "Off"})
        await sent(server, FOCUSER, "REL_FOCUS_POSITION", {"FOCUS_RELATIVE_POSITION": "150"})
    finally:
        await focuser.disconnect()


@pytest.mark.requirement("TC-EQP-FOC-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_foc_010_move_without_motion_properties_raises_not_recurses():
    """EQP-FOC-010: a focuser exposing neither absolute nor relative position raises, instead of move_to/move_by recursing forever."""
    from galileo.exceptions import DevicePropertyError
    focuser = indi.IndiFocuserAdapter()
    focuser._has = lambda name: False
    with pytest.raises(DevicePropertyError):
        await focuser.move_to(100)
    with pytest.raises(DevicePropertyError):
        await focuser.move_by(10)


@pytest.mark.requirement("TC-EQP-FOC-040")
@pytest.mark.priority("P2")
async def test_tc_eqp_foc_040_pulse_mode_runs_timed_moves_and_tracks_a_virtual_position(server):
    """EQP-FOC-040: a Pulse-mode focuser is moved with FOCUS_TIMER only; its position starts at the middle
    of the 0..50000 axis (or the retained position) and advances by each completed pulse, signed by direction."""
    from galileo.focuser_settings import PULSE_MIDDLE, PULSE_RANGE_MAX, FocuserSettings
    focuser = make(indi.IndiFocuserAdapter, server, FOCUSER)
    seen: list[int] = []
    focuser.position_listener = seen.append
    focuser.configure(FocuserSettings(mode="Pulse"))
    await focuser.connect()
    try:
        assert (focuser.position, focuser.max_step) == (PULSE_MIDDLE, PULSE_RANGE_MAX)   # driver's 5000 ignored
        await focuser.move_by(300)
        await sent(server, FOCUSER, "FOCUS_MOTION", {"FOCUS_OUTWARD": "On", "FOCUS_INWARD": "Off"})
        await sent(server, FOCUSER, "FOCUS_TIMER", {"FOCUS_TIMER_VALUE": "300"})
        assert focuser.position == PULSE_MIDDLE + 300
        await focuser.move_to(PULSE_MIDDLE - 100)
        await sent(server, FOCUSER, "FOCUS_MOTION", {"FOCUS_INWARD": "On", "FOCUS_OUTWARD": "Off"})
        await sent(server, FOCUSER, "FOCUS_TIMER", {"FOCUS_TIMER_VALUE": "400"})
        assert focuser.position == PULSE_MIDDLE - 100
        assert seen == [PULSE_MIDDLE + 300, PULSE_MIDDLE - 100]
        assert not commands(server, FOCUSER, "ABS_FOCUS_POSITION") and not commands(server, FOCUSER, "REL_FOCUS_POSITION")
        assert (await focuser.get_status())["mode"] == "Pulse"
    finally:
        await focuser.disconnect()


@pytest.mark.requirement("TC-EQP-FOC-040")
@pytest.mark.priority("P2")
async def test_tc_eqp_foc_040_pulse_mode_starts_from_the_retained_position_and_rejects_tiny_pulses(server):
    """EQP-FOC-040/050: the retained position, not the middle, is the start point after a restart; a pulse
    below the minimum is not sent (and moves nothing); set_position re-calibrates and is retained."""
    from galileo.focuser_settings import FocuserSettings
    focuser = make(indi.IndiFocuserAdapter, server, FOCUSER)
    seen: list[int] = []
    focuser.position_listener = seen.append
    focuser.configure(FocuserSettings(mode="Pulse", position=31_234))
    await focuser.connect()
    try:
        assert focuser.position == 31_234
        await focuser.move_by(10)
        assert focuser.position == 31_234 and not commands(server, FOCUSER, "FOCUS_TIMER")
        focuser.set_position(25_000)
        assert focuser.position == 25_000 and seen == [25_000]
    finally:
        await focuser.disconnect()


@pytest.mark.requirement("TC-EQP-FOC-050")
@pytest.mark.priority("P2")
async def test_tc_eqp_foc_050_travel_limits_guard_pulse_and_absolute_moves(server):
    """EQP-FOC-050: moves are held between the user-set minimum and maximum travel, in both modes."""
    from galileo.focuser_settings import FocuserSettings
    focuser = make(indi.IndiFocuserAdapter, server, FOCUSER)
    focuser.configure(FocuserSettings(mode="Pulse", position=25_000, travel_min=24_000, travel_max=26_000))
    await focuser.connect()
    try:
        await focuser.move_to(30_000)
        await sent(server, FOCUSER, "FOCUS_TIMER", {"FOCUS_TIMER_VALUE": "1000"})
        assert focuser.position == 26_000
        await focuser.move_by(-9_000)
        assert focuser.position == 24_000
        focuser.configure(FocuserSettings(mode="Absolute", travel_min=5_100, travel_max=5_300))
        await focuser.move_to(9_000)
        await sent(server, FOCUSER, "ABS_FOCUS_POSITION", {"FOCUS_ABSOLUTE_POSITION": "5300"})
    finally:
        await focuser.disconnect()


@pytest.mark.requirement("TC-EQP-FOC-040")
@pytest.mark.priority("P2")
async def test_tc_eqp_foc_040_pulse_mode_without_a_timer_property_raises():
    """EQP-FOC-040: Pulse mode on a driver with no FOCUS_TIMER raises a clear error instead of moving nothing."""
    from galileo.focuser_settings import FocuserSettings
    focuser = indi.IndiFocuserAdapter()
    focuser.configure(FocuserSettings(mode="Pulse"))
    focuser._has = lambda name: False
    with pytest.raises(DevicePropertyError, match="FOCUS_TIMER"):
        await focuser.move_by(200)


# --- rotator -----------------------------------------------------------------

@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_rot_010_position_goto_reverse_and_sync(server):
    """EQP-ROT-010: rotator position is read live; goto, reverse and set-as-zero use the standard INDI properties."""
    rot = make(indi.IndiRotatorAdapter, server, ROTATOR)
    await rot.connect()
    try:
        status = await rot.get_status()
        assert status["position"] == status["mechanical_position"] == 10.0
        assert status["reverse"] is False and status["can_sync"] is True and status["max_angle"] == 360.0

        await rot.move_to_angle(158.29)
        await sent(server, ROTATOR, "ABS_ROTATOR_ANGLE", {"ANGLE": "158.29"})

        async def _arrived():
            s = await rot.get_status()
            return s if s["position"] == 158.29 and not s["is_moving"] else None

        await eventually(_arrived)  # the fake reports Busy briefly, then the new angle

        await rot.set_reverse(True)
        await sent(server, ROTATOR, "ROTATOR_REVERSE", {"INDI_ENABLED": "On", "INDI_DISABLED": "Off"})
        await rot.sync_position(0.0)
        await sent(server, ROTATOR, "SYNC_ROTATOR_ANGLE", {"ANGLE": "0"})
        await rot.halt()
        await sent(server, ROTATOR, "ROTATOR_ABORT_MOTION")
    finally:
        await rot.disconnect()


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_rot_010_backlash_unsupported_is_reported(server):
    """EQP-ROT-010: a driver without backlash properties (like the INDI Rotator Simulator) says so instead of failing silently."""
    rot = make(indi.IndiRotatorAdapter, server, ROTATOR)
    await rot.connect()
    try:
        assert (await rot.get_status())["backlash_supported"] is False
        with pytest.raises(DevicePropertyError, match="ROTATOR_BACKLASH_STEPS"):
            await rot.set_backlash(2.0)
    finally:
        await rot.disconnect()


@pytest.mark.requirement("TC-EQP-AUX-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_aux_010_lists_every_device_unfiltered(server):
    """EQP-AUX-010: Aux discovery lists every device on the server, not filtered by DRIVER_INTERFACE."""
    aux = indi.get_adapter_class(DeviceCategory.AUX)(host="127.0.0.1", port=server.port)
    names = await aux.list_available_devices(DeviceCategory.AUX)
    assert set(names) == {CCD, MOUNT, WHEEL, FOCUSER, ROTATOR}


@pytest.mark.requirement("TC-EQP-AUX-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_aux_010_property_groups_and_writes(server):
    """EQP-AUX-010: the Aux adapter exposes a connected driver's own properties, grouped by INDI group
    (one tab per group), and a write lands as the matching vector kind (number/switch/text)."""
    aux = make(indi.IndiAuxAdapter, server, FOCUSER)
    await aux.connect()
    try:
        groups = await aux.get_property_groups()
        assert [g.name for g in groups] == ["Main"]  # the fake server's focuser puts everything in one group
        by_name = {p.name: p for p in groups[0].properties}
        assert set(by_name) >= {"DRIVER_INFO", "CONNECTION", "ABS_FOCUS_POSITION", "FOCUS_MOTION", "FOCUS_TEMPERATURE"}
        assert by_name["DRIVER_INFO"].kind == "text"
        assert by_name["ABS_FOCUS_POSITION"].kind == "number" and by_name["ABS_FOCUS_POSITION"].perm == "rw"
        assert by_name["FOCUS_MOTION"].kind == "switch" and by_name["FOCUS_MOTION"].rule == "OneOfMany"
        assert by_name["FOCUS_TEMPERATURE"].perm == "ro"

        await aux.write_property("ABS_FOCUS_POSITION", {"FOCUS_ABSOLUTE_POSITION": 5200})
        await sent(server, FOCUSER, "ABS_FOCUS_POSITION", {"FOCUS_ABSOLUTE_POSITION": "5200"})
        await aux.write_property("FOCUS_MOTION", {"FOCUS_INWARD": True})
        await sent(server, FOCUSER, "FOCUS_MOTION", {"FOCUS_INWARD": "On"}, exact=False)

        with pytest.raises(DevicePropertyError, match="NOPE"):
            await aux.write_property("NOPE", {"x": 1})
    finally:
        await aux.disconnect()


@pytest.mark.requirement("TC-EQP-AUX-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_aux_010_alpaca_switch_channels_and_writes():
    """EQP-AUX-010: the Alpaca Aux adapter reads ISwitchV2 channels, splitting a boolean 0..1 step-1
    range from an analog one, and a write lands on the matching endpoint (setswitch/setswitchvalue)."""
    from unittest.mock import AsyncMock

    from galileo.adapters import alpaca

    aux = alpaca.AlpacaAuxAdapter(host="127.0.0.1", port=11111)
    values = {
        ("maxswitch", ()): 2,
        ("getswitchname", (("Id", 0),)): "Power-Cam",
        ("getswitchdescription", (("Id", 0),)): "Camera power relay",
        ("canwrite", (("Id", 0),)): True,
        ("minswitchvalue", (("Id", 0),)): 0.0,
        ("maxswitchvalue", (("Id", 0),)): 1.0,
        ("switchstep", (("Id", 0),)): 1.0,
        ("getswitch", (("Id", 0),)): True,
        ("getswitchname", (("Id", 1),)): "Dew-Heater",
        ("getswitchdescription", (("Id", 1),)): "Dew heater power level",
        ("canwrite", (("Id", 1),)): True,
        ("minswitchvalue", (("Id", 1),)): 0.0,
        ("maxswitchvalue", (("Id", 1),)): 100.0,
        ("switchstep", (("Id", 1),)): 5.0,
        ("getswitchvalue", (("Id", 1),)): 25.0,
    }

    async def fake_get(attribute, timeout=10.0, **extra):
        return values[(attribute, tuple(sorted(extra.items())))]

    aux._get = fake_get
    aux._put = AsyncMock()

    groups = await aux.get_property_groups()
    assert len(groups) == 1 and groups[0].name == "Switches"
    by_label = {p.label: p for p in groups[0].properties}
    assert by_label["Camera power relay"].kind == "switch"
    assert by_label["Camera power relay"].elements[0].value is True
    assert by_label["Dew heater power level"].kind == "number"
    dew = by_label["Dew heater power level"].elements[0]
    assert (dew.min, dew.max, dew.step) == (0.0, 100.0, 5.0)

    await aux.write_property("0", {"0": False})
    aux._put.assert_awaited_with("setswitch", Id=0, State=False)
    await aux.write_property("1", {"1": 50.0})
    aux._put.assert_awaited_with("setswitchvalue", Id=1, Value=50.0)


@pytest.mark.requirement("TC-EQP-ROT-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_rot_010_alpaca_rotator_status_and_commands():
    """EQP-ROT-010: the Alpaca rotator reads IRotatorV3 Position/MechanicalPosition and has no backlash."""
    from unittest.mock import AsyncMock

    from galileo.adapters import alpaca

    rot = alpaca.AlpacaRotatorAdapter(host="127.0.0.1", port=11111)
    values = {"name": "Rot", "description": "d", "driverinfo": "i", "driverversion": "1",
              "position": 45.5, "mechanicalposition": 12.25, "ismoving": False, "reverse": True}
    rot._get = AsyncMock(side_effect=lambda attr: values[attr])
    rot._put = AsyncMock()

    status = await rot.get_status()
    assert (status["position"], status["mechanical_position"], status["reverse"]) == (45.5, 12.25, True)
    assert status["backlash_supported"] is False and rot.sky_angle == 45.5 and rot.mechanical_angle == 12.25

    await rot.sync_position(0.0)
    rot._put.assert_awaited_with("sync", Position=0.0)
    await rot.set_reverse(False)
    rot._put.assert_awaited_with("reverse", Reverse=False)
    await rot.halt()
    rot._put.assert_awaited_with("halt")
    with pytest.raises(DevicePropertyError, match="backlash"):
        await rot.set_backlash(1.0)


@pytest.mark.requirement("TC-EQP-040")
@pytest.mark.priority("MVP")
def test_tc_eqp_040_a_second_connect_waits_for_the_servers_first_property_burst(monkeypatch):
    """EQP-040: devices connecting to one INDI server at the same time (Connect All Devices) must all see its devices;
    a caller that finds the shared client already open still waits for the server's property burst."""
    import threading

    class SlowClient:
        def __init__(self, host, port):
            self.host, self.port, self.refcount, self.ready = host, port, 0, threading.Event()
            self.alive = True

        def open(self):
            pass

        def wait_settled(self, **_):
            time.sleep(0.3)
            self.ready.set()

        def device_names(self):
            return ["CCD Simulator"] if self.ready.is_set() else []

        def close(self):
            self.alive = False

    monkeypatch.setattr(indi_client, "IndiClient", SlowClient)
    seen: list[list[str]] = []
    opened = threading.Event()

    def first():
        client = indi_client.acquire_client("srv", 7624)
        seen.append(client.device_names())

    def second():
        opened.wait(2)
        client = indi_client.acquire_client("srv", 7624)
        seen.append(client.device_names())
        indi_client.release_client(client)

    a, b = threading.Thread(target=first), threading.Thread(target=second)
    a.start()
    while not indi_client._registry:           # the first caller has opened the client and is settling
        time.sleep(0.01)
    opened.set()
    b.start()
    a.join(5)
    b.join(5)
    assert seen == [["CCD Simulator"]] * 2
    for client in list(indi_client._registry.values()):
        indi_client.release_client(client)
    assert indi_client._registry == {}


@pytest.mark.requirement("TC-IMG-250")
@pytest.mark.priority("P2")
async def test_tc_img_250_the_driver_saves_locally_once_its_files_are_seen_here(server, tmp_path, monkeypatch):
    """IMG-250: the first local exposure is also sent; once the driver's file is readable here, later ones are not."""
    monkeypatch.setattr(indi.IndiCameraAdapter, "_server_is_this_machine", lambda self: True)
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        for wanted in ("UPLOAD_BOTH", "UPLOAD_LOCAL"):
            await cam.start_exposure(duration=0.1, upload="local", upload_dir=str(tmp_path))
            image = await cam.get_image_array()
            assert (image == IMAGE).all()
            await sent(server, CCD, "UPLOAD_MODE", {wanted: "On"}, exact=False)
            assert cam.last_upload_file is not None and cam.last_upload_file.parent == tmp_path
        await sent(server, CCD, "UPLOAD_SETTINGS", {"UPLOAD_DIR": str(tmp_path)}, exact=False)
        # An exposure that doesn't ask (autofocus, solving) goes back to downloading.
        await cam.start_exposure(duration=0.1)
        await cam.get_image_array()
        await sent(server, CCD, "UPLOAD_MODE", {"UPLOAD_CLIENT": "On"}, exact=False)
        assert cam.last_upload_file is None
    finally:
        await cam.disconnect()


@pytest.mark.requirement("TC-IMG-250")
@pytest.mark.priority("P2")
async def test_tc_img_250_a_server_elsewhere_is_downloaded_from(server, tmp_path, monkeypatch):
    """IMG-250: a server that doesn't share this disk is never asked to save into a folder here."""
    monkeypatch.setattr(indi.IndiCameraAdapter, "_server_is_this_machine", lambda self: False)
    cam = make(indi.IndiCameraAdapter, server, CCD)
    await cam.connect()
    try:
        await cam.start_exposure(duration=0.1, upload="local", upload_dir=str(tmp_path))
        assert (await cam.get_image_array() == IMAGE).all()
        await sent(server, CCD, "UPLOAD_MODE", {"UPLOAD_CLIENT": "On"}, exact=False)
        assert not commands(server, CCD, "UPLOAD_SETTINGS") and cam.last_upload_file is None
    finally:
        await cam.disconnect()


ROOF = "RollOff Simulator"


def _roof_server(parked: bool = True, extra_props: tuple[str, ...] = ()) -> FakeIndiServer:
    from tests.indi_fake_server import sw_vec, text_vec
    static = [text_vec(ROOF, "DRIVER_INFO", {"DRIVER_NAME": "RollOff", "DRIVER_EXEC": "indi_rolloff_dome",
                                             "DRIVER_VERSION": "1.0", "DRIVER_INTERFACE": "32"}),
              sw_vec(ROOF, "CONNECTION", {"CONNECT": False, "DISCONNECT": True})]
    on_connect = [sw_vec(ROOF, "DOME_PARK", {"PARK": parked, "UNPARK": not parked}),
                  *[sw_vec(ROOF, p, {"A": False, "B": True}) for p in extra_props]]
    srv = FakeIndiServer(extras={ROOF: {"static": static, "on_connect": on_connect}})
    srv._SLOW = srv._SLOW | {"DOME_PARK"}
    return srv


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_dome_010_roll_off_roof_opens_and_closes_by_parking():
    """EQP-DOME-010: a roof with no shutter is opened by unparking and closed by parking, and reads so only once there."""
    srv = _roof_server()
    try:
        dome = make(indi.IndiDomeAdapter, srv, ROOF)
        await dome.connect()
        assert (await dome.get_status())["shutter_state"] == "Closed"
        await dome.open_shutter()
        assert (await dome.get_status())["shutter_state"] == "Open"
        await dome.close_shutter()
        status = await dome.get_status()
        assert status["shutter_state"] == "Closed" and status["is_at_park"]
        assert list(commands(srv, ROOF, "DOME_PARK")) == [
            {"PARK": "Off", "UNPARK": "On"}, {"PARK": "On", "UNPARK": "Off"}]
        srv.refusals["DOME_PARK"] = "Roof is jammed"
        with pytest.raises(DeviceError, match="jammed"):
            await dome.open_shutter()
        assert (await dome.get_status())["shutter_state"] != "Closed"
        await dome.disconnect()
    finally:
        srv.close()


@pytest.mark.requirement("TC-EQP-DOME-010")
@pytest.mark.priority("P2")
async def test_tc_eqp_dome_010_rotating_dome_without_a_shutter_is_not_closed_by_parking():
    """EQP-DOME-010: parking a rotating dome does not close it, so Close must not claim it did."""
    srv = _roof_server(parked=False, extra_props=("ABS_DOME_POSITION",))
    try:
        dome = make(indi.IndiDomeAdapter, srv, ROOF)
        await dome.connect()
        with pytest.raises(DeviceError):
            await dome.close_shutter()
        assert not commands(srv, ROOF, "DOME_PARK")
        await dome.disconnect()
    finally:
        srv.close()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_a_park_already_under_way_is_not_sent_again(server):
    """EQP-MNT-010: INDI reads a second park request during parking as "abort", so park() must not repeat it."""
    server._SLOW = server._SLOW | {"TELESCOPE_PARK"}
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    await mount.park()
    assert (await mount.get_status())["at_park"] is False   # PARK is on, but it is still moving
    await mount.park()
    assert len(list(commands(server, MOUNT, "TELESCOPE_PARK"))) == 1
    await asyncio.sleep(0.5)
    assert (await mount.get_status())["at_park"] is True
    await mount.disconnect()


# --- serial port search (EQP-090) -----------------------------------------

class _SerialFocuser(FakeIndiServer):
    """A focuser whose configured port is wrong: it refuses to connect until Auto Search is on."""

    def __init__(self, found: bool) -> None:
        self.found = found
        self.auto = False
        props = self._props()
        super().__init__(extras={"Serial Focuser": props})

    @staticmethod
    def _props():
        from tests.indi_fake_server import _devices, sw_vec
        dev = "Serial Focuser"
        base = _devices()[FOCUSER]
        static = [x.replace(FOCUSER, dev) for x in base["static"]]
        static += [text_vec(dev, "DEVICE_PORT", {"PORT": "/dev/ttyUSB0"}, perm="rw"),
                   sw_vec(dev, "DEVICE_AUTO_SEARCH", {"INDI_ENABLED": False, "INDI_DISABLED": True}),
                   sw_vec(dev, "DEVICE_PORT_SCAN", {"Scan Ports": False}, rule="AtMostOne")]
        return {"static": static, "on_connect": []}

    def _on_command(self, sock, elem) -> None:
        dev, name = elem.get("device", ""), elem.get("name", "")
        values = {c.get("name", ""): (c.text or "").strip() for c in elem}
        if name == "DEVICE_AUTO_SEARCH":
            self.auto = values.get("INDI_ENABLED") == "On"
        if dev == "Serial Focuser" and name == "CONNECTION" and not (self.auto and self.found):
            self.received.append((elem.tag, dev, name, values))
            self._send(sock, '<setSwitchVector device="Serial Focuser" name="CONNECTION" state="Alert">'
                             '<oneSwitch name="CONNECT">Off</oneSwitch>'
                             '<oneSwitch name="DISCONNECT">On</oneSwitch></setSwitchVector>')
            return
        super()._on_command(sock, elem)


@pytest.mark.requirement("TC-EQP-090")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("found", [True, False])
async def test_tc_eqp_090_failed_serial_connect_searches_the_ports(found):
    """EQP-090: a serial device that does not connect gets Auto Search and a port scan, and says what it is doing."""
    from galileo import connect_status

    srv = _SerialFocuser(found)
    said: list[str] = []
    connect_status.add_listener(said.append)
    try:
        focuser = indi.IndiFocuserAdapter(host="127.0.0.1", port=srv.port, device_name="Serial Focuser")
        if found:
            await focuser.connect()
            assert focuser.is_connected and "connected on port" in said[-1]
            await focuser.disconnect()
        else:
            with pytest.raises(DeviceConnectionError, match="searching the serial ports"):
                await focuser.connect()
            assert "not found on any serial port" in said[-1]
        assert commands(srv, "Serial Focuser", "DEVICE_AUTO_SEARCH")[-1]["INDI_ENABLED"] == "On"
        assert commands(srv, "Serial Focuser", "DEVICE_PORT_SCAN") == [{"Scan Ports": "On"}]
        assert any("Auto Search" in line for line in said)
    finally:
        connect_status.remove_listener(said.append)
        srv.close()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_slew_right_after_unpark_is_not_refused(server):
    """EQP-MNT-010: unpark() returns only once the driver has answered, so a slew issued next is accepted."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        await mount.unpark()
        await mount.slew_to_coordinates(ra=180.0, dec=45.0)
        await sent(server, MOUNT, "EQUATORIAL_EOD_COORD", {"RA": "12", "DEC": "45"})
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_refused_unpark_raises(server):
    """EQP-MNT-010: an unpark the driver rejects raises with its reason instead of reporting success."""
    from galileo.exceptions import DeviceError
    server.refusals["TELESCOPE_PARK"] = "[ERROR] Mount refused to unpark."
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        with pytest.raises(DeviceError, match="refused to unpark"):
            await mount.unpark()
    finally:
        await mount.disconnect()


@pytest.mark.requirement("TC-EQP-MNT-010")
@pytest.mark.priority("MVP")
async def test_tc_eqp_mnt_010_unpark_waits_for_the_driver(server):
    """EQP-MNT-010: once unpark() returns the mount reads as unparked, so a slew straight after is not refused."""
    mount = make(indi.IndiMountAdapter, server, MOUNT)
    await mount.connect()
    try:
        await mount.park()
        await server_saw(lambda: mount._sw("TELESCOPE_PARK", "PARK"))
        await mount.unpark()
        assert not mount._sw("TELESCOPE_PARK", "PARK")
    finally:
        await mount.disconnect()
