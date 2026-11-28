"""Panoramax (https://panoramax.xyz): open street-level imagery, federated, no token needed.

Run by OpenStreetMap France and IGN; photos are CC-BY-SA 4.0 or Etalab 2.0, both usable for OSM.
The meta-catalogue API (STAC) searches every instance at once. Coverage in Munich is far
smaller than Mapillary's, but images are often higher resolution, and it is the natural place
for volunteers to upload door photos that the pipeline then picks up automatically.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import requests

from .geo import bbox_around
from .http import JsonCache
from .models import MapillaryImage

log = logging.getLogger(__name__)

PAGE_LIMIT = 1000
MAX_PAGES = 10
ASSET_FOR_SIZE = {"1024": "sd", "2048": "sd", "original": "hd"}  # sd is 2048 px wide
LICENSES = {"cc-by-sa-4.0": "CC-BY-SA 4.0", "etalab-2.0": "Etalab 2.0"}
VIEWER = "https://api.panoramax.xyz/#focus=pic&pic={id}"


class PanoramaxClient:
    """Searches the Panoramax meta-catalogue. Cached like the Mapillary client (pass NoCache to disable)."""

    def __init__(
        self, session: requests.Session, cache: JsonCache, timeout_s: float,
        base_url: str = "https://api.panoramax.xyz/api", image_size: str = "2048",
    ) -> None:
        self._session = session
        self._cache = cache
        self._timeout = timeout_s
        self._base = base_url.rstrip("/")
        self._asset = ASSET_FOR_SIZE[image_size]

    def images_near(self, lat: float, lon: float, radius_m: float) -> list[MapillaryImage]:
        min_lon, min_lat, max_lon, max_lat = bbox_around(lat, lon, radius_m)
        return self.images_in_bbox(min_lon, min_lat, max_lon, max_lat)

    def images_in_bbox(
        self, west: float, south: float, east: float, north: float, start_captured_at: datetime | None = None
    ) -> list[MapillaryImage]:
        bbox = f"{west:.7f},{south:.7f},{east:.7f},{north:.7f}"
        params: dict[str, Any] = {"bbox": bbox, "limit": PAGE_LIMIT}
        if start_captured_at is not None:
            params["datetime"] = start_captured_at.strftime("%Y-%m-%dT%H:%M:%SZ") + "/.."
        key = self._cache.make_key("panoramax", params)
        features = self._cache.get("panoramax", key)
        if features is None:
            features = self._fetch_all(params)
            self._cache.set("panoramax", key, features)
        return [img for img in (parse_feature(f, self._asset) for f in features) if img is not None]

    def _fetch_all(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        url: str | None = f"{self._base}/search"
        features: list[dict[str, Any]] = []
        for _ in range(MAX_PAGES):
            resp = self._session.get(url, params=params, timeout=self._timeout)
            resp.raise_for_status()
            page = resp.json()
            features.extend(page.get("features", []))
            url = next((l["href"] for l in page.get("links", []) if l.get("rel") == "next"), None)
            if not url or len(page.get("features", [])) < PAGE_LIMIT:
                break
            params = {}  # the next link carries its own query string
        return features


def parse_feature(f: dict[str, Any], asset: str = "sd") -> MapillaryImage | None:
    """One STAC item → normalised image. Heading comes from ``view:azimuth`` (may be missing)."""
    geom = f.get("geometry") or {}
    coords = geom.get("coordinates") or []
    if geom.get("type") != "Point" or len(coords) < 2 or not f.get("id"):
        return None
    props = f.get("properties") or {}
    io = props.get("pers:interior_orientation") or {}
    assets = f.get("assets") or {}
    href = (assets.get(asset) or assets.get("sd") or assets.get("hd") or {}).get("href")
    azimuth = props.get("view:azimuth")
    providers = f.get("providers") or props.get("providers") or []
    creator = next((p.get("name") for p in providers if "producer" in (p.get("roles") or [])), None)
    lic = str(props.get("license") or "").lower()
    try:
        captured = datetime.fromisoformat(props["datetime"].replace("Z", "+00:00")) if props.get("datetime") else None
    except ValueError:
        captured = None
    return MapillaryImage(
        image_id=str(f["id"]),
        lat=float(coords[1]),
        lon=float(coords[0]),
        compass_angle=float(azimuth) % 360 if azimuth is not None else None,
        angle_source="compass_angle" if azimuth is not None else None,
        captured_at=captured,
        thumb_1024_url=href,
        full_url=(assets.get("hd") or {}).get("href") or href,
        is_pano=io.get("field_of_view") == 360,
        sequence_id=f.get("collection") or props.get("collection"),
        creator_username=creator,
        used_computed_geometry=False,
        provider="panoramax",
        page_url=VIEWER.format(id=f["id"]),
        license=LICENSES.get(lic, props.get("license")),
    )
