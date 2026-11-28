"""Google Street View Static API: street-side views of an entrance (not open data).

Rules (shared by pipeline/google_streetview_test.py and pipeline/add_google_views.py):
* Only Google's own street imagery ("(c) <year> Google", 22-character pano ids). Photospheres
  uploaded by users or businesses are skipped: they are mostly shop interiors.
* The panorama must be MIN..MAX m from the entrance (closer = meaningless viewing direction).
* Panoramas are found by probing the target plus 8 points on a 12 m ring (metadata calls are free).
* Up to k views from different panoramas, at least 4 m apart, ~10 m from the entrance first.

Street View imagery may not be redistributed publicly or used to derive OpenStreetMap data.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import requests

from .geo import haversine_m, initial_bearing_deg
from .http import atomic_write_bytes

API = "https://maps.googleapis.com/maps/api/streetview"
LICENSE = "Google Street View (Google Maps Platform terms; not open, do not redistribute or use for OSM)"
FATAL = {"REQUEST_DENIED", "OVER_QUERY_LIMIT", "INVALID_REQUEST"}


class GoogleError(RuntimeError):
    pass


def probe_points(lat: float, lon: float, ring_m: float = 12.0) -> list[tuple[float, float]]:
    pts = [(lat, lon)]
    for b in range(0, 360, 45):
        dlat = ring_m * math.cos(math.radians(b)) / 111_195
        dlon = ring_m * math.sin(math.radians(b)) / (111_195 * math.cos(math.radians(lat)))
        pts.append((lat + dlat, lon + dlon))
    return pts


def is_google_street_imagery(pano_id: str, meta: dict[str, Any]) -> bool:
    return "google" in str(meta.get("copyright", "")).lower() and len(pano_id) == 22


def pick_panos(
    panos: dict[str, dict[str, Any]], tlat: float, tlon: float, k: int, dmin: float, dmax: float
) -> list[tuple[dict[str, Any], float]]:
    scored = []
    for m in panos.values():
        d = haversine_m(m["location"]["lat"], m["location"]["lng"], tlat, tlon)
        if dmin <= d <= dmax:
            scored.append((abs(d - 10.0), d, m))
    scored.sort(key=lambda t: t[0])
    out: list[tuple[dict[str, Any], float]] = []
    for _, d, m in scored:
        if all(haversine_m(m["location"]["lat"], m["location"]["lng"], o["location"]["lat"], o["location"]["lng"]) >= 4
               for o, _ in out):
            out.append((m, round(d, 2)))
        if len(out) == k:
            break
    return out


def candidate(meta: dict[str, Any], rel: str, dist: float, heading: float, fov: int, pitch: int) -> dict[str, Any]:
    pid = meta["pano_id"]
    return {
        "image_id": f"google:{pid}",
        "local_image_path": rel,
        "distance_meters": dist,
        "angle_diff_degrees": 0.0,  # the view is requested facing the target
        "target_bearing_degrees": round(heading, 2),
        "camera_heading_degrees": None,  # already centred: consumers must not crop again
        "angle_source": None,
        "captured_at": f"{meta['date']}-01T00:00:00Z" if meta.get("date") else None,
        "is_pano": False,
        "source_is_pano": True,
        "pano_crop": {"yaw_deg": 0.0, "pitch_deg": pitch, "fov_deg": fov},
        "score": 1.0,
        "sequence_id": None,
        "mapillary_url": ("https://www.google.com/maps/@?api=1&map_action=pano"
                          f"&pano={pid}&heading={heading:.0f}&pitch={pitch}"),
        "creator_username": meta.get("copyright"),
        "license": LICENSE,
        "provider": "google",
    }


class StreetViewClient:
    def __init__(self, session: requests.Session, key: str, per_place: int = 2, min_distance: float = 3.0,
                 max_distance: float = 25.0, fov: int = 70, pitch: int = -5) -> None:
        self.session, self.key = session, key
        self.per_place, self.dmin, self.dmax, self.fov, self.pitch = per_place, min_distance, max_distance, fov, pitch
        self.skipped_user_photospheres = 0
        self.images = 0

    def find_panos(self, tlat: float, tlon: float) -> list[tuple[dict[str, Any], float]]:
        panos: dict[str, dict[str, Any]] = {}
        for qlat, qlon in probe_points(tlat, tlon):
            meta = self.session.get(f"{API}/metadata", params={"location": f"{qlat},{qlon}", "radius": 20,
                                                               "source": "outdoor", "key": self.key}, timeout=30).json()
            if meta.get("status") in FATAL:
                raise GoogleError(f"{meta['status']}: {meta.get('error_message', '')}")
            if meta.get("status") == "OK":
                panos[meta["pano_id"]] = meta
        official = {pid: m for pid, m in panos.items() if is_google_street_imagery(pid, m)}
        self.skipped_user_photospheres += len(panos) - len(official)
        return pick_panos(official, tlat, tlon, self.per_place, self.dmin, self.dmax)

    def views_for(self, poi_id: str, tlat: float, tlon: float, out_dir: Path, name_prefix: str) -> list[dict[str, Any]]:
        """Download up to ``per_place`` street-side views aimed at the target; returns manifest candidates
        with paths relative to ``out_dir``."""
        cands = []
        for meta, dist in self.find_panos(tlat, tlon):
            heading = initial_bearing_deg(meta["location"]["lat"], meta["location"]["lng"], tlat, tlon)
            img = self.session.get(API, params={"pano": meta["pano_id"], "size": "640x640",
                                                 "heading": f"{heading:.1f}", "fov": self.fov, "pitch": self.pitch,
                                                 "source": "outdoor", "return_error_code": "true", "key": self.key},
                                   timeout=60)
            if img.status_code != 200 or not img.headers.get("Content-Type", "").startswith("image/"):
                continue
            rel = f"images/{name_prefix}_google_{len(cands) + 1}.jpg"
            atomic_write_bytes(out_dir / rel, img.content)
            self.images += 1
            cands.append(candidate(meta, rel, dist, heading, self.fov, self.pitch))
        return cands
