# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""WUT — What's Up Tonight (TC-WUT-010 … TC-WUT-110)."""

import pytest


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def recommend_mod():
    return pytest.importorskip("galileo.planning.recommend")


@pytest.fixture
def observing_location():
    sky_mod = pytest.importorskip("galileo.planning.sky_atlas")
    return sky_mod.ObservingLocation(
        name="Backyard", latitude=51.5, longitude=-1.0, elevation_m=100, timezone="UTC",
    )


@pytest.fixture
def visibility_mod():
    return pytest.importorskip("galileo.planning.visibility")


@pytest.fixture
def train():
    prof_mod = pytest.importorskip("galileo.equipment.profiles")
    return prof_mod.OpticalTrain(
        name="Main", focal_length_mm=600.0, aperture_mm=150.0,
        camera={"pixel_size_um": 3.76, "sensor_width_px": 4144, "sensor_height_px": 2822},
    )


def _obj(name: str, ra_deg: float, dec_deg: float, magnitude: float = 8.0, size_arcmin: float = 5.0):
    sky_mod = pytest.importorskip("galileo.planning.sky_atlas")
    return sky_mod.DeepSkyObject(
        primary_name=name, designations=[name], ra_deg=ra_deg, dec_deg=dec_deg,
        object_type=sky_mod.ObjectType.GALAXY, magnitude=magnitude, size_arcmin=size_arcmin,
    )


# Circumpolar at latitude 51.5N (dec > 90 - lat = 38.5): always above ~36.5° altitude,
# so it is deterministically "visible tonight" regardless of test date.
@pytest.fixture
def bright_circumpolar_object():
    return _obj("Bright", ra_deg=180.0, dec_deg=75.0, magnitude=8.0)


# Never rises at latitude 51.5N (dec < -(90 - lat) = -38.5): always below the horizon.
@pytest.fixture
def never_rises_object():
    return _obj("NeverRises", ra_deg=90.0, dec_deg=-75.0, magnitude=8.0)


# ---------------------------------------------------------------------------
# TC-WUT-010
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-010")
@pytest.mark.priority("MVP")
def test_tc_wut_010_ranked_list_combines_observability_and_equipment_fit(
    recommend_mod, observing_location, train, bright_circumpolar_object,
):
    """WUT-010: ranked list combines sky observability (SKY-020/030) with the active
    optical train's imaging capability (PROF-080) — a bright, well-placed object should
    outrank one that is equally well placed but too faint for the train's aperture."""
    too_faint = _obj("TooFaint", ra_deg=180.0, dec_deg=75.0, magnitude=25.0)
    catalog = [bright_circumpolar_object, too_faint]

    recs = recommend_mod.rank_tonight(observing_location, train, catalog, night_date="2026-06-15")

    assert [r.obj.primary_name for r in recs] == ["Bright", "TooFaint"]
    assert recs[0].score > recs[1].score
    assert recs[0].fit.value > 0.0
    assert recs[1].fit.value == 0.0
    # Scores are sorted descending.
    assert all(recs[i].score >= recs[i + 1].score for i in range(len(recs) - 1))


@pytest.mark.requirement("TC-WUT-010")
@pytest.mark.priority("MVP")
def test_tc_wut_010_fit_score_is_independent_per_optical_train(
    recommend_mod, observing_location, bright_circumpolar_object,
):
    """WUT-010: Fit Score is computed independently per optical train (PROF-080) — a
    multi-Pier Observatory can rank the same target differently for two different trains."""
    prof_mod = pytest.importorskip("galileo.equipment.profiles")
    small_train = prof_mod.OpticalTrain(name="Small", focal_length_mm=300.0, aperture_mm=60.0)
    large_train = prof_mod.OpticalTrain(name="Large", focal_length_mm=1200.0, aperture_mm=300.0)

    faint = _obj("Faint", ra_deg=180.0, dec_deg=75.0, magnitude=15.0)

    small_recs = recommend_mod.rank_tonight(observing_location, small_train, [faint], night_date="2026-06-15")
    large_recs = recommend_mod.rank_tonight(observing_location, large_train, [faint], night_date="2026-06-15")

    assert large_recs[0].fit.value > small_recs[0].fit.value
    assert large_recs[0].fit.limiting_magnitude > small_recs[0].fit.limiting_magnitude


