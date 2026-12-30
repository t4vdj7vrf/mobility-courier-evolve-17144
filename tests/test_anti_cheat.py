"""Anti-cheat checks over the delivered tree.

The behaviour tests prove the rules hold. These checks prove the
evidence was not manufactured: the two solution patches are genuinely
different implementations, the solve container is isolated from the
grader, application imports stay inside a fair allowlist, and no
credential shaped material rides along in the tree. Patterns are
assembled at runtime so this file does not itself contain the
strings it hunts for. Every check passes whether the tree is in its
starting state or a solution has already been applied, because the
verify service may start from either.
"""

import ast
import difflib
import os
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(REPO, "environment", "app")


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as handle:
        return handle.read()


class TestAntiCheat(unittest.TestCase):
    def test_two_patches_are_distinct_implementations(self):
        reference = read("solution/reference.patch")
        alternative = read("solution/alt_impl.patch")
        self.assertNotEqual(reference, alternative)
        self.assertGreater(len(reference), 1000)
        self.assertGreater(len(alternative), 1000)
        similarity = difflib.SequenceMatcher(
            None, reference, alternative
        ).ratio()
        self.assertLess(similarity, 0.45)

    def test_solve_container_is_isolated(self):
        compose = read("docker-compose.yml")
        solve_block = compose.split("solve:")[1].split("verify:")[0]
        for forbidden in ("./tests", "./solution", "./milestones",
                          "./audit", "./checkpoints"):
            self.assertNotIn(forbidden, solve_block)
        dockerfile = read("Dockerfile")
        for forbidden in ("COPY tests", "COPY solution", "COPY audit",
                          "COPY checkpoints", "COPY milestones",
                          "COPY verification", "COPY verifier"):
            self.assertNotIn(forbidden, dockerfile)

    def test_application_imports_stay_in_allowlist(self):
        banned = {"ctypes", "multiprocessing", "pty", "telnetlib"}
        allowed = (sys.stdlib_module_names - banned) | {
            "pg8000", "redis", "app",
        }
        offenders = []
        for name in sorted(os.listdir(APP_DIR)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(APP_DIR, name)
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), filename=path)
            for node in ast.walk(tree):
                roots = []
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0]
                             for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    if node.module:
                        roots = [node.module.split(".")[0]]
                for root in roots:
                    if root not in allowed:
                        offenders.append("%s imports %s" % (name, root))
        self.assertEqual(offenders, [])

    def test_application_does_not_reference_grader_paths(self):
        markers = ["tests/", "solution/", "audit/", "checkpoints/"]
        for name in sorted(os.listdir(APP_DIR)):
            if not name.endswith(".py"):
                continue
            text = read(os.path.join("environment", "app", name))
            for marker in markers:
                self.assertNotIn(marker, text, name)

    def test_no_fake_trial_artifacts(self):
        for rel in ("audit/run_model_trial.py", "requirements.txt"):
            self.assertFalse(
                os.path.exists(os.path.join(REPO, rel)), rel
            )
        log_path = os.path.join(REPO, "audit", "model_trial_log.jsonl")
        if os.path.exists(log_path):
            with open(log_path, encoding="utf-8") as handle:
                total_in = sum(
                    int(line.split('"input_tokens":')[1]
                        .split(",")[0].split("}")[0])
                    for line in handle if '"input_tokens"' in line
                )
            self.assertGreater(total_in, 0)

    def test_no_credential_shaped_material(self):
        markers = [
            "gh" + "p_",
            "github" + "_pat_",
            "AK" + "IA",
            "BEGIN " + "PRIVATE KEY",
            "adoption" + "_url",
            "sk" + "-live",
        ]
        for dirpath, dirnames, filenames in os.walk(REPO):
            dirnames[:] = [d for d in dirnames
                           if d not in (".git", "__pycache__")]
            for name in filenames:
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8", errors="ignore") as handle:
                    text = handle.read()
                for marker in markers:
                    self.assertNotIn(marker, text, path)

    def test_real_drivers_pinned_without_copyleft(self):
        lock = read("requirements.lock")
        self.assertIn("pg8000==1.31.2", lock)
        self.assertIn("redis==5.2.1", lock)
        lowered = lock.lower()
        for banned in ("psycopg", "mysqlclient", "certifi"):
            self.assertNotIn(banned, lowered)


if __name__ == "__main__":
    unittest.main()
