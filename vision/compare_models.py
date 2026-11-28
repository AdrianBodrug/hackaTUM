#!/usr/bin/env python3
"""Fair model comparison: every model is scored only on the places where ALL of them judged the SAME photo.

  python3 vision/compare_models.py data/vlm_eval/vlm_input_manifest.json \
      gemma4=data/vision/g4_eval_predictions.jsonl qwen3-vl=data/vision/q3_eval_predictions.jsonl \
      --agree gemma4+qwen3-vl

The first argument gives the answer key: a pipeline manifest (`ground_truth_wheelchair`) or the control
set's `control.json` (`expected`). `--agree A+B` adds a run that keeps a rating only when A and B give the
same one (otherwise "unclear"). Prints a markdown table; uses Kacper's scorer, so the numbers match
pipeline/evaluate_predictions.py.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
from poi_pipeline.evaluation import evaluate  # noqa: E402


def truth_of(path):
    rows = json.load(open(path))
    if rows and "expected" in rows[0]:                       # data/eval/control/control.json
        return {"control/" + r["file"][8:10]: r["expected"] for r in rows}
    return {r["poi_id"]: r["ground_truth_wheelchair"] for r in rows if r.get("ground_truth_wheelchair")}


def load(path):
    return {r["poi_id"]: r for r in map(json.loads, open(path)) if r.get("poi_id")}


def rating(r):
    return r.get("rating") or r.get("prediction") or "unclear"


def row(name, truth, preds):
    m = evaluate(truth, {p: rating(r) for p, r in preds.items()})
    c = m["confusion_truth_by_prediction"]
    answered = sum(c[t][p] for t in c for p in ("yes", "limited", "no"))
    right = sum(c[t][t] for t in c)
    flagged = sum(c[t][p] for t in c for p in ("limited", "no"))
    flagged_ok = sum(c[t][p] for t in ("limited", "no") for p in ("limited", "no"))
    greens = sum(c[t]["yes"] for t in c)
    return (f"| {name} | {answered} of {len(preds)} | {right} of {answered} | {flagged_ok} of {flagged} "
            f"| **{c['no']['yes']}** of {greens} |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("truth")
    ap.add_argument("runs", nargs="+", help="name=predictions.jsonl")
    ap.add_argument("--agree", action="append", default=[], help="A+B: rating only where A and B agree")
    ap.add_argument("--any-photo", action="store_true", help="match places only, not the judged photo")
    a = ap.parse_args()

    truth = truth_of(a.truth)
    runs = {n: load(p) for n, p in (x.split("=", 1) for x in a.runs)}
    key = (lambda r: r["poi_id"]) if a.any_photo else (lambda r: (r["poi_id"], str(r.get("image_id"))))
    common = set.intersection(*({key(r) for r in rs.values() if r["poi_id"] in truth} for rs in runs.values()))
    places = {k if isinstance(k, str) else k[0] for k in common}
    runs = {n: {p: r for p, r in rs.items() if p in places} for n, rs in runs.items()}
    for pair in a.agree:
        x, y = pair.split("+")
        runs[f"{x} + {y} agree"] = {p: dict(r, rating=rating(r) if rating(r) == rating(runs[y][p]) else "unclear")
                                     for p, r in runs[x].items()}
    print(f"{len(places)} places, same photo for every model" if not a.any_photo else f"{len(places)} places")
    print("\n| model | answered | right | steps flagged that really have steps | **false greens** (AI 🟢, OSM 🔴) of all 🟢 |")
    print("|---|---|---|---|---|")
    for n, rs in runs.items():
        print(row(n, {p: truth[p] for p in places}, rs))


if __name__ == "__main__":
    main()
