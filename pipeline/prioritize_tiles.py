#!/usr/bin/env python3
"""Raise the priority of queued tiles that hold many important unrated places.

    python pipeline/prioritize_tiles.py                       # reads data/osm/unrated.geojson
    python pipeline/prioritize_tiles.py --dry-run             # only print the distribution

Every unrated place adds a weight to its z16 tile: kindergartens and schools count most, then
doctors and other health places, then other amenities, then shops (the main README's priorities).
Tiles are then given priority 2..5 by weight quartile, so workers scan the biggest gaps first.
Priority is only ever raised, never lowered, and viewport requests (priority 10) still come first.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import mercantile
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scanner import db  # noqa: E402
from scanner.config import get_settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WEIGHT = {
    "kindergarten": 5, "school": 5,
    "doctors": 4, "dentist": 4, "clinic": 4, "hospital": 4, "pharmacy": 3,
    "townhall": 3, "community_centre": 3, "library": 3, "post_office": 3, "university": 3,
}
AMENITY_DEFAULT, SHOP = 2, 1


def centre(geom: dict) -> tuple[float, float]:
    c = geom["coordinates"]
    if geom["type"] == "Point":
        return c[0], c[1]
    while isinstance(c[0][0], list):
        c = c[0]
    return sum(p[0] for p in c) / len(c), sum(p[1] for p in c) / len(c)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--geojson", type=Path, default=ROOT / "data" / "osm" / "unrated.geojson")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    settings = get_settings()

    weight: Counter[tuple[int, int]] = Counter()
    for f in json.loads(args.geojson.read_text(encoding="utf-8"))["features"]:
        tags = f["properties"]
        if tags.get("wheelchair"):
            continue
        lon, lat = centre(f["geometry"])
        t = mercantile.tile(lon, lat, settings.tile_zoom)
        amenity = tags.get("amenity")
        weight[(t.x, t.y)] += WEIGHT.get(amenity, AMENITY_DEFAULT) if amenity else SHOP

    ranked = sorted(weight.values())
    q = [ranked[int(len(ranked) * k / 4)] for k in (1, 2, 3)] if ranked else [0, 0, 0]
    prio = {xy: 2 + sum(w >= b for b in q) for xy, w in weight.items()}
    print(f"{len(weight)} tiles with unrated places; weight quartiles {q}; "
          f"priorities {dict(sorted(Counter(prio.values()).items()))}")
    if args.dry_run:
        return 0

    rows = [{"z": settings.tile_zoom, "x": x, "y": y, "p": pr} for (x, y), pr in prio.items()]
    engine = db.make_engine(settings.database_url)
    with engine.begin() as conn:
        updated = conn.execute(text("""
            UPDATE scan_tiles SET priority = GREATEST(priority, :p), base_priority = GREATEST(base_priority, :p)
             WHERE tile_z = :z AND tile_x = :x AND tile_y = :y
        """), rows).rowcount
    print(f"raised priority on {updated} queued tiles (tiles not seeded yet are ignored: run seed_region.py first)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
