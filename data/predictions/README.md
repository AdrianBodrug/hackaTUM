# AI answers (vision/triage.py, qwen3-vl:8b-instruct)

One line per place, in the `ai` format of `docs/data-contract.md` plus `prediction` for
`pipeline/evaluate_predictions.py`. Built from Kacper's `dataset/munich-sample` manifests.

| File | Places | Input |
|---|---|---|
| `munich_scan_claude_opus_5_5_session.jsonl` | 1,358 unrated | `data/munich_scan/` (4,048 photos, all photos per place, Claude Opus 5.5 in Claude sessions, 28 Nov): 336 drafts (181 no step seen, 91 one step, 64 two or more), 1,022 unclear |
| `vlm_ready_v2.jsonl` | 125 unrated | `data/vlm_ready/` (prompt v2, best photo): 6 suggestions, 119 unclear |
| `vlm_eval_v2.jsonl` | 87 rated | `data/vlm_eval/` (prompt v2, best photo): 4 answered, 0 false greens |
| `vlm_eval_v1.jsonl` | 87 rated | `data/vlm_eval/` (prompt v1, all photos): all unclear |
| `control_v2.jsonl` | 12 | `data/eval/control/` (photos taken in front of the door): 9/12 right, 0 false greens |

Map: `python3 ui/scripts/build_results.py data/vlm_ready data/predictions/vlm_ready_v2.jsonl --out ui/public/data`

`rating: "yes"` is a suggestion only: the AI saw no step, and a human must confirm it.
