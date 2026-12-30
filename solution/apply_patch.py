"""Unified diff applier with all or nothing semantics.

Failure isolation is the point. Every file is patched in memory
first; nothing touches disk until all hunks in all files validate
against the current tree. A malformed or stale patch therefore
leaves the tree byte identical, which makes solve.sh rollback safe
by construction rather than by cleanup code. Reapplying an already
applied patch is detected and reported as a no-op success, so
retries are idempotent. The reverse mode restores the starting
state, which verification uses to derive the baseline tree even
when a solution was applied before the verify service started.

Patch paths are repository relative. The target may be the
repository root or the environment directory; both resolve to the
same files. Hunk positions are located by exact context search, so
small line drift elsewhere in a file does not break application,
while a changed line inside a hunk still refuses cleanly.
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
    return [f for f in files if f["path"] and f["path"] != "/dev/null"]


def _sequences(hunk, reverse):
    source_lines = []
    output_lines = []
    for line in hunk["lines"]:
        tag, content = line[:1], line[1:]
        if tag == "\\":
            continue
        if tag == " ":
            source_lines.append(content)
            output_lines.append(content)
        elif tag == ("+" if reverse else "-"):
            source_lines.append(content)
        else:
            output_lines.append(content)
    return source_lines, output_lines


def _find(source, needle, cursor, expected):
    """Locate needle at or after cursor, nearest to expected start."""
    if not needle:
        return min(max(expected, cursor), len(source))
    best = None
    for start in range(cursor, len(source) - len(needle) + 1):
        if source[start:start + len(needle)] == needle:
            if best is None or abs(start - expected) < abs(best - expected):
                best = start
            if start == expected:
                break
    if best is None:
        raise ValueError("context does not match")
    return best


def apply_to_text(original, hunks, reverse=False):
    source = original.splitlines()
    output = []
    cursor = 0
    for hunk in hunks:
        expected = (hunk["new_start"] if reverse else hunk["old_start"]) - 1
        source_lines, output_lines = _sequences(hunk, reverse)
        start = _find(source, source_lines, cursor, expected)
        output.extend(source[cursor:start])
        output.extend(output_lines)
        cursor = start + len(source_lines)
    output.extend(source[cursor:])
    return "\n".join(output) + "\n"


def resolve_target(root, patch_path):
    direct = root / patch_path
    if direct.is_file():
        return direct
    if patch_path.startswith("environment/"):
        stripped = root / patch_path[len("environment/"):]
        if stripped.is_file():
            return stripped
    return direct


def plan(root, patch_text, reverse=False):
    """Return {path: new_text} or raise ValueError without writing."""
    planned = {}
    for entry in parse_patch(patch_text):
        target = resolve_target(root, entry["path"])
        original = target.read_text(encoding="utf-8")
        planned[target] = apply_to_text(original, entry["hunks"], reverse)
    return planned


def main(argv):
    flags = ("--reverse", "--check-reverse")
    args = [a for a in argv[1:] if a not in flags]
    reverse = "--reverse" in argv[1:] or "--check-reverse" in argv[1:]
    check_only = "--check-reverse" in argv[1:]
    if len(args) != 2:
        print("usage: apply_patch.py [--reverse] [--check-reverse] "
              "ROOT PATCH", file=sys.stderr)
        return 2
    if args[0].endswith(".patch") and not args[1].endswith(".patch"):
        args = [args[1], args[0]]
    root = Path(args[0])
    patch_text = Path(args[1]).read_text(encoding="utf-8")
    try:
        planned = plan(root, patch_text, reverse=reverse)
    except (ValueError, FileNotFoundError) as exc:
        try:
            plan(root, patch_text, reverse=not reverse)
        except (ValueError, FileNotFoundError):
            print("patch does not apply: %s" % exc, file=sys.stderr)
            return 1
        if reverse:
            # The patch is not present in this tree, so there is
            # nothing to reverse. Report failure so callers probing
            # which solution a tree carries can tell the states apart.
            print("patch not applied, nothing to reverse", file=sys.stderr)
            return 1
        print("already applied, no-op")
        return 0
    if check_only:
        print("patch is applied in this tree")
        return 0
    for target, text in planned.items():
        target.write_text(text, encoding="utf-8")
    print("applied %d file(s)" % len(planned))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
