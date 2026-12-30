"""Deterministic synthetic fixtures for the courier domain.

Every identifier here is invented by a seeded generator. There is no
real customer, address, or credential material anywhere in the
dataset, so a leaked fixture can never become a privacy incident.
The same seed always produces byte identical data, which keeps test
failures reproducible and makes checkpoint hashes meaningful.

The road graph is a ring plus two chord families. That topology stays
connected after any single edge closure, which is the failure case
detour routing must survive, while still producing detours with a
wide spread of ETA deltas for threshold testing.
"""

import random

from app.serialization import digest_of

SEED = 417144
NODE_COUNT = 120
VAN_COUNT = 16
PARCEL_COUNT = 900
CHILLED_CAP_KG = 120.0
FROZEN_CAP_KG = 80.0
URGENT_FRACTION = 0.08


def node_name(index):
    return "node-%03d" % index


def _build_edges(rng):
    edges = []
    seen = set()

    def add_edge(a, b, minutes):
        key = (a, b) if a <= b else (b, a)
        if a == b or key in seen:
            return
        seen.add(key)
        edges.append({"a": a, "b": b, "minutes": round(minutes, 2)})

    for i in range(NODE_COUNT):
        add_edge(node_name(i), node_name((i + 1) % NODE_COUNT),
                 rng.uniform(2.0, 6.0))
    for i in range(0, NODE_COUNT, 3):
        add_edge(node_name(i), node_name((i + 7) % NODE_COUNT),
                 rng.uniform(4.0, 11.0))
    for i in range(0, NODE_COUNT, 11):
        add_edge(node_name(i), node_name((i + 23) % NODE_COUNT),
                 rng.uniform(8.0, 18.0))
    return edges


def _build_vans():
    vans = []
    for v in range(VAN_COUNT):
        vans.append(
            {
                "van_id": "van-%02d" % (v + 1),
                "start_node": node_name((v * 7) % NODE_COUNT),
                "chilled_cap_kg": CHILLED_CAP_KG,
                "frozen_cap_kg": FROZEN_CAP_KG,
            }
        )
    return vans


def _build_parcels(rng, vans):
    temp_classes = ["ambient", "chilled", "frozen"]
    parcels = []
    per_van_seq = {van["van_id"]: 0 for van in vans}
    for p in range(PARCEL_COUNT):
        van = vans[p % VAN_COUNT]
        per_van_seq[van["van_id"]] += 1
        urgent = rng.random() < URGENT_FRACTION
        parcels.append(
            {
                "parcel_id": "parcel-%04d" % (p + 1),
                "van_id": van["van_id"],
                "seq": per_van_seq[van["van_id"]],
                "temp_class": temp_classes[rng.randrange(3)],
                "weight_kg": round(rng.uniform(0.4, 3.0), 2),
                "priority": "urgent_medical" if urgent else "economy",
                "node": node_name(rng.randrange(NODE_COUNT)),
                "deadline_min": round(rng.uniform(45.0, 480.0), 2),
            }
        )
    return parcels


def generate_dataset(seed=SEED):
    """Build the full synthetic dataset for one service instance."""
    rng = random.Random(seed)
    edges = _build_edges(rng)
    vans = _build_vans()
    parcels = _build_parcels(rng, vans)
    return {"edges": edges, "vans": vans, "parcels": parcels}


def dataset_summary(dataset, seed=SEED):
    """Counts and digest recorded in the seed manifest."""
    nodes = set()
    for edge in dataset["edges"]:
        nodes.add(edge["a"])
        nodes.add(edge["b"])
    return {
        "seed": seed,
        "synthetic": True,
        "nodes": len(nodes),
        "edges": len(dataset["edges"]),
        "vans": len(dataset["vans"]),
        "parcels": len(dataset["parcels"]),
        "urgent_medical": sum(
            1 for p in dataset["parcels"]
            if p["priority"] == "urgent_medical"
        ),
        "sha256": digest_of(dataset),
    }


def seed_manifest(seed=SEED):
    return dataset_summary(generate_dataset(seed), seed=seed)
