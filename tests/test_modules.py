"""Module level checks for the expanded courier package.

These tests exercise every application module through its public
functions and through the facade, so no module is decorative. They
assert wiring and invariants that hold in every round, leaving the
round specific behaviour to the behaviour suite.
"""

import json
import os
import sys
import unittest
import urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..", "environment")
sys.path.insert(0, os.path.abspath(ROOT))

from app import package_info  # noqa: E402
from app.alert_store import AlertStore, alert_marker  # noqa: E402
from app.api import CourierService  # noqa: E402
from app.cache_redis import RedisCache  # noqa: E402
from app.config import load_config  # noqa: E402
from app.errors import known_codes, unknown_van_pair  # noqa: E402
from app.http_service import route_request, serve_in_thread  # noqa: E402
from app.manifest import build_manifest, manifest_is_well_formed  # noqa: E402
from app.metrics import MetricsRegistry, operation_names  # noqa: E402
from app.models import Parcel, Van, normalise_dataset  # noqa: E402
from app.revision_store import RevisionStore, revision_id_for  # noqa: E402
from app.router import Graph  # noqa: E402
from app.seed_data import generate_dataset, seed_manifest  # noqa: E402
from app.serialization import canonical_json, digest_of  # noqa: E402
from app.storage_pg import PostgresStore  # noqa: E402
from app.thermal import compartment_totals, utilisation, would_exceed  # noqa: E402
from app.validation import validate_parcel  # noqa: E402
from app.webhook_outbox import WebhookOutbox, webhook_entry  # noqa: E402


def small_dataset():
    return {
        "edges": [
            {"a": "depot", "b": "alpha", "minutes": 4.0},
            {"a": "alpha", "b": "bravo", "minutes": 4.0},
            {"a": "depot", "b": "bravo", "minutes": 6.0},
        ],
        "vans": [{
            "van_id": "van-1", "start_node": "depot",
            "chilled_cap_kg": 10.0, "frozen_cap_kg": 5.0,
        }],
        "parcels": [{
            "parcel_id": "p-1", "van_id": "van-1", "seq": 1,
            "temp_class": "chilled", "weight_kg": 3.0,
            "priority": "economy", "node": "alpha",
            "deadline_min": 100.0,
        }],
    }


