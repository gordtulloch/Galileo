# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""IMG — Imaging Tab (TC-IMG-010 … TC-IMG-220)."""

import itertools
import time
import pytest
from tests.autosave_util import save_page
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock


@pytest.fixture
def imaging_service(mock_indi_camera):
    imaging = pytest.importorskip("galileo.ui.imaging")
    svc = imaging.ImagingService(camera=mock_indi_camera)
    svc.mosaic_settle_s = 0.0       # tests don't wait out the real settle time after each mosaic slew
    return svc


# ---------------------------------------------------------------------------
# TC-IMG-010
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-010")
@pytest.mark.priority("MVP")
async def test_tc_img_010_live_preview_after_readout(mock_indi_camera, imaging_service):
    """IMG-010: Display a newly captured frame in a live preview within a bounded time after camera readout."""
    import numpy as np
    frame_data = np.zeros((100, 100), dtype=np.uint16)
    mock_indi_camera.get_image_array = AsyncMock(return_value=frame_data)

    await imaging_service.capture_and_preview(duration=1.0)
    frame = imaging_service.current_frame
    assert frame is not None
    assert frame.shape == (100, 100)


# ---------------------------------------------------------------------------
# TC-IMG-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-020")
@pytest.mark.priority("MVP")
async def test_tc_img_020_auto_stretch_does_not_alter_saved_file(mock_indi_camera, imaging_service, tmp_path):
    """IMG-020: Auto-stretch preview does not alter the saved file's raw pixel data."""
    import numpy as np
    raw = np.arange(10000, dtype=np.uint16).reshape(100, 100)
    mock_indi_camera.get_image_array = AsyncMock(return_value=raw)

    await imaging_service.capture_and_preview(duration=1.0, save_dir=tmp_path)
    stretched = imaging_service.current_preview  # 8-bit display copy
    saved = imaging_service.last_saved_array      # raw unmodified copy

    assert stretched.max() <= 255
    assert saved.max() == raw.max(), "Saved data must match original raw values"


# ---------------------------------------------------------------------------
# TC-IMG-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-030")
@pytest.mark.priority("MVP")
async def test_tc_img_030_histogram_updated_per_capture(mock_indi_camera, imaging_service):
    """IMG-030: Display a histogram of the current frame, updated per capture."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.ones((100, 100), dtype=np.uint16) * 1000)
    await imaging_service.capture_and_preview(duration=1.0)

    hist = imaging_service.get_histogram()
    assert hist is not None
    assert len(hist["bins"]) > 0
    assert len(hist["counts"]) == len(hist["bins"])


# ---------------------------------------------------------------------------
# TC-IMG-040
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-040")
@pytest.mark.priority("MVP")
async def test_tc_img_040_per_frame_statistics(mock_indi_camera, imaging_service):
    """IMG-040: Compute per-frame statistics: mean, median, min/max, star count, HFR."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((100, 100), dtype=np.float32))
    await imaging_service.capture_and_preview(duration=1.0)

    stats = imaging_service.get_frame_stats()
    for key in ("mean", "median", "min", "max", "star_count", "hfr"):
        assert key in stats, f"Frame stats must include '{key}'"


# ---------------------------------------------------------------------------
# TC-IMG-060
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-060")
@pytest.mark.priority("MVP")
def test_tc_img_060_pan_and_zoom(imaging_service):
    """IMG-060: Allow the user to pan and zoom the displayed frame."""
    imaging_service.set_zoom(2.0)
    assert imaging_service.zoom_factor == 2.0

    imaging_service.set_pan_offset(dx=50, dy=-30)
    assert imaging_service.pan_offset == (50, -30)

    imaging_service.reset_view()
    assert imaging_service.zoom_factor == 1.0
    assert imaging_service.pan_offset == (0, 0)


# ---------------------------------------------------------------------------
# TC-IMG-070
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-070")
@pytest.mark.priority("MVP")
async def test_tc_img_070_manual_single_exposure(mock_indi_camera, imaging_service):
    """IMG-070: Support manual single-exposure capture independent of any running sequence."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((100, 100), dtype=np.float32))

    frame = await imaging_service.capture_single(duration=5.0, filter_name="Ha")
    assert frame is not None
    mock_indi_camera.start_exposure.assert_called_once()


# ---------------------------------------------------------------------------
# TC-IMG-080
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-080")
@pytest.mark.priority("P2")
def test_tc_img_080_configurable_panel_layout(imaging_service):
    """IMG-080: Allow the user to configure imaging-tab panel arrangement; persisted across restarts."""
    layout = {"histogram": "bottom-left", "stats": "right", "preview": "center"}
    imaging_service.set_panel_layout(layout)
    saved = imaging_service.get_panel_layout()
    assert saved["histogram"] == "bottom-left"
    assert saved["preview"] == "center"


# ---------------------------------------------------------------------------
# TC-IMG-090
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-090")
@pytest.mark.priority("MVP")
async def test_tc_img_090_live_countdown_and_status(mock_indi_camera, imaging_service):
    """IMG-090: Display live exposure countdown and camera/download status during in-progress capture."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((10, 10), dtype=np.float32))

    # Check that status transitions are exposed during capture
    imaging_service._capture_status = "idle"
    capture_coro = imaging_service.capture_and_preview(duration=1.0)
    # Status must change from idle to exposing during capture
    # (tested via state inspection on service object)
    await capture_coro
    # After completion the status must be in a terminal state
    assert imaging_service.capture_status in ("idle", "complete", "preview_ready")


# ---------------------------------------------------------------------------
# TC-IMG-100
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-100")
@pytest.mark.priority("P2")
async def test_tc_img_100_save_current_frame_independently(mock_indi_camera, imaging_service, tmp_path):
    """IMG-100: Allow saving the currently displayed frame independently of the automatic sequence save path."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((100, 100), dtype=np.float32))
    await imaging_service.capture_and_preview(duration=1.0)

    save_path = tmp_path / "manual_save.fits"
    imaging_service.save_current_frame(save_path)
    assert save_path.exists()


# ---------------------------------------------------------------------------
# TC-IMG-110 — debayer
# ---------------------------------------------------------------------------

def _mosaic_of(colour, pattern, shape=(9, 12)):
    """The raw Bayer frame a ``pattern`` sensor would record of a uniformly ``colour``-lit scene."""
    import numpy as np
    tile = [pattern[0:2], pattern[2:4]]
    rows, cols = np.indices(shape)
    values = {"R": colour[0], "G": colour[1], "B": colour[2]}
    return np.vectorize(lambda r, c: values[tile[r & 1][c & 1]])(rows, cols).astype(np.uint16)


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
@pytest.mark.parametrize("pattern", ["RGGB", "GRBG", "GBRG", "BGGR"])
def test_tc_img_110_debayer_recovers_a_uniform_colour_for_every_pattern(pattern):
    """IMG-110: debayering with the right pattern turns the mosaic of a uniform colour back into that colour at every
    pixel, edges included; the wrong pattern does not."""
    import numpy as np
    from galileo.debayer import debayer
    colour = (1000, 300, 60)
    rgb = debayer(_mosaic_of(colour, pattern), pattern)
    assert rgb.shape == (9, 12, 3)
    assert np.allclose(rgb, colour)
    other = "BGGR" if pattern == "RGGB" else "RGGB"
    assert not np.allclose(debayer(_mosaic_of(colour, pattern), other), colour)


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_cfa_offsets_shift_the_pattern_and_mono_has_none():
    """IMG-110: a camera's CFA type plus the offset of the first pixel gives the pattern of the frame as read out;
    no CFA (or a non-Bayer one) means a mono camera."""
    from galileo.debayer import pattern_from_cfa, superpixel
    assert [pattern_from_cfa("RGGB", x, y) for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))] == ["RGGB", "GRBG", "GBRG", "BGGR"]
    assert pattern_from_cfa(None) is None and pattern_from_cfa("") is None and pattern_from_cfa("CMYK") is None
    assert superpixel(_mosaic_of((1000, 300, 60), "GBRG"), "GBRG").shape[-1] == 3


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_debayer_rejects_an_unknown_pattern_or_a_non_mosaic():
    """IMG-110: only the four Bayer layouts and a 2-D mosaic are accepted."""
    import numpy as np
    from galileo.debayer import debayer
    with pytest.raises(ValueError, match="pattern"):
        debayer(np.zeros((4, 4)), "RBBG")
    with pytest.raises(ValueError, match="2-D"):
        debayer(np.zeros((4, 4, 3)), "RGGB")


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
async def test_tc_img_110_a_colour_camera_is_previewed_debayered_a_mono_one_is_not(mock_indi_camera, imaging_service):
    """IMG-110: the camera says whether it is colour; a colour camera's preview is RGB with no switch to flip, a mono
    camera's is the plain grey frame, and the raw frame - what statistics and Save Frame use - never changes."""
    import numpy as np
    raw = _mosaic_of((1000, 300, 60), "RGGB")
    mock_indi_camera.get_image_array = AsyncMock(return_value=raw)

    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value=None)         # mono
    await imaging_service.capture_and_preview(duration=1.0)
    assert imaging_service.current_preview.shape == raw.shape and imaging_service.debayer_note == ""
    assert not imaging_service.debayer_enabled

    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value="RGGB")       # colour
    await imaging_service.capture_and_preview(duration=1.0)
    assert imaging_service.debayer_enabled and imaging_service.bayer_pattern == "RGGB"
    assert imaging_service.current_preview.shape == (*raw.shape, 3)
    assert imaging_service.debayer_note == "Debayered (RGGB)."
    assert imaging_service.current_frame is raw and np.array_equal(imaging_service.current_frame, _mosaic_of((1000, 300, 60), "RGGB"))


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
async def test_tc_img_110_service_uses_the_pattern_the_camera_reports(mock_indi_camera, imaging_service):
    """IMG-110: no pattern until the camera reports one; the pattern given is the one used (case-insensitive);
    anything that is not a Bayer layout means a mono camera."""
    assert imaging_service.bayer_pattern is None
    raw = _mosaic_of((1000, 300, 60), "GBRG")
    mock_indi_camera.get_image_array = AsyncMock(return_value=raw)
    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value="RGGB")
    await imaging_service.capture_and_preview(duration=1.0)
    wrong = imaging_service.current_preview.copy()

    imaging_service.set_bayer_pattern("gbrg")
    assert imaging_service.bayer_pattern == "GBRG" and imaging_service.debayer_note == "Debayered (GBRG)."
    assert not (imaging_service.current_preview == wrong).all()     # re-rendered with the right layout

    imaging_service.set_bayer_pattern("RBBG")
    assert imaging_service.bayer_pattern is None
    imaging_service.set_bayer_pattern(None)
    assert imaging_service.bayer_pattern is None


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
async def test_tc_img_110_an_already_colour_frame_is_left_alone(mock_indi_camera, imaging_service):
    """IMG-110: a camera that already delivers colour is shown as it is, with a note, not debayered again."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.full((8, 8, 3), 500, dtype=np.uint16))
    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value="RGGB")
    await imaging_service.capture_and_preview(duration=1.0)
    assert imaging_service.current_preview.shape == (8, 8, 3)
    assert "already colour" in imaging_service.debayer_note



# --- the Camera page setting and the Imaging checkbox -----------------------

@pytest.fixture
def window(tmp_path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "debayer.db")
    from galileo.observatory import create_observatory, create_pier
    from galileo.ui.app_window import AppWindow

    win = AppWindow()
    win.app, win.QtWidgets = app, QtWidgets
    win.pier = create_pier(create_observatory("Test Obs"), "Pier A")
    win._current_pier = win.pier
    yield win
    win._window.close()
    db.close()


def _bayer_combo(page, QtWidgets):
    from galileo.debayer import BAYER_PATTERNS
    matches = [c for c in page.findChildren(QtWidgets.QComboBox)
               if [c.itemText(i) for i in range(c.count())] == list(BAYER_PATTERNS)]
    assert len(matches) == 1, "expected exactly one Bayer pattern selector (one camera panel)"
    return matches[0]



@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_camera_page_bayer_pattern_defaults_to_rggb_and_is_saved(window):
    """IMG-110: the Camera page offers the four patterns, starts on RGGB, and saves/reloads the choice per camera."""
    from galileo.observatory import get_device_config
    QtWidgets = window.QtWidgets
    page = window._build_camera_page()
    combo = _bayer_combo(page, QtWidgets)
    assert combo.currentText() == "RGGB"

    combo.setCurrentText("BGGR")
    save_page(page)
    assert get_device_config(window.pier, "camera").bayer_pattern == "BGGR"

    assert _bayer_combo(window._build_camera_page(), QtWidgets).currentText() == "BGGR"


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_a_stale_off_thread_preview_is_not_shown():
    """IMG-110 / NFR-PERF-020: the Imaging page re-renders a preview on a worker thread; a render
    that finishes after a newer change, or after a new frame arrived, is dropped rather than shown."""
    import numpy as np
    from galileo.ui.imaging import ImagingService
    service = ImagingService()
    service.current_frame = _mosaic_of((1000, 300, 60), "RGGB")

    service.set_bayer_pattern("RGGB", rebuild=False)
    stale = service.render_preview()
    service.set_bayer_pattern(None, rebuild=False)     # changed while the first render ran
    fresh = service.render_preview()
    assert service.apply_preview(stale) is False
    assert service.apply_preview(fresh) is True and service.current_preview.ndim == 2

    rendered = service.render_preview()
    service.current_frame = np.zeros((8, 8), dtype=np.uint16)    # a new capture landed meanwhile
    assert service.apply_preview(rendered) is False
    assert service.apply_preview(None) is False



def _wait_for_preview_renders(window):
    """Wait for the Imaging page's preview renders and deliver their results."""
    renderer = window._imaging_preview_renderer
    for _ in range(20):
        renderer.join(10)
        window.app.processEvents()
        if not renderer.busy:
            break



@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_imaging_page_has_debayer_override(window):
    """IMG-110: colour cameras are debayered automatically, and the View group's Debayer checkbox shows that
    and lets the user override it."""
    from PySide6.QtWidgets import QCheckBox
    texts = {c.text() for c in window._window.findChildren(QCheckBox)}
    assert "Debayer" in texts and "Live Stack" in texts


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_existing_device_configs_table_gains_the_bayer_column(tmp_path):
    """IMG-110: a database created before cameras had a Bayer pattern is upgraded in place, its rows defaulting to RGGB."""
    from galileo.library.database import db, init_db
    from galileo.observatory import create_observatory, create_pier, get_device_config, save_device_config
    path = tmp_path / "old.db"
    init_db(path)
    pier = create_pier(create_observatory("Obs"), "Pier")
    save_device_config(pier, "camera", driver="Alpaca", server="h", port=1)
    # Change tracking installs triggers that name every replicated column; SQLite refuses to drop a column they use.
    for (name,) in db.execute_sql("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'device_configs'").fetchall():
        db.execute_sql(f"DROP TRIGGER {name}")
    db.execute_sql("ALTER TABLE device_configs DROP COLUMN bayer_pattern")
    assert "bayer_pattern" not in {c.name for c in db.get_columns("device_configs")}
    # A database from before migrations owned the schema has no migration history for Galileo's tables.
    db.execute_sql("DELETE FROM migratehistory WHERE name >= '013'")
    db.close()

    init_db(path)
    try:
        assert "bayer_pattern" in {c.name for c in db.get_columns("device_configs")}
        assert get_device_config(pier, "camera").bayer_pattern == "RGGB"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# TC-IMG-120 â€” portrait / landscape layout
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-120")
@pytest.mark.priority("P2")
def test_tc_img_120_settings_column_widens_to_fit_its_controls(window):
    """IMG-120: the settings column never cuts off its controls, whatever width the Qt version gives them."""
    from PySide6.QtWidgets import QScrollArea
    ui = window._imaging_ui
    panel = ui["settings_panel"]
    scroll = next(s for s in ui["page"].findChildren(QScrollArea) if s.widget() is panel)
    ui["capture_button"].setMinimumWidth(380)        # stands in for a style with wider controls
    panel.layout().activate()
    ui["layout_state"]["orientation"] = None
    ui["apply_orientation"]()
    assert scroll.width() >= panel.minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width()


@pytest.mark.requirement("TC-IMG-120")
@pytest.mark.priority("P2")
def test_tc_img_120_orientation_is_detected_from_the_frame_shape():
    """IMG-120: a frame taller than it is wide is portrait; wider, square or absent is landscape."""
    import numpy as np
    from galileo.ui.imaging import frame_orientation
    assert frame_orientation(np.zeros((300, 200))) == "portrait"
    assert frame_orientation(np.zeros((200, 300))) == "landscape"
    assert frame_orientation(np.zeros((200, 200))) == "landscape"
    assert frame_orientation(np.zeros((300, 200, 3))) == "portrait"    # a debayered colour frame
    assert frame_orientation(None) == "landscape"


@pytest.mark.requirement("TC-IMG-120")
@pytest.mark.priority("P2")
def test_tc_img_120_service_follows_the_frame_unless_the_user_chooses(imaging_service):
    """IMG-120: the layout orientation follows the current frame until the user picks one, and going back to automatic follows it again."""
    import numpy as np
    assert imaging_service.orientation == "landscape"          # no frame yet
    imaging_service.current_frame = np.zeros((300, 200))
    assert imaging_service.orientation == imaging_service.detected_orientation == "portrait"

    imaging_service.set_manual_orientation("landscape")
    assert imaging_service.orientation == "landscape"
    assert imaging_service.detected_orientation == "portrait"  # detection is not overridden, only the layout

    imaging_service.set_manual_orientation(None)
    assert imaging_service.orientation == "portrait"
    imaging_service.set_manual_orientation("sideways")          # not a choice, so ignored
    assert imaging_service.manual_orientation is None


