"""Offline tests for geometry, the field-of-view filter, ranking and entrance matching."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from poi_pipeline.config import BBox, Settings  # noqa: E402
from poi_pipeline.filtering import filter_images, select_top  # noqa: E402
from poi_pipeline.geo import angle_diff_deg, bbox_around, haversine_m, initial_bearing_deg  # noqa: E402
from poi_pipeline.mapillary import parse_image  # noqa: E402
from poi_pipeline.models import MapillaryImage, Poi  # noqa: E402
from poi_pipeline.overpass import EntranceIndex, attach_entrances, build_poi_query, parse_pois  # noqa: E402

NOW = datetime(2026, 11, 28, tzinfo=timezone.utc)
LAT, LON = 48.1374, 11.5755  # Marienplatz
M_LAT = 1 / 111_195  # degrees latitude per metre
M_LON = 1 / (111_195 * 0.6678)  # degrees longitude per metre at 48.14°N


def settings(**kw) -> Settings:
    base = dict(mapillary_access_token="x", max_image_age_years=0, _env_file=None)
    base.update(kw)
    return Settings(**base)


def poi(**kw) -> Poi:
    base = dict(osm_id=1, osm_type="node", category="cafe", category_key="amenity",
                lat=LAT, lon=LON, target_lat=LAT, target_lon=LON)
    base.update(kw)
    return Poi(**base)


def image(dy_m: float, dx_m: float, heading: float | None, **kw) -> MapillaryImage:
    """Image placed dy metres north and dx metres east of the target."""
    base = dict(image_id=f"{dy_m}_{dx_m}_{heading}", lat=LAT + dy_m * M_LAT, lon=LON + dx_m * M_LON,
                compass_angle=heading, angle_source="computed_compass_angle" if heading is not None else None,
                captured_at=NOW - timedelta(days=365), thumb_1024_url="http://x", is_pano=False)
    base.update(kw)
    return MapillaryImage(**base)


# ---- geometry ---------------------------------------------------------------------------


def test_haversine_known_distance():
    # Munich Marienplatz → Garching Forschungszentrum is ~15.9 km as the crow flies
    assert haversine_m(LAT, LON, 48.2650, 11.6710) == pytest.approx(15_860, rel=0.01)
    assert haversine_m(LAT, LON, LAT + 10 * M_LAT, LON) == pytest.approx(10, abs=0.05)


@pytest.mark.parametrize("dy,dx,expected", [(1, 0, 0), (0, 1, 90), (-1, 0, 180), (0, -1, 270), (1, 1, 45)])
def test_initial_bearing_cardinal(dy, dx, expected):
    b = initial_bearing_deg(LAT, LON, LAT + dy * 10 * M_LAT, LON + dx * 10 * M_LON)
    assert angle_diff_deg(b, expected) < 0.5


@pytest.mark.parametrize("a,b,expected", [(10, 350, 20), (350, 10, 20), (0, 180, 180), (90, 90, 0), (359, 1, 2)])
def test_angle_diff_wraps(a, b, expected):
    assert angle_diff_deg(a, b) == pytest.approx(expected)


def test_bbox_around_is_symmetric_in_metres():
    min_lon, min_lat, max_lon, max_lat = bbox_around(LAT, LON, 25)
    assert haversine_m(LAT, min_lon, LAT, max_lon) == pytest.approx(50, rel=0.01)
    assert haversine_m(min_lat, LON, max_lat, LON) == pytest.approx(50, rel=0.01)


def test_bbox_parse_validates_order():
    assert BBox.parse("48.1,11.5,48.2,11.6").north == 48.2
    with pytest.raises(ValueError):
        BBox.parse("48.2,11.5,48.1,11.6")


# ---- field-of-view filter ----------------------------------------------------------------


def test_camera_south_of_target_facing_north_is_kept():
    kept, stats = filter_images(poi(), [image(-10, 0, heading=0)], settings(), NOW)
    assert len(kept) == 1
    assert kept[0].angle_diff_degrees < 1
    assert kept[0].distance_meters == pytest.approx(10, abs=0.1)


def test_camera_facing_away_is_dropped():
    _, stats = filter_images(poi(), [image(-10, 0, heading=180)], settings(), NOW)
    assert stats.images_dropped_angle == 1 and stats.images_passed_filter == 0


def test_angle_threshold_boundary():
    s = settings(max_angle_diff_degrees=55)
    kept, _ = filter_images(poi(), [image(-10, 0, heading=54), image(-10, 0.01, heading=56)], s, NOW)
    assert [k.image.compass_angle for k in kept] == [54]


def test_distance_pano_age_and_heading_filters():
    imgs = [
        image(-30, 0, 0),                                   # too far
        image(-1, 0, 0),                                    # too close (< 2 m)
        image(-10, 0, 0, is_pano=True),                     # panorama
        image(-10, 1, 0, captured_at=NOW - timedelta(days=365 * 10)),  # too old
        image(-10, 2, None),                                # no heading
    ]
    _, st = filter_images(poi(), imgs, settings(max_image_age_years=6, include_panoramas=False), NOW)
    assert (st.images_dropped_distance, st.images_dropped_too_close, st.images_dropped_pano,
            st.images_dropped_too_old, st.images_dropped_no_heading) == (1, 1, 1, 1, 1)
    assert st.pois_with_any_image_in_radius == 1 and st.pois_with_facing_image == 0


def test_panorama_kept_when_enabled_regardless_of_heading():
    kept, _ = filter_images(poi(), [image(-10, 0, 180, is_pano=True)], settings(include_panoramas=True), NOW)
    assert len(kept) == 1 and kept[0].image.is_pano


def test_raw_compass_fallback_toggle():
    img = image(-10, 0, 0, angle_source="compass_angle")
    assert filter_images(poi(), [img], settings(allow_raw_compass_fallback=True), NOW)[0]
    assert not filter_images(poi(), [img], settings(allow_raw_compass_fallback=False), NOW)[0]


def test_filter_uses_entrance_target_not_poi_point():
    # POI centroid is 15 m north of the camera, but its door is 10 m east of it.
    p = poi(lat=LAT + 15 * M_LAT, target_lat=LAT, target_lon=LON + 10 * M_LON, target_source="entrance")
    kept, _ = filter_images(p, [image(0, 0, heading=90)], settings(), NOW)
    assert len(kept) == 1


# ---- ranking ------------------------------------------------------------------------------


def test_ranking_prefers_aimed_close_recent():
    good = image(-5, 0, 0)
    off_axis = image(-5, 0.1, 40)
    far = image(-18, 0, 0)
    old = image(-5, 0.2, 0, captured_at=NOW - timedelta(days=365 * 5))
    kept, _ = filter_images(poi(), [far, old, off_axis, good], settings(), NOW)
    top = select_top(kept, 4, one_per_sequence_first=False)
    assert top[0].image.image_id == good.image_id
    assert {t.image.image_id for t in top[1:]} == {off_axis.image_id, far.image_id, old.image_id}


def test_one_per_sequence_first():
    a1 = image(-5, 0, 0, sequence_id="A")
    a2 = image(-6, 0, 0, sequence_id="A")
    b1 = image(-12, 0, 0, sequence_id="B")
    kept, _ = filter_images(poi(), [a1, a2, b1], settings(), NOW)
    assert [t.image.image_id for t in select_top(kept, 2, True)] == [a1.image_id, b1.image_id]
    assert [t.image.image_id for t in select_top(kept, 2, False)] == [a1.image_id, a2.image_id]
    assert len(select_top(kept, 3, True)) == 3


# ---- parsing --------------------------------------------------------------------------------


def test_parse_image_prefers_computed_fields():
    raw = {"id": 7, "computed_geometry": {"type": "Point", "coordinates": [11.5, 48.1]},
           "geometry": {"type": "Point", "coordinates": [0, 0]}, "computed_compass_angle": 370.0,
           "compass_angle": 10.0, "captured_at": 1_700_000_000_000, "is_pano": False,
           "sequence": "seq", "creator": {"username": "alice", "id": "1"}}
    img = parse_image(raw)
    assert (img.lat, img.lon, img.compass_angle, img.angle_source) == (48.1, 11.5, 10.0, "computed_compass_angle")
    assert img.captured_at.year == 2023 and img.creator_username == "alice" and img.image_id == "7"


def test_parse_image_falls_back_and_rejects_missing_geometry():
    img = parse_image({"id": 1, "geometry": {"type": "Point", "coordinates": [11.5, 48.1]}, "compass_angle": 5})
    assert img.angle_source == "compass_angle" and not img.used_computed_geometry
    assert parse_image({"id": 2}) is None


# ---- Overpass ---------------------------------------------------------------------------------


def test_poi_query_contains_filters():
    q = build_poi_query(BBox.parse("1,2,3,4"), ["cafe", "school"], True, 60)
    assert '[!"wheelchair"]' in q and "^(cafe|school)$" in q and '["shop"]' in q and "out center;" in q
    assert '["amenity"]' in build_poi_query(BBox.parse("1,2,3,4"), None, False, 60)


def test_parse_pois_nodes_ways_and_fallback_name():
    data = {"elements": [
        {"type": "node", "id": 1, "lat": 48.0, "lon": 11.0, "tags": {"amenity": "cafe", "name": "Café A"}},
        {"type": "way", "id": 2, "center": {"lat": 48.1, "lon": 11.1}, "nodes": [5, 6], "tags": {"shop": "bakery"}},
        {"type": "node", "id": 3, "lat": 48.0, "lon": 11.0, "tags": {"amenity": "bench"}},  # not whitelisted
        {"type": "node", "id": 4, "lat": 48.0, "lon": 11.0, "tags": {"shop": "x", "wheelchair": "yes"}},
    ]}
    pois = {p.poi_id: p for p in parse_pois(data, ["cafe"])}
    assert set(pois) == {"node/1", "way/2"}
    assert pois["way/2"].name == "Unnamed" and pois["way/2"].way_node_ids == [5, 6]
    assert pois["way/2"].category == "bakery" and pois["way/2"].category_key == "shop"


def _square(lat0, lon0, size_m, node_ids):
    d_lat, d_lon = size_m * M_LAT, size_m * M_LON
    pts = [(lat0, lon0), (lat0, lon0 + d_lon), (lat0 + d_lat, lon0 + d_lon), (lat0 + d_lat, lon0), (lat0, lon0)]
    return {"type": "way", "id": 100, "nodes": node_ids, "tags": {"building": "yes"},
            "geometry": [{"lat": a, "lon": b} for a, b in pts]}


def test_entrance_matching_for_node_and_way_pois():
    data = {"elements": [
        {"type": "node", "id": 11, "lat": LAT, "lon": LON + 2 * M_LON, "tags": {"entrance": "yes"}},
        {"type": "node", "id": 12, "lat": LAT, "lon": LON + 18 * M_LON, "tags": {"entrance": "main"}},
        {"type": "node", "id": 13, "lat": LAT, "lon": LON + 10 * M_LON, "tags": {"entrance": "emergency"}},
        _square(LAT, LON, 20, [11, 12, 13]),
    ]}
    idx = EntranceIndex.from_overpass(data)
    assert 13 not in idx.entrances

    shop = poi(osm_id=1, lat=LAT + 3 * M_LAT, lon=LON + 3 * M_LON,
               target_lat=LAT + 3 * M_LAT, target_lon=LON + 3 * M_LON)
    building = poi(osm_id=100, osm_type="way", lat=LAT + 10 * M_LAT, lon=LON + 10 * M_LON,
                   target_lat=LAT + 10 * M_LAT, target_lon=LON + 10 * M_LON, way_node_ids=[11, 12, 13])
    outside = poi(osm_id=2, lat=LAT - 50 * M_LAT, target_lat=LAT - 50 * M_LAT)
    assert attach_entrances([shop, building, outside], idx, max_offset_m=40) == 2
    assert shop.entrance_node_id == 11          # node POI: nearest door of its building
    assert building.entrance_node_id == 12      # building POI: main entrance first
    assert outside.target_source == "poi"
