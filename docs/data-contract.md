# Data contract: pipeline → UI

**Status: proposal, not agreed yet.** Version 1.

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
| `candidates` | list | pipeline | Best first. **Empty list** = no usable photo (the places from `pois_without_imagery.json`, if you include them). |
| `ai` | object \| `null` | VLM step | `null` = the model has not looked at this place. |
| `review` | object | **UI only** | The pipeline can leave it out. Missing = unreviewed. |

### `ai`

| Field | Type | Notes |
|---|---|---|
| `model` | string | Shown in the UI, so we can tell runs apart. |
| `image_id` | string \| `null` | The candidate the answer is based on. The UI shows this photo first. `null` if the model saw all candidates together. |
| `entrance_visible` | boolean | |
| `name_match` | boolean \| `null` | Does a sign match the place name? `null` = no sign readable. |
| `step_count` | `"0"` \| `"1"` \| `"2+"` \| `"unknown"` | Strings, not numbers. Later used for the "cheapest fix" ranking. |
| `ramp_visible` | boolean | |
| `rating` | `"yes"` \| `"limited"` \| `"no"` \| `"unclear"` | `"unclear"` = the model abstains. Same value as `prediction` in `evaluate_predictions.py`. |
| `confidence` | number, 0 to 1 | Review mode shows the lowest first. |
| `reasoning` | string | One to three sentences, shown to the reviewer. |

### `review`

| Field | Type | Notes |
|---|---|---|
| `status` | `"unreviewed"` \| `"confirmed"` \| `"corrected"` \| `"entrance_not_visible"` | |
| `rating` | `"yes"` \| `"limited"` \| `"no"` \| `null` | The human's rating. `confirmed`: equal to `ai.rating`. `corrected`: the human's choice. Otherwise `null`. |
| `reviewed_at` | ISO 8601 string \| `null` | |

Reviews live in the browser (localStorage) and leave it only through "Export reviews as JSON":

```json
[{ "poi_id": "node/123", "status": "corrected", "rating": "limited", "reviewed_at": "2026-11-28T14:06:30Z" }]
```

Nothing is ever written to OSM or Wheelmap.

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
| `ai.rating: "unknown"` | `"unclear"` | `evaluate_predictions.py` documents `unclear`. |
| (none) | `ai.image_id` | With several photos, the reviewer must see the one the model judged. |
| (none) | `osm_url`, `category_key`, `license` | Already in the manifest, free to keep. |
| top-level list | envelope with `schema_version` | Lets the UI detect an old file and mark mock data. |

## Open questions for the team

1. **Who joins manifest and VLM answers into `results.json`?** It is a small script: for each manifest entry, attach the `ai` block with the same `poi_id`.
2. **One answer per place or per photo?** This contract assumes one `ai` block per place. If the VLM answers per photo, we need `ai` inside each candidate instead.
3. **Does the VLM produce `confidence`?** Review mode sorts by it. If not, the UI falls back to "unclear first".
4. **`step_count` uses `"unknown"`, `rating` uses `"unclear"`.** Two words for the same idea. Fine for me either way; say if you want one.
5. **Places without photos:** include them (empty `candidates`, `ai: null`) so the map shows the whole picture, or leave them out?

## About the mock

`ui/public/mock/results.json` is built by `python3 ui/scripts/make_mock.py`. The places are real (from `data/osm/*.geojson`). The photos, AI answers and reviews are **invented**, and the file carries `"mock": true`. The images are local SVG drawings, no Mapillary photos.

It covers: every `ai.rating`, every `step_count`, ramp, entrance not visible, name mismatch, no sign readable, all four review states, places with 0 to 3 photos, a photo without date and creator, `ai: null` with and without a photo, an unnamed place, a `way/` id, and 8 rated places including one false green (model says `yes`, OSM says `no`).