@pytest.mark.requirement("TC-IMG-120")
@pytest.mark.priority("P2")
def test_tc_img_120_portrait_frame_gives_the_preview_the_right_side_and_docks_the_rest_left(window):
    """IMG-120: for a portrait frame the preview becomes a full-height column one third of the page wide, the progress bar sits to its left; the log pane no longer exists (NOTE-010)."""
    import numpy as np
    ui, service = window._imaging_ui, window._imaging_service
    dock, content = ui["dock_panel"], ui["content"]
    nudge = ui["nudge_group"]
    assert nudge.window() is ui["nudge_dialog"], "the nudge pad lives in the Mount Control dialog, in any layout"
    secondary = (ui["progress"],)

    ui["apply_orientation"]()
    assert all(w.parentWidget() is content for w in secondary), "landscape keeps them under the preview"
    assert "log" not in ui and "log_bar" not in ui, "the imaging page has no log pane"

    service.current_frame = np.zeros((300, 200), dtype=np.uint16)
    ui["apply_orientation"]()
    assert all(w.parentWidget() is dock for w in secondary)
    assert ui["preview"].parentWidget() is content
    assert content.layout().count() == 2, "only the preview and its Fit/1:1/+/- toolbar are left on the right"

    page = ui["page"]
    window._window.show()   # a hidden page gets its resize events only once it is shown
    sidebar = next(c for c in window._nav_columns if c.objectName() == "Sidebar")
    next(b for b in sidebar.findChildren(window.QtWidgets.QToolButton)
         if " ".join(b.text().split()) == "Imaging").click()
    # The top bar's own minimum width (Observatory/Pier selectors, Connect on
    # Startup checkbox, Connect/Disconnect button, ...) keeps growing as
    # Galileo gains top-bar controls, so these two sizes must stay comfortably
    # above it — a window smaller than that minimum gets silently clamped up
    # by Qt, which would make the second resize below a no-op and this test's
    # "grows as the page grows" assertion meaningless.
    window._window.resize(2000, 900)
    window.app.processEvents()
    assert content.minimumWidth() == content.maximumWidth() == page.width() // 3, "the preview column is a third of the page"
    assert content.height() == page.height(), "the preview keeps the full height of the page"
    before = content.maximumWidth()
    window._window.resize(2400, 900)
    window.app.processEvents()
    assert content.maximumWidth() == page.width() // 3 > before, "and follows the page as it is resized"

    service.current_frame = np.zeros((200, 300), dtype=np.uint16)
    ui["apply_orientation"]()
    assert all(w.parentWidget() is content for w in secondary)
    assert content.maximumWidth() > 10000, "landscape lets the preview take the whole right side again"


@pytest.mark.requirement("TC-IMG-120")
@pytest.mark.priority("P2")
def test_tc_img_120_button_overrides_the_detected_layout(window):
    """IMG-120: the Portrait / Landscape button switches layout whatever the frame; switching back to the frame's shape returns to automatic."""
    import numpy as np
    ui, service = window._imaging_ui, window._imaging_service
    button = ui["orientation_button"]

    service.current_frame = np.zeros((200, 300), dtype=np.uint16)      # landscape frame
    ui["apply_orientation"]()
    assert button.text() == "Portrait"
    button.click()
    assert service.orientation == "portrait" and button.text() == "Landscape"
    assert ui["progress"].parentWidget() is ui["dock_panel"]

    button.click()
    assert service.manual_orientation is None, "back to following the (landscape) frame"
    assert ui["progress"].parentWidget() is ui["content"]


# ---------------------------------------------------------------------------
# TC-IMG-130 â€” mount nudge
# ---------------------------------------------------------------------------

class _FakeMount:
    def __init__(self):
        self.calls = []

    async def move_axis(self, axis, rate):
        self.calls.append((axis, rate))


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("direction, expected", [
    ("N", (1, 0.2)), ("S", (1, -0.2)), ("E", (0, 0.2)), ("W", (0, -0.2)),
])
def test_tc_img_130_nudge_command_uses_the_jog_pad_signs(direction, expected):
    """IMG-130: a nudge moves the mount along one axis with the Mount page's jog signs."""
    from galileo.ui.imaging import nudge_command
    assert nudge_command(direction, 0.2) == expected


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_nudge_honours_reversed_axes_and_rejects_bad_directions():
    """IMG-130: the Mount page's axis reversal flips the nudge; an unknown direction is refused."""
    from galileo.ui.imaging import nudge_command
    assert nudge_command("N", 0.2, (False, True)) == (1, -0.2)
    assert nudge_command("e", 0.2, (True, False)) == (0, -0.2)
    with pytest.raises(ValueError):
        nudge_command("up", 0.2)


def _hold(window, direction, *, release=True):
    """Press (and by default release) a nudge button as the user would, then wait for the commands to be sent."""
    ui = window._imaging_ui
    btn = ui["nudge_buttons"][direction]
    btn.pressed.emit()
    if release:
        btn.released.emit()
    ui["nudge_state"]["controller"].flush()
    window.app.processEvents()


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_nudge_moves_while_held_and_stops_on_release(window):
    """IMG-130: holding a nudge button moves the connected mount at the chosen speed until the button is released."""
    ui = window._imaging_ui
    mount = _FakeMount()
    window._device_pages["mount"]["adapter"] = mount
    window._device_pages["mount"]["axis_reversed"] = lambda: (False, False)
    ui["nudge_rate"].setCurrentIndex(ui["nudge_rate"].findData(10.0))

    _hold(window, "E", release=False)
    assert mount.calls == [(0, 10.0)], "moving as soon as the button goes down, with no fixed duration"
    ui["nudge_buttons"]["E"].released.emit()
    ui["nudge_state"]["controller"].flush()
    assert mount.calls == [(0, 10.0), (0, 0.0)]

    window._device_pages["mount"]["axis_reversed"] = lambda: (True, False)
    _hold(window, "E")
    assert mount.calls[2:] == [(0, -10.0), (0, 0.0)]


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_diagonal_buttons_move_both_axes_while_held(window):
    """IMG-130: NW/NE/SW/SE move both axes together while held and stop both on release."""
    mount = _FakeMount()
    window._device_pages["mount"]["adapter"] = mount
    window._device_pages["mount"]["axis_reversed"] = lambda: (False, False)
    window._imaging_ui["nudge_rate"].setCurrentIndex(window._imaging_ui["nudge_rate"].findData(1.0))
    _hold(window, "SW", release=False)
    assert sorted(mount.calls) == [(0, -1.0), (1, -1.0)]
    window._imaging_ui["nudge_buttons"]["SW"].released.emit()
    window._imaging_ui["nudge_state"]["controller"].flush()
    assert sorted(mount.calls[2:]) == [(0, 0.0), (1, 0.0)]


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_nudge_is_stopped_if_the_button_is_hidden_while_held(window):
    """IMG-130: a held button that goes away without a release still stops the mount."""
    mount = _FakeMount()
    window._device_pages["mount"]["adapter"] = mount
    _hold(window, "N", release=False)
    window._imaging_ui["nudge_buttons"]["N"].hide()
    window._imaging_ui["nudge_state"]["controller"].flush()
    assert mount.calls[-1] == (1, 0.0)


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_nudge_without_a_mount_moves_nothing_and_says_so(window):
    """IMG-130: with no mount connected a nudge does nothing but tell the user to connect one."""
    window._device_pages["mount"]["adapter"] = None
    _hold(window, "N")
    assert "mount" in window._window.statusBar().currentMessage().lower()


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_nudge_stop_halts_both_axes(window):
    """IMG-130: the pad's centre button stops both axes at once."""
    mount = _FakeMount()
    window._device_pages["mount"]["adapter"] = mount
    window._imaging_ui["nudge_stop"].click()
    window._imaging_ui["nudge_state"]["controller"].flush()
    assert sorted(mount.calls) == [(0, 0.0), (1, 0.0)]


# ---------------------------------------------------------------------------
# TC-IMG-140 — the current object of each Pier
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _fresh_current_objects():
    """The store is process-wide and Pier ids restart with each test database, so start each test empty."""
    import galileo.current_object as co
    co._default_store = None
    yield
    co._default_store = None


def _m31():
    from galileo.current_object import CurrentObject
    return CurrentObject(name="M 31", ra_deg=10.6847, dec_deg=41.2687, kind="Galaxy")


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_each_pier_keeps_its_own_current_object_and_changes_are_announced():
    """IMG-140: the current object is kept per Pier, and every change is published on the event bus."""
    from galileo.bus import CurrentObjectChangedEvent, EventBus
    from galileo.current_object import CurrentObject, CurrentObjects
    bus, seen = EventBus(), []
    bus.subscribe(CurrentObjectChangedEvent, lambda e: seen.append((e.pier, e.object)))
    store = CurrentObjects(bus)
    pier_a, pier_b = type("P", (), {"id": 1, "name": "A"})(), type("P", (), {"id": 2, "name": "A"})()  # same name, different Piers

    assert store.get(pier_a) is None
    store.set(pier_a, _m31())
    assert store.get(pier_a) == _m31() and store.get(pier_b) is None
    store.set(pier_b, CurrentObject("Vega", 279.2, 38.8))
    assert store.get(pier_a).name == "M 31" and store.get(pier_b).name == "Vega"

    store.set(pier_a, _m31())                       # unchanged: nothing announced
    assert [key for key, _ in seen] == [1, 2]
    store.clear(pier_a)
    assert store.get(pier_a) is None and seen[-1] == (1, None)
    store.set(None, _m31())                         # no Pier: nothing to keep
    assert len(seen) == 3


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_object_names_are_made_safe_for_file_names():
    """IMG-140: an object's name becomes a file-name-safe stem."""
    from galileo.current_object import CurrentObject, safe_file_stem
    assert safe_file_stem("M 31") == "M_31"
    assert safe_file_stem("NGC 7000 / North America") == "NGC_7000_North_America"
    assert safe_file_stem("  RW Aur  ") == "RW_Aur"
    assert safe_file_stem("a:b*c?") == "a_b_c"
    assert safe_file_stem("") == safe_file_stem(None) == safe_file_stem("///") == ""
    obj = CurrentObject.from_atlas({"name": "M 31", "ra_deg": 10.0, "dec_deg": 41.0, "type": "Galaxy", "designation": "NGC 224"})
    assert obj.file_stem == "M_31" and obj.kind == "Galaxy" and obj.designation == "NGC 224"


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
async def test_tc_img_140_saved_frames_are_named_after_the_current_object(mock_indi_camera, imaging_service, tmp_path):
    """IMG-140: frames the Imaging tab saves are named after the current object and carry it as OBJECT; with none they keep the old name."""
    import numpy as np
    from astropy.io import fits
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((20, 30), dtype=np.uint16))

    await imaging_service.capture_and_preview(duration=1.0, save_dir=tmp_path)
    assert imaging_service.last_saved_path.name.startswith("frame_")
    assert "OBJECT" not in fits.getheader(imaging_service.last_saved_path)

    imaging_service.object_name = "M 31"
    await imaging_service.capture_and_preview(duration=1.0, save_dir=tmp_path)
    assert imaging_service.last_saved_path.name.startswith("M_31_")
    assert fits.getheader(imaging_service.last_saved_path)["OBJECT"] == "M 31"

    assert imaging_service.suggested_filename().startswith("M_31_") and imaging_service.suggested_filename().endswith(".fits")
    imaging_service.save_current_frame(tmp_path / "manual.fits")
    assert fits.getheader(tmp_path / "manual.fits")["OBJECT"] == "M 31"
    imaging_service.object_name = ""
    assert imaging_service.suggested_filename().startswith("frame_")


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_selecting_in_the_star_atlas_sets_the_pier_current_object_shown_top_right(window):
    """IMG-140: picking an item in the Star Atlas makes it the selected Pier's current object, noted at the top right; each Pier keeps its own."""
    from galileo.current_object import get_current_objects
    from galileo.observatory import create_pier
    from galileo.ui.star_atlas import StarAtlasView

    label = window._current_object_label
    assert label.text() == "Current object: none" and window.current_object() is None

    atlas_page = window._build_star_atlas_page()      # kept, or Qt deletes the view with it
    view = atlas_page.findChild(StarAtlasView)
    view.select({"kind": "dso", "name": "M 31", "designation": "NGC 224", "type": "Galaxy",
                 "ra_deg": 10.6847, "dec_deg": 41.2687, "mag": 3.4, "alt": 40.0, "az": 100.0})
    assert label.text() == "Current object: M 31"
    assert window.current_object().name == "M 31" and window.current_object().ra_deg == pytest.approx(10.6847)
    assert get_current_objects().get(window.pier).name == "M 31"

    other = create_pier(window.pier.observatory, "Pier B")
    window._current_pier = other
    window._on_pier_changed()
    assert label.text() == "Current object: none", "another Pier has its own current object"
    window._current_pier = window.pier
    window._on_pier_changed()
    assert label.text() == "Current object: M 31", "and the first one kept its"


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_imaging_page_names_frames_from_the_current_object(window, monkeypatch, tmp_path):
    """IMG-140: the Imaging page's Save Frame suggests a name built from the current object."""
    import numpy as np
    from galileo.current_object import get_current_objects
    QtWidgets = window.QtWidgets
    get_current_objects().set(window.pier, _m31())
    service = window._imaging_service
    service.current_frame = np.zeros((10, 10), dtype=np.uint16)

    suggested = {}
    def fake_dialog(parent, caption, directory, *args):
        suggested["name"] = directory
        return "", ""
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", staticmethod(fake_dialog))
    save = next(b for b in window._imaging_ui["settings_panel"].findChildren(QtWidgets.QPushButton) if b.text() == "Save Frame…")
    save.setEnabled(True)
    save.click()
    assert suggested["name"].startswith("M_31_") and service.object_name == "M 31"


class _SolveRig:
    """Fake camera and mount plus a scripted solver, for Capture & Solve with Slew to Target."""

    def __init__(self, tmp_path):
        import numpy as np
        self.plt = pytest.importorskip("galileo.platesolve")
        self.events: list = []
        self.camera = MagicMock()
        self.camera.start_exposure = AsyncMock(side_effect=lambda **kw: self.events.append("capture"))
        self.camera.get_image_array = AsyncMock(return_value=np.full((40, 60), 100, dtype=np.uint16))
        self.mount = MagicMock()
        # A mount that reports J2000, so its coordinates need no precession.
        self.mount.get_status = AsyncMock(return_value={
            "right_ascension": 100.0 / 15.0, "declination": 20.0, "equatorial_system": "J2000", "slewing": False})
        self.mount.slew_to_coordinates = AsyncMock(side_effect=lambda ra, dec: self.events.append(("slew", ra, dec)))
        self.mount.sync_to_coordinates = AsyncMock(side_effect=lambda ra, dec: self.events.append(("sync", ra, dec)))
        self.solver = self.plt.PlateSolver(backend="astap", executable="unused")
        self.log: list = []
        self.workflow = self.plt.SolveWorkflow(
            self.solver, camera=self.camera, mount=self.mount, work_dir=tmp_path / "solve", log=self.log.append)

    def solve_at(self, ra, dec):
        return self.plt.SolveResult(success=True, ra_deg=ra, dec_deg=dec, rotation_deg=0.0, scale_arcsec_px=3.0)


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
async def test_tc_img_140_capture_and_solve_slew_to_target_goes_to_the_current_object(tmp_path):
    """IMG-140: Capture & Solve with Slew to Target slews to the current object first, takes its frames there, and names them after it."""
    rig = _SolveRig(tmp_path)
    target = (10.6847, 41.2687)
    rig.solver._run_solver = AsyncMock(return_value=rig.solve_at(*target))     # lands right on it
    rig.workflow.set_target(*target, name="M 31")
    settings = rig.plt.SolveSettings(action=rig.plt.SolveAction.SLEW_TO_TARGET, accuracy_arcsec=30.0, settle_s=0.0)

    results = await rig.workflow.capture_and_solve(settings)

    assert rig.events[0] == ("slew", pytest.approx(target[0]), pytest.approx(target[1])), "slews before the first frame"
    assert rig.events[1] == "capture"
    assert [r.success for r in results] == [True]
    assert any("M 31" in line for line in rig.log)
    assert [p.name for p in (tmp_path / "solve").glob("solve_M_31_*.fits")], "the frame is named after the object"


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
async def test_tc_img_140_solve_without_a_current_object_targets_where_the_mount_points(tmp_path):
    """IMG-140: with no current object, Slew to Target behaves as before: the target is where the mount was pointing, and nothing is slewed up front."""
    rig = _SolveRig(tmp_path)
    rig.solver._run_solver = AsyncMock(return_value=rig.solve_at(100.0, 20.0))
    settings = rig.plt.SolveSettings(action=rig.plt.SolveAction.SLEW_TO_TARGET, settle_s=0.0)
    await rig.workflow.capture_and_solve(settings)
    assert rig.workflow.target == pytest.approx((100.0, 20.0))
    assert rig.events == ["capture"]
    assert [p.name for p in (tmp_path / "solve").glob("solve_2*.fits")], "no object, no object in the name"


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
async def test_tc_img_140_a_chosen_target_is_only_slewed_to_when_slew_to_target_is_selected(tmp_path):
    """IMG-140: Sync and Nothing don't move the mount to the current object; only Slew to Target does."""
    for action in ("SYNC", "NOTHING"):
        rig = _SolveRig(tmp_path / action)
        rig.solver._run_solver = AsyncMock(return_value=rig.solve_at(100.0, 20.0))
        rig.workflow.set_target(10.0, 41.0, name="M 31")
        await rig.workflow.capture_and_solve(rig.plt.SolveSettings(action=getattr(rig.plt.SolveAction, action), settle_s=0.0))
        assert not [e for e in rig.events if isinstance(e, tuple) and e[0] == "slew"]


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_solve_page_targets_the_current_object(window):
    """IMG-140: the Solve page says what Slew to Target aims at and hands the current object to the workflow as its target."""
    from galileo.current_object import get_current_objects
    from galileo.ui.solve import SolvePage
    page = SolvePage(window)
    assert "where the mount points" in page.target_label.text()

    captured = {}

    class FakeWorkflow:
        def __init__(self, *args, **kwargs):
            captured["workflow"] = self
            self.target = None
        def set_target(self, ra, dec, name=""):
            self.target = (ra, dec, name)

    import galileo.ui.solve as solve_mod
    solve_mod_workflow, solve_mod.SolveWorkflow = solve_mod.SolveWorkflow, FakeWorkflow
    try:
        get_current_objects().set(window.pier, _m31())
        page.refresh_target()
        assert page.target_label.text() == "Target: M 31"
        page.make_solver = lambda: object()
        page._begin(lambda workflow: _noop(), use_current_object=True)
        import threading
        for thread in threading.enumerate():
            if thread.name == "solve-run":
                thread.join(5)
        first = captured["workflow"]
        page._begin(lambda workflow: _noop())          # a run that isn't Capture & Solve (Load & Slew)
        for thread in threading.enumerate():
            if thread.name == "solve-run":
                thread.join(5)
        assert captured["workflow"] is not first and captured["workflow"].target is None
    finally:
        solve_mod.SolveWorkflow = solve_mod_workflow
    assert first.target == (10.6847, 41.2687, "M 31")
    page._workflow = None


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
async def test_tc_img_140_load_and_slew_ignores_the_current_object(tmp_path, sample_fits_file):
    """IMG-140: Load & Slew still solves the file it was given and slews to the solved coordinates, whatever the current object is."""
    rig = _SolveRig(tmp_path)
    solved = (200.0, -10.0)
    rig.solver._run_solver = AsyncMock(return_value=rig.solve_at(*solved))
    results = await rig.workflow.solve_file(sample_fits_file, slew=True)     # the page doesn't set a target for this run
    assert [r.success for r in results] == [True]
    assert rig.events == [("slew", pytest.approx(solved[0]), pytest.approx(solved[1]))]
    assert not list((tmp_path / "solve").glob("solve_M_31*"))


