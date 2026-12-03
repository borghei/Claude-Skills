"""
Shared command-line plumbing for the ux-writing tools.

Not a command itself: copy_audit.py and voice_sheet.py import it. Provides the unusable-input
error (exit 2), JSON loading, the finding record, and the text/JSON report with a verdict line and
at most three next actions.

Exit codes used by every tool: 0 clean, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List


class InputError(Exception):
    """Unusable input: the tool prints one line and exits 2."""


EXIT_EPILOG = "Exit codes: 0 clean, 1 findings to act on, 2 unusable input."


def add_format(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")


def read_text(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"input file not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path} as UTF-8 text: {exc}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    return raw


def load_json(path: str, what: str = "file") -> Any:
    raw = read_text(path)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{what} {path} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}")


def clip(text: Any, n: int = 100) -> str:
    s = str(text).replace("\n", " ")
    return s if len(s) <= n else s[: n - 3] + "..."


def finding(rule: str, where: str, value: Any, threshold: str, fix: str,
            impact: int = 1, heuristic: bool = False) -> Dict[str, Any]:
    """One grounded finding: rule, location, the quoted value, the rule text and a concrete fix."""
    return {"rule": rule, "where": where, "value": value,
            "threshold": threshold + (" (internal heuristic)" if heuristic else ""),
            "fix": fix, "impact": impact}


def build_report(tool: str, sources: List[str], parsed: Dict[str, Any], not_read: List[str],
                 findings: List[Dict[str, Any]], result: Dict[str, Any]) -> Dict[str, Any]:
    ranked = sorted(findings, key=lambda f: -f.get("impact", 1))
    actions: List[str] = []
    seen_rules = set()
    for f in ranked:  # one action per rule, highest impact first
        if f["rule"] in seen_rules:
            continue
        seen_rules.add(f["rule"])
        actions.append(f"{f['where']}: {f['fix']}")
        if len(actions) == 3:
            break
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {"tool": tool, "verdict": verdict,
            "input": {"files": sources, "parsed": parsed, "not_read": not_read},
            "findings": ranked, "next_actions": actions, "result": result}


def emit(report: Dict[str, Any], fmt: str, render_result: Callable[[Dict[str, Any]], List[str]]) -> int:
    if fmt == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if report["findings"] else 0
    lines = [report["verdict"], ""]
    parsed = ", ".join(f"{k}: {v}" for k, v in report["input"]["parsed"].items())
    lines.append(f"Read {', '.join(report['input']['files'])}: {parsed}")
    if report["input"]["not_read"]:
        lines.append("Not checked or not read:")
        lines.extend(f"  - {m}" for m in report["input"]["not_read"])
    if report["findings"]:
        lines += ["", "Findings:"]
        for i, f in enumerate(report["findings"], 1):
            lines.append(f"  {i}. [{f['rule']}] {f['where']}: \"{clip(f['value'])}\"")
            lines.append(f"     rule: {f['threshold']}")
            lines.append(f"     fix:  {f['fix']}")
    body = render_result(report["result"])
    if body:
        lines += [""] + body
    if report["next_actions"]:
        lines += ["", "Next actions:"]
        lines.extend(f"  {i}. {a}" for i, a in enumerate(report["next_actions"], 1))
    lines += ["", report["verdict"]]
    print("\n".join(lines))
    return 1 if report["findings"] else 0


def run(main: Callable[[], int]) -> None:
    """Run a tool's main, turning unusable input into one line on stderr and exit 2."""
    try:
        code = main()
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
