"""Secret and personal data scan over the delivered tree.

Patterns are assembled at runtime so the scanner does not flag its own
source. The scan covers every text file outside version control and
bytecode caches. Zero hits is the only passing outcome; a single
credential shaped string fails verification, because a leaked fixture
credential is indistinguishable from a real one to an attacker.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import REPO  # noqa: E402

PATTERNS = [
    ("github token", re.compile("gh" + r"p_[A-Za-z0-9]{20,}")),
    ("github fine grained token", re.compile("github" + r"_pat_[A-Za-z0-9_]{20,}")),
    ("aws access key", re.compile("AK" + r"IA[0-9A-Z]{16}")),
    ("private key block", re.compile("BEGIN " + r"(RSA |EC |OPENSSH )?PRIVATE KEY")),
    ("bearer credential", re.compile(r"Bearer\s+[A-Za-z0-9._-]{24,}")),
    ("email address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("account claim link", re.compile("adoption" + r"_url")),
]


def main():
    hits = []
    scanned = 0
    for path in sorted(REPO.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(REPO)
        if any(part in (".git", "__pycache__") for part in rel.parts):
            continue
        if rel.as_posix() == "audit/SHA256SUMS":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        scanned += 1
        for label, pattern in PATTERNS:
            if pattern.search(text):
                hits.append("%s: %s" % (rel.as_posix(), label))
    lines = [
        "compliance scan over %d files" % scanned,
        "secret or personal data hits: %d" % len(hits),
    ]
    lines.extend(hits)
    lines.append("result: %s" % ("CLEAN" if not hits else "FAILED"))
    text = "\n".join(lines) + "\n"
    (REPO / "audit" / "compliance_scan.txt").write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if not hits else 1


if __name__ == "__main__":
    raise SystemExit(main())
