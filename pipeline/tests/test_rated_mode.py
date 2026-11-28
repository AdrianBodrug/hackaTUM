"""Rated (evaluation) mode: ground-truth selection, balanced sampling, and scoring."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from poi_pipeline.config import BBox  # noqa: E402
from poi_pipeline.evaluation import evaluate, normalise  # noqa: E402
from poi_pipeline.overpass import build_poi_query, load_pois_from_geojson, parse_pois  # noqa: E402
from poi_pipeline.pipeline import take_balanced  # noqa: E402

REPO = Path(__file__).resolve().parents[2]

ELEMENTS = {"elements": [
    {"type": "node", "id": 1, "lat": 48, "lon": 11, "tags": {"amenity": "cafe", "wheelchair": "yes"}},
    {"type": "node", "id": 2, "lat": 48, "lon": 11, "tags": {"amenity": "cafe", "wheelchair": "no"}},
    {"type": "node", "id": 3, "lat": 48, "lon": 11, "tags": {"amenity": "cafe", "wheelchair": "designated"}},
    {"type": "node", "id": 4, "lat": 48, "lon": 11, "tags": {"amenity": "cafe"}},
]}


def test_rated_query_and_parse():
    q = build_poi_query(BBox.parse("1,2,3,4"), ["cafe"], True, 60, mode="rated")
    assert '["wheelchair"~"^(yes|limited|no)$"]' in q and "!" not in q
    rated = parse_pois(ELEMENTS, ["cafe"], mode="rated")
    assert {(p.osm_id, p.wheelchair) for p in rated} == {(1, "yes"), (2, "no")}
    unrated = parse_pois(ELEMENTS, ["cafe"], mode="unrated")
    assert [(p.osm_id, p.wheelchair) for p in unrated] == [(4, None)]


def test_balanced_sample_round_robins_labels():
    data = {"elements": [
        {"type": "node", "id": i, "lat": 48, "lon": 11, "tags": {"amenity": "cafe", "wheelchair": w}}
        for i, w in enumerate(["yes"] * 20 + ["limited"] * 2 + ["no"] * 5)
    ]}
    pois = parse_pois(data, ["cafe"], mode="rated")
    sample = take_balanced(pois, 9)
    counts = {w: sum(p.wheelchair == w for p in sample) for w in ("yes", "limited", "no")}
    # order limited → no → yes; once limited runs out the others share its slots
    assert counts == {"yes": 3, "limited": 2, "no": 4}
    assert [p.osm_id for p in take_balanced(pois, 9)] == [p.osm_id for p in sample]  # reproducible


@pytest.mark.skipif(not (REPO / "data/osm/rated.geojson").exists(), reason="repo data not present")
def test_repo_rated_geojson_loads():
    pois = load_pois_from_geojson(REPO / "data/osm/rated.geojson", BBox.parse("48.0,11.3,48.3,11.8"),
                                  None, mode="rated")
    assert len(pois) > 1000 and {p.wheelchair for p in pois} == {"yes", "limited", "no"}


def test_evaluate_metrics():
    truth = {"a": "yes", "b": "no", "c": "limited", "d": "no", "e": "yes", "f": "no"}
    preds = {"a": "yes", "b": "yes", "c": "no", "d": "no", "e": "unclear"}  # f missing
    m = evaluate(truth, preds)
    assert m["places_without_prediction"] == 1 and m["abstentions"] == 1
    assert m["accuracy_when_answered"] == 0.5          # a, d correct of 4 answered
    assert m["false_green"] == 1                         # b
    assert m["steps_visible_precision"] == 1.0           # c, d flagged, both truly have steps
    assert m["steps_visible_recall"] == pytest.approx(2 / 3, abs=1e-3)  # b missed
    assert m["false_green_rate"] == 0.5


def test_normalise_predictions():
    assert normalise("No ") == "no" and normalise(None) == "unclear" and normalise("abstain") == "unclear"
    with pytest.raises(ValueError):
        normalise("maybe")


def test_rated_mode_never_writes_into_output_dir(monkeypatch):
    sys.path.insert(0, str(REPO / "pipeline"))
    import fetch_and_filter_pois as cli

    monkeypatch.setenv("OUTPUT_DIR", "./data/vlm_ready")  # as set in a typical .env
    s = cli.load_settings(cli.parse_args(["--rated"]))
    assert s.poi_mode == "rated" and s.output_dir == s.eval_output_dir != Path("./data/vlm_ready")
    s = cli.load_settings(cli.parse_args(["--rated", "--output-dir", "x"]))
    assert s.output_dir == Path("x")
    assert cli.load_settings(cli.parse_args([])).output_dir == Path("./data/vlm_ready")
