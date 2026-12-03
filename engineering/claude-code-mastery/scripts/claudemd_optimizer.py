#!/usr/bin/env python3
"""
CLAUDE.md Optimizer - Analyze and optimize CLAUDE.md files

Produces actionable recommendations covering structure, token efficiency,
redundancy detection, and completeness. Helps keep CLAUDE.md files lean
and effective.

Usage:
    python claudemd_optimizer.py path/to/CLAUDE.md
    python claudemd_optimizer.py CLAUDE.md --token-limit 4000
    python claudemd_optimizer.py CLAUDE.md --format json

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input (missing,
empty, not UTF-8 text). Token counts are a heuristic (3.5 characters per token),
not a tokenizer measurement.
"""

import argparse
import json
import re
import sys
import textwrap
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# Approximate characters per token for Claude models
CHARS_PER_TOKEN = 3.5

# Recommended sections for a CLAUDE.md file
RECOMMENDED_SECTIONS = {
    "project purpose": {
        "aliases": ["project purpose", "project overview", "about", "overview", "what is this"],
        "importance": "critical",
        "description": "One paragraph explaining what the project is and who it serves",
    },
    "architecture overview": {
        "aliases": ["architecture", "structure", "directory structure", "repository structure", "project structure"],
        "importance": "critical",
        "description": "Directory layout, key patterns, data flow",
    },
    "development environment": {
        "aliases": ["development environment", "development", "setup", "getting started", "quick start", "dev setup", "build", "environment"],
        "importance": "critical",
        "description": "Build commands, test commands, environment setup",
    },
    "key principles": {
        "aliases": ["key principles", "principles", "guidelines", "rules", "conventions", "standards"],
        "importance": "high",
        "description": "3-7 non-obvious rules Claude must follow",
    },
    "anti-patterns": {
        "aliases": ["anti-patterns", "anti patterns", "don't", "avoid", "pitfalls", "common mistakes"],
        "importance": "high",
        "description": "Things that look reasonable but are wrong in this project",
    },
    "git workflow": {
        "aliases": ["git workflow", "git", "branching", "branch strategy", "commits", "version control"],
        "importance": "medium",
        "description": "Branch strategy, commit conventions, PR process",
    },
    "testing": {
        "aliases": ["testing", "tests", "test", "test commands", "how to test"],
        "importance": "medium",
        "description": "How to run tests, testing conventions, coverage targets",
    },
}

# Internal heuristics (not external benchmarks). Each entry: pattern, why, concrete fix.
GENERIC_PATTERNS = [
    (r"write clean[,\s]+readable code", "generic: the model already does this",
     "delete the line, or state the concrete rule, e.g. 'functions stay under 40 lines'"),
    (r"follow best practices", "too vague to act on",
     "name the practice and its check, e.g. 'run `make lint` before every commit'"),
    (r"use meaningful variable names", "generic: default behaviour",
     "delete it, or state the naming rule the code does not show, e.g. 'DB columns are snake_case'"),
    (r"add comments where necessary", "generic",
     "state when a comment is required, e.g. 'comment every regex and every retry constant'"),
    (r"handle errors? (properly|gracefully|appropriately)", "too vague",
     "state the pattern, e.g. 'return Result[T, AppError]; never raise across module boundaries'"),
    (r"write unit tests", "no framework, location or target named",
     "e.g. 'tests live in tests/, run with `pytest -q`, new code needs a test'"),
    (r"keep (it|things|code) (simple|dry|clean)", "generic",
     "replace with a measurable constraint, e.g. 'no new dependency without approval'"),
    (r"follow the (existing|current) (patterns?|conventions?|style)", "names no pattern",
     "point at one file, e.g. 'new endpoints mirror src/api/users.py'"),
    (r"make sure to (test|validate|verify)", "says neither what nor how",
     "give the command, e.g. 'verify with `npm test -- --run`'"),
    (r"ensure (code )?quality", "too vague",
     "name the check, e.g. 'CI must pass `ruff check` and `mypy`'"),
]

# pattern, why, replacement used to rewrite the line
VERBOSITY_PATTERNS = [
    (r"it is important to note that\s*", "filler phrase", ""),
    (r"please (make sure|ensure|remember) (to|that)\s*", "politeness filler", ""),
    (r"you should (always|never)", "indirect", r"\1"),
    (r"in order to", "wordy", "to"),
    (r"at this point in time", "wordy", "now"),
    (r"due to the fact that", "wordy", "because"),
    (r"it goes without saying( that)?\s*", "filler phrase", ""),
    (r"as a matter of fact,?\s*", "filler phrase", ""),
]

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def estimate_tokens(text: str) -> int:
    """Estimate token count from text length (heuristic: 3.5 chars per token)."""
    return int(len(text) / CHARS_PER_TOKEN)


