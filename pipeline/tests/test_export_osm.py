"""pipeline/export_osm.py: which reviews may go out, and the osmChange that results. No network."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import export_osm as ex  # noqa: E402

OPEN = {"photo_providers": ["mapillary"], "name": "Café A", "category": "cafe", "category_key": "amenity",
        "lat": 48.15, "lon": 11.57}


def review(poi_id="node/1", status="confirmed", rating="yes", **extra):
    return {"poi_id": poi_id, "status": status, "rating": rating, "reviewed_at": "2026-11-28T15:00:00Z", **OPEN, **extra}


class FakeApi(ex.Api):
    def __init__(self, base, elements):
        super().__init__(base)
        self.elements = elements

    def element(self, kind, osm_id):
        el = self.elements.get(f"{kind}/{osm_id}")
        return None if el is None else ex.Element(el.kind, el.id, el.version, dict(el.tags), el.lat, el.lon,
                                                  list(el.nds), list(el.members))


def node(osm_id, **tags):
    return ex.Element("node", osm_id, 3, tags, 48.15, 11.57)


def test_only_human_ratings_from_open_photos_go_out():
    reasons = {d.poi_id: d.reason for d in ex.select([
        review("node/1"),
        review("node/2", status="unreviewed", rating=None),
        review("node/3", status="entrance_not_visible", rating=None),
        review("node/4", photo_providers=["google", "mapillary"]),
        review("node/5", ai_photo_provider="google"),
        {"poi_id": "node/6", "status": "corrected", "rating": "no", "reviewed_at": "x"},  # old export, no sources
        review("nodex/7"),
    ], {}, allow_google=False)}
    assert reasons["node/1"] is None
    assert reasons["node/2"].startswith("not_human_rated") and reasons["node/3"].startswith("not_human_rated")
    assert reasons["node/4"] == reasons["node/5"] == "google_derived"
    assert reasons["node/6"] == "photo_source_unknown"
    assert reasons["nodex/7"] == "bad_poi_id"


def test_google_allowed_on_request_and_newest_review_wins():
    ds = ex.select([review("node/4", photo_providers=["google"], rating="no", reviewed_at="2026-11-28T10:00:00Z"),
                    review("node/4", photo_providers=["google"], rating="limited", reviewed_at="2026-11-28T12:00:00Z")],
                   {}, allow_google=True)
    assert len(ds) == 1 and ds[0].reason is None and ds[0].review["rating"] == "limited"


def test_results_json_fills_photo_sources_for_old_exports():
    extra = {"node/6": {"photo_providers": ["panoramax"], "ai_photo_provider": "panoramax", "name": "X"}}
    [d] = ex.select([{"poi_id": "node/6", "status": "corrected", "rating": "no", "reviewed_at": "x"}], extra, False)
    assert d.reason is None and d.review["name"] == "X"


def test_modify_adds_tag_and_respects_existing_values():
    api = FakeApi(ex.PRODUCTION_API, {
        "node/1": node(1, name="Café A", amenity="cafe"),
        "node/2": node(2, name="Café A", amenity="cafe", wheelchair="yes"),
        "node/3": node(3, name="Café A", amenity="cafe", wheelchair="no"),
    })
    ds = ex.select([review("node/1", rating="limited"), review("node/2"), review("node/3")], {}, False)
    plan = ex.build_plan(ds, api, None, mirror=False, overwrite=False)
    assert [e.id for e in plan.modify] == [1] and plan.modify[0].tags["wheelchair"] == "limited"
    results = {r["poi_id"]: r["result"] for r in plan.rows}
    assert results["node/2"].startswith("skipped: already") and "conflict" in results["node/3"]
    assert [e.id for e in ex.build_plan(ds, api, None, False, overwrite=True).modify] == [1, 3]


def test_sandbox_mirrors_missing_and_unrelated_ids():
    sandbox = FakeApi(ex.SANDBOX_API, {"node/9": node(9, name="Some test node")})
    live = FakeApi(ex.PRODUCTION_API, {"node/1": node(1, name="Café A", amenity="cafe", **{"addr:street": "X"}, opening_hours="24/7")})
    ds = ex.select([review("node/1"), review("node/9")], {}, False)
    plan = ex.build_plan(ds, sandbox, live, mirror=True, overwrite=False)
    assert not plan.modify and [e.id for e in plan.create] == [-1, -2]
    first = plan.create[0].tags
    assert first["wheelchair"] == "yes" and first["addr:street"] == "X" and "opening_hours" not in first
    assert "different object" in plan.rows[1]["note"]
    # Without --mirror the places are skipped, never modified.
    assert all(r["result"].startswith("skipped") for r in ex.build_plan(ds, sandbox, live, False, False).rows)


def test_osmchange_is_valid_api_06_xml():
    api = FakeApi(ex.SANDBOX_API, {"node/1": node(1, name="Café A", amenity="cafe")})
    plan = ex.build_plan(ex.select([review("node/1"), review("node/2", name="B")], {}, False), api, None, True, False)
    root = ET.fromstring(ex.osmchange(plan, 42))
    assert root.tag == "osmChange" and root.get("version") == "0.6"
    created = root.find("create/node")
    modified = root.find("modify/node")
    assert created.get("id") == "-1" and created.get("changeset") == "42" and created.get("version") is None
    assert modified.get("id") == "1" and modified.get("version") == "3" and modified.get("changeset") == "42"
    assert {t.get("k"): t.get("v") for t in modified.findall("tag")}["wheelchair"] == "yes"


def test_production_is_refused_without_explicit_flag(tmp_path):
    f = tmp_path / "reviews.json"
    f.write_text("[]", encoding="utf-8")
    assert ex.main([str(f), "--api", ex.PRODUCTION_API]) == 2
    assert ex.main([str(f), "--api", ex.PRODUCTION_API, "--allow-production", "--mirror"]) == 2


def test_upload_creates_uploads_and_closes_one_changeset(tmp_path, monkeypatch):
    calls = []

    class Resp:
        def __init__(self, text="", status=200):
            self.text, self.status_code, self.ok = text, status, status < 400

        def raise_for_status(self):
            pass

    class Session:
        headers: dict = {}

        def get(self, url, timeout):
            calls.append(("GET", url))
            return Resp('<osm><node id="1" version="3" lat="48.1" lon="11.5"><tag k="name" v="Café A"/>'
                        '<tag k="amenity" v="cafe"/></node></osm>')

        def put(self, url, data=None, headers=None, timeout=None):
            calls.append(("PUT", url, headers.get("Authorization")))
            return Resp("77" if url.endswith("/create") else "")

        def post(self, url, data=None, headers=None, timeout=None):
            calls.append(("POST", url, data))
            return Resp("<diffResult/>")

    monkeypatch.setattr(ex.requests, "Session", Session)
    monkeypatch.setenv("OSM_ACCESS_TOKEN", "t0k")
    f = tmp_path / "reviews.json"
    f.write_text(__import__("json").dumps([review("node/1")]), encoding="utf-8")
    assert ex.main([str(f), "--upload"]) == 0
    kinds = [(c[0], c[1].rsplit("/", 2)[-2:]) for c in calls]
    assert kinds == [("GET", ["node", "1"]), ("PUT", ["changeset", "create"]),
                     ("POST", ["77", "upload"]), ("PUT", ["77", "close"])]
    assert calls[1][2] == "Bearer t0k" and b'changeset="77"' in calls[2][2]
    assert (tmp_path / "reviews.osc").exists() and '"changeset": 77' in (tmp_path / "reviews.report.json").read_text(encoding="utf-8")


def test_unnamed_placeholder_is_not_written_as_a_name():
    plan = ex.build_plan(ex.select([review("node/5", name="Unnamed")], {}, False),
                         FakeApi(ex.SANDBOX_API, {}), None, mirror=True, overwrite=False)
    assert "name" not in plan.create[0].tags and plan.create[0].tags["amenity"] == "cafe"
