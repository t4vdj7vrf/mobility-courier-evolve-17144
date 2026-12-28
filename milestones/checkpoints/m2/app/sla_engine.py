"""Round 2 priority SLA planning.

Fault modes defended here:
1. An urgent medical drop queued behind economy stops because manifest
   sequence was treated as dispatch order. Urgent parcels preempt.
2. A tight urgent deadline discovered only after the van is late. Any
   urgent parcel whose slack falls below ten minutes raises an alert at
   plan time, while rerouting is still possible.
3. Boundary drift at exactly ten minutes of slack. The rule is strict:
   slack below ten alerts, slack of exactly ten does not. Pinning the
   boundary in one named constant keeps the rule auditable and keeps
   economy parcels, however tight, out of the medical alert stream.
"""

SLA_ALERT_SLACK_MIN = 10.0
URGENT = "urgent_medical"


def plan_route(parcels, start_node, travel, now_min):
    """Return order, per parcel ETAs, and SLA alerts for one van.

    Ordering invariant: every urgent parcel precedes every economy
    parcel; urgent parcels run earliest deadline first; economy parcels
    keep manifest sequence so Round 1 behaviour is preserved where the
    new rule does not apply.
    """
    urgent = sorted(
        (p for p in parcels if p["priority"] == URGENT),
        key=lambda p: (p["deadline_min"], p["seq"]),
    )
    economy = sorted(
        (p for p in parcels if p["priority"] != URGENT),
        key=lambda p: p["seq"],
    )
    ordered = urgent + economy
    etas = {}
    alerts = []
    cursor_node = start_node
    cursor_min = float(now_min)
    for parcel in ordered:
        cursor_min += travel(cursor_node, parcel["node"])
        eta = round(cursor_min, 3)
        etas[parcel["parcel_id"]] = eta
        slack = round(float(parcel["deadline_min"]) - eta, 3)
        if parcel["priority"] == URGENT and slack < SLA_ALERT_SLACK_MIN:
            alerts.append(
                {
                    "parcel_id": parcel["parcel_id"],
                    "kind": "sla_alert",
                    "eta_min": eta,
                    "deadline_min": float(parcel["deadline_min"]),
                    "slack_min": slack,
                }
            )
        cursor_node = parcel["node"]
    return {
        "order": [p["parcel_id"] for p in ordered],
        "etas": etas,
        "alerts": alerts,
    }
