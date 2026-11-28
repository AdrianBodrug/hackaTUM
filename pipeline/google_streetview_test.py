#!/usr/bin/env python3
"""Google Street View comparison set for the VLM evaluation (kept apart from the open data).

    python pipeline/google_streetview_test.py                 # all places of data/vlm_eval, 2 views each
    python pipeline/google_streetview_test.py --per-label 10  # smaller, balanced test

Reads data/vlm_eval/vlm_input_manifest.json and looks for Street View panoramas near each entrance
target by probing the target plus 8 points on a 12 m ring around it (metadata calls are free).

* Only Google's own street imagery is used ("(c) <year> Google", 22-character pano ids).
  Photospheres uploaded by users or businesses are excluded: they are mostly shop interiors,
  and we need the entrance seen from the street.
* The panorama must be 3-25 m from the entrance (closer gives a meaningless viewing direction).
* Up to --per-place views from different panoramas (at least 4 m apart) are saved as 640x640,
  FOV 70, pitch -5 (slightly down, for steps), aimed at the entrance.

Output goes to data/vlm_eval_google/ in the manifest format the vision lane reads.
Street View imagery is NOT open data: internal comparison only, never redistribute it outside the
(private) team repository, and never write anything derived from it to OpenStreetMap.
Needs GOOGLE_MAPS_API_KEY in pipeline/.env.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import dotenv_values  # noqa: E402

from poi_pipeline.geo import haversine_m, initial_bearing_deg  # noqa: E402
from poi_pipeline.http import atomic_write_bytes, build_session  # noqa: E402
from poi_pipeline.review import write_review_files  # noqa: E402

API = "https://maps.googleapis.com/maps/api/streetview"
LICENSE = "Google Street View (Google Maps Platform terms; not open, do not redistribute or use for OSM)"
FATAL = {"REQUEST_DENIED", "OVER_QUERY_LIMIT", "INVALID_REQUEST"}


def probe_points(lat: float, lon: float, ring_m: float = 12.0) -> list[tuple[float, float]]:
    """The target plus 8 points on a ring around it, to find panoramas on every side."""
    pts = [(lat, lon)]
    for b in range(0, 360, 45):
        dlat = ring_m * math.cos(math.radians(b)) / 111_195
        dlon = ring_m * math.sin(math.radians(b)) / (111_195 * math.cos(math.radians(lat)))
        pts.append((lat + dlat, lon + dlon))
    return pts


def is_google_street_imagery(pano_id: str, meta: dict[str, Any]) -> bool:
    """Google's own car/trekker imagery. User photospheres have long "CAoS..." ids and other credits."""
    return "google" in str(meta.get("copyright", "")).lower() and len(pano_id) == 22


def pick_panos(
    panos: dict[str, dict[str, Any]], tlat: float, tlon: float, k: int, dmin: float, dmax: float
) -> list[tuple[dict[str, Any], float]]:
    """Up to ``k`` panoramas within [dmin, dmax] m of the target, ~10 m first, at least 4 m apart."""
    scored = []
    for m in panos.values():
        d = haversine_m(m["location"]["lat"], m["location"]["lng"], tlat, tlon)
        if dmin <= d <= dmax:
            scored.append((abs(d - 10.0), d, m))
    scored.sort(key=lambda t: t[0])
    out: list[tuple[dict[str, Any], float]] = []
    for _, d, m in scored:
        far_enough = all(
            haversine_m(m["location"]["lat"], m["location"]["lng"], o["location"]["lat"], o["location"]["lng"]) >= 4
            for o, _ in out)
        if far_enough:
            out.append((m, round(d, 2)))
        if len(out) == k:
            break
    return out


