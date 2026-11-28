# Wheelmap Mission Control

**hackaTUM 2026 · IMC Charity Challenge ("Use technology to create positive social impact")**

> A volunteer and review toolkit built **on top of [Wheelmap.org](https://wheelmap.org)** that sends accessibility mappers to the places that matter most (kindergartens, schools, doctors in the under-mapped parts of Munich), guides them to capture a usable photo and an accurate rating, uses AI to triage and quality-check that work, and lets the charity approve every rating before it reaches the map.

**Status (Sat 28 Nov, evening):** the chain works end to end. The pipeline collects street photos for places without a wheelchair rating, a vision model drafts an entrance check (steps, step height, ramp), and a human confirms or corrects every draft in the review UI. Where street photos are not enough, the app asks for a photo taken at the door and the AI judges that photo in a few seconds. Nothing is written to OpenStreetMap or Wheelmap. To see it: [Run the UI](#run-the-ui). Numbers for the pitch: [docs/pitch-numbers.md](docs/pitch-numbers.md). Demo walk-through: [docs/demo-script.md](docs/demo-script.md).

---

## Contents

1. [The problem in one minute](#1-the-problem-in-one-minute)
2. [What we want to build](#2-what-we-want-to-build)
3. [Why this fits the IMC challenge](#3-why-this-fits-the-imc-challenge)
4. [What the data says](#4-what-the-data-says)
5. [What we tried and what did not work](#5-what-we-tried-and-what-did-not-work)
6. [How this could fail, and how we avoid it](#6-how-this-could-fail-and-how-we-avoid-it)
7. [Proposed architecture and work split](#7-proposed-architecture-and-work-split)
8. [Where we stand](#where-we-stand)
9. [Repo layout and how to reproduce everything](#9-repo-layout-and-how-to-reproduce-everything)
10. [Rules we must not break (licences)](#10-rules-we-must-not-break-licences)
11. [Background: how we got to this idea](#11-background-how-we-got-to-this-idea)
12. [Sources](#12-sources)

---

## 1. The problem in one minute

For a wheelchair user, one step at a door decides whether a trip is possible. **Wheelmap.org** is the world's largest open map answering exactly that question. It is run by **Sozialhelden e.V.**, a non-profit association from Berlin, has existed since 2010, is available in 32 languages and works worldwide. It is built on **OpenStreetMap (OSM)**: a place's rating is simply the OSM tag `wheelchair=yes | limited | no`.

Wheelmap's traffic-light criteria:

| Rating | Entrance | Inside |
|---|---|---|
| 🟢 `yes` | ground level, no steps | all rooms step-free (accessible toilet if there are visitor toilets) |
| 🟡 `limited` | **one step, max 7 cm** | most important rooms step-free |
| 🔴 `no` | a step higher than 7 cm, or several steps | important rooms not accessible |
| ⚪ unknown | not rated yet | |

The map has a lot of data, but it is concentrated in the wrong places. We pulled every everyday place in Munich from OSM (night of 27 to 28 Nov):

- **58%** of 18,320 places have a rating. Not bad overall.
- But only **16% of kindergartens**, **24% of schools**, **33% of doctors' practices** and **37% of dentists** are rated. Pharmacies are at 92%, banks 86%, cinemas 94%.
- Coverage is **84%** in the Altstadt (80331) and drops to **25 to 32%** in the west (Aubing, Lochhausen area: 81249, 81245, 81247) and the east (81929 Englschalking, 81827 Trudering at 40%).

**In one sentence:** Munich's accessibility map is good where tourists go and poor where daily life happens: daycare, school, the doctor.

![Munich coverage map](figures/munich_wheelchair_coverage.png)

Gaps like this are not permanent. Organised mapping works: in 2019, 25 Booking.com employees raised the share of rated places in Amsterdam from 56% to 68% in one afternoon. What is missing is a way to aim that effort at the places that matter and to keep the quality high.

## 2. What we want to build

We do **not** build a new map. We build the tools around Wheelmap that make volunteers faster and the charity's data better.

### a) Mission planner (for volunteers)
- Takes all unrated places from OSM and ranks them: place type (kindergarten, school and doctor first), how badly the district is covered, and whether a usable street photo already exists.
- Groups them into walkable **missions** ("8 places in Aubing, 40 minutes").
- Volunteers can also **add places** that are missing from the map.

### b) Guided capture app (for volunteers, mobile web)
- Shows which door to go to (from OSM `entrance=*` points where they exist).
- Tells the volunteer how to take the photo: stand 3 to 5 m away, get the threshold in the frame.
- **Instant AI photo check:** "too far", "door not visible", "blurry, retake". This is where the AI is most reliable and most useful.
- Three tap questions that map directly onto the Wheelmap criteria: *Is there a step? How many? Higher than a hand's width (7 cm)?*
- Optional: upload the photo to Mapillary (CC-BY-SA), so future remote checks have better images.

### c) Remote pre-scan (AI triage, secondary)
- For unrated places, find existing **open** street-level photos (Mapillary) and let a vision model sort each place into exactly one bucket:
  1. **Steps clearly visible** → suggest 🔴/🟡 for human review
  2. **No usable view** → becomes a volunteer mission
  3. **Looks level** → needs human confirmation; **never** auto-marked 🟢
- A strict image filter runs first (see section 6). Most places will be rejected, and that is fine.

### d) Review dashboard (for the charity)
- Every suggestion (volunteer or AI) arrives with its photo and reasoning.
- An admin approves or corrects it in one click. Only **reviewed** batches are exported as OSM/Wheelmap tags.
- A coverage dashboard shows the before and after per district and place type. This is our impact metric.

### Core principle
**The AI never publishes a rating on its own.** A wrong 🔴 hides a place. A wrong 🟢 sends someone in a wheelchair to a door they cannot get through. Humans confirm every rating, and green always needs a human.

## 3. Why this fits the IMC challenge

IMC's deck (slides in the IMC Discord channel) asks for tech with positive social impact. Scoring is **Technical solution, Impact (reach + depth), Presentation**, 1 to 10 each. The prize is a Nintendo Switch 2 per winning team member plus a €1,000 donation to an eligible charity.

- **The charity is the operator.** All three IMC example projects are tools that an organisation uses in its own work (picture-book generator, lost-pet matching for shelters, first-responder paperwork automation with St John's Hospital). Ours is the same kind of tool, for Sozialhelden's mapping work.
- **Eligible themes:** IMC lists youth, education, inclusion and opportunity. We hit inclusion directly, and youth and education through kindergartens and schools.
- **Reach:** works anywhere OSM exists (Wheelmap is global). **Depth:** one step decides whether a person can enter at all.
- **Measurable impact:** coverage % per district and place type, plus model accuracy on places that are already rated (see section 6).

**Eligibility check still open:** IMC requires a registered non-profit with public-benefit status that is apolitical. Sozialhelden e.V. is a registered association (Amtsgericht Charlottenburg, VR 28655) and is widely described as a non-profit, but we have **not** seen its tax-exemption notice (Freistellungsbescheid). It is also listed in the Bundestag lobby register as a private organisation with public-interest purposes (with €0 reported lobbying spend for 2022). We are asking IMC whether that is fine. **We have not contacted Sozialhelden.** Do not claim a partnership in the pitch.

## 4. What the data says

All numbers are from `data/` and reproducible with the scripts in `analysis/`.

### OSM coverage (`analysis/coverage_analysis.py`)

| | |
|---|---|
| Places checked | 18,320 (selected amenities + all shops, Munich city) |
| Rated | 10,618 (58%): 4,934 yes, 3,447 no, 2,225 limited |
| Unrated | 7,702 |

Coverage by distance from Marienplatz: 0 to 3 km **66%**, 3 to 6 km **54%**, 6 to 9 km **50%**, more than 9 km **37%**.

About 35% of places have no postcode tag, so postcode numbers are a sample. The grid map uses every point.

### Mapillary imagery near unrated places (`analysis/mapillary_coverage.py`)

For each of the 7,702 unrated places: is there a Mapillary photo within 25 m, at most 6 years old, and is the camera pointing at the place (±60°, or a 360° panorama)?

| | places | any photo within 25 m | photo "facing" the place |
|---|---|---|---|
| all | 7,702 | 67% | 59% |
| shop | 3,608 | 72% | 66% |
| kindergarten | 858 | 43% | 33% |
| doctors | 636 | 77% | 65% |
| school | 360 | 21% | 15% |
| dentist | 219 | 80% | 68% |

Median distance of the best facing photo: 12 m. About 1,900 of those photos were taken in 2025 or 2026. Facing coverage is 78% within 3 km of the centre but only 39 to 42% further out.

**⚠️ These Mapillary numbers are a ceiling, not real coverage.** See the next section.

## 5. What we tried and what did not work

**Google Street View / Google Places / Apple Look Around: ruled out (licensing).**
- Google's Map Tiles policy forbids image analysis, machine interpretation and object detection on its imagery, and the platform terms forbid using Google Maps content to train, test or validate ML models.
- OSM forbids copying from Google, Apple or any other commercial map. Data derived from them would be deleted from OSM and therefore from Wheelmap.
- Google's Places API has a `wheelchairAccessibleEntrance` field, but we cannot copy it into OSM for the same reason.
- Apple only offers Look Around as an in-app display (`LookAroundPreview`). There is no official image access, and scraping it uses internal endpoints.

**Mapillary: legal but noisy.** Mapillary imagery is CC-BY-SA and explicitly allowed for OSM mapping. But a manual check of a 30-place sample (`data/eval/entrance_check_sample.csv`) showed:
- Most images are **forward-facing bike or dashboard cameras**, not true street view. A camera looking down the street "faces" almost every shop in front of it, so our ±60° test is far too generous.
- Entrances are often **blocked** (parked cars, fences, construction) or **too far away**: a 7 cm step 15 to 20 m away is a few pixels.
- The OSM point is often not the door (e.g. *Kinderhaus Klangwelt*: right building visible, but the specific door and its threshold are not).
- Kindergartens and schools often have their entrance in a courtyard that no street photo can show.

**Conclusion:** the remote pre-scan cannot be the core product. The volunteer app is the core. The pre-scan is a filter that saves volunteers trips where it can.

## 6. How this could fail, and how we avoid it

| Failure mode | Why it matters | Mitigation |
|---|---|---|
| Street photos cannot show a 7 cm step | The 🟢 vs 🟡 distinction is the hardest to see | AI only suggests 🔴/🟡 when steps are clearly visible; 🟢 always needs a human |
| Obstructed view, wrong door, courtyard entrances | Wrong or unrateable photo | Strict image filter (below); use OSM `entrance=*` and the building edge facing the street, not the POI centroid; "no usable view" becomes a volunteer mission |
| Inside criteria (rooms, toilet) are invisible from outside | AI can only judge the entrance | Remote triage is entrance-only; volunteers answer the inside questions on site |
| AI false 🟢 | Sends a wheelchair user to an impassable door | Never auto-publish; every rating goes through the review dashboard |
| Mass AI edits to OSM | OSM's Automated Edits code of conduct covers any edit not individually reviewed; undiscussed mechanical edits get reverted | Human review of every object; export only reviewed batches; discuss with Sozialhelden and the local OSM community before any real upload. **In the hackathon we only export to a file, never to the live map.** |
| Photos exist where ratings already exist | Pre-scan helps least where the need is greatest | Mission planner prioritises outer districts and kindergartens, schools and doctors, which rely on volunteers anyway |

**Stricter image filter (to implement):**
- distance of 12 m or less
- place within ±30° of the camera heading
- panoramas preferred
- Mapillary `quality_score` threshold
- best frame chosen from the whole sequence, not just the nearest image
- the model's first question is "is an entrance clearly visible?", and it abstains otherwise

**Honest evaluation (our technical-score evidence):** we already have **10,618 places with a known rating**. Run the filtered pipeline on their Mapillary images and report:
- precision of the "steps visible → 🔴/🟡" suggestion
- abstention rate
- confusion between 🟢 and 🟡

Abstaining is a feature, not a bug.

## 7. Proposed architecture and work split

```
OSM (Overpass) ──► place list + existing ratings
                        │
Mapillary tiles ──► image filter ──► vision model (triage) ──┐
                        │                                    │
                  mission planner ──► volunteer capture app ─┤ (photo check + 3 questions)
                                                             ▼
                                              review dashboard (charity admin)
                                                             │
                                          export: reviewed OSM/Wheelmap tags (file only)
                                          + coverage before/after dashboard
```

Proposed four lanes (one per team member; to be agreed):
1. **Vision and evaluation:** image filter, entrance and step classifier, photo-quality check, evaluation on the 10,618 rated places.
2. **Data and mission planner:** Overpass pipeline, prioritisation score, mission grouping, coverage stats.
3. **Volunteer app:** mobile web (map → mission → capture → 3 questions), add-a-missing-place flow.
4. **Review dashboard, export and pitch:** admin queue, OSM-tag export, before/after dashboard, demo script and slides.

The tech stack is not decided yet. Pick something all four of us can work in quickly.

## Where we stand

| | Status |
|---|---|
| Idea | ✅ chosen (this README) |
| OSM coverage analysis | ✅ done, `data/osm/`, `figures/` |
| Mapillary coverage check | ✅ done, but numbers are optimistic (section 5) |
| Manual sample check (30 places) | 🟡 started; showed the image-quality problems |
| **IMC: is building on top of Wheelmap in scope?** | ⏳ **asking at the booth / on Discord** |
| **IMC: is Sozialhelden e.V. an eligible charity?** | ⏳ asking IMC; we verify non-profit status ourselves |
| Devpost registration | ⏳ **due Sat 10:00** |
| Photo pipeline | ✅ `pipeline/`: entrance targeting, heading filter, 2,048 px photos, 360° crops aimed at the door, several photo sources. Guide to the datasets: `data/IMAGES.md` |
| Vision check | ✅ `vision/`: local model (Ollama) or Claude through the API, same questions and fixed rules; the AI never publishes a rating |
| Evaluation on rated places | ✅ `vision/compare_runs.py`; results in `data/eval/eval_report_sources_models.md` |
| Review UI | ✅ `ui/`: map, detail panel, keyboard review mode, stats, filters, export |
| Extra views | ✅ improvement measures under a budget, places that need a photo, door-photo check with live upload, OpenStreetMap layer. 🟡 playground checklist is a preview with sample data |
| Tile-queue scanner | 🟡 built (`pipeline/SCANNER.md`), not part of the demo |
| Contact Sozialhelden | ☐ not done; do not imply a partnership |

**If IMC says no** to building on an existing platform, the research here still helps: the backup plan is a stand-alone volunteer mapping tool that exports open data. Discuss as a team.

## 9. Repo layout and how to reproduce everything

```
README.md                         ← you are here
analysis/
  coverage_analysis.py            ← OSM coverage stats + figure
  mapillary_coverage.py           ← Mapillary imagery near unrated places
pipeline/                         ← POI → Mapillary → VLM dataset (see pipeline/README.md)
  fetch_and_filter_pois.py        ← builds data/vlm_ready/ (unrated) or data/vlm_eval/ (--rated)
  evaluate_predictions.py         ← scores VLM answers against existing OSM ratings
data/
  overpass/rated.overpassql       ← Overpass query: places WITH wheelchair tag
  overpass/unrated.overpassql     ← Overpass query: places WITHOUT wheelchair tag
  osm/rated.geojson               ← export, 10,618 places (28 Nov 2026)
  osm/unrated.geojson             ← export, 7,702 places (28 Nov 2026)
  mapillary/mapillary_matches.csv ← one row per unrated place: best image, distance, facing, link
  mapillary/mapillary_summary.txt ← coverage by place type
  eval/entrance_check_sample.csv  ← 30-place manual check (fill in!)
figures/
  munich_wheelchair_coverage.png
```

### Refresh the OSM data
1. Open https://overpass-turbo.eu.
2. Paste `data/overpass/unrated.overpassql`, click **Run** ("continue anyway" on the size warning), then **Export → GeoJSON**, and save as `data/osm/unrated.geojson`.
3. Repeat with `rated.overpassql` → `data/osm/rated.geojson`.

### Coverage stats and map
```bash
pip3 install matplotlib
python3 analysis/coverage_analysis.py
```

### Mapillary check
1. Create a Mapillary account → **Settings → Developers → Register application**. Turn on **READ only**; the redirect URL can be `http://localhost`.
2. Copy the **Access Token** (starts with `MLY|`). **Never commit it** (`.env` and `*.token` are gitignored).
3. Run:
```bash
pip3 install requests mapbox-vector-tile
export MAPILLARY_TOKEN='MLY|...'
python3 analysis/mapillary_coverage.py data/osm/unrated.geojson
```
Outputs go to `data/mapillary/`. Tiles are cached in `analysis/mly_tile_cache/` (gitignored).

### Manual sample check
Open `data/eval/entrance_check_sample.csv`. For each row, open the Mapillary link (use ◀ ▶ to step through the sequence) and the OSM link, then fill in:
- `entrance_visible`: `y`, `partial` (right building, door unclear) or `n`
- `step_free`: `yes`, `limited`, `no` or `unclear`

Do not round up. These rows become the first entries of our evaluation set.

### Run the UI

The review UI lives in `ui/` (Vite, React, TypeScript, Leaflet). It needs Node 20 or newer and no API keys.

```bash
cd ui
npm install
npm run dev        # opens on http://localhost:5173 with mock data (30 places in Maxvorstadt)
npm run smoke      # builds the app and checks that the mock loads
```

What it does: a map with one pin per place, a detail panel with the photo and the AI's answer, a review mode (keyboard: `C` confirm, `1` `2` `3` rate, `X` entrance not visible, `N` skip, `P` back, `U` undo, `Esc` exit), a stats bar and filters. An outlined pin is an AI suggestion, a filled pin is human-verified.

Reviews are stored in the browser only (localStorage). "Export reviews as JSON" downloads them. The UI never writes to OpenStreetMap or Wheelmap.

**Use real pipeline output instead of the mock:**

```bash
# from the repo root: join the manifest and the VLM answers, copy the images
python3 ui/scripts/build_results.py data/vlm_ready predictions.jsonl --out ui/public/data --area "Garching"
echo "VITE_RESULTS_URL=data/results.json" > ui/.env.local
cd ui && npm run dev
```

The file format, and what the VLM step has to write, is in [docs/data-contract.md](docs/data-contract.md). `ui/public/data/` is gitignored.

The basemap is an [OpenFreeMap](https://openfreemap.org) vector style (OpenStreetMap data, no API key). Without WebGL or network access to it, the map falls back to standard OSM image tiles. `VITE_MAP_STYLE` and `VITE_TILE_URL` change it; see `ui/.env.example`.

**Extensions** (branch `feature/extensions`). Three extra views sit beside the core review tool and are switched in `ui/src/config/features.ts`; with all three off (or `VITE_EXTENSIONS=off`) the app is the plain review tool. Each lives in its own folder under `ui/src/features/` and is registered with one line in `ui/src/features/registry.ts`.

| View | What it shows | What is real |
|---|---|---|
| Measures | Places with steps, ranked by benefit per euro under a budget slider | Ranking logic is tested. **All cost ranges and category weights are placeholders** (`ui/src/features/measures/config.ts`). |
| Playgrounds | The same review flow on a second checklist type | **Sample data and placeholder checklist fields**, labelled "Preview, sample data". |
| Needs a photo | The five nearest places that need a new entrance photo or tags | Derived from the loaded data. Places that already have a wheelchair tag in OpenStreetMap or a human rating are never asked for a photo. "Add photo" is a mock; nothing is uploaded and the location never leaves the browser. |
| Door photos | The same model on 12 entrance photos taken in front of the door (`data/eval/control/`) | **Real AI answers** on Wikimedia Commons photos. Shows what the AI can do once the photo is good. |

**"Unclear" means "needs a photo at the door".** When the AI cannot judge a street photo, the UI says so and counts the place under "Need a photo at the door" instead of presenting it as a rating. In review mode, places with an AI rating come first (least certain first); places the AI could not judge come after them.

**Extra datasets and fresh OSM tags** (from the repo root):

```bash
# door photos next to results.json (the mock folder already ships a copy)
python3 ui/scripts/build_results.py data/eval/control data/predictions/control_v2.jsonl --out ui/public/data --name control
# ask Overpass (read-only) which places got a wheelchair tag since the pipeline ran
python3 ui/scripts/build_results.py data/vlm_ready data/predictions/vlm_ready_v2.jsonl --out ui/public/data --check-osm
```

**Measure every model or photo change** on the 87 rated places before trusting it:

```bash
python3 vision/compare_runs.py data/vlm_eval/vlm_input_manifest.json data/predictions/vlm_eval_v2.jsonl <new_predictions.jsonl>
```

False greens (AI says accessible, OSM says no) must stay at 0. More answers only count if they are also right.

**Check a door photo live.** The "Door photos" view and the "Add photo" button under "Needs a photo" can send one photo to the AI and show its draft a few seconds later. This needs a small service on the same computer, which holds the API key so the browser never sees it:

```bash
pip install anthropic pillow numpy requests
echo "ANTHROPIC_API_KEY=..." > .env          # in the repo root; .env is gitignored
set -a; source .env; set +a
python vision/judge_server.py                # http://127.0.0.1:8787
```

With a key the photo goes to Claude (about 3 to 5 s per photo); without one the service uses the local Ollama model and nothing leaves the computer. If the service is not running, the UI shows the photo instructions only. Nothing is stored: the answer is a draft on screen.

**Uploads: an organisation adds its own photos as new places.** The "Uploads" view takes several photos at once. Each photo becomes a place on its own map and in its own review list; the places from the pipeline are not touched.

- The position comes from the photo if the camera stored one (phones usually do). Otherwise click "Pick on map" and then the spot on the map, or use "Use my location".
- Name, kind of place and a rating you already know are optional. With "Let the AI draft a rating for each photo now" the service asks the model right away (a few seconds per photo with an API key, up to a minute with the local model); places uploaded without a draft can get one later with one button.
- **Table import:** choose the photos first, then a CSV file with one row per photo. Columns: `filename`, `lat`, `lon`, `name`, `category`, `rating` (`yes`, `limited` or `no`); only `filename` is required. German exports work too (semicolons, decimal commas, headers such as `Datei`, `Breite`, `Länge`, `Bewertung`). Rows and photos that find no partner are listed, nothing is guessed.
- The same service stores the uploads, in `data/uploads/` (gitignored; set `UPLOAD_DIR` to move it). They are served as `GET /uploads.json` in the results format, see `docs/data-contract.md`. Without the service the view explains how to start it.

**Bridge to OpenStreetMap (sandbox).** "Send to OpenStreetMap" in the top bar hands the ratings a human confirmed or corrected to OpenStreetMap's **sandbox**, a separate test server (`master.apis.dev.openstreetmap.org`). The real OpenStreetMap cannot be reached from the UI.

- The dialog first shows what would be sent, place by place, and what is left out and why. Nothing leaves before "Send".
- Each place gets one tag, `wheelchair=yes|limited|no`, in one changeset. AI drafts and "entrance not visible" are never sent, and a different rating already in the sandbox is not replaced.
- The sandbox has its own small database, so our Munich places do not exist there: they are created as test copies (name and kind read from the live OSM, read-only).
- It runs through the same local service (`vision/judge_server.py`), which uses `pipeline/osm_bridge.py` and Kacper's `pipeline/export_osm.py`. Previewing needs no account. Sending needs a sandbox account and a token, once:

```bash
# 1. create an account on https://master.apis.dev.openstreetmap.org (separate from the real OSM)
# 2. register an application at https://master.apis.dev.openstreetmap.org/oauth2/applications/new
#    redirect URI: urn:ietf:wg:oauth:2.0:oob   permission: "Modify the map"   untick "Confidential application"
python pipeline/osm_bridge.py authorise <client id>   # prints a link: open it, allow, copy the code
python pipeline/osm_bridge.py token <code>            # stores OSM_ACCESS_TOKEN in .env (gitignored)
python pipeline/osm_bridge.py check                   # "Connected to the sandbox: the token may edit the map."
```

**Demo sign-in.** The app opens with a sign-in screen. It is a demo: any email and password are accepted, nothing is sent anywhere, the password is not kept, and the email is remembered only for the browser tab (it is shown as the credit on uploaded photos). `VITE_LOGIN=off` in `ui/.env.local` skips the screen; so does `VITE_EXTENSIONS=off`.

**A frontier model instead of the local one.** `vision/triage.py` can send the same question and the same picture to Claude through the Anthropic API. On the 87 rated places this was clearly better than the small local model (see `data/eval/eval_report_sources_models.md`):

```bash
pip install anthropic
export ANTHROPIC_API_KEY=...            # never commit it
python vision/triage.py data/vlm_ready/vlm_input_manifest.json --out data/vision/ready_claude.json \
    --backend anthropic --all-images --max-side 2048        # default model: claude-opus-5-5
```

The photos leave the machine and every call costs money: measured about 1.3 US cents per photo on Claude Opus 5.5. `--backend openai` (needs `pip install openai` and `OPENAI_API_KEY`) and `--backend gemini` work the same way; on our rated places gpt-6.2-sol was as good as Opus at about a third of the cost. `--budget-usd` stops a Claude or OpenAI run before it passes a given amount. The run is resumable like the local one.

`npm test` runs the unit tests (vitest).

All data access goes through `ui/src/data/source.ts`. `VITE_DATA_SOURCE=rest` switches to a REST stub (`GET /pois`, `POST /pois/:id/review`) for a later backend; see `ui/.env.example`.

## 10. Rules we must not break (licences)

- **OSM data** is © OpenStreetMap contributors, **ODbL**. Attribute it everywhere we show it.
- **Mapillary imagery** is **CC-BY-SA**. Attribute it and link to the image.
- **Never** use Google Maps, Street View, Google Places, Apple Maps or Look Around data or imagery to derive ratings, train or test models, or fill gaps. It breaks their terms and OSM's rules.
- **No automated writes to OSM or Wheelmap.** Export to file only. Any real upload needs human review per object plus discussion with Sozialhelden and the OSM community.
- No personal data about volunteers in the repo; photos of people or licence plates must be blurred before any upload.

## 11. Background: how we got to this idea

We first reviewed all sponsor challenges, then chose IMC's Charity Challenge. Ideas we considered on the way:
- **Opportunity navigator for first-generation students** (BAföG + scholarships): strong evidence, but a consumer app with the charity only as a distribution channel, which is a weaker fit for IMC's "charity operates the tool" pattern.
- **Step-free access mapper** → evolved into this project once we found Wheelmap (charity operator, open data) and Project Sidewalk.
- **Project Sidewalk** (University of Washington / UIC): a great method and open CC0 sidewalk data, but a university research project (not an eligible charity), and we found no Munich deployment. Useful as inspiration for a later sidewalk or route layer.

## 12. Sources

- Wheelmap / Sozialhelden: https://wheelmap.org · https://sozialhelden.de · https://github.com/sozialhelden
- OSM wheelchair tagging: https://wiki.openstreetmap.org/wiki/Key:wheelchair
- OSM: don't copy from other maps: https://wiki.openstreetmap.org/wiki/Don't_copy_from_other_maps
- OSM Automated Edits code of conduct: https://wiki.openstreetmap.org/wiki/Automated_Edits_code_of_conduct
- OSM street-level imagery licences: https://wiki.openstreetmap.org/wiki/Street-level_imagery
- Google Map Tiles API policies: https://developers.google.com/maps/documentation/tile/policies
- Mapillary API docs: https://www.mapillary.com/developer/api-documentation
- Booking.com mapathon in Amsterdam (EIB story): https://www.eib.org/en/stories/wheelchair-map-app
- Project Sidewalk: https://sidewalk-cdmx.cs.washington.edu/about
- Overpass Turbo: https://overpass-turbo.eu
