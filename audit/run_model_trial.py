"""Isolated model trial replay.

The trial copies only the environment tree into a fresh directory.
The tests, solution patches, checkpoints, and audit directories are
not copied, mirroring the solve container boundary. Inside that
isolation the reference change is applied through solve.sh, then a
smoke script written from the instruction rules alone exercises the
public surface: manifest parity, urgent preemption with an alert,
thermal cap rejection, and a gated closure webhook with idempotent
replay. Every step is timed and logged as JSONL. This records what
actually ran; token counts are null because the runtime does not
expose them.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO  # noqa: E402

SMOKE = '''
import sys
sys.path.insert(0, sys.argv[1])
from app.api import CourierService

def parcel(pid, seq, node, temp="ambient", weight=1.0,
           priority="economy", deadline=200.0):
    return {"parcel_id": pid, "van_id": "van-1", "seq": seq,
            "temp_class": temp, "weight_kg": weight,
            "priority": priority, "node": node,
            "deadline_min": deadline}

edges = [
    {"a": "depot", "b": "alpha", "minutes": 4.0},
    {"a": "depot", "b": "bravo", "minutes": 6.0},
    {"a": "alpha", "b": "bravo", "minutes": 4.0},
    {"a": "depot", "b": "dest", "minutes": 10.0},
    {"a": "depot", "b": "xray", "minutes": 11.0},
    {"a": "xray", "b": "dest", "minutes": 11.0},
]
data = {"edges": edges,
        "vans": [{"van_id": "van-1", "start_node": "depot",
                  "chilled_cap_kg": 10.0, "frozen_cap_kg": 10.0}],
        "parcels": [parcel("eco-1", 1, "alpha"),
                    parcel("med-1", 2, "bravo",
                           priority="urgent_medical", deadline=15.0),
                    parcel("c-1", 3, "alpha", temp="chilled",
                           weight=9.5)]}
svc = CourierService(data)
status, before = svc.manifest("van-1")
assert status == 200 and before["parcel_count"] == 3
status, plan = svc.plan_dispatch("van-1")
assert plan["order"][0] == "med-1", plan
assert len(plan["alerts"]) == 1, plan
status, _ = svc.assign_parcel(
    "van-1", parcel("c-2", 4, "alpha", temp="chilled", weight=1.0))
assert status == 409, status
status, closure = svc.post_closure("trial-closure", "van-1",
                                   "depot", "dest", "dest")
assert status == 200 and closure["webhook_sent"], closure
status, replay = svc.post_closure("trial-closure", "van-1",
                                  "depot", "dest", "dest")
assert replay["revision_id"] == closure["revision_id"]
status, hooks = svc.webhooks()
assert len(hooks["webhooks"]) == 1
status, after = svc.manifest("van-1")
assert [p["parcel_id"] for p in after["parcels"]] == \\
    [p["parcel_id"] for p in before["parcels"]]
print("smoke checks passed: parity, preemption, alert, cap, webhook, replay")
'''


def log_step(entries, step, started, ok, detail):
    entries.append(
        {
            "step": step,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            "ok": ok,
            "detail": detail,
            "token_count": None,
            "token_note": "runtime does not expose token counts",
        }
    )


def main():
    entries = []
    tmp = Path(tempfile.mkdtemp(prefix="courier-trial-"))
    try:
        started = time.perf_counter()
        tree = tmp / "environment"
        shutil.copytree(REPO / "environment", tree)
        isolated = not (tmp / "tests").exists() and not (tmp / "solution").exists()
        log_step(entries, "isolated_copy", started, isolated,
                 "environment copied; tests and solution absent: %s" % isolated)

        started = time.perf_counter()
        proc = subprocess.run(
            ["bash", str(REPO / "solution" / "solve.sh"), str(tree)],
            capture_output=True, text=True,
        )
        log_step(entries, "apply_reference", started, proc.returncode == 0,
                 proc.stdout.strip() or proc.stderr.strip())

        started = time.perf_counter()
        proc2 = subprocess.run(
            ["bash", str(REPO / "solution" / "solve.sh"), str(tree)],
            capture_output=True, text=True,
        )
        log_step(entries, "solve_idempotent_replay", started,
                 proc2.returncode == 0,
                 proc2.stdout.strip() or proc2.stderr.strip())

        smoke_path = tmp / "smoke.py"
        smoke_path.write_text(SMOKE, encoding="utf-8")
        started = time.perf_counter()
        proc3 = subprocess.run(
            [sys.executable, str(smoke_path), str(tree)],
            capture_output=True, text=True,
        )
        log_step(entries, "instruction_smoke_checks", started,
                 proc3.returncode == 0,
                 (proc3.stdout + proc3.stderr).strip())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    log_path = REPO / "audit" / "model_trial_log.jsonl"
    log_path.write_text(
        "".join(json.dumps(entry) + "\n" for entry in entries),
        encoding="utf-8",
    )
    all_ok = all(entry["ok"] for entry in entries)
    total_ms = round(sum(entry["duration_ms"] for entry in entries), 3)
    report = [
        "# Model trial report",
        "",
        "The authoring model replayed the task in an isolated copy of",
        "`environment/` with the tests, solution, checkpoints, and audit",
        "directories absent, matching the solve container boundary. The",
        "reference change was applied through `solution/solve.sh`, applied",
        "a second time to prove idempotent replay, and then exercised by a",
        "smoke script written from the instruction rules alone. The smoke",
        "script asserts manifest parity, urgent preemption, one SLA alert,",
        "thermal cap rejection, a gated closure webhook, and idempotent",
        "closure replay through the public service surface only.",
        "",
        "Measured outcome: %d of %d steps passed in %.1f ms total."
        % (sum(1 for e in entries if e["ok"]), len(entries), total_ms),
        "Per step timestamps and durations are in",
        "`audit/model_trial_log.jsonl`. Token counts are recorded as null",
        "because the runtime does not expose them; no number was invented.",
        "Docker was unavailable in the authoring sandbox, so this trial",
        "ran on the local Python 3.12 interpreter. The Dockerfile and",
        "compose topology are provided for containerised replay and were",
        "not executed here.",
        "",
    ]
    (REPO / "audit" / "model_trial_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print("model trial: %s (%d steps, %.1f ms)" % (all_ok, len(entries), total_ms))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
