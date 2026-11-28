#!/usr/bin/env python3
"""Compare several runs on the rated places side by side, so every change is measured, not guessed.

  python3 vision/compare_runs.py data/vlm_eval/vlm_input_manifest.json \\
      data/predictions/vlm_eval_v2.jsonl data/predictions/vlm_eval_v2_all_photos.jsonl

One row per predictions file (the `ai` answers written by triage.py). Uses Kacper's scorer
(pipeline/poi_pipeline/evaluation.py), so the numbers match pipeline/evaluate_predictions.py.

What to look at, in this order:
  false greens   AI says "yes" where OSM says "no". Must stay 0. A change that adds one is not an improvement.
  answered       places where the AI gave a rating instead of abstaining. More is better only if
                 "right" keeps up and false greens stay 0.
  right          answered places whose rating equals the OSM tag (OSM is not perfect ground truth).
"""
import argparse, os, sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
from poi_pipeline.evaluation import evaluate, load_predictions, load_truth  # noqa: E402


def row(name, m):
    answered = m["predictions_scored"] - m["abstentions"]
    right = round((m["accuracy_when_answered"] or 0) * answered)
    confusion = m["confusion_truth_by_prediction"]
    flagged = sum(confusion[t][p] for t in confusion for p in ("limited", "no"))
    flagged_ok = sum(confusion[t][p] for t in ("limited", "no") for p in ("limited", "no"))
    return [name, m["predictions_scored"], answered, f"{right} of {answered}", f"{flagged_ok} of {flagged}",
            m["false_green"], m["green_yellow_confusions"]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", type=Path, help="rated-mode vlm_input_manifest.json")
    ap.add_argument("predictions", type=Path, nargs="+", help="one or more *_predictions.jsonl files")
    a = ap.parse_args()
    truth = load_truth(a.manifest)
    header = ["run", "places", "answered", "right", "steps flagged, really steps", "false greens", "yes/limited mix-ups"]
    rows = [row(p.stem, evaluate(truth, load_predictions(p))) for p in a.predictions]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for r in rows:
        print("| " + " | ".join(str(c) for c in r) + " |")


if __name__ == "__main__":
    main()
