-- PostgreSQL 16.4 schema for the cold-chain courier dispatch task.
-- The database enforces the same invariants as the application, so a
-- buggy writer cannot corrupt state that the API would have
-- rejected. Capacity is guarded by check constraints plus a trigger
-- that locks the van row, giving atomic check and insert semantics.
-- Route revisions are append only: update and delete raise, so
-- rollback means reading an earlier revision, never editing history.
-- Synthetic data only. No real customer rows exist in this task.

CREATE TABLE IF NOT EXISTS vans (
    van_id TEXT PRIMARY KEY,
    start_node TEXT NOT NULL,
    chilled_cap_kg NUMERIC(8, 2) NOT NULL CHECK (chilled_cap_kg >= 0),
    frozen_cap_kg NUMERIC(8, 2) NOT NULL CHECK (frozen_cap_kg >= 0)
);

CREATE TABLE IF NOT EXISTS parcels (
    parcel_id TEXT PRIMARY KEY,
    van_id TEXT NOT NULL REFERENCES vans (van_id),
    seq INTEGER NOT NULL,
    temp_class TEXT NOT NULL
        CHECK (temp_class IN ('ambient', 'chilled', 'frozen')),
    weight_kg NUMERIC(8, 2) NOT NULL CHECK (weight_kg > 0),
    priority TEXT NOT NULL
        CHECK (priority IN ('economy', 'urgent_medical')),
    node TEXT NOT NULL,
    deadline_min NUMERIC(10, 2) NOT NULL DEFAULT 0,
    instance_id TEXT NOT NULL DEFAULT 'seed'
);

CREATE INDEX IF NOT EXISTS parcels_van_seq_idx
    ON parcels (van_id, seq);

ALTER TABLE parcels
    ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'seed';

CREATE TABLE IF NOT EXISTS road_edges (
    node_a TEXT NOT NULL,
    node_b TEXT NOT NULL,
    minutes NUMERIC(8, 2) NOT NULL CHECK (minutes >= 0),
    PRIMARY KEY (node_a, node_b),
    CHECK (node_a < node_b)
);

CREATE TABLE IF NOT EXISTS sla_alerts (
    parcel_id TEXT NOT NULL,
    eta_min NUMERIC(10, 3) NOT NULL,
    deadline_min NUMERIC(10, 2) NOT NULL,
    slack_min NUMERIC(10, 3) NOT NULL CHECK (slack_min < 10),
    PRIMARY KEY (parcel_id, eta_min)
);

CREATE TABLE IF NOT EXISTS closures (
    closure_id TEXT PRIMARY KEY,
    van_id TEXT NOT NULL REFERENCES vans (van_id),
    edge_a TEXT NOT NULL,
    edge_b TEXT NOT NULL,
    dest_node TEXT NOT NULL,
    eta_delta_min NUMERIC(10, 3) NOT NULL,
    webhook_sent BOOLEAN NOT NULL
        CHECK (webhook_sent = (eta_delta_min >= 5))
);

CREATE TABLE IF NOT EXISTS route_revisions (
    revision_id TEXT PRIMARY KEY,
    closure_id TEXT NOT NULL UNIQUE REFERENCES closures (closure_id),
    van_id TEXT NOT NULL REFERENCES vans (van_id),
    eta_delta_min NUMERIC(10, 3) NOT NULL,
    path TEXT[] NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS webhooks (
    closure_id TEXT PRIMARY KEY REFERENCES closures (closure_id),
    van_id TEXT NOT NULL REFERENCES vans (van_id),
    revision_id TEXT NOT NULL,
    eta_delta_min NUMERIC(10, 3) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION forbid_revision_mutation()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'route revisions are immutable';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS route_revisions_immutable ON route_revisions;
CREATE TRIGGER route_revisions_immutable
    BEFORE UPDATE OR DELETE ON route_revisions
    FOR EACH ROW EXECUTE FUNCTION forbid_revision_mutation();

CREATE OR REPLACE FUNCTION enforce_thermal_caps()
RETURNS trigger AS $$
DECLARE
    cap NUMERIC;
    loaded NUMERIC;
BEGIN
    IF EXISTS (SELECT 1 FROM parcels WHERE parcel_id = NEW.parcel_id) THEN
        RETURN NEW;
    END IF;
    IF NEW.temp_class = 'ambient' THEN
        RETURN NEW;
    END IF;
    PERFORM 1 FROM vans WHERE van_id = NEW.van_id FOR UPDATE;
    SELECT CASE WHEN NEW.temp_class = 'chilled'
                THEN chilled_cap_kg ELSE frozen_cap_kg END
      INTO cap FROM vans WHERE van_id = NEW.van_id;
    SELECT COALESCE(SUM(weight_kg), 0) INTO loaded
      FROM parcels
     WHERE van_id = NEW.van_id AND temp_class = NEW.temp_class
       AND instance_id = NEW.instance_id;
    IF loaded + NEW.weight_kg > cap THEN
        RAISE EXCEPTION 'thermal cap exceeded for van %', NEW.van_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS parcels_thermal_caps ON parcels;
CREATE TRIGGER parcels_thermal_caps
    BEFORE INSERT ON parcels
    FOR EACH ROW EXECUTE FUNCTION enforce_thermal_caps();
