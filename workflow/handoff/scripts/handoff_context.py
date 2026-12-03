#!/usr/bin/env python3
"""Capture objective repo state to seed a handoff document.

Gathers the git branch, recent commits, and changed/untracked files so the
in-progress state of the work is recorded factually rather than from memory.

With --check FILE it instead checks a finished handoff doc is ready to be the prompt
of a background agent: required sections present, no unfilled <placeholders>, no
secret-looking strings, a bounded size. It then prints a launch command.

Usage:
  python3 handoff_context.py --repo . --format markdown
  python3 handoff_context.py --check handoff.md --name "Finish export flag"

Exit codes: 0 = ok / ready, 1 = handoff not ready (--check only),
2 = unusable input (missing/empty/non-text file, not a git repo).
Standard library only; no network or LLM calls; never launches anything itself.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys


def _git(repo: str, *args: str) -> str:
    """Run a git command in *repo*; return stdout (stripped) or '' on failure."""
    try:
        out = subprocess.run(
            ["git", "-C", repo, *args],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.rstrip("\n")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def collect(repo: str, commits: int) -> dict:
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() or "(unknown)"
    log = _git(repo, "log", f"-{commits}", "--pretty=format:%h %s")
    status = _git(repo, "status", "--porcelain")

    changed, untracked = [], []
    for line in status.splitlines():
        if not line:
            continue
        code, path = line[:2], line[3:]
        (untracked if code.strip() == "??" else changed).append(path)

    return {
        "branch": branch,
        "recent_commits": [c for c in log.splitlines() if c],
        "changed_files": changed,
        "untracked_files": untracked,
    }


def to_markdown(ctx: dict) -> str:
    lines = ["## Key locations (auto-captured)", ""]
    lines.append(f"- **Branch:** `{ctx['branch']}`")
    if ctx["recent_commits"]:
        lines.append("- **Recent commits:**")
        lines += [f"  - `{c}`" for c in ctx["recent_commits"]]
    if ctx["changed_files"]:
        lines.append("- **Changed (uncommitted):**")
        lines += [f"  - `{f}`" for f in ctx["changed_files"]]
    if ctx["untracked_files"]:
        lines.append("- **Untracked:**")
        lines += [f"  - `{f}`" for f in ctx["untracked_files"]]
    if not (ctx["changed_files"] or ctx["untracked_files"]):
        lines.append("- Working tree clean.")
    return "\n".join(lines) + "\n"


REQUIRED_SECTIONS = ("goal", "current state", "next steps", "start here", "stop and report", "suggested skills")
SECRET_PATTERNS = {
    "private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{30,}\b",
    "API key (sk-)": r"\bsk-[A-Za-z0-9_-]{20,}\b",
    "Slack token": r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b",
    "inline credential": r"(?i)\b(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"]?[^\s'\"<>]{8,}",
}


SECTION_FIX = {
    "goal": "add a '## Goal & done-state' section: 2-3 sentences saying what finished looks like",
    "current state": "add a '## Current state' checklist: done / in progress / untouched",
    "next steps": "add a '## Next steps (in order)' list; each item a verb, a file and an expected outcome",
    "start here": "add a line '**Start here:** step 1 - <the first action>'",
    "stop and report": "add a '## Stop and report when' list: the conditions where the agent must stop and ask",
    "suggested skills": "add a '## Suggested skills' list: skill - the step it covers",
}


def _finding(rule: str, quote: str, fix: str, line: int | None = None) -> dict:
    return {"rule": rule, "line": line, "quote": quote, "fix": fix}


def check_handoff(path: str, max_chars: int) -> dict:
    """Check a handoff doc is fit to be a background agent's whole prompt.

    Raises OSError / UnicodeDecodeError / ValueError (empty file) for unusable input.
    """
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if not text.strip():
        raise ValueError("file is empty")
    lowered = text.lower()
    lines = text.splitlines()
    findings: list[dict] = []
    # A section counts only when it is a markdown heading or a line that starts with bold text.
    headings = " ".join(l.lower() for l in lines if l.lstrip().startswith(("#", "**")))
    for section in REQUIRED_SECTIONS:
        if section not in headings:
            findings.append(_finding(f"missing section: {section}", "(not found in any heading)",
                                     SECTION_FIX[section]))
    seen = set()
    for no, line in enumerate(lines, 1):
        for ph in re.findall(r"<[a-z][^<>\n]{1,60}>", line):
            if ph not in seen:
                seen.add(ph)
                findings.append(_finding("unfilled placeholder", ph,
                                         f"replace {ph} with the real value, or delete the line", no))
    for no, line in enumerate(lines, 1):
        for label, pattern in SECRET_PATTERNS.items():
            m = re.search(pattern, line)
            if m:
                shown = m.group(0)[:6] + "..."
                findings.append(_finding(f"possible secret: {label}", shown,
                                         "delete it and name where the secret lives (for example 'read DB_URL from .env')", no))
    if len(text) > max_chars:
        findings.append(_finding("too long", f"{len(text)} chars (limit {max_chars})",
                                 "cut pasted content; point at files, branches and commits instead"))
    if "```diff" in lowered or lowered.count("\n+") > 40:
        findings.append(_finding("pasted diff", "```diff block or 40+ added lines",
                                 "replace the diff with the branch name and commit hashes"))
    return {"file": path, "chars": len(text), "ready": not findings,
            "problems": [f"{f['rule']}: {f['quote']}" for f in findings], "findings": findings}


def launch_hint(path: str, name: str) -> list[str]:
    """Suggested commands; the user runs one, this script never does."""
    quoted, title = shlex.quote(path), shlex.quote(name)
    return [
        f'claude --bg --name {title} -- "$(cat {quoted})"   # if your Claude Code version has --bg',
        f"nohup claude -p < {quoted} > handoff-run.log 2>&1 &   # headless fallback",
        f'codex exec "$(cat {quoted})"   # Codex CLI equivalent',
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Seed a handoff with objective repo state.")
    p.add_argument("--repo", default=".", help="Path to the git repository (default: .)")
    p.add_argument("--commits", type=int, default=5, help="How many recent commits to include")
    p.add_argument("--format", choices=["markdown", "json", "text"], default="markdown",
                   help="markdown (default) or json; text is accepted as an alias of markdown")
    p.add_argument("--check", metavar="FILE", help="check a handoff doc is ready to seed a background agent")
    p.add_argument("--name", default="Continue handoff", help="display name for the background session")
    p.add_argument("--max-chars", type=int, default=12000, help="size limit for a background prompt")
    args = p.parse_args(argv)

    if args.check:
        try:
            result = check_handoff(args.check, args.max_chars)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            print(f"error: cannot use {args.check}: {exc}", file=sys.stderr)
            return 2
        result["launch"] = launch_hint(args.check, args.name) if result["ready"] else []
        if args.format == "json":
            print(json.dumps(result, indent=2))
        else:
            if result["ready"]:
                print(f"READY: {args.check} ({result['chars']} chars, all required sections, no placeholders or secrets)")
                print("Launch one of (check `--help` on your CLI first):")
                print("\n".join(f"  {cmd}" for cmd in result["launch"]))
            else:
                print(f"NOT READY: {args.check} - {len(result['findings'])} problem(s), {result['chars']} chars")
                for f in result["findings"]:
                    where = f" (line {f['line']})" if f["line"] else ""
                    print(f"  - {f['rule']}{where}: {f['quote']}")
                    print(f"      fix: {f['fix']}")
        return 0 if result["ready"] else 1

    ctx = collect(args.repo, args.commits)
    if ctx["branch"] == "(unknown)" and not ctx["recent_commits"]:
        print(f"error: '{args.repo}' is not a git repository (or git is unavailable).", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(ctx, indent=2))
    else:
        print(to_markdown(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
