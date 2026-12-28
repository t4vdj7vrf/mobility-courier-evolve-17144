"""Round 3 dual temperature compartment caps.

Fault modes defended here:
1. Check then act races. Two dispatchers both see one free kilogram
   and both assign, overloading the chilled compartment. The capacity
   check and the insert happen inside one lock, so sixteen parallel
   assignments against a nearly full van yield exactly one success and
   fifteen conflicts, never an overload.
2. Cross compartment leakage. Chilled weight must not consume frozen
   capacity or the reverse; each temperature class is capped against
   its own compartment only.
3. Retry duplication. Reassigning the same parcel to the same van is
   an idempotent replay that returns the original success without
   double counting weight, so a client retry after a timeout is safe.
4. Boundary drift. A load exactly at cap is legal; one gram over is a
   conflict. The comparison is strict greater-than against the cap.
"""

import copy
import threading

CAPPED_CLASSES = ("chilled", "frozen")
EPSILON = 1e-9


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

    def _cap_for(self, van, temp_class):
        if temp_class == "chilled":
            return float(van["chilled_cap_kg"])
        if temp_class == "frozen":
            return float(van["frozen_cap_kg"])
        return None

    def assign(self, van_id, parcel):
        """Assign one parcel atomically. Returns (status, body)."""
        with self._lock:
            van = self._vans.get(van_id)
            if van is None:
                return 404, {"error": "unknown_van", "van_id": van_id}
            for existing in self._parcels:
                if existing["parcel_id"] == parcel["parcel_id"]:
                    if existing["van_id"] == van_id:
                        return 201, {
                            "parcel_id": parcel["parcel_id"],
                            "van_id": van_id,
                            "idempotent_replay": True,
                        }
                    return 409, {
                        "error": "parcel_on_other_van",
                        "parcel_id": parcel["parcel_id"],
                    }
            temp_class = parcel["temp_class"]
            cap = self._cap_for(van, temp_class)
            if cap is not None:
                loaded = self.totals(van_id)[temp_class]
                if loaded + float(parcel["weight_kg"]) > cap + EPSILON:
                    return 409, {
                        "error": "thermal_cap_exceeded",
                        "van_id": van_id,
                        "temp_class": temp_class,
                        "cap_kg": cap,
                        "loaded_kg": loaded,
                    }
            record = dict(parcel)
            record["van_id"] = van_id
            self._parcels.append(record)
            return 201, {"parcel_id": record["parcel_id"], "van_id": van_id}
