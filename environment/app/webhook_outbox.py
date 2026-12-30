"""Webhook outbox for material closure delays.

Downstream systems want one notification for a material delay and
silence for a trivial one. The outbox records each emitted webhook
exactly once per closure, so a replayed closure request cannot fan
out duplicate notifications, and the log doubles as the evidence
that the threshold gate fired when it should have.
"""

import threading

from app.serialization import deep_copy


class WebhookOutbox:
    def __init__(self):
        self._lock = threading.Lock()
        self._entries = []
        self._closure_ids = set()

    def emit(self, entry):
        """Record a webhook once per closure; return True when new."""
        with self._lock:
            closure_id = entry["closure_id"]
            if closure_id in self._closure_ids:
                return False
            self._entries.append(deep_copy(entry))
            self._closure_ids.add(closure_id)
            return True

    def log(self):
        with self._lock:
            return deep_copy(self._entries)

    def count(self):
        with self._lock:
            return len(self._entries)

    def for_van(self, van_id):
        with self._lock:
            return deep_copy(
                [e for e in self._entries if e["van_id"] == van_id]
            )


def webhook_entry(closure_id, van_id, revision_id, eta_delta_min, path):
    return {
        "closure_id": closure_id,
        "van_id": van_id,
        "revision_id": revision_id,
        "eta_delta_min": eta_delta_min,
        "path": list(path),
        "kind": "closure_detour",
    }
