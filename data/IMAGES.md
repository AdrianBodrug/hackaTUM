# Image datasets for the VLM: what each picture is and how to use it

For the vision lane (`vision/`) and the UI (`ui/`), and for any agent working on them. It describes the three image folders under `data/` on branch `feature/scanner-multisource`, as generated on 28 Nov 2026 by `pipeline/fetch_and_filter_pois.py` and `pipeline/google_streetview_test.py`. The code is documented in `pipeline/README.md` and `pipeline/SCANNER.md`.

## The three datasets

| Folder | What it is | Places | Images | OSM rating included |
|---|---|---|---|---|
| `data/vlm_ready/` | Unrated Munich places (no `wheelchair=*` in OSM): a seeded random sample of 300, of which 157 have a usable photo | 157 | 416 | no, these are the places to rate |
| `data/vlm_eval/` | Already-rated Munich places: 50 yes, 50 limited and 50 no sampled, of which 106 have a usable photo | 106 (33 yes / 36 limited / 37 no) | 290 | yes, `ground_truth_wheelchair` |
| `data/vlm_eval_google/` | Google Street View views of 25 places from `vlm_eval`, for a quality comparison | 25 (9 / 8 / 8) | 25 | yes |

Each folder contains:

| File | Contents |
|---|---|
| `vlm_input_manifest.json` | **the input**: a JSON list, one entry per place |
| `images/` | the pictures. Paths in the manifest are **relative to the manifest file**. |
| `review.html`, `review.csv` | for people: open `review.html` in a browser to page through every place |
| `pois_without_imagery.json` | places with no usable photo, i.e. volunteer missions (not in the Google folder) |
| `run_summary.json` | counts per filter stage, plus the config used (not in the Google folder) |

## Manifest format

One **place** entry:

| Field | Meaning |
|---|---|
| `poi_id` | `"node/123"` / `"way/456"`. Key for joining predictions. |
| `name`, `category`, `category_key` | OSM `name`, plus `amenity=*` or `shop=*` value and which of the two it is |
| `lat`, `lon` | the OSM point of the place |
| `target_lat`, `target_lon` | where the photos were aimed: the **entrance** if OSM has one, else the OSM point |
| `target_source` | `"entrance"` or `"poi"`. With `"poi"`, the door may be a few metres away from where the photo is aimed. |
| `ground_truth_wheelchair` | existing OSM rating (`yes` / `limited` / `no`), or `null`. **Never put this in the VLM prompt**: it is the answer key. |
| `candidates` | 1 to 3 pictures, **best first** |

One **candidate** (picture):

| Field | Meaning |
|---|---|
| `local_image_path` | e.g. `images/14031421780_1462603260915069.jpg` |
| `provider` | `mapillary`, `panoramax`, `wikimedia` or `google` |
| `distance_meters` | camera → target |
| `angle_diff_degrees` | how far off-centre the target was in the original camera view. `0` for crops, `null` for Wikimedia (no heading known). |
| `target_bearing_degrees` | compass direction from camera to target |
| `camera_heading_degrees` | compass direction the delivered image looks. **`null` means the image is already centred on the target: do not crop it again.** |
| `is_pano` | `true` only if the file is still a raw 360° panorama. In these datasets it is always `false`. |
| `source_is_pano` | `true` = the picture was cut from a 360° panorama by the pipeline |
| `pano_crop` | `{yaw_deg, pitch_deg, fov_deg}` used for that cut, relative to the panorama centre |
| `captured_at` | ISO date. Some photos are night shots or several years old. |
| `score` | ranking score in [0, 1]: aim, distance and recency |
| `mapillary_url` | viewer link for the photo, whichever provider it came from (the name is kept for the UI contract) |
| `creator_username`, `license` | photographer and licence; show them wherever the picture is shown |

## The four kinds of picture

