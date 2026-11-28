# Which AI model is best for the door check? (28 Nov)

**Short answer:** keep **qwen3-vl 8B** for street photos. It's the only model with **0 false greens** on every test, and with Kacper's new Google photos it now flags steps at **26 of 129** places (it was 4). **gemma4 12B** is the best at judging steps on **good photos taken in front of the door** (10 of 12), but on street photos it **"sees" level doors that aren't there** (25 false greens), so it must never judge street photos alone.

A **false green** = the AI says "no step 🟢" and OSM says 🔴. It's the dangerous mistake, because it sends a wheelchair user to a step. Every 🟢 still goes to a human, but fewer false greens means less risk and less work.

## The models

| Model | Who ran it | Runs on | Speed |
|---|---|---|---|
| **qwen3-vl 8B** | Nilou | laptop (Ollama), free, photos stay local | ~12 s / photo |
| **gemma4 12B** (Google's open model) | Nilou | laptop (Ollama), free, photos stay local | ~13 s / photo |
| qwen3.8 27B | Max | bigger machine (Ollama) | – |
| Claude Haiku 5.5 / Claude Opus 5.5 | Max | cloud API (paid, photos leave the laptop) | – |

All models get the same questions and the same safety rules (`vision/triage.py`).

## Results

**Fair test:** each table only counts places where every model in it judged **the same photo**.

### A. 12 photos taken in front of the door (`data/eval/control/`)

| Model | Answered | Right | Steps flagged that really have steps | **False greens** |
|---|---|---|---|---|
| qwen3-vl 8B | 12 of 12 | 9 of 12 | 7 of 9 | **0** |
| **gemma4 12B** | 12 of 12 | **10 of 12** | 6 of 7 | **0** |
| qwen3.8 27B (Max) | 10 of 12 | 9 of 10 | 7 of 7 | **0** |
| gemma4 + qwen3-vl must agree | 7 of 12 | 7 of 7 | 5 of 5 | **0** |

On good photos all models are safe. gemma4 is best at **step height**, the old weak spot: it called the 15 cm step "a significant stone step" (🔴), where qwen3-vl said "low step" (🟡).

### B. 129 rated Munich places, street photos (`data/vlm_eval/`, Google photo first for 109)

| Model | Answered | Right (vs OSM) | Steps flagged that really have steps | **False greens** |
|---|---|---|---|---|
| **qwen3-vl 8B** | 27 of 129 | 12 of 27 | **18 of 26** | **0** of 1 🟢 |
| gemma4 12B | 73 of 129 | 24 of 73 | 12 of 14 | **25** of 59 🟢 🚨 |
| gemma4 + qwen3-vl must agree | 3 of 129 | 2 of 3 | 2 of 2 | 0 |

**Same photo, opposite answers.** These are the places where OSM says 🔴:

| Place | gemma4 says | qwen3-vl says |
|---|---|---|
| Ksara (restaurant) | "The door is set directly into the sidewalk with no visible steps" | "Double doors with visible steps leading up to them" ✅ |
| Mephisto (shoes) | "The door appears to be level with the pavement" | "Green double doors; visible steps leading up to entrance" ✅ |
| Janich (jewellery) | "The ground appears level from the pavement into the doorway" | "Dark entrance with visible steps leading up" ✅ |
| Süßling | "The ground appears level from the pavement to the door threshold" | "Doorway visible with steps leading up. Two or more steps" ✅ |

In most of gemma4's other false greens the door is far away, behind a car, or its threshold isn't visible. qwen3-vl then answers "can't see the door", which is correct.

### C. All six runs on the same Google photos (37 places that every run judged with the same picture)

| Model | Answered | Right | Steps flagged that really have steps | **False greens** |
|---|---|---|---|---|
| qwen3-vl 8B (Nilou) | 8 of 37 | 3 of 8 | 6 of 8 | **0** |
| qwen3-vl 8B (Max's run) | 11 of 37 | 2 of 11 | 9 of 11 | **0** |
| Claude Opus 5.5 (Max) | 9 of 37 | 4 of 9 | 3 of 4 | **1** |
| Claude Haiku 5.5 (Max) | 8 of 37 | 4 of 8 | 2 of 3 | **2** |
| gemma4 12B | 22 of 37 | 5 of 22 | 4 of 5 | **7** |

**The paid cloud models are not safer here:** Claude Opus made 1 false green and Haiku 2, while the free local qwen3-vl made 0. On open photos (Mapillary, 87 places) Claude Opus answered 20 and made 2 false greens.

### What changed since this morning

| | Old photos (1024 px Mapillary) | New photos (Google first) |
|---|---|---|
| qwen3-vl answered | 4 of 87 | **27 of 129** |
| qwen3-vl false greens | 0 | **0** |

**Better photos made the AI ~6× more useful, without making it less safe.**

## Recommendation

| Job | Model | Why |
|---|---|---|
| **Pre-scan of street photos** (map pins) | **qwen3-vl 8B** | 0 false greens everywhere; says "can't see" when it can't |
| **Volunteer photo check** (photo taken at the door) | **gemma4 12B** (or qwen3.8 27B) | best at step height on good photos |
| "Both must agree" | not worth it | too strict: only 3 of 129 answered |

Every 🟢 needs a human, whatever the model. "Right vs OSM" is low for every model, partly because OSM ratings also cover the inside (toilets, rooms), which no photo shows. So the step-flag column and the false greens are the numbers to trust.

## Files

| File | What |
|---|---|
| `data/predictions/vlm_eval_qwen3vl8b.jsonl` | qwen3-vl on the 129 rated places (new photos) |
| `data/predictions/vlm_eval_gemma4_12b.jsonl` | gemma4 on the same 129 places |
| `data/predictions/control_gemma4_12b.jsonl` | gemma4 on the 12 door photos |
| `vision/compare_models.py` | the fair comparison: same places, same photo, plus an "agree" option |

Reproduce, e.g. table B:

```bash
python3 vision/compare_models.py data/vlm_eval/vlm_input_manifest.json \
  gemma4=data/predictions/vlm_eval_gemma4_12b.jsonl qwen3-vl=data/predictions/vlm_eval_qwen3vl8b.jsonl --agree gemma4+qwen3-vl
```

Runs: `vision/triage.py --first-only --model gemma4:12b` or `--model qwen3-vl:8b-instruct`, on `data/vlm_eval/` as of main `941ad26`. One small prompt detail was added for both local runs: for pictures already aimed at the door (Google views, 360° crops), the AI is told the place is "near the centre of the photo", and each answer records the photo's `provider`. That 3-line change stays local for now so it doesn't overlap with Max's edits to `vision/triage.py`. Max's runs are his own files in `data/predictions/` on main.

**Google photos:** results based on `provider: "google"` pictures are an internal comparison only. They must never go to OpenStreetMap or Wheelmap (see `data/IMAGES.md`).
