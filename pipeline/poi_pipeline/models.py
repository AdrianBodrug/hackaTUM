"""Pydantic data models shared across pipeline stages."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OsmType = Literal["node", "way", "relation"]
TargetSource = Literal["entrance", "poi"]
AngleSource = Literal["computed_compass_angle", "compass_angle", "panorama"]

MAPILLARY_LICENSE = "CC-BY-SA 4.0"
OSM_ATTRIBUTION = "© OpenStreetMap contributors, ODbL 1.0"


class Poi(BaseModel):
    """An unrated OSM place, plus the point the camera should be looking at."""

    osm_id: int
    osm_type: OsmType
    name: str = "Unnamed"
    category: str
    category_key: Literal["amenity", "shop"]
    lat: float
    lon: float
    # Where we aim the camera filter: an OSM entrance node if we found one, else the POI itself.
    target_lat: float
    target_lon: float
    target_source: TargetSource = "poi"
    entrance_node_id: int | None = None
    entrance_type: str | None = None  # value of entrance=*
    wheelchair: str | None = None  # existing OSM rating (rated mode only): yes | limited | no
    # Node ids of a way POI's outline (used to find entrances on it); not exported.
    way_node_ids: list[int] = Field(default_factory=list, exclude=True)

    @property
    def poi_id(self) -> str:
        return f"{self.osm_type}/{self.osm_id}"

    @property
    def osm_url(self) -> str:
        return f"https://www.openstreetmap.org/{self.osm_type}/{self.osm_id}"


class MapillaryImage(BaseModel):
    """A raw Mapillary image record, normalised."""

    image_id: str
    lat: float
    lon: float
    compass_angle: float | None
    angle_source: AngleSource | None
    captured_at: datetime | None
    thumb_1024_url: str | None
    is_pano: bool = False
    sequence_id: str | None = None
    creator_username: str | None = None
    quality_score: float | None = None
    used_computed_geometry: bool = True


class ScoredImage(BaseModel):
    """A Mapillary image that passed the distance + field-of-view filter."""

    image: MapillaryImage
    distance_meters: float
    target_bearing_degrees: float
    angle_diff_degrees: float
    score: float = 0.0


class Candidate(BaseModel):
    """One image chosen for the VLM, as written to the manifest."""

    image_id: str
    local_image_path: str | None  # relative to the manifest file; None in --dry-run
    distance_meters: float
    angle_diff_degrees: float
    target_bearing_degrees: float  # useful to crop a panorama towards the door
    camera_heading_degrees: float | None
    angle_source: AngleSource | None
    captured_at: datetime | None
    is_pano: bool
    score: float
    sequence_id: str | None
    mapillary_url: str
    creator_username: str | None
    license: str = MAPILLARY_LICENSE
    quality_score: float | None = None


class ManifestEntry(BaseModel):
    """One POI in ``vlm_input_manifest.json``."""

    poi_id: str
    osm_url: str
    name: str
    category: str
    category_key: str
    lat: float
    lon: float
    target_lat: float
    target_lon: float
    target_source: TargetSource
    entrance_node_id: int | None
    entrance_type: str | None
    # The place's existing OSM wheelchair=* value. Set only in rated (evaluation) mode; never show it
    # to the VLM, it is the answer key.
    ground_truth_wheelchair: str | None = None
    candidates: list[Candidate]


class FunnelStats(BaseModel):
    """How many POIs / images survive each stage. Written to run_summary.json."""

    pois_total: int = 0
    pois_targeting_entrance: int = 0
    pois_with_any_image_in_radius: int = 0
    pois_with_facing_image: int = 0
    pois_in_manifest: int = 0
    images_returned_by_api: int = 0
    images_dropped_no_geometry: int = 0
    images_dropped_distance: int = 0
    images_dropped_too_close: int = 0
    images_dropped_no_thumbnail: int = 0
    images_dropped_pano: int = 0
    images_dropped_too_old: int = 0
    images_dropped_no_heading: int = 0
    images_dropped_angle: int = 0
    images_passed_filter: int = 0
    images_selected: int = 0
    images_downloaded: int = 0
    images_already_on_disk: int = 0
    images_download_failed: int = 0
    mapillary_request_failures: int = 0

    def add(self, other: "FunnelStats") -> None:
        for name in type(self).model_fields:
            setattr(self, name, getattr(self, name) + getattr(other, name))
