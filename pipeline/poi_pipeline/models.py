"""Pydantic data models shared across pipeline stages."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OsmType = Literal["node", "way", "relation"]
TargetSource = Literal["entrance", "poi"]
AngleSource = Literal["computed_compass_angle", "compass_angle", "panorama"]
ImageProvider = Literal["mapillary", "panoramax", "kartaview", "wikimedia"]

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
    """A street-level image record, normalised. Despite the historical name, it is used for every
    provider (see ``provider``); ``thumb_1024_url`` is simply the URL we download (size per IMAGE_SIZE)."""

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
    provider: ImageProvider = "mapillary"
    full_url: str | None = None  # full-resolution source (used for 360° crops)
    page_url: str | None = None  # viewer link for attribution; None = derive from provider + id
    license: str | None = None  # None = provider default

    @property
    def viewer_url(self) -> str:
        if self.page_url:
            return self.page_url
        return f"https://www.mapillary.com/app/?pKey={self.image_id}"


class ScoredImage(BaseModel):
    """A Mapillary image that passed the distance + field-of-view filter."""

    image: MapillaryImage
    distance_meters: float
    target_bearing_degrees: float
    angle_diff_degrees: float | None  # None = no camera heading (Wikimedia Commons)
    score: float = 0.0
    crop_panorama: bool = False  # a 360° image that will be delivered as a perspective crop


class Candidate(BaseModel):
    """One image chosen for the VLM, as written to the manifest."""

    image_id: str
    local_image_path: str | None  # relative to the manifest file; None in --dry-run
    distance_meters: float
    angle_diff_degrees: float | None  # None = provider gives no camera heading (Wikimedia Commons)
    target_bearing_degrees: float  # useful to crop a panorama towards the door
    camera_heading_degrees: float | None
    angle_source: AngleSource | None
    captured_at: datetime | None
    # True only if the delivered file is still an equirectangular panorama. Panoramas cropped by the
    # pipeline are delivered as flat images: is_pano=False, source_is_pano=True, pano_crop set, and
    # camera_heading_degrees=None (the crop is already centred on the target).
    is_pano: bool
    source_is_pano: bool = False
    pano_crop: dict | None = None  # {"yaw_deg", "pitch_deg", "fov_deg"} relative to the panorama centre
    score: float
    sequence_id: str | None
    # Viewer link for the photo. Kept under this name for the UI/VLM contract; for Panoramax
    # images it points to the Panoramax viewer (see ``provider``).
    mapillary_url: str
    creator_username: str | None
    license: str = MAPILLARY_LICENSE
    quality_score: float | None = None
    provider: ImageProvider = "mapillary"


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
