#!/usr/bin/env python3
"""Context Analyzer - estimate token use of files or a prompt and flag context waste.

Token counts are an estimate (about 4 characters per token). Findings quote the file,
state the rule and threshold, and name the command that fixes them.

Usage:
    python3 context_analyzer.py path/to/file_or_dir [--budget 128000] [--format json]
    python3 context_analyzer.py --prompt "Fix the auth middleware bug"

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, binary, bad --budget).
"""

import argparse
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path


# Approximate token estimation: ~4 chars per token for English/code (GPT-family heuristic)
CHARS_PER_TOKEN = 4

# Heuristic thresholds (internal rules of thumb, not published benchmarks).
HIGH_WATER_MARK = 0.80      # compact before the window is this full
LOW_SIGNAL_SHARE = 0.35     # share of code lines that are blank/comment/import/brace
LARGE_FILE_TOKENS = 8000    # load only the relevant functions beyond this
REDUNDANT_BLOCKS = 3        # repeated 3-line blocks tolerated per run

PROSE_SUFFIXES = {".md", ".markdown", ".txt", ".rst", ".adoc"}

# Patterns indicating low-signal content
LOW_SIGNAL_PATTERNS = [
    (r"^\s*#.*$", "comment_lines"),
    (r"^\s*$", "blank_lines"),
    (r"^\s*(import|from)\s+", "import_lines"),
    (r"^\s*\}\s*$", "closing_braces"),
    (r"^\s*pass\s*$", "pass_statements"),
    (r"^\s*\.{3}\s*$", "ellipsis"),
]

# Patterns indicating high-signal content
HIGH_SIGNAL_PATTERNS = [
    (r"^\s*(def|async def)\s+\w+", "function_definitions"),
    (r"^\s*class\s+\w+", "class_definitions"),
    (r"^\s*(return|yield)\s+", "return_statements"),
    (r"(raise|except|try|finally)\s+", "error_handling"),
    (r"^\s*@\w+", "decorators"),
]

VERBOSE_PATTERNS = [
    (r"#{3,}\s*-+\s*$", "decorative_dividers"),
    (r"^\s*#\s*={3,}", "decorative_headers"),
    (r"^\s*\"\"\"[\s\S]{200,}\"\"\"", "long_docstrings"),
    (r"(TODO|FIXME|HACK|XXX|NOQA)", "todo_markers"),
]


