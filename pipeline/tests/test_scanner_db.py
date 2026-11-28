"""Queue semantics against a real PostGIS (docker compose). Skipped when the database is unreachable.

Uses a throwaway schema so it never touches real data:
    docker compose -f pipeline/docker-compose.yml up -d
    python -m pytest pipeline/tests/test_scanner_db.py -v
"""

from __future__ import annotations

import os
import sys
import threading
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scanner import db  # noqa: E402
from scanner.ingest import plan_jobs  # noqa: E402,F401
from scanner.tiles import Tile  # noqa: E402

from scanner.config import ScannerSettings  # noqa: E402

# TEST_DATABASE_URL wins; otherwise the DATABASE_URL from .env (docker on 5433 or a native install).
DB_URL = os.environ.get("TEST_DATABASE_URL") or ScannerSettings().database_url
T1, T2, T3 = Tile(16, 34856, 22737), Tile(16, 34857, 22737), Tile(16, 34858, 22737)


@pytest.fixture(scope="module")
def engine():
    try:
        probe = create_engine(DB_URL, connect_args={"connect_timeout": 3})
        with probe.connect() as c:
            c.execute(text("SELECT postgis_version()"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostGIS not reachable at {DB_URL}: {exc}")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    with probe.begin() as c:
        c.execute(text(f"CREATE SCHEMA {schema}"))
    eng = db.make_engine(DB_URL)

    @event.listens_for(eng, "connect")
    def _search_path(dbapi_conn, _):
        with dbapi_conn.cursor() as cur:
            cur.execute(f"SET search_path TO {schema}, public")
        dbapi_conn.commit()

    db.init_db(eng)
    yield eng
    eng.dispose()
    with probe.begin() as c:
        c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        # enum types live in the schema too and are dropped with it
    probe.dispose()


@pytest.fixture(autouse=True)
def clean(engine):
    with engine.begin() as c:
        c.execute(text("TRUNCATE scan_tiles, vlm_queue, pois CASCADE"))


def tile_row(engine, t: Tile):
    with engine.connect() as c:
        return c.execute(text("SELECT * FROM scan_tiles WHERE (tile_z,tile_x,tile_y)=(:z,:x,:y)"),
                         {"z": t.z, "x": t.x, "y": t.y}).mappings().one()


def test_schema_is_idempotent(engine):
    db.init_db(engine)
    db.init_db(engine)


def test_seed_is_idempotent_and_raises_base_priority(engine):
    with engine.begin() as c:
        assert db.seed_tiles(c, [T1, T2], 1, "Garching") == 2
        assert db.seed_tiles(c, [T1, T2, T3], 1, "Garching") == 1
        db.seed_tiles(c, [T1], 3, "Other")
    r = tile_row(engine, T1)
    assert (r["status"], r["priority"], r["base_priority"], r["region"]) == ("pending", 1, 3, "Garching")
    with engine.connect() as c:
        assert c.execute(text("SELECT ST_AsText(bbox) FROM scan_tiles LIMIT 1")).scalar_one().startswith("POLYGON")


def test_claim_order_priority_then_oldest_scan(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1, T2, T3], 1, "r")
        c.execute(text("UPDATE scan_tiles SET last_scanned_at = now() - interval '40 days' WHERE tile_x = :x"),
                  {"x": T1.x})
        db.request_tiles(c, [T3], 10, 30, 60)
    order = [db.claim_tile(engine, "w", 15, 5, 30).tile for _ in range(3)]
    assert order[0] == T3                          # viewport priority wins
    assert order[1] == T2                          # never scanned (NULLS FIRST) before ...
    assert order[2] == T1                          # ... the one scanned 40 days ago
    assert db.claim_tile(engine, "w", 15, 5, 30) is None


def test_concurrent_claims_never_hand_out_the_same_tile(engine):
    tiles = [Tile(16, 34000 + i, 22000) for i in range(40)]
    with engine.begin() as c:
        db.seed_tiles(c, tiles, 1, "r")
    got: list[Tile] = []
    lock = threading.Lock()

    def worker(name):
        while (claim := db.claim_tile(engine, name, 15, 5, 30)) is not None:
            with lock:
                got.append(claim.tile)

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(got, key=lambda t: t.x) == tiles


def test_complete_resets_priority_and_records_scan_start(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1], 2, "r")
        db.request_tiles(c, [T1], 10, 30, 60)
    claim = db.claim_tile(engine, "w", 15, 5, 30)
    assert claim.priority == 10
    with engine.begin() as c:
        assert db.complete_tile(c, claim, "w", {"pois": 3, "images": 50, "jobs": 4})
    r = tile_row(engine, T1)
    assert (r["status"], r["priority"], r["pois_found"]) == ("completed", 2, 3)
    assert r["last_scanned_at"] == claim.claimed_at and r["claimed_by"] is None


