# RampUp pitch numbers (final, Sat 28 Nov, 20:40)

Everything here was measured today on our own data, with the best model we had (Claude Opus 5.5).
Numbers marked **estimate** are extrapolated from our sample and must be called that on a slide.
Method and all runs: `data/eval/eval_report_sources_models.md`.

## 1. One-line versions for slides

- **42% of Munich's shops, cafés, doctors and offices have no wheelchair rating on Wheelmap** (7,702 of 18,320).
- **From street photos alone, our AI drafts a rating for about 1 in 6 unrated places** (336 of 2,120 in our large Munich scan), and a human confirms each one with a single key.
- **4,048 street photos judged in 51 minutes**, for 1,358 places.
- **For the other 5 in 6, the app says exactly which door needs a photo**, instead of guessing.
- **With a photo taken at the door, the AI answers in a few seconds** and caught every entrance with steps in our test.
- **It never called a place with steps "accessible" on the 100 fresh test places**; across all 187 test places that happened once.
- **People guessing from the same street photos were right 36% of the time.** The AI agrees with OpenStreetMap about 70% of the time, and stays silent when it cannot see the door.

## 2. The problem

| | Number | Source |
|---|---|---|
| Places in Munich (amenities and shops) in OpenStreetMap | 18,320 | OSM export, 28 Nov 2026 |
| ... with a wheelchair rating | 10,618 (58%) | same |
| ... **without any rating** | **7,702 (42%)** | same |

## 3. What our pipeline does with unrated places

Random sample of 300 unrated Munich places.

| Step | Places | Share |
|---|---|---|
| Unrated places in the sample | 300 | 100% |
| At least one usable street photo found (Google Street View, Mapillary, 360° crops, Panoramax) | 214 | 71% |
| **AI drafted a rating** (Claude Opus 5.5, 699 photos) | **49** | **16%** of all, 23% of those with a photo |
| **Needs a photo taken at the door** | **247** | **82%** |

- The 49 drafts: 29 "no step seen", 8 "one step", 12 "not accessible".
- The 247: 86 places have no photo at all; for 161 the AI says the photo does not show the doorstep (parked cars, too far, wrong building).
- Every draft waits for a human. The AI never publishes a rating.

### The same on a much larger scan (28 Nov, evening)

The background scanner collected photos for every unrated place in 135 map tiles of Munich (`data/munich_scan/`). Claude Opus 5.5 judged all of them.

| Step | Places | Share |
|---|---|---|
| Unrated places in the scanned tiles | 2,120 | 100% |
| At least one street photo found | 1,358 | 64% |
| **AI drafted a rating** (4,048 photos) | **336** | **16%** of all, 25% of those with a photo |
| **Needs a photo taken at the door** | **1,784** | **84%** |

- The 336 drafts: 181 "no step seen", 91 "one step", 64 "two or more steps". Most often doctors (34), kindergartens (31) and restaurants (22).
- The 1,784: 762 places have no photo at all; for 1,022 the photos do not show the doorstep.
- **Both runs give the same 16%**, on 300 and on 2,120 places. That is the number to put on a slide.
- How often one photo is enough: Google Street View 13% (289 of 2,150), crops from 360° panoramas 13% (101 of 744), dashcam photos 6% (73 of 1,154).
- The 4,048 photos took 51 minutes with 16 sessions in parallel. The tiles were scanned in order of priority (most unrated kindergartens, schools and doctors first), so this is not a random sample of Munich.
- These photos were judged in Claude sessions instead of through the API: the same model and the same questions. On 21 photos we compared both ways and got the same answer 18 times.

**Estimate for all of Munich:** 16% of 7,702 unrated places is roughly **1,200 places** that could get a human-confirmed rating without anyone leaving their desk. We measured 16% twice (300 and 2,120 places); still read it as "about a thousand", not as a precise figure.

## 4. Can the drafts be trusted? (places that already have a rating in OSM)

Best model, Claude Opus 5.5:

