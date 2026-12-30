"""Live integration against real Postgres, Redis, and HTTP.

Runs only when REQUIRE_LIVE_INFRA=1 or PGHOST is present, which is
how the compose verify service invokes the suite. The checks here
use the native pg8000 and redis clients plus urllib directly, so
they verify what actually landed in the database and the cache
rather than trusting the service account of itself. A unique suffix
per run keeps rows and keys from colliding across the baseline,
reference, and alternative suites that share one live stack.
"""

import json
import os
import sys
import unittest
import urllib.request
import uuid

ROOT = os.path.join(os.path.dirname(__file__), "..", "environment")
sys.path.insert(0, os.path.abspath(ROOT))

LIVE = os.environ.get("REQUIRE_LIVE_INFRA") == "1" or bool(
    os.environ.get("PGHOST")
)


def live_dataset(suffix):
    van_id = "van-live-%s" % suffix
    edges = [
        {"a": "depot", "b": "alpha", "minutes": 4.0},
        {"a": "alpha", "b": "bravo", "minutes": 4.0},
        {"a": "depot", "b": "bravo", "minutes": 6.0},
        {"a": "depot", "b": "dest", "minutes": 10.0},
        {"a": "depot", "b": "xray", "minutes": 11.0},
        {"a": "xray", "b": "dest", "minutes": 11.0},
    ]
    parcels = [
        {
            "parcel_id": "live-eco-%s" % suffix, "van_id": van_id,
            "seq": 1, "temp_class": "ambient", "weight_kg": 1.0,
            "priority": "economy", "node": "alpha",
            "deadline_min": 200.0,
        },
        {
            "parcel_id": "live-med-%s" % suffix, "van_id": van_id,
            "seq": 2, "temp_class": "chilled", "weight_kg": 9.5,
            "priority": "urgent_medical", "node": "bravo",
            "deadline_min": 15.0,
        },
    ]
    vans = [{
        "van_id": van_id, "start_node": "depot",
        "chilled_cap_kg": 10.0, "frozen_cap_kg": 10.0,
    }]
    return van_id, {"edges": edges, "vans": vans, "parcels": parcels}


