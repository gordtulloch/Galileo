# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Shared fixtures and pytest configuration for the Galileo test suite."""

import json
import sys
import pytest
from unittest.mock import MagicMock, AsyncMock


@pytest.fixture(autouse=True)
def _dispose_qt_windows():
    """Delete every top-level Qt window a test leaves behind.

    A built ``AppWindow`` owns ~9 timers (per-page log refresh and device-status
    polling), and closing a window doesn't delete it — so each UI test used to
    leave its window, and those timers, ticking for the rest of the session.
    The cost of servicing them grows faster than the number of windows (20 idle
    windows burn ~70% of a core), so once enough UI tests had run, later tests
    slowed to a crawl or appeared to hang. Only acts if a test imported Qt.
    """
    yield
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = widgets.QApplication.instance() if widgets is not None else None
    if app is None:
        return
    from PySide6.QtCore import QEvent

    for window in app.topLevelWidgets():
        window.close()
        window.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


# ---------------------------------------------------------------------------
# Custom markers
# ---------------------------------------------------------------------------

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "requirement(tc_id): RTM Test Case ID (e.g. TC-ARCH-010)",
    )
    config.addinivalue_line(
        "markers",
        "priority(level): requirement priority — MVP, P2, or P3",
    )
    config.addinivalue_line(
        "markers",
        "soak: requires extended runtime (hours); excluded from normal CI",
    )
    config.addinivalue_line(
        "markers",
        "perf: wall-clock performance budget that depends on the machine's speed; excluded from the CI release gate",
    )
    config.addinivalue_line(
        "markers",
        "hardware: requires physical INDI/Alpaca hardware on the LAN",
    )
    config.addinivalue_line(
        "markers",
        "integration: requires a running external service (INDI, PHD2, solver, etc.)",
    )


# ---------------------------------------------------------------------------
# Device mock fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_indi_camera():
    cam = MagicMock(name="SimCamera")
    cam.device_type = "Camera"
    cam.name = "SimCamera"
    cam.backend = "indi"
    cam.is_connected = True
    cam.capabilities = MagicMock(
        has_cooler=True,
        can_set_gain=True,
        can_set_offset=True,
        can_bin=True,
        max_bin_x=4,
        max_bin_y=4,
        has_shutter=True,
        sensor_width=4656,
        sensor_height=3520,
        pixel_size_x=5.86,
        pixel_size_y=5.86,
    )
    cam.connect = AsyncMock()
    cam.disconnect = AsyncMock()
    cam.start_exposure = AsyncMock()
    cam.abort_exposure = AsyncMock()
    cam.get_image_array = AsyncMock(return_value=None)
    cam.set_temperature = AsyncMock()
    cam.get_temperature = MagicMock(return_value=-10.0)
    cam.get_cooler_power = MagicMock(return_value=55.0)
    cam.warm_up = AsyncMock()
    cam.get_properties = MagicMock(return_value={})
    cam.set_property = AsyncMock()
    return cam


@pytest.fixture
def mock_indi_mount():
    mnt = MagicMock(name="SimMount")
    mnt.device_type = "Mount"
    mnt.name = "SimMount"
    mnt.backend = "indi"
    mnt.is_connected = True
    mnt.ra = 12.5
    mnt.dec = 45.0
    mnt.altitude = 60.0
    mnt.azimuth = 180.0
    mnt.pier_side = "East"
    mnt.is_tracking = True
    mnt.is_slewing = False
    mnt.slew_to_coordinates = AsyncMock()
    mnt.abort_slew = AsyncMock()
    mnt.park = AsyncMock()
    mnt.unpark = AsyncMock()
    mnt.set_tracking = AsyncMock()
    mnt.set_tracking_rate = AsyncMock()
    mnt.sync_to_coordinates = AsyncMock()
    return mnt


@pytest.fixture
def mock_filter_wheel():
    fw = MagicMock(name="SimFW")
    fw.device_type = "FilterWheel"
    fw.name = "SimFW"
    fw.is_connected = True
    fw.filter_names = ["Ha", "OIII", "SII", "L", "R", "G", "B"]
    fw.position = 0
    fw.is_moving = False
    fw.move_to = AsyncMock()
    return fw


@pytest.fixture
def mock_focuser():
    foc = MagicMock(name="SimFocuser")
    foc.device_type = "Focuser"
    foc.name = "SimFocuser"
    foc.is_connected = True
    foc.position = 5000
    foc.temperature = 15.0
    foc.is_moving = False
    foc.move_to = AsyncMock()
    foc.move_by = AsyncMock()
    return foc


