#!/usr/bin/env bash
# Apply the reference implementation, or the alternative when ALT=1.
# Idempotent: a second run detects the applied state and exits 0.
# Rollback safe: the applier validates every hunk in memory before
# writing any file, so a failed run leaves the tree unchanged.
# The optional target may be the repository root or the environment
# directory; patch paths are repository relative either way.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$SCRIPT_DIR/..}"
if [ "${ALT:-0}" = "1" ]; then
  PATCH="$SCRIPT_DIR/alt_impl.patch"
else
  PATCH="$SCRIPT_DIR/reference.patch"
fi
python3 -B "$SCRIPT_DIR/apply_patch.py" "$TARGET" "$PATCH"