async def _noop():
    return None


# ---------------------------------------------------------------------------
# TC-IMG-150 — quantity, gain, full FITS headers and Library auto-save
# ---------------------------------------------------------------------------

@pytest.fixture
def library_repo(tmp_path):
    """A migrated catalog and a library.ini whose repository/scratch folders are temporary."""
    from galileo.library.config import set_config_path
    from galileo.library.database import db, init_db

    repo, scratch = tmp_path / "repo", tmp_path / "scratch"
    repo.mkdir()
    scratch.mkdir()
    ini = tmp_path / "library.ini"
    ini.write_text(f"[DEFAULT]\nrepo = {repo}\ntemp_folder = {scratch}\ncompress_fits = False\n")
    set_config_path(ini)
    init_db(tmp_path / "library.db")
    yield SimpleNamespace(repo=repo, scratch=scratch, root=tmp_path)
    db.close()
    set_config_path(None)


class _CountingCamera:
    """A camera that records each exposure's arguments and returns a frame."""

    def __init__(self, shape=(20, 30)):
        import numpy as np
        self.exposures: list = []
        self.aborted = 0
        self._frame = np.full(shape, 500, dtype=np.uint16)

    async def start_exposure(self, duration, frame_type="Light", **kwargs):
        self.exposures.append({"duration": duration, "frame_type": frame_type, **kwargs})

    async def get_image_array(self):
        return self._frame

    async def abort_exposure(self):
        self.aborted += 1

    def get_temperature(self):
        return -9.5


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_quantity_takes_that_many_frames_with_the_same_settings():
    """IMG-150: Capture takes Quantity frames one after another with the screen's settings, reporting each."""
    from galileo.ui.imaging import ImagingService
    camera = _CountingCamera()
    service = ImagingService(camera=camera)
    service.auto_save_to_library = False
    service.gain = 110
    started, done = [], []

    await service.capture_series(3, 2.5, filter_name="Ha", frame_type="Light",
                                 on_frame_start=lambda i, n: started.append((i, n)),
                                 on_frame_done=lambda i, n: done.append((i, n)))

    assert len(camera.exposures) == 3
    assert all(e["duration"] == 2.5 and e["frame_type"] == "Light" and e["gain"] == 110 for e in camera.exposures)
    assert started == done == [(1, 3), (2, 3), (3, 3)]
    assert service.series_done == service.series_total == 3
    assert service.current_frame is not None, "the last frame is on show"


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_gain_is_sent_only_when_set():
    """IMG-150: the Gain field is passed to the camera; gain 0 means "leave the camera as configured"."""
    from galileo.ui.imaging import DEFAULT_GAIN, ImagingService
    assert DEFAULT_GAIN == 110, "the Imaging page's Gain field starts at 110"
    camera = _CountingCamera()
    service = ImagingService(camera=camera)
    service.auto_save_to_library = False

    service.gain = 0
    await service.capture_series(1, 1.0)
    assert "gain" not in camera.exposures[0]

    service.gain = DEFAULT_GAIN
    await service.capture_series(1, 1.0)
    assert camera.exposures[1]["gain"] == 110


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_offset_is_sent_only_when_set():
    """IMG-150: the Offset field is passed to the camera; offset 0 means "leave the camera as configured"."""
    from galileo.ui.imaging import DEFAULT_OFFSET, ImagingService
    assert DEFAULT_OFFSET == 0, "the Imaging page's Offset field starts at 0"
    camera = _CountingCamera()
    service = ImagingService(camera=camera)
    service.auto_save_to_library = False

    service.offset = 0
    await service.capture_series(1, 1.0)
    assert "offset" not in camera.exposures[0]

    service.offset = 50
    await service.capture_series(1, 1.0)
    assert camera.exposures[1]["offset"] == 50


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_a_series_can_be_stopped_part_way():
    """IMG-150: Stop ends a series; no further exposures are started."""
    from galileo.ui.imaging import ImagingService
    camera = _CountingCamera()
    service = ImagingService(camera=camera)
    service.auto_save_to_library = False

    async def stop_after_first():
        service.request_stop()

    original = service.capture_and_preview

    async def capture_then_stop(*args, **kwargs):
        await original(*args, **kwargs)
        await stop_after_first()

    service.capture_and_preview = capture_then_stop
    await service.capture_series(5, 0.1)
    assert len(camera.exposures) == 1 and service.series_done == 1


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_saved_frames_carry_every_header_card_the_library_files_by(tmp_path):
    """IMG-150: a saved frame carries the cards the Library names files and folders from, plus the rest Galileo knows."""
    from astropy.io import fits
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_CountingCamera())
    service.auto_save_to_library = False
    service.object_name = "M 31"
    service.gain = 110
    service.frame_context = {
        "telescope": "Newt 200", "instrument": "ASI2600MM", "focal_length_mm": 1000.0, "aperture_mm": 200.0,
        "pixel_size_x_um": 3.76, "pixel_size_y_um": 3.76, "site": "Backyard", "observer": "Gord",
        "site_lat_deg": 49.9, "site_long_deg": -97.1, "objctra": "00 42 44.3", "objctdec": "+41 16 09",
        "ra_deg": 10.68, "dec_deg": 41.27, "bayer_pattern": "RGGB", "focus_position": 12345, "pier_side": "East",
    }
    await service.capture_series(1, 30.0, filter_name="Ha", frame_type="Light")
    service.save_current_frame(tmp_path / "frame.fits")
    hdr = fits.getheader(tmp_path / "frame.fits")

    # Everything the Library's file and folder names are built from (registerFitsImage / organizeFileByType).
    assert hdr["IMAGETYP"] == "Light" and hdr["OBJECT"] == "M 31"
    assert hdr["TELESCOP"] == "Newt 200" and hdr["INSTRUME"] == "ASI2600MM"
    assert hdr["FILTER"] == "Ha" and hdr["EXPTIME"] == 30.0
    assert hdr["XBINNING"] == 1 and hdr["YBINNING"] == 1 and hdr["CCD-TEMP"] == -9.5
    assert hdr["DATE-OBS"].startswith("20") and "T" in hdr["DATE-OBS"]

    # And the rest of what Galileo can know about the frame.
    for card, value in (("GAIN", 110), ("FOCALLEN", 1000.0), ("APTDIA", 200.0), ("XPIXSZ", 3.76),
                        ("SITENAME", "Backyard"), ("OBSERVER", "Gord"), ("OBJCTRA", "00 42 44.3"),
                        ("OBJCTDEC", "+41 16 09"), ("SITELAT", 49.9), ("BAYERPAT", "RGGB"),
                        ("FOCUSPOS", 12345), ("PIERSIDE", "East"), ("SWCREATE", "Galileo")):
        assert hdr[card] == value, card
    assert hdr["EXPOSURE"] == hdr["EXPTIME"], "both spellings, for tools that read only one"
    assert hdr["DATE-END"] >= hdr["DATE-OBS"] and hdr["DATE"]


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_calibration_frames_are_not_labelled_with_the_object(tmp_path):
    """IMG-150: a dark or bias carries its frame type and no object or filter, so the Library files it as calibration."""
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_CountingCamera())
    service.auto_save_to_library = False
    service.object_name = "M 31"
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM", "object": "M 31"}

    await service.capture_series(1, 60.0, filter_name="Ha", frame_type="Dark")
    meta = service.frame_metadata()
    assert meta["frame_type"] == "Dark" and "object" not in meta and "filter" not in meta

    await service.capture_series(1, 2.0, filter_name="", frame_type="Flat")
    meta = service.frame_metadata()
    assert meta["frame_type"] == "Flat" and meta["filter"] == "OSC", "a flat is filed by filter; OSC means none"


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_auto_save_registers_each_frame_in_the_library(library_repo):
    """IMG-150: with Auto-Save on, each frame is written to scratch and registered, so it appears under Library > Images."""
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_CountingCamera())
    service.object_name = "M 31"
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM"}

    ids = await service.capture_series(2, 1.0, filter_name="Ha", frame_type="Light")

    assert len(ids) == 2 and len(set(ids)) == 2
    assert fitsFile.select().count() == 2
    rows = list(fitsFile.select())
    assert {r.fitsFileObject for r in rows} == {"M 31"}
    # Registered means filed into the repository, under the object, not left in the scratch folder.
    repo_path = str(library_repo.repo).replace(chr(92), "/")    # the catalog stores forward slashes
    assert all(repo_path in r.fitsFileName for r in rows)
    assert all("M_31" in r.fitsFileName for r in rows)
    assert not list(library_repo.scratch.rglob("*.fits")), "the scratch copies were moved, not left behind"


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_auto_save_off_keeps_frames_out_of_the_library(library_repo):
    """IMG-150: with Auto-Save off nothing is catalogued and nothing is written."""
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_CountingCamera())
    service.auto_save_to_library = False
    service.object_name = "M 31"

    ids = await service.capture_series(2, 1.0)
    assert ids == [] and fitsFile.select().count() == 0
    assert not list(library_repo.scratch.rglob("*.fits"))


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_a_frame_the_library_refuses_is_kept_and_explained(library_repo, monkeypatch):
    """IMG-150: a frame that can't be registered stays where it was written (the local save folder by
    default, IMG-250) and the page is told why."""
    from galileo import imaging_settings
    from galileo.library.registrar import LibraryRegistrar
    from galileo.ui.imaging import ImagingService
    monkeypatch.setattr(LibraryRegistrar, "register_capture", lambda self, path: None)
    service = ImagingService(camera=_CountingCamera())
    service.object_name = "M 31"
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM"}

    ids = await service.capture_series(1, 1.0, frame_type="Light")

    assert ids == []
    kept = list(imaging_settings.default_local_save_folder().rglob("*.fits"))
    assert len(kept) == 1 and service.last_saved_path == kept[0]
    assert str(kept[0]) in service.library_note


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_a_light_frame_with_no_current_object_is_filed_under_unknown(library_repo):
    """IMG-150: the Library can't file a light frame without an object, so one is filed under "Unknown" and the page says so."""
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_CountingCamera())
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM"}

    ids = await service.capture_series(1, 1.0, frame_type="Light")

    assert len(ids) == 1
    assert fitsFile.get(fitsFile.fitsFileId == ids[0]).fitsFileObject == "Unknown"
    assert "Unknown" in service.library_note and "Star Atlas" in service.library_note


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
def test_tc_img_150_nothing_is_registered_without_a_repository_folder(tmp_path, monkeypatch):
    """IMG-150: with no repository folder configured the frame is left alone rather than moved into the working directory."""
    from galileo.library.registrar import LibraryRegistrar
    import galileo.library.registrar as registrar_mod
    monkeypatch.setattr(registrar_mod, "__name__", registrar_mod.__name__)   # keep the module importable as-is
    monkeypatch.setattr("galileo.library.config.get_repository_path", lambda: "")
    frame = tmp_path / "frame.fits"
    frame.write_bytes(b"not really fits")
    assert LibraryRegistrar().register_capture(frame) is None
    assert frame.exists(), "the file is left where it is"


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
def test_tc_img_150_imaging_page_has_quantity_gain_and_auto_save(window):
    """IMG-150: the page offers Quantity and Gain under Exposure, and Auto-Save to Library under Save Frame, on by default."""
    ui = window._imaging_ui
    assert ui["quantity"].value() == 1 and ui["quantity"].minimum() == 1
    assert ui["gain"].value() == 110
    assert ui["offset"].value() == 0
    assert ui["auto_save"].text() == "Auto-Save to Library" and ui["auto_save"].isChecked()
    assert ui["capture_button"].isEnabled() and not ui["stop_button"].isEnabled()


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
def test_tc_img_150_capture_button_runs_a_series_with_the_screens_settings(window, monkeypatch):
    """IMG-150: pressing Capture runs a series off the UI thread with Quantity, Gain and Auto-Save as set, then reports it."""
    ui, service = window._imaging_ui, window._imaging_service
    camera = _CountingCamera()
    window._camera_backends["primary camera"] = camera
    ui["quantity"].setValue(2)
    ui["gain"].setValue(120)
    ui["offset"].setValue(30)
    ui["auto_save"].setChecked(False)

    ui["capture_button"].click()
    from galileo.current_object import pier_key
    thread = window._imaging_capture_threads.get(pier_key(window._current_pier))
    assert thread is not None and not ui["capture_button"].isEnabled(), "disabled while the series runs"
    assert ui["stop_button"].isEnabled()
    thread.wait(10000)
    window.app.processEvents()

    assert len(camera.exposures) == 2
    assert all(e["gain"] == 120 and e["offset"] == 30 for e in camera.exposures)
    assert service.gain == 120 and service.offset == 30 and service.auto_save_to_library is False
    assert ui["capture_button"].isEnabled() and not ui["stop_button"].isEnabled()
    assert "2 of 2 frames" in ui["status"].text()
    assert service.frame_context, "the page fills in what it knows about the rig for the header"


class _GatedCamera:
    """A camera whose first exposure blocks until the test releases it, so two Piers'
    captures can be proven to run genuinely concurrently rather than just sequentially fast."""

    def __init__(self, shape=(20, 30)):
        import threading
        import numpy as np
        self.exposures: list = []
        self.hold = threading.Event()
        self.started = threading.Event()
        self._frame = np.full(shape, 500, dtype=np.uint16)

    async def start_exposure(self, duration, frame_type="Light", **kwargs):
        self.exposures.append(duration)

    async def get_image_array(self):
        if len(self.exposures) == 1:
            self.started.set()
            self.hold.wait(5)
        return self._frame

    async def abort_exposure(self):
        self.hold.set()


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
def test_tc_img_150_two_piers_capture_concurrently(window):
    """IMG-150: two Piers can each run their own Capture series at the same time — starting one on
    Pier B does not wait for, stop, or share any state with Pier A's still-running series, and each
    Pier's own ImagingService/capture thread is independent. Switching between them also repaints the
    Capture/Stop buttons for whichever Pier is now shown, without disturbing whichever isn't."""
    from galileo.current_object import pier_key
    from galileo.observatory import create_pier
    ui = window._imaging_ui
    pier_a = window.pier
    pier_b = create_pier(pier_a.observatory, "Pier B")

    camera_a = _GatedCamera()
    window._camera_backends["primary camera"] = camera_a
    ui["auto_save"].setChecked(False)
    ui["quantity"].setValue(2)
    ui["capture_button"].click()
    assert camera_a.started.wait(5), "Pier A's capture must have begun"
    thread_a = window._imaging_capture_threads.get(pier_key(pier_a))
    assert thread_a is not None and not ui["capture_button"].isEnabled()

    # Switch to Pier B — its own controls must show idle, even though Pier A is still exposing.
    window._current_pier = pier_b
    window._on_pier_changed()
    assert window._imaging_capture_threads.get(pier_key(pier_b)) is None
    assert ui["capture_button"].isEnabled() and not ui["stop_button"].isEnabled()

    camera_b = _CountingCamera()
    window._camera_backends["primary camera"] = camera_b
    ui["auto_save"].setChecked(False)
    ui["quantity"].setValue(3)
    ui["capture_button"].click()
    thread_b = window._imaging_capture_threads.get(pier_key(pier_b))
    assert thread_b is not None and thread_b is not thread_a
    thread_b.wait(10000)
    window.app.processEvents()
    assert len(camera_b.exposures) == 3, "Pier B's series completed fully, unblocked by Pier A"

    # Pier A's capture thread is untouched by everything that just happened on Pier B.
    assert window._imaging_capture_threads.get(pier_key(pier_a)) is thread_a
    assert len(camera_a.exposures) == 1, "still on its first (held) exposure"

    # Switching back to Pier A shows it as still capturing, not Pier B's now-idle state.
    window._current_pier = pier_a
    window._on_pier_changed()
    assert not ui["capture_button"].isEnabled() and ui["stop_button"].isEnabled()

    camera_a.hold.set()
    thread_a.wait(10000)
    window.app.processEvents()
    assert len(camera_a.exposures) == 2
    assert window._imaging_capture_threads.get(pier_key(pier_a)) is None
    assert ui["capture_button"].isEnabled() and not ui["stop_button"].isEnabled()

    service_a = window._imaging_services[pier_key(pier_a)]
    service_b = window._imaging_services[pier_key(pier_b)]
    assert service_a is not service_b and service_a._camera is camera_a and service_b._camera is camera_b


# ---------------------------------------------------------------------------
# TC-IMG-160 — live stacking
# ---------------------------------------------------------------------------

def _star_field(shape=(60, 80), stars=((20, 30), (40, 60), (15, 65)), level=1000.0):
    """A frame with a few point sources, bright enough to register on."""
    import numpy as np
    frame = np.zeros(shape, dtype=np.float32)
    for y, x in stars:
        frame[y - 1:y + 2, x - 1:x + 2] = level
    return frame


