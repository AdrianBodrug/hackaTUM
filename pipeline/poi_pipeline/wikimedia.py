"""Wikimedia Commons: geotagged photos of public/civic buildings (town halls, libraries, ...).

Commons photos are taken on purpose, often front-on, but they carry no reliable camera heading and
are often taken from across the square. So instead of the heading test we require that the file
title or description names the place, within a larger radius: two distinctive words of the POI name
when it has two or more (one word alone matched e.g. "Gasteig" church for "Stadtbibliothek Am Gasteig").
Only freely licensed files (CC0, public domain, CC BY, CC BY-SA) are used.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timezone
from typing import Any

import requests

from .http import JsonCache
from .models import MapillaryImage, Poi

log = logging.getLogger(__name__)

API = "https://commons.wikimedia.org/w/api.php"
ALLOWED_LICENSE = re.compile(r"^(cc0|public domain|pd|cc by(-sa)? [\d.]+( [a-z]+)?)$", re.I)
# Words too generic to identify a place on their own.
INTERIOR = re.compile(
    r"\b(innen\w*|interior|inside|indoor|saal|sitzungssaal|festsaal|prunksaal|foyer|lobby|treppenhaus|"
    r"stairwell|staircase|decke|ceiling|gewölbe|lesesaal|reading room|flur|corridor|aula)\b",
    re.IGNORECASE,
)
STOPWORDS = {
    "der", "die", "das", "und", "the", "of", "bei", "für", "fur", "von", "am", "im", "an", "zum", "zur",
    "münchen", "munchen", "munich", "münchner", "munchner", "garching", "stadt", "städtische", "stadtische", "gemeinde", "markt",
    "haus", "platz", "strasse", "straße", "unnamed",
}
PHOTO_MIME = {"image/jpeg", "image/png", "image/webp", "image/tiff"}


def name_tokens(name: str) -> set[str]:
    words = re.findall(r"[\wäöüß]+", name.lower())
    return {w for w in words if len(w) >= 5 and w not in STOPWORDS}


class WikimediaClient:
    def __init__(self, session: requests.Session, cache: JsonCache, timeout_s: float, max_distance_m: float,
                 thumb_px: int = 2048) -> None:
        self._session = session
        self._cache = cache
        self._timeout = timeout_s
        self.max_distance_m = max_distance_m
        self._thumb_px = thumb_px

    def images_for(self, poi: Poi) -> list[MapillaryImage]:
        tokens = name_tokens(poi.name)
        if not tokens:
            return []  # "Unnamed" or only generic words: nothing to match a photo against
        key = self._cache.make_key("commons", round(poi.target_lat, 6), round(poi.target_lon, 6), self.max_distance_m)
        files = self._cache.get("wikimedia", key)
        if files is None:
            files = self._fetch(poi.target_lat, poi.target_lon)
            self._cache.set("wikimedia", key, files)
        out = []
        need = min(2, len(tokens))
        for f in files:
            text = f"{f.get('title', '')} {f.get('description', '')}".lower()
            if INTERIOR.search(text):
                continue  # we need the entrance from the street, not the inside of the building
            if sum(t in text for t in tokens) >= need:
                img = parse_file(f)
                if img is not None:
                    out.append(img)
        return out

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        resp = self._session.get(API, params={**params, "format": "json", "formatversion": 2}, timeout=self._timeout)
        resp.raise_for_status()
        return resp.json()

    def _fetch(self, lat: float, lon: float) -> list[dict[str, Any]]:
        geo = self._get({"action": "query", "list": "geosearch", "gscoord": f"{lat}|{lon}",
                         "gsradius": int(max(10, self.max_distance_m)), "gsnamespace": 6, "gslimit": 50})
        hits = geo.get("query", {}).get("geosearch", [])
        if not hits:
            return []
        info = self._get({"action": "query", "prop": "imageinfo", "titles": "|".join(h["title"] for h in hits),
                          "iiprop": "url|mime|extmetadata", "iiurlwidth": self._thumb_px})
        by_title = {p["title"]: p for p in info.get("query", {}).get("pages", [])}
        out = []
        for h in hits:
            ii = (by_title.get(h["title"], {}).get("imageinfo") or [{}])[0]
            meta = ii.get("extmetadata") or {}
            val = lambda k: html.unescape(re.sub(r"<[^>]+>", "", str((meta.get(k) or {}).get("value", "")))).strip()  # noqa: E731
            out.append({
                "title": h["title"], "lat": h["lat"], "lon": h["lon"], "mime": ii.get("mime"),
                "thumb": ii.get("thumburl") or ii.get("url"), "page": ii.get("descriptionurl"),
                "license": val("LicenseShortName"), "artist": val("Artist"),
                "description": val("ImageDescription")[:500], "date": val("DateTimeOriginal"),
            })
        return out


def parse_file(f: dict[str, Any]) -> MapillaryImage | None:
    if f.get("mime") not in PHOTO_MIME or not f.get("thumb"):
        return None
    lic = f.get("license") or ""
    if not ALLOWED_LICENSE.match(lic.strip()):
        return None
    captured = None
    m = re.match(r"(\d{4})[-:](\d{2})[-:](\d{2})", f.get("date") or "")
    if m:
        try:
            captured = datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=timezone.utc)
        except ValueError:
            captured = None
    return MapillaryImage(
        image_id="wm" + re.sub(r"[^\w.-]+", "_", f["title"].removeprefix("File:"))[:80],
        lat=float(f["lat"]), lon=float(f["lon"]),
        compass_angle=None, angle_source=None,
        captured_at=captured,
        thumb_1024_url=f["thumb"], full_url=f["thumb"],
        is_pano=False,
        sequence_id=f"wm:{f['title']}",  # every Commons file is its own "sequence"
        creator_username=(f.get("artist") or None) and f["artist"][:120],
        used_computed_geometry=False,
        provider="wikimedia",
        page_url=f.get("page"),
        license=lic,
    )
