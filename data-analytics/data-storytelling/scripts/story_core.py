"""
Shared plumbing for the data-storytelling tools. Not a command itself.

Loads a results table (CSV or JSON), profiles its columns, reads a markdown draft, and prints the
report (verdict line, what was read, findings with a fix each, at most three next actions).
Missing cells are counted as missing and never turned into zero.

Exit codes used by every tool: 0 clean, 1 findings to act on, 2 unusable input.
"""

import csv
import io
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

MISSING = {"", "na", "n/a", "nan", "null", "none", "-", "--", "?"}
TIME_NAME = re.compile(r"(^|_|\b)(date|day|week|month|quarter|year|period|time|timestamp|fy)($|_|\b)", re.I)
TIME_VALUE = re.compile(r"^(\d{4}[-/]\d{1,2}([-/]\d{1,2})?|\d{4}[-\s]?q[1-4]|q[1-4][-\s]?\d{4}|"
                        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-\s,]*\d{2,4}|\d{4}-w\d{1,2})$", re.I)
RATE_NAME = re.compile(r"(rate|pct|percent|share|ratio|conversion|churn|ctr|margin|retention|%)", re.I)
N_NAME = re.compile(r"^(n|n_|sample|sample_size|respondents?|responses?|users|visitors|customers|"
                    r"participants|observations|count|num_respondents|survey_n)$", re.I)


class Unusable(Exception):
    """Unusable input: the tool prints one BLOCKED line on stderr and exits 2."""