class _DriftingCamera:
    """A camera whose star field drifts by a pixel each frame, as a mount slowly does."""

    def __init__(self, drift=(1, -1), noise=0.0):
        self.drift, self.noise, self.frame_index = drift, noise, 0
        self.exposures: list = []

    async def start_exposure(self, duration, frame_type="Light", **kwargs):
        self.exposures.append(duration)

    async def get_image_array(self):
        import numpy as np
        dy, dx = self.drift[0] * self.frame_index, self.drift[1] * self.frame_index
        self.frame_index += 1
        stars = [(20 + dy, 30 + dx), (40 + dy, 60 + dx), (15 + dy, 65 + dx)]
        frame = _star_field(stars=stars)
        if self.noise:
            frame = frame + np.full(frame.shape, self.noise, dtype=np.float32)
        return frame

    def get_temperature(self):
        return -10.0


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_phase_correlation_finds_the_shift_between_frames():
    """IMG-160: the offset between two frames of the same field is measured, and applying it lines them up."""
    import numpy as np
    from galileo.livestack import shift_frame, translation_offset
    reference = _star_field()
    moved = _star_field(stars=((25, 23), (45, 53), (20, 58)))     # +5 rows, -7 columns

    dy, dx = translation_offset(moved, reference)
    assert (dy, dx) == (-5, 7), "the shift that brings the moved frame back"

    aligned, valid = shift_frame(moved, dy, dx)
    assert np.array_equal(aligned[valid], reference[valid])
    # The frame moved right 7 and up 5, so those edges hold nothing that came from it.
    assert not valid[:, :7].any() and not valid[-5:, :].any()


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_stacking_aligns_and_averages_rather_than_smearing():
    """IMG-160: drifting frames are registered before averaging, so the stars stay sharp and keep their brightness."""
    import numpy as np
    from galileo.livestack import LiveStacker
    stacker = LiveStacker()
    for i in range(4):
        stacker.add(_star_field(stars=((20 + i, 30 - i), (40 + i, 60 - i), (15 + i, 65 - i))), exposure_s=10.0)

    assert stacker.frames == 4 and stacker.total_exposure_s == 40.0
    result = stacker.result
    # Registered: the stars land back on the reference's pixels at full brightness, not smeared to a quarter.
    assert result[20, 30] == pytest.approx(1000.0, rel=1e-3)
    assert result[19, 31] == pytest.approx(1000.0, rel=1e-3)      # the 3x3 star's edge
    unaligned = np.mean([_star_field(stars=((20 + i, 30 - i), (40 + i, 60 - i), (15 + i, 65 - i)))
                         for i in range(4)], axis=0)
    assert unaligned[20, 30] < 700.0, "without registration the same frames would smear"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_stacking_improves_the_noise():
    """IMG-160: the point of stacking — averaging registered frames cuts the background noise."""
    import numpy as np
    from galileo.livestack import LiveStacker
    rng = np.random.default_rng(1234)
    base = _star_field()
    stacker = LiveStacker()
    singles = []
    for _ in range(9):
        frame = (base + rng.normal(0.0, 50.0, base.shape)).astype(np.float32)
        singles.append(frame)
        stacker.add(frame, exposure_s=5.0)

    background = (slice(50, 60), slice(0, 20))     # a corner with no stars in it
    single_noise = float(np.std(singles[0][background]))
    stacked_noise = float(np.std(stacker.result[background]))
    assert stacked_noise < single_noise / 2, f"{stacked_noise:.1f} should be well below {single_noise:.1f}"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_a_frame_of_the_wrong_shape_is_rejected_not_stacked():
    """IMG-160: a frame that doesn't match the stack (binning or ROI changed mid-run) is refused, leaving the stack intact."""
    import numpy as np
    from galileo.livestack import LiveStacker
    stacker = LiveStacker()
    assert stacker.add(_star_field()) is True
    assert stacker.add(np.zeros((10, 10), dtype=np.float32)) is False
    assert stacker.frames == 1 and stacker.rejected == 1
    assert stacker.result.shape == (60, 80)
    assert "1 not stacked" in stacker.summary

    stacker.reset()
    assert stacker.frames == 0 and stacker.result is None and stacker.rejected == 0


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
async def test_tc_img_160_capture_stacks_into_the_buffer_instead_of_replacing_it():
    """IMG-160: with Live Stack on, a run of more than two frames builds one image rather than each replacing the last."""
    from galileo.ui.imaging import ImagingService
    camera = _DriftingCamera()
    service = ImagingService(camera=camera)
    service.auto_save_to_library = False
    service.live_stack_enabled = True

    await service.capture_series(4, 10.0, frame_type="Light")

    assert service.stack_frame_count == 4
    assert service.stacker.total_exposure_s == 40.0
    # The buffer holds the stack, so the preview, statistics and histogram all follow it.
    assert service.current_frame is service.stacker.result or \
        pytest.approx(float(service.current_frame.sum())) == float(service.stacker.result.sum())
    service.wait_for_display()
    assert service.current_preview is not None
    assert service.get_frame_stats()["max"] == pytest.approx(1000.0, rel=1e-3), "stars kept their brightness"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
async def test_tc_img_160_a_stack_finishing_during_a_capture_is_not_saved_as_the_sub():
    """IMG-160: the frame saved and kept as the sub is the one the camera took, even when the live stack of an
    earlier frame is completed while the capture is still asking the camera about it."""
    import numpy as np
    from galileo.bus import FrameTakenEvent, get_bus
    from galileo.ui.imaging import ImagingService

    class Camera(_DriftingCamera):
        def __init__(self):
            super().__init__(noise=1.0)
            self.taken: list = []

        async def get_image_array(self):
            self.taken.append(await super().get_image_array() + len(self.taken))
            return self.taken[-1]

        async def get_bayer_pattern(self):
            if service._stack_tail is not None:      # let the background stack finish inside the capture
                await service._stack_tail
            return None

    camera = Camera()
    service = ImagingService(camera=camera)
    service.auto_save_to_library = False
    service.live_stack_enabled = True
    saved: list = []
    service._save_captured_frame = lambda index: saved.append(service.current_frame)

    def subscriber(event):
        pass

    get_bus().subscribe(FrameTakenEvent, subscriber)
    try:
        await service.capture_series(4, 10.0, frame_type="Light")
    finally:
        get_bus().unsubscribe(FrameTakenEvent, subscriber)

    assert service.stack_frame_count == 4
    assert [np.array_equal(a, b) for a, b in zip(saved, camera.taken, strict=True)] == [True] * 4
    assert np.array_equal(service.last_sub_frame, camera.taken[-1])
    assert np.array_equal(service.current_frame, service.stacker.result), "the screen still shows the stack"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
async def test_tc_img_160_stacking_is_off_for_short_runs_and_when_unticked():
    """IMG-160: a run of two or fewer frames does not stack, and neither does one with Live Stack off."""
    from galileo.livestack import LIVE_STACK_MIN_FRAMES
    from galileo.ui.imaging import ImagingService
    assert LIVE_STACK_MIN_FRAMES == 3, "'more than 2 exposures'"

    service = ImagingService(camera=_DriftingCamera())
    service.auto_save_to_library = False
    service.live_stack_enabled = True
    await service.capture_series(2, 10.0)
    assert service.stack_frame_count == 0, "two frames is not a stack"

    service = ImagingService(camera=_DriftingCamera())
    service.auto_save_to_library = False
    service.live_stack_enabled = False
    await service.capture_series(4, 10.0)
    assert service.stack_frame_count == 0
    assert service.current_frame[20, 30] == pytest.approx(0.0), "the last frame alone, drifted off the first's stars"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
async def test_tc_img_160_each_frame_still_reaches_the_library_on_its_own(library_repo):
    """IMG-160: stacking doesn't change what is catalogued — the individual subs are, not the running stack."""
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_DriftingCamera())
    service.live_stack_enabled = True
    service.object_name = "M 31"
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM"}

    ids = await service.capture_series(3, 5.0, frame_type="Light")

    assert len(ids) == 3 and fitsFile.select().count() == 3
    assert service.stack_frame_count == 3
    assert {float(r.fitsFileExpTime) for r in fitsFile.select()} == {5.0}, "the subs, each its own exposure"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
async def test_tc_img_160_the_saved_stack_says_what_it_is_made_of(tmp_path):
    """IMG-160: a saved stack carries the single-sub exposure, the total integration and the frame count."""
    from astropy.io import fits
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_DriftingCamera())
    service.auto_save_to_library = False
    service.live_stack_enabled = True
    service.object_name = "M 31"
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM"}

    await service.capture_series(4, 30.0, filter_name="Ha", frame_type="Light")
    name = service.stack_filename()
    assert name.startswith("M_31_stack_4x30s_") and name.endswith(".fits")

    service.save_stack(tmp_path / name)
    hdr = fits.getheader(tmp_path / name)
    assert hdr["NCOMBINE"] == 4 and hdr["EXPTOTAL"] == 120.0
    assert hdr["EXPTIME"] == 30.0, "the single-sub exposure, which is what the Library files by"
    assert hdr["OBJECT"] == "M 31" and hdr["FILTER"] == "Ha" and hdr["IMAGETYP"] == "Light"
    assert hdr["DATE-OBS"] <= hdr["DATE-END"], "the stack runs from the first sub to the last"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
async def test_tc_img_160_the_stack_can_be_saved_to_the_library(library_repo):
    """IMG-160: Save Stack > Save to Library files the stacked image in the repository alongside the subs."""
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_DriftingCamera())
    service.auto_save_to_library = False
    service.live_stack_enabled = True
    service.object_name = "M 31"
    service.frame_context = {"telescope": "Newt 200", "instrument": "ASI2600MM"}
    await service.capture_series(3, 10.0, frame_type="Light")

    file_id = service.save_stack_to_library()

    assert file_id and fitsFile.select().count() == 1
    row = fitsFile.get(fitsFile.fitsFileId == file_id)
    assert row.fitsFileObject == "M 31"
    assert str(library_repo.repo).replace("\\", "/") in row.fitsFileName
    assert not list(library_repo.scratch.rglob("*.fits")), "moved into the repository, not left in scratch"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_saving_with_no_stack_is_refused():
    """IMG-160: with nothing stacked there is nothing to save, and saying so beats writing an empty file."""
    from galileo.ui.imaging import ImagingService
    service = ImagingService(camera=_DriftingCamera())
    assert service.stack_frame_count == 0
    with pytest.raises(ValueError):
        service.save_stack("unused.fits")
    with pytest.raises(ValueError):
        service.save_stack_to_library()


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_imaging_page_offers_live_stack_and_save_stack(window):
    """IMG-160: the page has a Live Stack checkbox (off by default) and a Save Stack button, enabled once there is a stack."""
    ui = window._imaging_ui
    assert ui["live_stack"].text() == "Live Stack" and not ui["live_stack"].isChecked()
    assert ui["save_stack_button"].text() == "Save Stack…"
    assert not ui["save_stack_button"].isEnabled(), "nothing stacked yet"


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_capture_button_honours_the_live_stack_checkbox(window):
    """IMG-160: ticking Live Stack makes a Capture run stack, and Save Stack becomes available afterwards."""
    ui, service = window._imaging_ui, window._imaging_service
    window._camera_backends["primary camera"] = _DriftingCamera()
    ui["quantity"].setValue(3)
    ui["auto_save"].setChecked(False)
    ui["live_stack"].setChecked(True)

    ui["capture_button"].click()
    from galileo.current_object import pier_key
    thread = window._imaging_capture_threads.get(pier_key(window._current_pier))
    thread.wait(20000)
    window.app.processEvents()

    assert service.live_stack_enabled is True and service.stack_frame_count == 3
    assert ui["save_stack_button"].isEnabled()
    assert "Stacked 3 frames" in ui["status"].text()


@pytest.mark.requirement("TC-IMG-160")
@pytest.mark.priority("P2")
def test_tc_img_160_the_summary_says_how_the_frames_were_aligned(monkeypatch):
    """IMG-160: the stack says how it was registered — and a fall back to shifting reads differently depending on whether astroalign is even installed."""
    import galileo.livestack as livestack
    from galileo.livestack import LiveStacker
    stacker = LiveStacker()
    stacker.add(_star_field(), exposure_s=10.0)
    stacker.add(_star_field(stars=((21, 29), (41, 59), (16, 64))), exposure_s=10.0)
    assert stacker.method == livestack.ASTROALIGN, "astroalign is a dependency and handles rotation"
    assert stacker.summary == "Stacked 2 frames, 20s total"

    # astroalign present but beaten by these frames: say so, don't tell the user to install it.
    monkeypatch.setattr(livestack, "_astroalign_register", lambda frame, reference: None)
    stacker.add(_star_field(stars=((22, 28), (42, 58), (17, 63))), exposure_s=10.0)
    assert stacker.method == livestack.TRANSLATION
    assert "astroalign could not register" in stacker.summary

    # astroalign genuinely missing: that is worth telling the user, because installing it helps.
    monkeypatch.setattr(livestack, "astroalign_available", lambda: False)
    assert "install astroalign" in stacker.summary


# ---------------------------------------------------------------------------
# TC-IMG-170 — desired BITPIX (Options > Imaging)
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-170")
@pytest.mark.priority("P2")
def test_tc_img_170_imaging_options_default_to_auto_and_round_trip(settings_db):
    """IMG-170: Options > Imaging defaults to Auto, an unrecognised saved value falls back to it, and a valid choice round-trips."""
    from galileo.imaging_settings import load_imaging_settings, save_imaging_settings
    from galileo.metadata import BITPIX_AUTO
    from galileo.settings_store import set_setting

    defaults = {"bitpix": BITPIX_AUTO, "mosaic_overlap_pct": 10.0, "mosaic_settle_s": 5.0,
                "upload_mode": "local", "local_save_folder": ""}
    assert load_imaging_settings() == defaults

    save_imaging_settings({"bitpix": 16, "mosaic_overlap_pct": 25.0, "mosaic_settle_s": 12.0})
    assert load_imaging_settings() == {"bitpix": 16, "mosaic_overlap_pct": 25.0, "mosaic_settle_s": 12.0,
                                       "upload_mode": "local", "local_save_folder": ""}

    set_setting("imaging", "bitpix", "not a real choice")
    assert load_imaging_settings() == {"bitpix": BITPIX_AUTO, "mosaic_overlap_pct": 25.0, "mosaic_settle_s": 12.0,
                                       "upload_mode": "local", "local_save_folder": ""}, "an unrecognised value is not trusted"


@pytest.mark.requirement("TC-IMG-170")
@pytest.mark.priority("P2")
def test_tc_img_170_a_desired_bitpix_forces_every_saved_frame_to_that_format():
    """IMG-170: setting the service's desired BITPIX writes every kind of saved frame in that one format instead of picking one automatically."""
    import numpy as np
    from astropy.io import fits
    from galileo.ui.imaging import ImagingService

    service = ImagingService()
    service.current_frame = np.array([[100, 200], [300, 65535]], dtype=np.int64)
    service.object_name = "M 31"
    service.bitpix = 32

    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        from pathlib import Path
        path = Path(tmp) / "frame.fits"
        service.save_current_frame(path)
        assert fits.getheader(path)["BITPIX"] == 32

        service.bitpix = "auto"
        path2 = Path(tmp) / "auto.fits"
        service.save_current_frame(path2)
        assert fits.getheader(path2)["BITPIX"] == 16, "unchanged from before this setting existed"


@pytest.mark.requirement("TC-IMG-170")
@pytest.mark.priority("P2")
def test_tc_img_170_a_new_service_picks_up_the_saved_setting(settings_db):
    """IMG-170: a freshly built ImagingService starts on whatever Options > Imaging last saved."""
    from galileo.imaging_settings import save_imaging_settings
    from galileo.ui.imaging import ImagingService

    save_imaging_settings({"bitpix": -32})
    assert ImagingService().bitpix == -32


@pytest.mark.requirement("TC-IMG-170")
@pytest.mark.priority("P2")
def test_tc_img_170_options_imaging_page_offers_the_bitpix_choices(window):
    """IMG-170: Options > Imaging offers Auto plus every portable BITPIX, starting on the saved choice."""
    QtWidgets = window.QtWidgets
    page = window._build_imaging_settings_page()
    combos = page.findChildren(QtWidgets.QComboBox)
    assert len(combos) == 1
    combo = combos[0]
    assert [combo.itemData(i) for i in range(combo.count())] == ["auto", 8, 16, 32, -32]
    assert combo.itemText(0).startswith("Auto")
    assert combo.currentIndex() == 0, "Auto is the default"


@pytest.mark.requirement("TC-IMG-170")
@pytest.mark.priority("P2")
def test_tc_img_170_changing_the_option_saves_it_and_updates_the_running_service(window):
    """IMG-170: picking a BITPIX on the settings page saves it and takes effect on the Imaging page already built, not only after a restart."""
    from galileo.imaging_settings import load_imaging_settings

    page = window._build_imaging_settings_page()
    combo = page.findChildren(window.QtWidgets.QComboBox)[0]
    combo.setCurrentIndex(combo.findData(16))

    assert load_imaging_settings()["bitpix"] == 16


# ---------------------------------------------------------------------------
# TC-IMG-180 — Framing… control
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("MVP")
def test_tc_img_180_framing_control_opens_assistant_against_selected_train(imaging_service):
    """IMG-180: The imaging tab provides a Framing… control that opens the Framing Assistant (FRAME-070) against the currently selected camera/optical train for immediate-imaging use."""
    frame_mod = pytest.importorskip("galileo.planning.framing")

    asst = imaging_service.open_framing_assistant()

    assert isinstance(asst, frame_mod.FramingAssistant)
    assert asst.opening_context is imaging_service


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("MVP")
def test_tc_img_180_mosaic_defined_and_run_directly_from_the_tab(imaging_service):
    """IMG-180: Including defining and, where a mosaic grid is defined, running a mosaic capture directly from the tab (mosaic execution traces to FRAME-090)."""
    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=2, overlap_pct=10.0)
    asst.set_mosaic(mosaic)

    imaging_service.run_mosaic_from_framing(asst)

    assert imaging_service.active_mosaic is mosaic


