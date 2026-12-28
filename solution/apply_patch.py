"""Minimal unified diff applier with all or nothing semantics.

Failure isolation is the point. Every file is patched in memory first;
nothing touches disk until all hunks in all files validate against the
current tree. A malformed or stale patch therefore leaves the tree
byte identical, which makes solve.sh rollback safe by construction
rather than by cleanup code. Reapplying an already applied patch is
detected and reported as a no-op success, so retries are idempotent.
"""

import re
import sys
from pathlib import Path

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_patch(text):
    files = []
    current = None
    hunk = None
    for line in text.splitlines():
        if line.startswith("--- "):
            current = {"path": None, "hunks": []}
            files.append(current)
            hunk = None
        elif line.startswith("+++ ") and current is not None:
            raw = line[4:].strip()
            current["path"] = raw[2:] if raw.startswith("b/") else raw
        elif line.startswith("@@") and current is not None:
            match = HUNK.match(line)
            hunk = {
                "old_start": int(match.group(1)),
                "new_start": int(match.group(3)),
                "lines": [],
            }
            current["hunks"].append(hunk)
        elif hunk is not None and line[:1] in (" ", "+", "-", "\\"):
            hunk["lines"].append(line)
    return [f for f in files if f["path"]]


def apply_to_text(original, hunks, reverse=False):
    source = original.splitlines()
    output = []
    cursor = 0
    for hunk in hunks:
        start = (hunk["new_start"] if reverse else hunk["old_start"]) - 1
        if start < cursor:
            raise ValueError("overlapping hunks")
        output.extend(source[cursor:start])
        cursor = start
        for line in hunk["lines"]:
            tag, content = line[:1], line[1:]
            if tag == "\\":
                continue
            expected_tag = "+" if reverse else "-"
            produced_tag = "-" if reverse else "+"
            if tag == " ":
                if cursor >= len(source) or source[cursor] != content:
                    raise ValueError("context mismatch")
                output.append(content)
                cursor += 1
            elif tag == expected_tag:
                if cursor >= len(source) or source[cursor] != content:
                    raise ValueError("removed line mismatch")
                cursor += 1
            elif tag == produced_tag:
                output.append(content)
    output.extend(source[cursor:])
    return "\n".join(output) + "\n"


def plan(root, patch_text, reverse=False):
    """Return {path: new_text} or raise ValueError without writing."""
    planned = {}
    for entry in parse_patch(patch_text):
        target = root / entry["path"]
        original = target.read_text(encoding="utf-8")
        planned[target] = apply_to_text(original, entry["hunks"], reverse)
    return planned


def main(argv):
    if len(argv) != 3:
        print("usage: apply_patch.py ROOT PATCH", file=sys.stderr)
        return 2
    root = Path(argv[1])
    patch_text = Path(argv[2]).read_text(encoding="utf-8")
    try:
        planned = plan(root, patch_text)
    except (ValueError, FileNotFoundError) as exc:
        # Maybe it is already applied. Reverse validation succeeding
        # means the desired end state is present: idempotent no-op.
        try:
            plan(root, patch_text, reverse=True)
        except (ValueError, FileNotFoundError):
            print("patch does not apply: %s" % exc, file=sys.stderr)
            return 1
        print("already applied, no-op")
        return 0
    for target, text in planned.items():
        target.write_text(text, encoding="utf-8")
    print("applied %d file(s)" % len(planned))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
