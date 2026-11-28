#!/usr/bin/env python3
"""Google Street View comparison set: Google views ONLY, for places of an evaluation dataset.

    python pipeline/google_streetview_test.py                 # all places of data/vlm_eval, 2 views each
    python pipeline/google_streetview_test.py --per-label 10  # smaller, balanced test

Writes data/vlm_eval_google/ (manifest, images, review.html) with street-side Google views aimed at
each entrance; rules in poi_pipeline/google_streetview.py (Google's own street imagery only, no
user photospheres / interiors, camera 3-25 m from the entrance). To put Google views in front of
the open photos inside an existing dataset instead, use pipeline/add_google_views.py.

Not open data: internal comparison only; never derive OpenStreetMap data from it.
Needs GOOGLE_MAPS_API_KEY in pipeline/.env.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import dotenv_values  # noqa: E402

from poi_pipeline.google_streetview import (  # noqa: E402,F401  (re-exported for tests)
    GoogleError,
    StreetViewClient,
    is_google_street_imagery,
    pick_panos,
    probe_points,
)
from poi_pipeline.http import build_session  # noqa: E402
from poi_pipeline.review import write_review_files  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", type=Path, default=Path("data/vlm_eval"))
    p.add_argument("--out", type=Path, default=Path("data/vlm_eval_google"))
    p.add_argument("--per-label", type=int, default=10_000, help="places per OSM rating; default all")
    p.add_argument("--per-place", type=int, default=2)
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

    if (args.out / "images").exists():
        shutil.rmtree(args.out / "images")
    (args.out / "images").mkdir(parents=True, exist_ok=True)
    client = StreetViewClient(build_session(3), key, per_place=args.per_place)
    out_entries: list[dict[str, Any]] = []
    no_pano: list[str] = []
    try:
        for e in chosen:
            cands = client.views_for(e["poi_id"], e["target_lat"], e["target_lon"], args.out,
                                     e["poi_id"].replace("/", "_"))
            if cands:
                out_entries.append({**{k: v for k, v in e.items() if k != "candidates"}, "candidates": cands})
            else:
                no_pano.append(e["poi_id"])
    except GoogleError as exc:
        print(f"error from Google: {exc}", file=sys.stderr)
        return 3

    (args.out / "vlm_input_manifest.json").write_text(json.dumps(out_entries, ensure_ascii=False, indent=2),
                                                      encoding="utf-8")
    (args.out / "pois_without_imagery.json").write_text(json.dumps(
        [{"poi_id": pid, "reason": "no_google_street_imagery_in_range"} for pid in no_pano], indent=2),
        encoding="utf-8")
    write_review_files(args.out, out_entries, "Google Street View comparison set (not open data)")
    print(f"{len(chosen)} places asked: {len(out_entries)} with images ({client.images} images), {len(no_pano)} "
          f"without Google street imagery in range; {client.skipped_user_photospheres} user photospheres skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
