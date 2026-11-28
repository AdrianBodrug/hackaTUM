#!/usr/bin/env python3
"""Tile ingestion worker: claims tiles from scan_tiles (FOR UPDATE SKIP LOCKED) and scans them.

    python pipeline/tile_worker.py                 # run forever
    python pipeline/tile_worker.py --drain         # stop when the queue is empty
    python pipeline/tile_worker.py --max-tiles 5   # scan at most 5 tiles
    python pipeline/tile_worker.py --stats         # print queue counts and exit

Run at most 2 workers against the public Overpass API (fair-use limit per IP).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from poi_pipeline.http import build_session  # noqa: E402
from poi_pipeline.mapillary import MapillaryAuthError  # noqa: E402
from poi_pipeline.sources import ImageSources  # noqa: E402
from scanner import db  # noqa: E402
from scanner.config import get_settings  # noqa: E402
from scanner.ingest import GoogleViews, NoCache, OverpassThrottle, scan_tile  # noqa: E402

log = logging.getLogger("tile_worker")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--drain", action="store_true", help="exit when no tile is ready")
    p.add_argument("--max-tiles", type=int, help="exit after this many tiles")
    p.add_argument("--until-images", type=int, metavar="N",
                   help="exit once the queue holds N images (all workers, skipped ones not counted)")
    p.add_argument("--worker-id", default=f"{socket.gethostname()}:{os.getpid()}")
    p.add_argument("--stats", action="store_true", help="print queue statistics and exit")
    p.add_argument("--init-db", action="store_true", help="apply schema.sql first")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    settings = get_settings()
    engine = db.make_engine(settings.database_url)
    if args.init_db:
        db.init_db(engine)
    if args.stats:
        print(json.dumps(db.queue_stats(engine), indent=2, default=str))
        return 0

    session = build_session(settings.max_retries, pool_size=max(16, settings.workers * 2))
    try:
        client = ImageSources(settings, session, NoCache())  # type: ignore[arg-type]
        client.check()
    except MapillaryAuthError as exc:
        log.error("%s", exc)
        return 3
    throttle = OverpassThrottle(settings.overpass_min_interval_s)
    google = GoogleViews(settings, session, engine)

    done = 0
    log.info("worker %s started (images: %s; %s; size %s)", args.worker_id, ", ".join(client.names),
             google.describe(), settings.image_size)
    while args.max_tiles is None or done < args.max_tiles:
        claim = db.claim_tile(engine, args.worker_id, settings.lease_minutes, settings.max_tile_retries,
                              settings.rescan_after_days)
        if claim is None:
            if args.drain:
                log.info("queue empty, exiting")
                break
            time.sleep(settings.worker_poll_seconds)
            continue
        kind = "rescan" if claim.last_scanned_at else "scan"
        log.info("tile %s (priority %d, %s)", claim.tile, claim.priority, kind)
        started = time.monotonic()
        try:
            stats = scan_tile(claim, args.worker_id, engine, settings, session, client, throttle, google)
        except KeyboardInterrupt:
            db.release_tile(engine, claim, args.worker_id)
            log.info("interrupted; tile %s handed back", claim.tile)
            return 130
        except MapillaryAuthError as exc:
            db.release_tile(engine, claim, args.worker_id)
            log.error("%s", exc)
            return 3
        except Exception as exc:  # noqa: BLE001 - one bad tile must not stop the worker
            log.exception("tile %s failed", claim.tile)
            db.fail_tile(engine, claim, args.worker_id, f"{type(exc).__name__}: {exc}", settings.max_tile_retries)
            continue
        done += 1
        if args.until_images is not None:
            total = db.count_images(engine)
            if total >= args.until_images:
                log.info("queue holds %d images (target %d), exiting", total, args.until_images)
                break
        if stats is not None:
            log.info("tile %s done in %.1fs: %d places, %d images, %d new VLM jobs (%d Google)%s",
                     claim.tile, time.monotonic() - started, stats.pois, stats.images, stats.jobs, stats.google,
                     f", {stats.replaced} replaced" if stats.replaced else "")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
