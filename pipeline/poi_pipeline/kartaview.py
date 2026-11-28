"""KartaView (formerly OpenStreetCam): CC-BY-SA 4.0 street imagery, no token for reading.

The old host api.openstreetcam.org no longer answers; api.kartaview.org does. Coverage around
Munich is tiny and old (2 photos within 300 m of Marienplatz, both 2016, on 28 Nov 2026), so the
provider is off by default; enable with IMAGE_PROVIDERS=mapillary,panoramax,kartaview.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any

import requests

from .geo import EARTH_RADIUS_M
from .http import JsonCache
from .models import MapillaryImage

log = logging.getLogger(__name__)

API = "https://api.kartaview.org/2.0/photo/"
PAGE = 100
MAX_PAGES = 10


class KartaViewClient:
    def __init__(self, session: requests.Session, cache: JsonCache, timeout_s: float) -> None:
        self._session = session
        self._cache = cache
        self._timeout = timeout_s

    def images_near(self, lat: float, lon: float, radius_m: float) -> list[MapillaryImage]:
        params = {"lat": f"{lat:.7f}", "lng": f"{lon:.7f}", "radius": int(math.ceil(radius_m))}
        key = self._cache.make_key("kartaview", params)
        rows = self._cache.get("kartaview", key)
        if rows is None:
            rows = self._fetch(params)
            self._cache.set("kartaview", key, rows)
        return [img for img in (parse_photo(r) for r in rows) if img is not None]

    def images_in_bbox(
        self, west: float, south: float, east: float, north: float, start_captured_at: datetime | None = None
    ) -> list[MapillaryImage]:
        """The API searches by radius: use the circle around the bbox, then clip to the bbox."""
        lat, lon = (south + north) / 2, (west + east) / 2
        half_diag = math.hypot(
            math.radians(north - south) / 2 * EARTH_RADIUS_M,
            math.radians(east - west) / 2 * EARTH_RADIUS_M * math.cos(math.radians(lat)),
        )
        out = [i for i in self.images_near(lat, lon, half_diag) if south <= i.lat <= north and west <= i.lon <= east]
        if start_captured_at is not None:
            out = [i for i in out if i.captured_at is None or i.captured_at >= start_captured_at]
        return out

    def _fetch(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            resp = self._session.get(API, params={**params, "page": page, "itemsPerPage": PAGE}, timeout=self._timeout)
            resp.raise_for_status()
            result = resp.json().get("result") or {}
            rows.extend(result.get("data") or [])
            if not result.get("hasMoreData"):
                break
        return rows


def _float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_photo(r: dict[str, Any]) -> MapillaryImage | None:
    lat, lon = _float(r.get("lat")), _float(r.get("lng"))
    url = r.get("fileurlProc") or r.get("imageProcUrl")
    if lat is None or lon is None or not r.get("id") or not url:
        return None
    heading = _float(r.get("heading"))
    try:
        captured = datetime.strptime(str(r.get("shotDate"))[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        captured = None
    user = r.get("user")
    seq, idx = r.get("sequenceId"), r.get("sequenceIndex")
    return MapillaryImage(
        image_id=f"kv{r['id']}",
        lat=lat, lon=lon,
        compass_angle=heading % 360 if heading is not None else None,
        angle_source="compass_angle" if heading is not None else None,
        captured_at=captured,
        thumb_1024_url=url,
        full_url=url,
        is_pano=str(r.get("projection", "")).upper() in {"SPHERE", "EQUIRECTANGULAR"},
        sequence_id=f"kv{seq}" if seq else None,
        creator_username=(user.get("username") if isinstance(user, dict) else None),
        used_computed_geometry=False,
        provider="kartaview",
        page_url=f"https://kartaview.org/details/{seq}/{idx}" if seq is not None and idx is not None else None,
        license="CC-BY-SA 4.0",
    )
