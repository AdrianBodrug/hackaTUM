# RampUp pipeline: POI → Mapillary → VLM dataset

`fetch_and_filter_pois.py` builds the input for RampUp's street-photo screening (main README: [How it works](../README.md#4-how-it-works)):

1. **OSM (Overpass):** amenities and shops in `TARGET_BBOX` **without** a `wheelchair` tag (nodes, ways and relations via `out center`).
2. **Aim at the door:** if OSM has an `entrance=*` node on the POI's building, the camera filter targets that door instead of the POI's centre point. See "What is beyond the spec" below.
3. **Mapillary Graph API v4:** images in a small bbox around the target, kept only if within `SEARCH_RADIUS_METERS` (Haversine). Panoramas are excluded by default.
4. **Field-of-view filter:** forward azimuth from camera to target vs. `computed_compass_angle`; keep if the shortest angular difference is at most `MAX_ANGLE_DIFF_DEGREES`.
5. **Rank + download:** score = angle, distance and recency; best `MAX_IMAGES_PER_POI` images, one per Mapillary sequence first. Thumbnails are saved to `OUTPUT_DIR/images/{osm_id}_{image_id}.jpg`.

## Run it

From the **repo root** (paths in `.env` are relative to where you run):

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows (Git Bash: source .venv/Scripts/activate)
# source .venv/bin/activate       # macOS / Linux
pip install -r pipeline/requirements.txt

cp pipeline/.env.example pipeline/.env    # then put your MLY|... token in it
```

**Test on a small bbox first.** The default `TARGET_BBOX` is the TUM Garching campus, about 60 POIs:

```bash
python pipeline/fetch_and_filter_pois.py --limit 10 --dry-run   # search + filter only, no downloads
python pipeline/fetch_and_filter_pois.py --limit 10             # with downloads
python pipeline/fetch_and_filter_pois.py                        # whole bbox
```

Then open `data/vlm_ready/run_summary.json` and look at the `funnel` to see where POIs and images drop out. Only then move to a bigger area (`--bbox 48.06,11.36,48.25,11.72` is roughly all of Munich, thousands of POIs).

The first Overpass call can take a minute. All raw API responses are cached in `data/cache/api/`, so re-runs are instant and only new downloads hit the network. Use `--refresh-cache` to re-fetch.

| Flag | Effect |
|---|---|
| `--bbox S,W,N,E` | override `TARGET_BBOX` |
| `--limit N` | only N POIs |
| `--dry-run` | no image downloads (`local_image_path` is `null`) |
| `--rated` | evaluation mode, see below |
| `--from-geojson PATH` | read POIs from an overpass-turbo export (e.g. `data/osm/unrated.geojson`) instead of Overpass |
| `--include-panoramas` | (now the default) keep 360° images and deliver them as crops aimed at the door |
| `--no-entrances` | aim at the POI point, as in the original spec |
| `--refresh-cache`, `--workers N`, `-v` | as named |

All settings, with defaults, are listed in [.env.example](.env.example).

## Evaluate the VLM on places that are already rated

Before trusting the model on unrated places, check it on places where OSM already knows the answer:

```bash
# 1. Same pipeline, but on places WITH wheelchair=yes|limited|no. Writes to EVAL_OUTPUT_DIR
#    (default data/vlm_eval/), never to OUTPUT_DIR, so answer keys don't leak into the real dataset.
#    With --limit, the sample is balanced across yes/limited/no (seeded, reproducible).
python pipeline/fetch_and_filter_pois.py --rated --limit 90 --bbox 48.06,11.36,48.25,11.72

# 2. Run your VLM over data/vlm_eval/vlm_input_manifest.json. Do NOT put ground_truth_wheelchair
#    in the prompt. Write one line per place:
#    {"poi_id": "node/123", "prediction": "no"}          # yes | limited | no | unclear

