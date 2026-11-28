# Image datasets for the VLM: what each picture is and how to use it

For the vision lane (`vision/`) and the UI (`ui/`), and for any agent working on them. It describes the three image folders under `data/` on branch `feature/scanner-multisource`, as generated on 28 Nov 2026 by `pipeline/fetch_and_filter_pois.py` and `pipeline/google_streetview_test.py`. The code is documented in `pipeline/README.md` and `pipeline/SCANNER.md`.

## The three datasets

| Folder | What it is | Places | Images | OSM rating included |
|---|---|---|---|---|
| `data/vlm_ready/` | Unrated Munich places (no `wheelchair=*` in OSM): a seeded random sample of 300, of which 214 have a usable photo. For 167 of them the first photo is from Google. | 214 | 306 Google + 416 open | no, these are the places to rate |
| `data/vlm_eval/` | Already-rated Munich places: 50 yes, 50 limited and 50 no sampled, of which 129 have a usable photo. For 109 of them the first photo is from Google. | 129 (38 yes / 45 limited / 46 no) | 197 Google + 290 open | yes, `ground_truth_wheelchair` |
| `data/vlm_eval_google/` | The **Google-only** view of `vlm_eval`, for a quality comparison: the same Google pictures, without the open ones. **Street-side only**: Google's own car imagery 3–25 m from the entrance, mostly 2 views per place. | 109 (29 / 40 / 40) | 197 | yes |
| `data/vlm_eval_google2/` | **Fresh ground truth, one photo per place**: 100 already-rated Munich places, none of them in any earlier eval set, at most 2 per z16 tile (spread over the city), labels balanced. Google-only, the single best view per place (3–25 m, about 10 m preferred, aimed at the OSM entrance where known: 21 of 100). Built from the scanner database by `pipeline/make_google_eval_set.py --places 100 --per-place 1 --append`. | 100 (34 / 33 / 33) | 100 | yes |
| `data/munich_scan/` | **Background scan of Munich**: unrated places in the first 135 scanned map tiles (priority order), all providers, up to 3 open photos + up to 2 Google views per place. Exported from the scanner database; see its README. | 1,358 with photos (762 without) | 4,048 (2,150 Google) | no, these are the places to rate |

Each folder contains:

| File | Contents |
|---|---|
| `vlm_input_manifest.json` | **the input**: a JSON list, one entry per place |
| `images/` | the pictures. Paths in the manifest are **relative to the manifest file**. |
| `review.html`, `review.csv` | for people: open `review.html` in a browser to page through every place |
| `review_google.html` | the same, showing only the Google Street View photos (in `vlm_ready` and `vlm_eval`) |
| `pois_without_imagery.json` | places with no usable photo, i.e. volunteer missions (not in the Google folder) |
| `run_summary.json` | counts per filter stage, plus the config used (not in the Google folder) |

## Google Street View comes first

In `data/vlm_ready/` and `data/vlm_eval/`, every place for which Google has a street-side view now lists **up to 2 Google views first** in `candidates`. They were added with `pipeline/add_google_views.py`. The Mapillary, Panoramax and Wikimedia photos stay behind them as fallback.

- `vision/triage.py --first-only` therefore judges the Google view whenever there is one.
- Places that had no open photo but have Google coverage were moved from `pois_without_imagery.json` into the manifest.
- To run on open photos only, skip candidates with `provider == "google"`.
- `data/vlm_eval_google/` stays as a Google-only comparison set.

**Never send a rating that is based on a `provider: "google"` picture to OpenStreetMap or Wheelmap** (see Licences below). Keep `provider` with every AI answer, so it is always known which picture a rating came from.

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
| **Google Street View** (`vlm_eval_google` only) | `provider: google` | 640 × 640 | Level, daylight, taken from the street and aimed at the entrance with a 70° field of view and 5° downward tilt. Visibly the best quality of the four. | Already centred: send as is. A place can have 2 views from different panoramas. |

**Only outside views of the entrance.** The question is whether the entrance can be used from the street, so interior pictures are excluded:
- **Google:** only Google's own street imagery ("© Google", 22-character panorama ids). User- and business-uploaded photospheres, which are mostly shop interiors, are skipped; 211 were skipped in this run. The camera must be 3–25 m from the entrance.
- **Wikimedia Commons:** files whose title or description indicates an interior (innen, interior, Saal, Foyer, Treppenhaus, Lesesaal, …) are skipped.
- **Mapillary and Panoramax** are street-level capture by design.

