"""Scan one tile: OSM places + context (Overpass), images (Mapillary), matching, VLM jobs."""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from sqlalchemy import Engine

from poi_pipeline.download import DownloadStatus, download_image
from poi_pipeline.google_streetview import GoogleError, StreetViewClient
from poi_pipeline.filtering import filter_images, select_top
from poi_pipeline.geo import haversine_m
from poi_pipeline.sources import ImageSources
from poi_pipeline.models import MAPILLARY_LICENSE, MapillaryImage, Poi, ScoredImage
from poi_pipeline.panorama import relative_yaw
from poi_pipeline.overpass import EntranceIndex, attach_entrances, parse_pois, run_query

from . import db
from .config import ScannerSettings
from .tiles import Tile

log = logging.getLogger(__name__)

ACTIVE_JOB_STATES = {"pending", "processing", "done"}


class NoCache:
    """The scanner always wants fresh OSM/Mapillary data; the DB is its memory."""

    make_key = staticmethod(lambda *parts: "")

    def get(self, namespace: str, key: str) -> None:
        return None

    def set(self, namespace: str, key: str, data: Any) -> None:
        pass


class OverpassThrottle:
    """Process-wide minimum interval between Overpass calls (fair use: ~2 slots per IP)."""

    def __init__(self, min_interval_s: float) -> None:
        self._min = min_interval_s
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            delay = self._last + self._min - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


# ---------------------------------------------------------------------------------------
# OSM side
# ---------------------------------------------------------------------------------------


def build_tile_query(tile: Tile, settings: ScannerSettings) -> str:
    """One Overpass request per tile: places (rated + unrated), disabled parking, entrances + buildings.

    Everything is fetched for the tile grown by ``parking_context_radius_m`` so that parking and
    building outlines across the tile edge are known; place ownership is decided afterwards.
    """
    w, s, e, n = tile.buffered_bounds(settings.parking_context_radius_m)
    b = f"{s:.7f},{w:.7f},{n:.7f},{e:.7f}"
    amenities = settings.amenity_list
    alternatives = "|".join(sorted(set(amenities or [])))
    amenity = '["amenity"]' if amenities is None else f'["amenity"~"^({alternatives})$"]'
    shop = f'  nwr["shop"]({b});\n' if settings.include_shops else ""
    return (
        f"[out:json][timeout:{settings.overpass_timeout_s}];\n"
        f"(\n  nwr{amenity}({b});\n{shop});\nout center;\n"
        f'(\n  nwr["parking_space"="disabled"]({b});\n'
        f'  nwr["amenity"="parking"]["capacity:disabled"]({b});\n);\nout center tags;\n'
        f'node["entrance"]({b})->.e;\n.e out;\nway(bn.e)["building"];\nout geom;\n'
    )


@dataclass
class ParkingSpot:
    lat: float
    lon: float
    spaces: int


def _parking(elements: list[dict[str, Any]]) -> list[ParkingSpot]:
    out = []
    for el in elements:
        tags = el.get("tags") or {}
        if tags.get("parking_space") == "disabled":
            spaces = 1
        elif tags.get("amenity") == "parking" and "capacity:disabled" in tags:
            raw = tags["capacity:disabled"]
            spaces = int(raw) if raw.isdigit() else (1 if raw == "yes" else 0)
        else:
            continue
        if spaces <= 0:
            continue
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lon = el.get("lon", (el.get("center") or {}).get("lon"))
        if lat is not None and lon is not None:
            out.append(ParkingSpot(lat, lon, spaces))
    return out


