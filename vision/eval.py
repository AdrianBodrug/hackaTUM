#!/usr/bin/env python3
"""Honest evaluation of the triage on places that already have a wheelchair rating in OSM.

  .venv/bin/python vision/eval.py data/vision/eval_results.json [--labels data/eval/labels.csv]

Part A compares buckets to the OSM rating (OSM itself is not perfect ground truth).
Part B (with --labels) compares the model to blind human labels of the same photos, and
humans to OSM: that is the ceiling of what anyone can judge from these photos.
Abstaining (no_usable_view) is counted as a feature: it becomes a volunteer mission.
Writes the tables to data/eval/eval_report.md.
"""
import argparse, csv, json, math, os, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, read_jsonl

RATINGS = ["yes", "limited", "no"]
BUCKETS = ["steps_visible", "needs_human", "looks_level", "no_usable_view"]


def wilson(k, n, z=1.96):
    if n == 0:
        return "n/a"
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return f"{100*p:.0f}% ({k}/{n}, 95% CI {100*(c-h):.0f}-{100*(c+h):.0f}%)"


def table(rows, header):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def part_a(places):
    P = [p for p in places if p["osm_wheelchair"] in RATINGS]
    n = len(P)
    ans = [p for p in P if p["bucket"] != "no_usable_view"]
    steps = [p for p in ans if p["bucket"] == "steps_visible"]
    level = [p for p in ans if p["bucket"] == "looks_level"]
    sugg_no = [p for p in steps if p["suggestion"] == "no"]
    not_yes = lambda L: sum(p["osm_wheelchair"] != "yes" for p in L)
    truth = lambda L, r: sum(p["osm_wheelchair"] == r for p in L)
    usable_no = [p for p in ans if p["osm_wheelchair"] == "no"]
    lim = [p for p in ans if p["osm_wheelchair"] == "limited"]
    yes = [p for p in ans if p["osm_wheelchair"] == "yes"]

    lines = [f"## A. Triage vs OSM rating ({n} rated places with a usable Mapillary image)", ""]
    cm = Counter((p["osm_wheelchair"], p["bucket"]) for p in P)
    lines.append(table([[r] + [cm[(r, b)] for b in BUCKETS] + [sum(cm[(r, b)] for b in BUCKETS)] for r in RATINGS],
                       ["OSM \\ AI bucket"] + BUCKETS + ["total"]))
    lines += ["", table([
        ["Abstention (no usable view → volunteer mission)", wilson(n - len(ans), n)],
        ["Precision: 'steps visible' is really limited/no", wilson(not_yes(steps), len(steps))],
        ["  base rate of limited/no among answered places", wilson(not_yes(ans), len(ans))],
        ["Precision: suggested 'no' is really 'no'", wilson(truth(sugg_no, "no"), len(sugg_no))],
        ["Recall: OSM 'no' places caught as 'steps visible'", wilson(sum(p["bucket"] == "steps_visible" for p in usable_no), len(usable_no))],
        ["'Looks level' is really 'yes'", wilson(truth(level, "yes"), len(level))],
        ["'Looks level' but OSM says 'no' (why green needs a human)", wilson(truth(level, "no"), len(level))],
        ["Green/yellow confusion: OSM 'limited' seen as level", wilson(sum(p["bucket"] == "looks_level" for p in lim), len(lim))],
        ["OSM 'yes' wrongly seen as steps", wilson(sum(p["bucket"] == "steps_visible" for p in yes), len(yes))],
    ], ["metric", "value"])]
    return "\n".join(lines)


