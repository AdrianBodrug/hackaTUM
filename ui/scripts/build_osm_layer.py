"""Build ui/public/osm/places.json: every place in Munich from OpenStreetMap, rated or not.

The map shows these as a background layer next to the pipeline's places, so a reviewer sees what
OSM already knows. Run from the repo root:

    python3 ui/scripts/build_osm_layer.py            # from the snapshot in data/osm/*.geojson
    python3 ui/scripts/build_osm_layer.py --fetch    # fresh from the Overpass API (read-only)

Same place selection as data/overpass/*.overpassql. No dependencies beyond the standard library.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ui" / "public" / "osm" / "places.json"
SNAPSHOTS = (ROOT / "data" / "osm" / "rated.geojson", ROOT / "data" / "osm" / "unrated.geojson")
QUERIES = (ROOT / "data" / "overpass" / "rated.overpassql", ROOT / "data" / "overpass" / "unrated.overpassql")
OVERPASS_URLS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
# overpass-turbo's {{geocodeArea:München}} written out for the plain API: the city of Munich.
MUNICH_AREA = 'area["name"="München"]["boundary"="administrative"]["admin_level"="6"]'

# Fields of one row in "places". Arrays instead of objects keep the file at about a third of the size.
FIELDS = ["id", "name", "key", "category", "lat", "lon", "wheelchair", "toilets_wheelchair", "description", "address"]


def wheelchair(value: str | None) -> str | None:
    """yes | limited | no, or None for untagged. Odd values ("designated", "no;limited") are mapped."""
    if not value:
        return None
    first = value.strip().lower().replace(".", ";").split(";")[0].strip()
    if first == "designated":
        return "yes"
    return first if first in ("yes", "limited", "no") else None


def address(tags: dict) -> str | None:
    street = " ".join(x for x in (tags.get("addr:street"), tags.get("addr:housenumber")) if x)
    town = " ".join(x for x in (tags.get("addr:postcode"), tags.get("addr:city")) if x)
    return ", ".join(x for x in (street, town) if x) or None


def centre(geom: dict) -> tuple[float, float]:
    """(lat, lon) of a Point, else the mean of the first ring's corners."""
    c = geom["coordinates"]
    if geom["type"] == "Point":
        return c[1], c[0]
    while isinstance(c[0][0], list):
        c = c[0]
    return sum(p[1] for p in c) / len(c), sum(p[0] for p in c) / len(c)


def row(osm_id: str, tags: dict, lat: float, lon: float) -> list | None:
    key = "amenity" if tags.get("amenity") else "shop" if tags.get("shop") else None
    if key is None:
        return None
    return [
        osm_id,
        tags.get("name") or None,
        key,
        tags[key],
        round(lat, 6),
        round(lon, 6),
        wheelchair(tags.get("wheelchair")),
        wheelchair(tags.get("toilets:wheelchair")),
        tags.get("wheelchair:description:en") or tags.get("wheelchair:description") or tags.get("wheelchair:description:de"),
        address(tags),
    ]


def from_snapshots() -> tuple[list[list], str | None]:
    rows, stamps = [], []
    for path in SNAPSHOTS:
        data = json.loads(path.read_text(encoding="utf-8"))
        stamps.append(data.get("timestamp"))
        for f in data["features"]:
            lat, lon = centre(f["geometry"])
            r = row(f["id"], f["properties"], lat, lon)
            if r:
                rows.append(r)
    return rows, min((s for s in stamps if s), default=None)


def overpass(query: str) -> dict:
    body = urllib.parse.urlencode({"data": query}).encode()
    last: Exception | None = None
    for url in OVERPASS_URLS:
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "wheelmap-review-ui/0.1"})
            with urllib.request.urlopen(req, timeout=180) as response:
                return json.loads(response.read())
        except Exception as e:  # busy server: try the next one
            print(f"  {url}: {e}", file=sys.stderr)
            last = e
    raise SystemExit(f"Overpass failed on every server: {last}")


def from_overpass() -> tuple[list[list], str | None]:
    rows, stamp = [], None
    for path in QUERIES:
        query = path.read_text(encoding="utf-8").replace("{{geocodeArea:München}}", MUNICH_AREA)
        print(f"Querying Overpass with {path.name} ...", file=sys.stderr)
        data = overpass(query)
        stamp = data.get("osm3s", {}).get("timestamp_osm_base") or stamp
        for el in data["elements"]:
            at = el if "lat" in el else el.get("center")
            if not at:
                continue
            r = row(f"{el['type']}/{el['id']}", el.get("tags", {}), at["lat"], at["lon"])
            if r:
                rows.append(r)
    return rows, stamp


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fetch", action="store_true", help="query the Overpass API instead of the snapshot")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    rows, stamp = from_overpass() if args.fetch else from_snapshots()
    unique = {r[0]: r for r in rows}  # an element can match both queries if it was edited in between
    places = sorted(unique.values(), key=lambda r: r[0])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "osm_timestamp": stamp,
        "source": "overpass" if args.fetch else "snapshot",
        "area": "München",
        "attribution": "© OpenStreetMap contributors, ODbL 1.0",
        "fields": FIELDS,
        "places": places,
    }
    args.out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    rated = sum(1 for r in places if r[6])
    print(f"Wrote {len(places)} places ({rated} with a wheelchair tag) to {args.out}")


if __name__ == "__main__":
    main()