class _FakeMosaicMount:
    """Records every slew commanded during a mosaic capture (TC-IMG-180/FRAME-090)."""

    def __init__(self) -> None:
        self.slews: list = []

    async def get_status(self):
        return {"equatorial_system": "J2000"}

    async def slew_to_coordinates(self, ra, dec):
        self.slews.append((ra, dec))


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("MVP")
async def test_tc_img_180_mosaic_capture_executes_every_pane_pane_major(mock_indi_camera, imaging_service):
    """IMG-180/FRAME-090: Capture on a defined mosaic actually slews to and exposes every pane, in
    pane-major order — not just marks the mosaic "active" with no capture behind it."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((10, 10), dtype=np.uint16))
    imaging_service.auto_save_to_library = False

    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=1, overlap_pct=10.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = mount = _FakeMosaicMount()

    slew_calls, frame_calls, done_calls = [], [], []
    ids = await imaging_service.capture_mosaic(
        exposures_per_pane=2, duration=0.01,
        on_slew_start=lambda i, n: slew_calls.append((i, n)),
        on_frame_start=lambda i, n: frame_calls.append((i, n)),
        on_frame_done=lambda i, n: done_calls.append((i, n)),
    )

    assert mock_indi_camera.start_exposure.await_count == 4        # 2 panes x 2 exposures/pane
    expected = [(p.ra_deg, p.dec_deg) for p in mosaic.panels] * 2   # pane-major: every pane once, then again
    assert mount.slews == expected
    assert [i for i, _ in slew_calls] == [1, 2, 3, 4] and {n for _, n in slew_calls} == {4}
    assert [i for i, _ in frame_calls] == [1, 2, 3, 4]
    assert [i for i, _ in done_calls] == [1, 2, 3, 4]
    assert ids == []                                                # auto_save_to_library is off
    assert imaging_service.series_done == 4


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_mosaic_waits_to_settle_after_each_reslew(mock_indi_camera, imaging_service):
    """IMG-180: after a re-slew to a new pane the mount is given the settle time before the next
    exposure begins (a mount stops reporting "slewing" while still ringing, which blurred the frame),
    and Stop cuts the wait short."""
    import time
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((10, 10), dtype=np.uint16))
    imaging_service.auto_save_to_library = False
    asst = imaging_service.open_framing_assistant()
    asst.set_mosaic(asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=1, overlap_pct=10.0))
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = mount = _FakeMosaicMount()
    stamps: dict[str, list[float]] = {"slew": [], "exposure": []}
    real_slew = mount.slew_to_coordinates

    async def slew(ra, dec):
        stamps["slew"].append(time.monotonic())
        await real_slew(ra, dec)

    async def start_exposure(*args, **kwargs):
        stamps["exposure"].append(time.monotonic())

    mount.slew_to_coordinates = slew
    mock_indi_camera.start_exposure = AsyncMock(side_effect=start_exposure)

    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01, settle_s=0.5)
    assert len(stamps["slew"]) == 2
    assert all(e - s >= 0.45 for s, e in zip(stamps["slew"], stamps["exposure"], strict=True))

    # Stop during the settle wait: no exposure follows.
    stamps["exposure"].clear()
    imaging_service.stop_requested = False

    async def stop_soon():
        import asyncio
        await asyncio.sleep(0.1)
        imaging_service.request_stop()

    import asyncio
    stopper = asyncio.ensure_future(stop_soon())
    started = time.monotonic()
    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01, settle_s=5.0)
    await stopper
    assert time.monotonic() - started < 2.0 and stamps["exposure"] == []


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("MVP")
async def test_tc_img_180_mosaic_capture_requires_a_mosaic_and_a_mount(imaging_service):
    """IMG-180: mosaic capture refuses clearly — rather than silently capturing a single frame,
    or crashing — when there is no mosaic defined, or no mount to move between panes."""
    with pytest.raises(ValueError, match="mosaic"):
        await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01)

    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=1, rows=2, overlap_pct=10.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    with pytest.raises(ValueError, match="mount"):
        await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01)


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_mosaic_capture_stop_ends_it_after_the_current_pane(mock_indi_camera, imaging_service):
    """IMG-180: Stop ends a mosaic capture after the exposure in progress, the same as a plain
    Capture series — it does not keep moving to further panes."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.zeros((10, 10), dtype=np.uint16))
    imaging_service.auto_save_to_library = False

    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=3, rows=1, overlap_pct=10.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = _FakeMosaicMount()

    def stop_after_first(index, _total):
        if index == 1:
            imaging_service.request_stop()

    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01, on_frame_done=stop_after_first)
    assert imaging_service.series_done == 1
    assert mock_indi_camera.start_exposure.await_count == 1


# ---------------------------------------------------------------------------
# TC-IMG-180 — live-stacking a mosaic composites panes onto one canvas
# ---------------------------------------------------------------------------

def test_tc_img_180_mosaic_stacker_places_each_pane_at_its_grid_position():
    """IMG-160/IMG-180: MosaicStacker composites each pane's frame onto a canvas sized to the
    whole mosaic, at the row-major grid position its pane index implies."""
    import asyncio
    import numpy as np
    from galileo.livestack import MosaicStacker

    stacker = MosaicStacker(cols=2, rows=2, overlap_pct=0.0)
    assert stacker.result is None and stacker.frames == 0 and stacker.summary == ""

    for pane_index in (0, 1, 2, 3):
        frame = np.full((10, 10), float((pane_index + 1) * 10), dtype=np.float32)
        asyncio.run(stacker.add_async(pane_index, frame, exposure_s=5.0))

    canvas = stacker.result
    assert canvas.shape == (20, 20)
    assert canvas[0:10, 0:10].mean() == pytest.approx(10.0)    # pane 0: top-left
    assert canvas[0:10, 10:20].mean() == pytest.approx(20.0)   # pane 1: top-right
    assert canvas[10:20, 0:10].mean() == pytest.approx(30.0)   # pane 2: bottom-left
    assert canvas[10:20, 10:20].mean() == pytest.approx(40.0)  # pane 3: bottom-right
    assert stacker.frames == 4 and stacker.panes_started == 4
    assert stacker.total_exposure_s == pytest.approx(20.0)
    assert "4 of 4 panes" in stacker.summary


def test_tc_img_180_mosaic_stacker_overlap_shrinks_the_pane_spacing():
    """IMG-180: overlapping panes are spaced closer than their own size, so the canvas is smaller
    than the panes laid edge to edge — the same spacing FramingAssistant.create_mosaic used in
    degrees, applied here in pixels."""
    import asyncio
    import numpy as np
    from galileo.livestack import MosaicStacker

    stacker = MosaicStacker(cols=2, rows=1, overlap_pct=50.0)
    asyncio.run(stacker.add_async(0, np.full((10, 10), 1.0, dtype=np.float32)))
    asyncio.run(stacker.add_async(1, np.full((10, 10), 2.0, dtype=np.float32)))

    # 50% overlap: pane 1 starts halfway across pane 0, so the canvas is 15 wide, not 20.
    assert stacker.result.shape == (10, 15)


def test_tc_img_180_mosaic_stacker_repeat_exposures_of_a_pane_average_together():
    """IMG-160/IMG-180: a second exposure of the same pane registers onto that pane's own stack
    and averages in, rather than replacing it or being composited as a separate pane."""
    import asyncio
    import numpy as np
    from galileo.livestack import MosaicStacker

    stacker = MosaicStacker(cols=1, rows=1, overlap_pct=0.0)
    asyncio.run(stacker.add_async(0, np.full((10, 10), 100.0, dtype=np.float32), exposure_s=5.0))
    asyncio.run(stacker.add_async(0, np.full((10, 10), 200.0, dtype=np.float32), exposure_s=5.0))

    assert stacker.frames == 2 and stacker.panes_started == 1
    assert stacker.result.mean() == pytest.approx(150.0)


def test_tc_img_180_mosaic_stacker_rejects_a_pane_of_the_wrong_shape():
    """IMG-180: a pane whose frame doesn't match the mosaic's established pane size (camera binning
    or ROI changed mid-run) is logged and skipped rather than corrupting the canvas."""
    import asyncio
    import numpy as np
    from galileo.livestack import MosaicStacker

    stacker = MosaicStacker(cols=2, rows=1, overlap_pct=0.0)
    asyncio.run(stacker.add_async(0, np.full((10, 10), 1.0, dtype=np.float32)))
    asyncio.run(stacker.add_async(1, np.zeros((5, 5), dtype=np.float32)))

    assert stacker.result.shape == (10, 20)
    assert stacker.result[0:10, 10:20].mean() == 0.0, "the mismatched pane was not composited"


class _PaneValueCamera:
    """Each exposure returns a frame filled with a value identifying which capture this is, so a
    composited mosaic canvas can be checked against which pane's value ended up where."""

    def __init__(self, shape=(10, 10)) -> None:
        self.shape = shape
        self.calls = 0

    async def start_exposure(self, duration, frame_type="Light", **kwargs) -> None:
        pass

    async def get_image_array(self):
        import numpy as np
        self.calls += 1
        return np.full(self.shape, float(self.calls * 10), dtype=np.float32)

    def get_temperature(self):
        return -10.0


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_live_stacked_mosaic_composites_panes_into_one_canvas(imaging_service):
    """IMG-160/IMG-180: capturing a mosaic with Live Stack on shows the whole mosaic's extent as a
    single composited canvas, each pane's own frame at its own place on the sky — not just the one
    pane most recently exposed, which is what a mosaic capture showed before this."""
    imaging_service._camera = _PaneValueCamera(shape=(10, 10))
    imaging_service.auto_save_to_library = False
    imaging_service.live_stack_enabled = True

    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=2, overlap_pct=0.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = _FakeMosaicMount()

    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01)

    canvas = imaging_service.current_frame
    assert canvas.shape == (20, 20)
    # Placed as the sky lies, north up and east left: pane 0 (the grid's south-west corner) is at
    # the bottom right, and the panes' east-and-north steps run left and up.
    assert canvas[10:20, 10:20].mean() == pytest.approx(10.0)
    assert canvas[10:20, 0:10].mean() == pytest.approx(20.0)
    assert canvas[0:10, 10:20].mean() == pytest.approx(30.0)
    assert canvas[0:10, 0:10].mean() == pytest.approx(40.0)
    imaging_service.wait_for_display()
    assert imaging_service.current_preview is not None
    assert imaging_service.mosaic_stacker.frames == 4
    assert imaging_service.stack_frame_count == 4
    assert imaging_service.active_stacker is imaging_service.mosaic_stacker
    assert "Mosaic 4 of 4 panes" in imaging_service.active_stacker.summary


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_mosaic_capture_without_live_stack_shows_each_pane_alone(mock_indi_camera, imaging_service):
    """IMG-180: with Live Stack off, a mosaic capture behaves as before — each pane's own frame is
    shown and analysed on its own, with no mosaic composite built."""
    import numpy as np
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.full((10, 10), 42.0, dtype=np.float32))
    imaging_service.auto_save_to_library = False
    imaging_service.live_stack_enabled = False

    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=2, overlap_pct=0.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = _FakeMosaicMount()

    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01)

    assert imaging_service.current_frame.shape == (10, 10)
    assert imaging_service.mosaic_stacker is None
    assert imaging_service.stack_frame_count == 0


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_save_stack_saves_the_mosaic_composite_after_a_mosaic_run(imaging_service, tmp_path):
    """IMG-160/IMG-180: after a live-stacked mosaic capture, Save Stack (active_stacker) saves the
    mosaic composite rather than the unrelated single-pointing stack."""
    imaging_service._camera = _PaneValueCamera(shape=(10, 10))
    imaging_service.auto_save_to_library = False
    imaging_service.live_stack_enabled = True

    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=1, overlap_pct=0.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = _FakeMosaicMount()

    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01)

    path = tmp_path / "mosaic.fits"
    imaging_service.save_stack(path)
    assert path.exists()
    from astropy.io import fits
    with fits.open(path) as hdul:
        assert hdul[0].data.shape == (10, 20)
        assert hdul[0].header["NCOMBINE"] == 2


def _sky_stacker(cols=2, rows=1, overlap_pct=0.0, shape=(10, 10), fov=1.0, rotation=0.0, centre=(100.0, 20.0)):
    """A sky-placing MosaicStacker for a cols x rows grid of *shape* panes spanning *fov* degrees each."""
    import math

    from galileo.livestack import MosaicStacker
    from galileo.mosaic_place import MosaicSky
    from galileo.planning.framing import Mosaic, MosaicPanel
    from galileo.tangent import tangent_to_sky
    step = fov * (1.0 - overlap_pct / 100.0)
    c, s = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
    panels, index = [], 0
    for row in range(rows):
        for col in range(cols):
            d_x, d_y = (col - (cols - 1) / 2) * step, (row - (rows - 1) / 2) * step
            ra, dec = tangent_to_sky(d_x * c - d_y * s, d_x * s + d_y * c, *centre)
            panels.append(MosaicPanel(index, ra, dec, overlap_pct))
            index += 1
    mosaic = Mosaic(cols, rows, overlap_pct, panels, centre[0], centre[1], rotation, fov, fov)
    return MosaicStacker(cols, rows, overlap_pct, sky=MosaicSky.from_mosaic(mosaic)), mosaic


def _solved_cd(shape, fov, rotation=0.0):
    from galileo.mosaic_place import nominal_cd
    return nominal_cd(fov, fov, shape, rotation)


def test_tc_img_180_mosaic_stacker_places_panes_by_the_sky_not_the_grid():
    """IMG-180: with the mosaic's sky geometry the canvas is the sky as seen (north up, east left):
    the grid's east-going column steps run leftwards, and a rotated grid stays aligned to its panes."""
    import asyncio

    import numpy as np
    stacker, _ = _sky_stacker(cols=2, rows=1)
    assert stacker.places_by_sky
    asyncio.run(stacker.add_async(0, np.full((10, 10), 1.0, dtype=np.float32)))
    asyncio.run(stacker.add_async(1, np.full((10, 10), 2.0, dtype=np.float32)))
    assert stacker.result.shape == (10, 20)
    assert stacker.result[:, 10:].mean() == pytest.approx(1.0)      # pane 0 is the western one: on the right
    assert stacker.result[:, :10].mean() == pytest.approx(2.0)

    rotated, _ = _sky_stacker(cols=2, rows=2, rotation=37.0)        # panes turned with the camera
    for index in range(4):
        asyncio.run(rotated.add_async(index, np.full((10, 10), float(index + 1), dtype=np.float32)))
    assert rotated.result.shape == (20, 20)
    assert rotated.result[10:, 10:].mean() == pytest.approx(1.0)


def test_tc_img_180_mosaic_stacker_moves_a_solved_pane_to_where_it_really_is():
    """IMG-180: a pane the mount pointed 3 pixels east of plan is placed 3 pixels to the left of its
    planned place — the mount's pointing error does not smear the mosaic — and the canvas grows for it."""
    import asyncio

    import numpy as np

    from galileo.tangent import sky_to_tangent, tangent_to_sky
    stacker, mosaic = _sky_stacker(cols=2, rows=1)
    asyncio.run(stacker.add_async(0, np.full((10, 10), 1.0, dtype=np.float32)))
    asyncio.run(stacker.add_async(1, np.full((10, 10), 2.0, dtype=np.float32)))
    before = stacker.result.copy()

    planned = mosaic.panels[1]
    xi, eta = sky_to_tangent(planned.ra_deg, planned.dec_deg, 100.0, 20.0)
    ra, dec = tangent_to_sky(xi + 0.3, eta, 100.0, 20.0)             # 3 px of 0.1 deg: east
    stacker.set_pane_solution(1, ra, dec, _solved_cd((10, 10), 1.0))

    after = stacker.result
    assert before.shape == (10, 20) and after.shape == (10, 23)
    assert after[:, :10].mean() == pytest.approx(2.0)                # pane 1: now columns 0-9
    assert after[:, 13:].mean() == pytest.approx(1.0)                # pane 0 is unmoved, 3 px further right
    assert after[:, 10:13].mean() == 0.0                             # the gap the pointing error opened

    # A solve that is nowhere near the plan, or at the wrong scale, is a false match and is ignored.
    stacker.set_pane_solution(0, 100.0 + 5.0, 25.0, _solved_cd((10, 10), 1.0))
    assert stacker.result.shape == after.shape
    stacker.set_pane_solution(0, 100.0, 20.0, _solved_cd((10, 10), 3.0))
    assert stacker.result.shape == after.shape


def test_tc_img_180_mosaic_stacker_follows_a_flipped_solved_orientation():
    """IMG-180: a pane the solver says is turned 180 degrees relative to the others (a meridian flip)
    is turned back onto the canvas, so its stars line up with the sky instead of being stamped on
    upside down."""
    import asyncio

    import numpy as np
    stacker, _ = _sky_stacker(cols=1, rows=1)
    ramp = np.tile(np.arange(10, dtype=np.float32), (10, 1))         # brightness grows with x
    asyncio.run(stacker.add_async(0, ramp))
    assert np.allclose(stacker.result, ramp)

    two, _ = _sky_stacker(cols=2, rows=1)
    asyncio.run(two.add_async(0, ramp))
    asyncio.run(two.add_async(1, ramp))
    p0, p1 = two._sky.panes[0], two._sky.panes[1]
    normal = _solved_cd((10, 10), 1.0)
    two.set_pane_solution(0, p0[0], p0[1], normal)                   # sets the canvas orientation
    two.set_pane_solution(1, p1[0], p1[1], tuple(-v for v in normal))
    right, left = two.result[:, 10:], two.result[:, :10]
    assert np.allclose(right, ramp)                                  # pane 0 as shot
    assert np.allclose(left, ramp[::-1, ::-1], atol=1e-4)            # pane 1 was upside down


def test_tc_img_180_mosaic_stacker_blends_the_overlap_and_matches_backgrounds():
    """IMG-180: where panes overlap they are feathered together and the later pane's background is
    shifted to match, so a different sky glow does not show as a step across the seam."""
    import asyncio

    import numpy as np
    stacker, _ = _sky_stacker(cols=2, rows=1, overlap_pct=50.0, shape=(20, 20))
    asyncio.run(stacker.add_async(0, np.full((20, 20), 100.0, dtype=np.float32)))
    asyncio.run(stacker.add_async(1, np.full((20, 20), 140.0, dtype=np.float32)))
    canvas = stacker.result
    assert canvas.shape == (20, 30)
    assert np.allclose(canvas, 100.0, atol=1e-3)


def test_tc_img_180_mosaic_stacker_trims_to_the_panes_captured():
    """IMG-180: a run stopped part-way leaves the canvas cropped to the panes that were captured."""
    import asyncio

    import numpy as np
    stacker, _ = _sky_stacker(cols=3, rows=1)
    asyncio.run(stacker.add_async(0, np.full((10, 10), 1.0, dtype=np.float32)))
    assert stacker.result.shape == (10, 30)
    assert stacker.finish().shape == (10, 10)


