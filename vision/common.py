"""Shared helpers for the vision lane: geometry, OSM places, reading the pipeline manifest."""
import json, math, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def dist_m(lon1, lat1, lon2, lat2):
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lon2 - lon1) * 111320 * k, (lat2 - lat1) * 110540)


def bearing(lon1, lat1, lon2, lat2):
    """Compass bearing (0 = north, clockwise) from point 1 to point 2."""
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.degrees(math.atan2((lon2 - lon1) * k, lat2 - lat1)) % 360


def angle_diff(a, b):
    """Signed smallest difference a - b in degrees, in [-180, 180)."""
    return (a - b + 180) % 360 - 180


def _centroid(geom):
    t, c = geom["type"], geom["coordinates"]
    if t == "Point":
        return c
    pts = {"LineString": c, "Polygon": c[0] if c else [],
           "MultiPolygon": c[0][0] if c and c[0] else []}.get(t, [])
    if not pts:
        return None
    return [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]


def place_type(p):
    return p.get("amenity") or p.get("healthcare") or ("shop" if p.get("shop") else "other")


def load_places(path):
    """All OSM features as flat dicts. Ways/relations use the mean of their outline points."""
    out = []
    for f in json.load(open(path))["features"]:
        c = _centroid(f["geometry"])
        if not c:
            continue
        p = f["properties"]
        out.append({"osm_id": p.get("@id") or f.get("id"), "name": p.get("name", ""),
                    "type": place_type(p), "lon": c[0], "lat": c[1],
                    "postcode": p.get("addr:postcode", ""),
                    "wheelchair": p.get("wheelchair", ""),
                    "is_point": f["geometry"]["type"] == "Point"})
    return out


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path) if l.strip()]


def load_candidates(path):
    """Places with downloaded images, from Kacper's pipeline manifest (vlm_input_manifest.json).

    Returns flat dicts: osm_id, name, type, lon, lat, wheelchair (ground truth or ""), and
    images = [{image_id, file (repo-relative), dist_m, angle_off (signed), is_pano, bearing,
    camera_angle, captured, mapillary_url, quality_score, creator}], best image first.
    """
    data = json.load(open(path))
    rows = data if isinstance(data, list) else data.get("pois") or data.get("places") or []
    base = os.path.dirname(os.path.abspath(path))
    out = []
    for p in rows:
        imgs = []
        for c in p.get("candidates", []):
            if not c.get("local_image_path"):
                continue                                   # --dry-run: nothing downloaded
            b, cam = c.get("target_bearing_degrees"), c.get("camera_heading_degrees")
            imgs.append({"image_id": str(c["image_id"]),
                         "file": os.path.relpath(os.path.join(base, c["local_image_path"]), ROOT),
                         "dist_m": c.get("distance_meters"),
                         "angle_off": angle_diff(b, cam) if b is not None and cam is not None else None,
                         "is_pano": bool(c.get("is_pano")), "bearing": b, "camera_angle": cam,
                         "captured": (c.get("captured_at") or "")[:10], "mapillary_url": c.get("mapillary_url"),
                         "quality_score": c.get("quality_score"), "creator": c.get("creator_username")})
        if imgs:
            out.append({"osm_id": p["poi_id"], "name": p.get("name") or "", "type": p.get("category") or "other",
                        "lon": p.get("lon"), "lat": p.get("lat"),
                        "wheelchair": p.get("ground_truth_wheelchair") or "", "images": imgs})
    return out


def crop_toward(img, angle_off, fov=100, wfrac=0.7, top=0.12):
    """Zoom a normal photo towards the place: keep wfrac of the width around where the place should be
    (camera FOV assumed ~100 degrees, typical for action/dash cams) and drop the sky."""
    W, H = img.size
    cx = min(max(0.5 + angle_off / fov, wfrac / 2), 1 - wfrac / 2)
    return img.crop((int((cx - wfrac / 2) * W), int(top * H), int((cx + wfrac / 2) * W), H))


def crop_pano(img, bearing, camera_angle):
    """Cut the 90 degrees of an equirectangular panorama that face the target (horizon band only).
    Assumes the image centre points along camera_angle: check visually on the first panorama."""
    from PIL import Image
    W, H = img.size
    cx = (0.5 + angle_diff(bearing, camera_angle) / 360) * W
    half = W / 8
    strip = Image.new(img.mode, (W * 2, H))
    strip.paste(img, (0, 0)); strip.paste(img, (W, 0))
    x0 = int((cx - half) % W)
    return strip.crop((x0, int(H * 0.28), x0 + int(2 * half), int(H * 0.78)))
