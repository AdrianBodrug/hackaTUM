"""Panoramax parsing, image-size selection and multi-provider behaviour (offline)."""

from __future__ import annotations

import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from poi_pipeline.config import Settings  # noqa: E402
from poi_pipeline.mapillary import MapillaryClient, parse_image  # noqa: E402
from poi_pipeline.panoramax import parse_feature  # noqa: E402
from poi_pipeline.sources import ImageSources  # noqa: E402
from scanner.ingest import NoCache  # noqa: E402

FEATURE = {
    "id": "19ad79c8-8260-43a0-868c-e049bf77d403", "collection": "seq-1",
    "geometry": {"type": "Point", "coordinates": [11.5760, 48.1380]},
    "properties": {"datetime": "2025-11-09T11:19:55.062400+00:00", "view:azimuth": 370.0, "license": "CC-BY-SA-4.0",
                   "pers:interior_orientation": {"field_of_view": 80}},
    "providers": [{"name": "Bluesrock", "roles": ["producer"]}],
    "assets": {"hd": {"href": "https://x/hd.jpg"}, "sd": {"href": "https://x/sd.jpg"}},
}


def test_parse_panoramax_feature():
    img = parse_feature(FEATURE)
    assert (img.provider, img.lat, img.lon, img.compass_angle) == ("panoramax", 48.1380, 11.5760, 10.0)
    assert img.thumb_1024_url == "https://x/sd.jpg" and parse_feature(FEATURE, "hd").thumb_1024_url == "https://x/hd.jpg"
    assert (img.creator_username, img.license, img.sequence_id, img.is_pano) == ("Bluesrock", "CC-BY-SA 4.0", "seq-1", False)
    assert img.viewer_url.endswith(FEATURE["id"])


def test_panoramax_without_heading_and_panorama():
    f = {**FEATURE, "properties": {"pers:interior_orientation": {"field_of_view": 360}, "license": "etalab-2.0"}}
    img = parse_feature(f)
    assert img.compass_angle is None and img.angle_source is None and img.is_pano and img.license == "Etalab 2.0"
    assert parse_feature({"id": "x", "geometry": {"type": "LineString", "coordinates": []}}) is None


def test_mapillary_download_size_field():
    raw = {"id": 1, "computed_geometry": {"type": "Point", "coordinates": [11.5, 48.1]},
           "thumb_1024_url": "small", "thumb_2048_url": "big"}
    assert parse_image(raw, "thumb_2048_url").thumb_1024_url == "big"
    assert parse_image(raw).thumb_1024_url == "small"
    assert parse_image(raw).viewer_url == "https://www.mapillary.com/app/?pKey=1"
    assert MapillaryClient("MLY|x", requests.Session(), NoCache(), 5, image_size="original").url_field == "thumb_original_url"


def test_provider_selection_and_secondary_failure():
    s = Settings(_env_file=None, mapillary_access_token="x", image_providers="panoramax")
    src = ImageSources(s, requests.Session(), NoCache())
    assert src.names == ["panoramax"] and src.mapillary is None
    src.check()  # no token needed

    class Boom:
        def images_near(self, *a, **k):
            raise requests.ConnectionError("down")

    src.panoramax = Boom()
    assert src.near(48.1, 11.5, 25) == [] and src.secondary_failures == 1


def test_unknown_provider_rejected():
    import pytest
    with pytest.raises(ValueError):
        _ = Settings(_env_file=None, image_providers="google").provider_list


def test_wikimedia_name_matching_needs_two_words():
    from poi_pipeline.models import Poi
    from poi_pipeline.wikimedia import WikimediaClient, name_tokens

    assert name_tokens("Münchner Stadtbibliothek Am Gasteig") == {"stadtbibliothek", "gasteig"}
    files = [
        {"title": "File:Gasteig-Kirche St Nikolai.jpg", "lat": 48.1, "lon": 11.5, "mime": "image/jpeg",
         "thumb": "t", "license": "CC BY-SA 4.0"},
        {"title": "File:Stadtbibliothek Gasteig Eingang.jpg", "lat": 48.1, "lon": 11.5, "mime": "image/jpeg",
         "thumb": "t", "license": "CC BY-SA 4.0"},
        {"title": "File:Stadtbibliothek Gasteig Logo.svg", "lat": 48.1, "lon": 11.5, "mime": "image/svg+xml",
         "thumb": "t", "license": "CC BY-SA 4.0"},
        {"title": "File:Stadtbibliothek Gasteig 2.jpg", "lat": 48.1, "lon": 11.5, "mime": "image/jpeg",
         "thumb": "t", "license": "All rights reserved"},
    ]

    class Cache(NoCache):
        def get(self, ns, key):
            return files

    wm = WikimediaClient(requests.Session(), Cache(), 5, 80)
    poi = Poi(osm_id=1, osm_type="way", name="Münchner Stadtbibliothek Am Gasteig", category="library",
              category_key="amenity", lat=48.1, lon=11.5, target_lat=48.1, target_lon=11.5)
    got = wm.images_for(poi)
    assert [g.image_id for g in got] == ["wmStadtbibliothek_Gasteig_Eingang.jpg"]  # church, SVG, non-free dropped
    assert got[0].provider == "wikimedia" and got[0].compass_angle is None


def test_wikimedia_skips_interior_shots():
    from poi_pipeline.wikimedia import INTERIOR

    assert INTERIOR.search("file:neues rathaus münchen, prunksaal.jpg")
    assert INTERIOR.search("stadtbibliothek innenansicht")
    assert not INTERIOR.search("file:neues rathaus münchen eingang marienplatz.jpg")


def test_google_street_imagery_filter_and_pano_choice():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import google_streetview_test as g

    assert g.is_google_street_imagery("8rJX7ch4barwCabcdefghi", {"copyright": "© 2026 Google"})
    assert not g.is_google_street_imagery("CAoSFkNJSE0wb0tFSUNBZ0lEVjR3S", {"copyright": "© Lyn Schäfer"})
    lat, lon = 48.1374, 11.5755
    m = lambda dy: {"location": {"lat": lat + dy / 111_195, "lng": lon}}  # noqa: E731
    panos = {"a": m(0.5), "b": m(10), "c": m(11), "d": m(-9), "e": m(40)}
    picked = g.pick_panos(panos, lat, lon, 2, 3, 25)
    assert [round(d) for _, d in picked] == [10, 9]  # 0.5 m and 40 m excluded; 11 m too close to 10 m
