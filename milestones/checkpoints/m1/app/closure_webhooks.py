"""Round 1 closure handling: report the ETA delta, nothing more.

This baseline predates the Round 4 road closure change request. It
computes how much slower the detour is but records no route revision
and sends no webhook, so downstream systems never learn about a
closure. The Round 4 work adds immutable revisions, idempotent replay,
and threshold gated webhooks.
"""

WEBHOOK_MIN_DELTA_MIN = 5.0


class ClosureEngine:
    def __init__(self):
        self._revisions = []
        self._webhooks = []

    def handle(self, closure_id, van_id, old_minutes, new_minutes, new_path):
        delta = round(float(new_minutes) - float(old_minutes), 3)
        return {
            "closure_id": closure_id,
            "van_id": van_id,
            "eta_delta_min": delta,
            "webhook_sent": False,
            "revision_id": None,
            "path": list(new_path),
        }

    def revisions_for(self, van_id):
        return [dict(r) for r in self._revisions if r["van_id"] == van_id]

    def webhook_log(self):
        return [dict(w) for w in self._webhooks]
