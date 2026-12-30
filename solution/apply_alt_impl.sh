#!/usr/bin/env bash
# Apply the alternative implementation. Same idempotency and
# rollback guarantees as solve.sh; see that script for details.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$SCRIPT_DIR/..}"
python3 -B "$SCRIPT_DIR/apply_patch.py" "$TARGET" "$SCRIPT_DIR/alt_impl.patch"
