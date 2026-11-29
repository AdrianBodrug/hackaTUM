# RampUp vision: AI entrance triage

> **Team handoff, results and examples: [docs/vision/HANDOFF.md](../docs/vision/HANDOFF.md)**
> **Model comparison (qwen3-vl vs gemma4 vs qwen3.8 vs Claude): [docs/vision/MODEL_COMPARISON.md](../docs/vision/MODEL_COMPARISON.md)**

Reads Kacper's `vlm_input_manifest.json` (from `pipeline/`), asks a local vision model what it sees at the door, and writes one answer per place in the format of `docs/data-contract.md` (Max's UI) and `pipeline/evaluate_predictions.py` (Kacper's scorer).

**Rule: the AI never publishes a rating.** The model only answers perception questions (is the entrance visible? how many steps? how high? ramp?). Fixed rules in `triage.py` turn that into one bucket:

| Bucket | `rating` in output | Meaning |
|---|---|---|
| `steps_visible` | `no` / `limited` | steps seen → suggestion for human review |
| `needs_human` | `unclear` | steps and a ramp → human decides |
| `looks_level` | `yes` | no step seen → **a human must confirm**, never auto-green |
| `no_usable_view` | `unclear` | entrance not clearly visible → volunteer mission |

## Setup (macOS)

```bash
brew install ollama && brew services start ollama
ollama pull qwen3-vl:8b-instruct          # 6.2 GB, ~10 s per photo on an M5 / 16 GB
python3 -m venv .venv && .venv/bin/pip install requests pillow numpy
```

## Run

```bash
# AI answers (resumable; --first-only = best photo per place)
.venv/bin/python vision/triage.py data/vlm_ready/vlm_input_manifest.json --out data/vision/results.json --first-only
# → data/vision/results_predictions.jsonl  (one line per place, data-contract `ai` fields + `prediction`)

# Into Max's UI
python3 ui/scripts/build_results.py data/vlm_ready data/vision/results_predictions.jsonl --out ui/public/data

# Evaluation on rated places
.venv/bin/python vision/triage.py data/vlm_eval/vlm_input_manifest.json --out data/vision/eval.json --first-only
python3 pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json data/vision/eval_predictions.jsonl
.venv/bin/python vision/eval.py data/vision/eval.json --labels data/eval/labels.csv   # + human labels, 95% CIs
.venv/bin/python vision/report.py data/vision/eval.json --labels data/eval/labels.csv  # photo gallery HTML

# Blind hand labelling (keys 1/2/3 then a/s/d/f), saves to data/eval/labels.csv
.venv/bin/python vision/label.py data/vlm_eval/vlm_input_manifest.json --labeller <name>
```

| File | Does |
|---|---|
| `triage.py` | prompt, JSON schema, rules, Ollama calls, output files |
| `quality.py` | fast no-AI photo check (blur/dark/bright), volunteer feedback messages |
| `common.py` | geometry, manifest loader, crops toward the place |
| `label.py` | blind labelling page (OSM rating never shown) |
| `eval.py` | metrics vs OSM and vs human labels, Wilson 95% CIs |
| `report.py` | self-contained HTML gallery of AI answers |

## Results (28 Nov)

| | Mapillary street photos, v1 | Mapillary street photos, v2 | Photos taken in front of the door (control) | Human, blind, on the street photos |
|---|---|---|---|---|
| Places | 87 rated | 87 rated | 12 | 87 rated |
| Entrance judged | 0 | 4 | **12** | 84 |
| Rating right (vs OSM / expected) | – | 2 of 4 | **9 of 12** | 30 of 84 (36%, chance level) |
| Places with steps flagged | – | 3 of 4 answers really have steps | **7 of 7** | – |
| **False greens** | 0 | 0 | **0** | **19** |

- **Street imagery can't show a 7 cm step.** The photos are mostly bike or dash cams driving along the shop front, so the door is tiny, blocked or seen from the side. Even "close and straight" photos (≤12 m, ±30°) were refused 20/20, so a stricter filter won't help.
- **The AI is honest about it**: it refuses instead of guessing. A human labelling the same photos blind called 19 places with steps "no step".
- **On photos taken in front of the door it works**: 12/12 entrances judged, every place with steps caught, 0 false greens. Its weak spot is step height (one 15–20 cm step read as low), so a human confirms every rating.
- v2 = crop towards the place + an unreadable sign is no longer "wrong building". Full tables: `data/eval/eval_report_v2.md`, `data/eval/eval_report_control.md`, control photos and licences in `data/eval/control/`.

Imagery © Mapillary contributors (CC BY-SA). Data © OpenStreetMap contributors (ODbL).
