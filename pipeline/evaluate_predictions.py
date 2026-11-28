#!/usr/bin/env python3
"""Compare VLM predictions with existing OSM wheelchair ratings.

    python pipeline/fetch_and_filter_pois.py --rated --limit 60      # build data/vlm_eval/
    # ... run your VLM over data/vlm_eval/vlm_input_manifest.json, write predictions.jsonl:
    #     {"poi_id": "node/123", "prediction": "no"}            (yes | limited | no | unclear)
    python pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json predictions.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from poi_pipeline.evaluation import evaluate, format_report, load_predictions, load_truth  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("manifest", type=Path, help="vlm_input_manifest.json built with --rated")
    p.add_argument("predictions", type=Path, help="JSON list or JSONL with poi_id + prediction")
    p.add_argument("--out", type=Path, help="also write the metrics as JSON")
    args = p.parse_args(argv)

    try:
        metrics = evaluate(load_truth(args.manifest), load_predictions(args.predictions))
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(format_report(metrics))
    if args.out:
        args.out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
