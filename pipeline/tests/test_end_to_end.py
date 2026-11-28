"""End-to-end run of the pipeline with Overpass and Mapillary HTTP faked out."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from poi_pipeline import pipeline as pl  # noqa: E402
from poi_pipeline.config import Settings  # noqa: E402
from poi_pipeline.mapillary import MapillaryClient  # noqa: E402

LAT, LON = 48.25, 11.65
M_LAT, M_LON = 1 / 111_195, 1 / (111_195 * 0.6652)

OVERPASS_POIS = {"elements": [
    {"type": "node", "id": 1, "lat": LAT, "lon": LON, "tags": {"amenity": "cafe", "name": "Seen"}},
    {"type": "node", "id": 2, "lat": LAT + 0.01, "lon": LON, "tags": {"shop": "bakery"}},  # no images
]}


def _pano_jpeg() -> bytes:
    import io

    import numpy as np
    from PIL import Image
    arr = np.zeros((1024, 2048, 3), np.uint8)
    arr[:, 1014:1034, 0] = 255  # red stripe at the panorama centre (= camera heading)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG")
    return buf.getvalue()


PANO_JPEG = _pano_jpeg()


def raw_img(i, dy, heading, seq, pano=False):
    return {"id": str(i), "computed_geometry": {"type": "Point", "coordinates": [LON, LAT + dy * M_LAT]},
            "computed_compass_angle": heading, "captured_at": 1_750_000_000_000,
            "thumb_1024_url": f"https://cdn.example/{i}.jpg", "is_pano": pano, "sequence": seq}


class FakeResp:
    def __init__(self, status=200, payload=None, content=b"\xff\xd8jpeg"):
        self.status_code, self._payload, self.content = status, payload, content
        self.headers = {"Content-Type": "image/jpeg"}
        self.text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self):
        self.calls = {"overpass": 0, "graph": 0, "cdn": 0}
        self.headers = {}

    def post(self, url, data, timeout):
        self.calls["overpass"] += 1
        q = data["data"]
        return FakeResp(payload={"elements": []} if "entrance" in q else OVERPASS_POIS)

    def get(self, url, params=None, headers=None, timeout=None):
        if url.startswith("https://graph.mapillary.com"):
            self.calls["graph"] += 1
            assert headers["Authorization"].startswith("OAuth ")
            min_lon, min_lat, max_lon, max_lat = map(float, params["bbox"].split(","))
            if not (min_lat <= LAT <= max_lat):
                return FakeResp(payload={"data": []})
            return FakeResp(payload={"data": [
                raw_img(10, -8, 0, "A"),     # facing, close
                raw_img(11, -9, 0, "A"),     # same sequence
                raw_img(12, -15, 10, "B"),   # facing, other sequence
                raw_img(13, -8, 180, "C"),   # facing away
                raw_img(14, -8, 0, "D", pano=True),
            ]})
        if "panoramax" in url:
            self.calls["panoramax"] = self.calls.get("panoramax", 0) + 1
            return FakeResp(payload={"features": [], "links": []})
        self.calls["cdn"] += 1
        if url.endswith("/14.jpg"):  # the 360° image: serve a real equirectangular JPEG
            return FakeResp(content=PANO_JPEG)
        return FakeResp()


def test_full_run(tmp_path, monkeypatch):
    fake = FakeSession()
    monkeypatch.setattr(pl, "build_session", lambda *a, **k: fake)
    s = Settings(_env_file=None, mapillary_access_token="MLY|test", output_dir=tmp_path / "out",
                 cache_dir=tmp_path / "cache", max_images_per_poi=2, max_image_age_years=0, workers=2,
                 image_size="1024", include_panoramas=False, image_providers="mapillary,panoramax")

    summary = pl.run(s)
    manifest = json.loads((tmp_path / "out" / pl.MANIFEST_NAME).read_text(encoding="utf-8"))
    assert len(manifest) == 1
    entry = manifest[0]
    assert entry["poi_id"] == "node/1" and entry["name"] == "Seen"
    ids = [c["image_id"] for c in entry["candidates"]]
    assert ids == ["10", "12"]  # one per sequence first; facing-away and pano excluded
    c0 = entry["candidates"][0]
    assert c0["local_image_path"] == "images/1_10.jpg"
    assert (tmp_path / "out" / "images" / "1_10.jpg").exists()
    assert c0["mapillary_url"].endswith("pKey=10") and c0["angle_diff_degrees"] < 1
    assert set(c0) >= {"image_id", "local_image_path", "distance_meters", "angle_diff_degrees",
                       "captured_at", "mapillary_url"}

    without = json.loads((tmp_path / "out" / pl.NO_IMAGERY_NAME).read_text(encoding="utf-8"))
    assert [w["reason"] for w in without] == ["no_image_in_radius"]
    f = summary["funnel"]
    assert (f["pois_total"], f["pois_in_manifest"], f["images_downloaded"]) == (2, 1, 2)
    assert f["images_dropped_angle"] == 1 and f["images_dropped_pano"] == 1
    assert "mapillary_access_token" not in summary["config"]

    # Second run: everything comes from cache and disk.
    before = dict(fake.calls)
    summary2 = pl.run(s)
    assert fake.calls == {**before, "graph": before["graph"] + 1}  # only the token check
    assert summary2["funnel"]["images_already_on_disk"] == 2
    assert not any("MLY|test" in p.read_text(encoding="utf-8") for p in (tmp_path / "cache").rglob("*.json"))


def test_bad_fields_fall_back_to_core(tmp_path):
    class Session400(FakeSession):
        def get(self, url, params=None, headers=None, timeout=None):
            if "quality_score" in params["fields"]:
                return FakeResp(status=400)
            return FakeResp(payload={"data": [raw_img(1, -5, 0, "A")]})

    client = MapillaryClient("MLY|x", Session400(), pl.JsonCache(tmp_path), 10, image_size="2048")
    assert len(client.images_near(LAT, LON, 25)) == 1


def test_panorama_is_delivered_as_aimed_crop(tmp_path, monkeypatch):
    from PIL import Image

    fake = FakeSession()
    monkeypatch.setattr(pl, "build_session", lambda *a, **k: fake)
    s = Settings(_env_file=None, mapillary_access_token="MLY|test", output_dir=tmp_path / "out",
                 cache_dir=tmp_path / "cache", max_images_per_poi=2, max_image_age_years=0, workers=2,
                 image_size="1024", image_providers="mapillary")
    pl.run(s)
    entry = json.loads((tmp_path / "out" / pl.MANIFEST_NAME).read_text(encoding="utf-8"))[0]
    by_id = {c["image_id"]: c for c in entry["candidates"]}
    assert set(by_id) == {"14", "10"}  # the panorama is no longer discarded (ties with #10 on score)
    pano = by_id["14"]
    assert (pano["is_pano"], pano["source_is_pano"], pano["camera_heading_degrees"]) == (False, True, None)
    assert abs(pano["pano_crop"]["yaw_deg"]) < 1 and pano["pano_crop"]["fov_deg"] == 70
    crop = Image.open(tmp_path / "out" / pano["local_image_path"])
    assert crop.size == (1024, 1024)
    red_cols = [x for x in range(1024) if crop.getpixel((x, 400))[0] > 128]
    assert red_cols and abs(sum(red_cols) / len(red_cols) - 512) < 20  # target straight ahead
