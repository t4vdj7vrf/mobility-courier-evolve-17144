# Module dependency graph

The facade in `environment/app/api.py` is the entrypoint. It imports
and exercises every other application module at construction or on
the operation that owns the behaviour, so the static import graph
and the runtime call graph agree: zero orphan modules.

| Module | Responsibility | Called from |
| --- | --- | --- |
| `config` | Environment wiring snapshot | facade construction |
| `errors` | Typed domain error values | every facade method |
| `models` | Typed van, parcel, edge, alert, revision records | construction, assignment |
| `validation` | Payload and dataset shape checks | construction, assignment, closure |
| `seed_data` | Deterministic synthetic dataset | construction, seed manifest |
| `router` | Dijkstra routing over the road graph | planning, closures |
| `manifest` | Frozen Round 1 manifest builder | manifest reads |
| `sla_engine` | Dispatch ordering, ETAs, alert rows | planning |
| `alert_store` | Idempotent alert recording | planning |
| `thermal` | Compartment totals and cap arithmetic | packer, reports |
| `cargo_packer` | Parcel ledger under one lock | manifest, planning, assignment |
| `closure_webhooks` | Closure delta, revisions, webhook gate | closures |
| `revision_store` | Append only revision history | closure engine |
| `webhook_outbox` | Once per closure webhook log | closure engine |
| `storage_pg` | pg8000 write through to Postgres | construction, writes, health |
| `cache_redis` | redis-py summary cache | reads, planning, health |
| `http_service` | ThreadingHTTPServer transport | handler factory, server |
| `metrics` | Bounded operation counters | every operation |
| `serialization` | Canonical JSON, rounding, digests | manifest, cache, metrics |
