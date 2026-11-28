"""Build ui/public/mock/results.json (30 POIs in Maxvorstadt) for UI development.

Places (id, name, category, position, existing wheelchair tag) are real, taken from data/osm/*.geojson.
Everything else (images, AI answers, reviews) is INVENTED. Run from the repo root:

    python3 ui/scripts/make_mock.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ui" / "public" / "mock"
BBOX = (48.146, 11.565, 48.154, 11.580)  # south, west, north, east: Maxvorstadt
MODEL = "mock-vlm-v0"


def point(geom: dict) -> tuple[float, float] | None:
    """(lat, lon) of a Point, or the mean of the outer ring's corners for anything else."""
    c = geom["coordinates"]
    if geom["type"] == "Point":
        return c[1], c[0]
    while isinstance(c[0][0], list):
        c = c[0]
    return sum(p[1] for p in c) / len(c), sum(p[0] for p in c) / len(c)


def load(name: str) -> list[dict]:
    pois = []
    for f in json.loads((ROOT / "data" / "osm" / name).read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        lat, lon = point(f["geometry"])
        key = "amenity" if p.get("amenity") else "shop"
        if not (BBOX[0] <= lat <= BBOX[2] and BBOX[1] <= lon <= BBOX[3]) or not p.get(key):
            continue
        pois.append(
            {
                "poi_id": f["id"],
                "osm_url": f"https://www.openstreetmap.org/{f['id']}",
                "name": p.get("name") or "Unnamed",
                "category": p[key],
                "category_key": key,
                "lat": round(lat, 7),
                "lon": round(lon, 7),
                "ground_truth_wheelchair": p.get("wheelchair"),
            }
        )
    return sorted(pois, key=lambda x: x["poi_id"])


def spread(pois: list[dict], n: int) -> list[dict]:
    """n places, evenly spaced through the sorted list (deterministic, mixed categories)."""
    step = len(pois) / n
    return [pois[int(i * step)] for i in range(n)]


def candidates(n: int, idx: int, picture: str, *, bare: bool = False) -> list[dict]:
    out = []
    for k in range(n):
        image_id = f"mock-{idx:02d}-{k + 1}"
        out.append(
            {
                "image_id": image_id,
                "local_image_path": f"images/{picture if k == 0 else 'street'}.svg",
                "mapillary_url": f"https://www.mapillary.com/app/?pKey={image_id}",
                "captured_at": None if bare else f"{2021 + (idx + k) % 5}-{1 + (idx * 3 + k) % 12:02d}-14T10:21:04Z",
                "creator_username": None if bare else f"mock_mapper_{1 + (idx + k) % 4}",
                "distance_meters": round(4.5 + ((idx * 7 + k * 5) % 15) + 0.1 * (idx % 10), 1),
                "license": "CC-BY-SA 4.0",
            }
        )
    return out


def ai(rating, steps, conf, reasoning, *, entrance=True, name=True, ramp=False, exact=None):
    return {
        "model": MODEL,
        "image_id": None,  # filled in below: the candidate the answer is based on
        "entrance_visible": entrance,
        "name_match": name,
        "step_count": steps,
        "ramp_visible": ramp,
        "rating": rating,
        "confidence": conf,
        "reasoning": reasoning,
        "profile": entrance_profile(steps, exact, ramp),
    }


def entrance_profile(steps: str, exact: int | None, ramp: bool) -> dict:
    """Optional detailed entrance profile (docs/data-contract.md). Invented, but consistent with the steps."""
    if steps == "unclear":
        return {"step_count_exact": None, "step_height": "unclear", "threshold": "unclear", "door": "unclear",
                "width_class": "unclear", "obstacles": []}
    n = exact if exact is not None else {"0": 0, "1": 1, "2+": 3}[steps]
    return {
        "step_count_exact": n,
        "step_height": "not_applicable" if n == 0 else "low_up_to_7cm" if n == 1 and ramp else "high_over_7cm",
        "threshold": ["none", "low", "none", "high"][n % 4] if n == 0 else "low",
        "door": ["automatic", "manual_light", "manual_heavy"][n % 3],
        "width_class": ["wide", "standard", "narrow", "standard"][n % 4],
        "obstacles": [[], ["display_stand"], [], ["doormat", "bicycle_rack"]][n % 4],
    }


def review(status="unreviewed", rating=None, at=None):
    return {"status": status, "rating": rating, "reviewed_at": at}


YES = "Level entrance, the door threshold is flush with the pavement. The sign above the door matches the place name."
RAMP = "One step at the door, but a fixed ramp with a handrail runs along the facade to the entrance."
ONE = "A single step of roughly 10 cm in front of the door. No ramp visible."
ONE_RAMP = "One step at the main door. A folding ramp is leaning next to the entrance, so access probably needs staff help."
MANY = "Three steps lead up to the entrance. No ramp or lift visible in the photo."
WRONG = "Stairs lead up to a door, but the sign shows a different name. This may be the neighbouring entrance."
HIDDEN = "The photo shows the street and facade, but no entrance of this place can be identified."
BLOCKED = "A door is visible, but a parked van hides the ground in front of it, so steps cannot be counted. No sign readable."

# (n_images, picture, ai block or None, review). First 22 rows: unrated places. Last 8: rated places.
ROWS = [
    (2, "step0", ai("yes", "0", 0.91, YES), review()),
    (1, "step0", ai("yes", "0", 0.86, YES), review()),
    (3, "step0", ai("yes", "0", 0.78, YES), review()),
    (1, "ramp", ai("yes", "1", 0.74, RAMP, ramp=True), review()),
    (2, "step1", ai("limited", "1", 0.71, ONE), review()),
    (1, "step1", ai("limited", "1", None, ONE, name=None), review()),  # model gave no confidence
    (1, "ramp", ai("limited", "1", 0.62, ONE_RAMP, ramp=True), review()),
    (2, "step2", ai("no", "2+", 0.88, MANY), review()),
    (1, "step2", ai("no", "2+", 0.67, MANY, exact=2), review()),
    (1, "step2", ai("no", "2+", 0.41, WRONG, name=False, exact=5), review()),
    (1, "street", ai("unclear", "unclear", 0.20, HIDDEN, entrance=False, name=None), review()),
    (2, "blocked", ai("unclear", "unclear", 0.35, BLOCKED, name=None), review()),
    (1, "step0", ai("yes", "0", 0.83, YES), review("confirmed", "yes", "2026-11-28T14:02:11Z")),
    (1, "step2", ai("no", "2+", 0.79, MANY), review("confirmed", "no", "2026-11-28T14:03:40Z")),
    (2, "step1", ai("limited", "1", 0.66, ONE), review("confirmed", "limited", "2026-11-28T14:05:02Z")),
    (1, "step1", ai("yes", "0", 0.58, YES), review("corrected", "limited", "2026-11-28T14:06:30Z")),
    (1, "ramp", ai("no", "2+", 0.52, MANY), review("corrected", "yes", "2026-11-28T14:08:15Z")),
    (1, "street", ai("limited", "1", 0.31, ONE, name=None), review("entrance_not_visible", None, "2026-11-28T14:09:47Z")),
    (2, "step0", None, review()),  # image found, VLM has not run yet
    (1, "street", None, review()),  # image without date and creator
    (0, "", None, review()),  # no usable image: later a volunteer mission
    (0, "", None, review()),
    # ---- rated places (evaluation set): ground_truth_wheelchair is set ----
    (1, "step0", ai("yes", "0", 0.89, YES), review()),  # truth yes
    (1, "step0", ai("yes", "0", 0.81, YES), review("confirmed", "yes", "2026-11-28T14:11:20Z")),  # truth yes
    (2, "step1", ai("limited", "1", 0.64, ONE), review()),  # truth yes: model too strict
    (1, "step1", ai("limited", "1", 0.72, ONE), review()),  # truth limited
    (1, "blocked", ai("unclear", "unclear", 0.28, BLOCKED, name=None), review()),  # truth limited: abstains
    (1, "step2", ai("no", "2+", 0.84, MANY), review()),  # truth no
    (1, "step0", ai("yes", "0", 0.60, YES), review()),  # truth no: FALSE GREEN
    (0, "", None, review()),  # truth no, no image
]
RATED_TRUTH = ["yes", "yes", "yes", "limited", "limited", "no", "no", "no"]


def main() -> None:
    pool = load("unrated.geojson")
    unrated = spread(pool, 22)
    # Make sure the everyday-needs categories are in the mock, on rows where the AI saw steps.
    for row, category in zip((4, 7, 8, 5, 9, 6), ("pharmacy", "doctors", "supermarket", "dentist", "bank", "bakery")):
        taken = {p["poi_id"] for p in unrated}
        match = next((p for p in pool if p["category"] == category and p["poi_id"] not in taken), None)
        if match:
            # Practices are often named after a person. The AI answers here are invented, so do not
            # attach them to a named individual.
            generic = {"doctors": "Arztpraxis (mock name)", "dentist": "Zahnarztpraxis (mock name)"}
            unrated[row] = {**match, "name": generic.get(category, match["name"])}
    rated_all = load("rated.geojson")
    used: set[str] = set()
    rated = []
    for truth in RATED_TRUTH:
        pool = [p for p in rated_all if p["ground_truth_wheelchair"] == truth and p["poi_id"] not in used]
        pick = pool[len(pool) // 3]
        used.add(pick["poi_id"])
        rated.append(pick)

    pois = []
    for idx, (place, (n_images, picture, answer, rev)) in enumerate(zip(unrated + rated, ROWS, strict=True), start=1):
        cands = candidates(n_images, idx, picture, bare=(idx == 20))
        answer = dict(answer) if answer else None
        if answer:
            answer["image_id"] = cands[0]["image_id"]
        poi = {**place, "candidates": cands, "ai": answer, "review": rev}
        if idx % 4 == 0:
            poi["missing_tags"] = ["toilets:wheelchair"] if idx % 8 else ["toilets:wheelchair", "opening_hours"]
        pois.append(poi)
    pois[21]["name"] = "Unnamed"  # the pipeline's default for places without a name tag

    doc = {
        "schema_version": 1,
        "generated_at": "2026-11-28T13:00:00Z",
        "mock": True,
        "area": "München Maxvorstadt",
        "attribution": {
            "osm": "© OpenStreetMap contributors, ODbL 1.0",
            "images": "Mapillary, CC-BY-SA 4.0",
        },
        "pois": pois,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(pois)} POIs to {OUT / 'results.json'}")

    grounds = playgrounds()
    sample = {**doc, "area": "München Maxvorstadt (sample playgrounds)", "pois": grounds}
    (OUT / "playgrounds.json").write_text(json.dumps(sample, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(grounds)} sample playgrounds to {OUT / 'playgrounds.json'}")


# name, lat, lon, rating, confidence, review, (surface, path_step_free, equipment, gate, seating)
PLAYGROUNDS = [
    ("Sample playground Alter Nördlicher Friedhof", 48.1535, 11.5708, "limited", 0.64, review(), ("paved", True, False, "wide", True)),
    ("Sample playground Georgenstraße", 48.1548, 11.5760, "yes", 0.81, review(), ("rubber", True, True, "wide", True)),
    ("Sample playground Schellingstraße", 48.1508, 11.5712, "no", 0.72, review(), ("sand", False, False, "narrow", False)),
    ("Sample playground Arcisstraße", 48.1489, 11.5683, "limited", 0.47, review(), ("gravel", True, False, "standard", True)),
    ("Sample playground Türkenstraße", 48.1499, 11.5762, "unclear", 0.25, review(), None),
    ("Sample playground Theresienstraße", 48.1482, 11.5725, "yes", 0.88, review("confirmed", "yes", "2026-11-28T15:02:00Z"), ("rubber", True, True, "wide", True)),
    ("Sample playground Barer Straße", 48.1471, 11.5741, "yes", 0.59, review("corrected", "limited", "2026-11-28T15:04:00Z"), ("paved", True, False, "standard", True)),
    ("Sample playground Amalienstraße", 48.1516, 11.5786, "no", 0.77, review(), ("woodchips", False, False, "narrow", True)),
    ("Sample playground Luisenstraße", 48.1478, 11.5661, None, None, review(), None),
]


def playgrounds() -> list[dict]:
    """Invented playgrounds for the second checklist type. NOT real OSM objects: ids start with sample/."""
    out = []
    for n, (name, lat, lon, rating, conf, rev, facts) in enumerate(PLAYGROUNDS, start=1):
        cand = {
            "image_id": f"sample-pg-{n}", "local_image_path": "images/playground.svg",
            "mapillary_url": f"https://www.mapillary.com/app/?pKey=sample-pg-{n}",
            "captured_at": f"202{2 + n % 4}-0{1 + n % 9}-11T09:30:00Z", "creator_username": f"mock_mapper_{1 + n % 4}",
            "distance_meters": 6.0 + n, "license": "CC-BY-SA 4.0",
        }
        answer = None
        if rating:
            profile = dict(zip(("surface", "path_step_free", "equipment_wheelchair_usable", "gate_width_class", "seating"),
                               facts or (None, None, None, "unclear", None)))
            answer = {
                "model": MODEL, "image_id": cand["image_id"], "entrance_visible": facts is not None, "name_match": None,
                "step_count": "unclear", "ramp_visible": False, "rating": rating, "confidence": conf,
                "reasoning": "Sample text: the access path and the ground surface were judged from one photo.",
                "profile": profile,
            }
        out.append({
            "poi_id": f"sample/playground-{n}", "osm_url": "https://www.openstreetmap.org/", "name": name,
            "category": "playground", "lat": lat, "lon": lon, "ground_truth_wheelchair": None,
            "profile_type": "playground", "candidates": [] if n == 9 else [cand], "ai": answer, "review": rev,
        })
    return out


if __name__ == "__main__":
    main()