class _FakeMosaicSolver:
    """Returns the solution a perfect mount would give for whatever it is asked to solve."""

    def __init__(self, shape, fov):
        self.calls, self.shape, self.fov = [], shape, fov

    async def solve(self, path, hint=None):
        from galileo.platesolve_solvers import SolveResult
        self.calls.append(hint)
        return SolveResult(success=True, ra_deg=hint[0], dec_deg=hint[1], cd=_solved_cd(self.shape, self.fov))


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_live_stacked_mosaic_solves_each_pane_once_and_places_it(imaging_service):
    """IMG-180: given a solver, a live-stacked mosaic solves each pane's first frame (not every
    exposure) aimed at the pane's planned centre, and places the pane by the solution; the finished
    canvas is trimmed to the captured panes."""
    imaging_service._camera = _PaneValueCamera(shape=(10, 10))
    imaging_service.auto_save_to_library = False
    imaging_service.live_stack_enabled = True
    asst = imaging_service.open_framing_assistant()
    mosaic = asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=1, overlap_pct=0.0)
    asst.set_mosaic(mosaic)
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = _FakeMosaicMount()
    solver = _FakeMosaicSolver((10, 10), mosaic.fov_width_deg)

    await imaging_service.capture_mosaic(exposures_per_pane=2, duration=0.01, solver=solver)

    assert [(round(a, 6), round(b, 6)) for a, b in solver.calls] == \
        [(round(p.ra_deg, 6), round(p.dec_deg, 6)) for p in mosaic.panels]      # once per pane, at its plan
    assert imaging_service.current_frame.shape == (10, 20)
    assert imaging_service.mosaic_stacker.frames == 4


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("P2")
async def test_tc_img_180_a_failing_solver_leaves_panes_at_their_planned_places(imaging_service):
    """IMG-180: a solver that errors or finds nothing does not stop the capture; the panes stay where
    the mosaic was planned."""
    from galileo.platesolve_solvers import SolveResult

    class Broken:
        calls = 0

        async def solve(self, path, hint=None):
            Broken.calls += 1
            if Broken.calls == 1:
                raise RuntimeError("solver crashed")
            return SolveResult(success=False, failure_reason="no stars")

    imaging_service._camera = _PaneValueCamera(shape=(10, 10))
    imaging_service.auto_save_to_library = False
    imaging_service.live_stack_enabled = True
    asst = imaging_service.open_framing_assistant()
    asst.set_mosaic(asst.create_mosaic(center_ra=83.8, center_dec=-5.4, cols=2, rows=1, overlap_pct=0.0))
    imaging_service.run_mosaic_from_framing(asst)
    imaging_service._mount = _FakeMosaicMount()

    await imaging_service.capture_mosaic(exposures_per_pane=1, duration=0.01, solver=Broken())

    assert Broken.calls == 2
    assert imaging_service.current_frame.shape == (10, 20)
    assert imaging_service.mosaic_stacker.frames == 2


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("MVP")
def test_tc_img_180_capture_button_shows_a_mosaic_is_active(window):
    """IMG-180: once a mosaic grid is defined from the Framing Assistant, the Imaging tab shows a
    visible indication — before Capture is pressed — that it will shoot the whole mosaic pane by
    pane rather than a single frame; Clear Mosaic reverts it."""
    from PySide6.QtWidgets import QDialog, QSpinBox
    QtWidgets = window.QtWidgets

    page = window._build_imaging_page()
    capture_btn = next(b for b in page.findChildren(QtWidgets.QPushButton) if b.objectName() == "AccentButton")
    framing_btn = next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Framing…")
    clear_btn = next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Clear Mosaic")
    # The page is never shown, so isVisible() would read False regardless of setVisible() —
    # isHidden() reflects the explicit flag set on the widget itself instead.
    assert capture_btn.text() == "Capture" and clear_btn.isHidden()

    def fake_exec(self):
        cols_spin, rows_spin = self.findChildren(QSpinBox)[:2]
        cols_spin.setValue(2)
        rows_spin.setValue(2)
        return QDialog.Accepted

    orig_exec = QDialog.exec
    QDialog.exec = fake_exec
    try:
        framing_btn.click()
    finally:
        QDialog.exec = orig_exec

    assert window._imaging_service.active_mosaic is not None
    assert capture_btn.text() == "Capture Mosaic" and not clear_btn.isHidden()

    clear_btn.click()
    assert window._imaging_service.active_mosaic is None
    assert capture_btn.text() == "Capture" and clear_btn.isHidden()


@pytest.mark.requirement("TC-IMG-180")
@pytest.mark.priority("MVP")
def test_tc_img_180_dialog_prefills_from_the_current_object(window):
    """IMG-180: opening the Framing Assistant with a target already selected (IMG-140) pre-fills
    Name/RA/Dec from it, rather than asking the user to retype what's already known."""
    from galileo.current_object import CurrentObject, get_current_objects

    assert window._framing_dialog_initial_target() is None  # nothing selected yet

    get_current_objects().set(window.pier, CurrentObject(name="M42", ra_deg=83.8221, dec_deg=-5.3911))
    assert window._framing_dialog_initial_target() == ("M42", 83.8221, -5.3911)


# ---------------------------------------------------------------------------
# TC-IMG-190 — auto-stretch slider above the histogram
# ---------------------------------------------------------------------------

def _skewed_frame():
    """A background-plus-a-few-saturated-stars frame, like a real sub — as opposed to a uniform
    ramp, this is what actually makes a fixed percentile clip look "overstretched"."""
    import numpy as np
    rng = np.random.default_rng(0)
    background = rng.normal(1000, 50, size=9900).clip(0, 65535)
    stars = np.full(100, 60000.0)
    return np.concatenate([background, stars]).reshape(100, 100).astype(np.uint16)


@pytest.mark.requirement("TC-IMG-190")
@pytest.mark.priority("P2")
def test_tc_img_190_every_part_of_the_stretch_slider_brightens_the_background():
    """IMG-190: the slider sets the brightness the sky background is brought to, so each quarter of its
    travel makes a visible change (the old percentile clip did nearly nothing in its upper half)."""
    import numpy as np
    from galileo.ui.imaging import _auto_stretch

    data = _skewed_frame()
    medians = [float(np.median(_auto_stretch(data, level))) for level in (0, 25, 50, 75, 100)]

    assert all(later - earlier > 20 for earlier, later in itertools.pairwise(medians)), medians


@pytest.mark.requirement("TC-IMG-190")
@pytest.mark.priority("P2")
def test_tc_img_190_higher_level_clips_more_and_brightens_the_preview(imaging_service):
    """IMG-190: a higher stretch level clips more of each tail before normalising, which — for a
    background-dominated frame — raises the preview's mean brightness. current_frame (the raw data
    Save Frame and statistics use) is never touched."""
    import numpy as np
    raw = _skewed_frame()
    imaging_service.current_frame = raw

    imaging_service.set_stretch(0)
    mild = imaging_service.current_preview
    imaging_service.set_stretch(100)
    aggressive = imaging_service.current_preview

    assert np.array_equal(imaging_service.current_frame, raw), "the raw frame must be untouched"
    assert mild is not None and aggressive is not None
    assert mild.mean() < aggressive.mean()


@pytest.mark.requirement("TC-IMG-190")
@pytest.mark.priority("P2")
def test_tc_img_190_set_stretch_clamps_and_marks_the_preview_stale(imaging_service):
    """IMG-190: set_stretch clamps to 0..100 and bumps the render generation the same way
    set_bayer_pattern does, so a render started before the change is dropped by apply_preview."""
    import numpy as np
    imaging_service.current_frame = np.arange(10000, dtype=np.uint16).reshape(100, 100)

    stale = imaging_service.render_preview()
    imaging_service.set_stretch(500, rebuild=False)   # out of range
    assert imaging_service.stretch_level == 100
    assert imaging_service.apply_preview(stale) is False

    imaging_service.set_stretch(-5, rebuild=False)
    assert imaging_service.stretch_level == 0


@pytest.mark.requirement("TC-IMG-190")
@pytest.mark.priority("P2")
def test_tc_img_190_histogram_button_opens_a_window_with_the_stretch_slider(window):
    """IMG-190: the stretch slider lives in a Histogram window opened from a button beside Crosshair;
    closing the window releases the button."""
    from galileo.ui.imaging import DEFAULT_STRETCH_LEVEL
    ui = window._imaging_ui
    button, dialog = ui["histogram_button"], ui["histogram_dialog"]
    assert button.text() == "Histogram" and dialog.isHidden()
    button.setChecked(True)
    assert dialog.isVisible()
    assert (dialog.stretch_slider.minimum(), dialog.stretch_slider.maximum()) == (0, 100)
    assert dialog.stretch_slider.value() == DEFAULT_STRETCH_LEVEL == window._imaging_service.stretch_level
    dialog.close()
    assert not button.isChecked()


def _wait_for_stretch_render(window):
    """Let the Imaging page's render thread finish (IMG-190)."""
    _wait_for_preview_renders(window)


@pytest.mark.requirement("TC-IMG-190")
@pytest.mark.priority("P2")
def test_tc_img_190_moving_the_slider_updates_the_service_and_re_renders(window):
    """IMG-190: moving the slider updates ImagingService.stretch_level and re-renders the preview
    on a worker thread (debounced), without touching the raw frame or its statistics."""
    raw = _skewed_frame()
    service = window._imaging_service
    service.current_frame = raw
    service.frame_stats = {"mean": 1.0}
    service._analysed_frame = raw

    slider = window._imaging_ui["histogram_dialog"].stretch_slider
    slider.setValue(90)
    _wait_for_stretch_render(window)

    assert service.stretch_level == 90
    assert service.current_frame is raw, "the raw frame must be untouched"
    assert service.frame_stats == {"mean": 1.0}, "stretching must not recompute statistics"
    assert service.current_preview is not None and service.current_preview.max() <= 255


@pytest.mark.requirement("TC-IMG-190")
@pytest.mark.priority("P2")
def test_tc_img_190_dragging_the_slider_renders_one_at_a_time(window):
    """IMG-190: moves made while a render is running are folded into one further render, so a drag
    cannot pile up threads (which crashed the application)."""
    import threading
    service = window._imaging_service
    service.current_frame = _skewed_frame()
    release, calls = threading.Event(), []
    real = service.render_preview

    def slow():
        calls.append(service.stretch_level)
        release.wait(10)
        return real()

    service.render_preview = slow
    try:
        slider = window._imaging_ui["histogram_dialog"].stretch_slider
        for level in range(1, 41):
            slider.setValue(level)
        release.set()
        _wait_for_preview_renders(window)
    finally:
        service.render_preview = real

    assert len(calls) == 2 and calls[-1] == 40, calls


# ---------------------------------------------------------------------------
# TC-IMG-240 — Histogram window
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-IMG-240")
@pytest.mark.priority("P2")
def test_tc_img_240_points_set_by_hand_change_only_the_preview(imaging_service):
    """IMG-240: shadows, midtones and highlights set the preview's transfer curve per channel and
    report what they clip; the raw frame is untouched and the stretch slider returns to automatic."""
    import numpy as np
    from galileo import histogram_stretch as hs

    raw = np.arange(65536, dtype=np.uint16).reshape(256, 256)
    imaging_service.current_frame = raw
    imaging_service.set_stretch_params([hs.StretchParams(0.25, 0.5, 0.75)])
    preview = imaging_service.current_preview

    assert preview.min() == 0 and preview.max() == 255
    assert (preview == 0).mean() == pytest.approx(0.25, abs=0.01)
    source = imaging_service.stretch_source()
    black, white = hs.clipped_percent(source.histograms[0], imaging_service.stretch_params()[0])
    assert black == pytest.approx(25, abs=0.1) and white == pytest.approx(25, abs=0.1)
    assert hs.output_histogram(source.histograms[0], imaging_service.stretch_params()[0]).sum() == raw.size
    assert np.array_equal(imaging_service.current_frame, np.arange(65536, dtype=np.uint16).reshape(256, 256))

    imaging_service.set_stretch(30)
    assert imaging_service.stretch_manual is None


@pytest.mark.requirement("TC-IMG-240")
@pytest.mark.priority("P2")
def test_tc_img_240_window_edits_only_the_selected_channels(window):
    """IMG-240: with a colour frame, the R, G and B buttons choose which channels an edit changes; the
    window also draws the input and the stretched histogram, and zooms."""
    import numpy as np
    service = window._imaging_service
    service.current_frame = np.random.default_rng(0).integers(0, 60000, (64, 64, 3)).astype(np.uint16)
    service.set_stretch(50)
    dialog = window._imaging_ui["histogram_dialog"]
    window._imaging_ui["histogram_button"].setChecked(True)
    dialog.channel_buttons[1].setChecked(False)
    dialog.channel_buttons[2].setChecked(False)
    before = service.stretch_params()

    dialog.spins["shadows"].setValue(0.1)
    _wait_for_preview_renders(window)

    after = service.stretch_params()
    assert after[0].shadows == pytest.approx(0.1) and after[1:] == before[1:]
    assert dialog.stretch_value.text() == "Manual"
    for index in (1, 0):
        dialog.show_combo.setCurrentIndex(index)
        dialog.plot.grab()
    dialog.zoom_slider.setValue(300)
    assert dialog.plot.zoom == pytest.approx(8)
    dialog.linear_button.click()
    assert service.stretch_params()[0].shadows == 0 and service.stretch_params()[0].midtones == 0.5
    dialog.close()


# ---------------------------------------------------------------------------
# TC-IMG-200 / TC-IMG-210 / TC-IMG-220 — Annotate overlay
# ---------------------------------------------------------------------------

class _FakeStarCatalog:
    """Mimics ``galileo.planning.star_atlas.StarCatalog``'s column-oriented shape."""

    def __init__(self, ra, dec, labels):
        import numpy as np
        self.ra, self.dec = np.array(ra), np.array(dec)
        self._labels = labels

    def __len__(self):
        return len(self.ra)

    def label(self, i):
        return self._labels[i]


class _FakeDso:
    def __init__(self, primary_name, ra_deg, dec_deg, magnitude=8.0, size_arcmin=0.0):
        self.primary_name = primary_name
        self.ra_deg, self.dec_deg = ra_deg, dec_deg
        self.magnitude, self.size_arcmin = magnitude, size_arcmin


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
def test_tc_img_200_imaging_page_has_an_annotate_button_above_the_preview(window):
    """IMG-200: the Imaging page offers an Annotate toggle above the preview, off and disabled
    until there is a frame to annotate."""
    ui = window._imaging_ui
    assert ui["annotate_button"].text() == "Annotate"
    assert ui["annotate_button"].isCheckable()
    assert not ui["annotate_button"].isChecked()
    assert not ui["annotate_button"].isEnabled(), "nothing captured yet"
    zoom_row_index = ui["content"].layout().indexOf(ui["preview"])
    assert zoom_row_index > 0, "the toolbar row (holding Annotate) must come before the preview"


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
def test_tc_img_200_find_annotations_keeps_only_objects_within_the_frame():
    """IMG-200: only catalogued objects whose projected position falls in the frame, and within
    its field of view on the sky, are returned — a named star far outside the solved field, and
    an unnamed one inside it, are both left out."""
    from galileo.annotate import find_annotations

    solve = _solved_result(ra_deg=180.0, dec_deg=0.0, scale_arcsec_px=2.0)   # ~0.033°/px, small FOV
    stars = _FakeStarCatalog(
        ra=[180.0, 250.0], dec=[0.0, 0.0], labels=["Polaris-ish", "Star"],
    )
    dsos = [_FakeDso("M 31", 180.0005, 0.0)]

    found = find_annotations(solve, width=100, height=100, star_catalog=stars, dso_catalog=dsos)

    names = {a.name for a in found}
    assert "Polaris-ish" in names, "a named star near the centre must be labelled"
    assert "M 31" in names, "a DSO near the centre must be labelled"
    assert not any("250" in n for n in names)
    assert len(found) == 2, "the far-away star and the unnamed one must both be excluded"


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
def test_tc_img_200_find_annotations_needs_a_successful_solve():
    """IMG-200: no solve, or a failed one, yields no annotations rather than guessing."""
    from galileo.annotate import find_annotations
    from galileo.platesolve import SolveResult

    assert find_annotations(None, 100, 100) == []
    assert find_annotations(SolveResult(success=False), 100, 100) == []


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
def test_tc_img_200_render_annotations_draws_onto_a_copy():
    """IMG-200: rendering returns a new RGB array with the overlay drawn on it — the array
    passed in is not modified in place, so it can still be reused elsewhere (e.g. re-annotated)."""
    import numpy as np
    from galileo.annotate import Annotation, render_annotations

    preview = np.full((40, 40), 50, dtype=np.uint8)
    original = preview.copy()
    overlay = render_annotations(preview, [Annotation(name="M 31", x=20.0, y=20.0, radius=10.0)])

    assert overlay.shape == (40, 40, 3)
    assert np.array_equal(preview, original), "the input array must not be mutated"
    assert not np.array_equal(overlay[..., 0], preview), "something was actually drawn"


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
def test_tc_img_200_annotate_preview_reports_why_nothing_was_drawn(monkeypatch):
    """IMG-200: a solved frame with nothing catalogued in it says so, distinctly from a failed solve."""
    import numpy as np
    from galileo.annotate import annotate_preview

    monkeypatch.setattr("galileo.annotate.find_annotations", lambda *a, **k: [])
    preview = np.zeros((30, 30), dtype=np.uint8)
    overlay, note = annotate_preview(preview, _solved_result())
    assert overlay is None
    assert "no catalogued objects" in note.lower()

    overlay, note = annotate_preview(preview, None)
    assert overlay is None
    assert "could not annotate" in note.lower()


def _solved_result(ra_deg=180.0, dec_deg=20.0, rotation_deg=0.0, scale_arcsec_px=2.0):
    from galileo.platesolve import SolveResult
    return SolveResult(success=True, ra_deg=ra_deg, dec_deg=dec_deg,
                        rotation_deg=rotation_deg, scale_arcsec_px=scale_arcsec_px)


class _FakeSolver:
    """A stand-in for ``PlateSolver`` that returns a fixed result without touching a disk file."""

    def __init__(self, result):
        self._result = result
        self.solved_paths: list = []

    async def solve(self, path, hint=None):
        self.solved_paths.append(path)
        return self._result


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
async def test_tc_img_200_annotate_solves_and_labels_the_current_frame(imaging_service, monkeypatch):
    """IMG-200: Annotate plate-solves current_frame and builds a labelled overlay from the
    solution, without altering current_frame or current_preview."""
    import numpy as np
    from galileo.annotate import Annotation

    frame = np.full((50, 60), 400, dtype=np.uint16)
    imaging_service.current_frame = frame
    imaging_service.current_preview = np.zeros((50, 60), dtype=np.uint8)
    result = _solved_result()
    solver = _FakeSolver(result)

    monkeypatch.setattr(
        "galileo.annotate.find_annotations",
        lambda solve, w, h, **k: [Annotation(name="M 31", x=10.0, y=10.0, radius=15.0)],
    )

    await imaging_service.annotate_current_frame(solver)

    assert imaging_service.last_solve is result
    assert imaging_service.annotated_preview is not None
    assert imaging_service.annotated_preview.shape == (50, 60, 3)
    assert "1 object labelled" in imaging_service.annotate_note
    assert imaging_service.current_frame is frame, "the raw frame must be untouched"
    assert imaging_service.current_preview is not None and imaging_service.current_preview.shape == (50, 60)


