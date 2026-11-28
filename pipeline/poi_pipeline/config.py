"""Runtime configuration, loaded from environment variables and an optional ``.env`` file."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PIPELINE_DIR = Path(__file__).resolve().parent.parent

# Same amenity whitelist as data/overpass/unrated.overpassql, so results stay comparable
# with the coverage analysis in analysis/.
DEFAULT_AMENITIES = (
    "restaurant,cafe,fast_food,bar,pub,pharmacy,doctors,dentist,clinic,hospital,bank,"
    "post_office,library,townhall,cinema,theatre,school,university,kindergarten,"
    "community_centre,toilets,courthouse"
)


class BBox(BaseModel):
    """Geographic bounding box in Overpass order (south, west, north, east)."""

    south: float = Field(ge=-90, le=90)
    west: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)

    @model_validator(mode="after")
    def _check_order(self) -> "BBox":
        if self.south >= self.north or self.west >= self.east:
            raise ValueError("bbox must be south,west,north,east with south<north and west<east")
        return self

    @classmethod
    def parse(cls, text: str) -> "BBox":
        """Parse ``"south,west,north,east"``."""
        parts = [p.strip() for p in text.split(",")]
        if len(parts) != 4:
            raise ValueError(f"expected 4 comma-separated numbers, got {text!r}")
        s, w, n, e = (float(p) for p in parts)
        return cls(south=s, west=w, north=n, east=e)

    def contains(self, lat: float, lon: float) -> bool:
        return self.south <= lat <= self.north and self.west <= lon <= self.east

    def overpass(self) -> str:
        return f"{self.south},{self.west},{self.north},{self.east}"


class Settings(BaseSettings):
    """All tunables. Every field can be set as an env var of the same name (upper case)."""

    model_config = SettingsConfigDict(
        env_file=(_PIPELINE_DIR / ".env", ".env"),  # later files win
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- required -----------------------------------------------------------------
    mapillary_access_token: str = Field(default="", repr=False)
    target_bbox: str = "48.248,11.640,48.260,11.660"

    # --- spatial / angular filter -------------------------------------------------
    search_radius_meters: float = Field(default=20.0, gt=0, le=100)
    min_distance_meters: float = Field(default=2.0, ge=0)  # bearing is unstable when ~on top of the target
    max_angle_diff_degrees: float = Field(default=55.0, gt=0, le=180)
    bbox_buffer_meters: float = Field(default=5.0, ge=0)  # Mapillary bbox = radius + buffer
    include_panoramas: bool = True  # 360° images are kept and cropped (see crop_panoramas)
    crop_panoramas: bool = True  # deliver a flat perspective crop aimed at the target instead of the 360° file
    pano_fov_deg: float = Field(default=70.0, gt=10, lt=180)
    pano_pitch_deg: float = Field(default=-5.0, ge=-60, le=60)  # negative = look down (steps, thresholds)
    pano_crop_px: int = Field(default=1024, ge=256, le=4096)
    # Civic buildings are set back and photographed from further away: larger radius for these.
    civic_categories: str = "townhall,courthouse,library,theatre,museum"
    civic_search_radius_meters: float = Field(default=30.0, gt=0, le=150)
    wikimedia_max_distance_m: float = Field(default=80.0, gt=0, le=500)
    allow_raw_compass_fallback: bool = True  # use compass_angle when computed_compass_angle is missing
    max_image_age_years: float = Field(default=6.0, ge=0)  # 0 disables the age filter

    # --- image sources ------------------------------------------------------------
    # Comma list of providers to search. Panoramax needs no token (https://panoramax.xyz).
    # Wikimedia Commons is only queried for civic categories. KartaView is nearly empty in Munich: off.
    image_providers: str = "mapillary,panoramax,wikimedia"
    # Download size. Mapillary originals are 2.6-4k px wide; 1024 loses most of a door threshold.
    # "1024" | "2048" | "original" (Panoramax has 2048 "sd" and full-size "hd").
    image_size: Literal["1024", "2048", "original"] = "2048"
    panoramax_url: str = "https://api.panoramax.xyz/api"

    # --- ranking ------------------------------------------------------------------
    max_images_per_poi: int = Field(default=3, ge=1, le=20)
    weight_angle: float = Field(default=0.45, ge=0)
    weight_distance: float = Field(default=0.35, ge=0)
    weight_recency: float = Field(default=0.20, ge=0)
    recency_half_life_years: float = Field(default=3.0, gt=0)
    one_per_sequence_first: bool = True

    # --- OSM ----------------------------------------------------------------------
    # "unrated": places WITHOUT a wheelchair tag (the production use case).
    # "rated":   places WITH wheelchair=yes|limited|no, as ground truth to evaluate the VLM.
    poi_mode: Literal["unrated", "rated"] = "unrated"
    amenity_types: str = DEFAULT_AMENITIES  # comma list, or "*" for any amenity
    include_shops: bool = True
    use_osm_entrances: bool = True
    entrance_max_offset_meters: float = Field(default=40.0, gt=0)
    overpass_urls: str = (
        "https://overpass-api.de/api/interpreter,https://overpass.kumi.systems/api/interpreter"
    )
    overpass_timeout_s: int = Field(default=180, ge=10)

    # --- IO -----------------------------------------------------------------------
    output_dir: Path = Path("./data/vlm_ready")
    eval_output_dir: Path = Path("./data/vlm_eval")  # used instead of output_dir in rated mode
    cache_dir: Path = Path("./data/cache/api")
    http_timeout_s: float = Field(default=60.0, gt=0)
    max_retries: int = Field(default=6, ge=0)
    workers: int = Field(default=4, ge=1, le=32)

    @field_validator("target_bbox")
    @classmethod
    def _validate_bbox(cls, v: str) -> str:
        BBox.parse(v)
        return v

    @property
    def bbox(self) -> BBox:
        return BBox.parse(self.target_bbox)

    @property
    def amenity_list(self) -> list[str] | None:
        """``None`` means "any amenity"."""
        if self.amenity_types.strip() == "*":
            return None
        return [a.strip() for a in self.amenity_types.split(",") if a.strip()]

    @property
    def provider_list(self) -> list[str]:
        out = [p.strip().lower() for p in self.image_providers.split(",") if p.strip()]
        unknown = set(out) - {"mapillary", "panoramax", "kartaview", "wikimedia"}
        if unknown:
            raise ValueError(f"unknown IMAGE_PROVIDERS: {sorted(unknown)}")
        return out

    @property
    def civic_set(self) -> set[str]:
        return {c.strip() for c in self.civic_categories.split(",") if c.strip()}

    def radius_for(self, category: str) -> float:
        """Search radius for a place: civic buildings get CIVIC_SEARCH_RADIUS_METERS."""
        if category in self.civic_set:
            return max(self.search_radius_meters, self.civic_search_radius_meters)
        return self.search_radius_meters

    @property
    def max_radius(self) -> float:
        return max(self.search_radius_meters, self.civic_search_radius_meters)

    @property
    def overpass_url_list(self) -> list[str]:
        return [u.strip() for u in self.overpass_urls.split(",") if u.strip()]

    @property
    def images_dir(self) -> Path:
        return self.output_dir / "images"

    def public_dump(self) -> dict:
        """Config snapshot for the run summary (never includes the token)."""
        return self.model_dump(mode="json", exclude={"mapillary_access_token"})
