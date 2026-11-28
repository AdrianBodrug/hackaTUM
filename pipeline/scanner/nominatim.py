"""Resolve a human-readable region name to its boundary polygon via Nominatim.

Nominatim usage policy: max 1 request/second, identifying User-Agent, no bulk geocoding.
This is only called from the admin seeding CLI, never from the public API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests
from shapely.geometry.base import BaseGeometry

from .tiles import geometry_from_geojson

USER_AGENT = "wheelmap-mission-control-scanner/1.0 (hackathon research; admin region seeding)"


@dataclass
class Region:
    name: str
    display_name: str
    osm_type: str
    osm_id: int
    geometry: BaseGeometry


def resolve_region(
    query: str, session: requests.Session, url: str, email: str = "", timeout_s: float = 30
) -> Region:
    """First Nominatim hit for ``query`` that has an area (Polygon/MultiPolygon) boundary."""
    params: dict[str, Any] = {
        "q": query, "format": "jsonv2", "polygon_geojson": 1, "limit": 5,
        "polygon_threshold": 0.0001,  # ~10 m simplification: plenty for z16 tiling, much smaller payload
    }
    if email:
        params["email"] = email
    resp = session.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=timeout_s)
    resp.raise_for_status()
    results = resp.json()
    for r in results:
        gj = r.get("geojson") or {}
        if gj.get("type") in ("Polygon", "MultiPolygon"):
            return Region(
                name=query,
                display_name=r.get("display_name", query),
                osm_type=r.get("osm_type", "?"),
                osm_id=int(r.get("osm_id", 0)),
                geometry=geometry_from_geojson(gj),
            )
    found = ", ".join(f"{r.get('display_name')} ({(r.get('geojson') or {}).get('type')})" for r in results) or "nothing"
    raise LookupError(f"no area boundary found for {query!r}; Nominatim returned: {found}")