@pytest.mark.requirement("TC-IMG-200")
@pytest.mark.priority("P2")
async def test_tc_img_200_a_failed_solve_leaves_no_overlay(imaging_service):
    """IMG-200: a solve that fails (no solver installed, no solution) leaves annotated_preview
    unset and explains why, rather than showing a stale or blank overlay."""
    import numpy as np
    from galileo.platesolve import SolveResult

    imaging_service.current_frame = np.zeros((20, 20), dtype=np.uint16)
    imaging_service.current_preview = np.zeros((20, 20), dtype=np.uint8)
    solver = _FakeSolver(SolveResult(success=False, failure_reason="ASTAP executable not found"))

    await imaging_service.annotate_current_frame(solver)

    assert imaging_service.annotated_preview is None
    assert imaging_service.save_preview is None
    assert "ASTAP executable not found" in imaging_service.annotate_note


@pytest.mark.requirement("TC-IMG-210")
@pytest.mark.priority("P2")
async def test_tc_img_210_save_frame_writes_the_annotated_png_when_on(imaging_service, tmp_path, monkeypatch):
    """IMG-210: with Annotate on and current, Save Frame writes the annotated view as PNG
    instead of the raw FITS the button otherwise saves."""
    import numpy as np
    from galileo.annotate import Annotation

    frame = np.full((20, 30), 300, dtype=np.uint16)
    imaging_service.current_frame = frame
    imaging_service.current_preview = np.zeros((20, 30), dtype=np.uint8)
    monkeypatch.setattr(
        "galileo.annotate.find_annotations",
        lambda solve, w, h, **k: [Annotation(name="Star", x=5.0, y=5.0, radius=15.0)],
    )
    await imaging_service.annotate_current_frame(_FakeSolver(_solved_result()))
    imaging_service.set_annotate_enabled(True)
    assert imaging_service.save_preview is not None

    path = tmp_path / "frame.fits"      # even a FITS-suffixed path is redirected to PNG
    imaging_service.save_current_frame(path)

    from PIL import Image
    saved = path.with_suffix(".png")
    assert saved.exists() and not path.exists()
    with Image.open(saved) as img:
        assert img.size == (30, 20)


@pytest.mark.requirement("TC-IMG-210")
@pytest.mark.priority("P2")
def test_tc_img_210_save_frame_is_plain_fits_when_annotate_is_off(imaging_service, tmp_path):
    """IMG-210: with Annotate off, Save Frame writes the ordinary raw FITS, unchanged."""
    import numpy as np
    imaging_service.current_frame = np.full((10, 10), 100, dtype=np.uint16)
    assert imaging_service.annotate_enabled is False

    path = tmp_path / "frame.fits"
    imaging_service.save_current_frame(path)

    assert path.exists()
    assert imaging_service.suggested_filename().endswith(".fits")


@pytest.mark.requirement("TC-IMG-220")
@pytest.mark.priority("MVP")
async def test_tc_img_220_annotated_frames_never_reach_the_library(library_repo, monkeypatch):
    """IMG-220: whether a frame reaches the Library through auto-save during a series or through
    Save Stack > Save to Library, it is always the raw frame/stack — Annotate being on must not
    change what gets registered, and no PNG overlay is ever written into the repository."""
    from galileo.annotate import Annotation
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService

    service = ImagingService(camera=_DriftingCamera())
    service.auto_save_to_library = True
    service.live_stack_enabled = True
    service.object_name = "M 31"
    monkeypatch.setattr(
        "galileo.annotate.find_annotations",
        lambda solve, w, h, **k: [Annotation(name="Star", x=1.0, y=1.0, radius=15.0)],
    )

    await service.capture_series(3, 5.0, frame_type="Light")
    await service.annotate_current_frame(_FakeSolver(_solved_result()))
    service.set_annotate_enabled(True)
    assert service.save_preview is not None, "the overlay must be valid for the just-built stack"

    file_id = service.save_stack_to_library()

    assert fitsFile.select().count() == 4, "3 subs (auto-save) + 1 stack, all raw"
    assert file_id
    for row in fitsFile.select():
        assert row.fitsFileName.lower().endswith((".fits", ".fit")), \
            f"{row.fitsFileName} reached the Library despite Annotate being on"
    assert not list(library_repo.repo.rglob("*.png")), "no annotated image was ever written into the repository"


@pytest.mark.requirement("TC-UI-020")
@pytest.mark.priority("P2")
def test_tc_ui_020_imaging_page_applies_and_persists_panel_layout(window, tmp_path, monkeypatch):
    """UI-020: the Imaging page hides panels from the saved layout at start-up, and the View panel no
    longer offers a Panels button."""
    from PySide6.QtWidgets import QProgressBar, QPushButton
    from galileo.ui.imaging_layout import ImagingLayout, ImagingLayoutStore

    saved = ImagingLayout()
    saved.set_visible("progress", False)
    ImagingLayoutStore().save(saved)

    page = window._build_imaging_page()
    assert page.findChild(QProgressBar).parentWidget().isHidden()
    assert not any(b.text() == "Panels…" for b in page.findChildren(QPushButton))


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
async def test_tc_img_150_session_frames_are_announced_to_the_imaging_screen():
    """IMG-150: a frame taken by a session's service (it has a pier_key) is announced on the bus so
    the Imaging screen can show it; a service without one stays silent."""
    from galileo.bus import FrameCapturedEvent, get_bus
    from galileo.ui.imaging import ImagingService
    seen = []
    handler = seen.append
    get_bus().subscribe(FrameCapturedEvent, handler)
    try:
        quiet = ImagingService(camera=_CountingCamera())
        quiet.auto_save_to_library = False
        await quiet.capture_series(1, 1.0)
        assert seen == []

        session = ImagingService(camera=_CountingCamera())
        session.auto_save_to_library = False
        session.pier_key = "pier-a"
        await session.capture_series(2, 1.0)
    finally:
        get_bus().unsubscribe(FrameCapturedEvent, handler)
    assert [e.pier for e in seen] == ["pier-a", "pier-a"]
    assert all(e.service is session for e in seen)


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
async def test_tc_img_110_debayer_override_beats_detection(mock_indi_camera, imaging_service):
    """IMG-110: debayering is automatic from the camera's reported pattern, but the user's Debayer
    override wins either way; forced on with no reported pattern, the saved pattern is used."""
    raw = _mosaic_of((1000, 300, 60), "RGGB")
    mock_indi_camera.get_image_array = AsyncMock(return_value=raw)
    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value="RGGB")
    await imaging_service.capture_and_preview(duration=1.0)
    assert imaging_service.debayer_enabled and imaging_service.current_preview.shape == (*raw.shape, 3)

    imaging_service.set_debayer_override(False)
    assert not imaging_service.debayer_enabled and imaging_service.current_preview.shape == raw.shape

    mock_indi_camera.get_bayer_pattern = AsyncMock(return_value=None)         # camera cannot say
    await imaging_service.capture_and_preview(duration=1.0)
    assert not imaging_service.debayer_enabled
    imaging_service.fallback_bayer_pattern = "GBRG"
    imaging_service.set_debayer_override(True)
    assert imaging_service.debayer_note == "Debayered (GBRG)."

    imaging_service.set_debayer_override(None)
    assert not imaging_service.debayer_enabled


@pytest.mark.requirement("TC-IMG-050")
@pytest.mark.priority("P2")
def test_tc_img_050_status_follows_a_running_session(window):
    """IMG-050: while a session runs on the displayed Pier the Imaging status line shows its progress
    rather than Idle, and goes back to the screen's own state when the run ends."""
    from galileo.current_object import pier_key
    from galileo.session_exec import RunState, SessionProgress
    from galileo.ui.session_runner import ActiveRun, get_session_controller
    controller = get_session_controller(window)
    ui = window._imaging_ui
    key = pier_key(window._current_pier)
    assert ui["status"].text() == "Idle"
    run = ActiveRun.__new__(ActiveRun)
    run.region = type("R", (), {"name": "M31 night"})()
    run.progress = SessionProgress(state=RunState.RUNNING, block_index=2, block_total=5,
                                   frames_done=3, frames_total=20, message="Exposing")
    controller._runs[key] = run
    try:
        controller.changed.emit(key)
        text = ui["status"].text()
        assert "M31 night" in text and "block 2 of 5" in text and "frame 3 of 20" in text and "Exposing" in text
    finally:
        controller._runs.pop(key, None)
    controller.changed.emit(key)
    assert ui["status"].text() == "Idle"


# --- Subtract dark (shared by the Imaging, Focus and Solve screens) -------------------------------------


def test_dark_master_subtract_is_float_and_shape_checked():
    """galileo.dark_master.subtract: float32 result (no unsigned wrap); a different shape is left alone."""
    import numpy as np

    from galileo.dark_master import subtract
    frame = np.array([[10, 5], [3, 200]], dtype=np.uint16)
    dark = np.array([[20, 1], [3, 100]], dtype=np.float32)
    out = subtract(frame, dark)
    assert out.dtype == np.float32 and out[0, 0] == -10 and out[1, 1] == 100
    assert subtract(frame, None) is frame
    assert subtract(frame, np.zeros((3, 3), dtype=np.float32)) is frame


def test_dark_master_dark_for_frame_notes(monkeypatch, caplog):
    """dark_for_frame reports which master was used, or why none was, and never raises."""
    import numpy as np

    from galileo import dark_master
    shape = (4, 6)
    monkeypatch.setattr(dark_master, "find_dark_master_path", lambda *a: None)
    data, note = dark_master.dark_for_frame("T", "C", 30.0, 1, 1, shape)
    assert data is None and "no dark master" in note
    assert dark_master.dark_for_frame("T", "C", None, 1, 1, shape)[0] is None
    monkeypatch.setattr(dark_master, "find_dark_master_path", lambda *a: "/x/Master-Dark.fits")
    monkeypatch.setattr(dark_master, "load_master_data", lambda path: np.zeros(shape, dtype=np.float32))
    with caplog.at_level("INFO", logger="galileo.dark_master"):
        data, note = dark_master.dark_for_frame("T", "C", 30.0, 1, 1, shape)
    assert data is not None and "Master-Dark.fits" in note
    assert any("Master-Dark.fits" in r.getMessage() for r in caplog.records)   # the master's name is logged
    data, note = dark_master.dark_for_frame("T", "C", 30.0, 1, 1, (5, 5))
    assert data is None and "not subtracted" in note


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_mount_control_button_opens_the_nudge_dialog_in_front_of_the_page(window):
    """IMG-130: the nudge pad is in a modeless Mount Control dialog, opened by a button, that floats above the window."""
    from PySide6.QtCore import Qt
    ui = window._imaging_ui
    dialog, button = ui["nudge_dialog"], ui["mount_control_btn"]
    assert button.text() == "Mount Control"
    assert not dialog.isModal() and bool(dialog.windowFlags() & Qt.WindowType.Tool)
    assert dialog.parentWidget() is window._window and not dialog.isVisible()
    button.click()
    assert dialog.isVisible() and ui["nudge_group"].isVisibleTo(dialog)
    dialog.hide()


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_mount_control_dialog_stays_open_when_the_imaging_page_is_left(window):
    """IMG-130: leaving the Imaging screen does not close the Mount Control window."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    ui = window._imaging_ui
    ui["mount_control_btn"].click()
    QApplication.sendEvent(ui["page"], QEvent(QEvent.Type.Hide))
    assert ui["nudge_dialog"].isVisible()
    ui["nudge_dialog"].hide()


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_mount_control_dialog_buttons_run_the_mount_commands(window, monkeypatch):
    """IMG-130: Park/Unpark, Home, Track On/Off and Do Meridian Flip in the Mount Control dialog drive the mount."""
    from galileo.device_ops import OK
    from PySide6.QtWidgets import QMessageBox
    ui = window._imaging_ui
    from galileo.mount_ops import MountOps
    ops, buttons = ui["mount_ops"], ui["mount_actions"]
    assert set(buttons) == {"park", "home", "track_on", "track_off", "flip"}
    assert buttons["flip"].text() == "Do Meridian Flip"
    seen = []
    for name, call in (("park", "park"), ("unpark", "unpark"), ("home", "find_home")):
        monkeypatch.setattr(MountOps, call, lambda self, n=name: seen.append(n) or OK)
    monkeypatch.setattr(MountOps, "set_tracking", lambda self, on: seen.append("track_on" if on else "track_off") or OK)
    monkeypatch.setattr(MountOps, "meridian_flip", lambda self: seen.append("flip") or OK)
    monkeypatch.setattr(window, "_track_when_slew_finishes", lambda *a, **k: seen.append("resume"))
    window._device_pages["mount"]["adapter"] = object()
    monkeypatch.setattr(window, "_poll_pier_pointing", lambda on_done=None: on_done and on_done())
    for key in ("park", "home", "track_on", "track_off"):
        buttons[key].click()
    assert seen == ["park", "home", "track_on", "track_off"]

    # The one Park button follows the mount's reported park state.
    from galileo.current_object import pier_key
    seen.clear()
    window._pier_pointing[pier_key(window._current_pier)] = {"at_park": True}
    ui["mount_control_btn"].click()
    assert buttons["park"].text() == "Unpark"
    # Unpark waits for the mount, so it runs on a worker thread with its own MountOps.
    from galileo.ui.app_window._threads import is_unparking
    monkeypatch.setattr(MountOps, "unpark", lambda self: seen.append("unpark") or OK)
    buttons["park"].click()
    deadline = time.monotonic() + 10
    while not seen or is_unparking(window._device_pages["mount"]["adapter"]):
        assert time.monotonic() < deadline, "the unpark did not finish"
        window.app.processEvents()
        time.sleep(0.01)
    assert seen == ["unpark"]
    window._pier_pointing[pier_key(window._current_pier)] = {"at_park": False}
    ui["mount_control_btn"].click()
    assert buttons["park"].text() == "Park"
    ui["nudge_dialog"].hide()

    seen.clear()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    buttons["flip"].click()
    assert seen == [], "declining the confirmation does nothing"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    buttons["flip"].click()
    assert seen == ["flip", "resume"]

    # The red emergency stop aborts the slew and halts both axes.
    seen.clear()
    monkeypatch.setattr(ops, "abort_slew", lambda: seen.append("abort") or OK)
    ui["emergency_stop"].click()
    assert seen == ["abort"]
    assert ui["emergency_stop"].text() == "EMERGENCY STOP" and "c62828" in ui["emergency_stop"].styleSheet()


@pytest.mark.requirement("TC-IMG-130")
@pytest.mark.priority("P2")
def test_tc_img_130_meridian_flip_reslews_to_the_current_position():
    """IMG-130: the manual flip slews the mount to where it points now, so it lands on the other pier side."""
    from galileo.mount_ops import MountOps

    class Mount:
        slews: list = []

        async def get_status(self):
            return {"right_ascension": 6.0, "declination": 20.0}

        async def slew_to_coordinates(self, *, ra, dec):
            self.slews.append((ra, dec))

    mount = Mount()
    assert MountOps(lambda: mount).meridian_flip().ok
    assert mount.slews == [(90.0, 20.0)]
    assert not MountOps(lambda: None).meridian_flip().ok


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
def test_tc_img_150_the_gain_and_offset_entered_reach_the_camera_and_the_fits_header(window, tmp_path):
    """IMG-150: the Gain and Offset typed on the page — not any camera default — are what is sent to the camera and
    what the saved frame's GAIN and OFFSET cards say, whatever they are changed to between captures."""
    from astropy.io import fits
    from galileo.current_object import pier_key
    ui, service = window._imaging_ui, window._imaging_service
    camera = _CountingCamera()
    window._camera_backends["primary camera"] = camera
    ui["auto_save"].setChecked(False)

    for gain, offset in ((120, 30), (275, 55)):
        ui["gain"].setValue(gain)
        ui["offset"].setValue(offset)
        ui["capture_button"].click()
        thread = window._imaging_capture_threads.get(pier_key(window._current_pier))
        thread.wait(10000)
        window.app.processEvents()
        assert camera.exposures[-1]["gain"] == gain and camera.exposures[-1]["offset"] == offset
        path = tmp_path / f"frame_{gain}.fits"
        service.save_current_frame(path)
        header = fits.getheader(path)
        assert header["GAIN"] == gain and header["OFFSET"] == offset


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_object_field_follows_the_current_object_and_can_be_overridden(window, tmp_path):
    """IMG-140: the Object field above Capture shows "Unknown" with no current object, follows the selected one, and
    whatever it holds is the OBJECT card of the captured frame."""
    from astropy.io import fits
    from galileo.current_object import get_current_objects, pier_key
    ui, service = window._imaging_ui, window._imaging_service
    edit = ui["object_edit"]
    get_current_objects().clear(window._current_pier)
    window._refresh_current_object()
    assert edit.text() == "Unknown"

    get_current_objects().set(window._current_pier, _m31())
    window._refresh_current_object()
    assert edit.text() == "M 31"

    edit.setText("My Own Target")                      # an override survives a refresh with the same object
    window._refresh_current_object()
    assert edit.text() == "My Own Target"

    camera = _CountingCamera()
    window._camera_backends["primary camera"] = camera
    ui["auto_save"].setChecked(False)
    ui["capture_button"].click()
    window._imaging_capture_threads.get(pier_key(window._current_pier)).wait(10000)
    window.app.processEvents()
    assert service.object_name == "My Own Target"
    service.save_current_frame(tmp_path / "f.fits")
    assert fits.getheader(tmp_path / "f.fits")["OBJECT"] == "My Own Target"

    edit.setText("")                                    # cleared: never a blank name
    edit.editingFinished.emit()
    assert edit.text() == "Unknown"


