"""Human-friendly views of a manifest: ``review.csv`` (spreadsheet) and ``review.html`` (photo gallery)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from .http import atomic_write_bytes

CSV_NAME = "review.csv"
HTML_NAME = "review.html"
GOOGLE_HTML_NAME = "review_google.html"  # only written for datasets that mix Google with open photos

CSV_COLUMNS = [
    "poi_id", "name", "category", "ground_truth_wheelchair", "target_source", "n_images",
    "best_image", "best_distance_m", "best_angle_diff_deg", "best_captured", "best_mapillary_url",
    "osm_url", "all_images", "lat", "lon",
]


def write_review_files(output_dir: Path, manifest: list[dict[str, Any]], title: str) -> None:
    """Write review.csv and review.html next to the manifest. Image paths stay relative.

    If any place has Google Street View candidates, also write review_google.html with only those."""
    atomic_write_bytes(output_dir / CSV_NAME, _csv(manifest))
    atomic_write_bytes(output_dir / HTML_NAME, _html(manifest, title).encode("utf-8"))
    google = [{**e, "candidates": [c for c in e["candidates"] if c.get("provider") == "google"]} for e in manifest]
    google = [e for e in google if e["candidates"]]
    mixed = any(c.get("provider", "mapillary") != "google" for e in manifest for c in e["candidates"])
    if google and mixed:
        n_img = sum(len(e["candidates"]) for e in google)
        title = f"Google Street View only: {len(google)} places, {n_img} images (not open data)"
        atomic_write_bytes(output_dir / GOOGLE_HTML_NAME, _html(google, title).encode("utf-8"))


def _csv(manifest: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS)
    w.writeheader()
    for e in manifest:
        cands = e.get("candidates") or []
        best = cands[0] if cands else {}
        w.writerow({
            "poi_id": e["poi_id"], "name": e["name"], "category": e["category"],
            "ground_truth_wheelchair": e.get("ground_truth_wheelchair") or "",
            "target_source": e.get("target_source", ""), "n_images": len(cands),
            "best_image": best.get("local_image_path") or "",
            "best_distance_m": best.get("distance_meters", ""),
            "best_angle_diff_deg": best.get("angle_diff_degrees", ""),
            "best_captured": (best.get("captured_at") or "")[:10],
            "best_mapillary_url": best.get("mapillary_url", ""),
            "osm_url": e.get("osm_url", ""),
            "all_images": ";".join(c.get("local_image_path") or "" for c in cands),
            "lat": e["lat"], "lon": e["lon"],
        })
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens umlauts correctly


def _html(manifest: list[dict[str, Any]], title: str) -> str:
    # Embedded as JSON and rendered with textContent, so OSM names cannot inject markup.
    data = json.dumps(manifest, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE.replace("__TITLE__", _esc(title)).replace("__DATA__", data)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #f6f6f4; --card: #ffffff; --ink: #1d1d1b; --muted: #6b6b66; --line: #e2e2dd;
    --yes: #2e7d32; --limited: #b7791f; --no: #c62828; --none: #6b6b66; --accent: #1f5fbf;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #161615; --card: #20201e; --ink: #ecece8; --muted: #a2a29b; --line: #34342f;
            --yes: #66bb6a; --limited: #f0b44c; --no: #ef6b6b; --accent: #7aa7ff; }
  }
  * { box-sizing: border-box; }
  body { margin: 0; font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; background: var(--bg); color: var(--ink); }
  header { position: sticky; top: 0; z-index: 2; background: var(--bg); border-bottom: 1px solid var(--line);
           padding: 12px 20px; display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; }
  h1 { font-size: 16px; margin: 0 12px 0 0; font-weight: 600; }
  select, input { font: inherit; color: inherit; background: var(--card); border: 1px solid var(--line);
                  border-radius: 6px; padding: 5px 8px; }
  input { min-width: 200px; }
  .count { color: var(--muted); margin-left: auto; font-variant-numeric: tabular-nums; }
  main { padding: 16px 20px 40px; display: grid; gap: 14px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
  .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; margin-bottom: 8px; }
  .name { font-weight: 600; font-size: 15px; }
  .meta { color: var(--muted); font-size: 13px; }
  .meta a { color: var(--accent); text-decoration: none; }
  .meta a:hover { text-decoration: underline; }
  .badge { font-size: 12px; font-weight: 600; padding: 2px 8px; border-radius: 999px; color: #fff; }
  .b-yes { background: var(--yes); } .b-limited { background: var(--limited); } .b-no { background: var(--no); }
  .b-none { background: var(--none); }
  .imgs { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 10px; }
  figure { margin: 0; }
  figure img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: 6px; display: block;
               background: var(--line); cursor: zoom-in; }
  figcaption { font-size: 12px; color: var(--muted); margin-top: 4px; font-variant-numeric: tabular-nums; }
  figcaption a { color: var(--accent); }
  #lightbox { position: fixed; inset: 0; background: rgba(0,0,0,.88); display: none; align-items: center;
              justify-content: center; z-index: 5; cursor: zoom-out; }
  #lightbox img { max-width: 96vw; max-height: 94vh; }
  .empty { color: var(--muted); padding: 40px; text-align: center; }
  .nophoto { margin: 0; padding: 10px 12px; border-radius: 6px; background: var(--bg); color: var(--muted); font-size: 13px; }
  .nophoto b { color: #e8710a; }
  footer { color: var(--muted); font-size: 12px; padding: 0 20px 24px; }
</style>
</head>
<body>
<header>
  <h1>__TITLE__</h1>
  <label>Rating <select id="f-label"></select></label>
  <label>Category <select id="f-cat"></select></label>
  <label id="photo-filter">Photos <select id="f-photo">
    <option value="">all</option><option value="with">with photos</option><option value="without">without (volunteer mission)</option></select></label>
  <input id="f-text" type="search" placeholder="Search name or id">
  <span class="count" id="count"></span>
</header>
<main id="list"></main>
<footer>Map data © OpenStreetMap contributors (ODbL). Images: source and photographer credited under each photo
(Mapillary, Panoramax and Wikimedia Commons: open licences; Google Street View: © Google, not open data).</footer>
<div id="lightbox"><img alt=""></div>
<script>
const DATA = __DATA__;
const SOURCES = { mapillary: "Mapillary", panoramax: "Panoramax", wikimedia: "Wikimedia Commons",
                  kartaview: "KartaView", google: "Google Street View" };
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const link = (href, text) => { const a = el("a", null, text); a.href = href; a.target = "_blank"; a.rel = "noopener"; return a; };

const hasTruth = DATA.some(d => d.ground_truth_wheelchair);
function fillSelect(sel, values, allLabel) {
  sel.append(new Option(allLabel, ""));
  values.forEach(([v, n]) => sel.append(new Option(`${v} (${n})`, v)));
}
const countBy = (f) => Object.entries(DATA.reduce((m, d) => (m[f(d)] = (m[f(d)] || 0) + 1, m), {})).sort((a, b) => b[1] - a[1]);
fillSelect($("f-label"), countBy(d => d.ground_truth_wheelchair || "unrated"), "all");
fillSelect($("f-cat"), countBy(d => d.category), "all");
if (!DATA.some(d => !d.candidates.length)) $("photo-filter").style.display = "none";
if (!hasTruth) $("f-label").parentElement.style.display = "none";

function card(d) {
  const c = el("article", "card");
  const h = el("div", "head");
  h.append(el("span", "name", d.name));
  const truth = d.ground_truth_wheelchair;
  if (truth) h.append(el("span", `badge b-${truth}`, `OSM: ${truth}`));
  const m = el("span", "meta");
  m.append(`${d.category} · ${d.target_source === "entrance" ? "aimed at entrance" + (d.entrance_type ? ` (${d.entrance_type})` : "") : "aimed at POI point"} · `);
  m.append(link(d.osm_url, d.poi_id));
  h.append(m);
  c.append(h);
  const imgs = el("div", "imgs");
  d.candidates.forEach((x, i) => {
    const f = el("figure");
    const img = el("img"); img.loading = "lazy"; img.alt = `${d.name}, photo ${i + 1}`;
    img.src = x.local_image_path || x.mapillary_url;
    f.append(img);
    const cap = el("figcaption");
    const provider = x.provider || "mapillary";
    const parts = [`#${i + 1}`, `${x.distance_meters.toFixed(1)} m`];
    if (x.source_is_pano) parts.push("aimed at the entrance");
    else if (x.angle_diff_degrees != null) parts.push(`${x.angle_diff_degrees.toFixed(0)}° off-axis`);
    // Google only gives the capture month
    if (x.captured_at) parts.push(x.captured_at.slice(0, provider === "google" ? 7 : 10));
    cap.append(parts.join(" · ") + " · ");
    cap.append(link(x.mapillary_url, SOURCES[provider] || provider));
    if (x.creator_username) {
      const credit = String(x.creator_username).trim();
      cap.append(" · " + (credit.startsWith("©") ? credit : `© ${credit}`));
    }
    f.append(cap);
    imgs.append(f);
  });
  if (d.candidates.length) c.append(imgs);
  else { const p = el("p", "nophoto"); p.append(el("b", null, "No usable street photo"),
         " (none within the search radius facing the entrance). Needs a volunteer visit."); c.append(p); }
  return c;
}

function render() {
  const ph = $("f-photo").value;
  const lab = $("f-label").value, cat = $("f-cat").value, q = $("f-text").value.trim().toLowerCase();
  const rows = DATA.filter(d =>
    (!lab || (d.ground_truth_wheelchair || "unrated") === lab) &&
    (!cat || d.category === cat) &&
    (!ph || (ph === "with") === (d.candidates.length > 0)) &&
    (!q || d.name.toLowerCase().includes(q) || d.poi_id.includes(q)));
  const list = $("list"); list.replaceChildren();
  rows.forEach(d => list.append(card(d)));
  if (!rows.length) list.append(el("div", "empty", "No places match these filters."));
  $("count").textContent = `${rows.length} of ${DATA.length} places`;
}
["f-label", "f-cat", "f-photo", "f-text"].forEach(id => $(id).addEventListener("input", render));

const lb = $("lightbox");
document.addEventListener("click", (e) => {
  if (e.target.matches("figure img")) { lb.firstElementChild.src = e.target.src; lb.style.display = "flex"; }
  else if (e.target.closest("#lightbox")) lb.style.display = "none";
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") lb.style.display = "none"; });
render();
</script>
</body>
</html>
"""