def test_complete_fails_if_lease_was_taken_over(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1], 1, "r")
    claim = db.claim_tile(engine, "slow", 15, 5, 30)
    with engine.begin() as c:  # lease expires, another worker re-claims
        c.execute(text("UPDATE scan_tiles SET claimed_at = now() - interval '1 hour'"))
    takeover = db.claim_tile(engine, "fast", 15, 5, 30)
    assert takeover.tile == T1 and takeover.retry_count == 1
    with engine.begin() as c:
        assert not db.complete_tile(c, claim, "slow", {"pois": 0, "images": 0, "jobs": 0})


def test_fail_backs_off_then_gives_up(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1], 1, "r")
    for attempt in range(1, 4):
        claim = db.claim_tile(engine, "w", 15, 3, 30)
        assert claim is not None, attempt
        db.fail_tile(engine, claim, "w", "boom", max_retries=3)
        r = tile_row(engine, T1)
        assert r["retry_count"] == attempt and r["last_error"] == "boom"
        assert db.claim_tile(engine, "w", 15, 3, 30) is None  # backing off
        with engine.begin() as c:
            c.execute(text("UPDATE scan_tiles SET next_attempt_at = now() - interval '1 second'"))
    assert tile_row(engine, T1)["status"] == "failed"
    assert db.claim_tile(engine, "w", 15, 3, 30) is None


def test_viewport_skips_fresh_tiles_and_requeues_stale_ones(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1, T2], 1, "r")
        c.execute(text("UPDATE scan_tiles SET status='completed', priority=1, last_scanned_at = now() - interval '5 days' "
                       "WHERE tile_x = :x"), {"x": T1.x})
        c.execute(text("UPDATE scan_tiles SET status='completed', priority=1, last_scanned_at = now() - interval '45 days' "
                       "WHERE tile_x = :x"), {"x": T2.x})
        db.request_tiles(c, [T1, T2, T3], 10, 30, 60)
        states = {(r["tile_x"]): (r["status"], r["priority"]) for r in db.tile_statuses(c, [T1, T2, T3])}
    assert states[T1.x] == ("completed", 1)   # scanned 5 days ago: left alone
    assert states[T2.x] == ("pending", 10)    # stale: re-queued at viewport priority
    assert states[T3.x] == ("pending", 10)    # new tile
    assert tile_row(engine, T3)["base_priority"] == 0  # viewport-only tiles don't auto-refresh


def test_viewport_does_not_touch_processing_and_respects_failed_cooldown(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1, T2], 1, "r")
        c.execute(text("UPDATE scan_tiles SET status='processing', claimed_by='w' WHERE tile_x=:x"), {"x": T1.x})
        c.execute(text("UPDATE scan_tiles SET status='failed', retry_count=5 WHERE tile_x=:x"), {"x": T2.x})
        db.request_tiles(c, [T1, T2], 10, 30, 60)
    assert (tile_row(engine, T1)["status"], tile_row(engine, T1)["priority"]) == ("processing", 1)
    assert tile_row(engine, T2)["status"] == "failed"  # failed just now: cooldown
    with engine.begin() as c:
        c.execute(text("UPDATE scan_tiles SET updated_at = now() - interval '2 hours' WHERE tile_x=:x"), {"x": T2.x})
        db.request_tiles(c, [T2], 10, 30, 60)
    r = tile_row(engine, T2)
    assert (r["status"], r["retry_count"], r["priority"]) == ("pending", 0, 10)