| Kind | How to recognise it | Size | What it looks like | Handling |
|---|---|---|---|---|
| **Flat street photo** | `provider` mapillary/panoramax, `source_is_pano: false` | 2048 px wide | Mostly dashcams or bike cams looking along the street. The place is to one side of the frame; dashboards and parked cars often block it. | The target sits `target_bearing − camera_heading` degrees off-centre (negative = left), so cropping towards it helps. This is what `vision/common.py: crop_toward` does. |
| **360° crop** | `source_is_pano: true`, `camera_heading_degrees: null` | 1024 × 1024 | A 70°-wide view cut out of a panorama, **aimed at the target**, tilted 5° down. Often straight-on to the shopfront. | Already centred: **send as is, do not crop again**. |
| **Wikimedia Commons** | `provider: wikimedia` | 2048 px | A deliberate photo of a civic building, matched by name. It can be taken from further away (up to 80 m). | No heading: send the whole picture. |
| **Google Street View** (`vlm_eval_google` only) | `provider: google` | 640 × 640 | Level, daylight, aimed at the target with a 70° field of view and 5° downward tilt. Visibly the best quality of the four. | Already centred: send as is. |

Rule of thumb for any consumer: **crop towards the target only when `camera_heading_degrees` is not null and `is_pano` is false.** `vision/triage.py` already behaves this way: `angle_off` is computed only when both bearings exist.

## Known quality problems (check before blaming the model)

1. **Tilted 360° crops.** Some Mapillary panoramas were not recorded level, and the pipeline does not correct camera roll yet. A crop can then be rotated by tens of degrees. Example: `vlm_eval`, *M43*, `images/14031421780_1462603260915069.jpg`. A fix using Mapillary's `computed_rotation` is planned.
2. **Night and old photos.** Check `captured_at`. Photos are at most 6 years old in the open datasets; Google captures range from 2015 to 2026.
3. **Aim point is not the door.** With `target_source: "poi"`, the OSM point can sit in the middle of a building, so the photo shows the right building but maybe not the right door.
4. **Google panoramas very close to the target.** 4 of the 25 Google images were taken less than 3 m from the target point. Their viewing direction is unreliable: check `distance_meters`.
5. **Street photos rarely show a 7 cm step.** Earlier results in `vision/README.md`: the model judged 4 of 87 entrances on 1024 px street photos, and 12 of 12 on photos taken in front of the door. Answering "unclear" is expected, and correct.
6. **OSM ratings include the inside** (toilets, rooms). A place rated `limited` can look step-free from the street. Treat agreement with `ground_truth_wheelchair` as a sanity check, not as truth about the entrance alone.

## Licences and what may be done with each set

| Provider | Licence | May the picture or a rating derived from it go into OSM / Wheelmap? |
|---|---|---|
| Mapillary | CC-BY-SA 4.0 | yes, with attribution (link + photographer) |
| Panoramax | CC-BY-SA 4.0 or Etalab 2.0 (per image) | yes, with attribution |
| Wikimedia Commons | CC0 / PD / CC BY / CC BY-SA (per image) | yes, with attribution |
| **Google Street View** | Google Maps Platform terms, **not open** | **No.** For internal comparison only. Do not redistribute the images (this repository is private), do not publish them, and do not write any rating derived from them to OSM. |

Keep `vlm_eval_google` results separate from the open-data results, e.g. `data/vision/google.json`, and label them as Google-based in any report or slide.

## Running the VLM on them

```bash
python vision/triage.py data/vlm_eval/vlm_input_manifest.json        --out data/vision/eval.json   --first-only
python vision/triage.py data/vlm_eval_google/vlm_input_manifest.json --out data/vision/google.json --first-only
python pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json        data/vision/eval_predictions.jsonl
python pipeline/evaluate_predictions.py data/vlm_eval_google/vlm_input_manifest.json data/vision/google_predictions.jsonl
```

For a fair Google vs. open comparison, score the open run on the same 25 places: filter the `vlm_eval` predictions to the `poi_id`s in `vlm_eval_google`.

## Regenerating

You need a Mapillary token in `pipeline/.env`. Panoramax and Commons need none. See `pipeline/README.md`.

```bash
python pipeline/fetch_and_filter_pois.py --from-geojson data/osm/unrated.geojson --limit 300            # → data/vlm_ready
python pipeline/fetch_and_filter_pois.py --rated --from-geojson data/osm/rated.geojson --limit 150     # → data/vlm_eval
python pipeline/google_streetview_test.py --per-label 10        # needs GOOGLE_MAPS_API_KEY in pipeline/.env
```

Imagery © Mapillary, Panoramax and Wikimedia Commons contributors (per image in the manifest); Google Street View © Google. Map data © OpenStreetMap contributors (ODbL).
