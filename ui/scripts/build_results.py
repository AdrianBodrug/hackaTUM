"""Join pipeline output and VLM answers into the results.json the UI reads.

    python3 ui/scripts/build_results.py data/vlm_ready predictions.jsonl --out ui/public/data

Reads vlm_input_manifest.json and (if present) pois_without_imagery.json from the pipeline folder.
Format of the VLM answers: docs/data-contract.md. No dependencies beyond the standard library.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

RATINGS = {"yes", "limited", "no"}
STEPS = {"0", "1", "2+"}
UNCLEAR = "unclear"


def read_rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    return json.loads(text) if text.startswith("[") else [json.loads(line) for line in text.splitlines() if line.strip()]


def to_ai(row: dict) -> dict:
    rating = str(row.get("rating", row.get("prediction")) or "").strip().lower()
    rating = rating if rating in RATINGS else UNCLEAR
    steps = str(row.get("step_count", "")).strip()
    confidence = row.get("confidence")
    return {
        "model": str(row.get("model") or "unknown model"),
        "image_id": str(row["image_id"]) if row.get("image_id") else None,
        "entrance_visible": bool(row.get("entrance_visible", rating != UNCLEAR)),
        "name_match": row.get("name_match") if isinstance(row.get("name_match"), bool) else None,
        "step_count": steps if steps in STEPS else UNCLEAR,
        "ramp_visible": bool(row.get("ramp_visible", False)),
        "rating": rating,
        "confidence": min(1.0, max(0.0, float(confidence))) if isinstance(confidence, (int, float)) else None,
        "reasoning": str(row.get("reasoning") or ""),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pipeline_dir", type=Path, help="e.g. data/vlm_ready (contains vlm_input_manifest.json)")
    p.add_argument("predictions", type=Path, nargs="?", help="VLM answers, JSONL or JSON list (optional)")
    p.add_argument("--out", type=Path, default=Path("ui/public/data"))
    p.add_argument("--area", default=None, help="label shown in the UI, e.g. 'München Maxvorstadt'")
    args = p.parse_args()

    manifest = json.loads((args.pipeline_dir / "vlm_input_manifest.json").read_text(encoding="utf-8"))
    without_path = args.pipeline_dir / "pois_without_imagery.json"
    without = json.loads(without_path.read_text(encoding="utf-8")) if without_path.exists() else []
    answers = {r["poi_id"]: to_ai(r) for r in read_rows(args.predictions)} if args.predictions else {}

    pois = [{**entry, "ai": answers.get(entry["poi_id"])} for entry in manifest]
    pois += [{**entry, "candidates": [], "ai": None} for entry in without]

    known = {poi["poi_id"] for poi in pois}
    unmatched = sorted(set(answers) - known)
    doc = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mock": False,
        "area": args.area,
        "attribution": {"osm": "© OpenStreetMap contributors, ODbL 1.0", "images": "Mapillary, CC-BY-SA 4.0"},
        "pois": pois,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    images = args.pipeline_dir / "images"
    if images.is_dir():
        shutil.copytree(images, args.out / "images", dirs_exist_ok=True)

    rated = sum(1 for poi in pois if poi["ai"])
    print(f"{len(pois)} places ({len(without)} without photo), {rated} with an AI answer -> {args.out / 'results.json'}")
    if unmatched:
        print(f"warning: {len(unmatched)} answers match no place, e.g. {unmatched[:3]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
