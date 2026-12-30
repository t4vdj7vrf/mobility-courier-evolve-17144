"""Idempotent storage for SLA alert rows.

Planning is a read that also records. A dispatcher whose request
times out will plan again, and the second plan must observe the same
stored alerts as the first rather than a duplicated storm. Rows are
keyed by parcel and ETA, inserted at most once, and handed out as
deep copies so callers cannot rewrite history by mutating a result.
"""

import threading

from app.serialization import deep_copy


class AlertStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._rows = []
        self._markers = set()

    def record(self, alerts):
        """Insert new alert rows; return only the rows actually added."""
        added = []
        with self._lock:
            for alert in alerts:
                marker = (alert["parcel_id"], alert["eta_min"])
                if marker in self._markers:
                    continue
                row = deep_copy(alert)
                self._rows.append(row)
                self._markers.add(marker)
                added.append(deep_copy(row))
        return added

    def all(self):
        with self._lock:
            return deep_copy(self._rows)

    def for_parcel(self, parcel_id):
        with self._lock:
            return deep_copy(
                [r for r in self._rows if r["parcel_id"] == parcel_id]
            )

    def count(self):
        with self._lock:
            return len(self._rows)

    def clear(self):
        with self._lock:
            self._rows.clear()
            self._markers.clear()


def alert_marker(alert):
    return (alert["parcel_id"], alert["eta_min"])
