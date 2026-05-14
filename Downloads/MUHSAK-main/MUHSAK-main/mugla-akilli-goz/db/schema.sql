CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS field_datasets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    district TEXT,
    district_label TEXT,
    collection_start TIMESTAMPTZ,
    collection_end TIMESTAMPTZ,
    institutional_scope TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS field_issues (
    id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES field_datasets(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    category_label TEXT NOT NULL,
    issue_type TEXT NOT NULL,
    issue_type_label TEXT NOT NULL,
    severity TEXT NOT NULL,
    severity_label TEXT NOT NULL,
    severity_weight INTEGER NOT NULL,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0,
    description TEXT,
    recommended_action TEXT,
    location_label TEXT,
    district TEXT,
    district_label TEXT,
    geom GEOMETRY(Point, 4326) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS field_observations (
    id BIGSERIAL PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES field_datasets(id) ON DELETE CASCADE,
    issue_id TEXT NOT NULL REFERENCES field_issues(id) ON DELETE CASCADE,
    vehicle_id TEXT NOT NULL,
    vehicle_type TEXT NOT NULL,
    pass_id TEXT,
    observed_at TIMESTAMPTZ NOT NULL,
    detected BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS vehicles (
    id TEXT PRIMARY KEY,
    plate TEXT,
    vehicle_type TEXT NOT NULL,
    display_name TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS vehicle_gps_points (
    id BIGSERIAL PRIMARY KEY,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    recorded_at TIMESTAMPTZ NOT NULL,
    geom GEOMETRY(Point, 4326) NOT NULL,
    speed_kmh DOUBLE PRECISION,
    heading DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_field_issues_dataset_id ON field_issues(dataset_id);
CREATE INDEX IF NOT EXISTS idx_field_issues_geom ON field_issues USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_field_observations_dataset_id ON field_observations(dataset_id);
CREATE INDEX IF NOT EXISTS idx_field_observations_issue_id ON field_observations(issue_id);
CREATE INDEX IF NOT EXISTS idx_field_observations_vehicle_time ON field_observations(vehicle_id, observed_at);
CREATE INDEX IF NOT EXISTS idx_vehicle_gps_points_vehicle_time ON vehicle_gps_points(vehicle_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_vehicle_gps_points_geom ON vehicle_gps_points USING GIST (geom);
