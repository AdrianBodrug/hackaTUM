"""SQLAlchemy 2.0 ORM models mirroring ``schema.sql`` (schema.sql is the source of truth)."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKeyConstraint,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TileStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class VlmJobStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    done = "done"
    failed = "failed"
    skipped = "skipped"


# create_type=False: the enum types are created by schema.sql.
_tile_status = Enum(TileStatus, name="tile_status", create_type=False)
_job_status = Enum(VlmJobStatus, name="vlm_job_status", create_type=False)


class ScanTile(Base):
    __tablename__ = "scan_tiles"

    tile_z: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    tile_x: Mapped[int] = mapped_column(Integer, primary_key=True)
    tile_y: Mapped[int] = mapped_column(Integer, primary_key=True)
    bbox: Mapped[Any] = mapped_column(Geometry("POLYGON", srid=4326, spatial_index=False), nullable=False)
    status: Mapped[TileStatus] = mapped_column(_tile_status, default=TileStatus.pending, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    base_priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_by: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(Text)
    pois_found: Mapped[int | None] = mapped_column(Integer)
    images_found: Mapped[int | None] = mapped_column(Integer)
    jobs_created: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PoiRow(Base):
    __tablename__ = "pois"

    osm_type: Mapped[str] = mapped_column(Text, primary_key=True)
    osm_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(Text, default="Unnamed", nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    category_key: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[Any] = mapped_column(Geometry("POINT", srid=4326, spatial_index=False), nullable=False)
    target_location: Mapped[Any] = mapped_column(Geometry("POINT", srid=4326, spatial_index=False), nullable=False)
    target_source: Mapped[str] = mapped_column(Text, default="poi", nullable=False)
    entrance_node_id: Mapped[int | None] = mapped_column(BigInteger)
    wheelchair_status: Mapped[str | None] = mapped_column(Text)
    ai_prediction: Mapped[dict | None] = mapped_column(JSONB)
    ai_confidence: Mapped[float | None] = mapped_column(Float)
    source_image_id: Mapped[str | None] = mapped_column(Text)
    verified_by_human: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    tile_z: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    tile_x: Mapped[int] = mapped_column(Integer, nullable=False)
    tile_y: Mapped[int] = mapped_column(Integer, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_from_osm_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VlmJob(Base):
    __tablename__ = "vlm_queue"
    __table_args__ = (
        ForeignKeyConstraint(["osm_type", "osm_id"], ["pois.osm_type", "pois.osm_id"], ondelete="CASCADE"),
        UniqueConstraint("osm_type", "osm_id", "mapillary_image_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    osm_type: Mapped[str] = mapped_column(Text, nullable=False)
    osm_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mapillary_image_id: Mapped[str] = mapped_column(Text, nullable=False)
    image_url: Mapped[str | None] = mapped_column(Text)
    local_path: Mapped[str | None] = mapped_column(Text)
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    angle_diff_deg: Mapped[float | None] = mapped_column(Float)
    relative_bearing_deg: Mapped[float | None] = mapped_column(Float)
    target_bearing_deg: Mapped[float | None] = mapped_column(Float)
    camera_heading_deg: Mapped[float | None] = mapped_column(Float)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creator_username: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text, default="mapillary", nullable=False)
    image_license: Mapped[str | None] = mapped_column(Text)
    page_url: Mapped[str | None] = mapped_column(Text)
    source_is_pano: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    pano_crop: Mapped[dict | None] = mapped_column(JSONB)
    score: Mapped[float | None] = mapped_column(Float)
    rank: Mapped[int | None] = mapped_column(SmallInteger)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[VlmJobStatus] = mapped_column(_job_status, default=VlmJobStatus.pending, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
