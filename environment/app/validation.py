"""Input validation at the facade boundary.

Validation is strict about shape and permissive about nothing else.
A parcel with a missing identifier, a non positive weight, or an
unknown temperature class is rejected as a value, never stored, and
never allowed to poison compartment totals or planning order. The
same checks run for seed data at construction, so a corrupt fixture
fails loudly at startup instead of mid route.
"""

from app.errors import InvalidParcel, InvalidRequest
from app.models import PRIORITIES, TEMP_CLASSES

PARCEL_REQUIRED = (
    "parcel_id",
    "seq",
    "temp_class",
    "weight_kg",
    "priority",
    "node",
)


def validate_parcel(record):
    """Return a cleaned parcel dict or raise InvalidParcel."""
    if not isinstance(record, dict):
        raise InvalidParcel("parcel payload must be an object")
    missing = [key for key in PARCEL_REQUIRED if key not in record]
    if missing:
        raise InvalidParcel(
            "parcel payload missing fields", missing=missing
        )
    parcel_id = str(record["parcel_id"]).strip()
    if not parcel_id:
        raise InvalidParcel("parcel_id must not be empty")
    temp_class = str(record["temp_class"])
    if temp_class not in TEMP_CLASSES:
        raise InvalidParcel(
            "unknown temp_class", temp_class=temp_class
        )
    priority = str(record["priority"])
    if priority not in PRIORITIES:
        raise InvalidParcel("unknown priority", priority=priority)
    try:
        weight = float(record["weight_kg"])
        seq = int(record["seq"])
        deadline = float(record.get("deadline_min", 0.0))
    except (TypeError, ValueError):
        raise InvalidParcel("parcel numeric fields are malformed")
    if weight <= 0:
        raise InvalidParcel("weight_kg must be positive")
    node = str(record["node"]).strip()
    if not node:
        raise InvalidParcel("node must not be empty")
    cleaned = dict(record)
    cleaned.update(
        parcel_id=parcel_id,
        seq=seq,
        temp_class=temp_class,
        weight_kg=weight,
        priority=priority,
        node=node,
        deadline_min=deadline,
    )
    return cleaned


def validate_dataset(dataset):
    """Check structural invariants of a whole dataset mapping."""
    for key in ("vans", "parcels", "edges"):
        if key not in dataset:
            raise InvalidRequest("dataset missing section", section=key)
    van_ids = [v["van_id"] for v in dataset["vans"]]
    if len(van_ids) != len(set(van_ids)):
        raise InvalidRequest("duplicate van ids in dataset")
    for parcel in dataset["parcels"]:
        validate_parcel(parcel)
    for edge in dataset["edges"]:
        if float(edge["minutes"]) < 0:
            raise InvalidRequest("edge minutes must be non-negative")
    return True


def validate_closure_fields(closure_id, edge_a, edge_b, dest_node):
    fields = {
        "closure_id": closure_id,
        "edge_a": edge_a,
        "edge_b": edge_b,
        "dest_node": dest_node,
    }
    empty = [name for name, value in fields.items() if not str(value).strip()]
    if empty:
        raise InvalidRequest("closure fields must not be empty", fields=empty)
    return True


def validate_now_min(now_min):
    try:
        value = float(now_min)
    except (TypeError, ValueError):
        raise InvalidRequest("now_min must be numeric")
    if value < 0:
        raise InvalidRequest("now_min must not be negative")
    return value
