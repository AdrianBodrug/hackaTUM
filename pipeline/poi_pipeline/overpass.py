"""Step 1: fetch unrated POIs (no ``wheelchair`` tag) from the Overpass API.

Optionally also fetches OSM ``entrance=*`` nodes and the buildings they sit on, so the camera
filter can aim at the door rather than the POI's centroid (see the main README, "What we learned": the OSM point
is often not the door).
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from .config import BBox, Settings
from .geo import haversine_m, point_in_polygon
from .http import JsonCache
from .models import Poi

log = logging.getLogger(__name__)

# entrance=* values that a visitor would not use.
EXCLUDED_ENTRANCES = {"emergency", "exit", "service", "garage", "no", "fire_exit"}
# Lower is better.
ENTRANCE_RANK = {"main": 0, "shop": 1, "yes": 1, "secondary": 2, "staircase": 2, "home": 3}
DEFAULT_ENTRANCE_RANK = 2
# For node POIs, every rank step costs this many metres when choosing the nearest entrance.
RANK_PENALTY_M = 5.0
# Wheelmap's traffic-light values; anything else (e.g. "designated", typos) is not usable ground truth.
RATINGS = ("yes", "limited", "no")
# Never treated as places to rate, even with AMENITY_TYPES=* (they are context, e.g. disabled parking).
NON_POI_AMENITIES = {"parking", "parking_space", "parking_entrance", "bench", "waste_basket", "bicycle_parking"}


class OverpassError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------
# Query building
# --------------------------------------------------------------------------------------


def build_poi_query(
    bbox: BBox, amenities: list[str] | None, include_shops: bool, timeout_s: int, mode: str = "unrated"
) -> str:
    """Overpass QL for amenities/shops. ``out center`` gives ways and relations a point.

    ``mode="unrated"`` selects places without a wheelchair tag; ``mode="rated"`` selects places with
    wheelchair=yes|limited|no (ground truth for evaluating the VLM).
    """
    b = bbox.overpass()
    if amenities is None:
        amenity_filter = '["amenity"]'
    else:
        alternatives = "|".join(sorted(set(amenities)))
        amenity_filter = f'["amenity"~"^({alternatives})$"]'
    wc = '[!"wheelchair"]' if mode == "unrated" else f'["wheelchair"~"^({"|".join(RATINGS)})$"]'
    lines = [f"  nwr{amenity_filter}{wc}({b});"]
    if include_shops:
        lines.append(f'  nwr["shop"]{wc}({b});')
    body = "\n".join(lines)
    return f"[out:json][timeout:{timeout_s}];\n(\n{body}\n);\nout center;\n"


def build_entrance_query(bbox: BBox, timeout_s: int) -> str:
    """Entrance nodes in the bbox plus the building outlines they belong to (with geometry)."""
    b = bbox.overpass()
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        f'node["entrance"]({b})->.e;\n'
        ".e out;\n"
        'way(bn.e)["building"]->.b;\n'
        ".b out geom;\n"
    )


# --------------------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------------------


def run_query(query: str, session: requests.Session, cache: JsonCache, settings: Settings) -> dict[str, Any]:
    """POST a query to the first Overpass endpoint that answers; cache the raw JSON."""
    key = cache.make_key("overpass", query)
    cached = cache.get("overpass", key)
    if cached is not None:
        log.info("overpass: using cached response (%d elements)", len(cached.get("elements", [])))
        return cached

    last_error: Exception | None = None
    for url in settings.overpass_url_list:
        try:
            log.info("overpass: querying %s", url)
            resp = session.post(url, data={"data": query}, timeout=settings.overpass_timeout_s + 30)
            if resp.status_code != 200:
                raise OverpassError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            remark = data.get("remark", "")
            if "runtime error" in remark.lower():
                # Overpass reports query timeouts / memory errors with HTTP 200 + a remark.
                raise OverpassError(f"Overpass runtime error: {remark}")
            if remark:
                log.warning("overpass remark: %s", remark)
            cache.set("overpass", key, data)
            return data
        except (requests.RequestException, OverpassError, json.JSONDecodeError) as exc:
            log.warning("overpass: %s failed: %s", url, exc)
            last_error = exc
    raise OverpassError(f"all Overpass endpoints failed; last error: {last_error}")


# --------------------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------------------


def _category(tags: dict[str, str], amenities: list[str] | None) -> tuple[str, str] | None:
    amenity = tags.get("amenity")
    if amenity and (amenities is None or amenity in amenities):
        return "amenity", amenity
    if tags.get("shop"):
        return "shop", tags["shop"]
    return None


def parse_pois(data: dict[str, Any], amenities: list[str] | None, mode: str = "unrated") -> list[Poi]:
    """Turn Overpass elements into ``Poi`` objects (deduplicated, entrance-tagged nodes noted).

    ``mode``: "unrated" keeps places without wheelchair=*, "rated" keeps yes/limited/no only,
    "all" keeps both and records whatever wheelchair value is present.
    """
    pois: dict[tuple[str, int], Poi] = {}
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        rating = tags.get("wheelchair")
        if mode == "unrated" and rating is not None:
            continue
        if mode == "rated" and rating not in RATINGS:
            continue
        cat = _category(tags, amenities)
        if cat is None or cat[1] in NON_POI_AMENITIES:
            continue
        if el["type"] == "node":
            lat, lon = el.get("lat"), el.get("lon")
        else:
            center = el.get("center") or {}
            lat, lon = center.get("lat"), center.get("lon")
        if lat is None or lon is None:
            continue
        poi = Poi(
            osm_id=el["id"],
            osm_type=el["type"],
            name=(tags.get("name") or "").strip() or "Unnamed",
            category_key=cat[0],
            category=cat[1],
            lat=lat,
            lon=lon,
            target_lat=lat,
            target_lon=lon,
            way_node_ids=el.get("nodes", []) if el["type"] == "way" else [],
            wheelchair=rating if mode != "unrated" else None,
        )
        # A shop mapped directly as the door node: it already is the entrance.
        if el["type"] == "node" and tags.get("entrance") and tags["entrance"] not in EXCLUDED_ENTRANCES:
            poi.target_source = "entrance"
            poi.entrance_node_id = el["id"]
            poi.entrance_type = tags["entrance"]
        pois[(el["type"], el["id"])] = poi
    return list(pois.values())


def load_pois_from_geojson(
    path: Path, bbox: BBox, amenities: list[str] | None, mode: str = "unrated"
) -> list[Poi]:
    """Offline alternative to Overpass: an overpass-turbo GeoJSON export.

    Use data/osm/unrated.geojson with mode "unrated", or data/osm/rated.geojson with mode "rated".
    """
    fc = json.loads(path.read_text(encoding="utf-8"))
    elements = []
    for f in fc.get("features", []):
        geom = f.get("geometry") or {}
        if geom.get("type") != "Point":
            continue
        props = dict(f.get("properties") or {})
        osm_ref = props.pop("@id", None) or f.get("id", "")
        if "/" not in osm_ref:
            continue
        osm_type, osm_id = osm_ref.split("/", 1)
        lon, lat = geom["coordinates"][:2]
        if not bbox.contains(lat, lon):
            continue
        tags = {k: v for k, v in props.items() if not k.startswith("@")}
        el: dict[str, Any] = {"type": osm_type, "id": int(osm_id), "tags": tags}
        if osm_type == "node":
            el.update(lat=lat, lon=lon)
        else:
            el["center"] = {"lat": lat, "lon": lon}
        elements.append(el)
    return parse_pois({"elements": elements}, amenities, mode)


# --------------------------------------------------------------------------------------
# Entrance matching
# --------------------------------------------------------------------------------------


@dataclass
class Entrance:
    node_id: int
    lat: float
    lon: float
    kind: str

    @property
    def rank(self) -> int:
        return ENTRANCE_RANK.get(self.kind, DEFAULT_ENTRANCE_RANK)


@dataclass
class Building:
    way_id: int
    ring: list[tuple[float, float]]  # (lat, lon)
    node_ids: list[int]
    bounds: tuple[float, float, float, float]  # min_lat, min_lon, max_lat, max_lon


@dataclass
class EntranceIndex:
    """Entrances + the buildings they lie on, with a coarse grid index for point-in-building lookups."""

    entrances: dict[int, Entrance] = field(default_factory=dict)
    buildings: list[Building] = field(default_factory=list)
    cell_deg: float = 0.001  # ~110 m x ~75 m at Munich's latitude
    _grid: dict[tuple[int, int], list[int]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def from_overpass(cls, data: dict[str, Any]) -> "EntranceIndex":
        idx = cls()
        for el in data.get("elements", []):
            if el["type"] == "node":
                kind = (el.get("tags") or {}).get("entrance", "yes")
                if kind in EXCLUDED_ENTRANCES:
                    continue
                idx.entrances[el["id"]] = Entrance(el["id"], el["lat"], el["lon"], kind)
            elif el["type"] == "way" and el.get("geometry"):
                ring = [(p["lat"], p["lon"]) for p in el["geometry"] if p]
                if len(ring) < 3:
                    continue
                lats, lons = [p[0] for p in ring], [p[1] for p in ring]
                b = Building(el["id"], ring, el.get("nodes", []), (min(lats), min(lons), max(lats), max(lons)))
                idx._add_building(b)
        return idx

    def _cell(self, lat: float, lon: float) -> tuple[int, int]:
        return int(lat // self.cell_deg), int(lon // self.cell_deg)

    def _add_building(self, b: Building) -> None:
        i = len(self.buildings)
        self.buildings.append(b)
        (c0, r0), (c1, r1) = self._cell(b.bounds[0], b.bounds[1]), self._cell(b.bounds[2], b.bounds[3])
        for ci in range(c0, c1 + 1):
            for ri in range(r0, r1 + 1):
                self._grid[(ci, ri)].append(i)

    def buildings_containing(self, lat: float, lon: float) -> list[Building]:
        out = []
        for i in self._grid.get(self._cell(lat, lon), []):
            b = self.buildings[i]
            if b.bounds[0] <= lat <= b.bounds[2] and b.bounds[1] <= lon <= b.bounds[3]:
                if point_in_polygon(lat, lon, b.ring):
                    out.append(b)
        return out

    def entrances_on(self, node_ids: list[int]) -> list[Entrance]:
        seen: set[int] = set()
        out = []
        for nid in node_ids:
            if nid in self.entrances and nid not in seen:
                seen.add(nid)
                out.append(self.entrances[nid])
        return out


def choose_entrance(poi: Poi, index: EntranceIndex, max_offset_m: float) -> Entrance | None:
    """Pick the door a visitor of ``poi`` most likely uses, or ``None`` if we cannot tell.

    * way POI (usually the building itself): entrances on its outline, best ``entrance=*`` value first.
    * node POI (a shop inside a larger building): entrances on the containing building, nearest first,
      because a shop node is usually mapped close to its own door; ``main`` gets a small bonus.
    """
    if poi.osm_type == "way":
        candidates = index.entrances_on(poi.way_node_ids)
        if not candidates:
            for b in index.buildings_containing(poi.lat, poi.lon):
                candidates.extend(index.entrances_on(b.node_ids))
        if not candidates:
            return None
        return min(candidates, key=lambda e: (e.rank, haversine_m(poi.lat, poi.lon, e.lat, e.lon)))

    candidates = []
    for b in index.buildings_containing(poi.lat, poi.lon):
        candidates.extend(index.entrances_on(b.node_ids))
    scored = [(haversine_m(poi.lat, poi.lon, e.lat, e.lon), e) for e in candidates]
    scored = [(d, e) for d, e in scored if d <= max_offset_m]
    if not scored:
        return None
    return min(scored, key=lambda de: de[0] + RANK_PENALTY_M * de[1].rank)[1]


def attach_entrances(pois: list[Poi], index: EntranceIndex, max_offset_m: float) -> int:
    """Set each POI's target point to its chosen entrance. Returns how many POIs got one."""
    n = 0
    for poi in pois:
        if poi.target_source == "entrance":
            n += 1
            continue
        e = choose_entrance(poi, index, max_offset_m)
        if e is None:
            continue
        poi.target_lat, poi.target_lon = e.lat, e.lon
        poi.target_source = "entrance"
        poi.entrance_node_id = e.node_id
        poi.entrance_type = e.kind
        n += 1
    return n