# 3. Score it
python pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json predictions.jsonl
```

The report shows:

- **abstention rate**: answering "unclear" is allowed and is never counted as an error.
- **accuracy** on the places the model did answer.
- **steps-visible precision**: of the places the model flagged 🔴/🟡, how many really have steps.
- **false green**: model says `yes`, truth is `no`. This is the number that must be close to 0.
- **🟢/🟡 confusions**.
- the full confusion matrix.

`run_summary.json → ground_truth_labels` shows how many places per label got usable imagery. If "no" places get photos less often, the evaluation set is skewed; say so when presenting numbers.

Caveats: OSM ratings are themselves human-made and sometimes outdated, and `wheelchair=*` also covers the inside (toilets, rooms), which no street photo shows. A place rated `limited` because of the toilet can look perfectly step-free from outside. Treat agreement as an upper-bound sanity check, not as ground truth for the entrance alone. The small Garching bbox has only about 6 `no` places, so use the Munich bbox (or `--from-geojson data/osm/rated.geojson`) for real numbers.

## Outputs (`OUTPUT_DIR`, default `data/vlm_ready/`)

| File | Contents |
|---|---|
| `vlm_input_manifest.json` | list of POIs with ≥ 1 usable image (format below) |
| `pois_without_imagery.json` | the rest, each with a `reason` (`no_image_in_radius`, `no_image_facing_target`, `request_failed`, `download_failed`). In the product these become **volunteer missions**. |
| `review.html` | **open this in a browser**: one card per place with its photos, OSM rating badge (rated mode), filters by rating / category / name, click a photo to enlarge |
| `review.csv` | one row per place for Excel / Sheets (best image, distance, angle, date, links) |
| `run_summary.json` | funnel counts per stage, label balance (rated mode), config used, attribution |
| `images/` | `{osm_id}_{image_id}.jpg`, 1024 px Mapillary thumbnails |

`review.html` and `review.csv` are written on every run. To rebuild them for existing folders without any API calls: `python pipeline/make_review.py data/vlm_eval data/vlm_ready`.

Manifest entry:

```json
{
  "poi_id": "node/846758859",
  "osm_url": "https://www.openstreetmap.org/node/846758859",
  "name": "Grundschule Garching West", "category": "school", "category_key": "amenity",
  "lat": 48.25, "lon": 11.64,
  "target_lat": 48.2501, "target_lon": 11.6402, "target_source": "entrance",
  "entrance_node_id": 123, "entrance_type": "main",
  "ground_truth_wheelchair": null,
  "candidates": [{
    "image_id": "1094527632379875",
    "local_image_path": "images/846758859_1094527632379875.jpg",
    "distance_meters": 9.4, "angle_diff_degrees": 6.1,
    "target_bearing_degrees": 212.3, "camera_heading_degrees": 206.2,
    "angle_source": "computed_compass_angle",
    "captured_at": "2024-09-19T10:21:04Z", "is_pano": false, "score": 0.81,
    "sequence_id": "abc", "mapillary_url": "https://www.mapillary.com/app/?pKey=1094527632379875",
    "creator_username": "someone", "license": "CC-BY-SA 4.0", "quality_score": null
  }]
}
```

`local_image_path` is relative to the manifest file.

## Image sources

| Provider | Default | What it adds | Licence |
|---|---|---|---|
| **Mapillary** | on | Most coverage. Flat photos and 360° panoramas. Downloaded at 2,048 px (`IMAGE_SIZE`; originals are 2.6k to 8k). | CC-BY-SA 4.0 |
| **Panoramax** | on | Open and run by OSM France and IGN, so no token is needed. Sparse in Munich, often sharper. Volunteer uploads land here. | CC-BY-SA 4.0 / Etalab 2.0 |
| **Wikimedia Commons** | on, civic places only | Deliberate photos of town halls, libraries and theatres. They have no heading, so the photo's title or description must name the place, and the distance limit is 80 m. | CC0 / PD / CC BY / CC BY-SA |
| **KartaView** | off | `api.kartaview.org` answers, but Munich has only a handful of photos from 2016. Enable it with `IMAGE_PROVIDERS=…,kartaview`. | CC-BY-SA 4.0 |

**360° panoramas** are kept, not discarded. The full panorama is downloaded into memory and cut into a flat 1024 × 1024 view (70° wide, tilted 5° down) aimed at the door, using `py360convert`. Only that crop is saved.

In the manifest a crop has these values, so the VLM does not crop it again:

| Field | Value for a crop |
|---|---|
| `is_pano` | `false` |
| `source_is_pano` | `true` |
| `pano_crop` | `{yaw_deg, pitch_deg, fov_deg}` |
| `camera_heading_degrees` | `null` |

**Effect** on the 300-place Munich sample, same filters, 28 Nov 2026: places with a usable photo went from **125 to 157**. 81 of the new photos are 360° crops, which usually face the shopfront straight on. Panoramax added 7.

Every candidate carries `provider`, `license` and `creator_username`. `mapillary_url` is the viewer link for whichever provider supplied the photo; the name was kept so the UI contract stays the same.

## What is beyond the spec, and why

- **Entrance targeting** (`USE_OSM_ENTRANCES`). For way POIs, entrances on the outline are used, with `main` preferred. For node POIs, the nearest entrance of the building that contains the point is used, within `ENTRANCE_MAX_OFFSET_METERS`. On Garching about 55% of POIs get a door, and about 15% in the dense city centre. Everything else falls back to the POI point.
- **One frame per sequence first.** Mapillary is mostly dashcam sequences, so the three best-scoring images are often consecutive frames of the same drive-by. This forces different viewpoints.
- **`MIN_DISTANCE_METERS`** (2 m): the bearing is meaningless when the camera is standing on the target.
- **`MAX_IMAGE_AGE_YEARS`** (6): old photos show shops that are no longer there.
- **SfM-corrected fields first.** `computed_geometry` and `computed_compass_angle` are used when present; raw GPS and compass are only a fallback, recorded in `angle_source`.
- **Expired thumbnail URLs.** Mapillary thumbnail URLs are signed and expire. Downloads from cached responses refresh the URL once via the Graph API.
- **Token handling.** The token is sent as an `Authorization: OAuth` header and checked up front, so it never appears in URLs, logs or cache files.
- **Attribution.** Every candidate carries `creator_username` + `license` (CC-BY-SA), and `run_summary.json` carries the OSM/ODbL notice. See the main README: [Photo sources and licences](../README.md#6-photo-sources-and-licences).

## Known limits

- The heading test assumes a horizontal field of view of roughly 2 × `MAX_ANGLE_DIFF_DEGREES`. Phone portrait shots are narrower, so 55° is generous. Our manual sample check suggested about 30° and 12 m for a strict set. Try `MAX_ANGLE_DIFF_DEGREES=30 SEARCH_RADIUS_METERS=12` and compare the funnels.
- There is no occlusion check (parked cars, trees). That is the VLM's job: its first question should be "is an entrance clearly visible?", and it should abstain otherwise.
- Building multipolygons (relations) are not used for entrance matching.

## Tests

```bash
pip install -r pipeline/requirements-dev.txt
python -m pytest pipeline/tests -q
```

The tests run offline. They cover the geometry, the filters, ranking, entrance matching, rated mode, the evaluation metrics, and a full fake end-to-end run including the cache.