def estimate_tokens(text):
    """Estimate token count from text using character-based heuristic."""
    return max(1, len(text) // CHARS_PER_TOKEN)


def collect_files(path, max_files=100):
    """Collect files from a path (file or directory)."""
    p = Path(path)
    if p.is_file():
        return [p]

    if p.is_dir():
        files = []
        skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv", ".tox"}
        for root, dirs, filenames in os.walk(p):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fname in filenames:
                fp = Path(root) / fname
                if fp.suffix.lower() in {
                    ".py", ".js", ".ts", ".tsx", ".jsx", ".md", ".yaml", ".yml",
                    ".json", ".toml", ".cfg", ".ini", ".sh", ".go", ".rs", ".java",
                    ".rb", ".c", ".cpp", ".h", ".hpp", ".cs", ".swift", ".kt",
                }:
                    files.append(fp)
                    if len(files) >= max_files:
                        return files
        return files

    return []


def analyze_file(file_path):
    """Analyze one file. Returns a result dict, or {"path", "skipped": reason} when unusable."""
    try:
        with open(file_path, "rb") as f:
            raw = f.read()
    except OSError as e:
        return {"path": str(file_path), "skipped": f"unreadable: {e.strerror or e}"}
    if b"\0" in raw[:4096]:
        return {"path": str(file_path), "skipped": "binary file"}
    content = raw.decode("utf-8", errors="replace")
    if not content.strip():
        return {"path": str(file_path), "skipped": "empty file"}

    ext = Path(file_path).suffix.lower()
    prose = ext in PROSE_SUFFIXES
    lines = content.splitlines()
    total_lines = len(lines)

    low_counts = Counter()
    low_lines = 0
    for line in lines:
        for pattern, name in LOW_SIGNAL_PATTERNS:
            if prose or name == "blank_lines":
                continue  # '#' is a heading in Markdown; blank lines cost ~1 token and are formatting
            if re.match(pattern, line):
                low_counts[name] += 1
                low_lines += 1
                break

    redundant_blocks = 0
    if total_lines > 6:
        seen = set()
        for i in range(total_lines - 2):
            block = tuple(lines[i:i + 3])
            if block in seen and any(l.strip() for l in block):
                redundant_blocks += 1
            seen.add(block)

    return {
        "path": str(file_path),
        "extension": ext,
        "kind": "prose" if prose else "code/config",
        "size_bytes": len(raw),
        "total_lines": total_lines,
        "estimated_tokens": estimate_tokens(content),
        "low_signal_lines": 0 if prose else low_lines,
        "low_signal_share": 0.0 if prose else round(low_lines / total_lines, 3),
        "low_signal_breakdown": {} if prose else dict(low_counts),
        "redundant_blocks": redundant_blocks,
    }


def build_findings(results, total_tokens, budget):
    """Findings: each quotes numbers from the input, names the rule, and gives a fix."""
    findings = []
    ranked = sorted(results, key=lambda r: r["estimated_tokens"], reverse=True)

    if total_tokens > budget:
        over = total_tokens - budget
        top = ranked[0]
        findings.append({
            "rule": "over_budget",
            "severity": "critical",
            "quote": f"{total_tokens:,} estimated tokens against a budget of {budget:,} (over by {over:,})",
            "threshold": f"total tokens <= budget ({budget:,})",
            "fix": (f"Drop or prune the biggest file first: python3 scripts/context_pruner.py "
                    f"{top['path']} --level aggressive; load only the functions you need from the rest."),
        })
    elif total_tokens > budget * HIGH_WATER_MARK:
        findings.append({
            "rule": "above_high_water_mark",
            "severity": "high",
            "quote": f"{total_tokens:,} of {budget:,} tokens ({total_tokens * 100 // budget}%)",
            "threshold": f"heuristic: compact before {int(HIGH_WATER_MARK * 100)}% of the window",
            "fix": "Compact now: evict superseded tool output, summarize old history, keep anchors.",
        })

    for r in ranked:
        if r["kind"] == "code/config" and r["low_signal_share"] > LOW_SIGNAL_SHARE and r["total_lines"] >= 10:
            parts = ", ".join(f"{n.replace('_', ' ')} {c}" for n, c in sorted(r["low_signal_breakdown"].items(), key=lambda x: -x[1])[:3])
            findings.append({
                "rule": "low_signal_share",
                "severity": "medium",
                "quote": f"{r['path']}: {r['low_signal_lines']}/{r['total_lines']} lines low-signal ({parts})",
                "threshold": f"heuristic: > {int(LOW_SIGNAL_SHARE * 100)}% comment/import/brace/pass lines",
                "fix": f"python3 scripts/context_pruner.py {r['path']} --level moderate",
            })
        if r["redundant_blocks"] > REDUNDANT_BLOCKS:
            findings.append({
                "rule": "redundant_blocks",
                "severity": "medium",
                "quote": f"{r['path']}: {r['redundant_blocks']} repeated 3-line blocks",
                "threshold": f"heuristic: > {REDUNDANT_BLOCKS} repeated blocks",
                "fix": f"python3 scripts/context_pruner.py {r['path']} (removes duplicate blocks, leaves a marker)",
            })
        if r["estimated_tokens"] > LARGE_FILE_TOKENS:
            findings.append({
                "rule": "large_file",
                "severity": "medium",
                "quote": f"{r['path']}: ~{r['estimated_tokens']:,} tokens",
                "threshold": f"heuristic: > {LARGE_FILE_TOKENS:,} tokens in one file",
                "fix": "Load only the relevant functions or sections, or index it: "
                       f"python3 scripts/memory_indexer.py {os.path.dirname(r['path']) or '.'} --query \"<topic>\"",
            })
    return findings


def format_human(results, skipped, budget, total_tokens, findings):
    out = []
    out.append(f"Read {len(results)} file(s), ~{total_tokens:,} estimated tokens "
               f"({total_tokens * 100 / budget:.1f}% of {budget:,}); token counts are estimates (4 chars/token).")
    for s in skipped:
        out.append(f"Skipped {s['path']}: {s['skipped']}")
    out.append("")
    out.append(f"{'File':<52}{'Tokens':>9}{'Lines':>8}{'Low-sig':>9}")
    for r in sorted(results, key=lambda x: x["estimated_tokens"], reverse=True):
        name = r["path"] if len(r["path"]) <= 50 else "..." + r["path"][-47:]
        low = "-" if r["kind"] == "prose" else f"{r['low_signal_share'] * 100:.0f}%"
        out.append(f"{name:<52}{r['estimated_tokens']:>9,}{r['total_lines']:>8}{low:>9}")
    out.append("")
    for i, f in enumerate(findings, 1):
        out.append(f"{i}. [{f['severity']}] {f['rule']}: {f['quote']}")
        out.append(f"   rule: {f['threshold']}")
        out.append(f"   fix:  {f['fix']}")
    if findings:
        out.append("")
        out.append("Next actions:")
        for i, f in enumerate(findings[:3], 1):
            out.append(f"  {i}. {f['fix']}")
        out.append("")
        out.append(f"FIX {len(findings)} issue(s)")
    else:
        out.append("PASS: no context-waste findings")
    return "\n".join(out)


def fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    parser = argparse.ArgumentParser(
        description="Estimate token use of files or a prompt and flag context waste.",
        epilog="Example: python3 context_analyzer.py src/ --budget 128000 --format json",
    )
    parser.add_argument("path", nargs="?", help="File or directory to analyze")
    parser.add_argument("--prompt", type=str, help="Estimate tokens for a prompt string")
    parser.add_argument("--budget", type=int, default=128000, help="Context window budget in tokens (default: 128000)")
    parser.add_argument("--max-files", type=int, default=100, help="Max files to analyze in a directory (default: 100)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    args = parser.parse_args()

    if not args.path and args.prompt is None:
        fail("give a file/directory or --prompt")
    if args.budget <= 0:
        fail("--budget must be a positive number of tokens")
    as_json = args.json_output or args.format == "json"

    results, skipped = [], []
    if args.prompt is not None:
        if not args.prompt.strip():
            fail("--prompt is empty")
        results.append({
            "path": "<prompt>", "extension": "", "kind": "prose",
            "size_bytes": len(args.prompt.encode("utf-8")),
            "total_lines": args.prompt.count("\n") + 1,
            "estimated_tokens": estimate_tokens(args.prompt),
            "low_signal_lines": 0, "low_signal_share": 0.0,
            "low_signal_breakdown": {}, "redundant_blocks": 0,
        })
    if args.path:
        files = collect_files(args.path, max_files=args.max_files)
        if not files:
            fail(f"no analyzable files at '{args.path}'")
        for f in files:
            r = analyze_file(f)
            (skipped if "skipped" in r else results).append(r)
    if not results:
        fail("nothing analyzable: " + "; ".join(f"{s['path']} ({s['skipped']})" for s in skipped[:3]))

    total_tokens = sum(r["estimated_tokens"] for r in results)
    findings = build_findings(results, total_tokens, args.budget)

    if as_json:
        print(json.dumps({
            "verdict": "FIX" if findings else "PASS",
            "summary": {"files_read": len(results), "files_skipped": len(skipped),
                        "total_estimated_tokens": total_tokens, "budget": args.budget,
                        "utilization": round(total_tokens / args.budget, 3),
                        "token_estimate": "about 4 characters per token"},
            "files": results,
            "skipped": skipped,
            "findings": findings,
            "next_actions": [f["fix"] for f in findings[:3]],
        }, indent=2))
    else:
        print(format_human(results, skipped, args.budget, total_tokens, findings))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
