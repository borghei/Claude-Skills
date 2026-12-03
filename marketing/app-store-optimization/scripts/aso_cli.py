"""
Shared command-line plumbing for the ASO tools in this folder.

Not a command itself: each tool imports it inside its own main(), so the analysis classes stay
importable on their own. Provides input loading (JSON or CSV), number parsing that reports
missing values instead of defaulting them to zero, the finding record, and the text/JSON report
with a verdict line and at most three next actions.

Exit codes used by every tool: 0 clean, 1 findings to act on, 2 unusable input.
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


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


def load_input(path: str, csv_ok: bool = False) -> Any:
    """Read a JSON file (any shape) or, when csv_ok, a CSV file as a list of row dicts."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"input file not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    if csv_ok and p.suffix.lower() in (".csv", ".tsv"):
        delimiter = "\t" if p.suffix.lower() == ".tsv" else ","
        try:
            reader = csv.DictReader(raw.splitlines(), delimiter=delimiter)
            rows = [dict(r) for r in reader]
        except csv.Error as exc:
            raise InputError(f"{path} is not valid CSV: {exc}")
        if not reader.fieldnames:
            raise InputError(f"{path} has no header row")
        return {"__csv_columns__": [c.strip() for c in reader.fieldnames if c], "rows": rows}
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        hint = " (use a .csv extension for CSV input)" if csv_ok else ""
        raise InputError(f"{path} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}{hint}")


def require_object(data: Any, what: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise InputError(f"{what} must be a JSON object, got {type(data).__name__}")
    return data


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def number(value: Any, field: str, kind: type = float, lo: Optional[float] = None,
           hi: Optional[float] = None) -> float:
    """Parse a number. Raises ValueError with a readable reason; callers report it, never zero it."""
    if is_blank(value):
        raise ValueError(f"{field} is missing")
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a number, got {value!r}")
    try:
        text = str(value).strip().replace(",", "") if isinstance(value, str) else value
        parsed = float(text)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number, got {value!r}")
    if kind is int:
        if parsed != int(parsed):
            raise ValueError(f"{field} must be a whole number, got {value!r}")
        parsed = int(parsed)
    if lo is not None and parsed < lo:
        raise ValueError(f"{field} must be >= {lo}, got {value!r}")
    if hi is not None and parsed > hi:
        raise ValueError(f"{field} must be <= {hi}, got {value!r}")
    return parsed


def finding(rule: str, where: str, value: Any, threshold: str, fix: str,
            impact: int = 1, heuristic: bool = False) -> Dict[str, Any]:
    """One grounded finding: what rule, where, the offending value, the threshold and a fix."""
    return {
        "rule": rule,
        "where": where,
        "value": value,
        "threshold": threshold + (" (internal heuristic)" if heuristic else ""),
        "fix": fix,
        "impact": impact,
    }


def trim_to_limit(text: str, limit: int) -> str:
    """Cut text to the limit at a word boundary, dropping a dangling separator."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in cut and not text[limit:limit + 1].isspace():
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" -:|,;.")


def clip(text: Any, n: int = 80) -> str:
    s = str(text).replace("\n", " ")
    return s if len(s) <= n else s[: n - 3] + "..."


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
    else:
        lines = [report["verdict"], ""]
        parsed = ", ".join(f"{k}: {v}" for k, v in report["input"]["parsed"].items())
        lines.append(f"Read {report['input']['file']}: {parsed}")
        if report["input"]["not_read"]:
            lines.append("Could not read:")
            lines.extend(f"  - {m}" for m in report["input"]["not_read"])
        if report["findings"]:
            lines.append("")
            lines.append("Findings:")
            for i, f in enumerate(report["findings"], 1):
                lines.append(f"  {i}. [{f['rule']}] {f['where']}: {clip(f['value'], 120)}")
                lines.append(f"     rule: {f['threshold']}")
                lines.append(f"     fix:  {f['fix']}")
        body = render_result(report["result"])
        if body:
            lines.append("")
            lines.extend(body)
        if report["next_actions"]:
            lines.append("")
            lines.append("Next actions:")
            lines.extend(f"  {i}. {a}" for i, a in enumerate(report["next_actions"], 1))
        lines.append("")
        lines.append(report["verdict"])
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
