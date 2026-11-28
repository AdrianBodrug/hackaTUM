#!/usr/bin/env python3
"""Seed the tile queue with every z16 tile of a named region (admin CLI).

    python pipeline/seed_region.py --region "Garching bei München" --priority 1 --dry-run
    python pipeline/seed_region.py --region "München" --priority 1
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from poi_pipeline.http import build_session  # noqa: E402
from scanner import db  # noqa: E402
from scanner.config import get_settings  # noqa: E402
from scanner.nominatim import resolve_region  # noqa: E402
from scanner.tiles import tiles_for_geometry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--region", required=True, help='e.g. "München" or "Garching bei München"')
    p.add_argument("--priority", type=int, default=1, help="baseline priority (default 1); viewport requests use 10")
    p.add_argument("--zoom", type=int, help="tile zoom (default TILE_ZOOM=16)")
    p.add_argument("--dry-run", action="store_true", help="resolve and count tiles, write nothing")
    p.add_argument("--init-db", action="store_true", help="apply schema.sql first")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")

    settings = get_settings()
    zoom = args.zoom or settings.tile_zoom
    try:
        region = resolve_region(args.region, build_session(3), settings.nominatim_url, settings.nominatim_email)
    except LookupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    tiles = list(tiles_for_geometry(region.geometry, zoom))
    w, s, e, n = region.geometry.bounds
    print(f"region : {region.display_name}  ({region.osm_type}/{region.osm_id})")
    print(f"bounds : {s:.4f},{w:.4f},{n:.4f},{e:.4f}  (south,west,north,east)")
    print(f"tiles  : {len(tiles)} at zoom {zoom}")
    if len(tiles) > settings.max_seed_tiles:
        print(f"error: more than MAX_SEED_TILES={settings.max_seed_tiles}; wrong region? raise the limit to proceed",
              file=sys.stderr)
        return 3
    if args.dry_run:
        return 0

    engine = db.make_engine(settings.database_url)
    if args.init_db:
        db.init_db(engine)
    with engine.begin() as conn:
        new = db.seed_tiles(conn, tiles, args.priority, region.name)
    print(f"queued : {new} new tiles ({len(tiles) - new} already known) with priority {args.priority}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