def test_completed_seeded_tiles_are_refreshed_automatically(engine):
    with engine.begin() as c:
        db.seed_tiles(c, [T1], 1, "r")
        db.request_tiles(c, [T2], 10, 30, 60)  # viewport-only tile, base_priority 0
        c.execute(text("UPDATE scan_tiles SET status='completed', last_scanned_at = now() - interval '31 days'"))
    claim = db.claim_tile(engine, "w", 15, 5, 30)
    assert claim.tile == T1 and claim.last_scanned_at is not None  # incremental rescan
    assert db.claim_tile(engine, "w", 15, 5, 30) is None            # T2 is not auto-refreshed


def poi_row(osm_id: int, tile: Tile, wheelchair=None):
    return {"osm_type": "node", "osm_id": osm_id, "name": f"P{osm_id}", "category": "cafe", "category_key": "amenity",
            "lat": 48.25, "lon": 11.65, "tlat": 48.25, "tlon": 11.65, "target_source": "poi",
            "entrance_node_id": None, "wheelchair_status": wheelchair,
            "context": {"disabled_parking_spaces": 0}, "z": tile.z, "x": tile.x, "y": tile.y}


def job_row(osm_id: int, image_id: str, priority=1):
    return {"osm_type": "node", "osm_id": osm_id, "image_id": image_id, "image_url": "u", "local_path": "images/x.jpg",
            "distance_m": 5.0, "angle_diff_deg": 3.0, "relative_bearing_deg": -3.0, "target_bearing_deg": 90.0,
            "camera_heading_deg": 93.0, "captured_at": None, "creator_username": "someone",
            "provider": "mapillary", "image_license": "CC-BY-SA 4.0", "page_url": None,
            "source_is_pano": False, "pano_crop": None, "score": 0.5, "rank": 1, "priority": priority}


def test_poi_upsert_removal_and_job_dedupe(engine):
    with engine.begin() as c:
        scan1 = c.execute(text("SELECT now()")).scalar_one()
    with engine.begin() as c:
        db.upsert_pois(c, [poi_row(1, T1), poi_row(2, T1)])
        db.insert_jobs(c, [job_row(1, "a"), job_row(1, "a"), job_row(2, "b")])
    with engine.begin() as c:
        scan2 = c.execute(text("SELECT now()")).scalar_one()
    with engine.begin() as c:
        db.upsert_pois(c, [poi_row(1, T1, wheelchair="yes")])  # place 2 vanished from OSM
        db.mark_unseen_pois_removed(c, T1, scan2)
        db.skip_pending_jobs(c, [("node", 1)], "rated")
        jobs = dict(c.execute(text("SELECT mapillary_image_id, status::text FROM vlm_queue")).all())
        removed = dict(c.execute(text("SELECT osm_id, removed_from_osm_at IS NOT NULL FROM pois")).all())
        existing = db.existing_jobs(c, [("node", 1), ("node", 2)])
    assert scan1 < scan2
    assert jobs == {"a": "skipped", "b": "skipped"}
    assert removed == {1: False, 2: True}
    assert {k: [j.image_id for j in v] for k, v in existing.items()} == {("node", 1): ["a"], ("node", 2): ["b"]}


def test_vlm_claim_prefers_viewport_jobs(engine):
    with engine.begin() as c:
        db.upsert_pois(c, [poi_row(1, T1)])
        db.insert_jobs(c, [job_row(1, "low", priority=1), job_row(1, "high", priority=10)])
    first = db.claim_vlm_jobs(engine, 1)
    assert first[0]["mapillary_image_id"] == "high" and first[0]["status"] == "processing"