@pytest.fixture
def mock_rotator():
    rot = MagicMock(name="SimRotator")
    rot.device_type = "Rotator"
    rot.name = "SimRotator"
    rot.is_connected = True
    rot.mechanical_angle = 0.0
    rot.sky_angle = 0.0
    rot.move_to_angle = AsyncMock()
    return rot


@pytest.fixture
def mock_flat_panel():
    fp = MagicMock(name="SimFlatPanel")
    fp.device_type = "FlatPanel"
    fp.name = "SimFlatPanel"
    fp.is_connected = True
    fp.cover_state = "Closed"
    fp.brightness = 0
    fp.open_cover = AsyncMock()
    fp.close_cover = AsyncMock()
    fp.set_brightness = AsyncMock()
    fp.light_on = AsyncMock()
    fp.light_off = AsyncMock()
    return fp


@pytest.fixture
def mock_weather_station():
    wx = MagicMock(name="SimWeather")
    wx.device_type = "WeatherStation"
    wx.name = "SimWeather"
    wx.is_connected = True
    wx.cloud_cover = 0.1
    wx.wind_speed = 5.0
    wx.humidity = 60.0
    wx.temperature = 12.0
    wx.rain_rate = 0.0
    wx.is_safe = True
    wx.poll = AsyncMock()
    return wx


@pytest.fixture
def mock_safety_monitor():
    sm = MagicMock(name="SimSafetyMonitor")
    sm.device_type = "SafetyMonitor"
    sm.name = "SimSafetyMonitor"
    sm.is_connected = True
    sm.is_safe = True
    sm.explanation = "All sensors nominal"
    sm.poll = AsyncMock()
    return sm


@pytest.fixture
def mock_dome():
    dome = MagicMock(name="SimDome")
    dome.device_type = "Dome"
    dome.name = "SimDome"
    dome.is_connected = True
    dome.azimuth = 180.0
    dome.shutter_state = "Open"
    dome.is_at_park = False
    dome.slew_to_azimuth = AsyncMock()
    dome.open_shutter = AsyncMock()
    dome.close_shutter = AsyncMock()
    dome.park = AsyncMock()
    dome.abort_slew = AsyncMock()
    return dome


@pytest.fixture
def mock_guider():
    g = MagicMock(name="SimGuider")
    g.host = "localhost"
    g.port = 4400
    g.is_connected = True
    g.is_guiding = False
    g.rms_ra = 0.42
    g.rms_dec = 0.31
    g.connect = AsyncMock()
    g.start_guiding = AsyncMock()
    g.stop_guiding = AsyncMock()
    g.dither = AsyncMock()
    g.wait_for_settle = AsyncMock(return_value=True)
    return g


@pytest.fixture
def mock_switch_device():
    sw = MagicMock(name="SimSwitch")
    sw.device_type = "Switch"
    sw.name = "SimSwitch"
    sw.is_connected = True
    sw.switches = [
        MagicMock(name="Power-Cam", state=False, is_analog=False),
        MagicMock(name="Power-Mount", state=True, is_analog=False),
        MagicMock(name="Dew-Heater", state=0.0, is_analog=True),
    ]
    sw.set_switch = AsyncMock()
    return sw


@pytest.fixture
def mock_aux_device():
    from galileo.core.devices import AuxElement, AuxProperty, AuxPropertyGroup

    aux = MagicMock(name="SimAux")
    aux.device_type = "Aux"
    aux.name = "SimAux"
    aux.is_connected = True
    aux.get_property_groups = AsyncMock(return_value=[
        AuxPropertyGroup(name="Main Control", properties=[
            AuxProperty(
                name="CAP_PARK", label="Dust Cover", kind="switch", group="Main Control",
                rule="OneOfMany", state="Ok",
                elements=[
                    AuxElement(name="PARK", label="Park", value=False),
                    AuxElement(name="UNPARK", label="Unpark", value=True),
                ],
            ),
        ]),
    ])
    aux.write_property = AsyncMock()
    return aux


# ---------------------------------------------------------------------------
# Equipment profile fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def minimal_profile():
    return {
        "name": "TestSetup",
        "version": 1,
        "piers": [
            {
                "name": "Pier-1",
                "optical_trains": [
                    {
                        "name": "MainScope",
                        "focal_length_mm": 1000,
                        "aperture_mm": 200,
                        "camera": {
                            "name": "SimCamera",
                            "backend": "indi",
                            "host": "localhost",
                            "pixel_size_um": 5.86,
                            "sensor_width_px": 4656,
                            "sensor_height_px": 3520,
                        },
                        "rotator": {"name": "SimRotator", "backend": "indi"},
                    }
                ],
            }
        ],
    }


