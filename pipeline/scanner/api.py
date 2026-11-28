"""FastAPI app: on-demand viewport scans and read access to results."""

from __future__ import annotations

from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from . import db
from .config import get_settings
from .tiles import count_tiles_for_bbox, tiles_for_bbox

settings = get_settings()
engine = db.make_engine(settings.database_url)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    engine.dispose()


app = FastAPI(title="Wheelmap Mission Control: scanner API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class Viewport(BaseModel):
    south: float = Field(ge=-85.05, le=85.05)
    west: float = Field(ge=-180, le=180)
    north: float = Field(ge=-85.05, le=85.05)
    east: float = Field(ge=-180, le=180)

    @model_validator(mode="after")
    def _order(self) -> "Viewport":
        if self.south >= self.north:
            raise ValueError("south must be < north")
        if self.west >= self.east:
            raise ValueError("west must be < east (viewports across the antimeridian are not supported)")
        return self


class TileState(BaseModel):
    z: int
    x: int
    y: int
    status: str | None  # None = unknown tile (only possible on the GET status endpoint)
    priority: int | None
    last_scanned_at: datetime | None
    pois_found: int | None
    jobs_created: int | None


class ViewportResponse(BaseModel):
    tiles_total: int
    counts: dict[str, int]
    tiles: list[TileState]


def _tiles_or_422(vp: Viewport):
    n = count_tiles_for_bbox(vp.south, vp.west, vp.north, vp.east, settings.tile_zoom)
    if n > settings.viewport_max_tiles:
        raise HTTPException(
            status_code=422,
            detail=f"viewport covers {n} tiles at zoom {settings.tile_zoom}; "
                   f"the limit is {settings.viewport_max_tiles}. Zoom in further.",
        )
    return tiles_for_bbox(vp.south, vp.west, vp.north, vp.east, settings.tile_zoom)


def _response(rows: list[dict[str, Any]]) -> ViewportResponse:
    tiles = [TileState(z=r["tile_z"], x=r["tile_x"], y=r["tile_y"], status=r["status"], priority=r["priority"],
                       last_scanned_at=r["last_scanned_at"], pois_found=r["pois_found"],
                       jobs_created=r["jobs_created"]) for r in rows]
    return ViewportResponse(
        tiles_total=len(tiles),
        counts=dict(Counter(t.status or "unknown" for t in tiles)),
        tiles=tiles,
    )


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post("/api/scan-viewport", status_code=status.HTTP_202_ACCEPTED, response_model=ViewportResponse)
def scan_viewport(vp: Viewport) -> ViewportResponse:
    """Queue the viewport's tiles at high priority (unless scanned in the last RESCAN_AFTER_DAYS days).

    Returns immediately with each tile's state; poll ``GET /api/scan-viewport`` until all are
    ``completed``, then read ``GET /api/pois``.
    """
    tiles = _tiles_or_422(vp)
    with engine.begin() as conn:
        db.request_tiles(conn, tiles, settings.viewport_priority, settings.rescan_after_days,
                         settings.failed_requeue_minutes)
        rows = db.tile_statuses(conn, tiles)
    return _response(rows)


@app.get("/api/scan-viewport", response_model=ViewportResponse)
def viewport_status(
    south: float = Query(ge=-85.05, le=85.05), west: float = Query(ge=-180, le=180),
    north: float = Query(ge=-85.05, le=85.05), east: float = Query(ge=-180, le=180),
) -> ViewportResponse:
    """Read-only progress check for a viewport (does not queue anything)."""
    try:
        vp = Viewport(south=south, west=west, north=north, east=east)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    tiles = _tiles_or_422(vp)
    with engine.connect() as conn:
        return _response(db.tile_statuses(conn, tiles))


@app.get("/api/pois")
def pois_in_bbox(
    south: float, west: float, north: float, east: float,
    unrated_only: bool = False, limit: int = Query(default=1000, ge=1, le=5000),
) -> dict[str, Any]:
    """Places in a bbox with their OSM rating, AI prediction and VLM job counts (for the map)."""
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT p.osm_type, p.osm_id, p.name, p.category, ST_Y(p.location) AS lat, ST_X(p.location) AS lon,
                   p.target_source, p.wheelchair_status, p.ai_prediction, p.ai_confidence, p.source_image_id,
                   p.verified_by_human, p.context,
                   count(q.id) FILTER (WHERE q.status = 'pending')  AS jobs_pending,
                   count(q.id) FILTER (WHERE q.status = 'done')     AS jobs_done
              FROM pois p
              LEFT JOIN vlm_queue q ON (q.osm_type, q.osm_id) = (p.osm_type, p.osm_id)
             WHERE p.location && ST_MakeEnvelope(:west, :south, :east, :north, 4326)
               AND p.removed_from_osm_at IS NULL
               AND (NOT :unrated_only OR p.wheelchair_status IS NULL)
             GROUP BY p.osm_type, p.osm_id
             LIMIT :limit
        """), {"south": south, "west": west, "north": north, "east": east,
               "unrated_only": unrated_only, "limit": limit}).mappings().all()
    return {"count": len(rows), "pois": [{**dict(r), "poi_id": f"{r['osm_type']}/{r['osm_id']}"} for r in rows]}
