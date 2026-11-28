"""Scanner settings. Extends the batch pipeline's settings, so all filter/ranking knobs are shared."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field

from poi_pipeline.config import Settings


class ScannerSettings(Settings):
    """Everything from ``poi_pipeline.config.Settings`` plus database/queue settings (env vars, .env)."""

    database_url: str = "postgresql+psycopg://wheelmap:wheelmap@localhost:5433/wheelmap"
    data_dir: Path = Path("./data/scanner")  # downloaded images go to data_dir/images

    # --- tiles / queue -----------------------------------------------------------------
    tile_zoom: int = Field(default=16, ge=14, le=18)
    viewport_max_tiles: int = Field(default=25, ge=1)
    viewport_priority: int = 10
    rescan_after_days: int = Field(default=30, ge=1)  # viewport + automatic refresh threshold
    rescan_lookback_days: int = Field(default=180, ge=0)  # start_captured_at overlap for late uploads
    lease_minutes: int = Field(default=15, ge=1)  # a 'processing' tile older than this is re-claimed
    max_tile_retries: int = Field(default=5, ge=0)
    failed_requeue_minutes: int = Field(default=60, ge=0)  # viewport may revive a failed tile after this

    # --- ingestion ---------------------------------------------------------------------
    image_margin_meters: float = Field(default=35.0, ge=0)  # beyond the tile edge; >= CIVIC_SEARCH_RADIUS + 5
    parking_context_radius_m: float = Field(default=50.0, gt=0)
    enqueue_rated_pois: bool = False  # True: also queue already-rated places (evaluation)
    overpass_min_interval_s: float = Field(default=1.0, ge=0)  # politeness between Overpass calls
    worker_poll_seconds: float = Field(default=5.0, gt=0)

    # --- Google Street View (optional, NOT open data: internal use only, never for OSM tags) ----
    google_maps_api_key: str = ""
    google_views_per_poi: int = Field(default=0, ge=0, le=4)  # 0 = off. Views per unrated place.
    google_max_images: int = Field(default=2000, ge=0)  # cost guard: total Google images in the DB, all runs

    # --- Nominatim (admin seeding only) ------------------------------------------------
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    nominatim_email: str = ""  # optional; Nominatim's policy asks bulk users to identify themselves
    max_seed_tiles: int = Field(default=20_000, ge=1)  # guard against seeding "Germany" by accident

    # --- API ---------------------------------------------------------------------------
    cors_origins: str = "*"

    @property
    def images_dir(self) -> Path:  # type: ignore[override]
        return self.data_dir / "images"


@lru_cache(maxsize=1)
def get_settings() -> ScannerSettings:
    return ScannerSettings()
