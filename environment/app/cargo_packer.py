"""Cargo assignment and compartment load tracking.

The packer owns the parcel ledger. Every mutation runs under one
lock, so concurrent assignment requests serialise and each observes
the committed result of the previous one. Reads hand out deep copies
sorted by manifest sequence, keeping callers from mutating the ledger
through a returned record.

Compartment totals delegate to app.thermal, the single definition of
chilled and frozen load, so the packer, the health surface, and the
database trigger all account weight the same way.
"""

import threading

from app import thermal
from app.errors import unknown_van_pair
from app.serialization import deep_copy


class CargoPacker:
    def __init__(self, vans, parcels):
        self._vans = {v["van_id"]: dict(v) for v in vans}
        self._parcels = [dict(p) for p in parcels]
        self._lock = threading.Lock()

    def van_ids(self):
        return sorted(self._vans)

    def van(self, van_id):
        found = self._vans.get(van_id)
        return dict(found) if found else None

    def parcels_for(self, van_id):
        with self._lock:
            mine = [p for p in self._parcels if p["van_id"] == van_id]
        mine.sort(key=lambda p: (p["seq"], p["parcel_id"]))
        return deep_copy(mine)

    def all_parcels(self):
        with self._lock:
            return deep_copy(self._parcels)

    def parcel_count(self):
        with self._lock:
            return len(self._parcels)

    def find_parcel(self, parcel_id):
        with self._lock:
            for parcel in self._parcels:
                if parcel["parcel_id"] == parcel_id:
                    return dict(parcel)
        return None

    def totals(self, van_id):
        with self._lock:
            snapshot = [dict(p) for p in self._parcels]
        return thermal.compartment_totals(snapshot, van_id)

    def utilisation(self, van_id):
        van = self.van(van_id)
        if van is None:
            return None
        with self._lock:
            snapshot = [dict(p) for p in self._parcels]
        return thermal.utilisation(van, snapshot)

    def assign(self, van_id, parcel):
        """Assign one parcel. Returns (status, body)."""
        with self._lock:
            if van_id not in self._vans:
                return unknown_van_pair(van_id)
            record = dict(parcel)
            record["van_id"] = van_id
            self._parcels.append(record)
            return 201, {"parcel_id": record["parcel_id"], "van_id": van_id}
