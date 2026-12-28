"""Print a summary of the deterministic synthetic seed dataset.

The dataset is generated, never loaded from real operations. Running
this script twice with the same seed prints identical output, which is
the reproducibility contract the checkpoints rely on.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.seed_data import SEED, generate_dataset  # noqa: E402


def main():
    data = generate_dataset(SEED)
    summary = {
        "seed": SEED,
        "nodes": len({e["a"] for e in data["edges"]} | {e["b"] for e in data["edges"]}),
        "edges": len(data["edges"]),
        "vans": len(data["vans"]),
        "parcels": len(data["parcels"]),
        "urgent_medical": sum(
            1 for p in data["parcels"] if p["priority"] == "urgent_medical"
        ),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