def parse_num(value: Any) -> Optional[float]:
    """Parse a cell to a float, or None when it is not a number (missing or text)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value == value else None
    if not isinstance(value, str):
        return None
    s = value.strip().replace("−", "-")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(",", "").lstrip("$€£").rstrip("%").strip()
    if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", s):
        return None
    return -float(s) if neg else float(s)


def is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip().lower() in MISSING)


def read_text(path: str, what: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise Unusable(f"{what} not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"cannot read {what} {path}: {type(exc).__name__}")
    if not raw.strip():
        raise Unusable(f"{what} is empty: {path}")
    return raw


class Table:
    """Rows of a results file, with column kinds: numeric, time or category."""

    def __init__(self, rows: List[Dict[str, Any]], source: str, fmt: str, ragged: int = 0):
        self.rows, self.source, self.fmt, self.ragged = rows, source, fmt, ragged
        self.columns: List[str] = list(rows[0].keys()) if rows else []
        for r in rows:
            for k in r:
                if k not in self.columns:
                    self.columns.append(k)
        self.kind: Dict[str, str] = {}
        self.missing: Dict[str, int] = {}
        self.pct_format: Dict[str, bool] = {}
        for c in self.columns:
            vals = [r.get(c) for r in rows]
            present = [v for v in vals if not is_missing(v)]
            self.missing[c] = len(vals) - len(present)
            nums = [parse_num(v) for v in present]
            self.pct_format[c] = any(isinstance(v, str) and v.strip().endswith("%") for v in present)
            if present and TIME_NAME.search(c) and all(
                    (isinstance(v, str) and TIME_VALUE.match(v.strip())) or
                    (re.fullmatch(r"\d{4}", str(v).strip())) for v in present):
                self.kind[c] = "time"
            elif present and all(isinstance(v, str) and TIME_VALUE.match(v.strip()) for v in present):
                self.kind[c] = "time"
            elif present and sum(n is not None for n in nums) >= 0.8 * len(present):
                self.kind[c] = "numeric"
            else:
                self.kind[c] = "category"
        if not any(k == "numeric" for k in self.kind.values()):
            raise Unusable(f"{source} has no numeric column to check against")

    def cols(self, kind: str) -> List[str]:
        return [c for c in self.columns if self.kind[c] == kind]

    def values(self, col: str) -> List[Optional[float]]:
        return [parse_num(r.get(col)) if not is_missing(r.get(col)) else None for r in self.rows]

    def labels(self) -> List[str]:
        lab = (self.cols("time") + self.cols("category") + [None])[0]
        return [str(r.get(lab)) if lab else f"row {i + 1}" for i, r in enumerate(self.rows)]

    def is_rate(self, col: str) -> bool:
        return self.kind[col] == "numeric" and (bool(RATE_NAME.search(col)) or self.pct_format[col])

    def n_column(self) -> Optional[str]:
        return next((c for c in self.cols("numeric") if N_NAME.match(c)), None)

    def summary(self) -> str:
        num, cat, tim = self.cols("numeric"), self.cols("category"), self.cols("time")
        miss = sum(self.missing.values())
        extra = f", {miss} missing cell(s) treated as missing" if miss else ""
        return (f"{self.source} ({self.fmt}): {len(self.rows)} rows, {len(self.columns)} columns "
                f"(numeric: {', '.join(num) or 'none'}; time: {', '.join(tim) or 'none'}; "
                f"category: {', '.join(cat) or 'none'}){extra}")


def _delimiter(head: str) -> str:
    counts = {d: head.count(d) for d in [",", ";", "\t", "|"]}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def _json_rows(obj: Any, source: str) -> List[Dict[str, Any]]:
    if isinstance(obj, dict):
        for key in ("rows", "data", "records", "results"):
            if isinstance(obj.get(key), list):
                obj = obj[key]
                break
        else:
            vals = list(obj.values())
            if vals and all(isinstance(v, list) for v in vals) and len({len(v) for v in vals}) == 1:
                return [dict(zip(obj.keys(), t)) for t in zip(*vals)]
            if vals and all(not isinstance(v, (list, dict)) for v in vals):
                return [dict(obj)]
            raise Unusable(f"{source}: JSON object has no rows (use a list of records, or a "
                           f"'rows' list, or equal-length column lists)")
    if not isinstance(obj, list) or not obj:
        raise Unusable(f"{source}: JSON holds no records (expected a non-empty list of objects)")
    if not all(isinstance(r, dict) for r in obj):
        raise Unusable(f"{source}: JSON list must contain objects, one per row")
    return obj


def load_table(path: str) -> Table:
    raw = read_text(path, "results file")
    suffix = Path(path).suffix.lower()
    if suffix == ".json" or raw.lstrip()[:1] in "[{":
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise Unusable(f"{path} is not valid JSON: line {exc.lineno} col {exc.colno}")
        return Table(_json_rows(obj, path), path, "JSON")
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    delim = _delimiter(lines[0])
    try:
        reader = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
    except csv.Error as exc:
        raise Unusable(f"{path} is not valid CSV: {exc}")
    header = [h.strip() for h in reader[0]]
    if len(reader) < 2:
        raise Unusable(f"{path} has a header but no data rows")
    if len(set(header)) != len(header) or any(not h for h in header):
        raise Unusable(f"{path} header row has blank or duplicate column names")
    rows, ragged = [], 0
    for rec in reader[1:]:
        if len(rec) != len(header):
            ragged += 1
        rows.append({h: (rec[i].strip() if i < len(rec) else None) for i, h in enumerate(header)})
    if ragged > len(rows) / 2:
        raise Unusable(f"{path} is not a table: {ragged} of {len(rows)} rows have the wrong number of fields")
    return Table(rows, path, "CSV", ragged)


def clip(text: str, n: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 3] + "..."


def finding(rule: str, where: str, quote: str, problem: str, source: str, fix: str) -> Dict[str, str]:
    return {"rule": rule, "where": where, "quote": quote, "problem": problem, "source": source, "fix": fix}


def report(tool: str, read: str, findings: List[Dict[str, str]], actions: List[str],
           extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue(s)"
    out: Dict[str, Any] = {"tool": tool, "verdict": verdict, "read": read, "findings": findings,
                           "next_actions": actions[:3]}
    out.update(extra or {})
    return out


def render_text(rep: Dict[str, Any], sections: Optional[Callable[[Dict[str, Any]], List[str]]] = None) -> str:
    out = [rep["verdict"], "", "Read: " + rep["read"]]
    if rep["findings"]:
        out += ["", "Findings:"]
        for i, f in enumerate(rep["findings"], 1):
            out.append(f"  {i}. [{f['rule']}] {f['where']}: {f['quote']}")
            out.append(f"     problem: {f['problem']}")
            out.append(f"     rule: {f['source']}")
            out.append(f"     fix:  {f['fix']}")
    if sections:
        out += sections(rep)
    if rep["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    return "\n".join(out)


def emit(rep: Dict[str, Any], fmt: str, sections: Optional[Callable] = None) -> int:
    print(json.dumps(rep, indent=2) if fmt == "json" else render_text(rep, sections))
    return 0 if not rep["findings"] else 1


def run(main: Callable[[], int]) -> None:
    """Run a tool's main(); turn unusable input into one BLOCKED line and exit 2."""
    try:
        code = main()
    except Unusable as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        code = 2
    except (KeyboardInterrupt, BrokenPipeError):
        code = 2
    except Exception as exc:  # never a traceback
        print(f"BLOCKED: could not process the input ({type(exc).__name__}: {clip(str(exc), 80)})",
              file=sys.stderr)
        code = 2
    sys.exit(code)