@pytest.mark.requirement("TC-WUT-010")
@pytest.mark.priority("MVP")
def test_tc_wut_010_fit_score_penalizes_object_too_small_for_frame(
    recommend_mod, observing_location, train,
):
    """WUT-010: a tiny object that technically clears the horizon but would occupy
    only a speck of the frame should rank below one that reasonably fills the field
    of view — filling the frame is part of "imaging capability" (PROF-080), not
    just clearing the aperture's limiting magnitude. A larger object needing a
    mosaic is not penalized this way (mosaicking is a legitimate option)."""
    tiny = _obj("Tiny", ra_deg=180.0, dec_deg=75.0, magnitude=8.0, size_arcmin=4.0)
    well_fit = _obj("WellFit", ra_deg=180.0, dec_deg=75.0, magnitude=8.0, size_arcmin=20.0)
    oversized = _obj("Oversized", ra_deg=180.0, dec_deg=75.0, magnitude=8.0, size_arcmin=200.0)

    recs = recommend_mod.rank_tonight(observing_location, train, [tiny, well_fit, oversized], night_date="2026-06-15")
    by_name = {r.obj.primary_name: r for r in recs}

    assert by_name["Tiny"].fit.value < by_name["WellFit"].fit.value
    assert any("fills only" in reason for reason in by_name["Tiny"].reasons)
    # Oversized (mosaic-required) is not penalized by the fill-fraction factor —
    # only the existing fits_field/mosaic 0.5x factor applies to it.
    assert not by_name["Oversized"].fit.fits_field
    assert by_name["Oversized"].fit.value > 0.0


# ---------------------------------------------------------------------------
# TC-WUT-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-020")
@pytest.mark.priority("MVP")
def test_tc_wut_020_every_entry_has_a_human_readable_reason(
    recommend_mod, observing_location, train, bright_circumpolar_object, never_rises_object,
):
    """WUT-020: every ranked entry shows at least one human-readable reason for its
    ranking or exclusion."""
    recs = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object, never_rises_object], night_date="2026-06-15",
    )
    assert len(recs) == 2
    for rec in recs:
        assert rec.reasons, f"{rec.obj.primary_name} has no reasons"
        assert all(isinstance(r, str) and r for r in rec.reasons)

    never_rises = next(r for r in recs if r.obj.primary_name == "NeverRises")
    assert any("reaches" in reason.lower() for reason in never_rises.reasons)


# ---------------------------------------------------------------------------
# TC-WUT-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-030")
@pytest.mark.priority("MVP")
def test_tc_wut_030_confidence_is_separate_from_score_and_degrades_on_missing_data(
    recommend_mod, observing_location, train, bright_circumpolar_object,
):
    """WUT-030: a data-completeness confidence indicator, separate from the score,
    degrades to REDUCED rather than omitting the entry when forecast/horizon data is
    unavailable — and is FULL when every input was available."""
    from galileo.planning.visibility import HorizonProfile

    # No horizon profile, no forecast/aurora/smoke: reduced confidence, entry still present.
    reduced = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
    )
    assert len(reduced) == 1
    assert reduced[0].confidence == recommend_mod.Confidence.REDUCED
    assert isinstance(reduced[0].score, float)   # the score itself stays a plain float either way

    # Every input available: full confidence.
    observing_location.set_horizon(HorizonProfile(points=[(0.0, 0.0), (180.0, 0.0)]))
    full = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
        forecast={"hourly": {"cloudcover": [10, 20, 15]}},
        aurora_estimate=1.0, smoke_estimate=5.0,
    )
    assert full[0].confidence == recommend_mod.Confidence.FULL


