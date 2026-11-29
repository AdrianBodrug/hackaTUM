# RampUp tile-queue scanner (PostGIS)

This is the always-on version of `fetch_and_filter_pois.py`. It keeps a queue of map tiles in PostgreSQL/PostGIS. A background worker scans the tiles one by one, and the app can push the area a user is looking at to the front of the queue. The scanner reuses the batch pipeline's code for distance, bearing, filtering, entrance targeting and downloads, and reads the same `.env` settings.

```
seed_region.py ──(priority 1)──┐                         ┌─► pois (rated + unrated, context)
                               ├─► scan_tiles ─► tile_worker.py ─┤
POST /api/scan-viewport ─(10)──┘   (SKIP LOCKED)          └─► vlm_queue ─► (local VLM, next step)
```

## Quick start

```bash
pip install -r pipeline/requirements.txt
docker compose -f pipeline/docker-compose.yml up -d        # PostGIS on localhost:5433; schema auto-applied

python pipeline/seed_region.py --region "Garching bei München" --dry-run   # 207 tiles
python pipeline/seed_region.py --region "Garching bei München" --priority 1
python pipeline/tile_worker.py --max-tiles 5               # scan a few tiles, then stop
python pipeline/tile_worker.py --stats                     # queue counts

uvicorn api:app --app-dir pipeline --port 8000             # API, docs at http://localhost:8000/docs
```

For the size of a whole city: Munich is 2,034 tiles at z16. At roughly 5–20 s per tile with one worker, that is about 3–10 hours. Start with Garching or a viewport.

## Hand-off to the VLM and the UI

`scanner_review.py` exports the database into the **same folder format as the batch pipeline**. So the vision lane (`vision/triage.py`) and the UI (`ui/scripts/build_results.py`) read it unchanged:

```bash
python pipeline/scanner_review.py      # → data/scanner/: vlm_input_manifest.json, pois_without_imagery.json,
                                       #   images/, review.html, map.html
python vision/triage.py data/scanner/vlm_input_manifest.json --out data/vision/scanner.json --first-only
python ui/scripts/build_results.py data/scanner data/vision/scanner_predictions.jsonl --out ui/public/data
```

- **`vlm_input_manifest.json`** lists only unrated places that have photos. Image paths are relative to the file, and every image carries its bearings and photographer credit.
- **`pois_without_imagery.json`** lists the unrated places with no usable photo. The UI shows them as "no photo" (volunteer missions).
- **`map.html`** shows which tiles are scanned and which are still queued. **`review.html`** is the photo gallery.

## How it works

**Tiles.** Region boundaries come from Nominatim and are cut into z16 Slippy Map tiles, each about 410 × 410 m in Munich and well inside Mapillary's 0.01 deg² limit. Each place belongs to exactly one tile, by `mercantile.tile(lon, lat, 16)`. Images are fetched for the tile plus a 25 m margin, so a camera across the tile edge still counts.

**Claiming.** `FOR UPDATE SKIP LOCKED`, ordered by `priority DESC, last_scanned_at ASC NULLS FIRST`. A worker may claim:
- `pending` tiles whose backoff has passed
- `processing` tiles whose lease (`LEASE_MINUTES`) expired, because a worker crashed
- `completed` tiles with `base_priority > 0` that were last scanned more than `RESCAN_AFTER_DAYS` ago. This is the automatic incremental refresh of seeded regions.

**Scanning one tile:**
1. **One Overpass request** fetches:
   - amenities and shops, both rated and unrated (OSM ratings are stored as ground truth)
   - `parking_space=disabled` and `capacity:disabled`, stored as context
   - `entrance=*` nodes and their buildings, so the camera filter aims at the door
2. **Mapillary.** The query covers the tile plus margin. On a re-scan it passes `start_captured_at = last_scanned_at − RESCAN_LOOKBACK_DAYS`, because people upload late. A response that hits the 2,000-image cap is split into quadrants.
3. **Filter and rank** with the batch pipeline's code: up to 20 m, heading within 55°, no panoramas, at most 6 years old, top 3 per place, different sequences first.
4. **Plan VLM jobs** against what is already queued:
   - an image already queued is never queued again
   - free slots are filled first
   - a better new image replaces the worst job that is still `pending`, which becomes `skipped`. Jobs that are done or in progress are never replaced.
5. **Download** the images, then write everything in **one transaction**:
   - the tile is completed only if this worker still holds the lease; otherwise everything rolls back
   - places that became rated get their pending jobs `skipped`
   - places missing from OSM get `removed_from_osm_at`

**Failures** back off exponentially (2, 4, 8 … minutes, at most 6 h). After `MAX_TILE_RETRIES` attempts the tile is `failed`.

**Viewport requests** (`POST /api/scan-viewport`):
- Rejected with 422 above `VIEWPORT_MAX_TILES` (25).
- New, never-scanned or stale tiles (older than 30 days) become `pending` at priority 10. Priority is never lowered.
- Recently scanned and `processing` tiles are left alone.
- A `failed` tile is revived only after a cooldown of `FAILED_REQUEUE_MINUTES`, so the endpoint can't be used to hammer broken tiles.
- After the scan, a tile drops back to its `base_priority`.

## API

| Method | Path | |
|---|---|---|
| `POST` | `/api/scan-viewport` | body `{south, west, north, east}` → `202` with per-tile state and counts |
| `GET` | `/api/scan-viewport?south=…` | progress for a viewport, queues nothing (poll this) |
| `GET` | `/api/pois?south=…&unrated_only=true` | places with OSM rating, AI prediction, job counts, parking context |
| `GET` | `/health` | DB check |

## Data model (see `schema.sql`)

- **`scan_tiles`**: the spec's columns, plus:
  - `base_priority`, `next_attempt_at`, `claimed_at`/`claimed_by` (lease), `last_error`
  - `region`, and per-scan counts
- **`pois`**: the spec's columns, with these changes:
  - the key is `(osm_type, osm_id)`, because a node and a way can share an id
  - `target_location`/`target_source` hold the entrance when known
  - `context` (JSONB) holds disabled parking within 50 m
  - `removed_from_osm_at`
- **`vlm_queue`**: the spec's columns, plus:
  - `osm_type`, `priority` (copied from the tile, so viewport jobs reach the VLM first), `score`, `rank`, `captured_at`
  - `relative_bearing_deg`: signed, + = target right of the image centre. Use it to tell the VLM where to look.
  - `skipped` status

  `local_path` is relative to `DATA_DIR`. `db.claim_vlm_jobs()` is the consumer side for the VLM runner.

## Limits and operating notes

- **Overpass fair use.** Run **at most 2 workers** against the public Overpass API. `OVERPASS_MIN_INTERVAL_S` spaces their calls.
- **Nominatim** is used only by the admin seeding command: one request per run, generic User-Agent. Optionally set `NOMINATIM_EMAIL` for heavy use, per their policy.
- **On-demand is not instant.** A tile takes seconds to a minute, and the VLM comes after that. Clients should poll.
- **Unchanged images.** `start_captured_at` cannot see images whose capture date is older than the lookback window but were uploaded after the last scan. Raise `RESCAN_LOOKBACK_DAYS`, or set a tile's `last_scanned_at` to NULL to force a full re-scan.
- **Viewport bounds.** Viewports across the antimeridian are rejected.

## Tests

```bash
python -m pytest pipeline/tests -q
```

The DB tests run against the docker-compose database in a throwaway schema, and are skipped if it isn't running. They cover:
- claim order
- 6 concurrent workers never getting the same tile
- lease takeover
- backoff
- the viewport upsert rules
- automatic refresh
- removing places and skipping jobs
- VLM job priority
