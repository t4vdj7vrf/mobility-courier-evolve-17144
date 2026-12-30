"""Service facade wiring every courier module behind one surface.

Boundary invariants defended here:

1. The Round 1 manifest contract is frozen. Key set, key order, and
   parcel order survive every later round, so old clients keep
   working while new behaviour lands behind new endpoints.
2. Every method returns a (status, body) pair and never raises for a
   domain error. A bad van id is a 404 value, not an exception that
   could tear down a worker mid request.
3. Writes are retry safe. Alert recording, assignment, closure
   handling, database upserts, and cache invalidation all tolerate a
   client that times out and repeats the identical request.
4. Live infrastructure is explicit. With PGHOST set, writes land in
   Postgres through pg8000. With REDIS_HOST set, summaries cache in
   Redis through redis-py. Health reports both probes honestly.
"""

import math

from app import package_info
from app.alert_store import AlertStore, alert_marker
from app.cache_redis import RedisCache
from app.cargo_packer import CargoPacker
from app.closure_webhooks import ClosureEngine
from app.config import load_config
from app.errors import (
    DomainError,
    InvalidRequest,
    NoRoute,
    error_pair,
    known_codes,
    unknown_van_pair,
)
from app.http_service import build_handler, make_server, route_request
from app.manifest import (
    MANIFEST_PARCEL_KEYS,
    build_manifest,
    manifest_is_well_formed,
    manifest_parcel_ids,
)
from app.metrics import MetricsRegistry, operation_names
from app.models import Parcel, Van, normalise_dataset
from app.revision_store import RevisionStore
from app.router import Graph
from app.seed_data import dataset_summary, generate_dataset
from app.serialization import canonical_json, deep_copy, digest_of
from app.sla_engine import plan_route, plan_summary
from app.storage_pg import PostgresStore
from app.thermal import compartment_totals, utilisation
from app.validation import (
    validate_closure_fields,
    validate_dataset,
    validate_now_min,
    validate_parcel,
)
from app.webhook_outbox import WebhookOutbox

__all__ = ["CourierService", "MANIFEST_PARCEL_KEYS", "create_service"]


