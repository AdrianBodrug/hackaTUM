"""Database access: engine, schema init, and every queue operation as explicit SQL.

Queue operations are plain SQL on purpose: the locking semantics (``FOR UPDATE SKIP LOCKED``,
conditional upserts) are the whole point and should be readable in one place.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, text

from .tiles import Tile

log = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"


def make_engine(database_url: str, connect_timeout_s: int = 10) -> Engine:
    # Without a connect timeout, an unreachable host can block forever (seen on Windows with a
    # half-started Docker Desktop), hanging the worker or every API request.
    return create_engine(database_url, pool_pre_ping=True, pool_size=5, max_overflow=5,
                         connect_args={"connect_timeout": connect_timeout_s})


def init_db(engine: Engine) -> None:
    """Apply schema.sql (idempotent)."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)
    log.info("schema applied from %s", SCHEMA_PATH)


# ---------------------------------------------------------------------------------------
# Seeding and viewport requests
# ---------------------------------------------------------------------------------------

_SEED_SQL = text("""
    INSERT INTO scan_tiles (tile_z, tile_x, tile_y, bbox, status, priority, base_priority, region)
    VALUES (:z, :x, :y, ST_GeomFromText(:wkt, 4326), 'pending', :priority, :priority, :region)
    ON CONFLICT (tile_z, tile_x, tile_y) DO UPDATE
       SET base_priority = EXCLUDED.base_priority,
           region        = COALESCE(scan_tiles.region, EXCLUDED.region),
           updated_at    = now()
     WHERE scan_tiles.base_priority < EXCLUDED.base_priority
""")


def seed_tiles(conn: Connection, tiles: Iterable[Tile], priority: int, region: str) -> int:
    """Insert tiles for a region. Existing tiles keep their status and are not re-queued; only their
    ``base_priority`` (used for automatic refreshes) is raised. Returns the number of new tiles."""
    rows = [{"z": t.z, "x": t.x, "y": t.y, "wkt": t.wkt(), "priority": priority, "region": region} for t in tiles]
    if not rows:
        return 0
    before = conn.execute(text("SELECT count(*) FROM scan_tiles")).scalar_one()
    conn.execute(_SEED_SQL, rows)
    after = conn.execute(text("SELECT count(*) FROM scan_tiles")).scalar_one()
    return after - before


_VIEWPORT_SQL = text("""
    INSERT INTO scan_tiles (tile_z, tile_x, tile_y, bbox, status, priority, base_priority)
    VALUES (:z, :x, :y, ST_GeomFromText(:wkt, 4326), 'pending', :priority, 0)
    ON CONFLICT (tile_z, tile_x, tile_y) DO UPDATE
       SET priority        = GREATEST(scan_tiles.priority, EXCLUDED.priority),
           status          = 'pending',
           retry_count     = CASE WHEN scan_tiles.status = 'failed' THEN 0 ELSE scan_tiles.retry_count END,
           next_attempt_at = CASE WHEN scan_tiles.status = 'failed' THEN NULL ELSE scan_tiles.next_attempt_at END,
           updated_at      = now()
     WHERE scan_tiles.status <> 'processing'
       AND (scan_tiles.last_scanned_at IS NULL
            OR scan_tiles.last_scanned_at < now() - make_interval(days => :rescan_days))
       AND (scan_tiles.status <> 'failed'
            OR scan_tiles.updated_at < now() - make_interval(mins => :failed_mins))
""")


def request_tiles(
    conn: Connection, tiles: Sequence[Tile], priority: int, rescan_days: int, failed_requeue_minutes: int
) -> None:
    """Upsert tiles for an on-demand viewport scan.

    * new tile → pending at ``priority``
    * never scanned or stale (> ``rescan_days``) → pending, priority raised (never lowered)
    * scanned recently, or currently processing → untouched
    * failed → revived only if it failed more than ``failed_requeue_minutes`` ago (abuse guard)
    """
    conn.execute(_VIEWPORT_SQL, [
        {"z": t.z, "x": t.x, "y": t.y, "wkt": t.wkt(), "priority": priority,
         "rescan_days": rescan_days, "failed_mins": failed_requeue_minutes}
        for t in tiles
    ])


