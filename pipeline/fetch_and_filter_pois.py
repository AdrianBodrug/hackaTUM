#!/usr/bin/env python3
"""Collect unrated OSM POIs, find Mapillary images that face their entrance, and build a VLM dataset.

Run from the repo root (paths in .env are relative to the current directory):

    python pipeline/fetch_and_filter_pois.py --limit 20          # quick smoke test
    python pipeline/fetch_and_filter_pois.py                     # full run on TARGET_BBOX

See pipeline/README.md for details.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import ValidationError  # noqa: E402
from tqdm.contrib.logging import logging_redirect_tqdm  # noqa: E402

from poi_pipeline.config import BBox, Settings  # noqa: E402
from poi_pipeline.mapillary import MapillaryAuthError  # noqa: E402
from poi_pipeline.overpass import OverpassError  # noqa: E402
from poi_pipeline.pipeline import MANIFEST_NAME, run  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bbox", help="override TARGET_BBOX (south,west,north,east)")
    p.add_argument("--rated", action="store_true",
                   help="evaluation mode: use places that ALREADY have wheelchair=yes|limited|no and store the "
                        "label as ground truth (output defaults to ./data/vlm_eval)")
    p.add_argument("--limit", type=int,
                   help="only process N POIs (for testing; in --rated mode a seeded sample balanced across labels)")
    p.add_argument("--output-dir", type=Path, help="override OUTPUT_DIR")
    p.add_argument("--from-geojson", type=Path, metavar="PATH",
                   help="read POIs from an overpass-turbo GeoJSON export instead of querying Overpass "
                        "(e.g. data/osm/unrated.geojson); still filtered to the bbox")
    p.add_argument("--dry-run", action="store_true", help="search and filter, but do not download images")
    p.add_argument("--refresh-cache", action="store_true", help="ignore cached API responses (they are rewritten)")
    p.add_argument("--include-panoramas", action="store_true", help="keep 360° images (bypass heading filter)")
    p.add_argument("--no-entrances", action="store_true", help="aim at the POI point, not its OSM entrance")
    p.add_argument("--workers", type=int, help="parallel HTTP workers (default 4)")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    return p.parse_args(argv)


def load_settings(args: argparse.Namespace) -> Settings:
    overrides: dict = {}
    if args.bbox:
        BBox.parse(args.bbox)
        overrides["target_bbox"] = args.bbox
    if args.output_dir:
        overrides["output_dir"] = args.output_dir
    if args.include_panoramas:
        overrides["include_panoramas"] = True
    if args.no_entrances:
        overrides["use_osm_entrances"] = False
    if args.workers:
        overrides["workers"] = args.workers
    if args.rated:
        overrides["poi_mode"] = "rated"
    settings = Settings(**overrides)
    # Never mix evaluation data (with answer keys) into the production dataset: rated mode writes to
    # EVAL_OUTPUT_DIR unless --output-dir is given on the command line.
    if settings.poi_mode == "rated" and not args.output_dir:
        settings = settings.model_copy(update={"output_dir": settings.eval_output_dir})
    return settings


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("urllib3").setLevel(logging.INFO if args.verbose else logging.WARNING)
    log = logging.getLogger("fetch_and_filter_pois")

    try:
        settings = load_settings(args)
    except (ValidationError, ValueError) as exc:
        log.error("invalid configuration:\n%s", exc)
        return 2

    try:
        with logging_redirect_tqdm():
            summary = run(
                settings,
                limit=args.limit,
                dry_run=args.dry_run,
                refresh_cache=args.refresh_cache,
                geojson_path=args.from_geojson,
            )
    except MapillaryAuthError as exc:
        log.error("%s", exc)
        return 3
    except OverpassError as exc:
        log.error("%s", exc)
        return 4
    except KeyboardInterrupt:
        log.warning("interrupted; cached responses and finished downloads are kept, just re-run")
        return 130

    f = summary["funnel"]
    print("\nFunnel:")
    print(json.dumps(f, indent=2))
    print(f"\nManifest: {settings.output_dir / MANIFEST_NAME}  ({f['pois_in_manifest']} POIs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
