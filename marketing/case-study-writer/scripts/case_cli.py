"""
Shared command-line plumbing for the case-study tools in this folder.

Not a command itself: scaffold and checker import it. Provides input loading that turns unusable
files into one-line errors, the finding record, and the text/JSON report with a verdict line and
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


def base_parser(description: str, input_help: str, epilog: str = "") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=description,
        epilog=(epilog + "\n\n" if epilog else "")
        + "Exit codes: 0 clean, 1 findings to act on, 2 unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", help=input_help)
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default text)")
    return parser


def load_text(path: str, what: str) -> str:
    """Read a text file; missing, unreadable, binary and empty files are unusable input."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{what} file not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {what} file {path}: {exc}")
    if not raw.strip():
        raise InputError(f"{what} file {path} is empty")
    return raw


def load_json(path: str, what: str) -> Any:
    raw = load_text(path, what)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{what} file {path} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}")


def clip(text: Any, n: int = 100) -> str:
    s = " ".join(str(text).split())
    return s if len(s) <= n else s[: n - 3] + "..."


def finding(rule: str, where: str, value: Any, threshold: str, fix: str,
            impact: int = 1, heuristic: bool = True) -> Dict[str, Any]:
    """One grounded finding: rule, where in the input, the offending value, the threshold, a fix."""
    return {
        "rule": rule,
        "where": where,
        "value": clip(value, 160),
        "threshold": threshold + (" (internal heuristic)" if heuristic else ""),
        "fix": fix,
        "impact": impact,
    }


def build_report(tool: str, source: str, parsed: Dict[str, Any], not_read: List[str],
                 findings: List[Dict[str, Any]], result: Dict[str, Any]) -> Dict[str, Any]:
    ranked = sorted(findings, key=lambda f: -f.get("impact", 1))
    actions: List[str] = []
    for f in ranked:
        if f["fix"] not in actions:
            actions.append(f["fix"])
        if len(actions) == 3:
            break
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {
        "tool": tool,
        "verdict": verdict,
        "input": {"file": source, "parsed": parsed, "not_read": not_read},
        "findings": ranked,
        "next_actions": actions,
        "result": result,
    }


def emit(report: Dict[str, Any], fmt: str, render_result: Callable[[Dict[str, Any]], List[str]]) -> int:
    if fmt == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if report["findings"] else 0
    lines = [report["verdict"], ""]
    parsed = ", ".join(f"{k}: {v}" for k, v in report["input"]["parsed"].items())
    lines.append(f"Read {report['input']['file']}: {parsed}")
    if report["input"]["not_read"]:
        lines.append("Could not read:")
        lines.extend(f"  - {m}" for m in report["input"]["not_read"])
    if report["findings"]:
        lines += ["", "Findings:"]
        for i, f in enumerate(report["findings"], 1):
            lines.append(f"  {i}. [{f['rule']}] {f['where']}: {f['value']}")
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
