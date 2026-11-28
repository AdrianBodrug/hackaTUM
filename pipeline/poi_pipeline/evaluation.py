"""Score VLM predictions against existing OSM wheelchair ratings (rated mode manifests)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LABELS = ("yes", "limited", "no")
ABSTAIN = "unclear"
# Values a model might emit that all mean "I cannot tell from these photos".
ABSTAIN_ALIASES = {None, "", "unclear", "unknown", "abstain", "no_usable_view", "not_visible"}
STEP_LABELS = {"limited", "no"}  # "steps visible" in README terms


def normalise(pred: Any) -> str:
    value = str(pred).strip().lower() if pred is not None else None
    if value in ABSTAIN_ALIASES:
        return ABSTAIN
    if value not in LABELS:
        raise ValueError(f"unknown prediction {pred!r}; expected one of {LABELS} or {ABSTAIN!r}")
    return value


def load_truth(manifest_path: Path) -> dict[str, str]:
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    truth = {e["poi_id"]: e["ground_truth_wheelchair"] for e in entries if e.get("ground_truth_wheelchair")}
    if not truth:
        raise ValueError(f"{manifest_path} has no ground_truth_wheelchair values; build it with --rated")
    return truth


def load_predictions(path: Path) -> dict[str, str]:
    """JSON list or JSON Lines of ``{"poi_id": ..., "prediction": "yes|limited|no|unclear"}``."""
    text = path.read_text(encoding="utf-8").strip()
    rows = json.loads(text) if text.startswith("[") else [json.loads(line) for line in text.splitlines() if line]
    return {r["poi_id"]: normalise(r.get("prediction")) for r in rows}


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def evaluate(truth: dict[str, str], preds: dict[str, str]) -> dict[str, Any]:
    """Confusion matrix plus the metrics that matter for Wheelmap.

    * ``false_green``: predicted yes, truth no. The worst error (sends a wheelchair user to steps).
    * ``steps_visible_precision``: of places the model flagged limited/no, how many really are.
    * abstaining is counted separately and is never an error.
    """
    confusion = {t: {p: 0 for p in (*LABELS, ABSTAIN)} for t in LABELS}
    missing = 0
    for poi_id, t in truth.items():
        p = preds.get(poi_id)
        if p is None:
            missing += 1
            continue
        confusion[t][p] += 1

    answered = sum(confusion[t][p] for t in LABELS for p in LABELS)
    scored = answered + sum(confusion[t][ABSTAIN] for t in LABELS)
    correct = sum(confusion[t][t] for t in LABELS)
    per_class = {}
    for c in LABELS:
        tp = confusion[c][c]
        predicted = sum(confusion[t][c] for t in LABELS)
        actual = sum(confusion[c][p] for p in LABELS)
        per_class[c] = {"precision": _ratio(tp, predicted), "recall": _ratio(tp, actual), "support": actual}

    flagged = sum(confusion[t][p] for t in LABELS for p in STEP_LABELS)
    flagged_ok = sum(confusion[t][p] for t in STEP_LABELS for p in STEP_LABELS)
    has_steps = sum(confusion[t][p] for t in STEP_LABELS for p in LABELS)
    return {
        "places_with_ground_truth": len(truth),
        "places_without_prediction": missing,
        "predictions_scored": scored,
        "abstentions": scored - answered,
        "abstention_rate": _ratio(scored - answered, scored),
        "accuracy_when_answered": _ratio(correct, answered),
        "per_class": per_class,
        "steps_visible_precision": _ratio(flagged_ok, flagged),
        "steps_visible_recall": _ratio(flagged_ok, has_steps),
        "false_green": confusion["no"]["yes"],
        "false_green_rate": _ratio(confusion["no"]["yes"], sum(confusion[t]["yes"] for t in LABELS)),
        "green_yellow_confusions": confusion["yes"]["limited"] + confusion["limited"]["yes"],
        "confusion_truth_by_prediction": confusion,
    }


def format_report(m: dict[str, Any]) -> str:
    pct = lambda v: "n/a" if v is None else f"{100 * v:.1f}%"  # noqa: E731
    lines = [
        f"places with ground truth : {m['places_with_ground_truth']}  (no prediction: {m['places_without_prediction']})",
        f"abstention rate          : {pct(m['abstention_rate'])}  ({m['abstentions']} of {m['predictions_scored']})",
        f"accuracy when answered   : {pct(m['accuracy_when_answered'])}",
        f"steps-visible precision  : {pct(m['steps_visible_precision'])}   recall: {pct(m['steps_visible_recall'])}",
        f"FALSE GREEN (yes vs no)  : {m['false_green']}  ({pct(m['false_green_rate'])} of 'yes' predictions)",
        f"green/yellow confusions  : {m['green_yellow_confusions']}",
        "",
        "confusion (rows = OSM truth, cols = prediction)",
        f"{'':10}" + "".join(f"{p:>10}" for p in (*LABELS, ABSTAIN)),
    ]
    for t, row in m["confusion_truth_by_prediction"].items():
        lines.append(f"{t:10}" + "".join(f"{row[p]:>10}" for p in (*LABELS, ABSTAIN)))
    return "\n".join(lines)
