#!/usr/bin/env python3
"""
skill_contract_check.py - enforce the machine-checkable half of standards/output-standard.md.

For each skill it checks two things:

Static (every script in scripts/):
  no-input      a command-line script that reads no input at all (no arguments, no stdin, no file)
  unused-arg    an argparse option that is parsed and never read
  edit-script   "edit the script to add your data" placeholders
  no-help       `--help` does not exit 0
  orphan-module a script that is not a command and that no command in the skill imports: running it
                does nothing, so a SKILL.md that lists it as a tool is promising something that isn't there

Contract (assets/contract.json, see the standard for the format):
  exit          a run's exit code differs from the declared one
  traceback     a run printed a Python traceback
  empty         a run that should report (exit 0 or 1) printed nothing
  not-json      a run marked "json": true did not print valid JSON
  ignores-input two runs of one tool with different arguments printed the same output
  uncovered     a command-line script that no run exercises (and that is not listed in "library")
  bad-contract  contract.json is missing a field, names a missing file, or is not valid JSON

Runs execute in a throwaway copy of the skill folder, so tools may write files freely.

Usage:
    python3 scripts/skill_contract_check.py --skill marketing/landing-page-generator
    python3 scripts/skill_contract_check.py --domain marketing --format json
    python3 scripts/skill_contract_check.py --all --summary
    python3 scripts/skill_contract_check.py --all --require-contract   # once every skill has one

Exit codes: 0 every checked skill passes, 1 findings, 2 bad usage (unknown skill or domain).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_manifest import REPO_ROOT, discover_skill_dirs  # noqa: E402

EDIT_RE = re.compile(r"[Ee]dit (?:this|the) script|[Rr]eplace (?:this|it|these) with your (?:own )?data")
INPUT_RE = re.compile(r"\bopen\(|sys\.stdin|read_text\(|read_bytes\(|json\.load\(|csv\.|fileinput|input\(")
TRACEBACK = "Traceback (most recent call last)"
# Values that legitimately change between two runs of the same tool
VOLATILE_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[+-]\d{2}:?\d{2}|Z)?|/tmp\S*|/private/\S*|/var/folders/\S*")


def finding(skill: str, rule: str, where: str, message: str) -> dict:
    return {"skill": skill, "rule": rule, "where": where, "message": message}


# --------------------------------------------------------------------------- static checks

def is_command(tree: ast.Module) -> bool:
    """True when the module runs something under `if __name__ == "__main__":`."""
    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            names = {getattr(n, "id", None) for n in ast.walk(node.test)}
            consts = {getattr(n, "value", None) for n in ast.walk(node.test)}
            if "__name__" in names and "__main__" in consts:
                return True
    return False


def argparse_dests(tree: ast.Module) -> list[str]:
    dests = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument":
            names = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            dest = next((k.value.value for k in node.keywords
                         if k.arg == "dest" and isinstance(k.value, ast.Constant)), None)
            action = next((k.value.value for k in node.keywords
                           if k.arg == "action" and isinstance(k.value, ast.Constant)), None)
            if action in ("help", "version"):
                continue
            if not dest:
                longs = [n for n in names if n.startswith("--")]
                dest = (longs[0] if longs else names[0] if names else "").lstrip("-").replace("-", "_")
            if dest:
                dests.append(dest)
    return dests


def static_findings(skill: str, script: Path) -> tuple[list[dict], bool]:
    """Findings for one script, and whether it is a command (has a __main__ block)."""
    rel = f"scripts/{script.name}"
    try:
        src = script.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        return [finding(skill, "bad-script", rel, f"cannot parse: {exc}")], False
    out: list[dict] = []
    command = is_command(tree)
    if EDIT_RE.search(src):
        out.append(finding(skill, "edit-script", rel, "asks the user to edit the script instead of reading input"))
    if not command:
        return out, False
    takes_args = "argparse" in src or "sys.argv" in src or "click" in src
    if not takes_args and not INPUT_RE.search(src):
        out.append(finding(skill, "no-input", rel, "a command that reads no arguments, stdin or file: its output cannot depend on the user"))
    # An option counts as read when it is accessed on a non-self name (`args.x`, `opts.x`) or named
    # in getattr(obj, "x"). A dict key or `self.x` with the same name does not count. When the file
    # reads options dynamically (vars(args), __dict__, getattr with a computed name), skip the check.
    dynamic = "vars(" in src or "__dict__" in src or any(
        isinstance(n, ast.Call) and getattr(n.func, "id", "") == "getattr" and len(n.args) > 1
        and not isinstance(n.args[1], ast.Constant) for n in ast.walk(tree))
    if not dynamic:
        read = {n.attr for n in ast.walk(tree)
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id != "self"}
        read |= {n.args[1].value for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("getattr", "hasattr")
                 and len(n.args) > 1 and isinstance(n.args[1], ast.Constant)}
        for dest in argparse_dests(tree):
            if dest not in read:
                out.append(finding(skill, "unused-arg", rel, f"option '{dest}' is parsed but never read"))
    return out, True


# --------------------------------------------------------------------------- contract runs

def run(cmd: list[str], cwd: Path, stdin_path: Path | None, timeout: int) -> tuple[int | str, str, str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        with (open(stdin_path, "rb") if stdin_path else open(os.devnull, "rb")) as fin:
            p = subprocess.run(cmd, cwd=cwd, stdin=fin, capture_output=True, timeout=timeout, env=env)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return "timeout", "", ""


def normalise(text: str) -> str:
    return VOLATILE_RE.sub("<v>", text).strip()


def contract_findings(skill: str, skill_dir: Path, commands: set[str]) -> tuple[list[dict], int]:
    path = skill_dir / "assets" / "contract.json"
    try:
        contract = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [finding(skill, "bad-contract", "assets/contract.json", f"unreadable: {exc}")], 0
    runs = contract.get("runs") if isinstance(contract, dict) else None
    if not isinstance(runs, list) or not runs:
        return [finding(skill, "bad-contract", "assets/contract.json", "needs a non-empty 'runs' list")], 0
    library = set(contract.get("library", []))
    out: list[dict] = []
    outputs: dict[str, list[tuple[tuple, str]]] = {}  # tool -> [(input files, normalised stdout)]
    with tempfile.TemporaryDirectory(prefix="contract-") as tmp:
        work = Path(tmp) / skill_dir.name
        shutil.copytree(skill_dir, work, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for i, r in enumerate(runs, 1):
            where = f"run {i}"
            if not isinstance(r, dict) or not isinstance(r.get("tool"), str) or not isinstance(r.get("exit"), int) \
                    or not isinstance(r.get("args", []), list):
                out.append(finding(skill, "bad-contract", where, "each run needs 'tool' (text), 'exit' (int) and optional 'args' (list)"))
                continue
            tool, args = r["tool"], [str(a) for a in r.get("args", [])]
            where = f"{tool} {' '.join(args)}".strip()
            if not (work / tool).is_file():
                out.append(finding(skill, "bad-contract", where, f"tool not found: {tool}"))
                continue
            stdin_path = work / r["stdin"] if r.get("stdin") else None
            if stdin_path is not None and not stdin_path.is_file():
                out.append(finding(skill, "bad-contract", where, f"stdin file not found: {r['stdin']}"))
                continue
            code, stdout, stderr = run([sys.executable, tool, *args], work, stdin_path, int(r.get("timeout", 60)))
            if code == "timeout":
                out.append(finding(skill, "exit", where, f"timed out after {r.get('timeout', 60)}s"))
                continue
            if TRACEBACK in stderr or TRACEBACK in stdout:
                last = [ln for ln in stderr.strip().splitlines() if ln.strip()][-1:] or ["?"]
                out.append(finding(skill, "traceback", where, f"crashed: {last[0][:160]}"))
            if code != r["exit"]:
                out.append(finding(skill, "exit", where, f"exit {code}, contract says {r['exit']}"))
            if r["exit"] in (0, 1) and not stdout.strip():
                out.append(finding(skill, "empty", where, "printed nothing"))
            if r.get("json") and stdout.strip():
                try:
                    json.loads(stdout)
                except json.JSONDecodeError as exc:
                    out.append(finding(skill, "not-json", where, f"stdout is not JSON: {exc}"))
            if code in (0, 1):
                # Key on the input files (and stdin), not every argument: the same file with
                # different flags may rightly print the same thing.
                inputs = tuple(sorted(a for a in args if (work / a).is_file())) + ((r["stdin"],) if r.get("stdin") else ())
                if inputs:
                    outputs.setdefault(tool, []).append((inputs, normalise(stdout)))
    for tool, seen in outputs.items():
        by_text: dict[str, list[tuple]] = {}
        for args, text in seen:
            by_text.setdefault(text, []).append(args)
        for text, arg_sets in by_text.items():
            distinct = {a for a in arg_sets}
            if len(distinct) > 1 and text:
                out.append(finding(skill, "ignores-input", tool,
                                   f"{len(distinct)} different input files gave identical output: "
                                   + " vs ".join(" ".join(a) for a in sorted(distinct))))
    covered = {r.get("tool") for r in runs if isinstance(r, dict)}
    for cmd in sorted(commands - covered - library):
        out.append(finding(skill, "uncovered", cmd, "a command with no contract run (add one, or list it under 'library')"))
    return out, len(runs)


# --------------------------------------------------------------------------- per skill

def check_skill(entry: tuple[str, Path, str], require_contract: bool) -> dict:
    domain, skill_dir, rel = entry
    skill = f"{domain}/{rel}"
    scripts_dir = skill_dir / "scripts"
    scripts = sorted(scripts_dir.glob("*.py")) if scripts_dir.is_dir() else []
    findings: list[dict] = []
    commands: set[str] = set()
    modules: list[Path] = []
    for s in scripts:
        f, is_cmd = static_findings(skill, s)
        findings += f
        if is_cmd:
            commands.add(f"scripts/{s.name}")
            code, _, _ = run([sys.executable, str(s), "--help"], skill_dir, None, 30)
            if code != 0:
                findings.append(finding(skill, "no-help", f"scripts/{s.name}", f"--help exited {code}"))
        else:
            modules.append(s)
    if modules:
        # A helper is in use when a command (or another helper a command uses) names it
        sources = {s.stem: s.read_text(encoding="utf-8", errors="replace") for s in scripts}
        used = {Path(c).stem for c in commands}
        changed = True
        while changed:
            changed = False
            for m in modules:
                if m.stem not in used and any(re.search(rf"\b{re.escape(m.stem)}\b", sources[u])
                                              for u in used if u in sources):
                    used.add(m.stem)
                    changed = True
        for m in modules:
            if m.stem not in used:
                findings.append(finding(skill, "orphan-module", f"scripts/{m.name}",
                                        "not a command and not imported by one: running it does nothing"))
    has_contract = (skill_dir / "assets" / "contract.json").is_file()
    runs = 0
    if has_contract:
        f, runs = contract_findings(skill, skill_dir, commands)
        findings += f
    elif commands and require_contract:
        findings.append(finding(skill, "no-contract", "assets/contract.json",
                                f"{len(commands)} command(s) and no contract"))
    status = "FAIL" if findings else "PASS" if has_contract or not commands else "NO-CONTRACT"
    return {"skill": skill, "status": status, "scripts": len(scripts), "commands": len(commands),
            "contract_runs": runs, "findings": findings}


def select(args) -> list[tuple[str, Path, str]]:
    every = discover_skill_dirs()
    if args.all:
        return every
    if args.domain:
        picked = [e for e in every if e[0] == args.domain]
        if not picked:
            raise SystemExit(f"error: unknown or empty domain: {args.domain}")
        return picked
    picked = [e for e in every if f"{e[0]}/{e[2]}" == args.skill.strip("/") or e[2] == args.skill.strip("/")]
    if not picked:
        raise SystemExit(f"error: unknown skill: {args.skill}")
    return picked


def main() -> int:
    ap = argparse.ArgumentParser(description="Check skills against the output standard (static checks + assets/contract.json runs).")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--skill", help="one skill, e.g. marketing/cold-email")
    group.add_argument("--domain", help="every skill in one domain")
    group.add_argument("--all", action="store_true", help="every skill in the repo")
    ap.add_argument("--require-contract", action="store_true", help="fail skills that have commands but no contract.json")
    ap.add_argument("--summary", action="store_true", help="text mode: one line per skill, no finding details")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 4, help="skills checked in parallel")
    args = ap.parse_args()
    try:
        entries = select(args)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 2
    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        results = list(pool.map(lambda e: check_skill(e, args.require_contract), entries))
    counts = {k: sum(r["status"] == k for r in results) for k in ("PASS", "FAIL", "NO-CONTRACT")}
    rules: dict[str, int] = {}
    for r in results:
        for f in r["findings"]:
            rules[f["rule"]] = rules.get(f["rule"], 0) + 1
    if args.format == "json":
        print(json.dumps({"summary": {"skills": len(results), **counts, "by_rule": rules}, "skills": results}, indent=2))
    else:
        for r in results:
            if r["status"] == "PASS" and args.summary:
                continue
            line = f"{r['status']:<11} {r['skill']}  ({r['commands']} commands, {r['contract_runs']} contract runs)"
            print(line)
            if not args.summary:
                for f in r["findings"]:
                    print(f"    {f['rule']:<13} {f['where']}: {f['message']}")
        print(f"\n{len(results)} skills: {counts['PASS']} pass, {counts['FAIL']} fail, {counts['NO-CONTRACT']} without a contract")
        if rules:
            print("Findings by rule: " + ", ".join(f"{k} {v}" for k, v in sorted(rules.items(), key=lambda kv: -kv[1])))
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
