# Cold-chain courier dispatch: four rounds of requirement evolution

## Fault modes first

This task is a maintenance exercise, not a greenfield build. The
dangerous failures are regressions against contracts that existing
clients already depend on, races that overload a refrigerated
compartment, alert storms from trivial detours, and retries that
duplicate side effects. Every round below names the invariant that
must survive it. A solution that implements the new feature while
breaking an earlier invariant is a failed solution, however elegant
the new code looks.

The starting tree in `environment/` implements Round 1. Your job is
to evolve it through Rounds 2 to 4. The public service surface is
`CourierService` in `environment/app/api.py`, mirrored over HTTP by
a ThreadingHTTPServer transport in `environment/app/http_service.py`
that calls the facade through an injected factory, so HTTP behaviour
always matches in-process behaviour.

## Live infrastructure contract

The compose topology runs real services on one internal bridge
network. Postgres 16.4 (`db`) is initialised from the single schema
file in `db/init/`. Redis 7.2 (`cache`) holds manifest and plan
summaries. The `api` service serves HTTP on port 8080 and probes
both stores on `/health`: Postgres with `SELECT 1` through the
pg8000 driver and Redis with `PING` through the redis-py client.
Drivers are pinned in `requirements.lock` (`pg8000==1.31.2`,
`redis==5.2.1`, plus transitive pins) and installed by the
Dockerfile, which packages only `requirements.lock`, `environment/`,
`db/init/`, `fixtures/`, and this instruction.

When `PGHOST` is set, the service writes vans, parcels, alerts,
closures, revisions, and webhooks through to Postgres with
`pg8000.dbapi`, closing every connection in a `finally` block and
using conflict-safe inserts so replays are no-ops. When
`REDIS_HOST` is set, summaries are cached with `redis.Redis` using
`setex`, `get`, `delete`, and `sadd`, also closing every client in
a `finally` block. Without those variables the stores keep process
local state for offline tests. The `verify` service sets
`PGHOST=db`, `REDIS_HOST=cache`, `API_BASE_URL=http://api:8080`, and
`REQUIRE_LIVE_INFRA=1`, and runs the full suite including live
integration checks that read the database and cache back with
independent clients. The `solve` service mounts only the starting
source package.

## Round 1: manifest baseline (already implemented, do not break)

`manifest(van_id)` returns status 200 and a body whose keys are
exactly `van_id`, `parcels`, `total_weight_kg`, `parcel_count`, in
that order. Each parcel entry has exactly the keys `parcel_id`,
`seq`, `temp_class`, `weight_kg`, `priority`, `node`, in that order.
Parcels are ordered by ascending `seq`. An unknown van returns 404
with error `unknown_van`. This contract is frozen: after Round 4 the
manifest for unchanged cargo must be identical, key order and parcel
order included.

The seeded dataset is deterministic. Seed 417144 always yields 120
nodes, 16 vans, and 900 synthetic parcels. No real customer data
exists anywhere in this task.

## Round 2: priority SLA alerts

Change request: urgent medical drops can no longer wait behind
economy stops, and dispatchers need warning before a medical
deadline is missed, not after.

Rules for `plan_dispatch(van_id, now_min)`:

1. Every `urgent_medical` parcel is planned before every `economy`
   parcel, regardless of manifest sequence.
2. Urgent parcels run earliest deadline first. Economy parcels keep
   manifest sequence order.
3. ETAs accumulate leg travel times from the van start node through
   each stop in planned order, starting at `now_min`.
4. When an urgent parcel has slack, defined as deadline minus ETA,
   strictly below 10 minutes, the plan includes an alert row with
   `kind` equal to `sla_alert`, the parcel id, ETA, deadline, and
   slack. Slack of exactly 10 minutes does not alert. Economy
   parcels never alert.
5. Planning is idempotent with respect to stored alerts: replanning
   unchanged state must not duplicate alert rows.

## Round 3: dual temperature compartment caps

Change request: chilled cargo (2 to 8 degrees) and frozen cargo
(minus 18 degrees) ride in separate compartments, each with its own
kilogram cap per van. Overloading either compartment breaks the
cold chain.

Rules for `assign_parcel(van_id, parcel)`:

1. If accepting a chilled or frozen parcel would push that
   compartment over its cap, return 409 with error
   `thermal_cap_exceeded` and change nothing.
2. A load exactly at cap is legal. Ambient cargo is not limited by
   either thermal cap. Chilled weight never consumes frozen
   capacity and the reverse also holds.
3. The check and the insert are atomic. Sixteen parallel
   assignments of 0.5 kg against a chilled compartment with 0.5 kg
   free must yield exactly one 201 and fifteen 409 responses, with
   zero overload.
4. Reassigning the same parcel id to the same van is an idempotent
   replay: return 201 again and count the weight once. The same
   parcel id on a different van is a 409 conflict.
5. An unknown van returns 404.

## Round 4: closure detours and gated webhooks

Change request: road closures force detours. Downstream systems
want a webhook for material delays, silence for trivial ones, and
an audit trail that cannot be rewritten.

Rules for `post_closure(closure_id, van_id, edge_a, edge_b, dest_node)`:

1. Compute the route from the van start node to the destination
   with the named edge blocked. The response carries the detour
   path and `eta_delta_min`, the detour minutes minus the original
   minutes.
2. Append an immutable route revision for every accepted closure,
   including small ones. Revisions are readable per van, and
   mutating a returned revision must not affect stored history.
3. Emit a webhook only when `eta_delta_min` is at least 5. Exactly
   5 notifies. Below 5 records the revision silently.
4. Replaying the same `closure_id` is idempotent: same revision
   id, no second revision, no second webhook. Distinct closure ids
   get distinct revision ids.
5. If no detour exists, return 422 with error `no_route` and record
   nothing, so a later retry starts clean.
6. The Round 1 manifest is unchanged by planning and closures.

## Compatibility matrix

| Surface | R1 | R2 | R3 | R4 |
| --- | --- | --- | --- | --- |
| manifest keys and parcel order | defined | unchanged | unchanged | unchanged |
| plan order | sequence | urgent first | unchanged | unchanged |
| sla_alert rows | none | slack below 10 | unchanged | unchanged |
| assign caps | none | none | atomic caps | unchanged |
| closure revisions | none | none | none | append only |
| closure webhooks | none | none | none | delta at least 5 |

## Working rules

Edit only the application under `environment/app/`. Keep every
operation retry safe: a client that times out and repeats a request
must observe the same end state as a client that asked once. Keep
the live infrastructure wiring intact: real pg8000 and redis-py
drivers, the ThreadingHTTPServer transport calling the facade, and
the compose service contract above.

## Verification

Run `bash audit/verify_all.sh` from the repository root. It checks
that the unmodified baseline fails, that the reference and
alternative implementations pass, that shortcut controls are
rejected, that mutation testing kills the injected faults, that
milestone checkpoints replay, and that licensing and integrity
scans are clean. In the compose topology,
`docker compose --profile verify run --rm verify` runs the same
command against the live Postgres, Redis, and HTTP services,
including the live integration suite, with `--exit-by-state`: the
service exit code mirrors the tree it runs against, nonzero for the
unsolved baseline and zero once a solution is applied.
