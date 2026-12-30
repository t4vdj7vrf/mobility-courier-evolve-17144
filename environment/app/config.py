"""Runtime configuration read from the process environment.

Configuration is resolved once at service construction and then treated
as immutable. That keeps behaviour deterministic inside a process: a
retry observes the same endpoints, timeouts, and thresholds as the
first attempt, which is the precondition for idempotent replay.

Live infrastructure is opt in through environment variables. When
PGHOST is present the service writes through to Postgres with the
pg8000 driver. When REDIS_HOST is present summaries are cached in
Redis with the redis-py client. Without those variables the stores
keep process local state so unit tests and offline tooling still run.
"""

import os
from dataclasses import dataclass

DEFAULT_SEED = 417144
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8080
DEFAULT_CACHE_TTL_SEC = 300
DEFAULT_CONNECT_TIMEOUT_SEC = 5


def _int_from_env(env, name, fallback):
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return fallback
    try:
        return int(str(raw).strip())
    except ValueError:
        return fallback


def _clean(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@dataclass(frozen=True)
class ServiceConfig:
    """Immutable snapshot of every knob the service consults."""

    seed: int = DEFAULT_SEED
    pg_host: str = None
    pg_port: int = 5432
    pg_database: str = "courier"
    pg_user: str = "courier"
    redis_host: str = None
    redis_port: int = 6379
    api_host: str = DEFAULT_API_HOST
    api_port: int = DEFAULT_API_PORT
    cache_ttl_sec: int = DEFAULT_CACHE_TTL_SEC
    connect_timeout_sec: int = DEFAULT_CONNECT_TIMEOUT_SEC
    require_live_infra: bool = False

    @property
    def postgres_enabled(self):
        return bool(self.pg_host)

    @property
    def redis_enabled(self):
        return bool(self.redis_host)

    def public_summary(self):
        """Describe wiring without exposing any credential material."""
        return {
            "seed": self.seed,
            "postgres": "live" if self.postgres_enabled else "local",
            "redis": "live" if self.redis_enabled else "local",
            "api_port": self.api_port,
            "cache_ttl_sec": self.cache_ttl_sec,
            "require_live_infra": self.require_live_infra,
        }


def load_config(env=None, seed=None):
    """Build a ServiceConfig from a mapping, defaulting to os.environ."""
    source = os.environ if env is None else env
    return ServiceConfig(
        seed=DEFAULT_SEED if seed is None else int(seed),
        pg_host=_clean(source.get("PGHOST")),
        pg_port=_int_from_env(source, "PGPORT", 5432),
        pg_database=_clean(source.get("PGDATABASE")) or "courier",
        pg_user=_clean(source.get("PGUSER")) or "courier",
        redis_host=_clean(source.get("REDIS_HOST")),
        redis_port=_int_from_env(source, "REDIS_PORT", 6379),
        api_host=_clean(source.get("API_HOST")) or DEFAULT_API_HOST,
        api_port=_int_from_env(source, "API_PORT", DEFAULT_API_PORT),
        cache_ttl_sec=_int_from_env(
            source, "CACHE_TTL_SEC", DEFAULT_CACHE_TTL_SEC
        ),
        connect_timeout_sec=_int_from_env(
            source, "CONNECT_TIMEOUT_SEC", DEFAULT_CONNECT_TIMEOUT_SEC
        ),
        require_live_infra=str(
            source.get("REQUIRE_LIVE_INFRA", "")
        ).strip() == "1",
    )
