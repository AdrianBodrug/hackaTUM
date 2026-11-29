# RampUp data contract: pipeline → UI

**Status: agreed on Sat 28 Nov.** Version 1.

The UI reads one file, `results.json`, plus the image folder next to it. Nothing else.

- TypeScript type: [`ui/src/data/types.ts`](../ui/src/data/types.ts)
- Mock with 30 places in Maxvorstadt: [`ui/public/mock/results.json`](../ui/public/mock/results.json)

## The short version

`results.json` is the pipeline's `vlm_input_manifest.json` with two changes:

1. Each entry gets an **`ai`** block (the VLM's answer).
2. The list is wrapped in a small envelope (`schema_version`, `generated_at`, `pois`).

All existing manifest field names stay as they are. Extra manifest fields (`target_lat`, `score`, `angle_diff_degrees`, ...) may stay in the file; the UI ignores them.

## File layout

```
results.json
images/
  846758859_1094527632379875.jpg     ← as the pipeline already writes them
```

`local_image_path` is relative to `results.json`, same as in the manifest.

## Envelope

```json
{
  "schema_version": 1,
  "generated_at": "2026-11-28T13:00:00Z",
  "mock": false,
  "area": "München Maxvorstadt",
  "attribution": { "osm": "© OpenStreetMap contributors, ODbL 1.0", "images": "Mapillary, CC-BY-SA 4.0" },
  "pois": [ ... ]
}
```

Only `schema_version`, `generated_at` and `pois` are required.

## One POI

```json
{
  "poi_id": "node/12346156069",
  "osm_url": "https://www.openstreetmap.org/node/12346156069",
  "name": "Orplid",
  "category": "hairdresser",
  "category_key": "shop",
  "lat": 48.1523006,
  "lon": 11.5692558,
  "ground_truth_wheelchair": null,
  "candidates": [
    {
      "image_id": "1094527632379875",
      "local_image_path": "images/12346156069_1094527632379875.jpg",
      "mapillary_url": "https://www.mapillary.com/app/?pKey=1094527632379875",
      "captured_at": "2025-01-14T10:21:04Z",
      "creator_username": "someone",
      "distance_meters": 17.9,
      "license": "CC-BY-SA 4.0"
    }
  ],
  "ai": {
    "model": "name-of-the-vlm",
    "image_id": "1094527632379875",
    "entrance_visible": true,
    "name_match": true,
    "step_count": "1",
    "ramp_visible": true,
    "rating": "yes",
    "confidence": 0.74,
    "reasoning": "One step at the door, but a fixed ramp runs along the facade to the entrance."
  },
  "review": { "status": "unreviewed", "rating": null, "reviewed_at": null }
}
```

| Field | Type | Who writes it | Notes |
|---|---|---|---|
| `poi_id` | string | pipeline | `"node/123"`, `"way/456"`, `"relation/789"`. Unique. |
| `osm_url`, `name`, `category`, `category_key`, `lat`, `lon` | | pipeline | Unchanged from the manifest. `name` is `"Unnamed"` if OSM has none. |
| `ground_truth_wheelchair` | `"yes"` \| `"limited"` \| `"no"` \| `null` | pipeline | Existing OSM tag. Non-null means the place belongs to the evaluation set. |
| `candidates` | list | pipeline | Best first. **Empty list** = no usable photo (the places from `pois_without_imagery.json`). They stay in the file, so the map shows where a volunteer visit is needed. |
| `ai` | object \| `null` | VLM step | `null` = the model has not looked at this place. |
| `review` | object | **UI only** | The pipeline can leave it out. Missing = unreviewed. |

### `ai`

| Field | Type | Notes |
|---|---|---|
| `model` | string | Shown in the UI, so we can tell runs apart. |
| `image_id` | string \| `null` | The candidate the answer is based on. The UI shows this photo first. `null` if the model saw all candidates together. |
| `entrance_visible` | boolean | |
| `name_match` | boolean \| `null` | Does a sign match the place name? `null` = no sign readable. |
| `step_count` | `"0"` \| `"1"` \| `"2+"` \| `"unclear"` | Strings, not numbers. Later used for the "cheapest fix" ranking. |
| `ramp_visible` | boolean | |
| `rating` | `"yes"` \| `"limited"` \| `"no"` \| `"unclear"` | `"unclear"` = the model abstains. Same value as `prediction` in `evaluate_predictions.py`. |
| `confidence` | number, 0 to 1 \| `null` | Review mode shows the lowest first. `null` if the model gives none; then `unclear` places come first. |
| `reasoning` | string | One to three sentences, shown to the reviewer. |

### `review`

| Field | Type | Notes |
|---|---|---|
| `status` | `"unreviewed"` \| `"confirmed"` \| `"corrected"` \| `"entrance_not_visible"` | |
| `rating` | `"yes"` \| `"limited"` \| `"no"` \| `null` | The human's rating. `confirmed`: equal to `ai.rating`. `corrected`: the human's choice (also used when there was no AI suggestion). Otherwise `null`. |
| `reviewed_at` | ISO 8601 string \| `null` | |

Reviews live in the browser (localStorage) and leave it only through "Export reviews as JSON":

```json
[{ "poi_id": "node/123", "status": "corrected", "rating": "limited", "reviewed_at": "2026-11-28T14:06:30Z",
   "name": "Orplid", "category": "hairdresser", "category_key": "shop", "lat": 48.1523, "lon": 11.5692,
   "osm_url": "https://www.openstreetmap.org/node/123",
   "photo_providers": ["mapillary"], "ai_photo_provider": "mapillary", "ai_rating": "yes", "ai_model": "qwen3-vl" }]
```

The first four fields are the original format. The others (added for the OSM export) make the file self-contained: `photo_providers` lists the sources of the photos the reviewer saw, `ai_photo_provider` the source of the photo the AI judged.

The UI never writes to OSM or Wheelmap. `pipeline/export_osm.py` turns this file into an osmChange for the **OSM sandbox** (`master.apis.dev.openstreetmap.org`):

```bash
python pipeline/export_osm.py reviews-2026-11-28.json --mirror            # writes .osc + .report.json, sends nothing
OSM_ACCESS_TOKEN=... python pipeline/export_osm.py reviews-2026-11-28.json --mirror --upload   # one changeset
```

- Only `confirmed` / `corrected` reviews with a rating go out: never AI-only answers, never `entrance_not_visible`.
- Places whose reviewer saw Google Street View photos are skipped (`--allow-google-derived` lifts this in the sandbox only).
- Adds `wheelchair=<rating>` to the element as it is now on the server; a different existing value is a conflict and skipped.
- The sandbox does not have the real Munich ids. `--mirror` creates each missing place there as a new node (name, amenity/shop and address read from the live OSM API) with the rating, and a `note` linking the real element. An id that exists in the sandbox as an unrelated object is not touched.
- The real API is refused unless `--allow-production` is given (only after community sign-off per the OSM Import / Automated Edits guidelines).
- Auth: an OAuth 2.0 token with the `write_api` scope, registered at https://master.apis.dev.openstreetmap.org/oauth2/applications.

## Differences from the first sketch

The first sketch of this contract was written before the pipeline existed. Where the pipeline already has a name, the pipeline wins:

| First sketch | Now | Why |
|---|---|---|
| `id` | `poi_id` | Manifest and `predictions.jsonl` use `poi_id`. |
| `osm_wheelchair` | `ground_truth_wheelchair` | Manifest name. |
| `image` (one object or `null`) | `candidates` (list, may be empty) | The pipeline picks up to 3 photos per place. |
| `image.mapillary_id` | `image_id` | Manifest name. |
| `image.url` | `local_image_path` + `mapillary_url` | Mapillary thumbnail URLs expire, so the UI shows the downloaded file and links to mapillary.com. |
| `image.creator` | `creator_username` | Manifest name. |
| `image.distance_m` | `distance_meters` | Manifest name. |
| `ai.rating: "unknown"`, `step_count: "unknown"` | `"unclear"` | `evaluate_predictions.py` documents `unclear`. One word for "cannot tell" everywhere. |
| `confidence` required | `confidence` may be `null` | Not known yet whether the VLM gives one. |
| (none) | `ai.image_id` | With several photos, the reviewer must see the one the model judged. |
| (none) | `osm_url`, `category_key`, `license` | Already in the manifest, free to keep. |
| top-level list | envelope with `schema_version` | Lets the UI detect an old file and mark mock data. |

## Building `results.json`

`ui/scripts/build_results.py` joins the pipeline output and the VLM answers:

```bash
python3 ui/scripts/build_results.py data/vlm_ready predictions.jsonl --out ui/public/data
```

It reads `vlm_input_manifest.json` and `pois_without_imagery.json` from the first folder, attaches the VLM answers by `poi_id`, writes `results.json` and copies `images/`. The folder `ui/public/data/` is gitignored.

The VLM step writes **one line per place** (JSON Lines, or one JSON list):

```json
{"poi_id": "node/123", "model": "name-of-the-vlm", "image_id": "1094527632379875", "entrance_visible": true, "name_match": true, "step_count": "1", "ramp_visible": false, "rating": "limited", "confidence": 0.7, "reasoning": "One step at the door."}
```

- `prediction` is accepted instead of `rating`, so the same file works with `pipeline/evaluate_predictions.py`.
- Only `poi_id` and `rating` (or `prediction`) are required. Missing fields get neutral defaults: `step_count: "unclear"`, `confidence: null`, `name_match: null`, `entrance_visible: true` unless the rating is `unclear`.

## Decisions (Sat 28 Nov)

1. The UI side provides the join script (above).
2. One `ai` answer per place, not per photo.
3. `confidence` may be `null`; it is not known yet whether the VLM gives one.
4. `"unclear"` is the only word for "cannot tell", in `rating` and in `step_count`.
5. Places without a photo stay in the file with empty `candidates` and `ai: null`.

## Optional additions for the extensions (proposed, not agreed yet)

All of these are **optional and additive**. A `results.json` without them stays valid and the UI works as before. Nothing existing is renamed or removed.

| Where | Field | Type | Used by |
|---|---|---|---|
| POI | `profile_type` | string, default `"entrance"` | Which checklist the AI filled in. `"playground"` for the second checklist. |
| POI | `missing_tags` | list of OSM keys, e.g. `["toilets:wheelchair"]` | "Needs a photo" panel: tags worth collecting on site. |
| `ai` | `profile` | object, keys below | Detail panel, improvement measures. |
| candidate | `provider` | `"mapillary"` (default) \| `"panoramax"` \| `"kartaview"` \| `"wikimedia"` \| `"google"` | Photo credit. Written by the multi-source pipeline; `mapillary_url` then holds that provider's viewer link and `license` the photo's own licence. |

`ai.profile` for an **entrance** (every key optional, `null` or `"unclear"` = cannot tell):

| Key | Type | Notes |
|---|---|---|
| `step_count_exact` | integer \| `null` | `step_count` only knows `"2+"`. Measures need to tell 2 to 3 steps (fixed ramp) from more (case by case). Without it, `"2+"` is treated as 2 to 3 and marked as an estimate. |
| `step_height` | `"flush_or_tiny"` \| `"low_up_to_7cm"` \| `"high_over_7cm"` \| `"not_applicable"` \| `"unclear"` | Same values as `vision/triage.py` already produces. |
| `threshold` | `"none"` \| `"low"` \| `"high"` \| `"unclear"` | Door threshold. |
| `door` | `"automatic"` \| `"manual_light"` \| `"manual_heavy"` \| `"unclear"` | |
| `width_class` | `"narrow"` \| `"standard"` \| `"wide"` \| `"unclear"` | Under 80 cm, 80 to 90 cm, over 90 cm. |
| `obstacles` | list of strings | e.g. `["display_stand", "doormat"]`. Empty list = none seen. |

`ai.profile` for a **playground** (placeholder keys, sample data only; they will be replaced by the published checklist): `surface`, `path_step_free`, `equipment_wheelchair_usable`, `gate_width_class`, `seating`.

**Second dataset.** A second file in the same format can sit next to `results.json`, named `<collection>.json` (the mock ships `playgrounds.json`). Reviews for it are stored separately. The REST stub uses `GET /<collection>`.

## Uploads (`GET /uploads.json` from `vision/judge_server.py`)

Photos an organisation uploads become places in the collection `uploads`. It is the same format as `results.json`, served by the local photo service instead of a file, with `"area": "Uploaded by the organisation"`. The UI loads it from `${VITE_JUDGE_URL}/uploads.json` and shows an empty view if the service is not running.

What differs from a pipeline place:

| Field | Value for an upload |
|---|---|
| `poi_id` | `upload/<8 hex>` |
| `osm_url` | `""` (there is no OSM object) |
| `ground_truth_wheelchair` | the rating given with the upload, or `null`. The UI shows it as "Rating given with the upload". |
| `candidates[].provider` | `"upload"` |
| `candidates[].local_image_path` | `uploads/images/<image_id>.jpg`, relative to `uploads.json` |
| `candidates[].creator_username` | who uploaded it (the `uploader` query parameter), or `null` |
| `candidates[].distance_meters` | `0` (the photo's position is the place's position) |
| `ai` | `null` until the model was asked; then the usual object, with `image_id` of the photo it looked at |

Endpoints (all on `127.0.0.1`, browser origins on localhost only):

| Call | Does |
|---|---|
| `POST /uploads/inspect` (body: the image) | Returns `{lat, lon, captured_at}` read from the photo's EXIF data, `null` where missing. Stores nothing. |
| `POST /uploads?lat=&lon=&name=&category=&rating=&judge=1&uploader=` (body: the image) | Stores the photo as a place. `lat`/`lon` may be left out if the photo carries a position; otherwise HTTP 422 with `"code": "no_location"`. Two photos with the same name at the same spot become one place with two candidates. `judge=1` asks the model right away. |
| `POST /uploads/judge?poi_id=` | Asks the model about the newest photo of an uploaded place and stores the answer as `ai`. |
| `GET /uploads/images/<image_id>.jpg` | The stored photo. |

Reviews of uploaded places are stored like all others: in the browser, keyed by the dataset URL.

## About the mock

`ui/public/mock/results.json` is built by `python3 ui/scripts/make_mock.py`. The places are real (from `data/osm/*.geojson`). The photos, AI answers and reviews are **invented**, and the file carries `"mock": true`. The images are local SVG drawings, no Mapillary photos.

It covers: every `ai.rating`, every `step_count`, ramp, entrance not visible, name mismatch, no sign readable, all four review states, places with 0 to 3 photos, a photo without date and creator, an answer without confidence, `ai: null` with and without a photo, an unnamed place, a `way/` id, and 8 rated places including one false green (model says `yes`, OSM says `no`).

## OpenStreetMap background layer (`ui/public/osm/places.json`)

Separate from `results.json` and read-only. Every place from `data/overpass/*.overpassql` (rated and unrated), drawn as small dots under our own pins, with filters for wheelchair tag, place type and name. Places that are also in `results.json` (same `poi_id`) are not drawn twice.

```bash
python3 ui/scripts/build_osm_layer.py           # from the snapshot in data/osm/*.geojson
python3 ui/scripts/build_osm_layer.py --fetch   # fresh from the Overpass API
```

Rows are arrays in the order given by `fields`: `id, name, key, category, lat, lon, wheelchair, toilets_wheelchair, description, address`. `wheelchair` is `yes | limited | no | null` (`designated` → `yes`, other odd values → first known value or `null`). The URL can be changed with `VITE_OSM_URL`.
