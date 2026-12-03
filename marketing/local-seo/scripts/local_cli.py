"""
Shared command-line plumbing for the local SEO tools in this folder.

Not a command itself: each tool imports it. Provides input loading (JSON object, CSV with column
aliases), the rules file loader, the finding record, date parsing, and the text/JSON report with a
verdict line and at most three next actions.

Exit codes used by every tool: 0 clean, 1 findings to act on, 2 unusable input.
"""

import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

RULES_PATH = Path(__file__).resolve().parent.parent / "references" / "local-seo-rules.json"
GBP = "Google Business Profile guidelines, 'Guidelines for representing your business on Google' (check the current text)"


class InputError(Exception):
    """Unusable input: the tool prints one line and exits 2."""


def read_text(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"input file not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    return raw


def load_json_object(path: str, what: str) -> Dict[str, Any]:
    raw = read_text(path)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}")
    if not isinstance(data, dict):
        raise InputError(f"{what} must be a JSON object, got {type(data).__name__}")
    if not data:
        raise InputError(f"{what} {path} is an empty object")
    return data


def load_rules(path: Optional[str] = None) -> Dict[str, Any]:
    p = Path(path) if path else RULES_PATH
    if not p.is_file():
        raise InputError(f"rules file not found: {p}")
    try:
        rules = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"rules file {p} is not valid JSON: {exc}")
    if not isinstance(rules, dict):
        raise InputError(f"rules file {p} must be a JSON object")
    return rules


def norm_header(h: str) -> str:
    return "_".join(str(h).strip().lower().replace("-", " ").split())


def load_csv(path: str, aliases: Dict[str, str], required_any: Sequence[str],
             must_have: Sequence[str] = ()) -> Dict[str, Any]:
    """Read a CSV into row dicts keyed by canonical column names. Row numbers are file line numbers."""
    raw = read_text(path)
    delimiter = "\t" if Path(path).suffix.lower() == ".tsv" else ","
    try:
        reader = csv.reader(raw.splitlines(), delimiter=delimiter)
        table = [r for r in reader]
    except csv.Error as exc:
        raise InputError(f"{path} is not valid CSV: {exc}")
    header = [aliases.get(norm_header(h), norm_header(h)) for h in table[0]]
    missing = [c for c in must_have if c not in header]
    if missing or not any(c in header for c in required_any):
        need = ", ".join(list(must_have) + ["one of " + "/".join(required_any)])
        raise InputError(f"{path} does not look like the expected CSV; header is {table[0][:6]}, needs {need}")
    rows = []
    for i, cells in enumerate(table[1:], start=2):
        if not any(c.strip() for c in cells):
            continue
        row = {header[j]: cells[j].strip() for j in range(min(len(header), len(cells)))}
        row["_line"] = i
        rows.append(row)
    if not rows:
        raise InputError(f"{path} has a header but no data rows")
    return {"columns": [h for h in header if h], "rows": rows}


def parse_date(value: Any) -> Optional[date]:
    """Parse common date forms; None when blank or unreadable (callers report it, never default it)."""
    text = str(value or "").strip()
    if len(text) > 10 and text[10] in "T ":
        text = text[:10]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d.%m.%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == [] or value == {}


def clip(text: Any, n: int = 80) -> str:
    s = str(text).replace("\n", " ")
    return s if len(s) <= n else s[: n - 3] + "..."


def finding(rule: str, where: str, value: Any, threshold: str, fix: str, impact: int = 1,
            heuristic: bool = False) -> Dict[str, Any]:
    """One grounded finding: rule, where in the input, the offending value, the source and a fix."""
    return {"rule": rule, "where": where, "value": value,
            "threshold": threshold + (" (internal heuristic)" if heuristic and "internal heuristic" not in threshold else ""),
            "fix": fix, "impact": impact}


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
    return {"tool": tool, "verdict": verdict,
            "input": {"file": source, "parsed": parsed, "not_read": not_read},
            "findings": ranked, "next_actions": actions, "result": result}


def emit(report: Dict[str, Any], fmt: str, render_result: Callable[[Dict[str, Any]], List[str]]) -> int:
    if fmt == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
        return 1 if report["findings"] else 0
    lines = [report["verdict"], ""]
    parsed = ", ".join(f"{k}: {v}" for k, v in report["input"]["parsed"].items())
    lines.append(f"Read {report['input']['file']}: {parsed}")
    if report["input"]["not_read"]:
        lines.append("Missing or unreadable:")
        lines.extend(f"  - {m}" for m in report["input"]["not_read"])
    if report["findings"]:
        lines += ["", "Findings:"]
        for i, f in enumerate(report["findings"], 1):
            lines.append(f"  {i}. [{f['rule']}] {f['where']}: {clip(f['value'], 220)}")
            lines.append(f"     rule: {f['threshold']}")
            lines.append(f"     fix:  {f['fix']}")
    body = render_result(report["result"])
    if body:
        lines += [""] + body
    if report["next_actions"]:
        lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(report["next_actions"], 1)]
    lines += ["", report["verdict"]]
    print("\n".join(lines))
    return 1 if report["findings"] else 0


def run(main: Callable[[], int]) -> None:
    """Run a tool's main, turning unusable input into one BLOCKED line on stderr and exit 2."""
    try:
        code = main()
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
