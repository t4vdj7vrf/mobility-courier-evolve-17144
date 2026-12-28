"""Round 1 dispatch planning: manifest sequence order only.

This baseline predates the Round 2 priority SLA change request. It
plans stops in manifest sequence order and emits no alerts. The Round 2
work replaces the ordering rule and adds slack based alerting without
changing the shape of the returned plan.
"""

SLA_ALERT_SLACK_MIN = 10.0


def plan_route(parcels, start_node, travel, now_min):
    """Return order, per parcel ETAs, and alerts for one van."""
    ordered = sorted(parcels, key=lambda p: p["seq"])
    etas = {}
    cursor_node = start_node
    cursor_min = float(now_min)
    for parcel in ordered:
        cursor_min += travel(cursor_node, parcel["node"])
        etas[parcel["parcel_id"]] = round(cursor_min, 3)
        cursor_node = parcel["node"]
    return {
        "order": [p["parcel_id"] for p in ordered],
        "etas": etas,
        "alerts": [],
    }
