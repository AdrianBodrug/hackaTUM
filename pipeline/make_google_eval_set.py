#!/usr/bin/env python3
"""A new evaluation set: Google Street View views of places that are ALREADY rated in OSM.

    python pipeline/make_google_eval_set.py --images 100 --out data/vlm_eval_google2

Places come from the scanner database (pipeline/SCANNER.md): every scanned place with
wheelchair=yes|limited|no, with its OSM entrance as camera target where one is known. Places that are
already in an evaluation set (data/vlm_eval*, data/eval/...) are skipped, so the new set is fresh
ground truth. Picks are balanced across yes / limited / no and spread over the map (at most
--per-tile places per z16 tile, in seeded random order), until --images Google views are downloaded.

Writes the same folder format as data/vlm_eval_google/: vlm_input_manifest.json (rated mode,
ground_truth_wheelchair set), pois_without_imagery.json, run_summary.json, review.html/.csv, images/.
Google imagery is not open data: use it to evaluate models, never to derive OSM tags.
"""

from __future__ import annotations

import argparse
import glob
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import text  # noqa: E402

from poi_pipeline.google_streetview import GoogleError, StreetViewClient  # noqa: E402
from poi_pipeline.http import build_session  # noqa: E402
from poi_pipeline.review import write_review_files  # noqa: E402
from scanner import db  # noqa: E402
from scanner.config import get_settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LABELS = ("yes", "limited", "no")


def known_eval_ids() -> set[str]:
    """poi_ids of every place already in an evaluation set (any manifest-like JSON list under data/)."""
    ids: set[str] = set()
    patterns = ["data/vlm_eval*/*.json", "data/eval/*.json", "data/eval/control/*.json"]
    for pattern in patterns:
        for path in glob.glob(str(ROOT / pattern)):
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if isinstance(data, list):
                ids |= {e["poi_id"] for e in data if isinstance(e, dict) and e.get("poi_id")}
    return ids


def rated_places(engine) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT osm_type, osm_id, name, category, category_key, wheelchair_status,
                   ST_Y(location) AS lat, ST_X(location) AS lon,
                   ST_Y(target_location) AS tlat, ST_X(target_location) AS tlon,
                   target_source, entrance_node_id, tile_x, tile_y
              FROM pois
             WHERE wheelchair_status IN ('yes', 'limited', 'no') AND removed_from_osm_at IS NULL
        """)).mappings().all()
    return [dict(r) for r in rows]


def pick_order(places: list[dict], per_tile: int, seed: int) -> list[dict]:
    """Seeded shuffle, at most `per_tile` per tile, then interleaved yes/limited/no."""
    rng = random.Random(seed)
    rng.shuffle(places)
    per = Counter()
    by_label: dict[str, list[dict]] = defaultdict(list)
    for p in places:
        key = (p["tile_x"], p["tile_y"])
        if per[key] < per_tile:
            per[key] += 1
            by_label[p["wheelchair_status"]].append(p)
    out = []
    while any(by_label.values()):
        for label in LABELS:
            if by_label[label]:
                out.append(by_label[label].pop(0))
    return out


def entry(p: dict, candidates: list[dict]) -> dict:
    poi_id = f"{p['osm_type']}/{p['osm_id']}"
    return {
        "poi_id": poi_id, "osm_url": f"https://www.openstreetmap.org/{poi_id}",
        "name": p["name"] or "Unnamed", "category": p["category"], "category_key": p["category_key"],
        "lat": round(p["lat"], 7), "lon": round(p["lon"], 7),
        "target_lat": round(p["tlat"], 7), "target_lon": round(p["tlon"], 7),
        "target_source": p["target_source"], "entrance_node_id": p["entrance_node_id"], "entrance_type": None,
        "ground_truth_wheelchair": p["wheelchair_status"], "candidates": candidates,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", type=int, default=100, help="stop after this many Google views")
    ap.add_argument("--per-place", type=int, default=2)
    ap.add_argument("--per-tile", type=int, default=1, help="at most this many places per z16 tile (spread)")
    ap.add_argument("--seed", type=int, default=20261128)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "vlm_eval_google2")
    args = ap.parse_args(argv)

    settings = get_settings()
    if not settings.google_maps_api_key:
        print("error: set GOOGLE_MAPS_API_KEY in pipeline/.env", file=sys.stderr)
        return 2
    engine = db.make_engine(settings.database_url)
    skip = known_eval_ids()
    pool = [p for p in rated_places(engine) if f"{p['osm_type']}/{p['osm_id']}" not in skip]
    order = pick_order(pool, args.per_tile, args.seed)
    print(f"{len(pool)} rated places not in any eval set ({len(skip)} skipped); {len(order)} after spreading")

    args.out.mkdir(parents=True, exist_ok=True)
    client = StreetViewClient(build_session(3), settings.google_maps_api_key, per_place=args.per_place)
    manifest, without, tried = [], [], 0
    try:
        for p in order:
            if client.images >= args.images:
                break
            tried += 1
            views = client.views_for(f"{p['osm_type']}/{p['osm_id']}", p["tlat"], p["tlon"], args.out,
                                     f"{p['osm_type']}{p['osm_id']}")
            views = views[: max(0, args.images - (client.images - len(views)))] if client.images > args.images else views
            e = entry(p, views)
            if views:
                manifest.append(e)
            else:
                without.append({**{k: v for k, v in e.items() if k != "candidates"}, "reason": "no_google_view"})
            if tried % 10 == 0:
                print(f"  {tried} places tried, {len(manifest)} with views, {client.images} images")
    except GoogleError as exc:
        print(f"error from Google: {exc}", file=sys.stderr)

    # Images beyond the target (from the last place) were trimmed from the manifest; drop their files too.
    used = {c["local_image_path"] for e in manifest for c in e["candidates"]}
    for f in (args.out / "images").glob("*_google_*.jpg"):
        if f"images/{f.name}" not in used:
            f.unlink()

    (args.out / "vlm_input_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out / "pois_without_imagery.json").write_text(json.dumps(without, ensure_ascii=False, indent=2), encoding="utf-8")
    labels = Counter(e["ground_truth_wheelchair"] for e in manifest)
    images = sum(len(e["candidates"]) for e in manifest)
    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "scanner database (rated places), Google Street View views aimed at the entrance",
        "skipped_known_eval_places": len(skip), "places_tried": tried, "places_with_views": len(manifest),
        "places_without_views": len(without), "images": images,
        "ground_truth_labels": {k: labels.get(k, 0) for k in LABELS},
        "targets_at_entrance": sum(e["target_source"] == "entrance" for e in manifest),
        "seed": args.seed, "per_place": args.per_place, "per_tile": args.per_tile,
        "license": "Google Maps Platform terms: not open data, evaluation only, never derive OSM data",
        "skipped_user_photospheres": client.skipped_user_photospheres,
    }
    (args.out / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_review_files(args.out, manifest, "Evaluation set 2: rated places, Google Street View")
    print(json.dumps({k: summary[k] for k in ("places_tried", "places_with_views", "images", "ground_truth_labels",
                                              "targets_at_entrance")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
