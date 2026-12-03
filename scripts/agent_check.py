#!/usr/bin/env python3
"""
agent_check.py - check every shipped agent (<domain>/agents/*.md) against agents/CLAUDE.md.

An agent ships inside its domain's plugin, so it can only rely on skills from that plugin. For each
agent file the checker verifies:

  frontmatter   name matches the file name and starts with cs-; description says when to use it
                ("Use when" / "use proactively"); tools is a comma-separated string; model is
                absent, inherit, sonnet or haiku (never opus); skills is a YAML list
  skills        every preloaded skill exists in the same domain (bare skill name, as in its SKILL.md)
  sections      Inputs, Workflow, Verify, Output and Out of scope headings are present
  size          the body stays under the word budget (default 1,100 words, about 1.5k tokens)
  paths         no ../ paths; every ${CLAUDE_PLUGIN_ROOT}/... path exists in the domain folder
  commands      every `python3 ${CLAUDE_PLUGIN_ROOT}/<skill>/scripts/<tool>.py ...` command names a
                script whose --help exits 0, and every --flag it uses appears in that --help
  descriptions  the agents' descriptions together stay under 15,000 characters (Claude Code warns
                when all subagent descriptions pass ~15k tokens; this keeps us far below)

Usage:
    python3 scripts/agent_check.py               # all agents, text report
    python3 scripts/agent_check.py --format json
    python3 scripts/agent_check.py marketing/agents/cs-growth-marketer.md

Exit codes: 0 all agents pass, 1 findings, 2 bad usage (missing file).
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_manifest import DOMAINS, REPO_ROOT, discover_skill_dirs, parse_frontmatter  # noqa: E402

REQUIRED_SECTIONS = ["Inputs", "Workflow", "Verify", "Output", "Out of scope"]
ALLOWED_MODELS = {None, "inherit", "sonnet", "haiku"}
TRIGGER_RE = re.compile(r"\buse (?:it )?(?:when|proactively|after|before|for)\b", re.I)
ROOT_PATH_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)")
CMD_RE = re.compile(r"python3\s+\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+?\.py)([^\n`|;&]*)")
FLAG_RE = re.compile(r"(?<![\w-])(--[a-z][\w-]*)")
TOTAL_DESC_BUDGET = 15000


def split_frontmatter(text: str) -> tuple[str, str]:
    if not text.startswith("---"):
        return "", text
    end = text.find("\n---", 3)
    if end == -1:
        return "", text
    return text[3:end], text[end + 4:]


def raw_field(fm_text: str, key: str) -> str | None:
    m = re.search(rf"^{key}:[ \t]*(.*)$", fm_text, re.M)
    return m.group(1).strip() if m else None


def yaml_list(fm_text: str, key: str) -> list[str] | None:
    """Values of a block list (`key:` then `  - item` lines); None when the key is missing."""
    m = re.search(rf"^{key}:[ \t]*\n((?:[ \t]+-[ \t]*.+\n?)+)", fm_text, re.M)
    if m:
        return [ln.split("-", 1)[1].strip().strip("'\"") for ln in m.group(1).splitlines() if ln.strip()]
    return None if raw_field(fm_text, key) is None else []


@lru_cache(maxsize=None)
def help_text(script: Path, sub: str | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run([sys.executable, str(script), *([sub] if sub else []), "--help"], capture_output=True, text=True,
                           timeout=30, cwd=script.parent.parent)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return -1, ""


def skills_by_domain() -> dict[str, dict[str, Path]]:
    out: dict[str, dict[str, Path]] = {}
    for domain, path, _ in discover_skill_dirs():
        fm = parse_frontmatter((path / "SKILL.md").read_text(encoding="utf-8"))
        out.setdefault(domain, {})[str(fm.get("name") or path.name)] = path
    return out


def check_agent(path: Path, skills: dict[str, dict[str, Path]]) -> tuple[list[str], str]:
    domain = path.parent.parent.name
    domain_dir = path.parent.parent
    text = path.read_text(encoding="utf-8")
    fm_text, body = split_frontmatter(text)
    problems: list[str] = []
    if not fm_text:
        return ["no YAML frontmatter"], ""
    name = raw_field(fm_text, "name")
    if name != path.stem:
        problems.append(f"name '{name}' does not match file name '{path.stem}'")
    if not (name or "").startswith("cs-"):
        problems.append("name must start with cs-")
    desc = (raw_field(fm_text, "description") or "").strip("'\"")
    if not desc:
        problems.append("missing description")
    elif not TRIGGER_RE.search(desc):
        problems.append("description must say when to use the agent ('Use when ...' or 'use proactively ...')")
    tools = raw_field(fm_text, "tools")
    if not tools:
        problems.append("missing tools (comma-separated string, e.g. 'Read, Grep, Glob, Bash, Write, Edit')")
    elif tools.startswith("["):
        problems.append("tools must be a comma-separated string, not a [list]")
    elif "Task" in [t.strip() for t in tools.split(",")] or "Agent" in [t.strip() for t in tools.split(",")]:
        problems.append("subagents cannot spawn subagents: remove Task/Agent from tools")
    model = raw_field(fm_text, "model")
    if model not in ALLOWED_MODELS:
        problems.append(f"model '{model}' not allowed (omit it, or use inherit, sonnet or haiku)")
    listed = yaml_list(fm_text, "skills")
    if listed is None:
        problems.append("missing skills: list")
    elif not listed:
        problems.append("skills must be a YAML list of bare skill names (one '  - name' per line)")
    else:
        for s in listed:
            if "/" in s or s not in skills.get(domain, {}):
                problems.append(f"skill '{s}' is not a skill name in {domain}/ (the plugin this agent ships in)")
    for heading in REQUIRED_SECTIONS:
        if not re.search(rf"^##\s+{re.escape(heading)}\b", body, re.M | re.I):
            problems.append(f"missing section '## {heading}'")
    words = len(re.findall(r"\S+", body))
    if words > ARGS.max_words:
        problems.append(f"body is {words} words (budget {ARGS.max_words})")
    if "../" in body:
        problems.append("uses ../ paths: refer to files as ${CLAUDE_PLUGIN_ROOT}/<skill>/...")
    for rel in sorted(set(ROOT_PATH_RE.findall(body))):
        rel = rel.rstrip(".")
        if "<" in rel or "*" in rel:
            continue
        if not (domain_dir / rel).exists():
            problems.append(f"path does not exist: ${{CLAUDE_PLUGIN_ROOT}}/{rel}")
    for rel, rest in CMD_RE.findall(body):
        script = domain_dir / rel
        if not script.is_file():
            continue  # already reported as a missing path
        code, helptext = help_text(script)
        if code != 0:
            problems.append(f"{rel}: --help exited {code}")
            continue
        sub = re.match(r"\s+([a-z][\w-]*)(?=\s|$)", rest)
        if sub and re.search(rf"(?<![\w-]){re.escape(sub.group(1))}(?![\w-])", helptext):
            # A subcommand (e.g. `audit_run.py init --target ...`): its flags live in `<script> <sub> --help`
            sub_code, sub_help = help_text(script, sub.group(1))
            if sub_code != 0:
                problems.append(f"{rel} {sub.group(1)}: --help exited {sub_code}")
                continue
            helptext += sub_help
        for flag in sorted(set(FLAG_RE.findall(rest))):
            if flag not in ("--help",) and not re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", helptext):
                problems.append(f"{rel}: flag {flag} is not in its --help")
        try:
            shlex.split(rest.replace("${", "{"))
        except ValueError as exc:
            problems.append(f"{rel}: command does not parse as shell words ({exc})")
    return problems, desc


def main() -> int:
    global ARGS
    ap = argparse.ArgumentParser(description="Check shipped agents (<domain>/agents/*.md) against agents/CLAUDE.md.")
    ap.add_argument("files", nargs="*", help="agent files to check (default: every <domain>/agents/*.md)")
    ap.add_argument("--max-words", type=int, default=1100, help="body word budget (default 1100)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format")
    ARGS = ap.parse_args()
    if ARGS.files:
        paths = [Path(f).resolve() for f in ARGS.files]
        missing = [str(p) for p in paths if not p.is_file()]
        if missing:
            print(f"error: not found: {', '.join(missing)}", file=sys.stderr)
            return 2
    else:
        paths = sorted(p for d in DOMAINS for p in (REPO_ROOT / d / "agents").glob("*.md"))
        if not paths:
            print("no agents found under <domain>/agents/", file=sys.stderr)
            return 1
    skills = skills_by_domain()
    results, total_desc, names = [], 0, {}
    for p in paths:
        problems, desc = check_agent(p, skills)
        total_desc += len(desc)
        if p.stem in names:
            problems.append(f"duplicate agent name (also {names[p.stem]})")
        names[p.stem] = str(p.relative_to(REPO_ROOT))
        results.append({"agent": str(p.relative_to(REPO_ROOT)), "problems": problems})
    extra = []
    if total_desc > TOTAL_DESC_BUDGET:
        extra.append(f"descriptions total {total_desc} characters (budget {TOTAL_DESC_BUDGET})")
    failed = sum(bool(r["problems"]) for r in results) + bool(extra)
    if ARGS.format == "json":
        print(json.dumps({"agents": results, "repo_problems": extra, "failed": failed}, indent=2))
    else:
        for r in results:
            print(f"{'FAIL' if r['problems'] else 'PASS'}  {r['agent']}")
            for msg in r["problems"]:
                print(f"      {msg}")
        for msg in extra:
            print(f"FAIL  {msg}")
        print(f"\n{len(results)} agents, {failed} failing")
    return 1 if failed else 0


ARGS: argparse.Namespace

if __name__ == "__main__":
    sys.exit(main())
