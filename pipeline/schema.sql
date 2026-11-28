-- Schema for the tile-queue scanner. Idempotent: safe to run on every start.
-- Loaded automatically by docker-compose (first start) and by `--init-db` on the CLIs.

CREATE EXTENSION IF NOT EXISTS postgis;

DO $$ BEGIN
    CREATE TYPE tile_status AS ENUM ('pending', 'processing', 'completed', 'failed');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    -- 'skipped': job no longer needed (place got rated in OSM, was deleted, or a better image replaced it)
    CREATE TYPE vlm_job_status AS ENUM ('pending', 'processing', 'done', 'failed', 'skipped');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ---------------------------------------------------------------------------------------
-- Work queue of Slippy Map tiles (zoom 16 by default).
-- ---------------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scan_tiles (
    tile_z          smallint     NOT NULL,
    tile_x          integer      NOT NULL,
    tile_y          integer      NOT NULL,
    bbox            geometry(Polygon, 4326) NOT NULL,
    status          tile_status  NOT NULL DEFAULT 'pending',
    priority        integer      NOT NULL DEFAULT 1,    -- current priority (viewport requests raise it)
    base_priority   integer      NOT NULL DEFAULT 0,    -- priority to fall back to after a scan; 0 = no auto-refresh
    last_scanned_at timestamptz,                        -- start time of the last successful scan
    retry_count     integer      NOT NULL DEFAULT 0,
    next_attempt_at timestamptz,                        -- backoff after a failure
    claimed_at      timestamptz,                        -- lease start; stale leases are re-claimed
    claimed_by      text,
    last_error      text,
    region          text,                               -- seeding region name, for bookkeeping
    pois_found      integer,
    images_found    integer,
    jobs_created    integer,
    created_at      timestamptz  NOT NULL DEFAULT now(),
    updated_at      timestamptz  NOT NULL DEFAULT now(),
    PRIMARY KEY (tile_z, tile_x, tile_y)
);
CREATE INDEX IF NOT EXISTS scan_tiles_claim_idx
    ON scan_tiles (priority DESC, last_scanned_at ASC NULLS FIRST) WHERE status <> 'failed';
CREATE INDEX IF NOT EXISTS scan_tiles_bbox_gix ON scan_tiles USING gist (bbox);

-- ---------------------------------------------------------------------------------------
-- OSM places (rated and unrated). Ratings in OSM are kept as ground truth.
-- ---------------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pois (
    osm_type            text    NOT NULL CHECK (osm_type IN ('node', 'way', 'relation')),
    osm_id              bigint  NOT NULL,
    name                text    NOT NULL DEFAULT 'Unnamed',
    category            text    NOT NULL,
    category_key        text    NOT NULL,                 -- 'amenity' | 'shop'
    location            geometry(Point, 4326) NOT NULL,   -- OSM point / centre
    target_location     geometry(Point, 4326) NOT NULL,   -- entrance if known, else = location
    target_source       text    NOT NULL DEFAULT 'poi',   -- 'entrance' | 'poi'
    entrance_node_id    bigint,
    wheelchair_status   text,                             -- OSM wheelchair=* (NULL = unrated)
    ai_prediction       jsonb,
    ai_confidence       real CHECK (ai_confidence IS NULL OR (ai_confidence >= 0 AND ai_confidence <= 1)),
    source_image_id     text,
    verified_by_human   boolean NOT NULL DEFAULT false,
    context             jsonb   NOT NULL DEFAULT '{}'::jsonb,  -- e.g. nearby disabled parking
    tile_z              smallint NOT NULL,
    tile_x              integer  NOT NULL,
    tile_y              integer  NOT NULL,
    first_seen_at       timestamptz NOT NULL DEFAULT now(),
    last_seen_at        timestamptz NOT NULL DEFAULT now(),
    removed_from_osm_at timestamptz,
    PRIMARY KEY (osm_type, osm_id)
);
CREATE INDEX IF NOT EXISTS pois_location_gix ON pois USING gist (location);
CREATE INDEX IF NOT EXISTS pois_tile_idx ON pois (tile_z, tile_x, tile_y);
CREATE INDEX IF NOT EXISTS pois_unrated_idx ON pois (osm_type, osm_id) WHERE wheelchair_status IS NULL;

-- ---------------------------------------------------------------------------------------
-- Images waiting for the local VLM.
-- ---------------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vlm_queue (
    id                   bigserial PRIMARY KEY,
    osm_type             text    NOT NULL,
    osm_id               bigint  NOT NULL,
    mapillary_image_id   text    NOT NULL,
    image_url            text,                -- signed CDN URL; expires, refresh via Graph API if needed
    local_path           text,
    distance_m           real    NOT NULL,
    angle_diff_deg       real    NOT NULL,
    relative_bearing_deg real,                -- signed: + = target right of image centre, - = left
    target_bearing_deg   real,
    camera_heading_deg   real,
    captured_at          timestamptz,
    score                real,
    rank                 smallint,            -- 1 = best image for this place at enqueue time
    priority             integer NOT NULL DEFAULT 0,   -- copied from the tile: viewport jobs go first
    status               vlm_job_status NOT NULL DEFAULT 'pending',
    attempts             integer NOT NULL DEFAULT 0,
    result               jsonb,
    error                text,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (osm_type, osm_id) REFERENCES pois (osm_type, osm_id) ON DELETE CASCADE,
    UNIQUE (osm_type, osm_id, mapillary_image_id)
);
CREATE INDEX IF NOT EXISTS vlm_queue_pending_idx
    ON vlm_queue (priority DESC, created_at ASC) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS vlm_queue_poi_idx ON vlm_queue (osm_type, osm_id);

-- Added after the first release: photographer credit (CC-BY-SA attribution).
ALTER TABLE vlm_queue ADD COLUMN IF NOT EXISTS creator_username text;
-- Multiple image providers: 'mapillary' | 'panoramax', per-image licence and viewer link.
ALTER TABLE vlm_queue ADD COLUMN IF NOT EXISTS provider text NOT NULL DEFAULT 'mapillary';
ALTER TABLE vlm_queue ADD COLUMN IF NOT EXISTS image_license text;
ALTER TABLE vlm_queue ADD COLUMN IF NOT EXISTS page_url text;
-- 360° panoramas are delivered as perspective crops aimed at the target.
ALTER TABLE vlm_queue ADD COLUMN IF NOT EXISTS source_is_pano boolean NOT NULL DEFAULT false;
ALTER TABLE vlm_queue ADD COLUMN IF NOT EXISTS pano_crop jsonb;
-- Wikimedia Commons photos carry no camera heading.
ALTER TABLE vlm_queue ALTER COLUMN angle_diff_deg DROP NOT NULL;
