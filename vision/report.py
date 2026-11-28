#!/usr/bin/env python3
"""Static HTML results page for the triage: AI suggests, human decides. One self-contained file
(photos embedded as small JPEGs), so it opens anywhere and can be shared.

  .venv/bin/python vision/report.py data/vision/eval_results.json [--labels data/eval/labels.csv]
         [--raw <results>.raw.jsonl] [--out data/vision/eval_results.html]

One card per place (photo, bucket, suggestion, evidence, raw model answers). With OSM ratings in
the results it also shows agreement, false greens and abstention; with --labels, what a human saw.
"""
import argparse, base64, csv, html, io, json, os, sys, time

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, read_jsonl
from triage import to_prediction

BUCKETS = {  # key: (chip label, badge label, css colour class)
    "steps_visible": ("Steps seen", "Steps seen → suggest {s}", "steps"),
    "needs_human": ("Steps + ramp", "Steps + ramp → human decides", "ramp"),
    "looks_level": ("Looks level", "Looks level → human must confirm (never auto \U0001F7E2)", "level"),
    "no_usable_view": ("No usable view", "No usable view → volunteer mission", "none"),
}
SUGG = {"no": "\U0001F534 no", "limited": "\U0001F7E1 limited", "limited_or_no": "\U0001F534\U0001F7E1 limited or no"}
OSM = {"yes": "\U0001F7E2 yes", "limited": "\U0001F7E1 limited", "no": "\U0001F534 no"}
RULE = "The AI never publishes a rating. Every suggestion needs a human. Green always needs a human."

CSS = """
:root{--bg:#f6f7f9;--fg:#1b1f24;--mut:#667085;--card:#fff;--line:#dde1e7;--steps:#d9480f;--ramp:#7048e8;--level:#2b8a5e;--none:#6b7280;--bad:#d92d20}
@media(prefers-color-scheme:dark){:root{--bg:#14171c;--fg:#eceff3;--mut:#9aa4b2;--card:#1d2128;--line:#323945;--steps:#ff8a5c;--ramp:#a48bff;--level:#5fcf9b;--none:#9aa4b2;--bad:#ff6b5e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,sans-serif}
.wrap{max-width:1200px;margin:0 auto;padding:16px}h1{margin:0 0 2px;font-size:1.6rem}
.sub{color:var(--mut);font-size:.9rem}.rule{font-weight:700;margin:10px 0 14px}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px}
button{font:inherit;cursor:pointer;border:2px solid var(--c,var(--line));background:transparent;color:var(--fg);border-radius:999px;padding:6px 14px}
button.on{background:var(--c,var(--fg));color:var(--bg);font-weight:700}
.steps{--c:var(--steps)}.ramp{--c:var(--ramp)}.level{--c:var(--level)}.none{--c:var(--none)}.all{--c:var(--fg)}
.cmp{margin:6px 0 14px;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center}.bad{color:var(--bad);font-weight:700}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px}
.card{background:var(--card);border:2px solid var(--line);border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.card.fg{border-color:var(--bad)}.card img{width:100%;aspect-ratio:4/3;object-fit:cover;display:block;background:var(--line)}
.noimg{aspect-ratio:4/3;display:grid;place-items:center;color:var(--mut);background:var(--line)}
.body{padding:10px 12px;display:flex;flex-direction:column;gap:6px}.name{font-weight:700}.type{color:var(--mut);font-weight:400}
.badge{align-self:flex-start;border:2px solid var(--c);color:var(--c);border-radius:8px;padding:2px 8px;font-size:.85rem;font-weight:700}
.ev{font-style:italic}.sm{color:var(--mut);font-size:.8rem}.mk{font-weight:700}.mk.ok{color:var(--level)}.mk.x{color:var(--bad)}
.hide{display:none}footer{margin-top:22px;color:var(--mut);font-size:.8rem}
"""

JS = """
var f='all',m=false,cards=document.querySelectorAll('.card'),bs=document.querySelectorAll('[data-f]'),mt=document.getElementById('mist');
function go(){cards.forEach(function(c){c.classList.toggle('hide',(f!='all'&&c.dataset.b!=f)||(m&&c.dataset.m!='1'))});
bs.forEach(function(b){b.classList.toggle('on',b.dataset.f==f)});if(mt)mt.classList.toggle('on',m)}
bs.forEach(function(b){b.onclick=function(){f=b.dataset.f;go()}});
if(mt)mt.onclick=function(){m=!m;go()};go();
"""


def e(x):
    return html.escape(str(x))


