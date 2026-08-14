-- init_database.sql
-- Sets up the `raw` landing schema for the Disneyland wait times pipeline.
-- Run as: psql -U postgres -f sql/init_database.sql

CREATE DATABASE disneyland_analytics;
\c disneyland_analytics;

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS analytics;

-- ---------------------------------------------------------------------------
-- raw.rides -- landed by BOTH the historical CSV backfill and the daily API
-- poll. Same shape either way: a snapshot of a ride's attributes as of the
-- moment it was captured. dbt's staging layer normalizes/dedupes this.
--
-- ride_name is the join key across BOTH sources -- the Kaggle CSV has no
-- queue-times.com numeric ride ID, only a name, so ride_id is source-
-- specific (populated by the API extractor, null from the CSV backfill)
-- rather than a reliable cross-source key.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.rides (
    ride_name VARCHAR(200) NOT NULL,
    ride_id INTEGER,           -- queue-times.com numeric ID; null for CSV-sourced rows
    land VARCHAR(200),
    park_id INTEGER,
    _extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    _source VARCHAR(50)  -- 'kaggle_backfill' or 'queue_times_api'
);

-- ---------------------------------------------------------------------------
-- raw.wait_time_observations -- one row per (ride, timestamp) reading.
-- This is a FACT, not a dimension -- every reading is new data, nothing
-- here ever gets "versioned" the way SCD2 works. Joined to rides by
-- ride_name for the same cross-source reason as above.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.wait_time_observations (
    ride_name VARCHAR(200) NOT NULL,
    observed_at TIMESTAMP,
    wait_time_minutes INTEGER,
    is_open BOOLEAN,
    _extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    _source VARCHAR(50)
);

CREATE TABLE IF NOT EXISTS raw.pipeline_runs (
    run_id SERIAL PRIMARY KEY,
    dag_run_id VARCHAR(200),
    stage VARCHAR(50),
    status VARCHAR(20),
    rows_processed INTEGER,
    started_at TIMESTAMP,
    finished_at TIMESTAMP,
    error_message TEXT
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'pipeline_user') THEN
        CREATE USER pipeline_user WITH PASSWORD 'secure_password';
    END IF;
END
$$;

GRANT ALL PRIVILEGES ON DATABASE disneyland_analytics TO pipeline_user;
GRANT ALL PRIVILEGES ON SCHEMA raw, analytics, public TO pipeline_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA raw, analytics, public TO pipeline_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA raw, analytics, public TO pipeline_user;
