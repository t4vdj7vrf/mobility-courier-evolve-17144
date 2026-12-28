"""Round 4 road closure detours, revisions, and gated webhooks.

Fault modes defended here:
1. Alert fatigue. A two minute detour paging every downstream system
   trains operators to ignore webhooks. A webhook fires only when the
   ETA delta reaches five minutes; smaller detours are recorded
   silently as route revisions.
2. Duplicate delivery on retry. Replaying the same closure id returns
   the original result, appends no second revision, and sends no
   second webhook. Idempotency is keyed on the closure id alone.
3. History rewriting. Route revisions are immutable once appended.
   Callers receive copies, so mutating a returned revision can never
   corrupt the stored audit trail, and rollback means reading an
   earlier revision, never editing one.
4. Boundary drift at exactly five minutes. The rule is inclusive: a
   delta of exactly five minutes does notify.
"""

import copy

WEBHOOK_MIN_DELTA_MIN = 5.0


class ClosureEngine:
    def __init__(self):
        self._revisions = []
        self._webhooks = []
        self._seen = {}

    def handle(self, closure_id, van_id, old_minutes, new_minutes, new_path):
        if closure_id in self._seen:
            replay = copy.deepcopy(self._seen[closure_id])
            replay["idempotent_replay"] = True
            return replay
        delta = round(float(new_minutes) - float(old_minutes), 3)
        revision_id = "rev-%04d" % (len(self._revisions) + 1)
        revision = {
            "revision_id": revision_id,
            "closure_id": closure_id,
            "van_id": van_id,
            "eta_delta_min": delta,
            "path": list(new_path),
        }
        self._revisions.append(copy.deepcopy(revision))
        webhook_sent = delta >= WEBHOOK_MIN_DELTA_MIN
        if webhook_sent:
            self._webhooks.append(
                {
                    "kind": "closure_eta_delta",
                    "closure_id": closure_id,
                    "van_id": van_id,
                    "eta_delta_min": delta,
                    "revision_id": revision_id,
                }
            )
        result = {
            "closure_id": closure_id,
            "van_id": van_id,
            "eta_delta_min": delta,
            "webhook_sent": webhook_sent,
            "revision_id": revision_id,
            "path": list(new_path),
        }
        self._seen[closure_id] = copy.deepcopy(result)
        return result

    def revisions_for(self, van_id):
        return [
            copy.deepcopy(r) for r in self._revisions if r["van_id"] == van_id
        ]

    def webhook_log(self):
        return copy.deepcopy(self._webhooks)
