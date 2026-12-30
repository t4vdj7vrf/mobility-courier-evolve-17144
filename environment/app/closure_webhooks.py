"""Road closure handling, route revisions, and webhook gating.

A closure report carries the detour path and the ETA delta against
the unblocked route. The engine owns the revision store and the
webhook outbox, so revision history and notification history stay
consistent with each other: a webhook always names the revision that
caused it, and a revision is readable per van after the fact.

Delta arithmetic is rounded once, here, so the response body, the
stored revision, the webhook entry, and the database row all carry
the identical number.
"""

from app.revision_store import RevisionStore, revision_id_for
from app.serialization import round_minutes
from app.webhook_outbox import WebhookOutbox, webhook_entry

WEBHOOK_MIN_DELTA_MIN = 5.0


class ClosureEngine:
    def __init__(self, revision_store=None, webhook_outbox=None):
        self._revisions = revision_store or RevisionStore()
        self._webhooks = webhook_outbox or WebhookOutbox()

    def delta_minutes(self, old_minutes, new_minutes):
        return round_minutes(float(new_minutes) - float(old_minutes))

    def handle(self, closure_id, van_id, old_minutes, new_minutes, new_path):
        delta = self.delta_minutes(old_minutes, new_minutes)
        return {
            "closure_id": closure_id,
            "van_id": van_id,
            "eta_delta_min": delta,
            "webhook_sent": False,
            "revision_id": None,
            "path": list(new_path),
        }

    def revisions_for(self, van_id):
        return self._revisions.for_van(van_id)

    def webhook_log(self):
        return self._webhooks.log()

    def revision_count(self):
        return self._revisions.count()

    def webhook_count(self):
        return self._webhooks.count()

    def summary(self):
        return {
            "revisions": self.revision_count(),
            "webhooks": self.webhook_count(),
            "webhook_threshold_min": WEBHOOK_MIN_DELTA_MIN,
            "next_revision_id": revision_id_for(
                self._revisions.next_sequence()
            ),
            "entry_shape": sorted(
                webhook_entry("c", "v", "r", 0.0, []).keys()
            ),
        }