# --------------------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------------------


def fetch_pois(
    settings: Settings,
    session: requests.Session,
    cache: JsonCache,
    geojson_path: Path | None = None,
) -> list[Poi]:
    """Fetch unrated POIs in ``settings.bbox`` and (optionally) aim each one at its entrance."""
    bbox = settings.bbox
    amenities = settings.amenity_list
    if geojson_path is not None:
        pois = load_pois_from_geojson(geojson_path, bbox, amenities, settings.poi_mode)
        log.info("loaded %d %s POIs from %s", len(pois), settings.poi_mode, geojson_path)
    else:
        query = build_poi_query(
            bbox, amenities, settings.include_shops, settings.overpass_timeout_s, settings.poi_mode
        )
        pois = parse_pois(run_query(query, session, cache, settings), amenities, settings.poi_mode)
        log.info("overpass: %d %s POIs in bbox %s", len(pois), settings.poi_mode, bbox.overpass())

    if settings.use_osm_entrances and pois:
        try:
            data = run_query(build_entrance_query(bbox, settings.overpass_timeout_s), session, cache, settings)
            index = EntranceIndex.from_overpass(data)
            n = attach_entrances(pois, index, settings.entrance_max_offset_meters)
            log.info(
                "entrances: %d entrance nodes, %d buildings; %d/%d POIs aimed at an entrance",
                len(index.entrances), len(index.buildings), n, len(pois),
            )
        except OverpassError as exc:
            log.warning("entrance lookup failed, falling back to POI coordinates: %s", exc)
    return pois
