"""Redis summary cache through the real redis-py client.

When REDIS_HOST is configured, manifest and plan summaries are cached
in a live Redis 7.2 server over TCP with redis.Redis, using setex for
bounded freshness, sadd for the van index, get for read back, and
delete for invalidation after assignment. Every client is closed in
a finally block so a failed cache operation never leaks a socket
into the next request.

Without REDIS_HOST the cache keeps entries in process memory with
the same expiry semantics. That mode serves offline unit tests; the
compose topology always sets REDIS_HOST, and the live integration
suite verifies keys, TTLs, and command counters with an independent
redis client.
"""

import threading
import time

from app.serialization import canonical_json, parse_json

MANIFEST_KEY = "courier:manifest:%s"
PLAN_KEY = "courier:plan:%s"
VAN_INDEX_KEY = "courier:vans"
ALERT_INDEX_KEY = "courier:alert-parcels"


class RedisCache:
    def __init__(self, config, clock=None):
        self._config = config
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._memory = {}
        self._memory_sets = {}

    @property
    def enabled(self):
        return self._config.redis_enabled

    def _client(self):
        import redis

        return redis.Redis(
            host=self._config.redis_host,
            port=self._config.redis_port,
            decode_responses=True,
            socket_connect_timeout=self._config.connect_timeout_sec,
            socket_timeout=self._config.connect_timeout_sec,
        )

    def health(self):
        if not self.enabled:
            return "local"
        client = self._client()
        try:
            return "ok" if client.ping() else "degraded"
        except Exception:
            return "unreachable"
        finally:
            client.close()

    def set_json(self, key, value, ttl_sec=None):
        ttl = int(ttl_sec or self._config.cache_ttl_sec)
        payload = canonical_json(value)
        if not self.enabled:
            with self._lock:
                self._memory[key] = (payload, self._clock() + ttl)
            return True
        client = self._client()
        try:
            client.setex(key, ttl, payload)
            return True
        finally:
            client.close()

    def get_json(self, key):
        if not self.enabled:
            with self._lock:
                entry = self._memory.get(key)
                if entry is None:
                    return None
                payload, expires_at = entry
                if self._clock() >= expires_at:
                    del self._memory[key]
                    return None
                return parse_json(payload)
        client = self._client()
        try:
            payload = client.get(key)
            return parse_json(payload) if payload is not None else None
        finally:
            client.close()

    def delete(self, key):
        if not self.enabled:
            with self._lock:
                self._memory.pop(key, None)
            return True
        client = self._client()
        try:
            client.delete(key)
            return True
        finally:
            client.close()

    def add_to_index(self, index_key, member):
        if not self.enabled:
            with self._lock:
                self._memory_sets.setdefault(index_key, set()).add(member)
            return True
        client = self._client()
        try:
            client.sadd(index_key, member)
            return True
        finally:
            client.close()

    def cache_manifest(self, van_id, body):
        self.set_json(MANIFEST_KEY % van_id, body)
        self.add_to_index(VAN_INDEX_KEY, van_id)
        return True

    def cache_plan(self, van_id, body):
        self.set_json(PLAN_KEY % van_id, body)
        for alert in body.get("alerts", []):
            self.add_to_index(ALERT_INDEX_KEY, alert["parcel_id"])
        return True

    def invalidate_manifest(self, van_id):
        return self.delete(MANIFEST_KEY % van_id)

    def summary(self):
        if not self.enabled:
            with self._lock:
                return {
                    "mode": "local",
                    "keys": len(self._memory),
                    "indexes": {
                        name: len(members)
                        for name, members in self._memory_sets.items()
                    },
                }
        return {"mode": "live", "host": self._config.redis_host}
