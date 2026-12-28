"""Mutation testing over the reference implementation.

Thirty semantic mutants each break one boundary, comparison, ordering
rule, or side effect. Every mutant is materialised in a disposable
copy of the reference tree and the full behaviour suite runs against
it. A mutant is killed only when the suite actually fails. The report
records per mutant outcomes and measured runtimes; nothing is
estimated. Kill rate below 85 percent fails verification.
"""

import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO, make_tree, mutate, run_behaviour_tests  # noqa: E402

SLA = "app/sla_engine.py"
PACKER = "app/cargo_packer.py"
CLOSURE = "app/closure_webhooks.py"
API = "app/api.py"
ROUTER = "app/router.py"

MUTANTS = [
    ("M01", SLA, "SLA_ALERT_SLACK_MIN = 10.0", "SLA_ALERT_SLACK_MIN = 0.0",
     "alert threshold lowered to zero"),
    ("M02", SLA, "SLA_ALERT_SLACK_MIN = 10.0", "SLA_ALERT_SLACK_MIN = 20.0",
     "alert threshold raised to twenty"),
    ("M03", SLA, "slack < SLA_ALERT_SLACK_MIN", "slack <= SLA_ALERT_SLACK_MIN",
     "strict slack boundary made inclusive"),
    ("M04", SLA, 'key=lambda p: (p["deadline_min"], p["seq"])',
     'key=lambda p: (-p["deadline_min"], p["seq"])',
     "urgent deadline order reversed"),
    ("M05", SLA, "ordered = urgent + economy", "ordered = economy + urgent",
     "preemption inverted"),
    ("M06", SLA, 'if parcel["priority"] == URGENT and slack',
     'if parcel["priority"] != URGENT and slack',
     "alerts moved to economy parcels"),
    ("M07", SLA, 'float(parcel["deadline_min"]) - eta',
     'eta - float(parcel["deadline_min"])',
     "slack sign flipped"),
    ("M08", SLA, '"kind": "sla_alert"', '"kind": "alert"',
     "alert kind renamed"),
    ("M09", SLA, 'cursor_min += travel(cursor_node, parcel["node"])',
     "cursor_min += 0",
     "leg travel time ignored in ETAs"),
    ("M10", PACKER, "> cap + EPSILON", ">= cap",
     "exactly at cap rejected"),
    ("M11", PACKER, "> cap + EPSILON", "> cap + 9999",
     "cap effectively removed"),
    ("M12", PACKER, 'return float(van["chilled_cap_kg"])',
     'return float(van["frozen_cap_kg"])',
     "chilled checked against frozen cap"),
    ("M13", PACKER, 'return float(van["frozen_cap_kg"])',
     'return float(van["chilled_cap_kg"])',
     "frozen checked against chilled cap"),
    ("M14", PACKER, 'if existing["van_id"] == van_id:', "if False:",
     "idempotent replay removed"),
    ("M15", PACKER,
     'return 409, {\n                        "error": "thermal_cap_exceeded",',
     'return 201, {\n                        "error": "thermal_cap_exceeded",',
     "cap conflict reported as success"),
    ("M16", PACKER, 'loaded + float(parcel["weight_kg"])', "loaded + 0",
     "incoming weight ignored"),
    ("M17", PACKER, 'totals[parcel["temp_class"]]',
     'totals["ambient"]',
     "all weight booked as ambient"),
    ("M18", CLOSURE, "delta >= WEBHOOK_MIN_DELTA_MIN",
     "delta > WEBHOOK_MIN_DELTA_MIN",
     "five minute boundary made exclusive"),
    ("M19", CLOSURE, "WEBHOOK_MIN_DELTA_MIN = 5.0",
     "WEBHOOK_MIN_DELTA_MIN = 0.0",
     "webhook threshold lowered to zero"),
    ("M20", CLOSURE, "WEBHOOK_MIN_DELTA_MIN = 5.0",
     "WEBHOOK_MIN_DELTA_MIN = 10.0",
     "webhook threshold raised to ten"),
    ("M21", CLOSURE, "webhook_sent = delta >= WEBHOOK_MIN_DELTA_MIN",
     "webhook_sent = True",
     "webhook always sent"),
    ("M22", CLOSURE, "self._revisions.append(copy.deepcopy(revision))",
     "pass",
     "route revision not stored"),
    ("M23", CLOSURE, "if closure_id in self._seen:", "if False:",
     "closure idempotency removed"),
    ("M24", CLOSURE,
     "delta = round(float(new_minutes) - float(old_minutes), 3)",
     "delta = round(float(old_minutes) - float(new_minutes), 3)",
     "eta delta sign flipped"),
    ("M25", CLOSURE, 'revision_id = "rev-%04d" % (len(self._revisions) + 1)',
     'revision_id = "rev-0001"',
     "revision ids collide"),
    ("M26", CLOSURE, "copy.deepcopy(r) for r in self._revisions",
     "r for r in self._revisions",
     "stored revisions exposed mutably"),
    ("M27", API, "for parcel in self._packer.parcels_for(van_id):",
     "for parcel in reversed(self._packer.parcels_for(van_id)):",
     "manifest order reversed"),
    ("M28", API, '"total_weight_kg": round(total, 3),',
     '"total_kg": round(total, 3),',
     "manifest key renamed"),
    ("M29", ROUTER, "if _edge_key(node, neighbour) in blocked:",
     "if False:",
     "blocked edge ignored by router"),
    ("M30", API, "if marker not in known:", "if True:",
     "alert deduplication removed"),
]


def main():
    started = time.perf_counter()
    records = []
    for mutant_id, rel, old, new, description in MUTANTS:
        tmp, tree = make_tree("reference.patch")
        try:
            mutate(tree, rel, old, new)
            rc, _output, seconds = run_behaviour_tests(tree)
            records.append(
                {
                    "mutant": mutant_id,
                    "file": rel,
                    "description": description,
                    "killed": rc != 0,
                    "test_exit_code": rc,
                    "seconds": round(seconds, 3),
                }
            )
            print("%s %s (%.2fs)" % (mutant_id, "killed" if rc else "SURVIVED", seconds))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    killed = sum(1 for r in records if r["killed"])
    total = len(records)
    report = {
        "mutants_total": total,
        "mutants_killed": killed,
        "kill_rate_percent": round(100.0 * killed / total, 2),
        "wall_seconds": round(time.perf_counter() - started, 3),
        "results": records,
    }
    (REPO / "audit" / "mutation_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "mutation kill rate: %d/%d = %.2f%% in %.2fs"
        % (killed, total, report["kill_rate_percent"], report["wall_seconds"])
    )
    return 0 if report["kill_rate_percent"] >= 85.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
