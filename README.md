<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/rampup-logo-transparent-dark.svg">
    <img src="docs/brand/rampup-logo.svg" alt="RampUp" width="340">
  </picture>
</p>

<p align="center"><b>AI drafts wheelchair-entrance ratings from street photos. A person confirms every one.</b></p>

<p align="center">hackaTUM 2026 · IMC Charity Challenge ("Use technology to create positive social impact") · team Themias</p>

---

**RampUp** helps an accessibility charity fill the gaps on [Wheelmap.org](https://wheelmap.org), the open map of wheelchair-accessible places run by Sozialhelden e.V. It finds the places that have no rating yet, collects street photos of their entrance, and asks a vision model what it sees at the door. When the model can see the door, it drafts a rating and a person confirms or corrects it with one key. When it cannot, RampUp says so and sends a volunteer to take one photo at that door, which the AI then judges in a few seconds. Ratings a person confirmed can be handed to OpenStreetMap as one changeset. In this project they go to OpenStreetMap's test server only.

RampUp is built for the work of Sozialhelden e.V., but it is **not affiliated with or endorsed by Sozialhelden**. We have not contacted them.

**State at submission (Sun 29 Nov 2026):** the whole chain runs end to end on real Munich data: place list, photo collection, AI drafts, human review, door photos, uploads and the OpenStreetMap sandbox. Numbers: [docs/pitch-numbers.md](docs/pitch-numbers.md). Demo walk-through: [docs/demo-script.md](docs/demo-script.md). Recorded fallback (40 s): [docs/demo/demo-walkthrough.mp4](docs/demo/demo-walkthrough.mp4). To try it: [Run it](#8-run-it).

---

## Contents

1. [The problem](#1-the-problem)
2. [What RampUp does](#2-what-rampup-does)
3. [Results](#3-results)
4. [How it works](#4-how-it-works)
5. [Safeguards](#5-safeguards)
6. [Photo sources and licences](#6-photo-sources-and-licences)
7. [What we learned, and what is not built](#7-what-we-learned-and-what-is-not-built)
8. [Run it](#8-run-it)
9. [Repo layout](#9-repo-layout)
10. [The charity and the challenge](#10-the-charity-and-the-challenge)
11. [Team](#11-team)
12. [Sources](#12-sources)

---

## 1. The problem

For a wheelchair user, one step at a door decides whether a trip is possible. **Wheelmap.org** answers exactly that question. It is run by **Sozialhelden e.V.**, a non-profit association from Berlin, has existed since 2010, is available in 32 languages and works worldwide. It is built on **OpenStreetMap (OSM)**: a place's rating is the OSM tag `wheelchair=yes | limited | no`.

Wheelmap's traffic-light criteria:

| Rating | Entrance | Inside |
|---|---|---|
| 🟢 `yes` | ground level, no steps | all rooms step-free (accessible toilet if there are visitor toilets) |
| 🟡 `limited` | **one step, max 7 cm** | most important rooms step-free |
| 🔴 `no` | a step higher than 7 cm, or several steps | important rooms not accessible |
| ⚪ unknown | not rated yet | |

We pulled every everyday place in Munich from OSM (night of 27 to 28 Nov 2026):

- **42% of 18,320 places have no rating** (7,702). 10,618 are rated: 4,934 yes, 2,225 limited, 3,447 no.
- The gaps are where daily life happens: only **16% of kindergartens**, **24% of schools**, **33% of doctors' practices** and **37% of dentists** are rated. Pharmacies are at 92%, banks 86%, cinemas 94%.
- Coverage is **84%** in the Altstadt (80331) and drops to **25 to 32%** in the west (81249, 81245, 81247: Aubing, Lochhausen) and the east (81929 Englschalking; 81827 Trudering at 40%).

![Munich coverage map](figures/munich_wheelchair_coverage.png)

Today, a volunteer has to visit every single place in person to check its entrance. There are not enough volunteers for thousands of places.

## 2. What RampUp does

RampUp is a web app for the charity's reviewers and volunteers, plus the pipeline that feeds it.

| Step | What happens | Where |
|---|---|---|
| 1. Find the gaps | Every Munich place without `wheelchair=*`, highest-priority areas first (kindergartens and schools weigh most, then doctors, then other places). | `pipeline/` |
| 2. Collect photos of the door | Street-level photos within a few metres, with the camera aimed at the OSM entrance where one is mapped, and crops from 360° panoramas pointed at the door. | `pipeline/`, [docs/image-selection.md](docs/image-selection.md) |
| 3. Draft a rating | A vision model answers fixed questions per photo (is the entrance visible? how many steps? a ramp?). Fixed rules turn the answers into a draft or into "needs a photo at the door". | `vision/` |
| 4. A person decides | The review UI shows the photo, the steps the AI saw and its reasoning. `C` confirms, `1` `2` `3` correct the rating. Nothing is published without this step. | `ui/` |
| 5. Close the rest with one door photo | "Needs a photo" lists the nearest places that need a photo at the door. A volunteer uploads it and the AI drafts a rating in a few seconds. An organisation can also upload many photos at once, with positions from the photos or a table. | `ui/`, `vision/judge_server.py` |
| 6. Hand it to OpenStreetMap | "Send to OpenStreetMap" shows what would be sent and why anything is left out, then sends the confirmed ratings as one changeset to OSM's **sandbox** (test server). | `pipeline/osm_bridge.py`, `pipeline/export_osm.py` |

Views in the app:

| View | What it shows | What is real |
|---|---|---|
| Review | Map, place list, detail panel with photo and AI answer, keyboard review mode, stats and filters | Real data and real AI answers (or a labelled mock) |
| Needs a photo | The five nearest places that need a photo at the door, or only tags | Derived from the loaded data. Places already rated in OSM or by a person are never asked for a photo. |
| Door photos | The AI on 12 entrance photos taken in front of the door, and a live photo check | Real AI answers on Wikimedia Commons photos; live check needs the local service |
| Uploads | An organisation adds its own photos as new places to review | Real; stored by the local service |
| OpenStreetMap layer | Every Munich place in OSM, rated or not, as a background layer with Wheelmap-style cluster bubbles | Read-only OSM snapshot (`ui/scripts/build_osm_layer.py`) |
| Send to OpenStreetMap | Preview and send of confirmed ratings | Real, to the OSM sandbox only |
| Measures | Places with steps, ranked by benefit per euro under a budget | Ranking logic is tested. **Cost ranges and weights are placeholders.** |
| Playgrounds | The same review flow on a second checklist type | **Preview with sample data**, labelled as such |

The app opens with a demo sign-in: any email and password work, nothing is sent or stored.

## 3. Results

Measured on 28 Nov 2026 with Claude Opus 5.5 unless noted. Method and every run: [docs/pitch-numbers.md](docs/pitch-numbers.md) and [data/eval/eval_report_sources_models.md](data/eval/eval_report_sources_models.md).

**Unrated places (what RampUp is for)**

| | Large Munich scan | Random sample |
|---|---|---|
| Unrated places | 2,120 (135 map tiles, priority order) | 300 |
| At least one street photo found | 1,358 (64%) | 214 (71%) |
| **AI drafted a rating** | **336 (16%, about 1 in 6)** | **49 (16%)** |
| ... using open photos only (no Google Street View) | 104 (5%, about 1 in 20) | 24 (8%, about 1 in 12) |
| **Needs a photo at the door** | **1,784 (84%)** | **247 (82%)** |
| Photos judged | 4,048 in 51 minutes (16 sessions in parallel) | 699 |

The scan is not a random sample of Munich: tiles with the most unrated kindergartens, schools and doctors were scanned first. For why the open-only rate matters, see [section 6](#6-photo-sources-and-licences).

**Places that already have a rating in OSM (can the drafts be trusted?)**

| Test set | Drafted | Agrees with OSM | Called accessible where OSM says "no" |
|---|---|---|---|
| 87 rated places, Google and open photos | 35 | 23 (66%) | 1 |
| 100 further rated places, one Google photo each | 19 | 14 (74%) | 0 |
| **Both sets, 187 places** | **54** | **37 (69%)** | **1** |
| 87 rated places, open photos only (API run) | 15 | 8 (53%) | 1 |
| A person guessing from the same 87 street photos | 84 | 30 (36%) | 19 |

Agreement with OSM is a lower bound: OSM rates the whole place, a photo shows one door.

**Photos taken at the door.** On 12 entrance photos from Wikimedia Commons, a local model on a laptop caught every entrance with steps; the larger local model judged 10 of them and got 9 right. Claude Opus 5.5 judged hand-uploaded door photos correctly in 2 to 5 seconds each. This is a small first test.

**Models, speed and cost.** Claude Opus 5.5 and OpenAI gpt-6.2-sol were equally good within what our tests can show. Small local models are no better than guessing on street photos but good on door photos. Opus costs about 3 s and 1.3 US cents per photo; gpt-6.2-sol about 0.45 US cents.

**Estimates for all of Munich** (extrapolated from our samples, read them as rough): screening every unrated place that has street photos would cost roughly 250 US dollars with Opus or 85 with gpt-6.2-sol, and would give roughly 1,200 drafts for a person to confirm with Google photos, or roughly 400 to 600 with open photos only. Everything else becomes a list of exactly which doors need a photo.

## 4. How it works

```
OpenStreetMap (Overpass, read-only) ──► unrated places, camera target = mapped entrance or the place's point
                │
                ▼
photo pipeline / tile scanner ──► Mapillary · Panoramax · Wikimedia Commons · 360° crops
                │                 (+ Google Street View in our tests, see section 6)
                │                 filters: distance, camera heading, one photo per sequence
                ▼
vision model (Claude Opus 5.5, gpt-6.2-sol or a local model) ──► answers per photo
                │
                ▼
fixed rules ──► draft rating (steps seen / no step seen)  or  "needs a photo at the door"
                │
                ▼
review UI (the charity) ──► a person confirms or corrects every draft
     │                              │
     │                              └──► Send to OpenStreetMap: confirmed ratings only, sandbox only
     └──► Needs a photo · Door photos · Uploads ──► local service: AI drafts a door photo in seconds
```

| Part | What it is | Docs |
|---|---|---|
| `pipeline/poi_pipeline/` | Batch pipeline: places from Overpass, entrance targeting, photos from Mapillary, Panoramax, Wikimedia Commons and 360° crops, filters, review gallery. Also builds the rated evaluation sets. | [pipeline/README.md](pipeline/README.md) |
| `pipeline/scanner/`, `tile_worker.py` | Always-on version: a queue of map tiles in PostGIS, scanned in priority order; the app can push the area on screen to the front. | [pipeline/SCANNER.md](pipeline/SCANNER.md) |
| `vision/triage.py` | Asks the model perception questions only and applies fixed rules. Backends: local Ollama, Anthropic, OpenAI, Gemini. Resumable, with a cost stop. | [vision/README.md](vision/README.md) |
| `vision/compare_runs.py` | Scores any run against places already rated in OSM: agreement and false greens. | [vision/README.md](vision/README.md) |
| `vision/judge_server.py` | Small local service for the UI: live door-photo check, uploads, OSM sandbox bridge. Holds the API key so the browser never sees it. | [Run it](#8-run-it) |
| `ui/` | Vite, React, TypeScript, Leaflet with an OpenFreeMap vector basemap. All data access goes through `ui/src/data/source.ts`. | [docs/data-contract.md](docs/data-contract.md) |
| `pipeline/export_osm.py`, `osm_bridge.py` | Turns human reviews into an osmChange, applies the export rules, sends to the sandbox. | [Safeguards](#5-safeguards) |
| `analysis/` | The coverage numbers in section 1 and the Mapillary coverage check. | [Run it](#8-run-it) |

## 5. Safeguards

A wrong 🔴 hides a place. A wrong 🟢 sends someone in a wheelchair to a door they cannot get through. So:

- **The AI never publishes a rating.** It answers perception questions (entrance visible? steps? how high? ramp?); fixed rules in `vision/triage.py` turn them into a draft. Every draft waits for a person.
- **"No step seen" is never shown as accessible on its own.** Green always needs a person.
- **The AI abstains when it cannot see the door** (parked cars, too far, wrong building). The place goes to "Needs a photo at the door" instead of getting a guess. In review mode, places with an AI draft come first, least certain first.
- **Every model or photo change is measured** on places already rated in OSM with `vision/compare_runs.py` before it is trusted. False greens must stay at 0; more answers only count if they are also right.
- **Export rules** (`pipeline/export_osm.py`, also used by the UI's bridge):
  - only ratings a person confirmed or corrected; AI drafts and "entrance not visible" never leave the machine;
  - one tag per place, `wheelchair=yes|limited|no`, in one changeset;
  - a different rating already on the map is not replaced;
  - ratings whose reviewer saw a Google Street View photo are refused for the real OpenStreetMap;
  - the real OSM API is refused unless `--allow-production` is given, and the UI's bridge is fixed to the sandbox. Before any real upload: OSM's Import and Automated Edits guidelines, sign-off from the local OSM community, and Sozialhelden.
- **Credit and privacy:** every photo keeps its creator, licence and link. Uploads are stored only on the computer running the service (with an API key, a photo is also sent to the model provider to be judged). The demo sign-in sends and stores nothing.

## 6. Photo sources and licences

| Source | Licence | Used for |
|---|---|---|
| OpenStreetMap data | ODbL, © OpenStreetMap contributors | places, ratings, entrances; attributed wherever shown |
| Mapillary | CC BY-SA 4.0 | street photos, incl. crops from 360° panoramas |
| Panoramax | CC BY-SA 4.0 | street photos |
| Wikimedia Commons | per photo, open licences | a few scan photos; the 12 door photos in `data/eval/control/` |
| OpenFreeMap / OpenMapTiles | open, attributed in the UI | basemap |
| Google Street View | **not open data**, Google Maps Platform terms | comparison in our tests and in the Munich scan only |

**About Google Street View.** To compare photo sources during the hackathon, we also fetched Google Street View photos (`pipeline/google_streetview_test.py`, `pipeline/add_google_views.py` and the scanner's optional Google views, all needing `GOOGLE_MAPS_API_KEY`). They are in `data/vlm_eval_google/`, `data/vlm_eval_google2/`, `data/vlm_ready/`, `data/vlm_eval/` and `data/munich_scan/`, and 232 of the 336 drafts in the Munich scan rest on one. Google photos and crops from 360° panoramas were the most useful sources: one photo was enough for a draft in 13% of cases each, against 6% for dashcam photos.

Google imagery cannot be the basis of a real product built on OSM. OpenStreetMap does not accept data derived from Google, and Google's terms restrict analysing Street View imagery and using Google Maps content to test machine-learning models. That is why:

- the OSM export refuses every rating whose reviewer saw a Google photo (the sandbox bridge accepts them, because the sandbox is a test server);
- section 3 reports the open-only rate next to the overall rate;
- a real deployment of RampUp would use open photos only, and volunteers' door photos could be shared on Panoramax or Mapillary so the open coverage improves.

## 7. What we learned, and what is not built

**Street photos are the limit, not the model.**

- Most open street photos are forward-facing bike or dashboard cameras. Within 25 m of an unrated place, 67% have some Mapillary photo and 59% one roughly facing the place (`analysis/mapillary_coverage.py`), but those numbers are a ceiling: a camera looking down the street "faces" every shop along it.
- Entrances are often blocked (parked cars, fences, building work) or too far away: a 7 cm step 15 m away is a few pixels.
- The OSM point is often not the door, and kindergartens and schools often have their entrance in a courtyard. That is why the pipeline aims at mapped `entrance=*` nodes where they exist.
- A person guessing from the same street photos was right only 36% of the time. The AI declines instead.

So the door photo is part of the product: RampUp drafts what street photos can show, and turns the rest into a precise list of doors that need one photo.

**Frontier models for street photos, local models for door photos.** On street photos, Claude Opus 5.5 and gpt-6.2-sol were clearly better than local models. On a photo taken at the door, a local model on a laptop was enough, so a volunteer's photo does not have to leave the computer.

**Not built or not measured:**

- Inside criteria (rooms, toilet). RampUp judges the entrance only.
- Walkable mission routes for volunteers. "Needs a photo" lists the five nearest places.
- Real accounts. The sign-in is a demo.
- Uploads to the real OpenStreetMap. The bridge goes to the sandbox only.
- The cost ranges in Measures are placeholders; the playground checklist is a preview with sample data.
- We have not timed a real review session. The counter in review mode shows the pace live.
- Our test sets are small (87, 100 and 12 places). One or two places move a percentage by several points. Step height is the weakest part: one 15 to 20 cm step was read as low.

**What would come next:** talk to Sozialhelden and Munich's OSM community about a reviewed import; run the screening on open photos only; organise mapping days where volunteers take the missing door photos and share them openly; then measure coverage before and after per district and place type.

## 8. Run it

### The review UI with mock data

Needs Node 20 or newer, no API keys.

```bash
cd ui
npm install
npm run dev        # http://localhost:5173, mock data: 30 places in Maxvorstadt
npm run smoke      # builds the app and checks that the mock loads
npm test           # unit tests (vitest)
```

Keyboard in review mode: `C` confirm, `1` `2` `3` rate, `X` entrance not visible, `N` skip, `P` back, `U` undo, `Esc` exit. An outlined pin is an AI draft, a filled pin is human-verified. Reviews are stored in the browser (localStorage); "Export reviews as JSON" downloads them.

Switches, in `ui/.env.local`: `VITE_LOGIN=off` skips the demo sign-in; `VITE_EXTENSIONS=off` leaves only the plain review tool (single views are switched in `ui/src/config/features.ts`). `VITE_MAP_STYLE` and `VITE_TILE_URL` change the basemap; without WebGL the map falls back to standard OSM image tiles. See `ui/.env.example`.

### The real Munich data

```bash
# from the repo root: join the manifest and the AI answers, copy the photos
python3 ui/scripts/build_results.py data/munich_scan data/predictions/munich_scan_claude_opus_5_5_session.jsonl \
    --out ui/public/data --area "Munich scan"
echo "VITE_RESULTS_URL=data/results.json" > ui/.env.local
cd ui && npm run dev
```

`--check-osm` asks Overpass (read-only) which places got a wheelchair tag since the pipeline ran. The format is in [docs/data-contract.md](docs/data-contract.md). `ui/public/data/` is gitignored.

### The local service: door-photo check, uploads, OpenStreetMap bridge

```bash
pip install anthropic pillow numpy requests
echo "ANTHROPIC_API_KEY=..." > .env          # in the repo root; .env is gitignored
set -a; source .env; set +a
python vision/judge_server.py                # http://127.0.0.1:8787
```

With a key, a photo goes to Claude (about 3 to 5 s); without one the service uses the local Ollama model and nothing leaves the computer. Without the service, the UI shows the photo instructions only.

**Uploads.** The Uploads view takes several photos at once; each becomes a place to review. The position comes from the photo if the camera stored one, otherwise "Pick on map" or "Use my location". A CSV can add positions, names and known ratings (`filename`, `lat`, `lon`, `name`, `category`, `rating`; German exports with semicolons and headers such as `Datei`, `Breite`, `Länge`, `Bewertung` work too). Uploads are stored in `data/uploads/` (gitignored; `UPLOAD_DIR` moves it).

**OpenStreetMap sandbox.** Previewing needs no account. Sending needs a sandbox account and a token, once:

```bash
# 1. create an account on https://master.apis.dev.openstreetmap.org (separate from the real OSM)
# 2. register an application at https://master.apis.dev.openstreetmap.org/oauth2/applications/new
#    redirect URI: urn:ietf:wg:oauth:2.0:oob   permission: "Modify the map"   untick "Confidential application"
python pipeline/osm_bridge.py authorise <client id>   # prints a link: open it, allow, copy the code
python pipeline/osm_bridge.py token <code>            # stores OSM_ACCESS_TOKEN in .env (gitignored)
python pipeline/osm_bridge.py check                   # "Connected to the sandbox: the token may edit the map."
```

The sandbox has its own small database, so our Munich places are created there as test copies (name and kind read from the live OSM, read-only). The same rules work from the command line: `python pipeline/export_osm.py reviews.json --mirror` builds the change without sending it.

### Run the AI on photos

```bash
# local model (macOS): see vision/README.md for Ollama setup
python vision/triage.py data/vlm_ready/vlm_input_manifest.json --out data/vision/ready.json

# a frontier model through its API (photos leave the machine, every call costs money)
pip install anthropic
export ANTHROPIC_API_KEY=...            # never commit it
python vision/triage.py data/vlm_ready/vlm_input_manifest.json --out data/vision/ready_claude.json \
    --backend anthropic --all-images --max-side 2048        # default model: claude-opus-5-5
```

`--backend openai` (`OPENAI_API_KEY`) and `--backend gemini` work the same way. `--budget-usd` stops a paid run before it passes a given amount. Runs are resumable.

**Measure a change before trusting it:**

```bash
python3 vision/compare_runs.py data/vlm_eval/vlm_input_manifest.json data/predictions/vlm_eval_v2.jsonl <new_predictions.jsonl>
```

### Collect photos

The batch pipeline and the tile scanner need a Mapillary token (and PostGIS for the scanner); setup and settings are in [pipeline/README.md](pipeline/README.md) and [pipeline/SCANNER.md](pipeline/SCANNER.md). The datasets in `data/` are described in [data/IMAGES.md](data/IMAGES.md).

```bash
pip install -r pipeline/requirements-dev.txt
python -m pytest pipeline/tests -q         # pipeline, scanner and export tests
```

### Coverage numbers (section 1)

```bash
# refresh the places: paste data/overpass/unrated.overpassql into https://overpass-turbo.eu, Run,
# Export → GeoJSON → data/osm/unrated.geojson; the same with rated.overpassql → data/osm/rated.geojson
pip3 install matplotlib requests mapbox-vector-tile
python3 analysis/coverage_analysis.py                                      # stats + figures/
export MAPILLARY_TOKEN='MLY|...'                                           # never commit it
python3 analysis/mapillary_coverage.py data/osm/unrated.geojson            # → data/mapillary/
```

## 9. Repo layout

```
README.md                    ← you are here
ui/                          ← the RampUp web app (Vite, React, TypeScript, Leaflet)
  src/features/              ← Measures, Needs a photo, Door photos, Uploads, Playgrounds
  scripts/build_results.py   ← joins a photo manifest and AI answers into the UI's results.json
  public/mock/               ← mock data (30 places in Maxvorstadt), door photos, playground sample
vision/                      ← AI entrance check: triage.py, compare_runs.py, judge_server.py, label.py
pipeline/                    ← places and photos
  poi_pipeline/              ← batch pipeline and photo sources
  scanner/, tile_worker.py   ← PostGIS tile-queue scanner
  export_osm.py, osm_bridge.py ← human reviews → OpenStreetMap sandbox
  tests/                     ← pytest
analysis/                    ← OSM coverage and Mapillary coverage checks
data/
  osm/, overpass/            ← Munich places (28 Nov 2026) and the Overpass queries
  vlm_ready/                 ← 300 random unrated places with photos
  munich_scan/               ← background scan: 2,120 unrated places, 4,048 photos
  vlm_eval/, vlm_eval_google/, vlm_eval_google2/ ← rated places for evaluation
  eval/                      ← evaluation reports, door-photo control set, human labels
  predictions/               ← every AI run (one JSON line per photo)
  mapillary/                 ← Mapillary coverage near unrated places
docs/
  pitch-numbers.md           ← every number we quote, with method
  demo-script.md, demo/      ← demo walk-through and recorded fallback
  data-contract.md           ← pipeline → UI file format
  image-selection.md         ← every rule a photo has to pass
  vision/                    ← model comparison and vision handoff
  brand/                     ← RampUp logo and icon
figures/                     ← Munich coverage map
```

## 10. The charity and the challenge

IMC's Charity Challenge asks for technology with positive social impact, scored on technical solution, impact (reach and depth) and presentation. The prize includes a €1,000 donation to an eligible charity.

- **The charity operates the tool.** RampUp is meant to be used by Sozialhelden e.V. (or any accessibility organisation) in its own mapping work, like IMC's example projects.
- **Theme:** inclusion directly; education and youth through kindergartens and schools, the places with the biggest gaps.
- **Reach:** works anywhere OpenStreetMap has places and open street photos exist. **Depth:** one step decides whether a person can enter at all.
- **Measurable:** coverage per district and place type before and after, and the accuracy numbers in section 3.

**Sozialhelden e.V.** is a registered association in Berlin (Amtsgericht Charlottenburg, VR 28655) that runs Wheelmap.org and is widely described as a non-profit. It is listed in the Bundestag lobby register as an organisation with public-interest purposes. We have not seen its tax-exemption notice, and we have not contacted Sozialhelden. Nothing here claims a partnership.

How we got here: we first reviewed the other sponsor challenges, then looked at an opportunity navigator for first-generation students and at a step-free access mapper. The second became RampUp once we found Wheelmap (a charity operating open data). Project Sidewalk (University of Washington) inspired the idea but is a university project without a Munich deployment.

## 11. Team

Team **Themias**, hackaTUM 2026:

- **Max**: review UI and its views, model runs and evaluation, OpenStreetMap sandbox bridge, pitch numbers
- **Kacper Kołodziejczyk**: photo pipeline, tile scanner and photo sources, evaluation sets, Munich scan, OSM export
- **Niloufar Asghari**: AI entrance check with local models, labelling tool, model comparison
- **Adrian Bodrug**: research and idea, charity and challenge fit, pitch deck, RampUp name and logo

## 12. Sources

- Wheelmap / Sozialhelden: https://wheelmap.org · https://sozialhelden.de · https://github.com/sozialhelden
- OSM wheelchair tagging: https://wiki.openstreetmap.org/wiki/Key:wheelchair
- OSM: don't copy from other maps: https://wiki.openstreetmap.org/wiki/Don't_copy_from_other_maps
- OSM Automated Edits code of conduct: https://wiki.openstreetmap.org/wiki/Automated_Edits_code_of_conduct
- OSM street-level imagery licences: https://wiki.openstreetmap.org/wiki/Street-level_imagery
- OSM sandbox (test server): https://master.apis.dev.openstreetmap.org
- Google Map Tiles API policies: https://developers.google.com/maps/documentation/tile/policies
- Mapillary API docs: https://www.mapillary.com/developer/api-documentation
- Panoramax: https://panoramax.fr
- OpenFreeMap: https://openfreemap.org
- Project Sidewalk: https://sidewalk-cdmx.cs.washington.edu/about
- Overpass Turbo: https://overpass-turbo.eu
