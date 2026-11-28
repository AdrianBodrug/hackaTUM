"""pipeline/osm_bridge.py: what the UI's "Send to OpenStreetMap" would do. No network."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import export_osm as ex  # noqa: E402
import osm_bridge as bridge  # noqa: E402


def review(poi_id="node/1", status="confirmed", rating="yes", **extra):
    return {"poi_id": poi_id, "status": status, "rating": rating, "reviewed_at": "2026-11-28T15:00:00Z",
            "photo_providers": ["google"], "name": "Café A", "category": "cafe", "category_key": "amenity",
            "lat": 48.15, "lon": 11.57, **extra}


class Fake(bridge.PrefetchedApi):
    """A server with a fixed set of elements. Records every write."""

    def __init__(self, base, elements, token=None):
        super().__init__(base, token)
        self.cache = {}
        self.elements = elements
        self.calls = []

    def prefetch(self, ids):
        for kind, osm_id in ids:
            self.cache[(kind, osm_id)] = self.elements.get(f"{kind}/{osm_id}")

    def account(self):
        return None            # the token has no permission to read the account's name

    def may_write(self):
        return bool(self.token)

    def create_changeset(self, tags):
        self.calls.append(("create", tags))
        return 55

    def upload(self, changeset, osc):
        self.calls.append(("upload", changeset, osc))
        return '<diffResult><node old_id="-1" new_id="9001" new_version="1"/><node old_id="2" new_id="2" new_version="4"/></diffResult>'

    def close(self, changeset):
        self.calls.append(("close", changeset))


def servers(token=None):
    sandbox = Fake(ex.SANDBOX_API, {
        "node/2": ex.Element("node", 2, 3, {"name": "Café A", "amenity": "cafe"}, 48.15, 11.57),
        "node/3": ex.Element("node", 3, 1, {"name": "Café A", "wheelchair": "no"}, 48.15, 11.57),
    }, token)
    live = Fake(ex.PRODUCTION_API, {"node/1": ex.Element("node", 1, 7, {"name": "Café A", "amenity": "cafe"}, 48.15, 11.57)})
    return sandbox, live


REVIEWS = [
    review("node/1"),                                  # not in the sandbox -> test copy
    review("node/2", status="corrected", rating="limited"),   # exists -> tag added
    review("node/3"),                                  # sandbox says something else -> left alone
    review("node/4", status="entrance_not_visible", rating=None),
    review("upload/ab12cd34"),                         # not an OSM place
]


def test_preview_says_what_would_happen_and_sends_nothing():
    sandbox, live = servers()
    result = bridge.preview(REVIEWS, target=sandbox, live=live)
    assert (result["create"], result["modify"], result["changes"]) == (1, 1, 2)
    assert [p["action"] for p in result["places"]] == ["create", "modify", "skipped", "skipped", "skipped"]
    assert "different rating (no)" in result["places"][2]["detail"]
    assert "not rated by a human" in result["places"][3]["detail"]
    assert "not a place from OpenStreetMap" in result["places"][4]["detail"]
    assert result["connected"] is False and result["target"].endswith("dev.openstreetmap.org")
    assert bridge.preview(REVIEWS, target=servers(token="t0k")[0], live=live)["connected"] is True
    assert sandbox.calls == []


def test_send_makes_one_changeset_and_reports_where_the_places_are():
    sandbox, live = servers(token="t0k")
    result = bridge.send(REVIEWS, "t0k", target=sandbox, live=live)
    assert [c[0] for c in sandbox.calls] == ["create", "upload", "close"]
    assert "(sandbox test)" in sandbox.calls[0][1]["comment"]
    osc = sandbox.calls[1][2].decode()
    assert osc.count('k="wheelchair"') == 2 and 'v="limited"' in osc and 'changeset="55"' in osc
    assert result["changeset"] == 55 and result["changeset_url"].endswith("/changeset/55")
    assert result["places"][0]["sandbox_url"].endswith("/node/9001")
    assert result["places"][1]["sandbox_url"].endswith("/node/2")


def test_send_needs_a_token_and_refuses_the_real_osm():
    sandbox, live = servers()
    with pytest.raises(PermissionError):
        bridge.send(REVIEWS, None, target=sandbox, live=live)
    with pytest.raises(PermissionError):
        bridge.send(REVIEWS, "t0k", target=Fake(ex.PRODUCTION_API, {}, "t0k"), live=live)
    assert sandbox.calls == []


def test_nothing_to_send_opens_no_changeset():
    sandbox, live = servers(token="t0k")
    result = bridge.send([REVIEWS[2], REVIEWS[3]], "t0k", target=sandbox, live=live)
    assert result["changes"] == 0 and result["changeset"] is None and sandbox.calls == []


def test_input_is_checked():
    sandbox, live = servers()
    with pytest.raises(ValueError):
        bridge.preview({"not": "a list"}, target=sandbox, live=live)
    with pytest.raises(ValueError):
        bridge.preview([review(f"node/{i}") for i in range(bridge.MAX_PLACES + 1)], target=sandbox, live=live)
