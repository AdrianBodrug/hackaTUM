# RampUp: how we choose street-level photos for a place

For each place without a wheelchair rating, we collect photos from public street-level imagery sources. A vision model and then a human use them to judge the entrance. This page lists every rule a photo has to pass, per source, with the values we actually used. The code lives in `pipeline/poi_pipeline/` (batch runs) and `pipeline/scanner/` (the background tile scanner). All values can be changed in `pipeline/.env`.

## 1. Which places

| Rule | Value |
|---|---|
| Area | Munich (OSM boundary `relation/62428`), cut into map tiles of about 410 × 410 m (zoom 16) |
| Place types | `amenity` = restaurant, cafe, fast_food, bar, pub, pharmacy, doctors, dentist, clinic, hospital, bank, post_office, library, townhall, cinema, theatre, school, university, kindergarten, community_centre, toilets, courthouse; plus every `shop=*` |
| Never a place | parking, parking_space, parking_entrance, bench, waste_basket, bicycle_parking |
| Photos are collected for | places **without** `wheelchair=*` (the places we want to rate) |
| Evaluation sets instead use | places **with** `wheelchair=yes \| limited \| no`. Other values such as `designated` are not used as ground truth. |
| Order (scanner) | Map tiles with the most unrated places are scanned first. Each place adds a weight: kindergarten and school 5; doctors, dentist, clinic and hospital 4; pharmacy, town hall, community centre, library, post office and university 3; other amenities 2; shops 1. (`pipeline/prioritize_tiles.py`) |

## 2. Where the camera should look: the door, not the map pin

The OSM point of a shop is often in the middle of the building. When OSM has an `entrance=*` node, we aim at that door instead.

| Rule | Value |
|---|---|
| Place drawn as a building (way) | Entrances on its outline, best type first: `main`, then `shop` / `yes`, then `secondary` / `staircase`, then `home` |
| Place drawn as a point inside a building | Entrances on the surrounding building, nearest first. Each step down in entrance type counts as 5 m extra. At most 40 m from the point. |
| Never used | `entrance=emergency`, `exit`, `service`, `garage`, `no`, `fire_exit` |
| No usable entrance | We aim at the OSM point. The manifest records this as `target_source: "poi"`. |

All distances and angles below are measured to this **target** point.

## 3. The sources

| Source | Licence | Used | How photos are found |
|---|---|---|---|
| **Mapillary** | CC BY-SA 4.0 | always | All photos in a box around the target (Graph API v4, up to 2,000 per request; a full tile is split into quarters when the limit is hit) |
| **Panoramax** | CC BY-SA 4.0 or Etalab 2.0 | always | Search across every Panoramax instance at once (STAC API, no token) |
| **Wikimedia Commons** | only CC0, public domain, CC BY, CC BY-SA | only for civic places (town hall, courthouse, library, theatre, museum) | Geotagged files within 80 m whose title or description **names the place**: two distinctive words of the name, ignoring words like "München", "Haus" or "Platz". Interior photos are dropped (Saal, Foyer, Treppenhaus, interior, …). |
| **KartaView** | CC BY-SA 4.0 | off | Practically no coverage in Munich (2 photos from 2016 near Marienplatz) |
| **Google Street View** | not open data | optional, see section 7 | Its own rules |

## 4. Filters every open photo has to pass

Mapillary, Panoramax and KartaView photos go through these checks in this order. Each check is counted in `run_summary.json → funnel`.

| # | Check | Value | Why |
|---|---|---|---|
| 1 | Distance from camera to target | at most **20 m**; **30 m** for civic places | From further away, a step at the door cannot be seen |
| 2 | Not too close | at least **2 m** | On top of the target, the direction to it is meaningless |
| 3 | Image exists | the source offers a downloadable version | Removed or unprocessed photos |
| 4 | Age | at most **6 years** old | Entrances get rebuilt; old photos mislead |
| 5 | Camera faces the target | the direction from camera to target is within **55°** of the camera heading | Dashcam photos often look along the street, past the door |
| 6 | Heading known | Mapillary's corrected heading (`computed_compass_angle`), or its raw compass if that is missing | Without a heading we cannot tell where the photo looks |

