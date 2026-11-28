#!/usr/bin/env python3
"""Add Google Street View views to an existing dataset folder, as the FIRST candidates of each place.

    python pipeline/add_google_views.py data/vlm_ready data/vlm_eval

For every place in the folder (vlm_input_manifest.json AND pois_without_imagery.json) up to 2
street-side Google views aimed at the entrance are fetched (rules in poi_pipeline/google_streetview.py)
and saved as images/{osm_id}_google_N.jpg. They are put first in ``candidates``; the existing
Mapillary / Panoramax / Wikimedia candidates stay behind them as fallback. Places that had no open
photo but get a Google view move from pois_without_imagery.json into the manifest.

Re-running replaces earlier Google candidates. Needs GOOGLE_MAPS_API_KEY in pipeline/.env.
Google imagery is not open: never derive OSM data from candidates with provider "google".
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import dotenv_values  # noqa: E402
from tqdm import tqdm  # noqa: E402

from poi_pipeline.google_streetview import GoogleError, StreetViewClient  # noqa: E402
from poi_pipeline.http import build_session  # noqa: E402
from poi_pipeline.review import write_review_files  # noqa: E402


def _entry_from_without(w: dict[str, Any]) -> dict[str, Any]:
    """A pois_without_imagery.json row → a full manifest entry (aimed at its OSM point)."""
    osm_type = w["poi_id"].split("/")[0]
    return {
        "poi_id": w["poi_id"], "osm_url": w.get("osm_url") or f"https://www.openstreetmap.org/{w['poi_id']}",
        "name": w.get("name") or "Unnamed", "category": w.get("category") or "other",
        "category_key": w.get("category_key", "amenity"), "lat": w["lat"], "lon": w["lon"],
        "target_lat": w.get("target_lat", w["lat"]), "target_lon": w.get("target_lon", w["lon"]),
        "target_source": w.get("target_source", "poi") if "target_lat" in w else "poi",
        "entrance_node_id": None, "entrance_type": None,
        "ground_truth_wheelchair": w.get("ground_truth_wheelchair"),
        "candidates": [], "_osm_type": osm_type,
    }


def process(folder: Path, client: StreetViewClient) -> None:
    manifest = json.loads((folder / "vlm_input_manifest.json").read_text(encoding="utf-8"))
    without_path = folder / "pois_without_imagery.json"
    without = json.loads(without_path.read_text(encoding="utf-8")) if without_path.exists() else []

    # Drop Google candidates and files from an earlier run, so re-running is clean.
    for old in (folder / "images").glob("*_google_*.jpg"):
        old.unlink()
    for e in manifest:
        e["candidates"] = [c for c in e["candidates"] if c.get("provider") != "google"]

    places = manifest + [_entry_from_without(w) for w in without]
    gained, with_google = 0, 0
    for e in tqdm(places, desc=f"Street View {folder.name}", unit="place"):
        prefix = e["poi_id"].split("/", 1)[1]  # same naming as the pipeline: {osm_id}_...
        views = client.views_for(e["poi_id"], e["target_lat"], e["target_lon"], folder, prefix)
        if views:
            with_google += 1
            gained += not e["candidates"]
        e["candidates"] = views + e["candidates"]  # Google first, open photos as fallback
        e.pop("_osm_type", None)

    new_manifest = [e for e in places if e["candidates"]]
    keep_ids = {e["poi_id"] for e in new_manifest}
    new_without = [w for w in without if w["poi_id"] not in keep_ids]
    (folder / "vlm_input_manifest.json").write_text(json.dumps(new_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    without_path.write_text(json.dumps(new_without, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_path = folder / "run_summary.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        summary["google_street_view"] = {
            "places_with_google_view": with_google, "places_gained": gained,
            "candidate_order": "google first, then mapillary/panoramax/wikimedia",
            "license": "Google Maps Platform terms: not open, never derive OSM data from provider=google",
        }
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    rated = any(e.get("ground_truth_wheelchair") for e in new_manifest)
    write_review_files(folder, new_manifest, ("Evaluation set: rated places" if rated else "VLM input: unrated places")
                       + " (Google Street View first)")
    print(f"{folder}: {len(new_manifest)} places with photos ({with_google} with a Google view, "
          f"{gained} of them had no open photo before), {len(new_without)} still without")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folders", nargs="+", type=Path)
    p.add_argument("--per-place", type=int, default=2)
    args = p.parse_args(argv)
    key = os.environ.get("GOOGLE_MAPS_API_KEY") or dotenv_values(Path(__file__).parent / ".env").get("GOOGLE_MAPS_API_KEY")
    if not key:
        print("error: set GOOGLE_MAPS_API_KEY in pipeline/.env", file=sys.stderr)
        return 2
    client = StreetViewClient(build_session(3), key, per_place=args.per_place)
    try:
        for folder in args.folders:
            process(folder, client)
    except GoogleError as exc:
        print(f"error from Google: {exc}", file=sys.stderr)
        return 3
    print(f"{client.images} Google images downloaded; {client.skipped_user_photospheres} user photospheres skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
