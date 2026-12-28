"""Round 1 cargo assignment: record parcels against vans.

This baseline predates the Round 3 dual temperature compartment caps.
It accepts every assignment, so a van can be silently overloaded. The
Round 3 work adds atomic chilled and frozen capacity checks while
keeping the assignment result shape stable for existing callers.
"""

import copy
import threading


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
        mine = [p for p in self._parcels if p["van_id"] == van_id]
        mine.sort(key=lambda p: p["seq"])
        return copy.deepcopy(mine)

    def totals(self, van_id):
        totals = {"ambient": 0.0, "chilled": 0.0, "frozen": 0.0}
        for parcel in self._parcels:
            if parcel["van_id"] == van_id:
                totals[parcel["temp_class"]] += float(parcel["weight_kg"])
        return {k: round(v, 3) for k, v in totals.items()}

    def assign(self, van_id, parcel):
        """Assign one parcel. Returns (status, body)."""
        with self._lock:
            if van_id not in self._vans:
                return 404, {"error": "unknown_van", "van_id": van_id}
            record = dict(parcel)
            record["van_id"] = van_id
            self._parcels.append(record)
            return 201, {"parcel_id": record["parcel_id"], "van_id": van_id}
