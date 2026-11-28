"""Orchestrates the four steps and writes the outputs."""

from __future__ import annotations

import json
import logging
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from tqdm import tqdm

from .config import Settings
from .download import DownloadStatus, download_image
from .filtering import filter_images, select_top
from .http import JsonCache, atomic_write_bytes, build_session
from .mapillary import MapillaryAuthError
from .models import (
    MAPILLARY_LICENSE,
    OSM_ATTRIBUTION,
    Candidate,
    FunnelStats,
    ManifestEntry,
    Poi,
    ScoredImage,
)
from .overpass import fetch_pois
from .panorama import relative_yaw
from .sources import ImageSources
from .review import write_review_files

log = logging.getLogger(__name__)

MANIFEST_NAME = "vlm_input_manifest.json"
NO_IMAGERY_NAME = "pois_without_imagery.json"
SUMMARY_NAME = "run_summary.json"


@dataclass
class PoiResult:
    poi: Poi
    selected: list[ScoredImage] = field(default_factory=list)
    stats: FunnelStats = field(default_factory=FunnelStats)
    error: str | None = None


def _search_images(poi: Poi, client: ImageSources, settings: Settings, now: datetime) -> PoiResult:
    radius = settings.radius_for(poi.category) + settings.bbox_buffer_meters
    try:
        images = client.near(poi.target_lat, poi.target_lon, radius, poi=poi)
    except MapillaryAuthError:
        raise
    except (requests.RequestException, ValueError) as exc:
        return PoiResult(poi, stats=FunnelStats(mapillary_request_failures=1), error=str(exc)[:200])
    scored, stats = filter_images(poi, images, settings, now)
    selected = select_top(scored, settings.max_images_per_poi, settings.one_per_sequence_first)
    stats.images_selected = len(selected)
    return PoiResult(poi, selected, stats)


def _no_imagery_reason(r: PoiResult) -> str:
    if r.error:
        return "request_failed"
    if not r.stats.pois_with_any_image_in_radius:
        return "no_image_in_radius"
    if not r.stats.pois_with_facing_image:
        return "no_image_facing_target"
    return "download_failed"


def review_title(poi_mode: str) -> str:
    if poi_mode == "rated":
        return "Evaluation set: rated places (OSM rating shown)"
    return "VLM input: unrated places"


def _write_json(path: Path, data: Any) -> None:
    atomic_write_bytes(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def run(
    settings: Settings,
    *,
    limit: int | None = None,
    dry_run: bool = False,
    refresh_cache: bool = False,
    geojson_path: Path | None = None,
) -> dict[str, Any]:
    """Run the full pipeline. Returns the run summary (also written to ``run_summary.json``)."""
    started = datetime.now(timezone.utc)
    session = build_session(settings.max_retries, pool_size=max(16, settings.workers * 2))
    cache = JsonCache(settings.cache_dir, enabled_read=not refresh_cache)

    # Validate the token before the (potentially slow) Overpass step.
    client = ImageSources(settings, session, cache)
    client.check()
    log.info("image providers: %s (download size %s)", ", ".join(client.names), settings.image_size)

    # ---- Step 1: POIs --------------------------------------------------------------
    pois = sorted(fetch_pois(settings, session, cache, geojson_path), key=lambda p: (p.osm_type, p.osm_id))
    if limit is not None and limit < len(pois):
        if settings.poi_mode == "rated":
            pois = take_balanced(pois, limit)
        else:
            # Seeded random sample: reproducible and spread over the whole area, unlike the first N ids
            # (which are the oldest, mostly central OSM objects).
            pois = sorted(random.Random(42).sample(pois, limit), key=lambda p: (p.osm_type, p.osm_id))
    log.info("processing %d POIs", len(pois))

    # ---- Steps 2 + 3: images near each POI, field-of-view filter, ranking -------------
    results: list[PoiResult] = []
    with ThreadPoolExecutor(max_workers=settings.workers) as pool:
        futures = [pool.submit(_search_images, p, client, settings, started) for p in pois]
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Mapillary search", unit="poi"):
            results.append(fut.result())  # re-raises MapillaryAuthError and aborts the run
    results.sort(key=lambda r: (r.poi.osm_type, r.poi.osm_id))

    # ---- Step 4: download --------------------------------------------------------------
    local_paths: dict[tuple[str, str], Path] = {}
    totals = FunnelStats(pois_total=len(pois))
    jobs = [(r.poi, s) for r in results for s in r.selected]
    if not dry_run and jobs:
        settings.images_dir.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=settings.workers) as pool:
            futs = {
                pool.submit(download_image, poi, s, settings.images_dir, session, client, settings.http_timeout_s):
                (poi, s)
                for poi, s in jobs
            }
            for fut in tqdm(as_completed(futs), total=len(futs), desc="Downloading", unit="img"):
                poi, s = futs[fut]
                path, status = fut.result()
                if status is DownloadStatus.FAILED:
                    totals.images_download_failed += 1
                    continue
                if status is DownloadStatus.DOWNLOADED:
                    totals.images_downloaded += 1
                else:
                    totals.images_already_on_disk += 1
                local_paths[(poi.poi_id, s.image.image_id)] = path

    # ---- Outputs --------------------------------------------------------------------
    manifest: list[ManifestEntry] = []
    without: list[dict[str, Any]] = []
    for r in results:
        totals.add(r.stats)
        totals.pois_targeting_entrance += r.poi.target_source == "entrance"
        candidates = []
        for s in r.selected:
            path = local_paths.get((r.poi.poi_id, s.image.image_id))
            if not dry_run and path is None:
                continue  # download failed; the VLM cannot use it
            candidates.append(_candidate(s, path, settings.output_dir, settings))
        if candidates:
            manifest.append(_entry(r.poi, candidates))
        else:
            without.append({
                "poi_id": r.poi.poi_id, "osm_url": r.poi.osm_url, "name": r.poi.name,
                "category": r.poi.category, "lat": r.poi.lat, "lon": r.poi.lon,
                "target_source": r.poi.target_source, "reason": _no_imagery_reason(r),
                "ground_truth_wheelchair": r.poi.wheelchair,
            })
    totals.pois_in_manifest = len(manifest)

    labels: dict[str, dict[str, int]] = {}
    if settings.poi_mode == "rated":
        # If e.g. "no" places get usable photos less often, the evaluation set is biased; report it.
        for r in results:
            labels.setdefault(r.poi.wheelchair or "?", {"pois": 0, "in_manifest": 0})["pois"] += 1
        for m in manifest:
            labels[m.ground_truth_wheelchair or "?"]["in_manifest"] += 1

    out = settings.output_dir
    out.mkdir(parents=True, exist_ok=True)
    manifest_json = [m.model_dump(mode="json") for m in manifest]
    _write_json(out / MANIFEST_NAME, manifest_json)
    write_review_files(out, manifest_json, review_title(settings.poi_mode))
    _write_json(out / NO_IMAGERY_NAME, without)
    summary = {
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": dry_run,
        "limit": limit,
        "poi_mode": settings.poi_mode,
        "ground_truth_labels": labels or None,
        "poi_source": str(geojson_path) if geojson_path else "overpass",
        "attribution": {"osm": OSM_ATTRIBUTION, "mapillary": f"Images from Mapillary, {MAPILLARY_LICENSE}",
                        "panoramax": "Images from Panoramax contributors, CC-BY-SA 4.0 / Etalab 2.0 (per image)"},
        "image_providers": client.names,
        "panoramax_failures": client.secondary_failures,
        "funnel": totals.model_dump(),
        "config": settings.public_dump(),
    }
    _write_json(out / SUMMARY_NAME, summary)
    return summary


