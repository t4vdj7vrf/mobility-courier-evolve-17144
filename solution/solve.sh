#!/usr/bin/env bash
# Apply the reference implementation to the environment tree.
# Idempotent: a second run detects the applied state and exits 0.
# Rollback safe: the applier validates every hunk in memory before
# writing any file, so a failed run leaves the tree unchanged.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$SCRIPT_DIR/../environment}"
python3 "$SCRIPT_DIR/apply_patch.py" "$TARGET" "$SCRIPT_DIR/reference.patch"
