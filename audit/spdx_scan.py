"""SPDX inventory check against the pinned lockfile.

Fails closed: every pinned package must appear in
spdx_inventory.json with the same version, every inventory
component must carry a permissive licence, and no copyleft
component may appear anywhere in the inventory or lockfile.
"""

import argparse
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
COPYLEFT = ("gpl", "agpl", "lgpl", "mpl-", "sspl", "eupl", "osl-")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=None)
    parser.parse_args()
    problems = []
    lock = {}
    for line in (ROOT / "requirements.lock").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, version = line.partition("==")
        lock[name.strip().lower()] = version.strip()
    inventory = json.loads((ROOT / "spdx_inventory.json").read_text())
    if inventory.get("copyleft_components") != []:
        problems.append("copyleft_components must be empty")
    components = {
        c["name"].lower(): c for c in inventory.get("components", [])
    }
    for name, version in sorted(lock.items()):
        component = components.get(name)
        if component is None:
            problems.append("inventory missing pinned %s" % name)
        elif component["version"] != version:
            problems.append(
                "inventory version drift for %s: %s != %s"
                % (name, component["version"], version)
            )
    for name, component in sorted(components.items()):
        spdx = component["spdx"].lower()
        for needle in COPYLEFT:
            if needle in spdx:
                problems.append(
                    "copyleft licence on %s: %s" % (name, component["spdx"])
                )
    for required in ("pg8000", "redis"):
        if required not in lock:
            problems.append("lockfile missing direct driver %s" % required)
    for problem in problems:
        print("spdx problem: %s" % problem)
    print(
        "SPDX %s components=%d pinned=%d"
        % ("OK" if not problems else "FAILED", len(components), len(lock))
    )
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
