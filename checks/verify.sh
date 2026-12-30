#!/usr/bin/env bash
# Alternate entrypoint name for the same full verification suite.
# The canonical implementation lives in audit/verify_all.sh; this
# wrapper exists so tooling that looks under checks/ finds it.
set -u
export PYTHONDONTWRITEBYTECODE=1
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec bash "$ROOT/audit/verify_all.sh"
