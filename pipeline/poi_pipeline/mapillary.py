"""Step 2: query the Mapillary Graph API v4 for images near a point."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

import requests

from .geo import bbox_around
from .http import JsonCache
from .models import MapillaryImage

log = logging.getLogger(__name__)

GRAPH_URL = "https://graph.mapillary.com"
CORE_FIELDS = (
    "id", "computed_geometry", "computed_compass_angle", "captured_at", "thumb_1024_url", "is_pano",
)
# Extra fields that help ranking/attribution. If the API rejects them we fall back to CORE_FIELDS.
EXTRA_FIELDS = ("geometry", "compass_angle", "sequence", "creator", "quality_score")
MAX_LIMIT = 2000  # Graph API maximum per request


class MapillaryAuthError(RuntimeError):
    pass


class MapillaryClient:
    """Thin, thread-safe wrapper around ``GET /images?bbox=...`` with response caching."""

    def __init__(self, token: str, session: requests.Session, cache: JsonCache, timeout_s: float) -> None:
        if not token:
            raise MapillaryAuthError("MAPILLARY_ACCESS_TOKEN is not set (see .env.example)")
        self._session = session
        self._cache = cache
        self._timeout = timeout_s
        # Token goes in a header so it never appears in URLs, logs or cache keys.
        self._headers = {"Authorization": f"OAuth {token}"}
        self._fields: tuple[str, ...] = CORE_FIELDS + EXTRA_FIELDS
        self._lock = threading.Lock()

    def check_token(self) -> None:
        """Fail fast on a bad token (one tiny request) before the slow Overpass step."""
        resp = self._session.get(
            f"{GRAPH_URL}/images", params={"bbox": "11.5750,48.1370,11.5751,48.1371", "fields": "id", "limit": 1},
            headers=self._headers, timeout=self._timeout,
        )
        if resp.status_code in (401, 403):
            raise MapillaryAuthError(f"Mapillary rejected the token (HTTP {resp.status_code}): {resp.text[:200]}")

    def images_near(self, lat: float, lon: float, radius_m: float) -> list[MapillaryImage]:
        """All images inside a square bbox of half-width ``radius_m`` around (lat, lon)."""
        min_lon, min_lat, max_lon, max_lat = bbox_around(lat, lon, radius_m)
        bbox = f"{min_lon:.7f},{min_lat:.7f},{max_lon:.7f},{max_lat:.7f}"
        key = self._cache.make_key("images", bbox, sorted(self._fields))
        raw = self._cache.get("mapillary", key)
        if raw is None:
            raw = self._fetch(bbox)
            self._cache.set("mapillary", key, raw)
        return [img for img in (parse_image(r) for r in raw.get("data", [])) if img is not None]

    def _fetch(self, bbox: str) -> dict[str, Any]:
        params = {"bbox": bbox, "fields": ",".join(self._fields), "limit": MAX_LIMIT}
        resp = self._session.get(f"{GRAPH_URL}/images", params=params, headers=self._headers, timeout=self._timeout)
        if resp.status_code in (401, 403):
            raise MapillaryAuthError(f"Mapillary rejected the token (HTTP {resp.status_code}): {resp.text[:200]}")
        if resp.status_code == 400 and self._fields != CORE_FIELDS:
            with self._lock:
                if self._fields != CORE_FIELDS:
                    log.warning("Mapillary rejected optional fields (%s); retrying with core fields only",
                                resp.text[:200])
                    self._fields = CORE_FIELDS
            return self._fetch(bbox)
        resp.raise_for_status()
        return resp.json()

    def fresh_thumb_url(self, image_id: str) -> str | None:
        """Thumbnail URLs are signed and expire; fetch a fresh one (bypasses the cache)."""
        resp = self._session.get(
            f"{GRAPH_URL}/{image_id}", params={"fields": "thumb_1024_url"},
            headers=self._headers, timeout=self._timeout,
        )
        if resp.status_code != 200:
            return None
        return resp.json().get("thumb_1024_url")


def _point(geom: Any) -> tuple[float, float] | None:
    if isinstance(geom, dict) and geom.get("type") == "Point":
        coords = geom.get("coordinates") or []
        if len(coords) >= 2:
            return float(coords[1]), float(coords[0])
    return None


def _timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)  # Mapillary uses epoch ms
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_image(raw: dict[str, Any]) -> MapillaryImage | None:
    """Normalise one Graph API record. Prefers SfM-corrected geometry/heading over raw GPS/compass."""
    computed = _point(raw.get("computed_geometry"))
    pos = computed or _point(raw.get("geometry"))
    if pos is None or raw.get("id") is None:
        return None

    is_pano = bool(raw.get("is_pano"))
    if raw.get("computed_compass_angle") is not None:
        angle, source = float(raw["computed_compass_angle"]), "computed_compass_angle"
    elif raw.get("compass_angle") is not None:
        angle, source = float(raw["compass_angle"]), "compass_angle"
    else:
        angle, source = None, None

    creator = raw.get("creator")
    sequence = raw.get("sequence")
    return MapillaryImage(
        image_id=str(raw["id"]),
        lat=pos[0],
        lon=pos[1],
        compass_angle=angle % 360 if angle is not None else None,
        angle_source=source,
        captured_at=_timestamp(raw.get("captured_at")),
        thumb_1024_url=raw.get("thumb_1024_url"),
        is_pano=is_pano,
        sequence_id=(sequence.get("id") if isinstance(sequence, dict) else sequence),
        creator_username=creator.get("username") if isinstance(creator, dict) else None,
        quality_score=raw.get("quality_score"),
        used_computed_geometry=computed is not None,
    )