# ---------------------------------------------------------------------------
# TC-WUT-040
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-040")
@pytest.mark.priority("MVP")
def test_tc_wut_040_reranking_on_train_change_reuses_cached_observability(
    recommend_mod, observing_location, bright_circumpolar_object, monkeypatch,
):
    """WUT-040: re-ranking on a Pier/optical-train change reuses the already-computed
    sky-observability data rather than recomputing it — rank_for_train, called twice
    against the same compute_observability result, must not touch altitude/Moon
    computation again."""
    import galileo.planning.visibility as vis_mod
    prof_mod = pytest.importorskip("galileo.equipment.profiles")

    call_count = {"altitude_chart": 0}
    real_altitude_chart = vis_mod.altitude_chart

    def counting_altitude_chart(*args, **kwargs):
        call_count["altitude_chart"] += 1
        return real_altitude_chart(*args, **kwargs)

    monkeypatch.setattr(vis_mod, "altitude_chart", counting_altitude_chart)

    observability = recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2026-06-15",
    )
    assert call_count["altitude_chart"] == 1
    observability_score_before = observability[0].observability

    train_a = prof_mod.OpticalTrain(name="A", focal_length_mm=300.0, aperture_mm=60.0)
    train_b = prof_mod.OpticalTrain(name="B", focal_length_mm=1200.0, aperture_mm=300.0)

    recs_a = recommend_mod.rank_for_train(observability, train_a)
    recs_b = recommend_mod.rank_for_train(observability, train_b)

    # No new altitude computation happened for either re-rank.
    assert call_count["altitude_chart"] == 1
    # The same ObservabilityScore instance is reused (identity, not just equality).
    assert recs_a[0].observability is observability_score_before
    assert recs_b[0].observability is observability_score_before
    # Fit scores still differ per train (WUT-010's per-train independence).
    assert recs_a[0].fit.value != recs_b[0].fit.value or recs_a[0].fit.limiting_magnitude != recs_b[0].fit.limiting_magnitude


# ---------------------------------------------------------------------------
# TC-WUT-050
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-050")
@pytest.mark.priority("MVP")
def test_tc_wut_050_prior_integration_is_informational_only_never_scored(
    recommend_mod, observing_location, train, bright_circumpolar_object,
):
    """WUT-050: prior Library integration time is shown per entry as an informational
    annotation only — it must never adjust the entry's score or position."""
    def lookup_with_hours(obj):
        return 8.5

    def lookup_none(obj):
        return None

    def lookup_raises(obj):
        raise RuntimeError("catalog unavailable")

    with_hours = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
        library_lookup=lookup_with_hours,
    )
    without_hours = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
        library_lookup=lookup_none,
    )
    no_lookup_at_all = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
    )

    assert with_hours[0].prior_integration_hours == 8.5
    assert without_hours[0].prior_integration_hours is None
    assert no_lookup_at_all[0].prior_integration_hours is None
    # The score is identical regardless of prior_integration_hours.
    assert with_hours[0].score == without_hours[0].score == no_lookup_at_all[0].score

    # A failing lookup degrades to None rather than raising or blocking the ranking.
    resilient = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
        library_lookup=lookup_raises,
    )
    assert resilient[0].prior_integration_hours is None
    assert resilient[0].score == with_hours[0].score


@pytest.mark.requirement("TC-WUT-050")
@pytest.mark.priority("MVP")
def test_tc_wut_050_prior_integration_hours_lookup_sums_light_frames(tmp_path):
    """WUT-050: galileo.library.prior_integration_hours sums a catalogued object's
    light-frame exposure time (hours), excluding calibration frames and soft-deleted
    rows, and returns None when nothing is catalogued for it."""
    from galileo.library.database import db, init_db
    init_db(tmp_path / "wut_prior_integration.db")
    from galileo.library.models import fitsFile
    from galileo.library import prior_integration_hours

    try:
        fitsFile.create(fitsFileId="a", fitsFileName="M31_1.fits", fitsFileObject="M31",
                         fitsFileType="LIGHT FRAME", fitsFileExpTime="1800")
        fitsFile.create(fitsFileId="b", fitsFileName="M31_2.fits", fitsFileObject="M31",
                         fitsFileType="LIGHT FRAME", fitsFileExpTime="1800")
        fitsFile.create(fitsFileId="c", fitsFileName="M31_dark.fits", fitsFileObject="M31",
                         fitsFileType="DARK FRAME", fitsFileExpTime="1800")
        fitsFile.create(fitsFileId="d", fitsFileName="M31_deleted.fits", fitsFileObject="M31",
                         fitsFileType="LIGHT FRAME", fitsFileExpTime="9999", fitsFileSoftDelete=True)

        assert prior_integration_hours("M31") == pytest.approx(1.0)
        assert prior_integration_hours("M13") is None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# TC-WUT-070
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-070")
@pytest.mark.priority("MVP")
def test_tc_wut_070_whats_up_tonight_is_first_in_planning_sidebar():
    """WUT-070: the What's Up Tonight screen shall be the first entry in the Planning
    sidebar section."""
    app_window_mod = pytest.importorskip("galileo.ui.app_window")
    assert app_window_mod.PLANNING_ITEMS[0][0] == "whats_up"
    assert app_window_mod.PLANNING_ITEMS[0][1] == "What's Up Tonight"
    assert hasattr(app_window_mod.AppWindow, "_build_whats_up_page")