def tile_statuses(conn: Connection, tiles: Sequence[Tile]) -> list[dict[str, Any]]:
    if not tiles:
        return []
    rows = conn.execute(
        text("""
            SELECT t.z AS tile_z, t.x AS tile_x, t.y AS tile_y,
                   s.status::text AS status, s.priority, s.last_scanned_at, s.pois_found, s.jobs_created
              FROM unnest(CAST(:zs AS smallint[]), CAST(:xs AS int[]), CAST(:ys AS int[])) AS t(z, x, y)
              LEFT JOIN scan_tiles s ON (s.tile_z, s.tile_x, s.tile_y) = (t.z, t.x, t.y)
             ORDER BY t.y, t.x
        """),
        {"zs": [t.z for t in tiles], "xs": [t.x for t in tiles], "ys": [t.y for t in tiles]},
    ).mappings()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------------------
# Worker side: claim / complete / fail / release
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ClaimedTile:
    tile: Tile
    priority: int
    last_scanned_at: datetime | None
    claimed_at: datetime  # DB clock; becomes last_scanned_at on success
    retry_count: int


_CLAIM_SQL = text("""
    WITH next AS (
        SELECT tile_z, tile_x, tile_y
          FROM scan_tiles
         WHERE (status = 'pending' AND (next_attempt_at IS NULL OR next_attempt_at <= now()))
            OR (status = 'processing' AND claimed_at < now() - make_interval(mins => :lease_mins)
                AND retry_count < :max_retries)
            OR (status = 'completed' AND base_priority > 0
                AND last_scanned_at < now() - make_interval(days => :rescan_days))
         ORDER BY priority DESC, last_scanned_at ASC NULLS FIRST
         LIMIT 1
         FOR UPDATE SKIP LOCKED
    )
    UPDATE scan_tiles s
       SET status      = 'processing',
           retry_count = s.retry_count + CASE WHEN s.status = 'processing' THEN 1 ELSE 0 END,
           claimed_at  = now(),
           claimed_by  = :worker,
           updated_at  = now()
      FROM next
     WHERE (s.tile_z, s.tile_x, s.tile_y) = (next.tile_z, next.tile_x, next.tile_y)
    RETURNING s.tile_z, s.tile_x, s.tile_y, s.priority, s.last_scanned_at, s.claimed_at, s.retry_count
""")


def claim_tile(engine: Engine, worker: str, lease_minutes: int, max_retries: int, rescan_days: int) -> ClaimedTile | None:
    """Atomically take the most urgent tile. Several workers can call this concurrently."""
    with engine.begin() as conn:
        row = conn.execute(_CLAIM_SQL, {
            "worker": worker, "lease_mins": lease_minutes, "max_retries": max_retries, "rescan_days": rescan_days,
        }).mappings().first()
    if row is None:
        return None
    return ClaimedTile(
        tile=Tile(row["tile_z"], row["tile_x"], row["tile_y"]),
        priority=row["priority"],
        last_scanned_at=row["last_scanned_at"],
        claimed_at=row["claimed_at"],
        retry_count=row["retry_count"],
    )


def complete_tile(conn: Connection, claim: ClaimedTile, worker: str, stats: dict[str, int]) -> bool:
    """Mark done inside the caller's transaction. False if our lease was lost (caller must roll back)."""
    res = conn.execute(text("""
        UPDATE scan_tiles
           SET status = 'completed', last_scanned_at = :scan_start, priority = base_priority,
               retry_count = 0, next_attempt_at = NULL, claimed_at = NULL, claimed_by = NULL,
               last_error = NULL, pois_found = :pois, images_found = :images, jobs_created = :jobs,
               updated_at = now()
         WHERE (tile_z, tile_x, tile_y) = (:z, :x, :y) AND status = 'processing' AND claimed_by = :worker
    """), {"scan_start": claim.claimed_at, "z": claim.tile.z, "x": claim.tile.x, "y": claim.tile.y,
           "worker": worker, **stats})
    return res.rowcount == 1


