"""The frozen Round 1 manifest contract.

Manifest shape is a compatibility promise. Body keys, parcel keys,
and parcel order are fixed here in one place so every later feature
(planning, capacity, closures) can evolve behind other endpoints
without drifting the payload existing clients parse. A manifest for
unchanged cargo is byte identical before and after any other round.
"""

from app.serialization import ordered_subset, round_weight

MANIFEST_BODY_KEYS = ("van_id", "parcels", "total_weight_kg", "parcel_count")
MANIFEST_PARCEL_KEYS = (
    "parcel_id",
    "seq",
    "temp_class",
    "weight_kg",
    "priority",
    "node",
)


def build_manifest(van_id, parcels):
    """Assemble the manifest body from parcels already sorted by seq."""
    entries = []
    total = 0.0
    for parcel in parcels:
        entries.append(ordered_subset(parcel, MANIFEST_PARCEL_KEYS))
        total += float(parcel["weight_kg"])
    return {
        "van_id": van_id,
        "parcels": entries,
        "total_weight_kg": round_weight(total),
        "parcel_count": len(entries),
    }


def manifest_parcel_ids(body):
    return [entry["parcel_id"] for entry in body["parcels"]]


def manifest_is_well_formed(body):
    """Structural check used by audits and the HTTP layer self test."""
    if list(body.keys()) != list(MANIFEST_BODY_KEYS):
        return False
    seqs = []
    for entry in body["parcels"]:
        if list(entry.keys()) != list(MANIFEST_PARCEL_KEYS):
            return False
        seqs.append(entry["seq"])
    if seqs != sorted(seqs):
        return False
    return body["parcel_count"] == len(body["parcels"])