def _candidate(s: ScoredImage, path: Path | None, output_dir: Path, settings: Settings | None = None) -> Candidate:
    rel = path.relative_to(output_dir).as_posix() if path is not None else None
    img = s.image
    cropped = s.crop_panorama and img.compass_angle is not None
    pano_crop = None
    if cropped and settings is not None:
        pano_crop = {"yaw_deg": round(relative_yaw(s.target_bearing_degrees, img.compass_angle), 2),
                     "pitch_deg": settings.pano_pitch_deg, "fov_deg": settings.pano_fov_deg}
    return Candidate(
        image_id=img.image_id,
        local_image_path=rel,
        distance_meters=s.distance_meters,
        angle_diff_degrees=s.angle_diff_degrees,
        target_bearing_degrees=s.target_bearing_degrees,
        # A cropped panorama is already centred on the target: no heading, so consumers do not re-crop.
        camera_heading_degrees=None if cropped else (round(img.compass_angle, 2) if img.compass_angle is not None else None),
        angle_source="panorama" if img.is_pano else img.angle_source,
        captured_at=img.captured_at,
        is_pano=img.is_pano and not cropped,
        source_is_pano=img.is_pano,
        pano_crop=pano_crop,
        score=s.score,
        sequence_id=img.sequence_id,
        mapillary_url=img.viewer_url,
        creator_username=img.creator_username,
        license=img.license or MAPILLARY_LICENSE,
        quality_score=img.quality_score,
        provider=img.provider,
    )


def _entry(poi: Poi, candidates: list[Candidate]) -> ManifestEntry:
    return ManifestEntry(
        poi_id=poi.poi_id,
        osm_url=poi.osm_url,
        name=poi.name,
        category=poi.category,
        category_key=poi.category_key,
        lat=poi.lat,
        lon=poi.lon,
        target_lat=poi.target_lat,
        target_lon=poi.target_lon,
        target_source=poi.target_source,
        entrance_node_id=poi.entrance_node_id,
        entrance_type=poi.entrance_type,
        ground_truth_wheelchair=poi.wheelchair,
        candidates=candidates,
    )


def take_balanced(pois: list[Poi], limit: int, seed: int = 42) -> list[Poi]:
    """Round-robin across wheelchair labels so a small eval sample is not dominated by "yes".

    Each label's places are shuffled with a fixed seed: reproducible, and not biased towards the
    oldest (lowest-id) OSM objects.
    """
    by_label: dict[str, list[Poi]] = {}
    for p in pois:
        by_label.setdefault(p.wheelchair or "?", []).append(p)
    rng = random.Random(seed)
    queues = []
    for k in sorted(by_label):
        rng.shuffle(by_label[k])
        queues.append(by_label[k])
    out: list[Poi] = []
    i = 0
    while len(out) < limit and any(queues):
        q = queues[i % len(queues)]
        if q:
            out.append(q.pop(0))
        i += 1
    return out
