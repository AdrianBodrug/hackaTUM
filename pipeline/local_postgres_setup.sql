-- One-time setup for a natively installed PostgreSQL (alternative to docker-compose.yml).
-- Requires the PostGIS add-on for your PostgreSQL version. Run as the postgres superuser:
--
--   "C:\Program Files\PostgreSQL\16\bin\psql.exe" -h localhost -U postgres -f pipeline/local_postgres_setup.sql
--
-- Then set in pipeline/.env:
--   DATABASE_URL=postgresql+psycopg://wheelmap:wheelmap@localhost:5432/wheelmap
-- and apply the schema with: python pipeline/tile_worker.py --init-db --stats
--
-- The password 'wheelmap' is for a local development database only.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'wheelmap') THEN
        CREATE ROLE wheelmap LOGIN PASSWORD 'wheelmap';
    END IF;
END $$;

SELECT 'CREATE DATABASE wheelmap OWNER wheelmap'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'wheelmap')\gexec

\connect wheelmap

-- PostGIS must be created by a superuser; the wheelmap role can then use it.
CREATE EXTENSION IF NOT EXISTS postgis;
GRANT ALL ON SCHEMA public TO wheelmap;

SELECT 'ok: database wheelmap ready, PostGIS ' || postgis_lib_version() AS status;