def _entrance_elements(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only entrance nodes and building ways with geometry (POI/parking elements share the response)."""
    return [
        el for el in elements
        if (el["type"] == "node" and "entrance" in (el.get("tags") or {}))
        or (el["type"] == "way" and el.get("geometry"))
    ]


def parking_context(poi: Poi, spots: list[ParkingSpot], radius_m: float) -> dict[str, Any]:
    near = [(haversine_m(poi.lat, poi.lon, p.lat, p.lon), p) for p in spots]
    near = [(d, p) for d, p in near if d <= radius_m]
    return {
        "disabled_parking_radius_m": radius_m,
        "disabled_parking_spaces": sum(p.spaces for _, p in near),
        "nearest_disabled_parking_m": round(min(d for d, _ in near), 1) if near else None,
    }


def fetch_tile_osm(
    tile: Tile, settings: ScannerSettings, session: requests.Session, throttle: OverpassThrottle
) -> tuple[list[Poi], dict[tuple[str, int], dict[str, Any]]]:
    """Places owned by this tile (with entrance targets) and their parking context."""
    throttle.wait()
    data = run_query(build_tile_query(tile, settings), session, NoCache(), settings)  # type: ignore[arg-type]
    elements = data.get("elements", [])
    pois = [p for p in parse_pois(data, settings.amenity_list, mode="all") if tile.contains(p.lat, p.lon)]
    if settings.use_osm_entrances and pois:
        index = EntranceIndex.from_overpass({"elements": _entrance_elements(elements)})
        attach_entrances(pois, index, settings.entrance_max_offset_meters)
    spots = _parking(elements)
    context = {(p.osm_type, p.osm_id): parking_context(p, spots, settings.parking_context_radius_m) for p in pois}
    return pois, context


# ---------------------------------------------------------------------------------------
# Image side
# ---------------------------------------------------------------------------------------


def images_start_time(last_scanned_at: datetime | None, lookback_days: int) -> datetime | None:
    """Incremental scans only ask for images captured since the last scan, minus a lookback window,
    because Mapillary filters by *capture* time and people often upload weeks or months later."""
    if last_scanned_at is None:
        return None
    return last_scanned_at - timedelta(days=lookback_days)


def _near(images: list[MapillaryImage], lat: float, lon: float, radius_m: float) -> list[MapillaryImage]:
    dlat = radius_m / 111_000
    dlon = radius_m / (111_000 * 0.5)  # generous; exact distance is checked in filter_images
    return [i for i in images if abs(i.lat - lat) <= dlat and abs(i.lon - lon) <= dlon]


def relative_bearing(target_bearing: float, heading: float | None) -> float | None:
    """Signed angle of the target from the image centre: + = right, - = left."""
    if heading is None:
        return None
    return round((target_bearing - heading + 180.0) % 360.0 - 180.0, 2)


class GoogleViews:
    """Optional Google Street View views for unrated places, on top of the open providers.

    Off unless GOOGLE_VIEWS_PER_POI > 0 and GOOGLE_MAPS_API_KEY is set. Metadata lookups are free;
    each downloaded view is a billed request, so the total is capped by GOOGLE_MAX_IMAGES (counted in
    the DB, across all runs and workers; parallel requests may overshoot it by a few).
    A fatal answer from Google (bad key, quota) switches Google off for this worker; open photos go on.
    Google imagery is not open data: never derive OSM tags from provider='google' jobs.
    """

    def __init__(self, settings: ScannerSettings, session: requests.Session, engine: Engine) -> None:
        self.per_poi = settings.google_views_per_poi
        self.cap = settings.google_max_images
        self.enabled = self.per_poi > 0 and bool(settings.google_maps_api_key)
        self.client = (StreetViewClient(session, settings.google_maps_api_key, per_place=self.per_poi)
                       if self.enabled else None)
        self.used = db.count_provider_images(engine, "google") if self.enabled else 0
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self.enabled and self.used < self.cap

    def describe(self) -> str:
        if not self.enabled:
            return "google off"
        return f"google {self.per_poi}/place, {self.used}/{self.cap} images used"

    def fetch(self, poi: Poi, data_dir: Path) -> list[dict[str, Any]]:
        if not self.active or self.client is None:
            return []
        try:
            views = self.client.views_for(poi.poi_id, poi.target_lat, poi.target_lon, data_dir,
                                          f"{poi.osm_type}{poi.osm_id}")
        except GoogleError as exc:
            log.error("Google Street View switched off for this worker: %s", exc)
            self.enabled = False
            return []
        except requests.RequestException as exc:
            log.warning("Google Street View request failed for %s: %s", poi.poi_id, exc)
            return []
        with self._lock:
            self.used += len(views)
            if self.used >= self.cap:
                log.warning("Google image cap reached (%d); only open providers from now on", self.cap)
        return views


# ---------------------------------------------------------------------------------------
# Job planning (pure, unit-tested)
# ---------------------------------------------------------------------------------------


@dataclass
class JobPlan:
    insert: list[ScoredImage] = field(default_factory=list)
    skip_ids: list[int] = field(default_factory=list)


def plan_jobs(candidates: list[ScoredImage], existing: list[db.ExistingJob], max_per_poi: int) -> JobPlan:
    """Decide which new images to queue for one place, given what is already queued.

    * images already queued (any status) are never queued again;
    * free slots (``max_per_poi`` minus pending/processing/done jobs) are filled best-first;
    * a better new image replaces the worst still-*pending* job (that job becomes 'skipped').
      Jobs already processed or in progress are never replaced.
    """
    plan = JobPlan()
    known = {j.image_id for j in existing}
    fresh = sorted((c for c in candidates if c.image.image_id not in known), key=lambda c: -c.score)
    active = [j for j in existing if j.status in ACTIVE_JOB_STATES]
    free = max(0, max_per_poi - len(active))
    plan.insert.extend(fresh[:free])
    replaceable = sorted((j for j in active if j.status == "pending"), key=lambda j: j.score or 0.0)
    for cand in fresh[free:]:
        if not replaceable or (replaceable[0].score or 0.0) >= cand.score:
            break
        plan.skip_ids.append(replaceable.pop(0).id)
        plan.insert.append(cand)
    return plan


# ---------------------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------------------


@dataclass
class TileScanStats:
    pois: int = 0
    images: int = 0
    jobs: int = 0
    replaced: int = 0
    download_failures: int = 0
    google: int = 0

    def as_db(self) -> dict[str, int]:
        return {"pois": self.pois, "images": self.images, "jobs": self.jobs}


def scan_tile(
    claim: db.ClaimedTile,
    worker: str,
    engine: Engine,
    settings: ScannerSettings,
    session: requests.Session,
    client: ImageSources,
    throttle: OverpassThrottle,
    google: GoogleViews | None = None,
) -> TileScanStats | None:
    """Scan one claimed tile end to end. Returns None if the lease was lost (nothing written)."""
    tile = claim.tile
    stats = TileScanStats()

    pois, context = fetch_tile_osm(tile, settings, session, throttle)
    stats.pois = len(pois)

    to_queue = [p for p in pois if settings.enqueue_rated_pois or not p.wheelchair]
    images: list[MapillaryImage] = []
    if to_queue:
        start = images_start_time(claim.last_scanned_at, settings.rescan_lookback_days)
        images = client.in_bbox(*tile.buffered_bounds(settings.image_margin_meters), start_captured_at=start)
    stats.images = len(images)

    now = datetime.now(timezone.utc)
    keys = [(p.osm_type, p.osm_id) for p in to_queue]
    with engine.connect() as conn:
        existing = db.existing_jobs(conn, keys)

    plans: dict[tuple[str, int], tuple[Poi, JobPlan]] = {}
    for poi in to_queue:
        nearby = _near(images, poi.target_lat, poi.target_lon, settings.radius_for(poi.category) + 5)
        nearby += client.for_poi(poi)  # Wikimedia Commons for civic places
        scored, _ = filter_images(poi, nearby, settings, now)
        ranked = select_top(scored, settings.max_images_per_poi, settings.one_per_sequence_first)
        plan = plan_jobs(ranked, existing.get((poi.osm_type, poi.osm_id), []), settings.max_images_per_poi)
        if plan.insert or plan.skip_ids:
            plans[(poi.osm_type, poi.osm_id)] = (poi, plan)

    # Download before opening the write transaction (network I/O must not hold DB locks).
    job_rows: list[dict[str, Any]] = []
    skip_ids: list[int] = []
    downloads = [(poi, s) for poi, plan in plans.values() for s in plan.insert]
    if downloads:
        settings.images_dir.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=settings.workers) as pool:
            results = list(pool.map(
                lambda ps: download_image(ps[0], ps[1], settings.images_dir, session, client, settings.http_timeout_s),
                downloads,
            ))
        ok = {(poi.poi_id, s.image.image_id): path
              for (poi, s), (path, status) in zip(downloads, results) if status is not DownloadStatus.FAILED}
        stats.download_failures = len(downloads) - len(ok)
        for poi, plan in plans.values():
            # plan.insert = [free-slot images..., replacement images...]; replacement k retires
            # plan.skip_ids[k], but only if that replacement actually made it to disk.
            n_free = len(plan.insert) - len(plan.skip_ids)
            for idx, s in enumerate(plan.insert):
                path = ok.get((poi.poi_id, s.image.image_id))
                if path is None:
                    continue
                rel = path.relative_to(settings.data_dir).as_posix()
                job_rows.append(_job_row(poi, s, rel, idx + 1, claim.priority, settings))
                if idx >= n_free:
                    skip_ids.append(plan.skip_ids[idx - n_free])
    # Google views: once per unrated place (a place that already has one is not asked again on rescans).
    if google is not None and google.active and to_queue:
        wanted = [p for p in to_queue
                  if not any(j.image_id.startswith("google:") for j in existing.get((p.osm_type, p.osm_id), []))]
        if wanted:
            with ThreadPoolExecutor(max_workers=min(4, settings.workers)) as pool:
                fetched = list(pool.map(lambda p: (p, google.fetch(p, settings.data_dir)), wanted))
            for poi, views in fetched:
                for rank, view in enumerate(views, start=1):
                    job_rows.append(_google_job_row(poi, view, rank, claim.priority))
                    stats.google += 1

    stats.jobs = len(job_rows)
    stats.replaced = len(skip_ids)

    rated_keys = [(p.osm_type, p.osm_id) for p in pois if p.wheelchair] if not settings.enqueue_rated_pois else []
    with engine.begin() as conn:
        if not db.complete_tile(conn, claim, worker, stats.as_db()):
            conn.rollback()
            log.warning("tile %s: lease lost to another worker, discarding results", tile)
            return None
        db.upsert_pois(conn, [_poi_row(p, context[(p.osm_type, p.osm_id)], tile) for p in pois])
        db.mark_unseen_pois_removed(conn, tile, claim.claimed_at)
        db.skip_pending_jobs(conn, rated_keys, "place is already rated in OSM")
        db.skip_jobs_by_id(conn, skip_ids, "replaced by a better image")
        db.insert_jobs(conn, job_rows)
    return stats


def _poi_row(p: Poi, context: dict[str, Any], tile: Tile) -> dict[str, Any]:
    return {
        "osm_type": p.osm_type, "osm_id": p.osm_id, "name": p.name, "category": p.category,
        "category_key": p.category_key, "lat": p.lat, "lon": p.lon, "tlat": p.target_lat, "tlon": p.target_lon,
        "target_source": p.target_source, "entrance_node_id": p.entrance_node_id,
        "wheelchair_status": p.wheelchair, "context": context, "z": tile.z, "x": tile.x, "y": tile.y,
    }


def _google_job_row(poi: Poi, view: dict[str, Any], rank: int, priority: int) -> dict[str, Any]:
    """A candidate from StreetViewClient.views_for as a vlm_queue row. The view already faces the target."""
    captured = view.get("captured_at")
    return {
        "osm_type": poi.osm_type, "osm_id": poi.osm_id, "image_id": view["image_id"],
        "image_url": None, "local_path": view["local_image_path"],
        "distance_m": view["distance_meters"], "angle_diff_deg": 0.0, "relative_bearing_deg": 0.0,
        "target_bearing_deg": view["target_bearing_degrees"], "camera_heading_deg": None,
        "captured_at": datetime.fromisoformat(captured.replace("Z", "+00:00")) if captured else None,
        "creator_username": view.get("creator_username"), "score": view.get("score", 1.0),
        "provider": "google", "image_license": view["license"], "page_url": view["mapillary_url"],
        "source_is_pano": True, "pano_crop": json.dumps(view.get("pano_crop")), "rank": rank, "priority": priority,
    }


def _job_row(poi: Poi, s: ScoredImage, local_path: str, rank: int, priority: int,
             settings: ScannerSettings) -> dict[str, Any]:
    img = s.image
    cropped = s.crop_panorama and img.compass_angle is not None
    pano_crop = ({"yaw_deg": round(relative_yaw(s.target_bearing_degrees, img.compass_angle), 2),
                  "pitch_deg": settings.pano_pitch_deg, "fov_deg": settings.pano_fov_deg} if cropped else None)
    heading = None if cropped else img.compass_angle  # a crop is already centred on the target
    return {
        "osm_type": poi.osm_type, "osm_id": poi.osm_id, "image_id": img.image_id,
        "image_url": img.thumb_1024_url, "local_path": local_path,
        "distance_m": s.distance_meters, "angle_diff_deg": s.angle_diff_degrees,
        "relative_bearing_deg": 0.0 if cropped else relative_bearing(s.target_bearing_degrees, heading),
        "target_bearing_deg": s.target_bearing_degrees, "camera_heading_deg": heading,
        "captured_at": img.captured_at, "creator_username": img.creator_username, "score": s.score,
        "provider": img.provider, "image_license": img.license or MAPILLARY_LICENSE, "page_url": img.viewer_url,
        "source_is_pano": img.is_pano, "pano_crop": json.dumps(pano_crop) if pano_crop else None, "rank": rank, "priority": priority,
    }
