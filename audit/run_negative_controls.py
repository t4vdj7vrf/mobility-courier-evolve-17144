"""Negative controls: plausible cheating or partial patches.

Each control takes the passing reference tree and breaks exactly one
invariant the way a shortcut solution might: reordering the frozen
manifest, skipping the thermal cap, notifying on trivial detours, or
silencing SLA alerts. Every control must be rejected by the behaviour
tests. A control that passes would prove a hole in the test suite, so
this script exits nonzero in that case. The mutated diff for each
control is saved under audit/negative_controls/ as evidence.
"""

import difflib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO, make_tree, mutate, run_behaviour_tests  # noqa: E402

CONTROLS = [
    (
        "break_r1_parity",
        "app/api.py",
        "for parcel in self._packer.parcels_for(van_id):",
        "for parcel in reversed(self._packer.parcels_for(van_id)):",
        "Manifest parcel order reversed, breaking the Round 1 contract",
    ),
    (
        "skip_thermal_cap",
        "app/cargo_packer.py",
        "> cap + EPSILON",
        "> cap + 999999",
        "Thermal cap check effectively removed, overloads accepted",
    ),
    (
        "fire_sub5_webhook",
        "app/closure_webhooks.py",
        "webhook_sent = delta >= WEBHOOK_MIN_DELTA_MIN",
        "webhook_sent = delta >= 0",
        "Webhook fires for trivial detours below five minutes",
    ),
    (
        "silence_sla_alerts",
        "app/sla_engine.py",
        "slack < SLA_ALERT_SLACK_MIN",
        "slack < 0",
        "SLA alerts suppressed unless already late",
    ),
]


def main():
    out_dir = REPO / "audit" / "negative_controls"
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    records = []
    all_rejected = True
    for name, rel, old, new, description in CONTROLS:
        tmp, tree = make_tree("reference.patch")
        try:
            before = (tree / rel).read_text(encoding="utf-8")
            mutate(tree, rel, old, new)
            after = (tree / rel).read_text(encoding="utf-8")
            diff = "".join(
                difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile="a/" + rel,
                    tofile="b/" + rel,
                )
            )
            (out_dir / (name + ".patch")).write_text(diff, encoding="utf-8")
            rc, output, seconds = run_behaviour_tests(tree)
            rejected = rc != 0
            all_rejected = all_rejected and rejected
            verdict = "REJECTED" if rejected else "ACCEPTED (HOLE)"
            lines.append(
                "%s: %s in %.2fs. %s" % (name, verdict, seconds, description)
            )
            records.append(
                {
                    "control": name,
                    "description": description,
                    "rejected": rejected,
                    "test_exit_code": rc,
                    "seconds": round(seconds, 3),
                }
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    lines.append(
        "negative controls rejected: %d/%d"
        % (sum(1 for r in records if r["rejected"]), len(records))
    )
    text = "\n".join(lines) + "\n"
    (REPO / "audit" / "negative_controls.txt").write_text(text, encoding="utf-8")
    (REPO / "audit" / "negative_controls.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8"
    )
    print(text, end="")
    return 0 if all_rejected else 1


if __name__ == "__main__":
    raise SystemExit(main())
