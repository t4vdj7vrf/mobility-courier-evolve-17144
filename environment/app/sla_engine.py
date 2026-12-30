"""Dispatch planning and service level alerting.

A plan is a pure function of the parcel set, the van start node, the
travel time oracle, and the current minute. Planning never mutates
cargo, so replanning unchanged state returns the same order and the
same ETAs, and a client retry after a timeout is indistinguishable
from a single request. Alert rows produced by a plan are handed to
the alert store by the facade, which owns deduplication.

ETA accumulation walks leg by leg from the start node through each
stop in planned order, starting at now_min. Slack for a parcel is
its deadline minus its ETA.
"""

from app.models import SlaAlert
from app.serialization import round_minutes

SLA_ALERT_SLACK_MIN = 10.0
URGENT_PRIORITY = "urgent_medical"


def sequence_order(parcels):
    """Manifest sequence order, the stable base ordering."""
    return sorted(parcels, key=lambda p: (p["seq"], p["parcel_id"]))


def compute_etas(ordered, start_node, travel, now_min):
    etas = {}
    cursor_node = start_node
    cursor_min = float(now_min)
    for parcel in ordered:
        cursor_min += travel(cursor_node, parcel["node"])
        etas[parcel["parcel_id"]] = round_minutes(cursor_min)
        cursor_node = parcel["node"]
    return etas


def slack_for(parcel, eta_min):
    return round_minutes(float(parcel["deadline_min"]) - float(eta_min))


def build_alert(parcel, eta_min):
    return SlaAlert(
        parcel_id=parcel["parcel_id"],
        eta_min=eta_min,
        deadline_min=float(parcel["deadline_min"]),
        slack_min=slack_for(parcel, eta_min),
    ).to_dict()


def plan_route(parcels, start_node, travel, now_min):
    """Return order, per parcel ETAs, and alerts for one van."""
    ordered = sequence_order(parcels)
    etas = compute_etas(ordered, start_node, travel, now_min)
    return {
        "order": [p["parcel_id"] for p in ordered],
        "etas": etas,
        "alerts": [],
    }


def plan_summary(plan):
    return {
        "stops": len(plan["order"]),
        "alerts": len(plan["alerts"]),
        "last_eta_min": max(plan["etas"].values()) if plan["etas"] else 0.0,
    }
