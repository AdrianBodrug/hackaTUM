#!/usr/bin/env python3
"""Blind hand-labelling UI for street-level photos (evaluation ground truth for the vision model).

Shows one photo per place (the best-ranked one, places shuffled) and asks two questions by keyboard:
  entrance visible:  1 clear   2 partial   3 none
  step-free:         a yes     s limited (<= 7 cm)   d no   f unclear     (skipped when entrance = none)
  z = undo / back one, n = skip.  The OSM wheelchair value is never sent to the browser.

Example (from the repo root):
  .venv/bin/python vision/label.py data/vlm_eval/vlm_input_manifest.json --labeller nilou

Output: CSV (default data/eval/labels.csv) with osm_id,image_id,entrance_visible,step_free,labeller,timestamp.
Rows are appended on every answer; the last row per image_id wins. Rerunning resumes where you stopped.
"""
import argparse, csv, json, os, random, sys, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, load_candidates
COLS = ["osm_id", "image_id", "entrance_visible", "step_free", "labeller", "timestamp"]
ENTRANCE = {"clear", "partial", "none"}
STEP = {"yes", "limited", "no", "unclear"}
lock = threading.Lock()

PAGE = """<!doctype html><meta charset=utf-8><title>Label</title>
<style>
body{margin:0;font:16px system-ui,sans-serif;background:#111;color:#eee;display:flex;flex-direction:column;height:100vh}
#top{display:flex;gap:24px;align-items:baseline;padding:8px 16px;background:#222}
#top b{font-size:20px} #prog{margin-left:auto;font-weight:bold} a{color:#8cf}
#photo{flex:1;min-height:0;display:flex;justify-content:center;align-items:center}
#photo img{max-width:100%;max-height:100%;object-fit:contain}
#qs{padding:10px 16px;background:#222;display:flex;gap:40px;flex-wrap:wrap}
.q{opacity:.35}.q.on{opacity:1}.q h4{margin:0 0 6px}
.q span{display:inline-block;margin-right:8px;padding:6px 12px;border:2px solid #555;border-radius:6px;cursor:pointer}
.q span.sel{background:#2a7;border-color:#2a7;color:#000;font-weight:bold}
kbd{background:#444;border-radius:3px;padding:1px 6px;margin-right:4px}
#hint{font-weight:bold;color:#fc6} #legend{padding:4px 16px 8px;background:#222;color:#999;font-size:13px}
#done{margin:auto;font-size:28px}
</style>
<div id=top><b id=name></b><span id=meta></span><span id=hint></span>
<a id=mly target=_blank>Mapillary</a><a id=osm target=_blank>OSM</a><span id=prog></span></div>
<div id=photo><img id=img></div>
<div id=qs>
<div class=q id=q1><h4>1. Entrance visible?</h4>
<span data-k=1 data-v=clear><kbd>1</kbd>clear</span><span data-k=2 data-v=partial><kbd>2</kbd>partial</span><span data-k=3 data-v=none><kbd>3</kbd>none</span></div>
<div class=q id=q2><h4>2. Step-free? (Wheelmap)</h4>
<span data-k=a data-v=yes><kbd>a</kbd>yes (no step)</span><span data-k=s data-v=limited><kbd>s</kbd>limited (1 step &le; 7 cm)</span><span data-k=d data-v=no><kbd>d</kbd>no (higher / several steps)</span><span data-k=f data-v=unclear><kbd>f</kbd>unclear</span></div>
</div>
<div id=legend><kbd>z</kbd>undo / back &nbsp; <kbd>n</kbd>skip</div>
<script>
let S, i = 0, step = 1, ent = null, hist = [];
const $ = id => document.getElementById(id);
const nLab = () => S.items.filter(it => S.labels[it.image_id]).length;
function show() {
  const it = S.items[i];
  $('prog').textContent = nLab() + ' / ' + S.items.length + ' labelled';
  if (!it) {
    $('qs').style.display = $('legend').style.display = 'none';
    $('photo').innerHTML = '<div id=done></div>';
    $('done').textContent = 'Done. ' + nLab() + ' labels saved to ' + S.out;
    return;
  }
  $('name').textContent = it.name || '(unnamed)';
  $('meta').textContent = it.type + ' | ' + it.dist_m + ' m' + (it.is_pano ? ' | pano' : '');
  $('hint').textContent = 'place should be ' + it.side;
  $('mly').href = /^https:/.test(it.mapillary_url || '') ? it.mapillary_url : '#';
  $('osm').href = 'https://www.openstreetmap.org/' + it.osm_id;
  $('img').src = '/img/' + it.image_id;
  const nx = S.items[i + 1]; if (nx) new Image().src = '/img/' + nx.image_id;
  paint();
}
function paint() {
  const prev = S.labels[S.items[i].image_id] || [];
  $('q1').classList.toggle('on', step == 1); $('q2').classList.toggle('on', step == 2);
  document.querySelectorAll('#q1 span').forEach(e => e.classList.toggle('sel', e.dataset.v == (ent || prev[0])));
  document.querySelectorAll('#q2 span').forEach(e => e.classList.toggle('sel', step == 2 ? false : e.dataset.v == prev[1]));
}
function next() { hist.push(i); i++; step = 1; ent = null; show(); }
async function save(sf) {
  const it = S.items[i];
  const r = await fetch('/label', {method: 'POST', body: JSON.stringify(
    {osm_id: it.osm_id, image_id: it.image_id, entrance_visible: ent, step_free: sf})});
  if (!r.ok) { alert('Save failed: ' + await r.text()); return; }
  S.labels[it.image_id] = [ent, sf];
  document.querySelectorAll('#q2 span').forEach(e => e.classList.toggle('sel', e.dataset.v == sf));
  setTimeout(next, 150);
}
function pick(k) {
  if (!S.items[i]) return;
  const el = document.querySelector('#q' + step + ' span[data-k="' + k + '"]');
  if (!el) return;
  if (step == 1) {
    ent = el.dataset.v; step = 2; paint();
    if (ent == 'none') save('unclear');
  } else save(el.dataset.v);
}
function back() {
  if (step == 2) { step = 1; ent = null; paint(); }
  else if (hist.length) { i = hist.pop(); step = 1; ent = null; show(); }
}
document.addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k == 'z') back();
  else if (k == 'n' && S.items[i]) next();
  else pick(k);
});
document.addEventListener('click', e => { const el = e.target.closest('.q.on span'); if (el) pick(el.dataset.k); });
fetch('/state').then(r => r.json()).then(s => {
  S = s;
  i = Math.max(0, S.items.findIndex(it => !S.labels[it.image_id]));
  if (S.items.every(it => S.labels[it.image_id])) i = S.items.length;
  show();
});
</script>"""


