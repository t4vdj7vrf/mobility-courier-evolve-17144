#!/bin/sh
# M4 checkpoint: frozen contract files, seed manifest, and the
# closure detours and webhooks module surface. Exit codes are never swallowed:
# output goes to a temporary file first and a nonzero status fails.
set -u
export PYTHONDONTWRITEBYTECODE=1
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
python3 -B - "$ROOT" "m4" > "$TMP" 2>&1 <<'PYEOF'
import hashlib
import json
import pathlib
import sys
root = pathlib.Path(sys.argv[1])
stage = sys.argv[2]
record = json.loads(
    (root / "milestones" / "checkpoints" / stage / "checkpoint.json").read_text()
)
for rel, expected in record["frozen_sha256"].items():
    actual = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    assert actual == expected, "frozen file drift in %s" % rel
manifest = json.loads((root / "data" / "seed_manifest.json").read_text())
assert manifest["synthetic"] is True
assert manifest["parcels"] == 900
module_text = (root / record["module_file"]).read_text()
assert record["symbol"] in module_text
sys.path.insert(0, str(root / "environment"))
from app.api import CourierService
svc = CourierService()
status, health = svc.health()
assert status == 200 and health["vans"] == 16
status, body = svc.manifest("van-01")
assert status == 200 and body["parcel_count"] > 0
print("m4 checkpoint ok milestone=%s parcels=%d" % (record["milestone"], manifest["parcels"]))
PYEOF
STATUS=$?
cat "$TMP"
if [ "$STATUS" -ne 0 ]; then
  exit 1
fi
exit 0