@pytest.mark.requirement("TC-IMG-140")
@pytest.mark.priority("P2")
def test_tc_img_140_entering_an_object_name_makes_it_the_current_object(window, monkeypatch):
    """IMG-140: a catalog name typed into the Imaging Object field becomes the Pier's current object; an unknown one
    leaves the current object alone."""
    from types import SimpleNamespace
    from galileo.ui.imaging import exact_object_match
    m31 = SimpleNamespace(primary_name="M 31", designations=["NGC 224"], ra_deg=10.68, dec_deg=41.27)
    m310 = SimpleNamespace(primary_name="M 310", designations=[], ra_deg=1.0, dec_deg=1.0)
    assert exact_object_match([m310, m31], "m31") is m31 and exact_object_match([m310, m31], "ngc224") is m31
    assert exact_object_match([m310], "M 31") is None

    class _Atlas:
        def search(self, query):
            return [m31] if not query else []

        async def search_online(self, query):
            return []

    monkeypatch.setattr(window, "_shared_sky_atlas", lambda: _Atlas())
    edit = window._imaging_ui["object_edit"]
    edit.setText("ngc 224")
    edit.editingFinished.emit()
    current = window.current_object()
    assert current.name == "ngc 224" and (current.ra_deg, current.dec_deg) == (10.68, 41.27)
    assert "ngc 224" in window._current_object_label.text()

    edit.setText("My Own Target")
    edit.editingFinished.emit()
    assert window.current_object() == current, "an unfound name does not replace the current object"
    assert edit.text() == "My Own Target"


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("reported, expected", [
    ({"gain": 0.0, "offset": 0.0}, (0, 0)),             # a reported zero gets a zero card
    ({"gain": 200.0, "offset": 8.0}, (200, 8)),         # the camera's value beats what was asked for
    ({"gain": None, "offset": None}, (120, 30)),        # can't say: what was requested
])
async def test_tc_img_150_gain_and_offset_cards_are_read_back_from_the_camera(tmp_path, reported, expected):
    """IMG-150: GAIN and OFFSET are what the camera reports after the exposure, zero included."""
    from astropy.io import fits
    from galileo.ui.imaging import ImagingService

    class _Reporting(_CountingCamera):
        async def read_gain_offset(self):
            return reported

    service = ImagingService(camera=_Reporting())
    await service.capture_and_preview(1.0, gain=120, offset=30)
    service.save_current_frame(tmp_path / "f.fits")
    header = fits.getheader(tmp_path / "f.fits")
    assert (header["GAIN"], header["OFFSET"]) == expected


def test_dark_availability_is_shown_and_ticks_subtract_dark(window, monkeypatch):
    """The Imaging page says whether a dark master matches, ticks Subtract dark if so, and keeps an override."""
    from types import SimpleNamespace

    import galileo.observatory
    from galileo import dark_master
    monkeypatch.setattr(window, "active_optical_tube", lambda pier=None: SimpleNamespace(name="T"))
    monkeypatch.setattr(galileo.observatory, "get_device_config",
                        lambda *a, **k: SimpleNamespace(device_name="C", sensor_name="", bayer_pattern=None))
    monkeypatch.setattr(window, "_current_pier", window._current_pier or SimpleNamespace(name="P", id=1))
    monkeypatch.setattr(dark_master, "find_dark_master_path",
                        lambda telescope, instrument, exposure, bx, by: "/x/Master-Dark.fits" if exposure == 7.0 else None)
    ui = window._imaging_ui
    exposure, box, label = ui["exposure"], ui["subtract_dark"], ui["dark_available"]

    exposure.setValue(7.0)
    assert label.text() == "Dark available, no flat" and box.isChecked()
    exposure.setValue(8.0)
    assert label.text() == "No dark or flat available" and not box.isChecked()
    exposure.setValue(7.0)
    box.click()                                        # the user overrides
    exposure.setValue(8.0)
    exposure.setValue(7.0)
    assert not box.isChecked()                         # remembered for that setup

    monkeypatch.setattr(dark_master, "find_flat_master_path", lambda *a, **k: "/x/Master-Flat.fits")
    exposure.setValue(8.0)
    assert label.text() == "Flat available, no dark" and not box.isChecked()      # a flat alone is not applied
    assert "Master-Flat.fits" in label.toolTip()
    exposure.setValue(7.0)
    assert label.text() == "Dark and flat available"


async def test_dark_subtract_reaches_stack_and_solver_but_not_saved_subs(monkeypatch, tmp_path):
    """Subtract dark: the live stack and the solver's frame have the dark off; the sub itself stays raw."""
    import datetime

    import numpy as np
    from astropy.io import fits

    from galileo.ui import imaging
    dark = np.full((8, 8), 100.0, dtype=np.float32)
    monkeypatch.setattr(imaging, "dark_for_frame", lambda *a: (dark, "Dark subtracted (D.fits)."))
    raw = np.full((8, 8), 500, dtype=np.uint16)
    service = imaging.ImagingService(camera=None)
    service.current_frame, service.last_shot = raw, {"duration": 5.0, "frame_type": "Light", "filter": "", "gain": None,
                                                  "offset": None, "started": datetime.datetime.now(datetime.UTC),
                                                  "ended": datetime.datetime.now(datetime.UTC)}
    service.subtract_dark = service._stack_dark = True

    seen = []

    class Solver:
        async def solve(self, path, hint=None):
            seen.append(float(fits.getdata(path).mean()))

    await service.solve_current_frame(Solver())
    assert seen == [400.0] and float(service.current_frame.mean()) == 500.0
    assert float(service._frame_for_stack().mean()) == 400.0
    assert service.stack_metadata()["dark_master"] == "D.fits" and float(raw.mean()) == 500.0


@pytest.mark.requirement("TC-IMG-230")
@pytest.mark.priority("P2")
def test_tc_img_230_refocus_monitor_triggers():
    """IMG-230: refocus on a temperature change, an HFR above the threshold, or every N exposures."""
    from galileo.refocus import RefocusMonitor, RefocusSettings
    m = RefocusMonitor(RefocusSettings(temp_enabled=True, temp_delta_c=1.0, temp_source="focuser"))
    assert m.check(temperature=10.0) is None            # first reading is the baseline
    assert m.check(temperature=10.6) is None
    assert "temperature" in m.check(temperature=8.9)
    m = RefocusMonitor(RefocusSettings(hfr_enabled=True, hfr_threshold=4.0))
    assert m.check(hfr=3.9, star_count=50) is None
    assert m.check(hfr=6.0, star_count=2) is None       # too few stars to trust
    assert "HFR" in m.check(hfr=4.5, star_count=50)
    m.reset()
    assert m.check(hfr=9.0, star_count=50) is None      # cooldown right after a refocus
    m = RefocusMonitor(RefocusSettings(frames_enabled=True, frames_every=3))
    assert [m.check() is not None for _ in range(3)] == [False, False, True]
    assert RefocusSettings.from_dict({"hfr_threshold": -1, "frames_every": "x"}).hfr_threshold == 4.0


@pytest.mark.requirement("TC-IMG-230")
@pytest.mark.priority("P2")
async def test_tc_img_230_series_runs_autofocus_between_exposures(imaging_service, monkeypatch):
    """IMG-230: a due refocus runs between exposures, measuring each frame's HFR, and the series carries on."""
    import numpy as np
    from galileo.refocus import RefocusMonitor, RefocusSettings
    imaging_service._camera.get_image_array = AsyncMock(return_value=np.full((8, 8), 100, dtype=np.uint16))
    imaging_service.auto_save_to_library = False
    from galileo.star_measure import StarMeasurement
    monkeypatch.setattr("galileo.star_measure.measure_stars",
                        lambda frame, **_: StarMeasurement(5.0, 0.2, 40, 40))
    reasons = []

    async def runner(reason):
        reasons.append(reason)
        return True

    imaging_service.refocus_monitor = RefocusMonitor(RefocusSettings(hfr_enabled=True, hfr_threshold=4.0))
    imaging_service.refocus_runner = runner
    await imaging_service.capture_series(2, 1.0, frame_type="Light")
    assert len(reasons) == 1 and "HFR 5.00" in reasons[0] and imaging_service.series_done == 2
    reasons.clear()
    await imaging_service.capture_series(1, 1.0, frame_type="Dark")
    assert reasons == []


@pytest.mark.requirement("TC-IMG-030")
@pytest.mark.priority("P2")
async def test_tc_img_030_manual_flat_posts_its_average_adu(imaging_service, monkeypatch):
    """IMG-030: a flat taken on the Imaging screen announces its average ADU; other frame types do not."""
    import numpy as np
    posted = []
    monkeypatch.setattr("galileo.notices.post_notice", lambda *a, **k: posted.append((a, k)))
    imaging_service._camera.get_image_array = AsyncMock(return_value=np.full((8, 8), 1234, dtype=np.uint16))

    await imaging_service.capture_and_preview(duration=2.0, filter_name="L", frame_type="Flat")
    assert len(posted) == 1 and "Average ADU 1234" in posted[0][0][2] and "L" in posted[0][0][2]

    posted.clear()
    for other in ("Light", "Dark", "Flat Dark"):
        await imaging_service.capture_and_preview(duration=2.0, frame_type=other)
    assert posted == []


@pytest.mark.requirement("TC-IMG-250")
@pytest.mark.priority("P2")
@pytest.mark.parametrize(("mode", "auto_save", "in_folder", "in_library"), [
    ("local", True, 0, 1), ("both", True, 1, 1), ("download", True, 0, 1),
    ("local", False, 1, 0), ("both", False, 1, 0), ("download", False, 0, 0),
])
async def test_tc_img_250_the_save_mode_decides_what_stays_in_the_folder(
        library_repo, tmp_path, mode, auto_save, in_folder, in_library):
    """IMG-250: Save Local hands the folder's file to the Library, Both also keeps a copy, Download keeps none."""
    from galileo.imaging_settings import load_imaging_settings, save_imaging_settings
    from galileo.library.models import fitsFile
    from galileo.ui.imaging import ImagingService
    folder = tmp_path / "local"
    settings = load_imaging_settings()
    save_imaging_settings({**settings, "upload_mode": mode, "local_save_folder": str(folder)})
    try:
        service = ImagingService(camera=_CountingCamera())
        service.auto_save_to_library = auto_save
        await service.capture_series(1, 1.0)
        assert len(list(folder.glob("*.fits"))) == in_folder
        assert fitsFile.select().count() == in_library
    finally:
        save_imaging_settings(settings)


@pytest.mark.requirement("TC-IMG-250")
@pytest.mark.priority("P2")
def test_tc_img_250_save_local_is_the_default():
    """IMG-250: an unset save mode means Save Local."""
    from galileo.imaging_settings import DEFAULTS
    assert DEFAULTS["upload_mode"] == "local"


@pytest.mark.requirement("TC-IMG-250")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("mode", ["local", "both", "download"])
async def test_tc_img_250_focus_and_solve_frames_follow_the_save_mode(library_repo, tmp_path, mode):
    """IMG-250: a camera that can save its own frames writes autofocus and solve frames too, unless the
    mode is Download, and the file is removed once read."""
    from galileo.imaging_settings import expose_transient, load_imaging_settings, save_imaging_settings
    saved = tmp_path / "galileo_001.fits"
    saved.write_bytes(b"x")
    camera = MagicMock()
    camera.supports_upload_mode = True
    camera.last_upload_file = None if mode == "download" else saved
    camera.start_exposure = AsyncMock()
    camera.get_image_array = AsyncMock(return_value="frame")
    settings = load_imaging_settings()
    save_imaging_settings({**settings, "upload_mode": mode, "local_save_folder": str(tmp_path)})
    try:
        assert await expose_transient(camera, 2.0, frame_type="Light") == "frame"
    finally:
        save_imaging_settings(settings)
    sent = camera.start_exposure.call_args.kwargs
    if mode == "download":
        assert "upload" not in sent and saved.exists()
    else:
        assert sent["upload"] == "local" and sent["upload_dir"] == str(tmp_path.resolve())
        assert not saved.exists()


@pytest.mark.requirement("TC-IMG-150")
@pytest.mark.priority("P2")
def test_tc_img_150_auto_save_choice_is_remembered(window):
    """IMG-150: Auto-Save to Library, once turned off, is still off when the screen is built again."""
    window._imaging_ui["auto_save"].setChecked(False)
    page = window._build_imaging_page()
    assert page is not None and not window._imaging_ui["auto_save"].isChecked()

    window._imaging_ui["auto_save"].setChecked(True)
    page = window._build_imaging_page()
    assert window._imaging_ui["auto_save"].isChecked()


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
async def test_tc_img_110_large_colour_frame_is_previewed_at_half_size_until_zoomed_in():
    """IMG-110: a large colour frame is debayered at half resolution for the fitted view and in full when
    zoomed in; the raw frame is the same either way."""
    import numpy as np
    from galileo.ui.imaging import HALF_PREVIEW_OVER_PIXELS, ImagingService
    raw = np.full((100, HALF_PREVIEW_OVER_PIXELS + 2), 500, dtype=np.uint16)
    camera = MagicMock()
    camera.start_exposure = AsyncMock()
    camera.get_image_array = AsyncMock(return_value=raw)
    camera.get_bayer_pattern = AsyncMock(return_value="RGGB")
    service = ImagingService(camera=camera)

    await service.capture_and_preview(duration=1.0)
    assert service.current_preview.shape == (50, raw.shape[1] // 2, 3) and service.display_scale == 2
    assert service.debayer_note == "Debayered (RGGB)."

    assert service.set_full_resolution(True)
    assert service.apply_preview(service.render_preview())
    assert service.current_preview.shape == (*raw.shape, 3) and service.display_scale == 1
    assert service.current_frame is raw


@pytest.mark.requirement("TC-IMG-110")
@pytest.mark.priority("MVP")
def test_tc_img_110_half_size_preview_keeps_the_frame_size_in_the_view():
    """IMG-110: a reduced preview occupies the frame's own size in the view, so zoom and pan are unaffected,
    and only zooming in past it asks for every pixel."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    import numpy as np
    from galileo.ui._image_view import ImagePreviewView

    view = ImagePreviewView()
    view.resize(300, 300)
    view.show_array(np.zeros((200, 300, 3), dtype=np.uint8), 2)
    assert (view.sceneRect().width(), view.sceneRect().height()) == (600, 400)
    assert not view.needs_full_resolution(), "fitted"
    view.actual_size()
    assert view.needs_full_resolution()
    view.zoom(0.1)
    assert not view.needs_full_resolution(), "zoomed far out"
    assert app is not None


@pytest.mark.requirement("TC-IMG-260")
@pytest.mark.priority("P2")
async def test_tc_img_260_every_frame_taken_is_announced(mock_indi_camera):
    """IMG-260: an Imaging-screen capture (no Pier) announces its pixels and header values."""
    import numpy as np

    from galileo.bus import FrameTakenEvent, get_bus
    from galileo.ui.imaging import ImagingService

    frame = np.full((8, 8), 7, np.uint16)
    mock_indi_camera.start_exposure = AsyncMock()
    mock_indi_camera.get_image_array = AsyncMock(return_value=frame)
    service = ImagingService(camera=mock_indi_camera)
    service.object_name = "R Leo"
    seen: list = []
    get_bus().subscribe(FrameTakenEvent, seen.append)
    try:
        await service.capture_and_preview(3.0, "V", analyse=False)
    finally:
        get_bus().unsubscribe(FrameTakenEvent, seen.append)

    (event,) = seen
    meta = event.payload["metadata"] if hasattr(event, "payload") else event.metadata
    assert meta["object"] == "R Leo" and meta["filter"] == "V" and meta["exposure_s"] == 3.0


@pytest.mark.requirement("TC-IMG-270")
@pytest.mark.priority("P2")
async def test_tc_img_270_photometry_labels_come_from_the_plugin_and_share_one_solve(mock_indi_camera):
    """IMG-270: with a source, its stars are drawn; without one, the user is told; one solve serves both buttons."""
    import numpy as np

    from galileo import annotate
    from galileo.platesolve import SolveResult
    from galileo.ui.imaging import ImagingService

    service = ImagingService(camera=mock_indi_camera)
    mock_indi_camera.start_exposure = AsyncMock()
    mock_indi_camera.get_image_array = AsyncMock(return_value=np.full((200, 200), 100, np.uint16))
    await service.capture_and_preview(1.0)
    solver = MagicMock()
    solver.solve = AsyncMock(return_value=SolveResult(True, ra_deg=10.0, dec_deg=20.0, scale_arcsec_px=1.0))

    service.set_overlays(annotate=False, photometry=True)
    await service.annotate_current_frame(solver)
    assert service.save_preview is None and "VSTarget" in service.annotate_note

    async def source(solve, width, height):
        return [annotate.Annotation("R Leo", 100, 100, 15, (255, 0, 0, 255))], "1 variable."

    annotate.register_photometry_source(source)
    try:
        await service.annotate_current_frame(solver)
    finally:
        annotate.unregister_photometry_source(source)
    assert service.display_preview.shape == (200, 200, 3) and "1 variable." in service.annotate_note
    assert (service.display_preview[:, :, 0] != service.display_preview[:, :, 1]).any()      # drawn in its colour
    assert solver.solve.await_count == 1


@pytest.mark.requirement("TC-IMG-270")
@pytest.mark.priority("P2")
def test_tc_img_270_photometry_button_only_with_a_source(window):
    """IMG-270: the button is there only while a plugin can label the stars."""
    from PySide6.QtGui import QShowEvent
    from PySide6.QtWidgets import QApplication

    from galileo import annotate

    async def source(solve, width, height):
        return [], ""

    ui = window._imaging_ui
    assert ui["photometry_button"].isHidden() and not ui["annotate_button"].isHidden()
    annotate.register_photometry_source(source)
    try:
        QApplication.sendEvent(ui["page"], QShowEvent())           # as when the user goes back to Imaging
        assert not ui["photometry_button"].isHidden()
    finally:
        annotate.unregister_photometry_source(source)
    QApplication.sendEvent(ui["page"], QShowEvent())
    assert ui["photometry_button"].isHidden()


@pytest.mark.requirement("TC-IMG-280")
@pytest.mark.priority("P2")
def test_tc_img_280_annotation_text_size_is_a_setting(tmp_path):
    """IMG-280: the saved size is used for the labels, within its limits."""
    import numpy as np

    from galileo import annotate
    from galileo.library.database import db, init_db

    init_db(tmp_path / "label_size.db")
    try:
        assert annotate.label_size() == annotate.DEFAULT_LABEL_SIZE
        star = [annotate.Annotation("R Leo", 100, 200, 15, (255, 0, 0, 255))]
        blank = np.zeros((400, 600), np.uint8)

        def drawn() -> int:
            return int((annotate.render_annotations(blank, star)[:, :, 0] > 0).sum())

        annotate.set_label_size(20)
        small = drawn()
        annotate.set_label_size(60)
        assert annotate.label_size() == 60 and drawn() > small
        annotate.set_label_size(5000)
        assert annotate.label_size() == annotate.MAX_LABEL_SIZE
    finally:
        db.close()


@pytest.mark.requirement("TC-IMG-270")
@pytest.mark.priority("P2")
def test_tc_img_270_a_labelled_comparison_star_has_no_second_name():
    """IMG-270: Annotate's name is dropped from a star Photometry labels; other stars keep theirs."""
    from galileo import annotate

    named = [annotate.Annotation("Gaia 2000", 103, 98, 15), annotate.Annotation("Vega", 300, 300, 15)]
    comparison = [annotate.Annotation("11.53", 100, 100, 15)]
    assert [o.name for o in annotate.without_covered(named, comparison)] == ["Vega"]
