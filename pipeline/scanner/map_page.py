"""``map.html``: scanned vs. queued tiles and every place, coloured by status (Leaflet + OSM tiles)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from poi_pipeline.http import atomic_write_bytes

MAP_NAME = "map.html"


def write_map(output_dir: Path, tiles: list[dict[str, Any]], places: list[dict[str, Any]]) -> Path:
    data = json.dumps({"tiles": tiles, "places": places}, ensure_ascii=False, default=str).replace("</", "<\\/")
    path = output_dir / MAP_NAME
    atomic_write_bytes(path, _TEMPLATE.replace("__DATA__", data).encode("utf-8"))
    return path


_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scanner map: what is scanned and what is next</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
      integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
        integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
<style>
  html, body { margin: 0; height: 100%; font: 14px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }
  #map { position: absolute; inset: 0; }
  .panel { background: #fff; color: #1d1d1b; padding: 10px 12px; border-radius: 8px;
           box-shadow: 0 1px 4px rgba(0,0,0,.25); max-width: 290px; }
  .panel h2 { font-size: 14px; margin: 0 0 6px; }
  .row { display: flex; align-items: center; gap: 8px; margin: 3px 0; cursor: pointer; user-select: none; }
  .row input { margin: 0; }
  .sw { width: 12px; height: 12px; border-radius: 50%; flex: none; border: 1px solid rgba(0,0,0,.35); }
  .sq { width: 14px; height: 10px; flex: none; }
  .n { margin-left: auto; color: #6b6b66; font-variant-numeric: tabular-nums; }
  .sep { border-top: 1px solid #e2e2dd; margin: 6px 0; }
  .pop b { font-size: 14px; } .pop .m { color: #6b6b66; font-size: 12px; margin: 2px 0 6px; }
  .pop img { width: 240px; border-radius: 4px; display: block; }
  .pop a { color: #1f5fbf; }
  .hint { color: #6b6b66; font-size: 12px; margin-top: 6px; }
</style>
</head>
<body>
<div id="map"></div>
<script>
const DATA = __DATA__;
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };

const PLACE_KINDS = {
  photos:   { label: "Unrated · photo queued for AI", color: "#1f5fbf", r: 7, on: true },
  nophoto:  { label: "Unrated · no usable photo (volunteer)", color: "#e8710a", r: 6, on: true },
  yes:      { label: "Rated in OSM: yes", color: "#2e7d32", r: 4, on: false },
  limited:  { label: "Rated in OSM: limited", color: "#d4a017", r: 4, on: false },
  no:       { label: "Rated in OSM: no", color: "#c62828", r: 4, on: false },
};
const TILE_KINDS = {
  completed:  { label: "Tile scanned", style: { color: "#2e7d32", weight: 1, fillColor: "#2e7d32", fillOpacity: 0.10 } },
  processing: { label: "Tile scanning now", style: { color: "#d4a017", weight: 2, fillColor: "#d4a017", fillOpacity: 0.25 } },
  pending:    { label: "Tile queued (next)", style: { color: "#6b6b66", weight: 1, dashArray: "3 4", fillOpacity: 0 } },
  failed:     { label: "Tile failed", style: { color: "#c62828", weight: 1, fillColor: "#c62828", fillOpacity: 0.15 } },
};

const map = L.map("map", { preferCanvas: true });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · images: Mapillary (CC-BY-SA)',
}).addTo(map);

const tileLayers = {}, placeLayers = {};
for (const k in TILE_KINDS) tileLayers[k] = L.layerGroup().addTo(map);
for (const k in PLACE_KINDS) { placeLayers[k] = L.layerGroup(); if (PLACE_KINDS[k].on) placeLayers[k].addTo(map); }

const tileCount = {}, placeCount = {};
for (const t of DATA.tiles) {
  const kind = TILE_KINDS[t.status] ? t.status : "pending";
  tileCount[kind] = (tileCount[kind] || 0) + 1;
  const rect = L.rectangle([[t.south, t.west], [t.north, t.east]], TILE_KINDS[kind].style);
  rect.bindTooltip(`tile ${t.z}/${t.x}/${t.y} · ${t.status}` + (t.priority != null ? ` · priority ${t.priority}` : "") +
                   (t.pois_found != null ? ` · ${t.pois_found} places, ${t.jobs_created} new jobs` : ""));
  rect.addTo(tileLayers[kind]);
}

function popup(p) {
  const d = el("div", "pop");
  d.append(el("b", null, p.name));
  d.append(el("div", "m", `${p.category} · ` + (p.wheelchair_status ? `OSM rating: ${p.wheelchair_status}` :
    p.images.length ? `${p.images.length} photo(s) queued for the AI` : "no usable photo → volunteer visit")));
  if (p.images.length) { const img = el("img"); img.src = p.images[0]; img.alt = p.name; d.append(img); }
  const a = el("a", null, `${p.poi_id} on OpenStreetMap`); a.href = `https://www.openstreetmap.org/${p.poi_id}`; a.target = "_blank";
  d.append(a);
  return d;
}

for (const p of DATA.places) {
  const kind = p.wheelchair_status ? (PLACE_KINDS[p.wheelchair_status] ? p.wheelchair_status : null)
                                   : (p.images.length ? "photos" : "nophoto");
  if (!kind) continue;
  placeCount[kind] = (placeCount[kind] || 0) + 1;
  const s = PLACE_KINDS[kind];
  L.circleMarker([p.lat, p.lon], { radius: s.r, color: "#222", weight: 1, fillColor: s.color, fillOpacity: 0.95 })
    .bindPopup(() => popup(p), { maxWidth: 260 }).addTo(placeLayers[kind]);
}

const Legend = L.Control.extend({
  onAdd() {
    const box = el("div", "panel");
    box.append(el("h2", null, "Scanner coverage"));
    const row = (swatch, label, n, layer, on) => {
      const r = el("label", "row"); const cb = el("input"); cb.type = "checkbox"; cb.checked = on;
      cb.onchange = () => cb.checked ? layer.addTo(map) : map.removeLayer(layer);
      r.append(cb, swatch, el("span", null, label), el("span", "n", String(n || 0))); box.append(r);
    };
    for (const k in PLACE_KINDS) { const sw = el("span", "sw"); sw.style.background = PLACE_KINDS[k].color;
      row(sw, PLACE_KINDS[k].label, placeCount[k], placeLayers[k], PLACE_KINDS[k].on); }
    box.append(el("div", "sep"));
    for (const k in TILE_KINDS) { if (!tileCount[k]) continue; const sw = el("span", "sq"); const st = TILE_KINDS[k].style;
      sw.style.border = `${st.dashArray ? "1px dashed" : "1px solid"} ${st.color}`;
      sw.style.background = st.fillOpacity ? st.fillColor + "40" : "transparent";
      row(sw, TILE_KINDS[k].label, tileCount[k], tileLayers[k], true); }
    box.append(el("div", "hint", "Click a dot for its photo. Run tile_worker.py to scan queued tiles, then pipeline/scanner_review.py to refresh."));
    L.DomEvent.disableClickPropagation(box);
    return box;
  },
});
new Legend({ position: "topright" }).addTo(map);

const scanned = DATA.tiles.filter(t => t.status === "completed");
const focus = scanned.length ? scanned : DATA.tiles;
if (focus.length) map.fitBounds(L.latLngBounds(focus.flatMap(t => [[t.south, t.west], [t.north, t.east]])), { padding: [30, 30] });
else map.setView([48.137, 11.575], 12);
</script>
</body>
</html>
"""
