"""SPDX inventory for pinned dependencies, failing closed.

The known license table is explicit. A package that is not in the
table, or whose license is copyleft, stops verification. Silently
passing an unreviewed dependency is exactly how a copyleft component
slips into a permissive deliverable, so unknown means failure here.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO  # noqa: E402

KNOWN_LICENSES = {
    "fastapi": "MIT",
    "uvicorn": "BSD-3-Clause",
    "pydantic": "MIT",
    "pyyaml": "MIT",
    "pytest": "MIT",
    "ruff": "MIT",
}
COPYLEFT_MARKERS = ("GPL", "AGPL", "LGPL", "MPL", "EPL", "CDDL")
RUNTIME_COMPONENTS = [
    {"name": "python", "version": "3.12", "spdx": "PSF-2.0", "source": "base image"},
    {"name": "postgres", "version": "16-alpine", "spdx": "PostgreSQL",
     "source": "compose service"},
]


def main():
    entries = list(RUNTIME_COMPONENTS)
    problems = []
    for line in (REPO / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, version = line.partition("==")
        name = name.strip().lower()
        spdx = KNOWN_LICENSES.get(name)
        if spdx is None:
            problems.append("unknown license for %s" % name)
            spdx = "UNKNOWN"
        if any(marker in spdx for marker in COPYLEFT_MARKERS):
            problems.append("copyleft license %s for %s" % (spdx, name))
        entries.append(
            {"name": name, "version": version.strip(), "spdx": spdx,
             "source": "requirements.txt"}
        )
    inventory = {
        "components": entries,
        "copyleft_count": sum(
            1 for e in entries
            if any(m in e["spdx"] for m in COPYLEFT_MARKERS)
        ),
        "problems": problems,
        "core_dependency_note": "application core uses the standard library only",
    }
    (REPO / "audit" / "spdx_inventory.json").write_text(
        json.dumps(inventory, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "spdx components: %d, copyleft: %d, problems: %d"
        % (len(entries), inventory["copyleft_count"], len(problems))
    )
    return 0 if not problems and inventory["copyleft_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
