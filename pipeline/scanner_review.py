#!/usr/bin/env python3
"""Export the scanner database to browsable pages (no API calls).

    python pipeline/scanner_review.py

Writes to DATA_DIR (default data/scanner/):
  map.html                 tile grid (scanned / queued) + every place coloured by status
  review.html, review.csv  one card per UNRATED place in scanned tiles: its queued photos, or
                           "no usable photo" (volunteer mission)
  vlm_input_manifest.json  places WITH photos, same format as the batch pipeline (VLM input)
  pois_without_imagery.json  unrated places without a usable photo
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import text  # noqa: E402

from poi_pipeline.models import MAPILLARY_LICENSE  # noqa: E402
from poi_pipeline.review import HTML_NAME, write_review_files  # noqa: E402
from scanner import db  # noqa: E402
from scanner.config import get_settings  # noqa: E402
from scanner.map_page import write_map  # noqa: E402
from scanner.tiles import Tile  # noqa: E402

QUERY = text("""
    SELECT p.osm_type, p.osm_id, p.name, p.category, p.category_key,
           ST_Y(p.location) AS lat, ST_X(p.location) AS lon,
           ST_Y(p.target_location) AS target_lat, ST_X(p.target_location) AS target_lon,
           p.target_source, p.entrance_node_id, p.wheelchair_status, p.context,
           q.mapillary_image_id, q.local_path, q.distance_m, q.angle_diff_deg, q.relative_bearing_deg,
           q.target_bearing_deg, q.camera_heading_deg, q.captured_at, q.creator_username, q.provider, q.image_license, q.page_url, q.source_is_pano, q.pano_crop, q.score, q.status::text AS job_status
      FROM pois p
      LEFT JOIN vlm_queue q ON (q.osm_type, q.osm_id) = (p.osm_type, p.osm_id) AND q.status <> 'skipped'
     WHERE p.wheelchair_status IS NULL AND p.removed_from_osm_at IS NULL
     ORDER BY p.osm_type, p.osm_id, q.score DESC
""")


def main() -> int:
    settings = get_settings()
    engine = db.make_engine(settings.database_url)
    entries: dict[str, dict] = {}
    with engine.connect() as conn:
        for r in conn.execute(QUERY).mappings():
            poi_id = f"{r['osm_type']}/{r['osm_id']}"
            e = entries.setdefault(poi_id, {
                "poi_id": poi_id, "osm_url": f"https://www.openstreetmap.org/{poi_id}",
                "name": r["name"], "category": r["category"], "category_key": r["category_key"],
                "lat": r["lat"], "lon": r["lon"], "target_lat": r["target_lat"], "target_lon": r["target_lon"],
                "target_source": r["target_source"], "entrance_node_id": r["entrance_node_id"],
                "entrance_type": None, "ground_truth_wheelchair": r["wheelchair_status"],
                "context": r["context"], "candidates": [],
            })
            if r["mapillary_image_id"] is None:
                continue  # unrated place without a usable photo
            e["candidates"].append({
                "image_id": r["mapillary_image_id"], "local_image_path": r["local_path"],
                "distance_meters": r["distance_m"], "angle_diff_degrees": r["angle_diff_deg"],
                "relative_bearing_degrees": r["relative_bearing_deg"],
                "target_bearing_degrees": r["target_bearing_deg"], "camera_heading_degrees": r["camera_heading_deg"],
                "captured_at": r["captured_at"].isoformat() if r["captured_at"] else None,
                "score": r["score"], "job_status": r["job_status"],
                "mapillary_url": r["page_url"] or f"https://www.mapillary.com/app/?pKey={r['mapillary_image_id']}",
                "creator_username": r["creator_username"], "license": r["image_license"] or MAPILLARY_LICENSE,
                "provider": r["provider"], "is_pano": False, "source_is_pano": r["source_is_pano"],
                "pano_crop": r["pano_crop"],
            })
        tiles = []
        for t in conn.execute(text("SELECT tile_z, tile_x, tile_y, status::text AS status, priority, pois_found, "
                                   "jobs_created FROM scan_tiles")).mappings():
            w, s, e, n = Tile(t["tile_z"], t["tile_x"], t["tile_y"]).bounds
            tiles.append({"z": t["tile_z"], "x": t["tile_x"], "y": t["tile_y"], "status": t["status"],
                          "priority": t["priority"], "pois_found": t["pois_found"],
                          "jobs_created": t["jobs_created"], "west": w, "south": s, "east": e, "north": n})
        rated = conn.execute(text("""
            SELECT osm_type || '/' || osm_id AS poi_id, name, category, ST_Y(location) AS lat, ST_X(location) AS lon,
                   wheelchair_status FROM pois WHERE wheelchair_status IS NOT NULL AND removed_from_osm_at IS NULL
        """)).mappings().all()
    manifest = list(entries.values())
    out = settings.data_dir
    out.mkdir(parents=True, exist_ok=True)
    # Same contract as the batch pipeline: the VLM manifest only lists places that have photos.
    vlm_ready = [e for e in manifest if e["candidates"]]
    without = [{k: e[k] for k in ("poi_id", "osm_url", "name", "category", "lat", "lon", "target_source")}
               | {"reason": "no_image_facing_target"} for e in manifest if not e["candidates"]]
    (out / "vlm_input_manifest.json").write_text(json.dumps(vlm_ready, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "pois_without_imagery.json").write_text(json.dumps(without, ensure_ascii=False, indent=2), encoding="utf-8")
    write_review_files(out, manifest, "Scanner: unrated places in scanned tiles")
    places = [{"poi_id": e["poi_id"], "name": e["name"], "category": e["category"], "lat": e["lat"], "lon": e["lon"],
               "wheelchair_status": None, "images": [c["local_image_path"] for c in e["candidates"]]} for e in manifest]
    places += [{**dict(r), "images": []} for r in rated]
    map_path = write_map(out, tiles, places)
    with_photos = sum(1 for e in manifest if e["candidates"])
    print(f"{out / HTML_NAME}  ({len(manifest)} unrated places: {with_photos} with photos, "
          f"{len(manifest) - with_photos} without)")
    print(f"{map_path}  ({len(tiles)} tiles, {len(places)} places incl. {len(rated)} already rated)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
