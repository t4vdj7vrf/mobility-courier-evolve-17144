"""Process local counters for dispatch operations.

Counters are deliberately boring: a lock guarded dictionary of named
integers plus a small set of gauges. They exist so operators can tell
whether retries, rejections, and notifications are moving, and so the
health surface can prove the service actually processed work rather
than merely starting. No counter ever carries a parcel or van id, so
cardinality stays bounded no matter how large the fleet grows.
"""

import threading
import time


class MetricsRegistry:
    def __init__(self, clock=None):
        self._lock = threading.Lock()
        self._counters = {}
        self._gauges = {}
        self._started_at = (clock or time.monotonic)()
        self._clock = clock or time.monotonic

    def increment(self, name, amount=1):
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + amount
            return self._counters[name]

    def set_gauge(self, name, value):
        with self._lock:
            self._gauges[name] = value

    def counter(self, name):
        with self._lock:
            return self._counters.get(name, 0)

    def snapshot(self):
        with self._lock:
            counters = dict(sorted(self._counters.items()))
            gauges = dict(sorted(self._gauges.items()))
        return {
            "counters": counters,
            "gauges": gauges,
            "uptime_sec": round(self._clock() - self._started_at, 3),
        }

    def reset(self):
        with self._lock:
            self._counters.clear()
            self._gauges.clear()


def operation_names():
    """The closed set of counter names the facade may emit."""
    return (
        "manifest_reads",
        "plans_computed",
        "alerts_recorded",
        "assignments_accepted",
        "assignments_rejected",
        "closures_recorded",
        "webhooks_emitted",
        "health_checks",
    )
