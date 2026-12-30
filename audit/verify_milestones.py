"""Milestone replay across the four evolution rounds.

M1 replays the starting tree against the Round 1 contract. M2 adds
the reference planning module, M3 adds the reference packer, and M4
is the full reference implementation. Each stage must pass the
behaviour classes for its round and every earlier round, proving
the evolution never regresses a frozen contract. Checkpoint paths
in the DAG must name directories, and the DAG must be acyclic.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO, make_case, run_unittest  # noqa: E402

STAGES = [
    ("M1", None, [], ["TestRound1Manifest"]),
    ("M2", None, ["sla_engine.py"],
     ["TestRound1Manifest", "TestRound2Sla"]),
    ("M3", None, ["sla_engine.py", "cargo_packer.py"],
     ["TestRound1Manifest", "TestRound2Sla", "TestRound3ThermalCaps"]),
    ("M4", "reference", [],
     ["TestRound1Manifest", "TestRound2Sla", "TestRound3ThermalCaps",
      "TestRound4Closures"]),
]


def check_dag():
    dag = json.loads((REPO / "milestones" / "DAG.json").read_text())
    problems = []
    ids = [m["id"] for m in dag["milestones"]]
    for milestone in dag["milestones"]:
        checkpoint = REPO / milestone["checkpoint"]
        if not checkpoint.is_dir():
            problems.append(
                "%s checkpoint is not a directory" % milestone["id"]
            )
        for dep in milestone.get("depends_on", []):
            if dep not in ids:
                problems.append("%s depends on unknown %s" % (
                    milestone["id"], dep))
    # Cycle check by repeated removal of source free nodes.
    remaining = {m["id"]: set(m.get("depends_on", []))
                 for m in dag["milestones"]}
    while remaining:
        ready = [mid for mid, deps in remaining.items() if not deps]
        if not ready:
            problems.append("milestone DAG has a cycle")
            break
        for mid in ready:
            del remaining[mid]
        for deps in remaining.values():
            deps.difference_update(ready)
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    problems = check_dag()
    for problem in problems:
        print("milestone dag problem: %s" % problem)

    # Reference module files, taken from a reference case copy.
    tmp, oracle = make_case("reference")
    try:
        reference_modules = {
            name: (oracle / "environment" / "app" / name).read_text(
                encoding="utf-8"
            )
            for name in ("sla_engine.py", "cargo_packer.py")
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    results = []
    for stage, patch_name, modules, classes in STAGES:
        tmp, case = make_case(patch_name)
        try:
            for name in modules:
                target = case / "environment" / "app" / name
                target.write_text(reference_modules[name], encoding="utf-8")
            targets = ["tests.test_outputs." + name for name in classes]
            rc, _output, seconds = run_unittest(case, targets, live=False)
            ok = rc == 0
            results.append({
                "milestone": stage, "passed": ok, "exit_code": rc,
                "classes": classes, "seconds": round(seconds, 3),
            })
            print("milestone %s passed=%s" % (stage, ok))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    report = {"dag_problems": problems, "stages": results}
    out_dir = Path(args.out_dir) if args.out_dir else Path(__file__).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "milestones_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    ok = not problems and all(r["passed"] for r in results)
    print("milestone replay %s" % ("passed" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
