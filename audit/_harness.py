"""Shared helpers for audit scripts.

Every audit run works on a disposable copy of the environment tree.
The delivered baseline is never mutated in place, so a crashed audit
cannot leave the repository in a half solved state, and rerunning an
audit always starts from the same pristine inputs.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def make_tree(patch_name=None):
    """Copy environment/ to a temp dir, optionally applying a patch."""
    tmp = Path(tempfile.mkdtemp(prefix="courier-audit-"))
    tree = tmp / "environment"
    shutil.copytree(REPO / "environment", tree)
    if patch_name:
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO / "solution" / "apply_patch.py"),
                str(tree),
                str(REPO / "solution" / patch_name),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError("patch %s failed: %s" % (patch_name, proc.stderr))
    return tmp, tree


def run_behaviour_tests(tree, classes=None):
    """Run behaviour tests against a tree. Returns (rc, output, seconds)."""
    if classes:
        targets = ["tests.test_outputs." + name for name in classes]
    else:
        targets = ["tests.test_outputs"]
    env = dict(os.environ)
    env["COURIER_ROOT"] = str(tree)
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", *targets],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )
    elapsed = time.perf_counter() - started
    return proc.returncode, (proc.stdout + proc.stderr), elapsed


def mutate(tree, rel_path, old, new):
    """Replace one exact string in a tree file, failing loudly if absent."""
    target = tree / rel_path
    text = target.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise RuntimeError(
            "mutation anchor %r found %d times in %s"
            % (old, text.count(old), rel_path)
        )
    target.write_text(text.replace(old, new), encoding="utf-8")