class CourierService:
    """In-process facade; the HTTP transport calls these same methods."""

    def __init__(self, dataset=None, seed=417144, config=None):
        self._config = config or load_config(seed=seed)
        raw = dataset if dataset is not None else generate_dataset(
            self._config.seed
        )
        validate_dataset(raw)
        data = normalise_dataset(raw)
        self._dataset_summary = dataset_summary(data, seed=self._config.seed)
        self._graph = Graph(data["edges"])
        self._packer = CargoPacker(data["vans"], data["parcels"])
        self._revision_store = RevisionStore()
        self._webhook_outbox = WebhookOutbox()
        self._closures = ClosureEngine(
            self._revision_store, self._webhook_outbox
        )
        self._alert_store = AlertStore()
        self._metrics = MetricsRegistry()
        for name in operation_names():
            self._metrics.set_gauge("known_operation:" + name, 1)
        self._storage = PostgresStore(self._config)
        self._cache = RedisCache(self._config)
        self._node_count = self._graph.node_count()
        self._parcel_count = len(data["parcels"])
        self._van_records = {
            van["van_id"]: Van.from_dict(van) for van in data["vans"]
        }
        self._handler_class = build_handler(lambda: self)
        self._storage.seed_dataset(data)
        self._metrics.set_gauge("vans", len(self._van_records))
        self._metrics.set_gauge("nodes", self._node_count)

    def health(self):
        self._metrics.increment("health_checks")
        postgres = self._storage.health()
        redis_state = self._cache.health()
        checks = {"postgres": postgres, "redis": redis_state}
        status = "ok"
        if "unreachable" in checks.values():
            status = "degraded"
        return 200, {
            "status": status,
            "vans": len(self._packer.van_ids()),
            "parcels": self._parcel_count,
            "nodes": self._node_count,
            "checks": checks,
            "package": package_info(),
            "config": self._config.public_summary(),
            "graph": self._graph.summary(),
            "closures": self._closures.summary(),
            "error_codes": known_codes(),
        }

    def manifest(self, van_id):
        """Round 1 contract. Shape and ordering must never drift."""
        if self._packer.van(van_id) is None:
            return unknown_van_pair(van_id)
        parcels = self._packer.parcels_for(van_id)
        body = build_manifest(van_id, parcels)
        assert manifest_is_well_formed(body)
        assert manifest_parcel_ids(body) == [
            p["parcel_id"] for p in parcels
        ]
        self._metrics.increment("manifest_reads")
        self._cache.cache_manifest(van_id, body)
        return 200, body

    def plan_dispatch(self, van_id, now_min=0.0):
        van = self._packer.van(van_id)
        if van is None:
            return unknown_van_pair(van_id)
        try:
            start_min = validate_now_min(now_min)
        except DomainError as error:
            return error_pair(error)
        parcels = self._packer.parcels_for(van_id)
        plan = plan_route(
            parcels,
            van["start_node"],
            lambda a, b: self._graph.travel_minutes(a, b),
            start_min,
        )
        added = self._alert_store.record(plan["alerts"])
        for alert in added:
            alert_marker(alert)
        if added:
            self._storage.record_alerts(added)
            self._metrics.increment("alerts_recorded", len(added))
        body = {
            "van_id": van_id,
            "order": plan["order"],
            "etas": plan["etas"],
            "alerts": plan["alerts"],
        }
        self._metrics.increment("plans_computed")
        self._metrics.set_gauge("last_plan_stops", plan_summary(plan)["stops"])
        self._cache.cache_plan(van_id, body)
        return 200, body

    def assign_parcel(self, van_id, parcel):
        try:
            cleaned = validate_parcel(parcel)
        except DomainError as error:
            self._metrics.increment("assignments_rejected")
            return error_pair(error)
        status, body = self._packer.assign(van_id, cleaned)
        if status == 201:
            record = Parcel.from_dict(cleaned, van_id=van_id).to_dict()
            self._parcel_count = self._packer.parcel_count()
            self._storage.upsert_parcel(record)
            self._cache.invalidate_manifest(van_id)
            self._metrics.increment("assignments_accepted")
        else:
            self._metrics.increment("assignments_rejected")
        return status, body

    def post_closure(self, closure_id, van_id, edge_a, edge_b, dest_node):
        van = self._packer.van(van_id)
        if van is None:
            return unknown_van_pair(van_id)
        try:
            validate_closure_fields(closure_id, edge_a, edge_b, dest_node)
        except DomainError as error:
            return error_pair(error)
        old_minutes, _old_path = self._graph.shortest_path(
            van["start_node"], dest_node
        )
        new_minutes, new_path = self._graph.shortest_path(
            van["start_node"], dest_node, blocked_edges=[(edge_a, edge_b)]
        )
        if math.isinf(new_minutes) or math.isinf(old_minutes):
            return NoRoute(
                closure_id=closure_id, van_id=van_id
            ).to_pair()
        result = self._closures.handle(
            closure_id, van_id, old_minutes, new_minutes, new_path
        )
        if result.get("revision_id") is not None:
            self._persist_closure(
                closure_id, van_id, edge_a, edge_b, dest_node, result
            )
            self._metrics.increment("closures_recorded")
            if result.get("webhook_sent"):
                self._metrics.increment("webhooks_emitted")
        return 200, result

    def _persist_closure(self, closure_id, van_id, edge_a, edge_b,
                         dest_node, result):
        closure_row = {
            "closure_id": closure_id,
            "van_id": van_id,
            "edge_a": edge_a,
            "edge_b": edge_b,
            "dest_node": dest_node,
            "eta_delta_min": result["eta_delta_min"],
            "webhook_sent": result["webhook_sent"],
        }
        revision_row = {
            "revision_id": result["revision_id"],
            "closure_id": closure_id,
            "van_id": van_id,
            "eta_delta_min": result["eta_delta_min"],
            "path": list(result["path"]),
            "webhook_sent": result["webhook_sent"],
        }
        webhook_row = None
        if result["webhook_sent"]:
            webhook_row = {
                "closure_id": closure_id,
                "van_id": van_id,
                "revision_id": result["revision_id"],
                "eta_delta_min": result["eta_delta_min"],
            }
        self._storage.record_closure(closure_row, revision_row, webhook_row)

    def revisions(self, van_id):
        return 200, {
            "van_id": van_id,
            "revisions": self._closures.revisions_for(van_id),
        }

    def webhooks(self):
        return 200, {"webhooks": self._closures.webhook_log()}

    def alerts(self):
        return 200, {"alerts": self._alert_store.all()}

    def compartment_report(self, van_id):
        van = self._packer.van(van_id)
        if van is None:
            return unknown_van_pair(van_id)
        parcels = self._packer.all_parcels()
        return 200, {
            "van_id": van_id,
            "totals": compartment_totals(parcels, van_id),
            "utilisation": utilisation(van, parcels),
            "cap_kg": {
                "chilled": self._van_records[van_id].cap_for("chilled"),
                "frozen": self._van_records[van_id].cap_for("frozen"),
            },
        }

    def metrics_snapshot(self):
        snapshot = self._metrics.snapshot()
        snapshot["dataset"] = deep_copy(self._dataset_summary)
        snapshot["dataset_digest"] = digest_of(self._dataset_summary)
        snapshot["cache"] = self._cache.summary()
        snapshot["storage_counts"] = self._storage.counts()
        snapshot["canonical_health_bytes"] = len(
            canonical_json(self.health()[1])
        )
        return snapshot

    def http_handler_class(self):
        return self._handler_class

    def make_http_server(self, host=None, port=None):
        return make_server(
            lambda: self,
            host or self._config.api_host,
            self._config.api_port if port is None else port,
        )

    def dispatch_http(self, method, path, payload=None):
        return route_request(self, method, path, payload or {})

    def invalid_request_pair(self, message):
        return error_pair(InvalidRequest(message))


def create_service(dataset=None, seed=417144, config=None):
    return CourierService(dataset=dataset, seed=seed, config=config)