Special cases:
- **360° panoramas** always contain the target, so check 5 is skipped. Instead the panorama is cut into a flat **70° wide view, tilted 5° down**, aimed at the target (1024 × 1024 px). Without a heading, the crop cannot be aimed and the panorama is dropped.
- **Wikimedia** photos have no camera heading. Check 1 uses 80 m instead of 20 m, and checks 2 and 5 are skipped; the name match above replaces them.

## 5. Ranking and how many

Every photo that passes gets a score from 0 to 1:

| Part | Weight | 1.0 means | 0.0 means |
|---|---|---|---|
| Aim | 45% | target dead centre (panorama crops always 1.0, Wikimedia 0.5) | target at the 55° edge |
| Distance | 35% | camera at the target | camera at the search radius (Wikimedia: 80 m) |
| Recency | 20% | taken today; halves every 3 years | date unknown |

- At most **3 photos per place**, best score first.
- First at most **one photo per Mapillary sequence**, so the model gets three different viewpoints instead of three nearly identical frames from one drive. Free slots are then filled by score.
- Download size: **2048 px** wide. 1024 px loses too much of a door threshold.

## 6. The background scanner adds

| Rule | Value |
|---|---|
| Photos fetched per tile | the tile plus **35 m** around it, so a camera across the tile edge still counts |
| Rescans | a tile is scanned again after **30 days**. Only photos taken since the last scan (minus **180 days**, because people upload late) are fetched. |
| No duplicates | a photo already queued for a place is never queued again. A better new photo replaces the worst one still waiting for the AI. |
| Place got rated in OSM | its waiting photos are dropped from the AI queue |

## 7. Google Street View (optional, not open)

Google photos usually show the door better, but Google's terms do not allow deriving OpenStreetMap data from them. We use them **only to evaluate and compare models** and to help a human reviewer, never as the basis of a rating sent to OSM. `pipeline/export_osm.py` refuses such places by default.

| Rule | Value |
|---|---|
| Which panoramas | only Google's own street imagery ("© Google", 22-character panorama id). Photospheres uploaded by users or businesses are skipped: they are mostly shop interiors. |
| How they are found | 9 lookups (free metadata calls): the target plus 8 points on a 12 m ring around it, each within 20 m, outdoor only |
| Distance | panorama **3 to 25 m** from the target; closest to **10 m** first |
| Several views | from different panoramas at least **4 m** apart |
| The view | 640 × 640 px, **70°** wide, tilted **5° down**, facing the target |
| Per place | up to **2** (background scanner and the first evaluation sets), **1** (`data/vlm_eval_google2`) |
| Cost guard | at most **2,000** Google images in total, counted across all runs; Google is off by default (`GOOGLE_VIEWS_PER_POI=0`) |
| Order | a Google view scores 1.0, so it comes first among a place's photos |

## 8. Last check before the AI

`vision/quality.py` drops a photo before it reaches the model if it is **blurry** (Laplacian variance below 60 at 640 px), **too dark** (mean brightness below 45 of 255), **overexposed** (above 225) or **smaller than 480 px**. The model can then still say the entrance is not visible, too far, blocked or the wrong building.

## 9. What this gave us (Munich, 28 Nov 2026)

Background scanner, the first 135 map tiles in priority order:

| | |
|---|---|
| Places scanned | 5,290 (2,120 without rating) |
| Unrated places with at least one photo | 1,358 (64%) |
| Photos | 4,048: Google 2,150, Mapillary 1,731, Panoramax 165, Wikimedia 2 |

Unrated places without any usable photo become volunteer tasks ("needs a photo at the door").

Evaluation sets (places that are already rated, see `data/IMAGES.md`):

| Folder | Places (yes / limited / no) | Photos |
|---|---|---|
| `data/vlm_eval/` | 129 (38 / 45 / 46) | 197 Google first, then 290 open |
| `data/vlm_eval_google/` | 109 (29 / 40 / 40) | 197 Google |
| `data/vlm_eval_google2/` | 100 (34 / 33 / 33), none in an earlier set, at most 2 per tile | 100 Google, one per place |

## 10. Credit

Every photo keeps its author, licence and a link to the original: `creator_username`, `license` and `page_url` (`mapillary_url` in the manifest). The UI shows them under each photo. Mapillary and Panoramax photos are CC BY-SA 4.0 and need this credit wherever they are shown.
