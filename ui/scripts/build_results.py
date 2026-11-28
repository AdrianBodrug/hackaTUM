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


# Public Overpass servers, tried in this order. They are often busy, so there is a second one.
OVERPASS_URLS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")


def check_osm(pois: list[dict]) -> None:
    """Fill ground_truth_wheelchair for places that have a wheelchair tag in OSM today.

    The pipeline's list of unrated places is a snapshot. A place tagged since then needs no AI draft and
    no new photo. One read-only Overpass query with the OSM ids; nothing is ever written to OSM.
    """
    import urllib.parse
    import urllib.request

    ids: dict[str, list[str]] = {"node": [], "way": [], "relation": []}
    for poi in pois:
        kind, _, number = poi["poi_id"].partition("/")
        if kind in ids and number.isdigit():
            ids[kind].append(number)
    parts = "".join(f"{kind}(id:{','.join(numbers)});" for kind, numbers in ids.items() if numbers)
    if not parts:
        print("check-osm: no OSM ids in this dataset, skipped", file=sys.stderr)
        return
    query = f"[out:json][timeout:60];({parts});out tags;"
    elements, problems = None, []
    for url in OVERPASS_URLS:
        request = urllib.request.Request(
            url, data=urllib.parse.urlencode({"data": query}).encode(),
            headers={"User-Agent": "wheelmap-prelabel-ui/0.1 (hackathon project)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                elements = json.load(response)["elements"]
            break
        except Exception as error:  # noqa: BLE001 - offline or busy server: try the next one
            problems.append(f"{urllib.parse.urlparse(url).netloc}: {error}")
    if elements is None:
        print(f"check-osm: Overpass could not be reached ({'; '.join(problems)}); kept the pipeline's snapshot",
              file=sys.stderr)
        return
    tags = {f"{e['type']}/{e['id']}": e.get("tags", {}).get("wheelchair") for e in elements}
    newly = 0
    for poi in pois:
        value = tags.get(poi["poi_id"])
        if value in RATINGS and poi.get("ground_truth_wheelchair") is None:
            poi["ground_truth_wheelchair"] = value
            newly += 1
    print(f"check-osm: {len(tags)} of {sum(map(len, ids.values()))} places found in OSM, "
          f"{newly} got a wheelchair tag since the pipeline ran")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pipeline_dir", type=Path, help="e.g. data/vlm_ready (contains vlm_input_manifest.json)")
    p.add_argument("predictions", type=Path, nargs="?", help="VLM answers, JSONL or JSON list (optional)")
    p.add_argument("--out", type=Path, default=Path("ui/public/data"))
    p.add_argument("--area", default=None, help="label shown in the UI, e.g. 'München Maxvorstadt'")
    p.add_argument("--name", default="results", help="file name without .json. Anything but 'results' is a second "
                   "dataset next to results.json, e.g. --name control")
    p.add_argument("--check-osm", action="store_true", help="ask Overpass (read-only) whether places got a "
                   "wheelchair tag since the pipeline ran, and record it as ground_truth_wheelchair")
    args = p.parse_args()

    manifest = json.loads((args.pipeline_dir / "vlm_input_manifest.json").read_text(encoding="utf-8"))
    without_path = args.pipeline_dir / "pois_without_imagery.json"
    without = json.loads(without_path.read_text(encoding="utf-8")) if without_path.exists() else []
    answers = {r["poi_id"]: to_ai(r) for r in read_rows(args.predictions)} if args.predictions else {}

    # An answer is only shown next to the photos it was made from. If the photos of a place were
    # replaced since the model ran (the answer names a photo that is no longer in the manifest),
    # the answer is stale and is left out: the place counts as "not looked at yet".
    stale = []
    pois = []
    for entry in manifest:
        answer = answers.get(entry["poi_id"])
        photo_ids = {str(c["image_id"]) for c in entry.get("candidates", [])}
        if answer and answer["image_id"] and answer["image_id"] not in photo_ids:
            stale.append(entry["poi_id"])
            answer = None
        pois.append({**entry, "ai": answer})
    pois += [{**entry, "candidates": [], "ai": None} for entry in without]

    for n, poi in enumerate(pois, start=1):
        if not poi.get("name"):
            poi["name"] = f"Entrance photo {n}" if args.name != "results" else "Unnamed"
    if args.check_osm:
        check_osm(pois)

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
    images = args.pipeline_dir / "images"
    if images.is_dir():
        shutil.copytree(images, args.out / "images", dirs_exist_ok=True)
    # Photos that are not under images/ (the control set keeps them next to its manifest) go into
    # a folder named after the dataset, so two datasets can never overwrite each other's files.
    for poi in pois:
        for cand in poi["candidates"]:
            rel = cand.get("local_image_path")
            if not rel or rel.startswith("images/") or not (args.pipeline_dir / rel).is_file():
                continue
            target = Path(args.name) / Path(rel).name
            (args.out / target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(args.pipeline_dir / rel, args.out / target)
            cand["local_image_path"] = target.as_posix()
    out_file = args.out / f"{args.name}.json"
    out_file.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    rated = sum(1 for poi in pois if poi["ai"])
    print(f"{len(pois)} places ({len(without)} without photo), {rated} with an AI answer -> {out_file}")
    if stale:
        print(f"warning: {len(stale)} answers were made from photos that are no longer in the manifest and were "
              f"left out, e.g. {stale[:3]}. Re-run the model on the new photos.", file=sys.stderr)
    if unmatched:
        print(f"warning: {len(unmatched)} answers match no place, e.g. {unmatched[:3]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
