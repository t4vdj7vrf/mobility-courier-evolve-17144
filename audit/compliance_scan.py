"""Compliance scan for the v3 live infrastructure contract.

Read only by default. With --out-dir, writes compliance_report.json
and compliance_scan.txt into that directory instead of touching the
package. Proves zero orphan modules from the facade entrypoint,
zero duplicate files, zero spoiler or fake component phrasing in
the starting source, real driver pins, compose and image
boundaries, reliable checkpoint scripts, and clean punctuation and
secret hygiene, without modifying anything. Every check passes on
the starting tree and on a tree with a solution already applied.
"""

import argparse
import ast
import hashlib
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = ROOT / "environment" / "app"


def module_graph():
    graph = {}
    for path in sorted(BASE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        deps = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module and node.module.startswith("app."):
                    deps.add(node.module.split(".")[1])
                elif node.module == "app":
                    for alias in node.names:
                        deps.add(alias.name.split(".")[0])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("app."):
                        deps.add(alias.name.split(".")[1])
        graph[path.stem] = deps
    return graph


def reachable(graph, start):
    seen = set()
    stack = [start]
    while stack:
        name = stack.pop()
        if name in seen or name not in graph:
            continue
        seen.add(name)
        stack.extend(graph[name])
    return seen


def duplicate_files():
    by_hash = {}
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.name == "SHA256SUMS":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        by_hash.setdefault(digest, []).append(
            str(path.relative_to(ROOT))
        )
    return [paths for paths in by_hash.values() if len(paths) > 1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    problems = []

    sources = sorted(BASE.glob("*.py"))
    src_bytes = sum(path.stat().st_size for path in sources)
    if len(sources) < 14:
        problems.append("starting modules %d below 14" % len(sources))
    if src_bytes < 55000:
        problems.append("starting source bytes %d below 55000" % src_bytes)

    lines = []
    for path in sources:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and any(char.isalnum() for char in stripped):
                lines.append(stripped)
    duplicate_rate = 1.0 - len(set(lines)) / len(lines) if lines else 0.0
    if duplicate_rate > 0.20:
        problems.append(
            "duplicate line rate %.4f above 0.20" % duplicate_rate
        )

    graph = module_graph()
    reached = reachable(graph, "api")
    modules = {path.stem for path in sources} - {"__init__"}
    orphans = sorted(modules - reached)
    if orphans:
        problems.append("orphan modules: %s" % ", ".join(orphans))

    duplicates = duplicate_files()
    if duplicates:
        problems.append("duplicate files: %s" % duplicates)

    spoiler_phrases = [
        "predates the round", "silently overloaded", "not yet implemented",
        "deliberately broken", "todo:", "fixme", "round 1 only",
        "baseline predates", "hidden correct implementation",
    ]
    fake_phrases = [
        "no database driver", "without a server", "driver is injected",
        "standard library alone", "standard library only",
        "no postgres driver", "hand rolled resp", "fake driver",
        "paper postgres", "paper redis",
    ]
    scan_files = list(sources) + [
        ROOT / "instruction.md", ROOT / "README.md", ROOT / "Dockerfile",
        ROOT / "docker-compose.yml", ROOT / "LICENSE_AND_PROVENANCE.md",
    ]
    for path in scan_files:
        text = path.read_text(encoding="utf-8").lower()
        for phrase in spoiler_phrases + fake_phrases:
            if phrase in text:
                problems.append("%s contains %r" % (path.name, phrase))

    for forbidden in ("audit/run_model_trial.py",
                      "db/migrations", "db/seed.sql",
                      "environment/db/schema.sql",
                      "requirements.txt", ".gitignore"):
        if (ROOT / forbidden).exists():
            problems.append("forbidden path present: %s" % forbidden)

    # Sealed host evidence is welcome only with real metered tokens;
    # a zero token placeholder log is a fake trial artifact.
    trial_log = ROOT / "audit" / "model_trial_log.jsonl"
    if trial_log.exists():
        total_in = 0
        for line in trial_log.read_text(encoding="utf-8").splitlines():
            if '"input_tokens"' in line:
                try:
                    total_in += int(
                        line.split('"input_tokens":')[1]
                        .split(",")[0].split("}")[0]
                    )
                except ValueError:
                    problems.append("trial log token count unreadable")
        if total_in <= 0:
            problems.append("trial log carries no metered tokens")

    sql_files = sorted((ROOT / "db" / "init").glob("*.sql"))
    if len(sql_files) != 1:
        problems.append("db/init must hold exactly one sql file")

    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    for pin in ("pg8000==1.31.2", "redis==5.2.1"):
        if pin not in lock:
            problems.append("requirements.lock missing %s" % pin)

    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    for needle in ("pip install --no-cache-dir -r requirements.lock",
                   "PYTHONDONTWRITEBYTECODE=1", "PYTHONUNBUFFERED=1",
                   "COPY requirements.lock", "COPY environment",
                   "COPY db/init", "COPY fixtures",
                   "COPY instruction.md"):
        if needle not in dockerfile:
            problems.append("Dockerfile missing %s" % needle)
    for forbidden in ("COPY tests", "COPY solution", "COPY checkpoints",
                      "COPY checks", "COPY milestones", "COPY audit",
                      "COPY verification", "COPY verifier"):
        if forbidden in dockerfile:
            problems.append("Dockerfile contains %s" % forbidden)

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for needle in ("postgres:16.4-alpine", "redis:7.2-alpine",
                   "pg_isready", "redis-cli", "driver: bridge",
                   "internal: true", "PGHOST: db", "REDIS_HOST: cache",
                   "API_BASE_URL: http://api:8080",
                   "REQUIRE_LIVE_INFRA", "service_healthy",
                   "app.http_service",
                   "./environment/app:/workspace/environment/app:ro"):
        if needle not in compose:
            problems.append("docker-compose.yml missing %s" % needle)
    if "network_mode" in compose:
        problems.append("docker-compose.yml sets network_mode")

    storage = (BASE / "storage_pg.py").read_text(encoding="utf-8")
    for needle in ("import pg8000.dbapi", "pg8000.dbapi.connect",
                   "finally:", "SELECT 1"):
        if needle not in storage:
            problems.append("storage_pg.py missing %s" % needle)
    cache = (BASE / "cache_redis.py").read_text(encoding="utf-8")
    for needle in ("import redis", "redis.Redis", "setex", "sadd",
                   "finally:"):
        if needle not in cache:
            problems.append("cache_redis.py missing %s" % needle)
    http = (BASE / "http_service.py").read_text(encoding="utf-8")
    for needle in ("ThreadingHTTPServer", "/health", "service_factory"):
        if needle not in http:
            problems.append("http_service.py missing %s" % needle)

    anti = (ROOT / "tests" / "test_anti_cheat.py").read_text(
        encoding="utf-8"
    )
    if "sys.stdlib_module_names" not in anti:
        problems.append("anti-cheat allowlist is not stdlib based")
    narrow = "\\b" + "requ" + "ests\\b"
    if narrow in anti:
        problems.append("anti-cheat carries a narrow banned word regex")
    bare = "\\b" + "tes" + "ts\\b"
    if bare in anti:
        problems.append("anti-cheat carries a bare path word regex")

    for stage in ("m1", "m2", "m3", "m4"):
        script = ROOT / "milestones" / "checkpoints" / stage / "verify.sh"
        if not script.is_file():
            problems.append(
                "missing milestones/checkpoints/%s/verify.sh" % stage
            )
            continue
        text = script.read_text(encoding="utf-8")
        if "PYTHONDONTWRITEBYTECODE=1" not in text:
            problems.append("%s verify.sh lacks bytecode guard" % stage)
        if "python3 -B" not in text:
            problems.append("%s verify.sh lacks python3 -B" % stage)
        if "| tail" in text or "| head" in text:
            problems.append("%s verify.sh pipes through a truncator" % stage)

    banned_chars = [chr(code) for code in (0x2013, 0x2014, 0x2022,
                                           0x2190, 0x2192)]
    bold_label = re.compile(r"^- \*\*[^*\n]+\*\*:")
    secret_patterns = [
        re.compile(
            r"(api[_-]?key|access[_-]?token|client[_-]?secret)"
            r"\s*[:=]\s*['\"][^'\"]+['\"]", re.I),
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile("adoption" + "_url"),
        re.compile(r"password\s*[:=]\s*['\"][^'\"]+['\"]", re.I),
    ]
    scanned = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.suffix not in (".py", ".md", ".yml", ".yaml", ".json",
                               ".jsonl", ".sql", ".sh", ".txt", ".patch",
                               ".lock", ""):
            continue
        if path.name == "SHA256SUMS":
            continue
        text = path.read_text(encoding="utf-8", errors="strict")
        scanned += 1
        for char in banned_chars:
            if char in text:
                problems.append(
                    "banned punctuation in %s" % path.relative_to(ROOT)
                )
        for line in text.splitlines():
            if bold_label.search(line):
                problems.append(
                    "bold label list in %s" % path.relative_to(ROOT)
                )
                break
        for pattern in secret_patterns:
            if pattern.search(text):
                problems.append(
                    "secret pattern in %s" % path.relative_to(ROOT)
                )

    report = {
        "src_files": len(sources),
        "src_bytes": src_bytes,
        "duplicate_line_rate": round(duplicate_rate, 4),
        "orphan_modules": orphans,
        "duplicate_files": duplicates,
        "scanned_files": scanned,
        "problems": problems,
        "ok": not problems,
    }
    if args.out_dir:
        out_dir = pathlib.Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "compliance_report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        lines_out = [
            "compliance scan %s" % ("ok" if not problems else "FAILED"),
            "src_files=%d src_bytes=%d duplicate_line_rate=%.4f"
            % (len(sources), src_bytes, duplicate_rate),
            "orphan_modules=%s" % (orphans or "none"),
            "duplicate_files=%s" % (duplicates or "none"),
            "scanned_files=%d" % scanned,
        ]
        lines_out.extend("problem: %s" % p for p in problems)
        (out_dir / "compliance_scan.txt").write_text(
            "\n".join(lines_out) + "\n", encoding="utf-8"
        )
    for problem in problems:
        print("compliance problem: %s" % problem)
    print(
        "COMPLIANCE %s src_files=%d src_bytes=%d dup_rate=%.4f orphans=%d"
        % ("OK" if not problems else "FAILED", len(sources), src_bytes,
           duplicate_rate, len(orphans))
    )
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
