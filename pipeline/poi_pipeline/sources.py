"""All configured street-level image providers behind one interface.

* Mapillary  - primary (errors propagate). Flat + 360° images.
* Panoramax  - secondary, open meta-catalogue, no token.
* KartaView  - secondary, nearly empty around Munich: off by default.
* Wikimedia Commons - only for civic places (town halls, libraries, ...), matched by name.

Secondary providers never fail a scan: their errors are logged and counted.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable
from datetime import datetime

import requests

from .config import Settings
from .http import JsonCache
from .kartaview import KartaViewClient
from .mapillary import MapillaryClient
from .models import MapillaryImage, Poi
from .panoramax import PanoramaxClient
from .wikimedia import WikimediaClient

log = logging.getLogger(__name__)


class ImageSources:
    def __init__(self, settings: Settings, session: requests.Session, cache: JsonCache) -> None:
        providers = settings.provider_list
        if not providers:
            raise ValueError("IMAGE_PROVIDERS is empty")
        t = settings.http_timeout_s
        self.settings = settings
        self.mapillary = (MapillaryClient(settings.mapillary_access_token, session, cache, t, settings.image_size)
                          if "mapillary" in providers else None)
        self.panoramax = (PanoramaxClient(session, cache, t, settings.panoramax_url, settings.image_size)
                          if "panoramax" in providers else None)
        self.kartaview = KartaViewClient(session, cache, t) if "kartaview" in providers else None
        self.wikimedia = (WikimediaClient(session, cache, t, settings.wikimedia_max_distance_m)
                          if "wikimedia" in providers else None)
        self.failures: Counter[str] = Counter()

    @property
    def names(self) -> list[str]:
        return [n for n in ("mapillary", "panoramax", "kartaview", "wikimedia") if getattr(self, n) is not None]

    @property
    def secondary_failures(self) -> int:
        return sum(self.failures.values())

    def check(self) -> None:
        """Fail fast on a bad Mapillary token."""
        if self.mapillary is not None:
            self.mapillary.check_token()

    def near(self, lat: float, lon: float, radius_m: float, poi: Poi | None = None) -> list[MapillaryImage]:
        """Street imagery around a point, plus Commons photos when ``poi`` is a civic place."""
        out: list[MapillaryImage] = []
        if self.mapillary is not None:
            out += self.mapillary.images_near(lat, lon, radius_m)
        if self.panoramax is not None:
            out += self._secondary("panoramax", lambda: self.panoramax.images_near(lat, lon, radius_m))
        if self.kartaview is not None:
            out += self._secondary("kartaview", lambda: self.kartaview.images_near(lat, lon, radius_m))
        if poi is not None:
            out += self.for_poi(poi)
        return out

    def in_bbox(
        self, west: float, south: float, east: float, north: float, start_captured_at: datetime | None = None
    ) -> list[MapillaryImage]:
        """Street imagery for a whole tile (scanner). Commons is per place: see ``for_poi``."""
        out: list[MapillaryImage] = []
        if self.mapillary is not None:
            out += self.mapillary.images_in_bbox(west, south, east, north, start_captured_at=start_captured_at)
        if self.panoramax is not None:
            out += self._secondary("panoramax", lambda: self.panoramax.images_in_bbox(
                west, south, east, north, start_captured_at=start_captured_at))
        if self.kartaview is not None:
            out += self._secondary("kartaview", lambda: self.kartaview.images_in_bbox(
                west, south, east, north, start_captured_at=start_captured_at))
        return out

    def for_poi(self, poi: Poi) -> list[MapillaryImage]:
        """Place-specific sources: Wikimedia Commons for civic categories."""
        if self.wikimedia is None or poi.category not in self.settings.civic_set:
            return []
        return self._secondary("wikimedia", lambda: self.wikimedia.images_for(poi))

    def fresh_url(self, image: MapillaryImage, full: bool = False) -> str | None:
        """Signed Mapillary URLs expire; other providers' URLs are stable."""
        if image.provider == "mapillary" and self.mapillary is not None:
            return self.mapillary.fresh_thumb_url(image.image_id, "thumb_original_url" if full else None)
        return None

    def _secondary(self, name: str, fetch: Callable[[], list[MapillaryImage]]) -> list[MapillaryImage]:
        try:
            return fetch()
        except (requests.RequestException, ValueError, KeyError) as exc:
            self.failures[name] += 1
            log.warning("%s request failed, continuing without it: %s", name, exc)
            return []
