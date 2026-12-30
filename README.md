# Cold-chain courier dispatch: four rounds of requirement evolution

A Harbor style maintenance task, version 3.0.0. A Round 1 courier
manifest service evolves through priority SLA alerts, atomic dual
temperature compartment caps, and closure detours with threshold
gated webhooks, while the Round 1 manifest contract stays identical.
The environment runs against real Postgres 16.4, Redis 7.2, and a
ThreadingHTTPServer HTTP service in the compose topology.

## Layout

| Path | Contents |
| --- | --- |
| `task.yaml` | Harbor task metadata |
| `instruction.md` | Round 1 to 4 change requests and invariants |
| `environment/app/` | Starting application package, 21 modules |
| `db/init/001_schema.sql` | Single Postgres schema with matching invariants |
| `fixtures/sample_dataset.json` | Small synthetic fixture dataset |
| `data/seed_manifest.json` | Deterministic seed counts and digest |
| `requirements.lock` | Pinned pg8000 and redis drivers with transitive pins |
| `solution/solve.sh` | Idempotent, rollback safe reference applier |
| `solution/reference.patch` | Reference implementation |
| `solution/alt_impl.patch` | Independent alternative implementation |
| `tests/` | Behaviour, module, anti-cheat, and live integration tests |
| `milestones/` | DAG and checkpoint directories m1 to m4 |
| `audit/` | Verification, mutation, negative controls, scans, checksums |

## Quick start

```bash
bash audit/verify_all.sh
```

That single command replays the whole evidence chain: baseline must
fail, reference and alternative must pass, shortcut controls must be
rejected, mutants must be killed, checkpoints must replay, and the
SPDX, compliance, and SHA-256 checks must be clean.

For the live topology, `docker compose up api db cache` starts the
HTTP service with Postgres and Redis, and
`docker compose --profile verify run --rm verify` runs the full
suite against them, including live integration checks that read the
database and cache back with independent pg8000 and redis clients.
The solve service mounts only the starting source package; the image
contains no tests, solution, checkpoints, or audit files.
