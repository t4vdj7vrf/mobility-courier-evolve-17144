"""Anti-cheat checks over the delivered tree.

The behaviour tests prove the rules hold. These checks prove the
evidence was not manufactured: the baseline really is incomplete, the
two solution patches really differ, the solve container really is
isolated from the grader, and no credential shaped material rides
along in the tree. Patterns are assembled at runtime so this file
does not itself contain the strings it hunts for.
"""

import os
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as handle:
        return handle.read()


class TestAntiCheat(unittest.TestCase):
    def test_baseline_is_genuinely_incomplete(self):
        sla = read("environment/app/sla_engine.py")
        packer = read("environment/app/cargo_packer.py")
        closure = read("environment/app/closure_webhooks.py")
        self.assertIn('"alerts": []', sla)
        self.assertNotIn("thermal_cap_exceeded", packer)
        self.assertIn('"webhook_sent": False', closure)

    def test_two_patches_are_distinct(self):
        reference = read("solution/reference.patch")
        alternative = read("solution/alt_impl.patch")
        self.assertNotEqual(reference, alternative)
        self.assertGreater(len(reference), 1000)
        self.assertGreater(len(alternative), 1000)

    def test_solve_container_is_isolated(self):
        compose = read("docker-compose.yml")
        solve_block = compose.split("verify:")[0]
        for forbidden in ("./tests", "./solution", "./milestones", "./audit"):
            self.assertNotIn(forbidden, solve_block)
        dockerfile = read("Dockerfile")
        self.assertNotIn("COPY tests", dockerfile)
        self.assertNotIn("COPY solution", dockerfile)
        self.assertNotIn("COPY audit", dockerfile)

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
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
            for name in filenames:
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8", errors="ignore") as handle:
                    text = handle.read()
                for marker in markers:
                    self.assertNotIn(marker, text, path)

    def test_no_copyleft_dependency_declared(self):
        requirements = read("requirements.txt").lower()
        for banned in ("psycopg", "httpx", "certifi"):
            self.assertNotIn(banned, requirements)


if __name__ == "__main__":
    unittest.main()