def candidate(meta: dict[str, Any], rel: str, dist: float, heading: float, fov: int, pitch: int) -> dict[str, Any]:
    pid = meta["pano_id"]
    return {
        "image_id": f"google:{pid}",
        "local_image_path": rel,
        "distance_meters": dist,
        "angle_diff_degrees": 0.0,  # the view is requested facing the target
        "target_bearing_degrees": round(heading, 2),
        "camera_heading_degrees": None,  # already centred: consumers must not crop again
        "angle_source": None,
        "captured_at": f"{meta['date']}-01T00:00:00Z" if meta.get("date") else None,
        "is_pano": False,
        "source_is_pano": True,
        "pano_crop": {"yaw_deg": 0.0, "pitch_deg": pitch, "fov_deg": fov},
        "score": 1.0,
        "sequence_id": None,
        "mapillary_url": ("https://www.google.com/maps/@?api=1&map_action=pano"
                          f"&pano={pid}&heading={heading:.0f}&pitch={pitch}"),
        "creator_username": meta.get("copyright"),
        "license": LICENSE,
        "provider": "google",
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", type=Path, default=Path("data/vlm_eval"))
    p.add_argument("--out", type=Path, default=Path("data/vlm_eval_google"))
    p.add_argument("--per-label", type=int, default=10_000, help="places per OSM rating; default all")
    p.add_argument("--per-place", type=int, default=2, help="views from different panoramas per place")
    p.add_argument("--min-distance", type=float, default=3.0)
    p.add_argument("--max-distance", type=float, default=25.0)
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
    if (args.out / "images").exists():
        shutil.rmtree(args.out / "images")  # rebuild from scratch: no stale interior shots
    (args.out / "images").mkdir(parents=True, exist_ok=True)

    out_entries: list[dict[str, Any]] = []
    no_pano: list[str] = []
    images = skipped_user = 0
    for e in chosen:
        tlat, tlon = e["target_lat"], e["target_lon"]
        panos: dict[str, dict[str, Any]] = {}
        for qlat, qlon in probe_points(tlat, tlon):
            meta = session.get(f"{API}/metadata", params={"location": f"{qlat},{qlon}", "radius": 20,
                                                          "source": "outdoor", "key": key}, timeout=30).json()
            if meta.get("status") in FATAL:
                print(f"error from Google: {meta['status']}: {meta.get('error_message', '')}", file=sys.stderr)
                return 3
            if meta.get("status") == "OK":
                panos[meta["pano_id"]] = meta
        official = {pid: m for pid, m in panos.items() if is_google_street_imagery(pid, m)}
        skipped_user += len(panos) - len(official)
        picked = pick_panos(official, tlat, tlon, args.per_place, args.min_distance, args.max_distance)
        cands = []
        for meta, dist in picked:
            heading = initial_bearing_deg(meta["location"]["lat"], meta["location"]["lng"], tlat, tlon)
            img = session.get(API, params={"pano": meta["pano_id"], "size": "640x640", "heading": f"{heading:.1f}",
                                            "fov": args.fov, "pitch": args.pitch, "source": "outdoor",
                                            "return_error_code": "true", "key": key}, timeout=60)
            if img.status_code != 200 or not img.headers.get("Content-Type", "").startswith("image/"):
                print(f"  {e['poi_id']}: image request failed (HTTP {img.status_code})", file=sys.stderr)
                continue
            rel = f"images/{e['poi_id'].replace('/', '_')}_google_{len(cands) + 1}.jpg"
            atomic_write_bytes(args.out / rel, img.content)
            images += 1
            cands.append(candidate(meta, rel, dist, heading, args.fov, args.pitch))
        if cands:
            out_entries.append({**{k: v for k, v in e.items() if k != "candidates"}, "candidates": cands})
        else:
            no_pano.append(e["poi_id"])

    (args.out / "vlm_input_manifest.json").write_text(json.dumps(out_entries, ensure_ascii=False, indent=2),
                                                      encoding="utf-8")
    (args.out / "pois_without_imagery.json").write_text(json.dumps(
        [{"poi_id": pid, "reason": "no_google_street_imagery_in_range"} for pid in no_pano], indent=2),
        encoding="utf-8")
    write_review_files(args.out, out_entries, "Google Street View comparison set (not open data)")
    print(f"{len(chosen)} places asked: {len(out_entries)} with images ({images} images), {len(no_pano)} without "
          f"Google street imagery {args.min_distance:g}-{args.max_distance:g} m from the entrance; "
          f"{skipped_user} user-uploaded photospheres skipped -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