# ---------------------------------------------------------------------------
# File / FITS fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_fits_file(tmp_path):
    """Writes a minimal, valid uncompressed FITS file and returns its Path."""
    np = pytest.importorskip("numpy")
    fits = pytest.importorskip("astropy.io.fits")
    data = np.zeros((100, 100), dtype=np.float32)
    hdr = fits.Header()
    hdr["OBJECT"] = "M42"
    hdr["EXPTIME"] = 300.0
    hdr["FILTER"] = "Ha"
    hdr["GAIN"] = 100
    hdr["OFFSET"] = 0
    hdr["XBINNING"] = 1
    hdr["YBINNING"] = 1
    hdr["CCD-TEMP"] = -10.0
    hdr["DATE-OBS"] = "2026-09-16T22:00:00.000"
    hdr["TELESCOP"] = "TestScope 200"
    hdr["FOCALLEN"] = 1000.0
    hdr["XPIXSZ"] = 5.86
    hdr["YPIXSZ"] = 5.86
    hdr["IMAGETYP"] = "Light Frame"
    hdr["INSTRUME"] = "SimCamera"
    p = tmp_path / "light_ha_001.fits"
    fits.PrimaryHDU(data, header=hdr).writeto(p)
    return p


@pytest.fixture
def sample_fits_repo(tmp_path, sample_fits_file):
    """Creates a small FITS repository tree with 3 UNIQUE light frames."""
    np = pytest.importorskip("numpy")
    fits = pytest.importorskip("astropy.io.fits")
    repo = tmp_path / "repo"
    session = repo / "M42" / "2026-09-16" / "Ha"
    session.mkdir(parents=True)
    # Create 3 files with different pixel data so their SHA-256 hashes differ
    for i in range(3):
        data = np.full((100, 100), i * 1000, dtype=np.float32)
        hdr = fits.Header()
        hdr["OBJECT"] = "M42"
        hdr["FILTER"] = "Ha"
        hdr["IMAGETYP"] = "Light Frame"
        hdr["EXPTIME"] = 300.0
        hdr["DATE-OBS"] = "2026-09-16T22:00:00"
        fits.PrimaryHDU(data, header=hdr).writeto(session / f"light_ha_{i + 1:03d}.fits")
    return repo


# ---------------------------------------------------------------------------
# Misc fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def event_bus():
    """Lightweight mock of the in-process publish/subscribe event bus."""
    bus = MagicMock(name="EventBus")
    bus.publish = MagicMock()
    bus.subscribe = MagicMock()
    bus.unsubscribe = MagicMock()
    return bus


@pytest.fixture(scope="session", autouse=True)
def _astropy_iers_offline():
    """Never let astropy refuse (or try to download) Earth-orientation data in tests.

    With the bundled IERS table older than 30 days astropy raises on any coordinate transform, which made the
    sky/visibility tests depend on today's date and network access."""
    try:
        from astropy.utils.iers import conf as iers_conf
    except ImportError:
        yield
        return
    old = (iers_conf.auto_max_age, iers_conf.auto_download)
    iers_conf.auto_max_age = None
    iers_conf.auto_download = False
    try:
        yield
    finally:
        iers_conf.auto_max_age, iers_conf.auto_download = old


@pytest.fixture(autouse=True)
def _enable_deferred_features(monkeypatch):
    """Features held back from the release (galileo.features) stay under test."""
    monkeypatch.setenv("GALILEO_ENABLE_DEFERRED", "all")


@pytest.fixture(autouse=True)
def _no_flat_panel_waits(monkeypatch):
    """The Flats Assistant waits for a panel's cover and light to settle; tests have no panel to wait for."""
    monkeypatch.setattr("galileo.calibration._PANEL_COVER_SETTLE_S", 0.0)
    monkeypatch.setattr("galileo.calibration._PANEL_SETTLE_S", 0.0)


@pytest.fixture(autouse=True)
def _no_modal_quit_dialog(monkeypatch):
    """Closing a test's main window must not open the modal Support Us dialog (it would block the run)."""
    from galileo.ui.app_window._core import AppWindowCoreMixin

    monkeypatch.setattr(AppWindowCoreMixin, "_exec_about_box", lambda self, title, *, farewell: None)


@pytest.fixture(autouse=True)
def _fresh_notices():
    """Notices are open and de-duplicated per process; start every test with the gate open and no memory."""
    from galileo import notices

    notices.set_notices_enabled(True)
    notices._recent.clear()
    yield
    notices.set_notices_enabled(True)