def extract_sections(text: str) -> List[Dict]:
    """Extract markdown sections with their content (headings inside code fences ignored)."""
    sections = []
    current_section = None
    current_content: List[str] = []
    current_level = 0
    in_fence = False

    def flush():
        content_text = "\n".join(current_content).strip()
        sections.append({
            "title": current_section,
            "level": current_level,
            "content": content_text,
            "line_count": len([l for l in current_content if l.strip()]),
            "token_estimate": estimate_tokens(content_text),
        })

    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else re.match(r"^(#{1,6})\s+(.+)$", line)
        if m:
            if current_section is not None:
                flush()
            current_level = len(m.group(1))
            current_section = m.group(2).strip()
            current_content = []
        else:
            current_content.append(line)
    if current_section is not None:
        flush()
    return sections


def check_section_completeness(sections: List[Dict]) -> List[Dict]:
    """Which recommended sections are present (whole-word alias match in a heading)."""
    results = []
    titles = [s["title"].lower() for s in sections]
    for name, info in RECOMMENDED_SECTIONS.items():
        matched = None
        for alias in info["aliases"]:
            pat = r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])"
            for t in titles:
                if re.search(pat, t):
                    matched = t
                    break
            if matched:
                break
        results.append({
            "section": name,
            "importance": info["importance"],
            "found": matched is not None,
            "matched_as": matched,
            "description": info["description"],
        })
    return results


def _line_in_code(lines: List[str]) -> List[bool]:
    flags, inside = [], False
    for l in lines:
        if l.strip().startswith("```"):
            flags.append(True)
            inside = not inside
        else:
            flags.append(inside)
    return flags


def _finding(rule, severity, line, quote, fix, why=""):
    return {"rule": rule, "severity": severity, "line": line,
            "quote": quote, "why": why, "fix": fix}


def detect_line_findings(text: str) -> List[Dict]:
    """Generic phrasing, verbose phrasing and duplicate sentences, quoted with line numbers."""
    findings = []
    lines = text.split("\n")
    in_code = _line_in_code(lines)

    for i, line in enumerate(lines, 1):
        if in_code[i - 1] or not line.strip():
            continue
        for pattern, why, fix in GENERIC_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                findings.append(_finding("generic-instruction", "medium", i,
                                         line.strip()[:140], fix, why))
        rewritten, whys = line.strip(), []
        for pattern, why, repl in VERBOSITY_PATTERNS:
            if re.search(pattern, rewritten, re.IGNORECASE):
                rewritten = re.sub(pattern, repl, rewritten, flags=re.IGNORECASE)
                whys.append(why)
        if whys:
            rewritten = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), rewritten)
            findings.append(_finding("verbose-phrasing", "low", i, line.strip()[:140],
                                     f"rewrite as: {rewritten[:140]}", ", ".join(whys)))

    seen: Dict[str, int] = {}
    for i, line in enumerate(lines, 1):
        if in_code[i - 1]:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            s = sentence.strip().lstrip("-*0123456789. ").strip()
            if len(s) <= 20:
                continue
            key = s.lower()
            if key in seen and seen[key] != i:
                findings.append(_finding("duplicate-sentence", "medium", i, s[:140],
                                         f"delete this copy; the same sentence is on line {seen[key]}"))
            else:
                seen.setdefault(key, i)
    return findings


def suggest_moves(sections: List[Dict], total_tokens: int, token_limit: int) -> str:
    overage = total_tokens - token_limit
    movable = sorted([s for s in sections if s["level"] == 2 and s["token_estimate"] > 200],
                     key=lambda s: s["token_estimate"], reverse=True)
    picks, moved = [], 0
    for s in movable:
        if moved >= overage:
            break
        picks.append(f"\"{s['title']}\" (~{s['token_estimate']} tokens)")
        moved += s["token_estimate"]
    if picks:
        return "move to a child CLAUDE.md or a linked doc: " + "; ".join(picks)
    return "no single H2 section over 200 tokens to move; cut lines the code already shows"


