#!/usr/bin/env python3
"""(Re)build review.html + review.csv for existing output folders, without calling any API.

    python pipeline/make_review.py data/vlm_eval data/vlm_ready

Then open e.g. data/vlm_eval/review.html in a browser.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from poi_pipeline.pipeline import MANIFEST_NAME, review_title  # noqa: E402
from poi_pipeline.review import HTML_NAME, write_review_files  # noqa: E402


def main(argv: list[str]) -> int:
    dirs = [Path(a) for a in argv] or [Path("data/vlm_eval"), Path("data/vlm_ready")]
    for d in dirs:
        manifest_path = d / MANIFEST_NAME
        if not manifest_path.exists():
            print(f"skip {d}: no {MANIFEST_NAME}")
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rated = any(e.get("ground_truth_wheelchair") for e in manifest)
        write_review_files(d, manifest, review_title("rated" if rated else "unrated"))
        print(f"{d / HTML_NAME}  ({len(manifest)} places)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