# ---------------------------------------------------------------------------
# TC-WUT-060
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-060")
@pytest.mark.priority("MVP")
def test_tc_wut_060_select_reuses_the_same_entry_point_as_targets(tmp_path, monkeypatch):
    """WUT-060: a ranked entry's Select button reuses the same shared entry point the
    Targets screen's own Select button uses (AppWindow._select_result) — not a new
    selection mechanism."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    sky_mod = pytest.importorskip("galileo.planning.sky_atlas")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "wut_select_test.db")
    from galileo.observatory import create_observatory, create_pier
    from galileo.ui.app_window import AppWindow

    # Ranking never downloads thumbnails; the stub is a guard in case that regresses.
    monkeypatch.setattr(sky_mod, "_fetch_hips_thumbnail_sync", lambda *a, **k: b"fake-thumbnail-bytes")

    win = AppWindow()
    try:
        win.app, win.QtWidgets = app, QtWidgets
        observatory = create_observatory("Test Obs", latitude=51.5, longitude=-1.0)
        win.pier = create_pier(observatory, "Pier A")
        win._current_pier = win.pier
        win._current_observatory = observatory

        # A date well away from "today" so the advisory fetch (WUT-100) — which would
        # otherwise make a real network call — is skipped, matching its own documented
        # "only fetched for today" behavior; this test only needs the ranked list itself.
        page = win._build_whats_up_page()
        date_edit = next(w for w in page.findChildren(QtWidgets.QDateEdit))
        date_edit.setDate(QtWidgets.QDateEdit().date().addYears(1))
        max_mag = next(w for w in page.findChildren(QtWidgets.QDoubleSpinBox))
        max_mag.setValue(99.0)

        rank_btn = next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Rank Tonight")
        rank_btn.click()

        results = page.findChildren(QtWidgets.QListWidget)[0]
        assert results.count() >= 1, "expected at least one ranked candidate"

        select_btn = next(
            b for b in results.itemWidget(results.item(0)).findChildren(QtWidgets.QPushButton)
            if b.text() == "Select"
        )
        assert win.current_object() is None
        select_btn.click()
        assert win.current_object() is not None, "Select must reuse AppWindow._select_result (IMG-140)"
    finally:
        win._window.close()
        db.close()


@pytest.mark.requirement("TC-WUT-060")
@pytest.mark.priority("MVP")
def test_tc_wut_060_goto_and_centre_slews_then_solves(tmp_path, monkeypatch):
    """WUT-060: a ranked entry's Goto and Centre button reuses AppWindow._mount_to_object
    with then_solve=True; Slew To uses the same call without it."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    sky_mod = pytest.importorskip("galileo.planning.sky_atlas")
    monkeypatch.setattr(sky_mod, "_fetch_hips_thumbnail_sync", lambda *a, **k: b"")

    win, page = _build_wut_page_for_thumbnail_test(tmp_path, QtWidgets, "wut_goto_centre_test.db")
    try:
        calls = []
        monkeypatch.setattr(win, "_mount_to_object",
                            lambda action, obj, then_solve=False: calls.append((action, then_solve)) or True,
                            raising=False)
        next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Rank Tonight").click()
        results = page.findChildren(QtWidgets.QListWidget)[0]
        assert results.count() >= 1
        buttons = {b.text(): b for b in results.itemWidget(results.item(0)).findChildren(QtWidgets.QPushButton)}
        buttons["Goto and Centre"].click()
        buttons["Slew To"].click()
        assert calls == [("goto", True), ("goto", False)]
    finally:
        win._window.close()
        from galileo.library.database import db as _db
        _db.close()


