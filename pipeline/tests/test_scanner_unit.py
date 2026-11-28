"""Scanner logic that needs no database: tiles, job planning, parking context, query building."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import mercantile
import pytest
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from poi_pipeline.geo import haversine_m  # noqa: E402
from poi_pipeline.models import MapillaryImage, Poi, ScoredImage  # noqa: E402
from scanner.config import ScannerSettings  # noqa: E402
from scanner.db import ExistingJob  # noqa: E402
from scanner.ingest import (  # noqa: E402
    ParkingSpot,
    _entrance_elements,
    _parking,
    build_tile_query,
    images_start_time,
    parking_context,
    plan_jobs,
    relative_bearing,
)
from scanner.tiles import Tile, count_tiles_for_bbox, tiles_for_bbox, tiles_for_geometry  # noqa: E402

LAT, LON = 48.1374, 11.5755


def settings(**kw) -> ScannerSettings:
    return ScannerSettings(_env_file=None, mapillary_access_token="x", **kw)


# ---- tiles --------------------------------------------------------------------------------


def test_z16_tile_size_in_munich():
    t = mercantile.tile(LON, LAT, 16)
    tile = Tile(16, t.x, t.y)
    w, s, e, n = tile.bounds
    assert haversine_m(s, w, s, e) == pytest.approx(408, rel=0.02)  # ~410 m wide
    assert (e - w) * (n - s) < 0.01  # far inside Mapillary's bbox area limit
    assert tile.contains(LAT, LON)


def test_tile_ownership_is_unique_at_edges():
    t = mercantile.tile(LON, LAT, 16)
    w, s, e, n = mercantile.bounds(t)
    owners = [Tile(16, t.x + dx, t.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    for lat, lon in [(s, w), (n, e), (s, (w + e) / 2), ((s + n) / 2, e)]:
        assert sum(o.contains(lat, lon) for o in owners) == 1


def test_buffered_bounds_grow_by_margin():
    t = Tile(16, *mercantile.tile(LON, LAT, 16)[:2])
    w, s, e, n = t.bounds
    bw, bs, be, bn = t.buffered_bounds(25)
    assert haversine_m(s, bw, s, w) == pytest.approx(25, rel=0.02)
    assert haversine_m(bn, e, n, e) == pytest.approx(25, rel=0.02)


def test_viewport_tile_count_matches_listing():
    s, w, n, e = 48.135, 11.570, 48.140, 11.580
    assert count_tiles_for_bbox(s, w, n, e, 16) == len(tiles_for_bbox(s, w, n, e, 16))


def test_tiles_for_geometry_skips_tiles_outside_polygon():
    # A thin diagonal triangle: its bbox has many tiles, the polygon touches far fewer.
    tri = Polygon([(11.50, 48.10), (11.60, 48.20), (11.60, 48.10)])
    inside = list(tiles_for_geometry(tri, 16))
    w, s, e, n = tri.bounds
    in_bbox = list(mercantile.tiles(w, s, e, n, zooms=16))
    assert 0.45 < len(inside) / len(in_bbox) < 0.6


# ---- incremental scans ------------------------------------------------------------------------


def test_images_start_time_has_lookback():
    last = datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert images_start_time(None, 180) is None
    assert images_start_time(last, 180) == last - timedelta(days=180)


@pytest.mark.parametrize("target,heading,expected", [(10, 0, 10), (350, 10, -20), (90, 270, -180), (0, 0, 0)])
def test_relative_bearing_sign(target, heading, expected):
    assert relative_bearing(target, heading) == expected
    assert relative_bearing(target, None) is None


# ---- job planning -----------------------------------------------------------------------------


def scored(image_id: str, score: float) -> ScoredImage:
    img = MapillaryImage(image_id=image_id, lat=LAT, lon=LON, compass_angle=0, angle_source="computed_compass_angle",
                         captured_at=None, thumb_1024_url="u")
    return ScoredImage(image=img, distance_meters=5, target_bearing_degrees=0, angle_diff_degrees=0, score=score)


def test_plan_fills_free_slots_best_first():
    plan = plan_jobs([scored("a", 0.5), scored("b", 0.9), scored("c", 0.7), scored("d", 0.1)], [], 3)
    assert [s.image.image_id for s in plan.insert] == ["b", "c", "a"] and plan.skip_ids == []


def test_plan_never_requeues_known_images_and_respects_done_jobs():
    existing = [ExistingJob(1, "a", 0.2, "done"), ExistingJob(2, "b", 0.3, "failed")]
    plan = plan_jobs([scored("a", 0.9), scored("b", 0.9), scored("c", 0.4)], existing, 2)
    assert [s.image.image_id for s in plan.insert] == ["c"]  # 'a' done, 'b' failed before, 1 free slot


def test_plan_replaces_worst_pending_only_with_better_images():
    existing = [ExistingJob(1, "old1", 0.30, "pending"), ExistingJob(2, "old2", 0.60, "pending"),
                ExistingJob(3, "old3", 0.10, "done")]
    plan = plan_jobs([scored("new1", 0.50), scored("new2", 0.20)], existing, 3)
    assert [s.image.image_id for s in plan.insert] == ["new1"] and plan.skip_ids == [1]


def test_plan_does_not_replace_processing_jobs():
    existing = [ExistingJob(1, "x", 0.1, "processing")]
    assert plan_jobs([scored("y", 0.9)], existing, 1).insert == []


# ---- OSM parsing ------------------------------------------------------------------------------


def test_parking_and_entrance_element_separation():
    elements = [
        {"type": "node", "id": 1, "lat": LAT, "lon": LON, "tags": {"amenity": "parking_space", "parking_space": "disabled"}},
        {"type": "way", "id": 2, "center": {"lat": LAT, "lon": LON}, "tags": {"amenity": "parking", "capacity:disabled": "3"}},
        {"type": "way", "id": 3, "center": {"lat": LAT, "lon": LON}, "tags": {"amenity": "parking", "capacity:disabled": "no"}},
        {"type": "node", "id": 4, "lat": LAT, "lon": LON, "tags": {"entrance": "main"}},
        {"type": "node", "id": 5, "lat": LAT, "lon": LON, "tags": {"shop": "bakery"}},
        {"type": "way", "id": 6, "geometry": [{"lat": LAT, "lon": LON}], "nodes": [4], "tags": {"building": "yes"}},
    ]
    assert sum(p.spaces for p in _parking(elements)) == 4
    assert {e["id"] for e in _entrance_elements(elements)} == {4, 6}


def test_parking_context_radius():
    poi = Poi(osm_id=1, osm_type="node", category="cafe", category_key="amenity", lat=LAT, lon=LON,
              target_lat=LAT, target_lon=LON)
    spots = [ParkingSpot(LAT + 30 / 111_195, LON, 2), ParkingSpot(LAT + 80 / 111_195, LON, 5)]
    ctx = parking_context(poi, spots, 50)
    assert ctx["disabled_parking_spaces"] == 2 and ctx["nearest_disabled_parking_m"] == pytest.approx(30, abs=0.5)


def test_tile_query_fetches_rated_and_unrated_plus_context():
    q = build_tile_query(Tile(16, 34856, 22737), settings())
    assert "wheelchair" not in q  # rated places are kept as ground truth
    assert '"parking_space"="disabled"' in q and 'node["entrance"]' in q and "out geom;" in q


# --- Google Street View in the scanner -------------------------------------------------

def test_google_job_row_is_centred_and_marked_google():
    from scanner.ingest import _google_job_row

    poi = Poi(osm_type="node", osm_id=7, name="X", category="cafe", category_key="amenity", lat=48.1, lon=11.5, target_lat=48.1, target_lon=11.5)
    view = {"image_id": "google:abc", "local_image_path": "images/node7_google_1.jpg", "distance_meters": 9.5,
            "target_bearing_degrees": 120.0, "captured_at": "2023-05-01T00:00:00Z", "creator_username": "© Google",
            "score": 1.0, "license": "Google", "mapillary_url": "https://maps", "pano_crop": {"yaw_deg": 0.0}}
    row = _google_job_row(poi, view, rank=1, priority=5)
    assert row["provider"] == "google" and row["image_id"] == "google:abc"
    assert row["camera_heading_deg"] is None and row["relative_bearing_deg"] == 0.0
    assert row["captured_at"] == datetime(2023, 5, 1, tzinfo=timezone.utc)
    assert row["osm_type"] == "node" and row["osm_id"] == 7 and row["priority"] == 5


def test_google_views_respect_cap_and_switch_off_on_fatal_error(monkeypatch, tmp_path):
    from poi_pipeline.google_streetview import GoogleError
    from scanner import ingest

    monkeypatch.setattr(ingest.db, "count_provider_images", lambda engine, provider: 3)
    settings = ScannerSettings(google_maps_api_key="k", google_views_per_poi=2, google_max_images=4)
    g = ingest.GoogleViews(settings, session=None, engine=None)  # type: ignore[arg-type]
    poi = Poi(osm_type="node", osm_id=1, name="X", category="cafe", category_key="amenity", lat=48.1, lon=11.5, target_lat=48.1, target_lon=11.5)

    calls = []
    g.client.views_for = lambda *a: calls.append(a) or [{"image_id": "google:1"}, {"image_id": "google:2"}]
    assert len(g.fetch(poi, tmp_path)) == 2 and g.used == 5
    assert not g.active and g.fetch(poi, tmp_path) == []  # cap reached: no more calls
    assert len(calls) == 1

    g2 = ingest.GoogleViews(ScannerSettings(google_maps_api_key="k", google_views_per_poi=2, google_max_images=100),
                            session=None, engine=None)  # type: ignore[arg-type]
    def boom(*a):
        raise GoogleError("OVER_QUERY_LIMIT")
    g2.client.views_for = boom
    assert g2.fetch(poi, tmp_path) == [] and not g2.enabled


def test_google_views_off_without_key_or_count():
    from scanner import ingest

    assert not ingest.GoogleViews(ScannerSettings(google_maps_api_key="", google_views_per_poi=2), None, None).active  # type: ignore[arg-type]
    assert not ingest.GoogleViews(ScannerSettings(google_maps_api_key="k", google_views_per_poi=0), None, None).active  # type: ignore[arg-type]