def part_c(places):
    """Does a stricter photo filter help? Split places by the distance/angle of the judged photo."""
    P = [p for p in places if p["osm_wheelchair"] in RATINGS and p["image"].get("dist_m") is not None]
    off = lambda p: p["image"].get("angle_off")
    strict = lambda p: p["image"]["dist_m"] <= 12 and off(p) is not None and abs(off(p)) <= 30
    rows = []
    for name, L in (("close & straight (≤12 m, ±30°)", [p for p in P if strict(p)]),
                    ("everything else", [p for p in P if not strict(p)])):
        ans = [p for p in L if p["bucket"] != "no_usable_view"]
        steps = [p for p in ans if p["bucket"] == "steps_visible"]
        rows.append([name, len(L), wilson(len(L) - len(ans), len(L)),
                     wilson(sum(p["osm_wheelchair"] != "yes" for p in steps), len(steps))])
    return "\n".join(["## C. Does a stricter photo filter help?", "",
                      table(rows, ["photo judged", "places", "abstention", "'steps visible' precision"])])


def part_b(results_path, labels_path, places):
    last = {}
    for r in csv.DictReader(open(labels_path)):
        last[r["image_id"]] = r
    raw = {r["image_id"]: r for r in read_jsonl(results_path + ".raw.jsonl")}
    osm = {p["osm_id"]: p["osm_wheelchair"] for p in places}
    pairs = [(h, raw[i]) for i, h in last.items() if i in raw and "entrance_visible" in raw[i]]
    lines = [f"## B. Model vs blind human labels ({len(last)} labelled photos, {len(pairs)} also judged by the model)", ""]
    if not pairs:
        return "\n".join(lines + ["No overlap yet."])
    ev = Counter((h["entrance_visible"], m["entrance_visible"]) for h, m in pairs)
    vis = ["clear", "partial", "none"]
    lines.append(table([[h] + [ev[(h, m)] for m in vis] for h in vis], ["human \\ model entrance"] + vis))
    m_clear = [(h, m) for h, m in pairs if m["entrance_visible"] == "clear"]
    h_clear = [(h, m) for h, m in pairs if h["entrance_visible"] == "clear"]
    both = [(h, m) for h, m in pairs if h["entrance_visible"] == m["entrance_visible"] == "clear"]
    to_rating = {"steps_visible": None, "looks_level": "yes"}

    def model_rating(m):
        return m["suggestion"] if m["bucket"] == "steps_visible" else to_rating.get(m["bucket"])

    agree = sum(model_rating(m) == h["step_free"] or (model_rating(m) == "limited_or_no" and h["step_free"] in ("limited", "no"))
                for h, m in both if h["step_free"] != "unclear")
    rated_both = sum(h["step_free"] != "unclear" for h, m in both)
    h_vs_osm = [(h, osm.get(h["osm_id"])) for h in last.values() if h["step_free"] in RATINGS and osm.get(h["osm_id"]) in RATINGS]
    lines += ["", table([
        ["Model says 'entrance clear' and human agrees", wilson(sum(h["entrance_visible"] == "clear" for h, m in m_clear), len(m_clear))],
        ["Human says clear, model also finds it", wilson(len(both), len(h_clear))],
        ["Step rating agrees (both see the entrance)", wilson(agree, rated_both)],
        ["Human can rate from the photo at all", wilson(sum(h["step_free"] in RATINGS for h in last.values()), len(last))],
        ["Human photo rating agrees with OSM (ceiling)", wilson(sum(h["step_free"] == o for h, o in h_vs_osm), len(h_vs_osm))],
    ], ["metric", "value"])]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results")
    ap.add_argument("--labels")
    ap.add_argument("--out", default=os.path.join(DATA, "eval", "eval_report.md"))
    a = ap.parse_args()
    res = json.load(open(a.results))
    places = res["places"]
    secs = [r.get("seconds") for r in read_jsonl(a.results + ".raw.jsonl") if r.get("seconds")]
    head = [f"# Vision triage evaluation", "",
            f"Model `{res['model']}`, run {res['generated']}."
            + (f" Median {sorted(secs)[len(secs)//2]} s per image on this laptop." if secs else ""), "", ""]
    report = "\n".join(head) + part_a(places) + "\n\n" + part_c(places)
    if a.labels and os.path.exists(a.labels):
        report += "\n\n" + part_b(a.results, a.labels, places)
    open(a.out, "w").write(report + "\n")
    print(report + f"\n\nSaved to {a.out}")


if __name__ == "__main__":
    main()