@pytest.fixture(autouse=True)
def _local_save_folder_in_tmp(monkeypatch, tmp_path_factory):
    """Captures save locally by default (IMG-250); keep them out of the user's real data folder."""
    folder = tmp_path_factory.mktemp("captures")
    monkeypatch.setattr("galileo.imaging_settings.default_local_save_folder", lambda: folder)


@pytest.fixture(autouse=True)
def _no_focus_settle(monkeypatch):
    """Autofocus pauses after each focuser move (FOC-070); simulated focusers have nothing to settle."""
    monkeypatch.setattr("galileo.autofocus.DEFAULT_SETTLE_S", 0.0)


@pytest.fixture(autouse=True)
def _device_calls_inline(monkeypatch):
    """Run the screens' device calls on the calling thread, so a click's effect is visible at once.

    The tests of the worker-thread path itself (``test_nfr.py``) delete the variable."""
    monkeypatch.setenv("GALILEO_INLINE_DEVICE_CALLS", "1")


@pytest.fixture(autouse=True)
def _cpu_work_in_threads(monkeypatch):
    """Run ``galileo.core.compute.run_cpu`` work in a thread, not the worker pool.

    Many tests monkeypatch the functions that production code sends to the pool (e.g.
    ``autofocus.measure_stars``). A worker process would never see the patch, and a
    lambda can't be pickled anyway. The tests in ``test_nfr.py`` that exercise the real
    pool set ``GALILEO_CPU_WORKERS`` themselves."""
    from galileo.core.compute import WORKERS_ENV

    monkeypatch.setenv(WORKERS_ENV, "0")


@pytest.fixture(scope="session", autouse=True)
def _offline_iers():
    """Keep astropy and ``galileo.planning.visibility`` off the network for the whole run.

    Without this the first visibility calculation downloads IERS-A data; on a CI runner
    with a slow or blocked route to the IERS server that stalled a test until the job's
    timeout. Astropy's bundled IERS-B table is accurate enough for the tests, and
    ``_iers_failed`` stops Galileo's own downloader from retrying."""
    from astropy.utils import iers

    import galileo.planning.visibility as visibility

    iers.conf.auto_download = False
    iers.conf.iers_degraded_accuracy = "ignore"
    visibility._iers_failed = True
    yield


@pytest.fixture(autouse=True)
def _reset_current_object_store():
    """Reset ``galileo.current_object``'s process-wide singleton between tests.

    It's keyed by ``pier_key()`` (a Pier's DB id, or its name when it has
    none), and nothing else clears it — a leftover "current object" from an
    earlier test can collide with a same-keyed Pier in a later one and bleed
    its state in (e.g. a wildly wrong solved offset in test_solve_page.py).
    """
    import galileo.current_object as current_object_mod

    current_object_mod._default_store = None
    yield
    current_object_mod._default_store = None


# ---------------------------------------------------------------------------
# Sky atlas catalog bootstrap (session-scoped, autouse)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def _bootstrap_sky_atlas_catalog(tmp_path_factory):
    """Pre-populate an isolated sky atlas catalog cache with 10 K synthetic
    objects so offline tests (TC-SKY-010) pass without network access.

    Uses a session-scoped tmp directory (not the real per-user cache dir) so
    test runs are deterministic and never leak generated data onto the
    machine running them, and never see a stale catalog from a prior run.
    """
    import galileo.planning.sky_atlas as sky_atlas_mod
    from galileo.planning.sky_atlas import ObjectType

    cache_dir = tmp_path_factory.mktemp("sky_atlas_cache")
    catalog_path = cache_dir / sky_atlas_mod._CATALOG_FILENAME

    # Include a few real Messier/NGC designations so catalog search tests pass
    key_objects = [
        {"n": "M42", "d": ["M42", "NGC 1976", "Orion Nebula"],
         "r": 83.8221, "c": -5.3911, "t": "Nebula", "m": 4.0, "s": 85.0},
        {"n": "M31", "d": ["M31", "NGC 224", "Andromeda Galaxy"],
         "r": 10.6847, "c": 41.2692, "t": "Galaxy", "m": 3.4, "s": 189.0},
        {"n": "M45", "d": ["M45", "Pleiades"],
         "r": 56.8750, "c": 24.1167, "t": "OpenCluster", "m": 1.6, "s": 110.0},
    ]
    objects = key_objects[:]
    types = [t.value for t in ObjectType]
    for i in range(10_500):
        objects.append({
            "n": f"NGC {i + 1}",
            "d": [f"NGC {i + 1}"],
            "r": (i * 360.0 / 10_500) % 360.0,
            "c": -90.0 + (i % 180),
            "t": types[i % len(types)],
            "m": 6.0 + (i % 8),
            "s": 1.0 + (i % 20),
        })
    catalog_path.write_text(json.dumps(objects), encoding="utf-8")

    # Point every SkyAtlas() instance at this catalog for the whole session.
    sky_atlas_mod._catalog_cache_path = lambda: catalog_path