def embed(path, side=640):
    img = Image.open(path).convert("RGB")
    img.thumbnail((side, side))
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=78)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def card(p, raw, label, out_dir):
    im = p["image"] or {}
    pred, osm = to_prediction(p), p.get("osm_wheelchair")
    rated = osm in OSM
    fg = rated and p["bucket"] == "looks_level" and osm == "no"
    mistake = rated and pred != "unclear" and pred != osm
    _, badge, cls = BUCKETS[p["bucket"]]
    src = os.path.join(ROOT, im["file"]) if im.get("file") else None
    pic = '<div class="noimg">no photo</div>'
    if src and os.path.exists(src):
        pic = f'<img loading="lazy" alt="{e(p["name"])}" src="{embed(src)}">'
    if im.get("mapillary_url"):
        pic = f'<a href="{e(im["mapillary_url"])}" target="_blank" rel="noopener">{pic}</a>'
    lines = [f'<div class="name">{e(p["name"] or "unnamed")} <span class="type">{e(p["type"])}</span></div>',
             f'<span class="badge {cls}">{e(badge.format(s=SUGG.get(p["suggestion"], "")).strip())}</span>']
    if p.get("confidence") is not None:
        lines.append(f'<div class="sm">Confidence {100 * p["confidence"]:.0f}%</div>')
    if p.get("evidence"):
        lines.append(f'<div class="ev">“{e(p["evidence"])}”</div>')
    r = raw.get(im.get("image_id"))
    if r and "entrance_visible" in r:
        lines.append('<div class="sm">Model saw: entrance %s, steps %s, height %s, ramp %s</div>' % tuple(
            e(str(r.get(k, "?")).replace("_", " ")) for k in ("entrance_visible", "steps", "step_height", "ramp_or_lift")))
    if rated:
        mk = ("–", "abstained", "") if pred == "unclear" else (("✓", "agrees", "ok") if pred == osm else ("✗", "differs", "x"))
        lines.append(f'<div>OSM says: {OSM[osm]} <span class="mk {mk[2]}" title="{mk[1]}">{mk[0]}</span></div>')
    if label:
        lines.append(f'<div>You saw: entrance <b>{e(label.get("entrance_visible"))}</b>, steps <b>{e(label.get("step_free"))}</b></div>')
    meta = " · ".join(x for x in (f'{im["dist_m"]:.0f} m away' if im.get("dist_m") is not None else "",
                                      f'photo {e(im["captured"][:10])}' if im.get("captured") else "",
                                      f'Photo by {e(im["creator"])}' if im.get("creator") else "") if x)
    if meta:
        lines.append(f'<div class="sm">{meta}</div>')
    return (f'<div class="card{" fg" if fg else ""}" data-b="{p["bucket"]}" data-m="{int(bool(mistake))}">{pic}'
            f'<div class="body">{"".join(lines)}</div></div>')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results")
    ap.add_argument("--labels")
    ap.add_argument("--raw")
    ap.add_argument("--out")
    a = ap.parse_args()
    res = json.load(open(a.results))
    places = sorted(res["places"], key=lambda p: (list(BUCKETS).index(p["bucket"]), -(p.get("confidence") or 0)))
    out = a.out or (a.results[:-5] if a.results.endswith(".json") else a.results) + ".html"
    out_dir = os.path.dirname(os.path.abspath(out))
    raw = {(r["image_id"]): r for r in read_jsonl(a.raw or a.results + ".raw.jsonl")}
    labels = {}
    if a.labels and os.path.exists(a.labels):
        for r in csv.DictReader(open(a.labels)):
            labels[r["image_id"]] = r

    cards = [card(p, raw, labels.get((p["image"] or {}).get("image_id")), out_dir) for p in places]
    count = {b: sum(p["bucket"] == b for p in places) for b in BUCKETS}
    chips = [f'<button class="all" data-f="all">All {len(places)}</button>']
    chips += [f'<button class="{BUCKETS[b][2]}" data-f="{b}">{BUCKETS[b][0]} {count[b]}</button>' for b in BUCKETS]
    rated = [p for p in places if p.get("osm_wheelchair") in OSM]
    cmp_ = ""
    if rated:
        ans = [p for p in rated if to_prediction(p) != "unclear"]
        agree = sum(to_prediction(p) == p["osm_wheelchair"] for p in ans)
        fg = sum(p["bucket"] == "looks_level" and p["osm_wheelchair"] == "no" for p in rated)
        chips.append('<button id="mist" class="bad" style="--c:var(--bad)">Only mistakes</button>')
        cmp_ = ('<div class="cmp"><b>Compared with OSM rating:</b>'
                f'<span>Agreement on answered places: <b>{agree}/{len(ans)}</b>'
                f'{f" ({100 * agree / len(ans):.0f}%)" if ans else ""}</span>'
                f'<span class="{"bad" if fg else ""}">False greens: <b>{fg}</b></span>'
                f'<span>Abstained: <b>{100 * (len(rated) - len(ans)) / len(rated):.0f}%</b> ({len(rated) - len(ans)}/{len(rated)})</span></div>')
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI entrance triage</title><style>{CSS}</style></head><body><div class="wrap">
<h1>AI entrance triage</h1>
<div class="sub">Model {e(res.get("model", "?"))} · generated {e(res.get("generated", "?"))} · {len(places)} places</div>
<div class="rule">{RULE}</div>
<div class="bar">{"".join(chips)}</div>{cmp_}
<div class="grid">{"".join(cards)}</div>
<footer>{e(res.get("attribution", ""))}</footer>
</div><script>{JS}</script></body></html>
"""
    open(out, "w").write(page)
    print(out)


if __name__ == "__main__":
    main()
