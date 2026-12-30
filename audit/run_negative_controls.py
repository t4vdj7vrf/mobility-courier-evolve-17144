"""Negative controls: shortcut patches that must be rejected.

Each control is a plausible cheating or careless change applied on
top of the reference implementation in a throwaway copy. The
behaviour suite must fail on every one. A control that passes would
mean the suite cannot tell the real rule from the shortcut.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO, make_case, run_behaviour  # noqa: E402

CONTROLS = [
    "break_r1_parity.patch",
    "skip_thermal_cap.patch",
    "silence_sla_alerts.patch",
    "fire_sub5_webhook.patch",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    results = []
    lines = []
    for name in CONTROLS:
        tmp, case = make_case("reference")
        try:
            patch = REPO / "audit" / "negative_controls" / name
            proc = subprocess.run(
                [sys.executable, "-B",
                 str(REPO / "solution" / "apply_patch.py"),
                 str(case), str(patch)],
                capture_output=True, text=True,
            )
            if proc.returncode != 0:
                results.append({
                    "control": name, "rejected": False,
                    "detail": "control patch did not apply",
                })
                lines.append("%s patch failed to apply" % name)
                continue
            rc, _output, seconds = run_behaviour(case)
            rejected = rc != 0
            results.append({
                "control": name, "rejected": rejected,
                "exit_code": rc, "seconds": round(seconds, 3),
            })
            lines.append(
                "%s rejected=%s exit=%d" % (name, rejected, rc)
            )
            print(lines[-1])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    out_dir = Path(args.out_dir) if args.out_dir else Path(__file__).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "negative_controls.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "negative_controls.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    rejected = sum(1 for r in results if r["rejected"])
    print("negative controls rejected %d of %d" % (rejected, len(results)))
    return 0 if rejected == len(CONTROLS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
