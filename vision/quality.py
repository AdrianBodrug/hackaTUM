#!/usr/bin/env python3
"""Fast photo-quality check (no AI, ~20 ms): blur, darkness, overexposure, size.

Runs before the vision model, both on Mapillary images and on volunteer photos.
`feedback()` turns this plus the model's view_problem into the one-line message the
volunteer app shows ("Too blurry, hold still and retake").

  .venv/bin/python vision/quality.py data/vision/images/*.jpg     # prints one line per image

Thresholds are first guesses: tune them on the labelled set (`--stats` prints distributions).
"""
import sys

import numpy as np
from PIL import Image

BLUR_MIN = 60.0        # variance of Laplacian at 640 px wide; lower = blurrier
DARK_MAX = 45          # mean brightness 0..255
BRIGHT_MIN = 225
MIN_SIDE = 480

MESSAGES = {
    "blurry": "Too blurry. Hold still and retake.",
    "dark": "Too dark. Use more light or retake in daylight.",
    "overexposed": "Too bright. Avoid pointing at the sun.",
    "small": "Image resolution too low.",
    "too_far": "Too far away. Stand 3 to 5 m from the door.",
    "blocked": "The door is blocked. Move so nothing stands in front of it.",
    "wrong_building": "This doesn't look like the right building. Check the address.",
    "courtyard_or_hidden": "Entrance not visible from here. Is it around the corner or in a courtyard?",
    "no_entrance": "Door not visible. Point the camera at the entrance with the threshold in frame.",
}


def check(path):
    img = Image.open(path).convert("L")
    w, h = img.size
    small = img.resize((640, max(1, int(640 * h / w))))
    a = np.asarray(small, dtype=np.float32)
    lap = (-4 * a[1:-1, 1:-1] + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:])
    blur, bright = float(lap.var()), float(a.mean())
    issues = []
    if blur < BLUR_MIN: issues.append("blurry")
    if bright < DARK_MAX: issues.append("dark")
    if bright > BRIGHT_MIN: issues.append("overexposed")
    if min(w, h) < MIN_SIDE: issues.append("small")
    return {"ok": not issues, "issues": issues, "blur": round(blur, 1), "brightness": round(bright, 1)}


def feedback(q, vlm=None):
    """One message for the volunteer, or None if the photo is fine."""
    if q["issues"]:
        return MESSAGES[q["issues"][0]]
    if vlm:
        if vlm.get("view_problem") not in (None, "none"):
            return MESSAGES.get(vlm["view_problem"])
        if vlm.get("entrance_visible") != "clear":
            return MESSAGES["no_entrance"]
    return None


if __name__ == "__main__":
    paths = [p for p in sys.argv[1:] if not p.startswith("--")]
    res = [(p, check(p)) for p in paths]
    for p, q in res:
        print(f"{'OK ' if q['ok'] else 'BAD'} blur={q['blur']:8.1f} bright={q['brightness']:6.1f} {','.join(q['issues']):20} {p}")
    if "--stats" in sys.argv and res:
        b = np.array([q["blur"] for _, q in res]); l = np.array([q["brightness"] for _, q in res])
        print(f"blur percentiles 10/50/90: {np.percentile(b, [10, 50, 90]).round(1)}")
        print(f"brightness percentiles 10/50/90: {np.percentile(l, [10, 50, 90]).round(1)}")