def fail_tile(engine: Engine, claim: ClaimedTile, worker: str, error: str, max_retries: int) -> None:
    """Back off exponentially (2, 4, 8 ... minutes, max 6 h); give up after ``max_retries``."""
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE scan_tiles
               SET retry_count     = retry_count + 1,
                   status          = CASE WHEN retry_count + 1 >= :max_retries
                                          THEN 'failed'::tile_status ELSE 'pending'::tile_status END,
                   next_attempt_at = now() + make_interval(mins => LEAST(360, power(2, retry_count + 1)::int)),
                   last_error      = :error, claimed_at = NULL, claimed_by = NULL, updated_at = now()
             WHERE (tile_z, tile_x, tile_y) = (:z, :x, :y) AND claimed_by = :worker
        """), {"z": claim.tile.z, "x": claim.tile.x, "y": claim.tile.y, "worker": worker,
               "error": error[:2000], "max_retries": max_retries})


def release_tile(engine: Engine, claim: ClaimedTile, worker: str) -> None:
    """Hand a tile back untouched (worker shutting down)."""
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE scan_tiles SET status = 'pending', claimed_at = NULL, claimed_by = NULL, updated_at = now()
             WHERE (tile_z, tile_x, tile_y) = (:z, :x, :y) AND claimed_by = :worker AND status = 'processing'
        """), {"z": claim.tile.z, "x": claim.tile.x, "y": claim.tile.y, "worker": worker})


