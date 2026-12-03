#!/usr/bin/env python3
"""Lint branch names against a naming convention.

Reads a text file of branch names (one per line, `#` comments allowed, `git branch` output
with a leading `* ` accepted) or a JSON list / {"branches": [...]}. Every failing name gets
the rule it broke and a suggested rename.

Default pattern (a heuristic convention, override with --pattern): a Conventional-Commit
type, a slash, then a lowercase-hyphen slug that may start with a tracker id:
  feat/saved-searches   fix/PAY-12-card-timeout
Long-lived names (main, master, develop, ...) are counted as reserved and are not findings.

Usage:
  python3 branch_naming_validator.py branches.txt
  python3 branch_naming_validator.py --input branches.json --format json
  python3 branch_naming_validator.py --input branches.txt --pattern '^(feat|fix)/[a-z0-9-]+$'

Exit codes: 0 = every branch conforms, 1 = at least one violation, 2 = input missing,
unreadable, empty or an invalid --pattern. Standard library only; no network.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TYPES = "feat|feature|fix|chore|hotfix|refactor|docs|test|perf|ci"
DEFAULT_PATTERN = rf"^({TYPES})/([A-Za-z]+-[0-9]+-)?[a-z0-9]+(-[a-z0-9]+)*$"
RESERVED = {"main", "master", "dev", "develop", "staging", "production", "release", "HEAD"}
MAX_LEN = 70


def load_branches(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("branches")
        if not isinstance(data, list):
            raise ValueError("JSON must be a list or an object with a 'branches' list")
        return [str(x).strip() for x in data if str(x).strip()]
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("* "):
            line = line[2:].strip()
        out.append(line)
    return out


def suggest(name: str) -> str:
    """Propose a conforming name from a bad one."""
    head, _, rest = name.partition("/")
    if not rest:
        head, rest = "feat", name
    head = head.lower() if head.lower() in TYPES.split("|") else "feat"
    slug = re.sub(r"[^a-z0-9]+", "-", rest.lower()).strip("-") or "change"
    return f"{head}/{slug}"[:MAX_LEN].rstrip("-")


def validate(branches: list[str], pattern: str) -> list[dict[str, Any]]:
    rx = re.compile(pattern)
    results = []
    for b in branches:
        if b in RESERVED:
            results.append({"branch": b, "status": "reserved", "issues": [], "fix": ""})
            continue
        issues = []
        if re.search(r"\s", b):
            issues.append("contains whitespace")
        bad = [c for c in ("..", "~", "^", ":", "?", "*", "[", "\\") if c in b]
        if bad:
            issues.append(f"contains characters git rejects: {' '.join(bad)}")
        if len(b) > MAX_LEN:
            issues.append(f"too long ({len(b)} chars, limit {MAX_LEN})")
        if "_" in b:
            issues.append("contains underscore (use hyphens)")
        if not rx.match(b):
            issues.append(f"does not match pattern {pattern}")
        if issues:
            results.append({"branch": b, "status": "fail", "issues": issues,
                            "fix": f"rename to `{suggest(b)}`" if pattern == DEFAULT_PATTERN
                            else "rename so it matches the --pattern"})
        else:
            results.append({"branch": b, "status": "pass", "issues": [], "fix": ""})
    return results


def render_text(results: list[dict[str, Any]], pattern: str, md: bool) -> str:
    n = lambda s: sum(1 for r in results if r["status"] == s)
    verdict = (f"FIX {n('fail')} of {len(results)} branch names" if n("fail")
               else f"PASS: {len(results)} branch names checked")
    lines = []
    if md:
        lines += ["# Branch naming", f"Pattern: `{pattern}`", ""]
    else:
        lines += [f"Read {len(results)} branch names; pattern {pattern}"]
    for r in results:
        if r["status"] == "fail":
            lines.append(f"  FAIL {r['branch']}: {'; '.join(r['issues'])}\n       fix: {r['fix']}")
    lines.append(f"{n('pass')} pass, {n('fail')} fail, {n('reserved')} reserved (skipped)")
    lines.append(verdict)
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Validate git branch names against a convention")
    p.add_argument("input_pos", nargs="?", help="branches file (txt or json)")
    p.add_argument("--input", help="branches file (txt or json)")
    p.add_argument("--pattern", default=DEFAULT_PATTERN, help="regex a branch must match")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    a = p.parse_args()
    src = a.input or a.input_pos
    if not src:
        print("error: give a branches file (positional or --input)", file=sys.stderr)
        return 2
    try:
        re.compile(a.pattern)
    except re.error as e:
        print(f"error: invalid --pattern: {e}", file=sys.stderr)
        return 2
    try:
        branches = load_branches(Path(src))
    except (OSError, ValueError, UnicodeDecodeError) as e:  # JSONDecodeError is a ValueError
        print(f"error: cannot read {src}: {e}", file=sys.stderr)
        return 2
    if not branches:
        print(f"error: {src} contains no branch names", file=sys.stderr)
        return 2
    results = validate(branches, a.pattern)
    fmt = "json" if a.json else a.format
    out = (json.dumps({"pattern": a.pattern, "read": len(results), "results": results}, indent=2)
           if fmt == "json" else render_text(results, a.pattern, fmt == "markdown"))
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
    else:
        print(out)
    return 1 if any(r["status"] == "fail" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
