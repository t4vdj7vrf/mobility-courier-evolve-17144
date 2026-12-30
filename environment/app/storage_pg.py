"""Postgres persistence through the real pg8000 driver.

When PGHOST is configured every write through goes to a live
PostgreSQL 16 server over TCP, using pg8000.dbapi connections that
are opened per operation and closed in a finally block. Per
operation connections keep failure isolation simple: a dropped
connection fails one write, never poisons a pool, and a retry starts
from a clean session. Writes use insert on conflict clauses so
replaying an assignment, alert, closure, or webhook is a no op at
the database layer as well as in process.

Without PGHOST the store keeps rows in memory. That mode exists for
offline unit tests and tooling; the compose topology always sets
PGHOST, and the live integration suite proves rows land in the real
database by reading them back with an independent pg8000 client.
"""

import threading
import uuid

DDL_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS vans (
        van_id TEXT PRIMARY KEY,
        start_node TEXT NOT NULL,
        chilled_cap_kg NUMERIC(8, 2) NOT NULL CHECK (chilled_cap_kg >= 0),
        frozen_cap_kg NUMERIC(8, 2) NOT NULL CHECK (frozen_cap_kg >= 0)
    )
    """,
    """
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
    )
    """,
    """
    ALTER TABLE parcels
        ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'seed'
    """,
    """
    CREATE TABLE IF NOT EXISTS road_edges (
        node_a TEXT NOT NULL,
        node_b TEXT NOT NULL,
        minutes NUMERIC(8, 2) NOT NULL CHECK (minutes >= 0),
        PRIMARY KEY (node_a, node_b)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sla_alerts (
        parcel_id TEXT NOT NULL,
        eta_min NUMERIC(10, 3) NOT NULL,
        deadline_min NUMERIC(10, 2) NOT NULL,
        slack_min NUMERIC(10, 3) NOT NULL,
        PRIMARY KEY (parcel_id, eta_min)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS closures (
        closure_id TEXT PRIMARY KEY,
        van_id TEXT NOT NULL REFERENCES vans (van_id),
        edge_a TEXT NOT NULL,
        edge_b TEXT NOT NULL,
        dest_node TEXT NOT NULL,
        eta_delta_min NUMERIC(10, 3) NOT NULL,
        webhook_sent BOOLEAN NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS route_revisions (
        revision_id TEXT PRIMARY KEY,
        closure_id TEXT NOT NULL UNIQUE REFERENCES closures (closure_id),
        van_id TEXT NOT NULL REFERENCES vans (van_id),
        eta_delta_min NUMERIC(10, 3) NOT NULL,
        path TEXT[] NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS webhooks (
        closure_id TEXT PRIMARY KEY REFERENCES closures (closure_id),
        van_id TEXT NOT NULL REFERENCES vans (van_id),
        revision_id TEXT NOT NULL,
        eta_delta_min NUMERIC(10, 3) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE OR REPLACE FUNCTION enforce_thermal_caps()
    RETURNS trigger AS $fn$
    DECLARE
        cap NUMERIC;
        loaded NUMERIC;
    BEGIN
        IF EXISTS (SELECT 1 FROM parcels
                   WHERE parcel_id = NEW.parcel_id) THEN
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
    $fn$ LANGUAGE plpgsql
    """,
    """
    DO $do$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_trigger
                       WHERE tgname = 'parcels_thermal_caps') THEN
            CREATE TRIGGER parcels_thermal_caps
                BEFORE INSERT ON parcels
                FOR EACH ROW EXECUTE FUNCTION enforce_thermal_caps();
        END IF;
    END;
    $do$
    """,
)


class PostgresStore:
    """Write through store with a memory fallback for offline runs."""

    def __init__(self, config):
        self._config = config
        self._lock = threading.Lock()
        self._memory = {
            "vans": {},
            "parcels": {},
            "road_edges": {},
            "sla_alerts": {},
            "closures": {},
            "route_revisions": {},
            "webhooks": {},
        }
        self._schema_ready = False
        self._instance_id = uuid.uuid4().hex[:12]

    @property
    def enabled(self):
        return self._config.postgres_enabled

    def _connect(self):
        import pg8000.dbapi

        return pg8000.dbapi.connect(
            host=self._config.pg_host,
            port=self._config.pg_port,
            database=self._config.pg_database,
            user=self._config.pg_user,
            timeout=self._config.connect_timeout_sec,
        )

    def _execute(self, statements):
        """Run (sql, params) pairs in one transaction, always closing."""
        connection = self._connect()
        try:
            cursor = connection.cursor()
            try:
                if not self._schema_ready:
                    for ddl in DDL_STATEMENTS:
                        cursor.execute(ddl)
                    self._schema_ready = True
                for sql, params in statements:
                    cursor.execute(sql, params)
                connection.commit()
            finally:
                cursor.close()
        finally:
            connection.close()

    def _query_one(self, sql, params=()):
        connection = self._connect()
        try:
            cursor = connection.cursor()
            try:
                cursor.execute(sql, params)
                row = cursor.fetchone()
                return row[0] if row else None
            finally:
                cursor.close()
        finally:
            connection.close()

    def health(self):
        if not self.enabled:
            return "local"
        try:
            value = self._query_one("SELECT 1")
            return "ok" if int(value) == 1 else "degraded"
        except Exception:
            return "unreachable"

    def seed_dataset(self, dataset):
        """Upsert vans, parcels, and edges so foreign keys resolve."""
        if not self.enabled:
            with self._lock:
                for van in dataset["vans"]:
                    self._memory["vans"][van["van_id"]] = dict(van)
                for parcel in dataset["parcels"]:
                    self._memory["parcels"][parcel["parcel_id"]] = dict(parcel)
                for edge in dataset["edges"]:
                    key = tuple(sorted((edge["a"], edge["b"])))
                    self._memory["road_edges"][key] = dict(edge)
            return len(dataset["parcels"])
        statements = []
        for van in dataset["vans"]:
            statements.append((
                "INSERT INTO vans (van_id, start_node, chilled_cap_kg,"
                " frozen_cap_kg) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (van_id) DO UPDATE SET"
                " start_node = EXCLUDED.start_node,"
                " chilled_cap_kg = EXCLUDED.chilled_cap_kg,"
                " frozen_cap_kg = EXCLUDED.frozen_cap_kg",
                (van["van_id"], van["start_node"],
                 van["chilled_cap_kg"], van["frozen_cap_kg"]),
            ))
        for parcel in dataset["parcels"]:
            statements.append((
                "INSERT INTO parcels (parcel_id, van_id, seq, temp_class,"
                " weight_kg, priority, node, deadline_min, instance_id)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (parcel_id) DO NOTHING",
                (parcel["parcel_id"], parcel["van_id"], parcel["seq"],
                 parcel["temp_class"], parcel["weight_kg"],
                 parcel["priority"], parcel["node"],
                 parcel.get("deadline_min", 0.0), self._instance_id),
            ))
        for edge in dataset["edges"]:
            node_a, node_b = sorted((edge["a"], edge["b"]))
            statements.append((
                "INSERT INTO road_edges (node_a, node_b, minutes)"
                " VALUES (%s, %s, %s)"
                " ON CONFLICT (node_a, node_b) DO NOTHING",
                (node_a, node_b, edge["minutes"]),
            ))
        self._execute(statements)
        return len(dataset["parcels"])

    def upsert_parcel(self, parcel):
        if not self.enabled:
            with self._lock:
                self._memory["parcels"][parcel["parcel_id"]] = dict(parcel)
            return True
        self._execute([(
            "INSERT INTO parcels (parcel_id, van_id, seq, temp_class,"
            " weight_kg, priority, node, deadline_min, instance_id)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (parcel_id) DO NOTHING",
            (parcel["parcel_id"], parcel["van_id"], parcel["seq"],
             parcel["temp_class"], parcel["weight_kg"], parcel["priority"],
             parcel["node"], parcel.get("deadline_min", 0.0),
             self._instance_id),
        )])
        return True

    def record_alerts(self, alerts):
        if not alerts:
            return 0
        if not self.enabled:
            with self._lock:
                for alert in alerts:
                    key = (alert["parcel_id"], alert["eta_min"])
                    self._memory["sla_alerts"][key] = dict(alert)
            return len(alerts)
        statements = []
        for alert in alerts:
            statements.append((
                "INSERT INTO sla_alerts (parcel_id, eta_min, deadline_min,"
                " slack_min) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (parcel_id, eta_min) DO NOTHING",
                (alert["parcel_id"], alert["eta_min"],
                 alert["deadline_min"], alert["slack_min"]),
            ))
        self._execute(statements)
        return len(alerts)

    def record_closure(self, closure, revision, webhook):
        """Persist closure, revision, and optional webhook atomically."""
        if not self.enabled:
            with self._lock:
                self._memory["closures"][closure["closure_id"]] = dict(closure)
                if revision is not None:
                    key = revision["revision_id"]
                    self._memory["route_revisions"][key] = dict(revision)
                if webhook is not None:
                    key = webhook["closure_id"]
                    self._memory["webhooks"][key] = dict(webhook)
            return True
        statements = [(
            "INSERT INTO closures (closure_id, van_id, edge_a, edge_b,"
            " dest_node, eta_delta_min, webhook_sent)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (closure_id) DO NOTHING",
            (closure["closure_id"], closure["van_id"], closure["edge_a"],
             closure["edge_b"], closure["dest_node"],
             closure["eta_delta_min"], bool(closure["webhook_sent"])),
        )]
        if revision is not None:
            statements.append((
                "INSERT INTO route_revisions (revision_id, closure_id,"
                " van_id, eta_delta_min, path)"
                " VALUES (%s, %s, %s, %s, %s)"
                " ON CONFLICT DO NOTHING",
                (revision["revision_id"], revision["closure_id"],
                 revision["van_id"], revision["eta_delta_min"],
                 list(revision["path"])),
            ))
        if webhook is not None:
            statements.append((
                "INSERT INTO webhooks (closure_id, van_id, revision_id,"
                " eta_delta_min) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (closure_id) DO NOTHING",
                (webhook["closure_id"], webhook["van_id"],
                 webhook["revision_id"], webhook["eta_delta_min"]),
            ))
        self._execute(statements)
        return True

    def counts(self):
        if not self.enabled:
            with self._lock:
                return {name: len(rows) for name, rows in self._memory.items()}
        result = {}
        for table in ("vans", "parcels", "sla_alerts", "closures",
                      "route_revisions", "webhooks"):
            result[table] = int(
                self._query_one("SELECT COUNT(*) FROM " + table)
            )
        return result