def queue_stats(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        tiles = dict(conn.execute(text("SELECT status::text, count(*) FROM scan_tiles GROUP BY 1")).all())
        jobs = dict(conn.execute(text("SELECT status::text, count(*) FROM vlm_queue GROUP BY 1")).all())
        pois = conn.execute(text("""
            SELECT count(*) AS total, count(*) FILTER (WHERE wheelchair_status IS NULL) AS unrated,
                   count(*) FILTER (WHERE removed_from_osm_at IS NOT NULL) AS removed
              FROM pois
        """)).mappings().one()
        providers = dict(conn.execute(text("SELECT provider, count(*) FROM vlm_queue GROUP BY 1")).all())
        with_photo = conn.execute(text(
            "SELECT count(DISTINCT (osm_type, osm_id)) FROM vlm_queue WHERE status <> 'skipped'")).scalar_one()
    return {"tiles": tiles, "vlm_jobs": jobs, "images_by_provider": providers,
            "pois": {**dict(pois), "with_photo": with_photo}}


def count_provider_images(engine: Engine, provider: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM vlm_queue WHERE provider = :p"), {"p": provider}).scalar_one()


# ---------------------------------------------------------------------------------------
# Writing scan results (called inside the worker's result transaction)
# ---------------------------------------------------------------------------------------

_POI_UPSERT_SQL = text("""
    INSERT INTO pois (osm_type, osm_id, name, category, category_key, location, target_location,
                      target_source, entrance_node_id, wheelchair_status, context,
                      tile_z, tile_x, tile_y, first_seen_at, last_seen_at, removed_from_osm_at)
    VALUES (:osm_type, :osm_id, :name, :category, :category_key,
            ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), ST_SetSRID(ST_MakePoint(:tlon, :tlat), 4326),
            :target_source, :entrance_node_id, :wheelchair_status, CAST(:context AS jsonb),
            :z, :x, :y, now(), now(), NULL)
    ON CONFLICT (osm_type, osm_id) DO UPDATE SET
        name = EXCLUDED.name, category = EXCLUDED.category, category_key = EXCLUDED.category_key,
        location = EXCLUDED.location, target_location = EXCLUDED.target_location,
        target_source = EXCLUDED.target_source, entrance_node_id = EXCLUDED.entrance_node_id,
        wheelchair_status = EXCLUDED.wheelchair_status, context = EXCLUDED.context,
        tile_z = EXCLUDED.tile_z, tile_x = EXCLUDED.tile_x, tile_y = EXCLUDED.tile_y,
        last_seen_at = now(), removed_from_osm_at = NULL
""")


def upsert_pois(conn: Connection, rows: list[dict[str, Any]]) -> None:
    if rows:
        conn.execute(_POI_UPSERT_SQL, [{**r, "context": json.dumps(r["context"])} for r in rows])


def mark_unseen_pois_removed(conn: Connection, tile: Tile, scan_start: datetime) -> int:
    """POIs of this tile not returned by Overpass any more (deleted, or lost their amenity/shop tag)
    get ``removed_from_osm_at``; their pending VLM jobs are skipped. Returns the number of skipped jobs."""
    res = conn.execute(text("""
        WITH gone AS (
            UPDATE pois SET removed_from_osm_at = now()
             WHERE (tile_z, tile_x, tile_y) = (:z, :x, :y)
               AND last_seen_at < :scan_start AND removed_from_osm_at IS NULL
            RETURNING osm_type, osm_id)
        UPDATE vlm_queue q SET status = 'skipped', error = 'place removed from OSM', updated_at = now()
          FROM gone WHERE (q.osm_type, q.osm_id) = (gone.osm_type, gone.osm_id) AND q.status = 'pending'
    """), {"z": tile.z, "x": tile.x, "y": tile.y, "scan_start": scan_start})
    return res.rowcount


def skip_pending_jobs(conn: Connection, keys: Sequence[tuple[str, int]], reason: str) -> None:
    if keys:
        conn.execute(text("""
            UPDATE vlm_queue SET status = 'skipped', error = :reason, updated_at = now()
             WHERE osm_type = :t AND osm_id = :i AND status = 'pending'
        """), [{"t": t, "i": i, "reason": reason} for t, i in keys])


def skip_jobs_by_id(conn: Connection, ids: Sequence[int], reason: str) -> None:
    if ids:
        conn.execute(
            text("UPDATE vlm_queue SET status = 'skipped', error = :reason, updated_at = now() "
                 "WHERE id = ANY(:ids) AND status = 'pending'"),
            {"ids": list(ids), "reason": reason},
        )


@dataclass(frozen=True)
class ExistingJob:
    id: int
    image_id: str
    score: float | None
    status: str


def existing_jobs(conn: Connection, keys: Sequence[tuple[str, int]]) -> dict[tuple[str, int], list[ExistingJob]]:
    out: dict[tuple[str, int], list[ExistingJob]] = {}
    if not keys:
        return out
    rows = conn.execute(text("""
        SELECT q.id, q.osm_type, q.osm_id, q.mapillary_image_id, q.score, q.status::text AS status
          FROM vlm_queue q
          JOIN unnest(CAST(:types AS text[]), CAST(:ids AS bigint[])) AS k(t, i)
            ON (q.osm_type, q.osm_id) = (k.t, k.i)
    """), {"types": [k[0] for k in keys], "ids": [k[1] for k in keys]}).mappings()
    for r in rows:
        out.setdefault((r["osm_type"], r["osm_id"]), []).append(
            ExistingJob(r["id"], r["mapillary_image_id"], r["score"], r["status"]))
    return out


_JOB_INSERT_SQL = text("""
    INSERT INTO vlm_queue (osm_type, osm_id, mapillary_image_id, image_url, local_path, distance_m,
                           angle_diff_deg, relative_bearing_deg, target_bearing_deg, camera_heading_deg,
                           captured_at, creator_username, score, rank, priority, provider,
                           image_license, page_url, source_is_pano, pano_crop)
    VALUES (:osm_type, :osm_id, :image_id, :image_url, :local_path, :distance_m, :angle_diff_deg,
            :relative_bearing_deg, :target_bearing_deg, :camera_heading_deg, :captured_at, :creator_username,
            :score, :rank, :priority, :provider, :image_license, :page_url,
            :source_is_pano, CAST(:pano_crop AS jsonb))
    ON CONFLICT (osm_type, osm_id, mapillary_image_id) DO NOTHING
""")


def insert_jobs(conn: Connection, rows: list[dict[str, Any]]) -> None:
    if rows:
        conn.execute(_JOB_INSERT_SQL, rows)


# ---------------------------------------------------------------------------------------
# VLM consumer side (for the next step: the local VLM runner)
# ---------------------------------------------------------------------------------------


def claim_vlm_jobs(engine: Engine, limit: int = 1) -> list[dict[str, Any]]:
    """Take the most urgent pending VLM jobs (viewport-driven first). Safe with several consumers."""
    with engine.begin() as conn:
        rows = conn.execute(text("""
            WITH next AS (
                SELECT id FROM vlm_queue WHERE status = 'pending'
                 ORDER BY priority DESC, created_at ASC LIMIT :limit FOR UPDATE SKIP LOCKED)
            UPDATE vlm_queue q SET status = 'processing', attempts = attempts + 1, updated_at = now()
              FROM next WHERE q.id = next.id
            RETURNING q.*
        """), {"limit": limit}).mappings().all()
    return [dict(r) for r in rows]


def count_images(engine: Engine) -> int:
    """Images in the VLM queue that are still wanted (not skipped)."""
    with engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM vlm_queue WHERE status <> 'skipped'")).scalar_one()
