"""Slippy Map tile helpers (mercantile + shapely)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import mercantile
from shapely.geometry import box, shape
from shapely.geometry.base import BaseGeometry
from shapely.prepared import prep

from poi_pipeline.geo import bbox_around


@dataclass(frozen=True, slots=True)
class Tile:
    z: int
    x: int
    y: int

    @property
    def bounds(self) -> mercantile.LngLatBbox:
        """(west, south, east, north) in degrees."""
        return mercantile.bounds(self.x, self.y, self.z)

    def wkt(self) -> str:
        w, s, e, n = self.bounds
        return f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))"

    def contains(self, lat: float, lon: float) -> bool:
        """Exact ownership test: every point belongs to exactly one tile at this zoom."""
        t = mercantile.tile(lon, lat, self.z)
        return (t.x, t.y) == (self.x, self.y)

    def buffered_bounds(self, margin_m: float) -> tuple[float, float, float, float]:
        """(west, south, east, north) grown by ``margin_m`` on every side."""
        w, s, e, n = self.bounds
        dlon_w, dlat_s, _, _ = bbox_around(s, w, margin_m)
        _, _, dlon_e, dlat_n = bbox_around(n, e, margin_m)
        return dlon_w, dlat_s, dlon_e, dlat_n

    def __str__(self) -> str:
        return f"{self.z}/{self.x}/{self.y}"


def tiles_for_bbox(south: float, west: float, north: float, east: float, zoom: int) -> list[Tile]:
    """All tiles at ``zoom`` intersecting the bbox."""
    if not (south < north and west < east):
        raise ValueError("bbox must satisfy south < north and west < east")
    return [Tile(t.z, t.x, t.y) for t in mercantile.tiles(west, south, east, north, zooms=zoom)]


def count_tiles_for_bbox(south: float, west: float, north: float, east: float, zoom: int) -> int:
    """Tile count without materialising them (cheap guard for huge viewports)."""
    ul = mercantile.tile(west, north, zoom)
    lr = mercantile.tile(east, south, zoom)
    return (lr.x - ul.x + 1) * (lr.y - ul.y + 1)


def tiles_for_geometry(geom: BaseGeometry, zoom: int) -> Iterator[Tile]:
    """Tiles at ``zoom`` whose square intersects ``geom`` (Polygon / MultiPolygon, lon/lat)."""
    prepared = prep(geom)
    west, south, east, north = geom.bounds
    for t in mercantile.tiles(west, south, east, north, zooms=zoom):
        w, s, e, n = mercantile.bounds(t)
        if prepared.intersects(box(w, s, e, n)):
            yield Tile(t.z, t.x, t.y)


def geometry_from_geojson(geojson: dict[str, Any]) -> BaseGeometry:
    geom = shape(geojson)
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError(f"expected a Polygon or MultiPolygon, got {geom.geom_type}")
    return geom if geom.is_valid else geom.buffer(0)
