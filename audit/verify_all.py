"""End to end verification of every acceptance criterion.

Order matters. Behaviour evidence comes first (baseline fails,
reference and alternative pass, through both solve modes), then
adversarial evidence (negative controls, mutants), then structural
evidence (milestones, checkpoints, compliance, SPDX, seed), then
integrity. Any failed stage makes the run exit nonzero; partial
evidence is never dressed up as a pass.

Every stage works in throwaway copies and writes evidence only to
the output directory, so the verify service can run against a read
only mount. The starting tree is derived by reverse applying a
solution when one is already present, and checksum verification
hashes application files from that derived starting tree, so the
verdict is identical before and after a solution is applied.

When live infrastructure is configured, each suite copy also runs
the live integration tests against the real Postgres and Redis,
with an HTTP listener started from that copy, and the compose api
health is checked separately first.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import (  # noqa: E402
    REPO,
    live_configured,
    make_case,
    run_behaviour,
    run_full_suite,
)

FAILURES = []
OUT_DIR = REPO / "audit"


def record(name, ok, detail):
    print("[%s] %s: %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        FAILURES.append(name)
    return ok


def write_evidence(name, text):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(text, encoding="utf-8")


def run_script(rel, extra=()):
    proc = subprocess.run(
        [sys.executable, "-B", str(REPO / rel)] + list(extra),
        cwd=REPO, capture_output=True, text=True,
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


def compose_api_stage():
    if not live_configured():
        record("compose api health", True, "live infra not configured")
        return
    base = os.environ.get("API_BASE_URL")
    if not base:
        record("compose api health", True, "API_BASE_URL not set")
        return
    try:
        with urllib.request.urlopen(
            base.rstrip("/") + "/health", timeout=10
        ) as response:
            health = json.loads(response.read().decode("utf-8"))
        ok = (
            health.get("status") == "ok"
            and health.get("checks", {}).get("postgres") == "ok"
            and health.get("checks", {}).get("redis") == "ok"
        )
        record("compose api health", ok, json.dumps(health.get("checks")))
    except Exception as error:
        record("compose api health", False, str(error))


def behaviour_stage():
    live = live_configured()
    cases = [
        (None, "nop fails", False, "nop_result.txt"),
        ("reference", "oracle passes", True, "oracle_result.txt"),
        ("alternative", "alt_impl passes", True, "alt_impl_result.txt"),
    ]
    for patch_name, label, expect_pass, filename in cases:
        tmp, case = make_case(patch_name)
        try:
            rc, output, seconds = run_full_suite(case, live=live)
            write_evidence(
                filename,
                "%s exit code: %d\nseconds: %.3f\nlive: %s\n%s"
                % (patch_name or "baseline", rc, seconds, live, output),
            )
            ok = (rc == 0) if expect_pass else (rc != 0)
            outcome = "pass" if rc == 0 else "fail"
            expected = "pass" if expect_pass else "fail"
            case_label = patch_name or "nop"
            if case_label == "reference":
                case_label = "oracle"
            if case_label == "alternative":
                case_label = "alt"
            print("verify: %s outcome=%s expected=%s"
                  % (case_label, outcome, expected))
            record(label, ok, "exit %d in %.2fs live=%s"
                   % (rc, seconds, live))
            if not ok:
                print(output[-4000:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def solve_stage():
    for mode, env_extra in (("reference", {}), ("alternative", {"ALT": "1"})):
        tmp, case = make_case(None)
        try:
            env = dict(os.environ)
            env.update(env_extra)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            first = subprocess.run(
                ["bash", str(case / "solution" / "solve.sh"), str(case)],
                capture_output=True, text=True, env=env,
            )
            second = subprocess.run(
                ["bash", str(case / "solution" / "solve.sh"), str(case)],
                capture_output=True, text=True, env=env,
            )
            rc, output, seconds = run_full_suite(case, live=False)
            ok = (
                first.returncode == 0
                and second.returncode == 0
                and "no-op" in second.stdout
                and rc == 0
            )
            record(
                "solve.sh %s mode" % mode, ok,
                "apply=%d reapply=%d suite=%d in %.2fs"
                % (first.returncode, second.returncode, rc, seconds),
            )
            if not ok:
                print(first.stdout, first.stderr)
                print(second.stdout, second.stderr)
                print(output[-4000:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    # Rollback safety: a drifted tree is refused and left unchanged.
    tmp, case = make_case(None)
    try:
        target = case / "environment" / "app" / "sla_engine.py"
        text = target.read_text(encoding="utf-8")
        target.write_text(
            text.replace('"alerts": [],', '"alerts": ["drift"],'),
            encoding="utf-8",
        )
        before = hashlib.sha256(target.read_bytes()).hexdigest()
        proc = subprocess.run(
            ["bash", str(case / "solution" / "solve.sh"), str(case)],
            capture_output=True, text=True,
        )
        after = hashlib.sha256(target.read_bytes()).hexdigest()
        record(
            "solve.sh rollback safe",
            proc.returncode != 0 and before == after,
            "drifted tree refused with exit %d" % proc.returncode,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def checkpoint_stage():
    for stage in ("m1", "m2", "m3", "m4"):
        script = REPO / "milestones" / "checkpoints" / stage / "verify.sh"
        proc = subprocess.run(
            ["sh", str(script)], capture_output=True, text=True,
        )
        record(
            "checkpoint %s verify" % stage,
            proc.returncode == 0,
            (proc.stdout + proc.stderr).strip().splitlines()[-1]
            if (proc.stdout + proc.stderr).strip() else "no output",
        )


def seed_stage():
    sys.path.insert(0, str(REPO / "environment"))
    from app.seed_data import seed_manifest

    recorded = json.loads((REPO / "data" / "seed_manifest.json").read_text())
    fresh = seed_manifest()
    record(
        "seed manifest reproduces",
        recorded == fresh and fresh["synthetic"] is True,
        "events=%d sha256=%s" % (fresh["parcels"], fresh["sha256"][:16]),
    )


def anti_cheat_audit_stage():
    mutants = json.loads((OUT_DIR / "mutation_report.json").read_text())
    controls = json.loads((OUT_DIR / "negative_controls.json").read_text())
    rejected = sum(1 for c in controls if c["rejected"])
    lines = [
        "# Anti-cheat audit",
        "",
        "Failure isolation is structural, not procedural. The image",
        "copies only the starting application, database init scripts,",
        "fixtures, instruction, and the pinned driver lockfile. The",
        "compose solve service mounts only the starting source",
        "package. Tests, solution patches, checkpoints, and audit",
        "material are absent from its filesystem, and the verify",
        "profile is the only service that mounts the whole package,",
        "read only. The anti-cheat tests assert these properties",
        "against the delivered files on every verification run,",
        "together with a fair import allowlist built from",
        "sys.stdlib_module_names plus the two pinned drivers.",
        "",
        "The baseline genuinely fails the behaviour suite, and two",
        "distinct implementations pass it, which rules out tests",
        "that merely fingerprint one solution. Their patch similarity",
        "is checked below 0.45. Negative controls rejected: %d of %d,"
        % (rejected, len(controls)),
        "covering manifest parity breakage, skipped thermal caps,",
        "silenced SLA alerts, and sub five minute webhooks. Mutation",
        "testing killed %d of %d mutants (%.2f percent), so the suite"
        % (mutants["mutants_killed"], mutants["mutants_total"],
           mutants["kill_rate_percent"]),
        "detects boundary drift rather than rubber stamping the",
        "reference.",
        "",
        "No model trial script or placeholder trajectory ships in",
        "this tree. Blind trial evidence, when produced, comes from",
        "a real external model run by the host against a hidden",
        "answer directory, never from a script applying the",
        "reference patch. The compliance scan found no credential",
        "shaped material, duplicate files, orphan modules, or",
        "spoiler phrasing; see the compliance report from this run.",
        "",
    ]
    write_evidence("anti_cheat_audit.md", "\n".join(lines))
    record("anti-cheat audit written", True,
           "controls %d/%d mutants %d/%d"
           % (rejected, len(controls), mutants["mutants_killed"],
              mutants["mutants_total"]))


def checksum_stage():
    manifest_path = REPO / "audit" / "SHA256SUMS"
    if not manifest_path.is_file():
        record("checksum manifest", False, "audit/SHA256SUMS missing")
        return
    tmp, nop_case = make_case(None)
    try:
        checked = 0
        problems = []
        for line in manifest_path.read_text().splitlines():
            if not line.strip():
                continue
            expected, rel = line.split(None, 1)
            rel = rel.strip().lstrip("*")
            if rel.startswith("environment/app/"):
                path = nop_case / rel
            else:
                path = REPO / rel
            if not path.is_file():
                problems.append("missing %s" % rel)
                continue
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != expected:
                problems.append("drift in %s" % rel)
            checked += 1
        record(
            "checksum manifest",
            not problems,
            "%d files verified%s"
            % (checked, ("; " + "; ".join(problems[:5])) if problems else ""),
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def evidence_stage():
    for name in ("nop_result.txt", "oracle_result.txt",
                 "alt_impl_result.txt", "negative_controls.txt",
                 "mutation_report.json", "milestones_report.json",
                 "compliance_scan.txt"):
        path = OUT_DIR / name
        record(
            "evidence %s" % name,
            path.is_file() and path.stat().st_size > 0,
            "%d bytes" % (path.stat().st_size if path.is_file() else 0),
        )


def workspace_state():
    """Which solution, if any, the delivered tree itself carries."""
    for label, patch in (("oracle", "solution/reference.patch"),
                         ("alt", "solution/alt_impl.patch")):
        probe = subprocess.run(
            [sys.executable, "-B", "solution/apply_patch.py",
             "--check-reverse", str(REPO), patch],
            cwd=str(REPO), capture_output=True, text=True,
        )
        if probe.returncode == 0:
            return label
    return "nop"


def main():
    global OUT_DIR
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=None)
    parser.add_argument(
        "--exit-by-state", action="store_true",
        help="exit nonzero when the tree itself is the unsolved "
             "baseline, as the compose verify service requires",
    )
    args = parser.parse_args()
    if args.out_dir:
        OUT_DIR = Path(args.out_dir)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    compose_api_stage()
    behaviour_stage()
    solve_stage()
    record("negative controls",
           run_script("audit/run_negative_controls.py",
                      ["--out-dir", str(OUT_DIR)]) == 0,
           "see negative_controls.txt")
    record("mutation testing",
           run_script("audit/run_mutants.py",
                      ["--out-dir", str(OUT_DIR)]) == 0,
           "see mutation_report.json")
    record("milestone replay",
           run_script("audit/verify_milestones.py",
                      ["--out-dir", str(OUT_DIR)]) == 0,
           "see milestones_report.json")
    checkpoint_stage()
    record("compliance scan",
           run_script("audit/compliance_scan.py",
                      ["--out-dir", str(OUT_DIR)]) == 0,
           "see compliance_scan.txt")
    record("spdx scan", run_script("audit/spdx_scan.py") == 0,
           "inventory matches lockfile")
    seed_stage()
    anti_cheat_audit_stage()
    evidence_stage()
    checksum_stage()
    elapsed = time.perf_counter() - started
    if FAILURES:
        print("VERIFY FAILED: %s (%.2fs)" % (", ".join(FAILURES), elapsed))
        return 1
    print(
        "VERIFY OK nop=fail oracle=pass alt=pass controls=fail "
        "mutants=killed milestones=pass compliance=pass live=%s"
        % (1 if live_configured() else 0)
    )
    print("verify passed in %.2fs" % elapsed)
    if args.exit_by_state:
        state = workspace_state()
        print("verify: workspace state=%s" % state)
        if state == "nop":
            # The audit above proves the baseline fails and both
            # solutions pass, but a verify service run against the
            # unsolved tree must itself report failure.
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