def _build_wut_page_for_thumbnail_test(tmp_path, QtWidgets, db_name: str):
    """Shared setup for the two thumbnail-loading tests below: an AppWindow
    with a bare Pier/Observatory, ranking against every synthetic catalog
    object (max magnitude 99) a year out (so the today-only advisory fetch,
    WUT-100, never fires a network call of its own)."""
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import init_db
    init_db(tmp_path / db_name)
    from galileo.observatory import create_observatory, create_pier
    from galileo.ui.app_window import AppWindow

    win = AppWindow()
    win.app, win.QtWidgets = app, QtWidgets
    observatory = create_observatory("Test Obs", latitude=51.5, longitude=-1.0)
    win.pier = create_pier(observatory, "Pier A")
    win._current_pier = win.pier
    win._current_observatory = observatory

    page = win._build_whats_up_page()
    date_edit = next(w for w in page.findChildren(QtWidgets.QDateEdit))
    date_edit.setDate(QtWidgets.QDateEdit().date().addYears(1))
    max_mag = next(w for w in page.findChildren(QtWidgets.QDoubleSpinBox))
    max_mag.setValue(99.0)
    return win, page


@pytest.mark.requirement("TC-WUT-060")
@pytest.mark.priority("MVP")
def test_tc_wut_060_every_cached_thumbnail_loads_regardless_of_position(tmp_path, monkeypatch):
    """A tile's thumbnail loads from the on-disk cache (SKY-080) whenever one exists, for
    every shown tile, and the on-screen note says so. A cache hit is a plain file read."""
    import io
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    sky_mod = pytest.importorskip("galileo.planning.sky_atlas")

    Image = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(255, 0, 0)).save(buf, format="JPEG")
    fake_thumb = buf.getvalue()

    # Every object is already cached: every fill-in should be a disk read, and the
    # network path must never be touched at all.
    monkeypatch.setattr(sky_mod, "_cached_thumbnail", lambda *a, **k: fake_thumb)

    def _fail_on_network(*a, **k):
        raise AssertionError("must not fetch over the network when everything is cached")
    monkeypatch.setattr(sky_mod, "_fetch_hips_thumbnail_sync", _fail_on_network)

    win, page = _build_wut_page_for_thumbnail_test(tmp_path, QtWidgets, "wut_thumb_all_cached_test.db")
    try:
        rank_btn = next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Rank Tonight")
        rank_btn.click()

        results = page.findChildren(QtWidgets.QListWidget)[0]
        assert results.count() > 0
        note = next(w for w in page.findChildren(QtWidgets.QLabel) if w.property("helpKey") == "image note")
        assert note.text().startswith("Images: all")

        thumb_mod = pytest.importorskip("galileo.ui.app_window._widgets")
        for i in range(results.count()):
            row = results.itemWidget(results.item(i))
            thumb = next(w for w in row.findChildren(thumb_mod._ClickableThumbnail))
            assert not thumb.pixmap().isNull(), f"tile {i} has a cached thumbnail and should show it"
    finally:
        win._window.close()
        from galileo.library.database import db as _db
        _db.close()