@pytest.fixture(autouse=True)
def _isolate_config_dir(tmp_path_factory, monkeypatch):
    """Point the per-user config (and data) folder, and the installed-plugins folder, at throwaway ones for every test.

    Configuration lives in the shared database, but the one-time legacy import looks for old
    ``*.json`` / ``library.ini`` files in the config folder (and renames them), so a test must
    never see -- or consume -- the developer's real ones. Likewise the developer's installed plugins must not be
    loaded: they change what screens show and leave their packages importable for every later test. Tests that
    need their own folder re-patch ``get_config_dir`` / ``get_plugins_dir`` themselves."""
    import galileo.library.config as library_config_mod
    import galileo.platform as platform_mod

    config_dir = tmp_path_factory.mktemp("config")      # not under tmp_path: tests list that folder
    monkeypatch.setattr(platform_mod, "get_config_dir", lambda: config_dir)
    monkeypatch.setattr(library_config_mod, "get_config_dir", lambda: config_dir)
    # The data folder too: tests that run sessions would otherwise write into the developer's real History.
    data_dir = tmp_path_factory.mktemp("data")
    monkeypatch.setattr(platform_mod, "get_data_dir", lambda: data_dir)
    import galileo.history as history_mod

    monkeypatch.setattr(history_mod, "_shared", None)

    plugins_dir = config_dir / "plugins"
    plugins_dir.mkdir()
    monkeypatch.setattr(platform_mod, "get_plugins_dir", lambda: plugins_dir)


@pytest.fixture(autouse=True)
def _forget_database_between_tests():
    """Leave the ORM pointing at no database after every test.

    A test that initialised its own throwaway database used to leave ``db`` pointing at it, so a
    later test that never initialised one would silently read (and write) the earlier test's
    saved settings. With none set, settings reads return defaults and writes are dropped."""
    yield
    from galileo.library.models.base import db
    try:
        if not db.is_closed():
            db.close()
        db.init(None)
    except Exception:  # noqa: S110 -- best effort
        pass


@pytest.fixture
def config_folder():
    """The throwaway per-user config folder the autouse isolation fixture set up (for legacy files)."""
    import galileo.platform as platform_mod
    return platform_mod.get_config_dir()


@pytest.fixture
def settings_db(tmp_path):
    """A throwaway, fully migrated database for tests of the settings store (``app_settings``).

    Without one, settings reads return defaults and writes are dropped (no database set)."""
    from galileo.library.database import db, init_db

    init_db(tmp_path / "settings.db")
    yield db
    if not db.is_closed():
        db.close()
    db.init(None)


@pytest.fixture(scope="session", autouse=True)
def _isolate_star_atlas_catalogs(tmp_path_factory):
    """Keep the Planning page's star/constellation-boundary loading off the
    network and out of the real per-user cache: every ``AppWindow`` builds that
    page and starts a background load, so without this each test window would
    fetch from VizieR. Loads fall back to the built-in offline star list and no
    boundaries or outlines."""
    import galileo.planning.star_atlas as star_atlas_mod

    cache_dir = tmp_path_factory.mktemp("star_atlas_cache")
    star_atlas_mod._cache_path = lambda: cache_dir / star_atlas_mod._CATALOG_FILENAME
    star_atlas_mod._boundary_cache_path = lambda: cache_dir / star_atlas_mod._BOUNDARY_FILENAME
    star_atlas_mod._fetch_bsc = lambda: None
    star_atlas_mod._lines_cache_path = lambda: cache_dir / star_atlas_mod._LINES_FILENAME
    star_atlas_mod._fetch_boundaries = lambda: None
    star_atlas_mod._fetch_constellation_lines = lambda: None
    import galileo.planning.sky_survey as sky_survey_mod
    sky_survey_mod._cache_root = lambda: cache_dir / "sky_survey"
    sky_survey_mod._unpatched_fetch_tile = sky_survey_mod._fetch_tile
    sky_survey_mod._fetch_tile = lambda order, npix: None


@pytest.fixture(autouse=True)
def _no_installed_siril(request, monkeypatch):
    """Tests never start a Siril that happens to be installed; ``integration`` tests find the real one."""
    if request.node.get_closest_marker("integration"):
        return
    from galileo.processing.siril import engine

    real = engine.find_siril_cli
    monkeypatch.setattr(engine, "find_siril_cli", lambda configured="": real(configured) if configured else None)