def analyze_claudemd(file_path: str, token_limit: int = 6000) -> Dict:
    """Analyze a CLAUDE.md file. Returns success False with an error for unusable input."""
    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"File not found: {file_path}"}
    if not path.is_file():
        return {"success": False, "error": f"Not a file: {file_path}"}
    if token_limit <= 0:
        return {"success": False, "error": "--token-limit must be a positive number"}
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        return {"success": False, "error": f"Cannot read {file_path} as UTF-8 text: {type(exc).__name__}"}
    if not text.strip():
        return {"success": False, "error": f"File is empty: {file_path}"}
    if "\x00" in text:
        return {"success": False, "error": f"Not a text file (NUL bytes): {file_path}"}

    lines = text.split("\n")
    total_tokens = estimate_tokens(text)
    sections = extract_sections(text)
    completeness = check_section_completeness(sections)
    findings: List[Dict] = []

    for c in completeness:
        if not c["found"] and c["importance"] in ("critical", "high"):
            title = c["section"].title()
            findings.append(_finding(
                "missing-section", "high" if c["importance"] == "critical" else "medium", None,
                f"no heading matching: {', '.join(RECOMMENDED_SECTIONS[c['section']]['aliases'][:3])}",
                f"add a '## {title}' section: {c['description']}",
                "internal heuristic: recommended CLAUDE.md section"))

    if total_tokens > token_limit:
        findings.append(_finding(
            "token-budget", "high", None,
            f"~{total_tokens} tokens against a limit of {token_limit} (heuristic 3.5 chars/token)",
            suggest_moves(sections, total_tokens, token_limit)))

    findings.extend(detect_line_findings(text))

    if len(lines) > 300:
        findings.append(_finding("long-file", "medium", None, f"{len(lines)} lines",
                                 "split by directory into child CLAUDE.md files (internal heuristic: 300 lines)"))
    h2 = [s for s in sections if s["level"] == 2]
    if len(h2) > 10:
        findings.append(_finding("many-sections", "low", None, f"{len(h2)} top-level sections",
                                 "merge related sections down to 10 or fewer (internal heuristic)"))
    if text.lstrip().startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3 and not parts[1].strip():
            findings.append(_finding("empty-frontmatter", "low", 1, "---",
                                     "delete the empty frontmatter delimiters"))

    in_code = _line_in_code(lines)
    bullets = sum(1 for l, c in zip(lines, in_code) if not c and l.strip().startswith(("- ", "* ", "1.")))
    para = [(i, l) for i, (l, c) in enumerate(zip(lines, in_code), 1)
            if not c and len(l.strip()) > 80 and not l.strip().startswith(("#", "-", "*", "|", "`", ">"))]
    if len(para) > bullets and len(para) > 10:
        i, l = para[0]
        findings.append(_finding("paragraph-heavy", "low", i, l.strip()[:140],
                                 f"{len(para)} long prose lines vs {bullets} bullets; split into one-rule bullets (internal heuristic)"))

    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["line"] or 0))
    next_actions = []
    for f in findings:
        action = f["fix"] if f["line"] is None else f"line {f['line']}: {f['fix']}"
        if action not in next_actions:
            next_actions.append(action)
        if len(next_actions) == 3:
            break

    return {
        "success": True,
        "file": str(path.resolve()),
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "metrics": {
            "line_count": len(lines),
            "non_empty_lines": len([l for l in lines if l.strip()]),
            "character_count": len(text),
            "word_count": len(text.split()),
            "token_estimate": total_tokens,
            "token_estimate_basis": "heuristic, 3.5 characters per token",
            "token_limit": token_limit,
            "within_budget": total_tokens <= token_limit,
            "section_count": len(sections),
        },
        "sections": [{"title": s["title"], "level": s["level"], "tokens": s["token_estimate"],
                      "lines": s["line_count"]} for s in sections],
        "completeness": completeness,
        "findings": findings,
        "next_actions": next_actions,
    }


def print_human_readable(result: Dict) -> None:
    m = result["metrics"]
    print(f"CLAUDE.md report: {result['file']}")
    print(f"Read: {m['line_count']} lines ({m['non_empty_lines']} non-empty), {m['word_count']} words, "
          f"{m['section_count']} headings")
    status = "within" if m["within_budget"] else "OVER"
    print(f"Tokens: ~{m['token_estimate']} ({m['token_estimate_basis']}), {status} the {m['token_limit']} limit")
    print()
    print("Sections:")
    for s in result["sections"]:
        print(f"  {'  ' * (s['level'] - 1)}{'#' * s['level']} {s['title']} (~{s['tokens']} tokens)")
    print()
    missing = [c["section"] for c in result["completeness"] if not c["found"]]
    print("Recommended sections missing: " + (", ".join(missing) if missing else "none"))
    print()
    if result["findings"]:
        print("Findings:")
        for f in result["findings"]:
            where = f"line {f['line']}" if f["line"] else "file"
            print(f"  [{f['severity'].upper()}] {f['rule']} ({where}): {f['quote']}")
            if f["why"]:
                print(f"      why: {f['why']}")
            print(f"      fix: {f['fix']}")
        print()
        print("Next actions:")
        for n, a in enumerate(result["next_actions"], 1):
            print(f"  {n}. {a}")
        print()
    print(result["verdict"])


def main():
    parser = argparse.ArgumentParser(
        description="Analyze a CLAUDE.md file: token cost, missing sections, generic or duplicated lines",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
Exit codes: 0 no findings, 1 findings, 2 unusable input.

Examples:
    python claudemd_optimizer.py CLAUDE.md
    python claudemd_optimizer.py path/to/CLAUDE.md --token-limit 4000
    python claudemd_optimizer.py CLAUDE.md --format json
        """),
    )
    parser.add_argument("file_path", help="Path to the CLAUDE.md file to analyze")
    parser.add_argument("--token-limit", type=int, default=6000,
                        help="Token ceiling for the file (default: 6000, an internal heuristic)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    as_json = args.json or args.format == "json"

    result = analyze_claudemd(args.file_path, args.token_limit)
    if not result["success"]:
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print(f"ERROR: {result['error']}", file=sys.stderr)
        sys.exit(2)

    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print_human_readable(result)
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
