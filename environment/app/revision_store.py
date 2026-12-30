"""Append only route revision history.

Every accepted closure appends exactly one revision. Revisions are
never edited or deleted in process, and readers receive deep copies,
so mutating a returned revision cannot rewrite stored history. That
immutability is the audit trail downstream systems reconcile against
when a detour is disputed after the fact.
"""

import threading

from app.serialization import deep_copy


class RevisionStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._revisions = []
        self._by_closure = {}

    def append(self, revision):
        """Append a revision unless its closure already recorded one."""
        with self._lock:
            existing = self._by_closure.get(revision["closure_id"])
            if existing is not None:
                return deep_copy(existing), False
            row = deep_copy(revision)
            self._revisions.append(row)
            self._by_closure[row["closure_id"]] = row
            return deep_copy(row), True

    def for_van(self, van_id):
        with self._lock:
            return deep_copy(
                [r for r in self._revisions if r["van_id"] == van_id]
            )

    def by_closure(self, closure_id):
        with self._lock:
            row = self._by_closure.get(closure_id)
            return deep_copy(row) if row is not None else None

    def count(self):
        with self._lock:
            return len(self._revisions)

    def next_sequence(self):
        with self._lock:
            return len(self._revisions) + 1


def revision_id_for(sequence):
    return "rev-%04d" % int(sequence)