If you still find an interior picture, drop it and report its `image_id`.

Rule of thumb for any consumer: **crop towards the target only when `camera_heading_degrees` is not null and `is_pano` is false.** `vision/triage.py` already behaves this way: `angle_off` is computed only when both bearings exist.

## Known quality problems (check before blaming the model)

1. **Tilted 360° crops.** Some Mapillary panoramas were not recorded level, and the pipeline does not correct camera roll yet. A crop can then be rotated by tens of degrees. Example: `vlm_eval`, *M43*, `images/14031421780_1462603260915069.jpg`. A fix using Mapillary's `computed_rotation` is planned.
2. **Night and old photos.** Check `captured_at`. Photos are at most 6 years old in the open datasets; Google captures range from 2015 to 2026.
3. **Aim point is not the door.** With `target_source: "poi"`, the OSM point can sit in the middle of a building, so the photo shows the right building but maybe not the right door.
4. **Google coverage gaps.** 41 of the 150 sampled rated places have no Google street imagery 3–25 m from the entrance; they are listed in `data/vlm_eval_google/pois_without_imagery.json`. Google images are from 2022–23, so a shop may have changed since.
5. **Street photos rarely show a 7 cm step.** Earlier results in `vision/README.md`: the model judged 4 of 87 entrances on 1024 px street photos, and 12 of 12 on photos taken in front of the door. Answering "unclear" is expected, and correct.
6. **OSM ratings include the inside** (toilets, rooms). A place rated `limited` can look step-free from the street. Treat agreement with `ground_truth_wheelchair` as a sanity check, not as truth about the entrance alone.

## Licences and what may be done with each set

| Provider | Licence | May the picture or a rating derived from it go into OSM / Wheelmap? |
|---|---|---|
| Mapillary | CC-BY-SA 4.0 | yes, with attribution (link + photographer) |
| Panoramax | CC-BY-SA 4.0 or Etalab 2.0 (per image) | yes, with attribution |
| Wikimedia Commons | CC0 / PD / CC BY / CC BY-SA (per image) | yes, with attribution |
| **Google Street View** | Google Maps Platform terms, **not open** | **No.** For internal comparison only. Do not redistribute the images (this repository is private), do not publish them, and do not write any rating derived from them to OSM. |

Label Google-based results as such in any report or slide. In the mixed datasets, the `provider` of the judged picture decides: a rating from a `google` picture is for internal comparison or review only; a rating from a Mapillary, Panoramax or Wikimedia picture may go to OSM after human review.

## Running the VLM on them

```bash
python vision/triage.py data/vlm_eval/vlm_input_manifest.json        --out data/vision/eval.json   --first-only
python vision/triage.py data/vlm_eval_google/vlm_input_manifest.json --out data/vision/google.json --first-only
python pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json        data/vision/eval_predictions.jsonl
python pipeline/evaluate_predictions.py data/vlm_eval_google/vlm_input_manifest.json data/vision/google_predictions.jsonl
```

For a fair Google vs. open comparison, score the open run on the same 109 places: filter the `vlm_eval` predictions to the `poi_id`s in `vlm_eval_google`. To use both Google views per place, drop `--first-only`.

## Regenerating

You need a Mapillary token in `pipeline/.env`. Panoramax and Commons need none. See `pipeline/README.md`.

```bash
python pipeline/fetch_and_filter_pois.py --from-geojson data/osm/unrated.geojson --limit 300            # → data/vlm_ready
python pipeline/fetch_and_filter_pois.py --rated --from-geojson data/osm/rated.geojson --limit 150     # → data/vlm_eval
python pipeline/add_google_views.py data/vlm_ready data/vlm_eval   # Google views first; needs GOOGLE_MAPS_API_KEY in pipeline/.env
python pipeline/google_streetview_test.py                         # Google-only comparison set data/vlm_eval_google
```

Imagery © Mapillary, Panoramax and Wikimedia Commons contributors (per image in the manifest); Google Street View © Google. Map data © OpenStreetMap contributors (ODbL).
