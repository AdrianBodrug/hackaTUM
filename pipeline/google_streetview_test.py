#!/usr/bin/env python3
"""Small Google Street View comparison set for the VLM evaluation (kept apart from the open data).

    python pipeline/google_streetview_test.py --per-label 10

Reads data/vlm_eval/vlm_input_manifest.json, takes N places per OSM rating (seeded), finds the
nearest outdoor Street View panorama to each entrance target (metadata calls are free), and saves
one 640x640 view aimed at the target (FOV 70, pitch -5) to data/vlm_eval_google/, in the same
manifest format the vision lane reads.

Street View imagery is NOT open data: this folder is gitignored, must not be redistributed, and
nothing derived from it may be written to OpenStreetMap. Needs GOOGLE_MAPS_API_KEY in pipeline/.env.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402
from dotenv import dotenv_values  # noqa: E402

from poi_pipeline.geo import haversine_m, initial_bearing_deg  # noqa: E402
from poi_pipeline.http import atomic_write_bytes, build_session  # noqa: E402
from poi_pipeline.review import write_review_files  # noqa: E402

API = "https://maps.googleapis.com/maps/api/streetview"
LICENSE = "Google Street View (Google Maps Platform terms; not open, do not redistribute or use for OSM)"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", type=Path, default=Path("data/vlm_eval"))
    p.add_argument("--out", type=Path, default=Path("data/vlm_eval_google"))
    p.add_argument("--per-label", type=int, default=10, help="places per OSM rating (yes/limited/no)")
    p.add_argument("--radius", type=int, default=30, help="max metres from the entrance to the panorama")
    p.add_argument("--fov", type=int, default=70)
    p.add_argument("--pitch", type=int, default=-5)
    args = p.parse_args(argv)

    key = os.environ.get("GOOGLE_MAPS_API_KEY") or dotenv_values(Path(__file__).parent / ".env").get("GOOGLE_MAPS_API_KEY")
    if not key:
        print("error: set GOOGLE_MAPS_API_KEY in pipeline/.env", file=sys.stderr)
        return 2

    manifest = json.loads((args.source / "vlm_input_manifest.json").read_text(encoding="utf-8"))
    rng = random.Random(42)
    chosen = []
    for label in ("yes", "limited", "no"):
        group = sorted((e for e in manifest if e.get("ground_truth_wheelchair") == label), key=lambda e: e["poi_id"])
        rng.shuffle(group)
        chosen += group[: args.per_label]

    session = build_session(3)
    out_entries, no_pano, images = [], [], 0
    (args.out / "images").mkdir(parents=True, exist_ok=True)
    for e in chosen:
        tlat, tlon = e["target_lat"], e["target_lon"]
        meta = session.get(f"{API}/metadata", params={"location": f"{tlat},{tlon}", "radius": args.radius,
                                                      "source": "outdoor", "key": key}, timeout=30).json()
        if meta.get("status") != "OK":
            if meta.get("status") in ("REQUEST_DENIED", "OVER_QUERY_LIMIT", "INVALID_REQUEST"):
                print(f"error from Google: {meta.get('status')}: {meta.get('error_message', '')}", file=sys.stderr)
                return 3
            no_pano.append(e["poi_id"])
            continue
        plat, plon = meta["location"]["lat"], meta["location"]["lng"]
        dist = haversine_m(plat, plon, tlat, tlon)
        heading = initial_bearing_deg(plat, plon, tlat, tlon)
        img = session.get(API, params={"pano": meta["pano_id"], "size": "640x640", "heading": f"{heading:.1f}",
                                        "fov": args.fov, "pitch": args.pitch, "source": "outdoor",
                                        "return_error_code": "true", "key": key}, timeout=60)
        if img.status_code != 200 or not img.headers.get("Content-Type", "").startswith("image/"):
            print(f"  {e['poi_id']}: image request failed (HTTP {img.status_code})", file=sys.stderr)
            continue
        rel = f"images/{e['poi_id'].replace('/', '_')}_google.jpg"
        atomic_write_bytes(args.out / rel, img.content)
        images += 1
        out_entries.append({**{k: v for k, v in e.items() if k != "candidates"}, "candidates": [{
            "image_id": f"google:{meta['pano_id']}",
            "local_image_path": rel,
            "distance_meters": round(dist, 2),
            "angle_diff_degrees": 0.0,  # the view is requested facing the target
            "target_bearing_degrees": round(heading, 2),
            "camera_heading_degrees": None,  # already centred: consumers must not crop again
            "angle_source": None,
            "captured_at": f"{meta['date']}-01T00:00:00Z" if meta.get("date") else None,
            "is_pano": False, "source_is_pano": True,
            "pano_crop": {"yaw_deg": 0.0, "pitch_deg": args.pitch, "fov_deg": args.fov},
            "score": 1.0, "sequence_id": None,
            "mapillary_url": ("https://www.google.com/maps/@?api=1&map_action=pano"
                              f"&pano={meta['pano_id']}&heading={heading:.0f}&pitch={args.pitch}"),
            "creator_username": meta.get("copyright"),
            "license": LICENSE,
            "provider": "google",
        }]})

    (args.out / "vlm_input_manifest.json").write_text(json.dumps(out_entries, ensure_ascii=False, indent=2), encoding="utf-8")
    write_review_files(args.out, out_entries, "Google Street View comparison set (not open data)")
    print(f"{len(chosen)} places asked, {images} images saved, {len(no_pano)} without a Street View panorama "
          f"within {args.radius} m -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
