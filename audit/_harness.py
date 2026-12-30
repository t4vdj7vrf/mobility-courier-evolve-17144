"""Shared case builder for audit scripts.

Every audit stage works in a throwaway copy of the repository. The
starting tree is derived by reverse applying a solution patch when
one is already present, so verification produces the same verdict
whether it starts from the delivered tree or from a tree where the
host applied the reference or alternative implementation first.
Live stages start an HTTP listener from the case copy itself, so
the served behaviour is the behaviour under test, while Postgres
and Redis come from the compose environment.
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APPLIER = REPO / "solution" / "apply_patch.py"
PATCHES = {
    "reference": REPO / "solution" / "reference.patch",
    "alternative": REPO / "solution" / "alt_impl.patch",
}
LIVE_ENV_KEYS = (
    "REQUIRE_LIVE_INFRA", "PGHOST", "PGPORT", "PGDATABASE", "PGUSER",
    "REDIS_HOST", "REDIS_PORT", "API_BASE_URL",
)


def live_configured():
    return os.environ.get("REQUIRE_LIVE_INFRA") == "1" or bool(
        os.environ.get("PGHOST")
    )


def _ignore(_dir, names):
    return [n for n in names if n in (".git", "__pycache__", ".ruff_cache")]


def _apply(case, patch, reverse=False):
    command = [sys.executable, "-B", str(APPLIER)]
    if reverse:
        command.append("--reverse")
    command += [str(case), str(patch)]
    proc = subprocess.run(command, capture_output=True, text=True)
    return proc.returncode == 0, proc.stdout + proc.stderr


def make_case(patch_name=None):
    """Copy the repo, normalise to the starting tree, apply a patch."""
    tmp = tempfile.mkdtemp(prefix="courier-case-")
    case = Path(tmp) / "repo"
    shutil.copytree(REPO, case, ignore=_ignore)
    for patch in PATCHES.values():
        ok, _output = _apply(case, patch, reverse=True)
        if ok:
            break
    if patch_name is not None:
        ok, output = _apply(case, PATCHES[patch_name])
        if not ok:
            raise RuntimeError(
                "patch %s did not apply: %s" % (patch_name, output)
            )
    return tmp, case


def base_env(case, live=False):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    existing = env.get("PYTHONPATH", "")
    parts = [str(case / "environment")]
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env.pop("COURIER_ROOT", None)
    if not live:
        for key in LIVE_ENV_KEYS:
            env.pop(key, None)
    return env


def _free_port():
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


def _wait_health(port, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:%d/health" % port, timeout=3
            ) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def run_unittest(case, targets, live=False):
    """Run unittest targets in a case; returns (rc, output, seconds)."""
    env = base_env(case, live=live)
    server = None
    started = time.perf_counter()
    try:
        if live:
            port = _free_port()
            server_env = dict(env)
            server_env["API_HOST"] = "127.0.0.1"
            server_env["API_PORT"] = str(port)
            server = subprocess.Popen(
                [sys.executable, "-B", "-m", "app.http_service"],
                cwd=case / "environment",
                env=server_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if not _wait_health(port):
                output = ""
                if server.poll() is not None:
                    output = server.stdout.read()
                return 1, "case http listener unhealthy\n" + output, (
                    time.perf_counter() - started
                )
            env["API_BASE_URL"] = "http://127.0.0.1:%d" % port
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "unittest"] + list(targets),
            cwd=case, env=env, capture_output=True, text=True,
        )
        return proc.returncode, proc.stdout + proc.stderr, (
            time.perf_counter() - started
        )
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)


def run_full_suite(case, live=False):
    return run_unittest(
        case, ["discover", "-s", "tests"], live=live
    )


def run_behaviour(case):
    return run_unittest(case, ["tests.test_outputs"], live=False)
