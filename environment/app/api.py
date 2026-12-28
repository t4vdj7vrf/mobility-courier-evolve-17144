"""Service facade wiring router, SLA engine, packer, and closures.

Boundary invariants defended here:
1. The Round 1 manifest contract is frozen. Key set, key order, and
   parcel order survive every later round, so old clients keep working
   while new behaviour lands behind new endpoints.
2. Every method returns a (status, body) pair and never raises for a
   domain error. A bad van id is a 404 value, not an exception that
   could tear down a worker mid request.
3. The core runs on the standard library alone. FastAPI is an optional
   transport skin; if it is absent the domain rules still execute and
   remain fully testable, which isolates transport failure from
   dispatch correctness.
"""

import copy
import math

from app.cargo_packer import CargoPacker
from app.closure_webhooks import ClosureEngine
from app.router import Graph
from app.seed_data import generate_dataset
from app.sla_engine import plan_route

MANIFEST_PARCEL_KEYS = (
    "parcel_id",
    "seq",
    "temp_class",
    "weight_kg",
    "priority",
    "node",
)


class CourierService:
    def __init__(self, dataset=None, seed=417144):
        data = dataset if dataset is not None else generate_dataset(seed)
        self._graph = Graph(data["edges"])
        self._packer = CargoPacker(data["vans"], data["parcels"])
        self._closures = ClosureEngine()
        self._alerts = []
        self._node_count = len(self._graph.nodes())
        self._parcel_count = len(data["parcels"])

    def health(self):
        return 200, {
            "status": "ok",
            "vans": len(self._packer.van_ids()),
            "parcels": self._parcel_count,
            "nodes": self._node_count,
        }

    def manifest(self, van_id):
        """Round 1 contract. Shape and ordering must never drift."""
        if self._packer.van(van_id) is None:
            return 404, {"error": "unknown_van", "van_id": van_id}
        parcels = []
        total = 0.0
        for parcel in self._packer.parcels_for(van_id):
            parcels.append({key: parcel[key] for key in MANIFEST_PARCEL_KEYS})
            total += float(parcel["weight_kg"])
        body = {
            "van_id": van_id,
            "parcels": parcels,
            "total_weight_kg": round(total, 3),
            "parcel_count": len(parcels),
        }
        return 200, body

    def plan_dispatch(self, van_id, now_min=0.0):
        van = self._packer.van(van_id)
        if van is None:
            return 404, {"error": "unknown_van", "van_id": van_id}
        parcels = self._packer.parcels_for(van_id)
        plan = plan_route(
            parcels,
            van["start_node"],
            lambda a, b: self._graph.travel_minutes(a, b),
            now_min,
        )
        # Alert storage is idempotent: replanning the same state must
        # not duplicate alert rows, so a retried request is safe.
        known = {(a["parcel_id"], a["eta_min"]) for a in self._alerts}
        for alert in plan["alerts"]:
            marker = (alert["parcel_id"], alert["eta_min"])
            if marker not in known:
                self._alerts.append(dict(alert))
                known.add(marker)
        body = {
            "van_id": van_id,
            "order": plan["order"],
            "etas": plan["etas"],
            "alerts": plan["alerts"],
        }
        return 200, body

    def assign_parcel(self, van_id, parcel):
        status, body = self._packer.assign(van_id, parcel)
        if status == 201:
            self._parcel_count += 1
        return status, body

    def post_closure(self, closure_id, van_id, edge_a, edge_b, dest_node):
        van = self._packer.van(van_id)
        if van is None:
            return 404, {"error": "unknown_van", "van_id": van_id}
        old_minutes, _old_path = self._graph.shortest_path(
            van["start_node"], dest_node
        )
        new_minutes, new_path = self._graph.shortest_path(
            van["start_node"], dest_node, blocked_edges=[(edge_a, edge_b)]
        )
        if math.isinf(new_minutes):
            # No detour exists. Refuse cleanly and record nothing, so a
            # retry after the road reopens starts from a clean slate.
            return 422, {
                "error": "no_route",
                "closure_id": closure_id,
                "van_id": van_id,
            }
        result = self._closures.handle(
            closure_id, van_id, old_minutes, new_minutes, new_path
        )
        return 200, result

    def revisions(self, van_id):
        return 200, {"van_id": van_id, "revisions": self._closures.revisions_for(van_id)}

    def webhooks(self):
        return 200, {"webhooks": self._closures.webhook_log()}

    def alerts(self):
        return 200, {"alerts": copy.deepcopy(self._alerts)}


def create_fastapi_app(service=None):
    """Optional HTTP transport. Imported lazily for failure isolation."""
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    svc = service if service is not None else CourierService()
    web = FastAPI(title="Cold-chain courier dispatch")

    def respond(pair):
        status, body = pair
        return JSONResponse(status_code=status, content=body)

    @web.get("/api/v1/health")
    def health():
        return respond(svc.health())

    @web.get("/api/v1/manifests/{van_id}")
    def manifest(van_id: str):
        return respond(svc.manifest(van_id))

    @web.post("/api/v1/dispatch/plan")
    def plan(payload: dict):
        return respond(
            svc.plan_dispatch(payload["van_id"], payload.get("now_min", 0.0))
        )

    @web.post("/api/v1/vans/{van_id}/parcels")
    def assign(van_id: str, payload: dict):
        return respond(svc.assign_parcel(van_id, payload))

    @web.post("/api/v1/closures")
    def closure(payload: dict):
        return respond(
            svc.post_closure(
                payload["closure_id"],
                payload["van_id"],
                payload["edge_a"],
                payload["edge_b"],
                payload["dest_node"],
            )
        )

    @web.get("/api/v1/vans/{van_id}/revisions")
    def revisions(van_id: str):
        return respond(svc.revisions(van_id))

    @web.get("/api/v1/webhooks")
    def webhooks():
        return respond(svc.webhooks())

    @web.get("/api/v1/alerts")
    def alerts():
        return respond(svc.alerts())

    return web


try:
    fastapi_app = create_fastapi_app()
except Exception:
    # Transport unavailable must not break the domain core.
    fastapi_app = None