@unittest.skipUnless(LIVE, "live infrastructure not configured")
class LiveIntegrationTests(unittest.TestCase):
    def setUp(self):
        import pg8000.dbapi
        import redis

        self.suffix = uuid.uuid4().hex[:10]
        self.api_base = (
            os.environ.get("API_BASE_URL") or "http://api:8080"
        ).rstrip("/")
        self.pg = pg8000.dbapi.connect(
            host=os.environ.get("PGHOST") or "db",
            port=int(os.environ.get("PGPORT") or 5432),
            database=os.environ.get("PGDATABASE") or "courier",
            user=os.environ.get("PGUSER") or "courier",
            timeout=10,
        )
        self.cache = redis.Redis(
            host=os.environ.get("REDIS_HOST") or "cache",
            port=int(os.environ.get("REDIS_PORT") or 6379),
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
        )

    def tearDown(self):
        try:
            self.pg.close()
        finally:
            self.cache.close()

    def query_one(self, sql, params=()):
        cursor = self.pg.cursor()
        try:
            cursor.execute(sql, params)
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()

    def http_json(self, method, path, payload=None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.api_base + path, data=data, headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(
                    response.read().decode("utf-8")
                )
        except urllib.error.HTTPError as error:
            return error.code, json.loads(
                error.read().decode("utf-8")
            )

    def test_live_postgres_redis_and_http_end_to_end(self):
        from app.api import CourierService

        commands_before = self.cache.info("stats")[
            "total_commands_processed"
        ]
        self.assertTrue(self.cache.ping())
        self.assertEqual(int(self.query_one("SELECT 1")), 1)
        tables = self.query_one(
            "SELECT COUNT(*) FROM information_schema.tables"
            " WHERE table_schema = 'public' AND table_name IN"
            " ('vans', 'parcels', 'sla_alerts', 'closures',"
            "  'route_revisions', 'webhooks')"
        )
        self.assertEqual(int(tables), 6)

        status, health = self.http_json("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["checks"]["postgres"], "ok")
        self.assertEqual(health["checks"]["redis"], "ok")

        van_id, dataset = live_dataset(self.suffix)
        svc = CourierService(dataset)

        status, manifest = svc.manifest(van_id)
        self.assertEqual(status, 200)
        self.assertEqual(manifest["parcel_count"], 2)
        cached = self.cache.get("courier:manifest:%s" % van_id)
        self.assertIsNotNone(cached)
        self.assertEqual(json.loads(cached)["parcel_count"], 2)
        ttl = self.cache.ttl("courier:manifest:%s" % van_id)
        self.assertGreater(ttl, 0)
        self.assertTrue(self.cache.sismember("courier:vans", van_id))

        status, plan = svc.plan_dispatch(van_id, now_min=0.0)
        self.assertEqual(status, 200)
        self.assertEqual(
            plan["order"],
            ["live-med-%s" % self.suffix, "live-eco-%s" % self.suffix],
        )
        self.assertEqual(len(plan["alerts"]), 1)
        self.assertEqual(plan["alerts"][0]["slack_min"], 9.0)
        svc.plan_dispatch(van_id, now_min=0.0)
        alert_rows = self.query_one(
            "SELECT COUNT(*) FROM sla_alerts WHERE parcel_id = %s",
            ("live-med-%s" % self.suffix,),
        )
        self.assertEqual(int(alert_rows), 1)
        self.assertIsNotNone(
            self.cache.get("courier:plan:%s" % van_id)
        )

        overload = {
            "parcel_id": "live-over-%s" % self.suffix, "seq": 3,
            "temp_class": "chilled", "weight_kg": 1.0,
            "priority": "economy", "node": "alpha",
            "deadline_min": 100.0,
        }
        status, body = svc.assign_parcel(van_id, dict(overload))
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "thermal_cap_exceeded")
        fits = dict(overload, weight_kg=0.5)
        status, _body = svc.assign_parcel(van_id, dict(fits))
        self.assertEqual(status, 201)
        status, _body = svc.assign_parcel(van_id, dict(fits))
        self.assertEqual(status, 201)
        parcel_rows = self.query_one(
            "SELECT COUNT(*) FROM parcels WHERE parcel_id = %s",
            ("live-over-%s" % self.suffix,),
        )
        self.assertEqual(int(parcel_rows), 1)

        closure_id = "live-closure-%s" % self.suffix
        status, closure = svc.post_closure(
            closure_id, van_id, "depot", "dest", "dest"
        )
        self.assertEqual(status, 200)
        self.assertEqual(closure["eta_delta_min"], 12.0)
        self.assertTrue(closure["webhook_sent"])
        self.assertIsNotNone(closure["revision_id"])
        status, replay = svc.post_closure(
            closure_id, van_id, "depot", "dest", "dest"
        )
        self.assertEqual(replay["revision_id"], closure["revision_id"])
        revision_rows = self.query_one(
            "SELECT COUNT(*) FROM route_revisions WHERE closure_id = %s",
            (closure_id,),
        )
        self.assertEqual(int(revision_rows), 1)
        webhook_rows = self.query_one(
            "SELECT COUNT(*) FROM webhooks WHERE closure_id = %s",
            (closure_id,),
        )
        self.assertEqual(int(webhook_rows), 1)
        stored_path = self.query_one(
            "SELECT path FROM route_revisions WHERE closure_id = %s",
            (closure_id,),
        )
        self.assertEqual(list(stored_path), ["depot", "xray", "dest"])

        status, http_manifest = self.http_json(
            "GET", "/manifests/van-01"
        )
        self.assertEqual(status, 200)
        self.assertGreater(http_manifest["parcel_count"], 0)
        status, http_plan = self.http_json(
            "POST", "/dispatch/plan",
            {"van_id": "van-01", "now_min": 0.0},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            len(http_plan["order"]), http_manifest["parcel_count"]
        )
        http_parcel = {
            "parcel_id": "live-http-%s" % self.suffix, "seq": 999,
            "temp_class": "ambient", "weight_kg": 0.5,
            "priority": "economy", "node": "node-001",
            "deadline_min": 300.0,
        }
        status, _body = self.http_json(
            "POST", "/vans/van-01/parcels", http_parcel
        )
        self.assertEqual(status, 201)
        http_rows = self.query_one(
            "SELECT COUNT(*) FROM parcels WHERE parcel_id = %s",
            ("live-http-%s" % self.suffix,),
        )
        self.assertEqual(int(http_rows), 1)

        commands_after = self.cache.info("stats")[
            "total_commands_processed"
        ]
        self.assertGreater(commands_after, commands_before)


if __name__ == "__main__":
    unittest.main()