class TestModules(unittest.TestCase):
    def test_package_and_config(self):
        self.assertEqual(package_info()["version"], "3.0.0")
        config = load_config(env={})
        self.assertFalse(config.postgres_enabled)
        self.assertFalse(config.redis_enabled)
        live = load_config(env={"PGHOST": "db", "REDIS_HOST": "cache"})
        self.assertTrue(live.postgres_enabled)
        self.assertTrue(live.redis_enabled)
        self.assertIn("unknown_van", known_codes())
        status, body = unknown_van_pair("van-x")
        self.assertEqual((status, body["error"]), (404, "unknown_van"))

    def test_models_validation_serialization(self):
        data = normalise_dataset(small_dataset())
        van = Van.from_dict(data["vans"][0])
        self.assertEqual(van.cap_for("chilled"), 10.0)
        self.assertIsNone(van.cap_for("ambient"))
        parcel = Parcel.from_dict(data["parcels"][0])
        self.assertTrue(parcel.is_thermal)
        self.assertFalse(parcel.is_urgent)
        cleaned = validate_parcel(data["parcels"][0])
        self.assertEqual(cleaned["parcel_id"], "p-1")
        with self.assertRaises(Exception):
            validate_parcel({"parcel_id": "x"})
        self.assertEqual(
            canonical_json({"b": 1, "a": 2}), '{"a":2,"b":1}'
        )
        self.assertEqual(len(digest_of(data)), 64)

    def test_seed_manifest_is_stable(self):
        manifest = seed_manifest()
        self.assertEqual(manifest["nodes"], 120)
        self.assertEqual(manifest["vans"], 16)
        self.assertEqual(manifest["parcels"], 900)
        self.assertTrue(manifest["synthetic"])
        self.assertEqual(generate_dataset(), generate_dataset())

    def test_router_and_thermal(self):
        graph = Graph(small_dataset()["edges"])
        minutes, path = graph.shortest_path("depot", "bravo")
        self.assertEqual((minutes, path), (6.0, ["depot", "bravo"]))
        minutes, path = graph.shortest_path(
            "depot", "bravo", blocked_edges=[("depot", "bravo")]
        )
        self.assertEqual((minutes, path), (8.0, ["depot", "alpha", "bravo"]))
        self.assertEqual(graph.node_count(), 3)
        van = small_dataset()["vans"][0]
        parcels = small_dataset()["parcels"]
        totals = compartment_totals(parcels, "van-1")
        self.assertEqual(totals["chilled"], 3.0)
        candidate = dict(parcels[0], parcel_id="p-2", weight_kg=8.0)
        self.assertTrue(would_exceed(van, parcels, candidate))
        report = utilisation(van, parcels)
        self.assertEqual(report["chilled"]["headroom_kg"], 7.0)

    def test_stores_and_metrics(self):
        alerts = AlertStore()
        row = {"parcel_id": "p-1", "eta_min": 5.0, "kind": "sla_alert"}
        self.assertEqual(len(alerts.record([row])), 1)
        self.assertEqual(alerts.record([row]), [])
        self.assertEqual(alert_marker(row), ("p-1", 5.0))
        revisions = RevisionStore()
        stored, created = revisions.append({
            "revision_id": revision_id_for(1), "closure_id": "c-1",
            "van_id": "van-1", "eta_delta_min": 6.0,
            "path": ["depot", "bravo"], "webhook_sent": True,
        })
        self.assertTrue(created)
        again, created = revisions.append(dict(stored))
        self.assertFalse(created)
        self.assertEqual(again["revision_id"], "rev-0001")
        outbox = WebhookOutbox()
        entry = webhook_entry("c-1", "van-1", "rev-0001", 6.0, ["depot"])
        self.assertTrue(outbox.emit(entry))
        self.assertFalse(outbox.emit(entry))
        metrics = MetricsRegistry()
        for name in operation_names():
            metrics.increment(name)
        self.assertEqual(metrics.counter("health_checks"), 1)
        self.assertIn("counters", metrics.snapshot())

    def test_local_storage_and_cache_fallbacks(self):
        config = load_config(env={})
        store = PostgresStore(config)
        self.assertEqual(store.health(), "local")
        store.seed_dataset(small_dataset())
        self.assertEqual(store.counts()["parcels"], 1)
        cache = RedisCache(config)
        self.assertEqual(cache.health(), "local")
        cache.cache_manifest("van-1", {"van_id": "van-1"})
        self.assertEqual(
            cache.get_json("courier:manifest:van-1")["van_id"], "van-1"
        )
        cache.invalidate_manifest("van-1")
        self.assertIsNone(cache.get_json("courier:manifest:van-1"))

    def test_manifest_builder(self):
        body = build_manifest("van-1", small_dataset()["parcels"])
        self.assertTrue(manifest_is_well_formed(body))
        self.assertEqual(body["total_weight_kg"], 3.0)

    def test_facade_wiring_and_http(self):
        svc = CourierService(small_dataset())
        status, health = svc.health()
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertIn("postgres", health["checks"])
        status, body = route_request(svc, "GET", "/health", {})
        self.assertEqual(status, 200)
        status, body = svc.compartment_report("van-1")
        self.assertEqual(body["totals"]["chilled"], 3.0)
        snapshot = svc.metrics_snapshot()
        self.assertIn("storage_counts", snapshot)
        server, thread = serve_in_thread(lambda: svc, "127.0.0.1", 0)
        try:
            port = server.server_address[1]
            with urllib.request.urlopen(
                "http://127.0.0.1:%d/health" % port, timeout=5
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["status"], "ok")
            with urllib.request.urlopen(
                "http://127.0.0.1:%d/manifests/van-1" % port, timeout=5
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["parcel_count"], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
