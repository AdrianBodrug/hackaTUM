# AI door check: handoff (Nilou, vision lane)

**In one line:** the AI looks at a photo of a place and says *what it sees at the door* (steps? ramp?). It suggests a rating, a human always decides, and it says "can't see the door" instead of guessing.

```
Kacper's photos ──► AI door check (this branch) ──► Max's map: pin + photo + reasoning ──► charity clicks Confirm / Correct
(data/vlm_ready)    vision/triage.py                ui/scripts/build_results.py
```

**Everything is ready to use:** the AI answers for all places are already in `data/predictions/`, so nobody needs to run the AI.

---

## 1. What the AI is

- **Model:** Qwen3-VL 8B, an open vision-language model (reads images and text).
- **Runs locally** on a laptop through [Ollama](https://ollama.com). It's free, needs no API key, and **no photo leaves the laptop**.
- **Speed:** about 10–15 seconds per photo on a MacBook (M5, 16 GB).
- **Safety design:** the AI only answers *what it sees* (is the door visible? how many steps? how high? is there a ramp?). Fixed rules turn that into a rating. It **can never mark a place green by itself**: "looks level" always needs a human.

| AI says | Means | What happens |
|---|---|---|
| 🔴 `no` | 2+ steps, or a step over 7 cm | charity confirms or corrects |
| 🟡 `limited` | one low step | charity confirms or corrects |
| 🟢 `yes` | no step seen | **a human must confirm**: it's only a suggestion |
| ⚪ `unclear` | door not clearly visible | **becomes a volunteer mission** |

---

## 2. Results (benchmarks)

| Test | Places | AI answered | Right | Steps caught | **Dangerous errors (false 🟢)** |
|---|---|---|---|---|---|
| **Photos taken in front of the door** (12 from Wikimedia Commons) | 12 | **12** | **9 of 12** | **7 of 7** | **0** |
| Street photos (Mapillary), places with a known rating | 87 | 4 | 2 of 4 (3 of 4 really have steps) | – | **0** |
| Street photos, unrated Munich places (for the map) | 125 | 6 | (unknown: no rating yet) | – | – |
| A human (Nilou) labelling the same 87 street photos blind | 87 | 84 | 30 of 84 (**36% ≈ guessing**) | – | **19** |

**What this means:**
1. **Street photos can't show a 7 cm step.** They're mostly bike or dashcam shots along the shop front: the door is tiny, blocked or seen from the side. A human guessing from them made **19 dangerous errors**, while the AI **refused instead of guessing (0 errors)**.
2. **On a photo taken in front of the door, the AI works**: every place with steps was caught.
3. Even "close and straight" street photos (≤12 m, ±30°) were refused 20 of 20, so a stricter photo filter won't fix this. **Photos taken on purpose (the volunteer app) will.**
4. **Weak spot:** judging step *height* (it read one 15 cm step as "low"), plus two level doors read as "one small step". These errors are on the safe side, and a human checks every rating anyway.
5. Answers are **stable**: re-running gives the same answers (tested).

Full tables: [`data/eval/eval_report_v2.md`](../../data/eval/eval_report_v2.md), [`data/eval/eval_report_control.md`](../../data/eval/eval_report_control.md).

---

## 3. Examples

**Photos taken in front of the door: the AI sees the steps**
![AI answers on photos taken in front of the door](proof_examples.jpg)

**Real Munich street photos: the AI answers when it can, refuses when it can't**
![AI answers on Mapillary street photos](street_examples.jpg)

**In Max's map:** a red AI pin with the photo, the AI's suggestion and the review buttons
![AI suggestion in the review UI](ui_example.jpg)

---

## 4. For Max: how to put the AI answers on the map

The output follows **your data contract** (`docs/data-contract.md`, the `ai` block) exactly. It was tested with your `build_results.py` and your latest UI (with maplibre).

**You need three branches together:** `dataset/munich-sample` (Kacper's photos), `feature/ui` (yours) and `feature/vision-triage` (this one). (All three have since been merged into `main`.)

```bash
# from the repo root, with all three branches merged
python3 ui/scripts/build_results.py data/vlm_ready data/predictions/vlm_ready_v2.jsonl --out ui/public/data --area "München"
echo "VITE_RESULTS_URL=data/results.json" > ui/.env.local
cd ui && npm ci && npm run dev
```

Result: **300 places, 125 with an AI answer, 6 AI-rated** (3 🔴, 2 🟡, 1 🟢 suggestion) and 119 "volunteer needed".

**Demo tip:** to show the AI *working*, put the 12 proof photos on the map too. They have no coordinates, so show them as a separate "volunteer photo check" screen, or use the gallery page (section 6).

Notes for the UI:
- `rating: "yes"` means **"looks level, needs a human"**. Please don't show it as a solid green until a human confirms it. (Your outline = AI / filled = human style already does this.)
- `confidence` is `null` for `unclear` answers, on purpose. A confidence on a refusal read as "100% unclear".
- `reasoning` is the AI's own words, for example *"Three concrete steps lead to double doors"*. It's the best thing to show reviewers.
- `name_match: false` = the AI saw a *different* business sign. `null` = no sign readable.
- `image_id` = the photo the AI judged. Show it first.

Other answer files (same format) in `data/predictions/`:

| File | What |
|---|---|
| `vlm_ready_v2.jsonl` | **the map**: 125 unrated places |
| `vlm_eval_v2.jsonl` | 87 places with a known OSM rating (evaluation) |
| `control_v2.jsonl` | 12 proof photos (folder `data/eval/control/`) |

---

## 5. For Kacper (pipeline)

- The AI reads your `vlm_input_manifest.json` as it is, with no changes needed.
- The answer files also contain `prediction`, so `pipeline/evaluate_predictions.py` works on them directly:
  `python3 pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json data/predictions/vlm_eval_v2.jsonl`
- Finding: a stricter distance/angle filter **won't** produce usable door photos (20 of 20 close photos refused), because close photos come from driving right past the shop front.

---

## 6. For the pitch

**Message:** *"Street photos can't show a 7 cm step. A human guessing from them was wrong 19 times, and our AI refused instead of guessing. On a photo taken in front of the door it catches every step. So the app sends a volunteer to take that photo, the AI checks it, and the charity confirms."*

**Numbers to use:**
- **0** dangerous errors (false 🟢), in every test
- **7 of 7** places with steps caught on good photos, **9 of 12** right overall
- Humans guessing from street photos: **36% right**, **19** dangerous errors
- It runs **free on a laptop** with no photos leaving the device, so a charity can afford it

**Honest limits (say them before the judges ask):**
- step height is hard (it confused one 15 cm step with a low one)
- only 12 proof photos so far, which is a small test
- OSM ratings also cover the inside (toilets, rooms), which no outside photo shows

**Gallery page:** [`docs/vision/proof_gallery.html`](proof_gallery.html). Download it and open it in a browser: all 12 proof photos with the AI's answer, its reasoning and the correct answer. Any results file can be turned into such a page with `python vision/report.py <results.json>`.

---

## 7. Re-running the AI (only if needed)

```bash
brew install ollama && brew services start ollama
ollama pull qwen3-vl:8b-instruct                       # 6 GB, once
python3 -m venv .venv && .venv/bin/pip install requests pillow numpy
.venv/bin/python vision/triage.py data/vlm_ready/vlm_input_manifest.json --out data/vision/results.json --first-only
# → data/vision/results_predictions.jsonl   (~15 s per place)
```

More detail: [`vision/README.md`](../../vision/README.md).

---

**Credits:** photos from Mapillary (CC BY-SA) and Wikimedia Commons (authors and licences in [`data/eval/control/control.json`](../../data/eval/control/control.json)); map data © OpenStreetMap contributors (ODbL). No Google imagery is used. Nothing is written to OSM or Wheelmap.
