"""Deterministic synthetic fixtures for the courier domain.

Every identifier here is invented by a seeded generator. There is no
real customer, address, or credential material anywhere in the dataset,
so a leaked fixture can never become a privacy incident. The same seed
always produces byte identical data, which keeps test failures
reproducible and makes checkpoint hashes meaningful.
"""

import random

SEED = 417144
NODE_COUNT = 120
VAN_COUNT = 16
PARCEL_COUNT = 900


def _node(index):
    return "node-%03d" % index


def generate_dataset(seed=SEED):
    """Build the full synthetic dataset for one service instance."""
    rng = random.Random(seed)
    edges = []
    seen = set()

    def add_edge(a, b, minutes):
        key = (a, b) if a <= b else (b, a)
        if a == b or key in seen:
            return
        seen.add(key)
        edges.append({"a": a, "b": b, "minutes": round(minutes, 2)})

    # A ring plus chords keeps the graph connected even after any single
    # closure, which is the failure case Round 4 rerouting must survive.
    for i in range(NODE_COUNT):
        add_edge(_node(i), _node((i + 1) % NODE_COUNT), rng.uniform(2.0, 6.0))
    for i in range(0, NODE_COUNT, 3):
        add_edge(_node(i), _node((i + 7) % NODE_COUNT), rng.uniform(4.0, 11.0))
    for i in range(0, NODE_COUNT, 11):
        add_edge(_node(i), _node((i + 23) % NODE_COUNT), rng.uniform(8.0, 18.0))

    vans = []
    for v in range(VAN_COUNT):
        vans.append(
            {
                "van_id": "van-%02d" % (v + 1),
                "start_node": _node((v * 7) % NODE_COUNT),
                "chilled_cap_kg": 120.0,
                "frozen_cap_kg": 80.0,
            }
        )

    temp_classes = ["ambient", "chilled", "frozen"]
    parcels = []
    per_van_seq = {van["van_id"]: 0 for van in vans}
    for p in range(PARCEL_COUNT):
        van = vans[p % VAN_COUNT]
        per_van_seq[van["van_id"]] += 1
        urgent = rng.random() < 0.08
        parcels.append(
            {
                "parcel_id": "parcel-%04d" % (p + 1),
                "van_id": van["van_id"],
                "seq": per_van_seq[van["van_id"]],
                "temp_class": temp_classes[rng.randrange(3)],
                "weight_kg": round(rng.uniform(0.4, 3.0), 2),
                "priority": "urgent_medical" if urgent else "economy",
                "node": _node(rng.randrange(NODE_COUNT)),
                "deadline_min": round(rng.uniform(45.0, 480.0), 2),
            }
        )

    return {"edges": edges, "vans": vans, "parcels": parcels}
