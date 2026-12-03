"""
Shared plumbing for the survey tools: input loading, the questions file, the Wilson interval,
the finding record and the text/JSON report.

Not a command itself: survey_results.py and questionnaire_check.py import it. Exit codes used by
both tools: 0 clean, 1 findings to act on, 2 unusable input (one BLOCKED line on stderr).
"""

import csv
import json
import math
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MISSING = {"", "null", "nan", "#n/a", "#null!"}
NOT_APPLICABLE = {"n/a", "na", "not applicable"}
TYPES = ("likert", "single", "multi", "numeric", "open")


class InputError(Exception):
    """Unusable input: the tool prints one BLOCKED line and exits 2."""


@dataclass
class Finding:
    code: str
    where: str
    problem: str
    rule: str
    fix: str
    priority: int = 5  # lower is more important; orders the next actions


def read_text(path: str, what: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{what} not found: {path}")
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    if b"\x00" in raw[:4096]:
        raise InputError(f"{path} looks like a binary file, not {what}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text; re-export it as CSV (UTF-8)")
    if not text.strip():
        raise InputError(f"{path} is empty")
    return text


def load_csv(path: str) -> Tuple[List[str], List[List[str]], int]:
    """Return (header, rows, ragged_row_count). Rows are padded or cut to the header width."""
    text = read_text(path, "responses CSV")
    first = text.splitlines()[0]
    delim = max([",", ";", "\t"], key=first.count)
    try:
        table = [r for r in csv.reader(text.splitlines(), delimiter=delim)]
    except csv.Error as exc:
        raise InputError(f"{path} is not valid CSV: {exc}")
    header = [h.strip() for h in table[0]]
    if len(header) < 2 or first.count(delim) == 0:
        raise InputError(f"{path} has one column only; a responses export needs a header row and one column per question")
    if len(set(header)) != len(header) or "" in header:
        dup = next((h for h in header if header.count(h) > 1 or h == ""), "")
        raise InputError(f"{path} has a duplicate or empty column header ('{dup}'); rename it in the export")
    rows, ragged = [], 0
    for r in table[1:]:
        if not any(c.strip() for c in r):
            continue
        if len(r) != len(header):
            ragged += 1
            r = (r + [""] * len(header))[: len(header)]
        rows.append([c.strip() for c in r])
    if not rows:
        raise InputError(f"{path} has a header but no response rows")
    if ragged > len(rows) / 2:
        raise InputError(f"{path} is not a table: {ragged} of {len(rows)} rows do not match the {len(header)}-column header")
    return header, rows, ragged


def load_json(path: str, what: str) -> Any:
    text = read_text(path, what)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}")


def normalise_scale(scale: Any) -> Optional[Dict[str, Any]]:
    """Accept 5, {"max": 5}, or {"min": 1, "max": 5, "labels": [...]}; None when absent or unusable."""
    if isinstance(scale, bool):
        return None
    if isinstance(scale, int):
        return {"min": 1, "max": scale, "labels": None} if scale >= 2 else None
    if isinstance(scale, dict):
        lo, hi = scale.get("min", 1), scale.get("max")
        if all(isinstance(v, int) and not isinstance(v, bool) for v in (lo, hi)) and hi > lo:
            labels = scale.get("labels")
            return {"min": lo, "max": hi, "labels": labels if isinstance(labels, list) else None}
    return None


def load_questions(path: str) -> List[Dict[str, Any]]:
    """Read the questions JSON: a list, or {"questions": [...]}. Entries keep their raw fields."""
    data = load_json(path, "questions JSON")
    items = data.get("questions") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise InputError(f"{path} must be a non-empty list of questions or an object with a 'questions' list")
    out = []
    for i, q in enumerate(items, 1):
        if not isinstance(q, dict):
            raise InputError(f"{path}: question {i} is a {type(q).__name__}, expected an object")
        out.append(dict(q, _index=i, scale_norm=normalise_scale(q.get("scale"))))
    return out


def wilson(k: int, n: int, z: float = 1.96) -> Optional[Tuple[float, float]]:
    """Wilson score interval for k successes in n (95% by default); None when n is 0."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def pct(x: Optional[float]) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def ci_text(k: int, n: int) -> str:
    ci = wilson(k, n)
    return "no answers" if ci is None else f"{pct(k / n)} ({k}/{n}), 95% CI {pct(ci[0])} to {pct(ci[1])}"


def build_report(tool: str, read: List[str], findings: List[Finding], sections: List[Tuple[str, List[str]]],
                 data: Dict[str, Any], artifact: Optional[Tuple[str, List[str]]] = None) -> Dict[str, Any]:
    ranked = sorted(findings, key=lambda f: f.priority)
    actions, seen = [], set()
    for f in ranked:
        if f.code not in seen and len(actions) < 3:
            seen.add(f.code)
            same = sum(1 for g in findings if g.code == f.code)
            actions.append(f"{f.fix}" + (f" (applies to {same} places)" if same > 1 else ""))
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {"tool": tool, "verdict": verdict, "read": read, "findings": [asdict(f) for f in findings],
            "next_actions": actions, "data": data, "_sections": sections, "_artifact": artifact}


def emit(report: Dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        out = {k: v for k, v in report.items() if not k.startswith("_")}
        if report.get("_artifact"):
            out["artifact"] = {"title": report["_artifact"][0], "lines": report["_artifact"][1]}
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(report["verdict"])
        print()
        for line in report["read"]:
            print(line)
        if report["findings"]:
            print("\nFindings:")
            for i, f in enumerate(report["findings"], 1):
                print(f"  {i}. [{f['code']}] {f['where']}: {f['problem']}")
                print(f"     rule: {f['rule']}")
                print(f"     fix:  {f['fix']}")
        for title, lines in report["_sections"]:
            print(f"\n{title}")
            for line in lines:
                print(f"  {line}" if line else "")
        if report.get("_artifact"):
            print(f"\n{report['_artifact'][0]}")
            for line in report["_artifact"][1]:
                print(f"  {line}")
        if report["next_actions"]:
            print("\nNext actions:")
            for i, a in enumerate(report["next_actions"], 1):
                print(f"  {i}. {a}")
        print(f"\n{report['verdict']}")
    return 1 if report["findings"] else 0


def run(main) -> None:
    """Run main() -> exit code; turn unusable input into one stderr line and exit 2."""
    try:
        code = main()
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        code = 2
    except (KeyboardInterrupt, BrokenPipeError):
        code = 2
    except Exception as exc:  # last resort: never a traceback on bad input
        print(f"BLOCKED: could not process the input ({type(exc).__name__}: {exc})", file=sys.stderr)
        code = 2
    sys.exit(code)
