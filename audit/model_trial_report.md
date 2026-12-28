# Model trial report

The authoring model replayed the task in an isolated copy of
`environment/` with the tests, solution, checkpoints, and audit
directories absent, matching the solve container boundary. The
reference change was applied through `solution/solve.sh`, applied
a second time to prove idempotent replay, and then exercised by a
smoke script written from the instruction rules alone. The smoke
script asserts manifest parity, urgent preemption, one SLA alert,
thermal cap rejection, a gated closure webhook, and idempotent
closure replay through the public service surface only.

Measured outcome: 4 of 4 steps passed in 141.4 ms total.
Per step timestamps and durations are in
`audit/model_trial_log.jsonl`. Token counts are recorded as null
because the runtime does not expose them; no number was invented.
Docker was unavailable in the authoring sandbox, so this trial
ran on the local Python 3.12 interpreter. The Dockerfile and
compose topology are provided for containerised replay and were
not executed here.
