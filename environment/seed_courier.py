"""Print the deterministic synthetic seed manifest.

The dataset is generated, never loaded from real operations. Running
this script twice with the same seed prints identical output, which
is the reproducibility contract the checkpoints rely on.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.seed_data import seed_manifest  # noqa: E402


def main():
    print(json.dumps(seed_manifest(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
