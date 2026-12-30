"""Domain records as immutable dataclasses.

Records cross module boundaries as plain dictionaries because that is
the wire shape clients already consume. Inside the package, converting
through these dataclasses at construction time catches malformed seed
data early and gives every module the same field names and types.
Conversion back to dictionaries is explicit and key ordered where the
contract requires it.
"""

from dataclasses import dataclass, field

TEMP_CLASSES = ("ambient", "chilled", "frozen")
PRIORITIES = ("economy", "urgent_medical")


@dataclass(frozen=True)
class Van:
    van_id: str
    start_node: str
    chilled_cap_kg: float
    frozen_cap_kg: float

    @classmethod
    def from_dict(cls, record):
        return cls(
            van_id=str(record["van_id"]),
            start_node=str(record["start_node"]),
            chilled_cap_kg=float(record["chilled_cap_kg"]),
            frozen_cap_kg=float(record["frozen_cap_kg"]),
        )

    def to_dict(self):
        return {
            "van_id": self.van_id,
            "start_node": self.start_node,
            "chilled_cap_kg": self.chilled_cap_kg,
            "frozen_cap_kg": self.frozen_cap_kg,
        }

    def cap_for(self, temp_class):
        if temp_class == "chilled":
            return self.chilled_cap_kg
        if temp_class == "frozen":
            return self.frozen_cap_kg
        return None


@dataclass(frozen=True)
class Parcel:
    parcel_id: str
    van_id: str
    seq: int
    temp_class: str
    weight_kg: float
    priority: str
    node: str
    deadline_min: float = 0.0

    @classmethod
    def from_dict(cls, record, van_id=None):
        return cls(
            parcel_id=str(record["parcel_id"]),
            van_id=str(van_id or record.get("van_id", "")),
            seq=int(record["seq"]),
            temp_class=str(record["temp_class"]),
            weight_kg=float(record["weight_kg"]),
            priority=str(record.get("priority", "economy")),
            node=str(record["node"]),
            deadline_min=float(record.get("deadline_min", 0.0)),
        )

    def to_dict(self):
        return {
            "parcel_id": self.parcel_id,
            "van_id": self.van_id,
            "seq": self.seq,
            "temp_class": self.temp_class,
            "weight_kg": self.weight_kg,
            "priority": self.priority,
            "node": self.node,
            "deadline_min": self.deadline_min,
        }

    @property
    def is_urgent(self):
        return self.priority == "urgent_medical"

    @property
    def is_thermal(self):
        return self.temp_class in ("chilled", "frozen")


@dataclass(frozen=True)
class RoadEdge:
    a: str
    b: str
    minutes: float

    @classmethod
    def from_dict(cls, record):
        return cls(
            a=str(record["a"]),
            b=str(record["b"]),
            minutes=float(record["minutes"]),
        )

    def to_dict(self):
        return {"a": self.a, "b": self.b, "minutes": self.minutes}

    def key(self):
        return (self.a, self.b) if self.a <= self.b else (self.b, self.a)


@dataclass(frozen=True)
class SlaAlert:
    parcel_id: str
    eta_min: float
    deadline_min: float
    slack_min: float
    kind: str = "sla_alert"

    def to_dict(self):
        return {
            "kind": self.kind,
            "parcel_id": self.parcel_id,
            "eta_min": self.eta_min,
            "deadline_min": self.deadline_min,
            "slack_min": self.slack_min,
        }

    def marker(self):
        return (self.parcel_id, self.eta_min)


@dataclass(frozen=True)
class RouteRevision:
    revision_id: str
    closure_id: str
    van_id: str
    eta_delta_min: float
    path: tuple = field(default_factory=tuple)
    webhook_sent: bool = False

    def to_dict(self):
        return {
            "revision_id": self.revision_id,
            "closure_id": self.closure_id,
            "van_id": self.van_id,
            "eta_delta_min": self.eta_delta_min,
            "path": list(self.path),
            "webhook_sent": self.webhook_sent,
        }


def normalise_dataset(dataset):
    """Convert a raw dataset mapping into typed records and back.

    The round trip proves every record carries the fields the domain
    relies on, and normalises numeric types so later comparisons do
    not depend on whether a caller passed ints or floats.
    """
    vans = [Van.from_dict(v).to_dict() for v in dataset["vans"]]
    parcels = [Parcel.from_dict(p).to_dict() for p in dataset["parcels"]]
    edges = [RoadEdge.from_dict(e).to_dict() for e in dataset["edges"]]
    return {"vans": vans, "parcels": parcels, "edges": edges}