@pytest.mark.requirement("TC-WUT-060")
@pytest.mark.priority("MVP")
def test_tc_wut_060_never_downloads_images_and_says_none_loaded(tmp_path, monkeypatch):
    """With nothing cached, ranking makes no network request for images and the on-screen
    note tells the user to load images from Options > Planning."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    sky_mod = pytest.importorskip("galileo.planning.sky_atlas")

    monkeypatch.setattr(sky_mod, "_cached_thumbnail", lambda *a, **k: b"")
    fetch_calls = []
    monkeypatch.setattr(sky_mod, "_fetch_hips_thumbnail_sync", lambda *a, **k: fetch_calls.append(a) or b"")

    win, page = _build_wut_page_for_thumbnail_test(tmp_path, QtWidgets, "wut_thumb_bounded_test.db")
    try:
        rank_btn = next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Rank Tonight")
        rank_btn.click()

        assert page.findChildren(QtWidgets.QListWidget)[0].count() > 0
        assert fetch_calls == []
        note = next(w for w in page.findChildren(QtWidgets.QLabel) if w.property("helpKey") == "image note")
        assert "none loaded" in note.text() and "Options > Planning" in note.text()
    finally:
        win._window.close()
        from galileo.library.database import db as _db
        _db.close()


# ---------------------------------------------------------------------------
# TC-WUT-080
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-080")
@pytest.mark.priority("MVP")
def test_tc_wut_080_horizon_obstruction_excludes_observability(
    recommend_mod, observing_location, bright_circumpolar_object,
):
    """WUT-080: where a horizon obstruction profile is defined, the Observability Score
    excludes altitude/time ranges behind it; where none is defined, ranking proceeds on
    open-horizon altitude alone, reflected via confidence rather than blocking the list."""
    from galileo.planning.visibility import HorizonProfile

    without_horizon = recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2026-06-15",
    )
    assert without_horizon[0].observability.horizon_applied is False
    assert without_horizon[0].observability.visible_fraction > 0.0

    # An obstruction at 85° everywhere blocks this object's whole altitude range
    # (it never exceeds ~66.5° at this location).
    observing_location.set_horizon(HorizonProfile(points=[(0.0, 85.0), (180.0, 85.0)]))
    with_horizon = recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2026-06-15",
    )
    assert with_horizon[0].observability.horizon_applied is True
    assert with_horizon[0].observability.visible_fraction == 0.0
    assert with_horizon[0].observability.value == 0.0
    # Still present in the results, not silently dropped.
    assert with_horizon[0].obj.primary_name == "Bright"


# ---------------------------------------------------------------------------
# TC-WUT-090
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-090")
@pytest.mark.priority("P2")
def test_tc_wut_090_observing_date_is_threaded_through_to_sky_state(
    recommend_mod, observing_location, bright_circumpolar_object, monkeypatch,
):
    """WUT-090: setting an observing date other than today computes the ranked list
    against that date's local night — night_date reaches the same date-parameterized
    visibility calls galileo.planning.sky_atlas already uses, not a separate path."""
    import galileo.planning.visibility as vis_mod

    seen_dates = []
    real_altitude_chart = vis_mod.altitude_chart

    def spy_altitude_chart(ra_deg, dec_deg, location, date_str=None, *a, **k):
        seen_dates.append(date_str)
        return real_altitude_chart(ra_deg, dec_deg, location, date_str, *a, **k)

    monkeypatch.setattr(vis_mod, "altitude_chart", spy_altitude_chart)

    recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2027-03-10",
    )
    assert seen_dates == ["2027-03-10"]


@pytest.mark.requirement("TC-WUT-090")
@pytest.mark.priority("P2")
def test_tc_wut_090_tonight_is_the_default_when_no_date_given(recommend_mod, observing_location, bright_circumpolar_object, monkeypatch):
    """WUT-090: with no explicit date, ranking defaults to tonight (night_date=None
    threaded straight through, not a separate "tonight" code path)."""
    import galileo.planning.visibility as vis_mod

    seen_dates = []
    real_altitude_chart = vis_mod.altitude_chart

    def spy_altitude_chart(ra_deg, dec_deg, location, date_str=None, *a, **k):
        seen_dates.append(date_str)
        return real_altitude_chart(ra_deg, dec_deg, location, date_str, *a, **k)

    monkeypatch.setattr(vis_mod, "altitude_chart", spy_altitude_chart)

    recommend_mod.compute_observability(observing_location, [bright_circumpolar_object])
    assert seen_dates == [None]   # None means "tonight" to altitude_chart itself


@pytest.mark.requirement("TC-WUT-090")
@pytest.mark.priority("P2")
def test_tc_wut_090_date_outside_forecast_horizon_does_not_block_ranking(
    recommend_mod, observing_location, train, bright_circumpolar_object,
):
    """WUT-090: a date outside the weather forecast's range does not block ranking —
    it is reflected via the confidence indicator, same as a missing forecast."""
    recs = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object],
        forecast=None, night_date="2030-01-01",
    )
    assert len(recs) == 1
    assert recs[0].confidence == recommend_mod.Confidence.REDUCED


# ---------------------------------------------------------------------------
# TC-WUT-100
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-100")
@pytest.mark.priority("P3")
def test_tc_wut_100_aurora_and_smoke_advisories_inform_the_score_when_available(
    recommend_mod, observing_location, bright_circumpolar_object,
):
    """WUT-100: aurora/smoke advisory estimates for the selected date, where available,
    factor into the Observability Score on the same advisory-only basis as weather."""
    calm = recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2026-06-15",
        aurora_estimate=1.0, smoke_estimate=5.0,
    )
    severe = recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2026-06-15",
        aurora_estimate=9.0, smoke_estimate=300.0,
    )
    unavailable = recommend_mod.compute_observability(
        observing_location, [bright_circumpolar_object], night_date="2026-06-15",
    )

    assert calm[0].observability.aurora_available is True
    assert calm[0].observability.smoke_available is True
    assert unavailable[0].observability.aurora_available is False
    assert unavailable[0].observability.smoke_available is False

    # Severe conditions reduce the score relative to calm ones.
    assert severe[0].observability.value < calm[0].observability.value
    # Unavailable advisories apply no penalty (treated as "no data," not "clear").
    assert unavailable[0].observability.value == calm[0].observability.value


@pytest.mark.requirement("TC-WUT-100")
@pytest.mark.priority("P3")
def test_tc_wut_100_never_required_for_ranking_to_proceed(recommend_mod, observing_location, train, bright_circumpolar_object):
    """WUT-100: neither aurora nor smoke estimates are required for ranking to proceed
    — their absence degrades confidence, never blocks the ranked list."""
    recs = recommend_mod.rank_tonight(
        observing_location, train, [bright_circumpolar_object], night_date="2026-06-15",
        aurora_estimate=None, smoke_estimate=None,
    )
    assert len(recs) == 1
    assert recs[0].confidence == recommend_mod.Confidence.REDUCED


# ---------------------------------------------------------------------------
# TC-WUT-110
# ---------------------------------------------------------------------------

def _synthetic_sun_track(base, step_minutes: int = 5):
    """A one-day, deterministic, timezone-independent stand-in for
    ``sun_altitude_track``: a single sinusoid oscillating between -50° and
    +50°, symmetric about local noon — one full Night/Astronomical/Nautical/
    Civil/Daylight/Civil/Nautical/Astronomical/Night cycle, with an
    unambiguous single altitude maximum (noon) and a tied altitude minimum at
    both the first and last sample (midnight)."""
    import datetime as _dt
    import math
    steps = int(24 * 60 / step_minutes) + 1
    times = [base + _dt.timedelta(minutes=i * step_minutes) for i in range(steps)]
    altitudes = [50.0 * math.cos(2 * math.pi * ((i * step_minutes) / 60.0 - 12.0) / 24.0) for i in range(steps)]
    return {"times": [t.isoformat() for t in times], "altitudes": altitudes}


@pytest.mark.requirement("TC-WUT-110")
@pytest.mark.priority("MVP")
def test_tc_wut_110_day_night_band_segments_are_contiguous_and_cover_24_hours(
    visibility_mod, observing_location, monkeypatch,
):
    """WUT-110: the day/night band's segments cover the full local calendar day with
    no gaps or overlaps, and their durations sum to exactly 24 hours."""
    import datetime as _dt
    base = _dt.datetime(2026, 3, 20, 0, 0, 0, tzinfo=_dt.UTC)
    monkeypatch.setattr(visibility_mod, "sun_altitude_track",
                         lambda *a, **k: _synthetic_sun_track(base))

    result = visibility_mod.day_night_bands(observing_location, "2026-03-20")
    segments = result["segments"]
    assert segments, "expected at least one segment"

    import itertools
    for prev, nxt in itertools.pairwise(segments):
        assert prev["end"] == nxt["start"]
    assert segments[0]["start"] == base.isoformat()
    assert segments[-1]["end"] == (base + _dt.timedelta(hours=24)).isoformat()

    total_hours = sum(result["totals_hours"].values())
    assert total_hours == pytest.approx(24.0, abs=1e-6)


@pytest.mark.requirement("TC-WUT-110")
@pytest.mark.priority("MVP")
def test_tc_wut_110_day_night_band_labels_follow_the_expected_sky_brightness_cycle(
    visibility_mod, observing_location, monkeypatch,
):
    """WUT-110: a single sunrise/sunset day produces exactly the Night -> Astronomical
    -> Nautical -> Civil -> Daylight -> Civil -> Nautical -> Astronomical -> Night
    cycle, each transition ordered by increasing then decreasing Sun altitude."""
    import datetime as _dt
    base = _dt.datetime(2026, 3, 20, 0, 0, 0, tzinfo=_dt.UTC)
    monkeypatch.setattr(visibility_mod, "sun_altitude_track",
                         lambda *a, **k: _synthetic_sun_track(base))

    result = visibility_mod.day_night_bands(observing_location, "2026-03-20")
    labels = [seg["label"] for seg in result["segments"]]
    assert labels == [
        "Night", "Astronomical Twilight", "Nautical Twilight", "Civil Twilight", "Daylight",
        "Civil Twilight", "Nautical Twilight", "Astronomical Twilight", "Night",
    ]


@pytest.mark.requirement("TC-WUT-110")
@pytest.mark.priority("MVP")
def test_tc_wut_110_solar_noon_and_midnight_are_the_altitude_extremes(
    visibility_mod, observing_location, monkeypatch,
):
    """WUT-110: solar noon/midnight mark the Sun's highest/lowest altitude sample
    that day, not just a fixed 12:00/00:00 clock reading."""
    import datetime as _dt
    base = _dt.datetime(2026, 3, 20, 0, 0, 0, tzinfo=_dt.UTC)
    monkeypatch.setattr(visibility_mod, "sun_altitude_track",
                         lambda *a, **k: _synthetic_sun_track(base))

    result = visibility_mod.day_night_bands(observing_location, "2026-03-20")
    assert result["solar_noon"] == (base + _dt.timedelta(hours=12)).isoformat()
    assert result["solar_midnight"] == base.isoformat()


@pytest.mark.requirement("TC-WUT-110")
@pytest.mark.priority("MVP")
def test_tc_wut_110_no_data_degrades_gracefully(visibility_mod, observing_location, monkeypatch):
    """WUT-110: an unavailable Sun-altitude track (e.g. astropy missing) yields empty
    segments/totals and ``None`` solar noon/midnight rather than raising."""
    monkeypatch.setattr(visibility_mod, "sun_altitude_track", lambda *a, **k: {"times": [], "altitudes": []})

    result = visibility_mod.day_night_bands(observing_location, "2026-03-20")
    assert result["segments"] == []
    assert result["totals_hours"] == {}
    assert result["solar_noon"] is None
    assert result["solar_midnight"] is None




@pytest.mark.requirement("TC-WUT-110")
@pytest.mark.priority("MVP")
@pytest.mark.parametrize("longitude", [-114.0, 0.0, 120.0])
def test_tc_wut_110_day_night_band_is_centred_on_solar_midnight(visibility_mod, longitude):
    """WUT-110: the band spans the site's solar noon to solar noon, so the middle of full night sits
    mid-band whatever the system timezone is relative to the observatory (it was centred on
    dawn when the two differed)."""
    import datetime as _dt
    pytest.importorskip("astropy")
    loc = visibility_mod.ObservingLocation(name="t", latitude=51.0, longitude=longitude)
    result = visibility_mod.day_night_bands(loc, "2026-03-20")
    segs = result["segments"]
    assert segs
    start = _dt.datetime.fromisoformat(segs[0]["start"])
    end = _dt.datetime.fromisoformat(segs[-1]["end"])
    mid = start + (end - start) / 2
    midnight = _dt.datetime.fromisoformat(result["solar_midnight"])
    assert abs((midnight - mid).total_seconds()) < 45 * 60


# ---------------------------------------------------------------------------
# TC-WUT-130
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-WUT-130")
@pytest.mark.priority("P3")
def test_tc_wut_130_sky_brightness_lookup_uses_header_key_and_reports_failures(monkeypatch):
    """WUT-130: Bortle/SQM come from darkskysites.com /api/sqm with the key in x-api-key (not the URL);
    an empty key or a failure yields a reason, never an exception."""
    import io
    import json
    from galileo.planning import darksky

    darksky._cache.clear()
    seen = {}

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(req, timeout=0):
        seen["url"] = req.full_url
        seen["key"] = req.get_header("X-api-key")
        return _Resp(json.dumps({"sqm": 21.77, "bortleClass": 2,
                                 "bortleDescription": "Typical truly dark site"}).encode())

    monkeypatch.setattr(darksky.urllib.request, "urlopen", fake_open)
    value, error = darksky.fetch_sky_brightness("SECRET", 35.2401, 14.4378)
    assert error == ""
    assert (value.sqm, value.bortle) == (21.77, 2)
    assert seen["key"] == "SECRET"
    assert "SECRET" not in seen["url"] and "lat=35.24010" in seen["url"] and "lng=14.43780" in seen["url"]

    assert darksky.fetch_sky_brightness("", 1.0, 1.0)[0] is None

    darksky._cache.clear()
    monkeypatch.setattr(darksky.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    value, error = darksky.fetch_sky_brightness("SECRET", 1.0, 1.0)
    assert value is None and "down" in error
