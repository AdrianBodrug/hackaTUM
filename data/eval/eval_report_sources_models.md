# Which photos and which model? (28 Nov, afternoon)

Same 87 rated Munich places throughout (26 yes / 31 limited / 30 no in OSM): the Google comparison
set as it was at 16:00 (commit `fa78801`, 154 Google views). Its manifest is kept as
`data/eval/compare87_manifest.json`; the folder `data/vlm_eval_google/` has since been rebuilt with
109 places. Same questions and the same fixed rules as `vision/triage.py`. Scored with
`python3 vision/compare_runs.py data/eval/compare87_manifest.json <predictions files>`.

| Photos | Model | Answered | Agrees with OSM | Says "level" at all | False greens |
|---|---|---|---|---|---|
| Google Street View, 640 px, up to 2 views | qwen3-vl 8b (local) | 32 | 11 (34%) | never | 0 |
| Google Street View | Claude Haiku 5.5 | 18 | 11 (61%) | yes | 3 |
| Google Street View | Claude Opus 5.5 | 24 | 16 (67%) | yes | 1 |
| Open photos (Mapillary 2048 px, 360° crops, Panoramax), up to 3 | Claude Opus 5.5 | 20 | 11 (55%) | yes | 2 |
| Google or open, cautious on conflict | Claude Opus 5.5 | 36 | 23 (64%) | yes | 3 |

False green = the model saw no step where OSM says `no`. In the product this is never shown as
accessible: "no step seen" always needs a human.

## The same comparison through the real API (one call per photo)

The table above came from agent sessions with about 40 photos each. Afterwards the same photos went
through the Anthropic API one by one (`vision/triage.py --backend anthropic`), which is how a real run works:

| Photos | Model | Answered | Agrees with OSM | False greens |
|---|---|---|---|---|
| Google Street View | Claude Opus 5.5, API | 27 | 16 (59%) | 1 |
| Open photos | Claude Opus 5.5, API | 15 | 8 (53%) | 1 |
| Google or open, cautious on conflict | Claude Opus 5.5, API | 35 | 23 (66%) | 1 |
| Google Street View | qwen3.8 27b (local) | 23 | 4 (17%) | 2 |

Session and API agree: on the Google photos both answered 21 of the same places and gave the same
answer for 18. Through the API, Google is clearly ahead of the open photos (27 against 15 places),
and the open photos still add 8 places Google could not answer.

On 22 of the Google photos (14 of them chosen because Opus 5.5 had answered), Claude Opus 4.7 answered
only 3, against 14 for Opus 5.5, and called one place with steps level. Too few photos for a firm
ranking, but no sign that the older model is the better choice.

The local qwen3.8 27b, good on door photos, is the weakest on street photos.

Prediction files: `data/predictions/eval_google_claude_opus_5_5_api.jsonl`, `eval_open_claude_opus_5_5_api.jsonl`,
`eval_google_qwen38_27b.jsonl`, `eval_google_claude_opus_4_7_subset22.jsonl` (manifest: `data/eval/compare22_opus47_manifest.json`).

## Claude Opus 5.5 against OpenAI gpt-6.2-sol (28 Nov, 18:50)

Same photos, same questions, same rules (`vision/triage.py --backend openai`). gpt-6.2-sol is the newest
model the available OpenAI key could use; it costs half of Opus per token ($2 / $10 against $4 / $20 per
million) and is not OpenAI's top tier. It ran with its default settings (no reasoning tokens); Opus ran
with thinking at medium effort.

| Set | Model | Answered | Agrees with OSM | False greens | Cost |
|---|---|---|---|---|---|
| 87 places, Google (154 views) | Claude Opus 5.5 | 27 | 16 | 1 | $1.80 |
| | gpt-6.2-sol | 27 | 16 | 0 | $0.52 |
| 87 places, open photos (239) | Claude Opus 5.5 | 15 | 8 | 1 | $3.91 |
| | gpt-6.2-sol | 21 | 11 | 1 | $1.37 |
| 87 places, Google or open | Claude Opus 5.5 | 35 | 23 (66%) | 1 | |
| | gpt-6.2-sol | 38 | 22 (58%) | 0 | |
| 100 new places, one Google view each (`data/vlm_eval_google2/`) | Claude Opus 5.5 (agent session, not the API) | 19 | 14 (74%) | 0 | none (usage limits) |
| | gpt-6.2-sol | 19 | 12 (63%) | 0 | $0.33 |

- **No measurable difference in quality.** The two models answer about the same number of places and agree
  with OSM about equally often; the gaps are two or three places in either direction.
- **They mostly see the same thing.** Where both answer, they give the same rating in 16 of 19 places
  (first set) and 12 of 13 (new set).
- **gpt-6.2-sol is about 3 times cheaper per photo** and slightly faster on small pictures (2.3 s against
  about 3 s); on the large open photos it was slower (about 11 s).
- **One view per place answers fewer places**: 19 of 100 on the new set, against 27 of 87 with up to two views.
- On the new set Opus ran in agent sessions because the API account had no credit left. On the first set
  session and API had agreed closely (18 of 21 answers the same), so the comparison is fair but not identical in method.

Prediction files: `data/predictions/eval_google_gpt_6_2_sol.jsonl`, `eval_open_gpt_6_2_sol.jsonl`,
`eval_google2_gpt_6_2_sol.jsonl`, `eval_google2_claude_opus_5_5_session.jsonl`.

## What it shows

- **The small local model guesses on street photos.** It only ever reports steps, and it reports them
  as often for places OSM rates `yes` (10 of 26) as for places with steps (22 of 61).
- **A frontier model tells level from steps**, but still abstains on about three places in four. The
  photo is the limit: door blocked by cars (89 of 239 open photos), too far, wrong building.
- **Google is slightly ahead of the open photos, not a different league** (24 vs 20 answers). With 87
  places the gap is within noise.
- **The two sources answer different places.** Only 8 places are answered from both (and the two
  answers agree in all 8). Together they cover 36 of 87 places instead of 24 or 20.
- **Among the open photos, the 360° crops carry the result**: 22 of 108 crops were usable, against 8 of
  131 flat dashcam photos.
- **OSM rates the place, the photo shows one door.** Of the 8 Opus answers on Google that disagree
  with OSM, 4 report steps at a `yes` place (Eataly: three steps with a handrail are clearly visible;
  the place is probably entered elsewhere) and 3 report a level door at a `limited` place. Agreement
  with OSM is a lower bound, not an error rate.

On 12 photos taken in front of the door (`data/eval/control/`): qwen3-vl 8b answered 12, 9 right, and
called two level doors "one step". qwen3.8 27b (local, about 30 s per photo) answered 10, 9 right, and
invented no step.

## Limits of this test

- The Claude runs were done in agent sessions that saw about 40 photos each, not one API call per
  photo. One of four Opus batches on Google also looked at zoomed crops it made itself.
- 87 places. A handful of places moves every percentage by several points.

Prediction files: `data/predictions/eval_google_*.jsonl`, `eval_open_claude_opus_5_5.jsonl`,
`control_qwen38_27b.jsonl`.