| Test set | Drafted | Agrees with OSM | Called accessible where OSM says "no" |
|---|---|---|---|
| 87 rated places, Google and open photos together | 35 (40%) | 23 (66%) | 1 |
| 100 further rated places, one Google photo each | 19 (19%) | 14 (74%) | 0 |
| **Both sets, 187 places** | **54 (29%)** | **37 (69%)** | **1** |

- When the AI reports steps, OSM agrees in 3 of 4 cases (15 of 20 on the first set).
- Agreement with OSM is a **lower bound**. OSM rates the whole place; a photo shows one door. Example: Eataly is rated "yes" in OSM, and the photo clearly shows three steps with a handrail at the main entrance.
- The comparison that matters: **a person guessing from the old street photos was right in 30 of 84 cases (36%) and called 19 places with steps accessible.** Our AI declines instead.

## 5. With a photo taken at the door

12 entrance photos from Wikimedia Commons, taken in front of the door:

| | Judged | Right | Invented a step at a level door | Missed steps |
|---|---|---|---|---|
| Local model on a laptop (qwen3.8 27b) | 10 of 12 | 9 | 0 | 0 |
| Smaller local model (qwen3-vl 8b) | 12 of 12 | 9 | 2 | 0 |

- Every entrance with steps was caught. The weak spot is step height: one 15 to 20 cm step was read as low.
- Claude Opus 5.5 judged the door photos we uploaded by hand correctly in 2 to 5 seconds each; we did not run it on all 12.
- This is a small test (12 photos). Say "in our first test", not "always".

## 6. Which model

Same photos, same questions, same rules for every model. 87 rated places, Google photos:

| Model | Drafted | Agrees with OSM | Called accessible where OSM says "no" |
|---|---|---|---|
| **Claude Opus 5.5** | 27 | 16 (59%) | 1 |
| **OpenAI gpt-6.2-sol** | 27 | 16 (59%) | 0 |
| Claude Haiku 5.5 | 18 | 11 (61%) | 3 |
| Local qwen3-vl 8b | 32 | 11 (34%) | 0 |
| Local qwen3.8 27b | 23 | 4 (17%) | 2 |

- **Opus 5.5 and gpt-6.2-sol are equally good** within what our tests can show (also on the 100 further places: 14 against 12 agreements, both without a dangerous error).
- **Small local models are no better than guessing on street photos**, but good on door photos. So: a frontier model for the street-photo screening, a local model is enough once a volunteer has taken the door photo.
- We did **not** test OpenAI's top tier ("astra"); the key we had only allowed gpt-6.2-sol. Do not claim a comparison with it.

## 7. Speed and cost

| | Per photo | Measured on |
|---|---|---|
| Claude Opus 5.5 through the API | about 3 s, 1.3 US cents | 1,115 photos, about 15 US dollars in total |
| OpenAI gpt-6.2-sol through the API | 2 to 11 s, 0.45 US cents | 493 photos, 2.22 US dollars in total |
| Local model on a MacBook | 8 to 30 s, free | several hundred photos |

**Estimate for all of Munich:** screening every unrated place that has street photos (about 5,500 places, about 3.4 photos each, so about 19,000 photos) would cost roughly **250 US dollars with Opus or 85 with gpt-6.2-sol**. Extrapolated from our sample.

## 8. Say these before the jury asks

- The AI drafts, a human decides. Nothing is written to OpenStreetMap or Wheelmap by the tool.
- Street photos are the limit, not the model: most do not show the doorstep. That is why the door photo is part of the product.
- Our test sets are small (87, 100 and 12). One or two places move a percentage by several points.
- We have not timed a real review session. The counter in review mode shows the pace live.
- The cost ranges in the "Measures" view are placeholders; the playground checklist is a preview with sample data.

## 9. For the demo

- Walk-through with what to say: [`docs/demo-script.md`](demo-script.md)
- The large scan in the UI (2,120 places): `python3 ui/scripts/build_results.py data/munich_scan data/predictions/munich_scan_claude_opus_5_5_session.jsonl --out ui/public/data --area "Munich scan"`
- Recorded fallback, 40 seconds with captions: [`docs/demo/demo-walkthrough.mp4`](demo/demo-walkthrough.mp4)
