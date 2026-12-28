"""Capture milestone checkpoints m1 to m4 and the build trace.

Each checkpoint is a real snapshot of the application tree at that
round: m1 is the delivered baseline, m2 adds the Round 2 SLA module
from the reference patch, m3 adds Round 3 packing, and m4 is the full
reference. Snapshots are derived by applying the reference patch to a
disposable copy and copying modules progressively, so a checkpoint can
never claim state the patches do not produce. The trace records real
timestamps and measured capture durations. Token counts are not
exposed by the authoring runtime, so they are recorded as null with
an explicit note instead of an invented number.
"""

import hashlib
import json
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO, make_tree  # noqa: E402

ROUNDS = [
    ("m1", "M1", []),
    ("m2", "M2", ["sla_engine.py"]),
    ("m3", "M3", ["sla_engine.py", "cargo_packer.py"]),
    ("m4", "M4", ["sla_engine.py", "cargo_packer.py", "closure_webhooks.py"]),
]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    tmp, reference_tree = make_tree("reference.patch")
    trace = []
    try:
        for dirname, milestone, upgraded in ROUNDS:
            started = time.perf_counter()
            stamp = datetime.now(timezone.utc).isoformat()
            dest = REPO / "milestones" / "checkpoints" / dirname
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(REPO / "environment" / "app", dest / "app")
            for module in upgraded:
                shutil.copy2(
                    reference_tree / "app" / module, dest / "app" / module
                )
            files = {
                str(p.relative_to(dest)): sha256(p)
                for p in sorted(dest.rglob("*.py"))
            }
            checkpoint = {
                "milestone_id": milestone,
                "captured_at_utc": stamp,
                "upgraded_modules": upgraded,
                "files_sha256": files,
            }
            (dest / "checkpoint.json").write_text(
                json.dumps(checkpoint, indent=2) + "\n", encoding="utf-8"
            )
            duration_ms = round((time.perf_counter() - started) * 1000, 3)
            trace.append(
                {
                    "milestone_id": milestone,
                    "event": "checkpoint_capture",
                    "timestamp_utc": stamp,
                    "duration_ms": duration_ms,
                    "wait_ms": 0,
                    "token_count": None,
                    "token_note": "runtime does not expose token counts",
                    "checkpoint": "milestones/checkpoints/" + dirname,
                }
            )
            print("%s captured in %.1f ms" % (milestone, duration_ms))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    trace_path = REPO / "milestones" / "trace.jsonl"
    trace_path.write_text(
        "".join(json.dumps(entry) + "\n" for entry in trace), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
