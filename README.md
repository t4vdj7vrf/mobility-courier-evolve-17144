# Cold-chain courier dispatch: four rounds of requirement evolution

A Harbor style maintenance task. A Round 1 courier manifest service
evolves through priority SLA alerts, atomic dual temperature
compartment caps, and closure detours with threshold gated webhooks,
while the Round 1 manifest contract stays bit identical.

## Layout

| Path | Contents |
| --- | --- |
| `task.yaml` | Harbor task metadata |
| `instruction.md` | Round 1 to 4 change requests and invariants |
| `environment/app/` | Baseline application, Round 1 only |
| `environment/db/schema.sql` | Postgres 16 schema with matching invariants |
| `environment/seed_courier.py` | Deterministic synthetic seed summary |
| `solution/solve.sh` | Idempotent, rollback safe reference applier |
| `solution/reference.patch` | Reference implementation |
| `solution/alt_impl.patch` | Independent alternative implementation |
| `tests/` | Behaviour tests and anti-cheat tests |
| `milestones/` | DAG, checkpoints m1 to m4, trace |
| `audit/` | Verification, mutation, negative controls, trial, scans |

## Quick start

The core is standard library only, so no installs are needed locally:

```bash
bash audit/verify_all.sh
```

That single command replays the whole evidence chain: baseline must
fail, reference and alternative must pass, cheating patches must be
rejected, mutants must be killed, checkpoints must replay, and the
SPDX, compliance, and SHA-256 checks must be clean.

For the container topology, `docker compose up solve db` starts the
application and Postgres 16. The solve container contains no tests,
solution, checkpoints, or audit files. Docker was not available in
the authoring sandbox, so container builds are provided but were not
executed there; every behaviour claim was verified locally instead.