def read_labels(path):
    """image_id -> (entrance_visible, step_free); the last row per image wins."""
    out = {}
    if os.path.exists(path):
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                out[r["image_id"]] = (r["entrance_visible"], r["step_free"])
    return out


def build_items(src, seed, limit):
    places = load_candidates(src)
    all_files = {im["image_id"]: im["file"] for p in places for im in p["images"]}
    random.Random(seed).shuffle(places)
    items = []
    for p in places[:limit]:
        im = p["images"][0]
        off = im.get("angle_off")
        side = "centre" if im.get("is_pano") or off is None else "left" if off < -12 else "right" if off > 12 else "centre"
        items.append({"osm_id": p["osm_id"], "image_id": im["image_id"], "name": p.get("name"), "type": p.get("type"),
                      "dist_m": im.get("dist_m"), "is_pano": bool(im.get("is_pano")), "side": side,
                      "mapillary_url": im.get("mapillary_url")})   # no wheelchair value: labels stay blind
    return items, all_files


def make_handler(items, files, a):
    ids = {it["image_id"]: it["osm_id"] for it in items}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, ctype="text/plain"):
            body = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                self.send(200, PAGE, "text/html; charset=utf-8")
            elif path == "/state":
                with lock:
                    labels = read_labels(a.out)
                state = {"items": items, "out": a.out, "labels": {k: v for k, v in labels.items() if k in ids}}
                self.send(200, json.dumps(state), "application/json")
            elif path.startswith("/img/") and path[5:] in files:
                try:
                    with open(os.path.join(ROOT, files[path[5:]]), "rb") as fh:
                        self.send(200, fh.read(), "image/jpeg")
                except OSError:
                    self.send(404, "image file missing")
            else:
                self.send(404, "not found")

        def do_POST(self):
            if self.path != "/label":
                return self.send(404, "not found")
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                iid, ev, sf = str(d["image_id"]), d["entrance_visible"], d["step_free"]
            except (ValueError, KeyError, TypeError):
                return self.send(400, "bad json")
            if iid not in ids or ev not in ENTRANCE or sf not in STEP:
                return self.send(400, "bad values")
            if ev == "none":
                sf = "unclear"
            row = [ids[iid], iid, ev, sf, a.labeller, datetime.now(timezone.utc).isoformat(timespec="seconds")]
            with lock:
                new = not os.path.exists(a.out)
                with open(a.out, "a", newline="") as fh:
                    w = csv.writer(fh)
                    if new:
                        w.writerow(COLS)
                    w.writerow(row)
            self.send(200, "{}", "application/json")

    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", help="vlm_input_manifest.json from pipeline/fetch_and_filter_pois.py")
    ap.add_argument("--out", default="data/eval/labels.csv")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--shuffle-seed", type=int, default=1)
    ap.add_argument("--labeller", default="anon")
    a = ap.parse_args()

    items, files = build_items(a.src, a.shuffle_seed, a.limit)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    done = sum(1 for it in items if it["image_id"] in read_labels(a.out))
    print(f"{len(items)} images to label, {done} already labelled -> {a.out}")
    print(f"Open http://localhost:{a.port}/")
    ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(items, files, a)).serve_forever()


if __name__ == "__main__":
    main()
