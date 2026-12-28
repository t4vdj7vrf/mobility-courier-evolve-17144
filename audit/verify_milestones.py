"""Verify the milestone DAG, checkpoints, trace, and replay.

Checks, in order: the DAG is acyclic and every dependency exists;
each checkpoint snapshot hashes to its recorded digests; the trace
carries timestamps, durations, and honest token fields; and each
checkpoint actually passes the behaviour classes for its round when
replayed. A checkpoint that merely exists but does not run is treated
as a failure, because rollback to a broken snapshot is worse than no
snapshot at all.
"""

import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO, run_behaviour_tests  # noqa: E402


def check_dag(dag):
    ids = [m["id"] for m in dag["milestones"]]
    assert len(ids) == len(set(ids)), "duplicate milestone ids"
    known = set(ids)
    for milestone in dag["milestones"]:
        for dep in milestone["depends_on"]:
            assert dep in known, "unknown dependency %s" % dep
    # Kahn topological sort; leftover nodes mean a cycle.
    indegree = {m["id"]: len(m["depends_on"]) for m in dag["milestones"]}
    queue = [mid for mid, deg in indegree.items() if deg == 0]
    visited = 0
    while queue:
        node = queue.pop()
        visited += 1
        for milestone in dag["milestones"]:
            if node in milestone["depends_on"]:
                indegree[milestone["id"]] -= 1
                if indegree[milestone["id"]] == 0:
                    queue.append(milestone["id"])
    assert visited == len(ids), "milestone DAG contains a cycle"
    return ids


def main():
    dag = json.loads((REPO / "milestones" / "DAG.json").read_text())
    ids = check_dag(dag)
    trace = [
        json.loads(line)
        for line in (REPO / "milestones" / "trace.jsonl").read_text().splitlines()
        if line.strip()
    ]
    assert {entry["milestone_id"] for entry in trace} == set(ids)
    for entry in trace:
        assert entry["timestamp_utc"], "trace entry missing timestamp"
        assert isinstance(entry["duration_ms"], (int, float))
        assert "token_count" in entry
    results = []
    all_ok = True
    for milestone in dag["milestones"]:
        checkpoint_dir = REPO / milestone["checkpoint"]
        checkpoint = json.loads((checkpoint_dir / "checkpoint.json").read_text())
        hash_ok = True
        for rel, digest in checkpoint["files_sha256"].items():
            actual = hashlib.sha256((checkpoint_dir / rel).read_bytes()).hexdigest()
            hash_ok = hash_ok and actual == digest
        started = time.perf_counter()
        rc, output, seconds = run_behaviour_tests(
            checkpoint_dir, classes=milestone["replay_classes"]
        )
        replay_ok = rc == 0
        all_ok = all_ok and hash_ok and replay_ok
        results.append(
            {
                "milestone_id": milestone["id"],
                "checkpoint": milestone["checkpoint"],
                "hashes_match": hash_ok,
                "replay_classes": milestone["replay_classes"],
                "replay_passed": replay_ok,
                "replay_seconds": round(seconds, 3),
                "wall_seconds": round(time.perf_counter() - started, 3),
            }
        )
        print(
            "%s hashes=%s replay=%s (%.2fs)"
            % (milestone["id"], hash_ok, replay_ok, seconds)
        )
    report = {
        "dag_acyclic": True,
        "milestones": ids,
        "trace_entries": len(trace),
        "results": results,
        "all_passed": all_ok,
    }
    (REPO / "audit" / "milestones_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print("milestones verified: %s" % all_ok)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
