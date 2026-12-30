#!/usr/bin/env bash
# Full verification entrypoint. Evidence is written to a temporary
# directory so the run works against a read only mount, as in the
# compose verify service, and never dirties the delivered tree.
# Container mode: docker compose --profile verify run --rm verify
# runs this same command against live Postgres, Redis, and HTTP.
set -u
export PYTHONDONTWRITEBYTECODE=1
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$ROOT"
python3 -B audit/verify_all.py --out-dir "$WORK" "$@"
