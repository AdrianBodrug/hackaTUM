#!/usr/bin/env python3
"""Check which unrated Munich places have nearby Mapillary street-level imagery.

Usage (from the repo root):
    pip3 install requests mapbox-vector-tile
    export MAPILLARY_TOKEN='MLY|...'
    python3 analysis/mapillary_coverage.py data/osm/unrated.geojson

Outputs (in data/mapillary/ when run inside the repo, else next to this script):
    mapillary_matches.csv   one row per place: nearest image, distance, whether it faces the place
    mapillary_summary.txt   coverage numbers by place type
"""
import csv, json, math, os, sys, time, collections
from datetime import datetime, timezone

import requests
import mapbox_vector_tile

RADIUS_M = 25          # an image within this distance counts as "nearby"
FACING_DEG = 60        # camera must point within +/- this many degrees of the place
MAX_AGE_YEARS = 6      # ignore imagery older than this
Z = 14                 # Mapillary coverage tiles only carry image points at zoom 14
TILE_URL = "https://tiles.mapillary.com/maps/vtp/mly1_public/2/{z}/{x}/{y}?access_token={t}"
HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_OUT = os.path.join(os.path.dirname(HERE), "data", "mapillary")
OUT = _REPO_OUT if os.path.isdir(_REPO_OUT) else HERE   # write into data/mapillary/ when run from the repo
CACHE = os.path.join(HERE, "mly_tile_cache")


def tile_of(lon, lat, z=Z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def tile_px_to_lonlat(tx, ty, px, py, extent, z=Z):
    n = 2 ** z
    fx, fy = (tx + px / extent) / n, (ty + py / extent) / n
    return fx * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * fy))))


def decode(data):
    try:  # mapbox-vector-tile >= 2.0
        return mapbox_vector_tile.decode(data, default_options={"y_coord_down": True})
    except TypeError:  # 1.x
        return mapbox_vector_tile.decode(data, y_coord_down=True)


def fetch_tile(tx, ty, token):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{Z}_{tx}_{ty}.pbf")
    if not os.path.exists(path):
        for attempt in range(4):
            r = requests.get(TILE_URL.format(z=Z, x=tx, y=ty, t=token), timeout=30)
            if r.status_code == 200:
                open(path, "wb").write(r.content)
                break
            if r.status_code in (401, 403):
                sys.exit(f"Mapillary refused the token (HTTP {r.status_code}). Check MAPILLARY_TOKEN.")
            time.sleep(2 * (attempt + 1))
        else:
            print(f"  tile {tx},{ty} failed ({r.status_code}), skipping")
            return []
    layer = decode(open(path, "rb").read()).get("image")
    if not layer:
        return []
    ext = layer.get("extent", 4096)
    out = []
    for f in layer["features"]:
        g = f["geometry"]
        if g["type"] != "Point":
            continue
        px, py = g["coordinates"]
        lon, lat = tile_px_to_lonlat(tx, ty, px, py, ext)
        p = f["properties"]
        out.append({"id": p.get("id"), "lon": lon, "lat": lat,
                    "angle": p.get("compass_angle"), "pano": bool(p.get("is_pano")),
                    "ts": p.get("captured_at")})
    return out


def dist_m(lon1, lat1, lon2, lat2):
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lon2 - lon1) * 111320 * k, (lat2 - lat1) * 110540)


def bearing(lon1, lat1, lon2, lat2):
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.degrees(math.atan2((lon2 - lon1) * k, lat2 - lat1)) % 360


def main():
    token = os.environ.get("MAPILLARY_TOKEN")
    if not token:
        sys.exit("Set MAPILLARY_TOKEN first (export MAPILLARY_TOKEN='MLY|...').")
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Downloads/unrated.geojson")
    places = []
    for f in json.load(open(src))["features"]:
        if f["geometry"]["type"] != "Point":
            continue
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        places.append({"osm_id": p.get("@id"), "name": p.get("name", ""),
                       "type": p.get("amenity") or ("shop" if p.get("shop") else "other"),
                       "lon": lon, "lat": lat})
    print(f"{len(places)} places loaded from {src}")

    # Each place may sit near a tile edge, so check its own tile plus neighbours.
    needed = set()
    for pl in places:
        tx, ty = tile_of(pl["lon"], pl["lat"])
        needed.update((tx + dx, ty + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    print(f"fetching {len(needed)} coverage tiles (cached in {CACHE})")
    images = collections.defaultdict(list)
    for i, (tx, ty) in enumerate(sorted(needed), 1):
        images[(tx, ty)] = fetch_tile(tx, ty, token)
        if i % 25 == 0:
            print(f"  {i}/{len(needed)} tiles")

    cutoff_ms = (datetime.now(timezone.utc).timestamp() - MAX_AGE_YEARS * 365.25 * 86400) * 1000
    rows = []
    for pl in places:
        tx, ty = tile_of(pl["lon"], pl["lat"])
        near, facing = [], []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for im in images.get((tx + dx, ty + dy), []):
                    if im["ts"] and im["ts"] < cutoff_ms:
                        continue
                    d = dist_m(im["lon"], im["lat"], pl["lon"], pl["lat"])
                    if d > RADIUS_M:
                        continue
                    near.append((d, im))
                    if im["pano"]:
                        facing.append((d, im))
                    elif im["angle"] is not None:
                        diff = abs((bearing(im["lon"], im["lat"], pl["lon"], pl["lat"]) - im["angle"] + 180) % 360 - 180)
                        if diff <= FACING_DEG:
                            facing.append((d, im))
        best = min(facing or near, key=lambda t: t[0]) if near else None
        rows.append({**pl, "images_within_radius": len(near), "facing_images": len(facing),
                     "best_image_id": best[1]["id"] if best else "",
                     "best_distance_m": round(best[0], 1) if best else "",
                     "best_is_facing": bool(facing),
                     "best_captured": datetime.fromtimestamp(best[1]["ts"] / 1000, timezone.utc).date().isoformat() if best and best[1]["ts"] else "",
                     "mapillary_url": f"https://www.mapillary.com/app/?pKey={best[1]['id']}" if best else ""})

    out_csv = os.path.join(OUT, "mapillary_matches.csv")
    with open(out_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    by = collections.defaultdict(lambda: [0, 0, 0])
    for r in rows:
        b = by[r["type"]]; b[0] += 1; b[1] += r["images_within_radius"] > 0; b[2] += r["facing_images"] > 0
    tot = [sum(v[i] for v in by.values()) for i in range(3)]
    lines = [f"Mapillary coverage for {tot[0]} unrated places (radius {RADIUS_M} m, imagery <= {MAX_AGE_YEARS} years old)",
             f"any image nearby:     {tot[1]:6} ({100*tot[1]/tot[0]:.0f}%)",
             f"image facing place:   {tot[2]:6} ({100*tot[2]/tot[0]:.0f}%)", "",
             f"{'type':20}{'places':>8}{'nearby':>9}{'facing':>9}"]
    for k, (n, a, f) in sorted(by.items(), key=lambda kv: -kv[1][0]):
        if n >= 10:
            lines.append(f"{k:20}{n:8}{100*a/n:8.0f}%{100*f/n:8.0f}%")
    summary = "\n".join(lines)
    open(os.path.join(OUT, "mapillary_summary.txt"), "w").write(summary + "\n")
    print("\n" + summary + f"\n\nWrote {out_csv}")


if __name__ == "__main__":
    main()
