#!/usr/bin/env bash
# Full verification, local sandbox first.
# Local mode needs only Python 3.12 and sha256sum: the domain core is
# standard library only, so no Docker daemon and no installs are
# required to reproduce every number in audit/.
# Container mode: docker compose --profile verify run verify
# runs the test suite inside the two container topology, where the
# solve service remains isolated from tests and solution material.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHONDONTWRITEBYTECODE=1 python3 audit/verify_all.py
