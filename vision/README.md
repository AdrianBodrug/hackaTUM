# Vision lane: AI entrance triage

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

## First result (28 Nov, 87 rated places, 217 Mapillary photos)

Prompt v1 abstained on **all 87 places**: 0 ratings, **0 false greens**. Looking at the photos: they are mostly bike or dash cams driving along the shop front, so the door and its threshold are tiny, blocked, or seen from the side, even at 3–6 m. A human labelling the same photos blind (`data/eval/labels.csv`) matched OSM on 17 of 52 at first (chance level) and called 13 places with steps "no step". Street imagery is not enough to judge a 7 cm step; the AI correctly says so. Prompt v2 crops towards the place and no longer treats an unreadable sign as "wrong building".

Imagery © Mapillary contributors (CC BY-SA). Data © OpenStreetMap contributors (ODbL).
