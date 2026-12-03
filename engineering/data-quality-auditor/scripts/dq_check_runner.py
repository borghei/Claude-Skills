#!/usr/bin/env python3
"""
dq_check_runner.py — Run a DQ check suite against tabular data from CSV / JSON.

Stdlib only. Reads a check definition YAML + data file; emits pass/fail per check.
For live DB queries, integrate with your DB driver (out of scope for stdlib-only).

Check types: not_null, unique, accepted_values, matches_regex, between,
row_count_between, freshness, length_between, reference_exists.

Output: text (markdown) or JSON. Per-check status, quoted offending values, and a fix.

Usage:
    python3 dq_check_runner.py --data orders.csv --checks orders_dq.yaml
    python3 dq_check_runner.py --data events.json --checks events_dq.yaml --format json
    python3 dq_check_runner.py --profile --data orders.csv

Checks file: YAML (block or flow lists) or JSON, with a top-level `checks:` list.
Exit codes: 0 all checks pass, 1 a check failed or errored, 2 bad input
(missing/unreadable file, unsupported format, no checks loaded).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any


# Minimal YAML parser (same as other scripts)
def parse_yaml(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    result, _ = _parse_block(lines, 0, 0)
    return result if isinstance(result, dict) else {}


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    first_indent = lines[idx][0]
    if first_indent < indent:
        return None, idx
    first_line = lines[idx][1]
    if first_line.startswith("- "):
        return _parse_seq(lines, idx, first_indent)
    return _parse_map(lines, idx, first_indent)


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            idx += 1
            continue
        if ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        if rest:
            out[key] = _scalar(rest)
            idx += 1
        else:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out[key] = value if value is not None else {}
            else:
                out[key] = {}
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest:
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _parse_map(synth, 0, indent + 2)
            out.append(value)
            idx = j
        else:
            out.append(_scalar(rest))
            idx += 1
    return out, idx


def _scalar(s: str):
    s = s.strip()
    if s.startswith("[") and s.endswith("]"):  # YAML flow list: [a, b, "c"]
        return [_scalar(x) for x in s[1:-1].split(",") if x.strip()]
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    if s.lower() in ("null", "~", ""):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


# --- Data loading ---

def load_data(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            return list(reader)
    elif suffix == ".json":
        data = json.loads(path.read_text())
        if isinstance(data, dict) and "data" in data:
            data = data["data"]
        elif isinstance(data, dict):
            raise ValueError("JSON object must have a \"data\" key holding a list of rows")
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise ValueError("JSON must be a list of row objects (or {\"data\": [...]})")
        return data
    else:
        raise ValueError(f"Unsupported data format: {suffix}")


# --- Profile ---

def profile_data(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"row_count": 0, "columns": {}}
    columns: dict[str, dict[str, Any]] = {}
    keys = list(dict.fromkeys(k for r in rows for k in r))
    for k in keys:
        col_values = [r.get(k) for r in rows]
        non_null = [v for v in col_values if v not in (None, "", "null")]
        col = {
            "non_null_count": len(non_null),
            "null_count": len(col_values) - len(non_null),
            "null_rate": (len(col_values) - len(non_null)) / len(col_values) if col_values else 0,
            "distinct_count": len(set(map(str, non_null))),
            "sample_values": list({str(v) for v in non_null[:50]})[:5],
        }
        # numeric stats if possible
        try:
            numeric = [float(v) for v in non_null]
            col["min"] = min(numeric) if numeric else None
            col["max"] = max(numeric) if numeric else None
            col["mean"] = sum(numeric) / len(numeric) if numeric else None
        except (ValueError, TypeError):
            pass
        columns[k] = col
    return {"row_count": len(rows), "columns": columns}


# --- Checks ---

NULLS = (None, "", "null")


@dataclass
class CheckResult:
    check_id: str
    check_type: str
    column: str
    status: str  # pass / fail / error
    value: Any
    threshold: Any
    message: str
    examples: list = field(default_factory=list)
    fix: str = ""


def _ex(vals, n=3):
    out, seen = [], set()
    for v in vals:
        s = repr(v)
        if s not in seen:
            seen.add(s)
            out.append(v)
        if len(out) >= n:
            break
    return out


def _num(x):
    return None if x is None or isinstance(x, bool) else (x if isinstance(x, (int, float)) else None)


def run_check(check: dict[str, Any], rows: list[dict[str, Any]]) -> CheckResult:
    cid = str(check.get("id") or check.get("name") or "")
    ctype = str(check.get("type", ""))
    col = str(check.get("column", "") or "")
    needs_col = ctype != "row_count_between"
    try:
        if needs_col and not col:
            return CheckResult(cid, ctype, col, "error", None, None, "check has no 'column'",
                               fix=f"Add `column: <name>` to check {cid}.")
        if needs_col and not any(col in r for r in rows):
            cols = sorted({k for r in rows for k in r})[:8]
            return CheckResult(cid, ctype, col, "error", None, None,
                               f"column '{col}' not present in any row (columns seen: {', '.join(cols)})",
                               fix=f"Fix the column name in check {cid} or export the missing column.")
        if ctype == "not_null":
            return _check_not_null(cid, col, rows, check.get("threshold"))
        if ctype == "unique":
            return _check_unique(cid, col, rows)
        if ctype == "accepted_values":
            return _check_accepted_values(cid, col, rows, check.get("values"))
        if ctype == "matches_regex":
            return _check_regex(cid, col, rows, check.get("regex"))
        if ctype == "between":
            return _check_between(cid, col, rows, check.get("min"), check.get("max"))
        if ctype == "row_count_between":
            return _check_row_count(cid, rows, check.get("min"), check.get("max"))
        if ctype == "freshness":
            return _check_freshness(cid, col, rows, check.get("max_age_min"), check.get("now"))
        if ctype == "length_between":
            return _check_length(cid, col, rows, check.get("min_len"), check.get("max_len"))
        if ctype == "reference_exists":
            return _check_reference(cid, col, rows, check.get("reference_values"))
        return CheckResult(cid, ctype, col, "error", None, None, f"unknown check type '{ctype}'",
                           fix="Use one of: not_null, unique, accepted_values, matches_regex, between, "
                               "row_count_between, freshness, length_between, reference_exists.")
    except Exception as e:  # a bad check must not hide the others
        return CheckResult(cid, ctype, col, "error", None, None, f"could not run: {e}",
                           fix=f"Correct the parameters of check {cid}.")


def _missing(cid, ctype, col, what):
    return CheckResult(cid, ctype, col, "error", None, None, f"check is missing required '{what}'",
                       fix=f"Add `{what}:` to check {cid}.")


def _check_not_null(cid, col, rows, threshold):
    if threshold is None:
        threshold = 0.0
    bad = [i for i, r in enumerate(rows) if r.get(col) in NULLS]
    rate = len(bad) / len(rows)
    ok = rate <= threshold
    return CheckResult(cid, "not_null", col, "pass" if ok else "fail", round(rate, 4), threshold,
                       f"{len(bad)} of {len(rows)} rows have empty {col} (rate {rate:.4f}, max {threshold})",
                       [f"row {i + 1}" for i in bad[:3]],
                       "" if ok else f"Backfill or reject rows with empty {col}, or raise threshold above {rate:.4f} if nulls are expected.")


def _check_unique(cid, col, rows):
    cnt = Counter(str(r[col]) for r in rows if r.get(col) not in NULLS)
    dupes = {v: c for v, c in cnt.items() if c > 1}
    return CheckResult(cid, "unique", col, "fail" if dupes else "pass", len(dupes), 0,
                       f"{len(dupes)} duplicated {col} values" if dupes else f"all {len(cnt)} non-null {col} values unique",
                       [f"{v} x{c}" for v, c in list(dupes.items())[:3]],
                       f"Deduplicate on {col} (keep latest by updated timestamp) and add a unique constraint." if dupes else "")


def _check_accepted_values(cid, col, rows, accepted):
    if not isinstance(accepted, list) or not accepted:
        return _missing(cid, "accepted_values", col, "values")
    s = set(map(str, accepted))
    invalid = [r.get(col) for r in rows if str(r.get(col, "")) not in s]
    return CheckResult(cid, "accepted_values", col, "fail" if invalid else "pass", len(invalid), 0,
                       f"{len(invalid)} of {len(rows)} {col} values not in {sorted(s)}",
                       _ex(invalid),
                       f"Map or reject the unknown {col} values, or add them to `values` if they are legitimate." if invalid else "")


def _check_regex(cid, col, rows, pattern):
    if not pattern:
        return _missing(cid, "matches_regex", col, "regex")
    rx = re.compile(str(pattern))
    invalid = [r.get(col) for r in rows if not rx.match(str(r.get(col, "")))]
    return CheckResult(cid, "matches_regex", col, "fail" if invalid else "pass", len(invalid), 0,
                       f"{len(invalid)} of {len(rows)} {col} values do not match /{pattern}/",
                       _ex(invalid),
                       f"Correct or quarantine the non-matching {col} values at the source." if invalid else "")


def _check_between(cid, col, rows, min_v, max_v):
    if min_v is None and max_v is None:
        return _missing(cid, "between", col, "min or max")
    bad = []
    for r in rows:
        try:
            v = float(r.get(col, ""))
            if (min_v is not None and v < min_v) or (max_v is not None and v > max_v):
                bad.append(r.get(col))
        except (ValueError, TypeError):
            bad.append(r.get(col))
    return CheckResult(cid, "between", col, "fail" if bad else "pass", len(bad), f"[{min_v}, {max_v}]",
                       f"{len(bad)} of {len(rows)} {col} values outside [{min_v}, {max_v}] or non-numeric",
                       _ex(bad),
                       f"Fix or quarantine rows where {col} is outside [{min_v}, {max_v}]." if bad else "")


def _check_row_count(cid, rows, min_v, max_v):
    if min_v is None and max_v is None:
        return _missing(cid, "row_count_between", "", "min or max")
    n = len(rows)
    bad = (min_v is not None and n < min_v) or (max_v is not None and n > max_v)
    return CheckResult(cid, "row_count_between", "", "fail" if bad else "pass", n, f"[{min_v}, {max_v}]",
                       f"row count {n} {'outside' if bad else 'within'} [{min_v}, {max_v}]",
                       fix=f"Investigate the load: expected {min_v} to {max_v} rows, got {n}." if bad else "")


def _to_ts(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return datetime.fromtimestamp(v / 1000 if v > 10**11 else v, tz=timezone.utc)
    ts = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _check_freshness(cid, col, rows, max_age_min, now_iso):
    if max_age_min is None:
        return _missing(cid, "freshness", col, "max_age_min")
    now = datetime.now(timezone.utc) if not now_iso else _to_ts(now_iso)
    max_ts, newest = None, None
    for r in rows:
        v = r.get(col)
        if v in NULLS:
            continue
        try:
            ts = _to_ts(v)
        except (ValueError, OSError, OverflowError):
            continue
        if not max_ts or ts > max_ts:
            max_ts, newest = ts, v
    if not max_ts:
        return CheckResult(cid, "freshness", col, "error", None, max_age_min, f"no parseable timestamps in {col}",
                           fix=f"Use ISO 8601 or epoch values in {col}.")
    age = (now - max_ts).total_seconds() / 60
    ok = age <= max_age_min
    return CheckResult(cid, "freshness", col, "pass" if ok else "fail", round(age, 1), max_age_min,
                       f"newest {col} is {newest!r}, {age:.1f} min old (max {max_age_min})",
                       [newest],
                       "" if ok else f"Find why the pipeline stopped {age - max_age_min:.0f} min ago, rerun it, or raise max_age_min if the SLA is wrong.")


def _check_length(cid, col, rows, min_len, max_len):
    if min_len is None and max_len is None:
        return _missing(cid, "length_between", col, "min_len or max_len")
    lo = 0 if min_len is None else min_len
    hi = float("inf") if max_len is None else max_len
    bad = [r.get(col) for r in rows if not (lo <= len(str(r.get(col, ""))) <= hi)]
    return CheckResult(cid, "length_between", col, "fail" if bad else "pass", len(bad), f"[{min_len}, {max_len}]",
                       f"{len(bad)} of {len(rows)} {col} values have length outside [{min_len}, {max_len}]",
                       _ex(bad),
                       f"Trim, pad or reject {col} values outside the length range." if bad else "")


def _check_reference(cid, col, rows, ref_values):
    if not isinstance(ref_values, list) or not ref_values:
        return _missing(cid, "reference_exists", col, "reference_values")
    s = set(map(str, ref_values))
    bad = [r.get(col) for r in rows if str(r.get(col, "")) not in s]
    return CheckResult(cid, "reference_exists", col, "fail" if bad else "pass", len(bad), 0,
                       f"{len(bad)} of {len(rows)} {col} values have no match in the reference set",
                       _ex(bad),
                       f"Load the missing parent rows or remove the orphan {col} rows." if bad else "")


# --- Output ---

def verdict(results: list[CheckResult]) -> str:
    bad = [r for r in results if r.status in ("fail", "error")]
    if not results:
        return "PASS (profile only, no checks run)"
    if not bad:
        return f"PASS {len(results)} checks"
    return f"FIX {len(bad)} of {len(results)} checks"


def next_actions(results: list[CheckResult]) -> list[str]:
    bad = [r for r in results if r.status in ("fail", "error")]
    bad.sort(key=lambda r: (r.status != "fail", -(r.value if isinstance(r.value, (int, float)) else 0)))
    return [f"{r.check_id}: {r.fix}" for r in bad[:3] if r.fix]


def render_markdown(results: list[CheckResult], profile: dict[str, Any] | None, nrows: int) -> str:
    out = ["# DQ Check Results", "", f"Read {nrows} rows.", ""]
    if profile:
        out += ["## Profile", "", "| Column | Non-null | Null rate | Distinct | Min | Max | Sample |",
                "|--------|----------|-----------|----------|-----|-----|--------|"]
        for col, info in profile.get("columns", {}).items():
            sample = ", ".join(str(s) for s in info.get("sample_values", []))[:60]
            out.append(f"| {col} | {info['non_null_count']} | {info['null_rate']:.3f} | {info['distinct_count']} "
                       f"| {info.get('min', '')} | {info.get('max', '')} | {sample} |")
        out.append("")
    if results:
        out += ["## Checks", ""]
        for r in results:
            mark = {"pass": "PASS", "fail": "FAIL", "error": "ERROR"}.get(r.status, r.status)
            out.append(f"- **{mark}** `{r.check_id}` ({r.check_type}"
                       f"{', ' + r.column if r.column else ''}): {r.message}")
            if r.examples and r.status != "pass":
                out.append(f"  - offending: {', '.join(repr(e) for e in r.examples)}")
            if r.fix and r.status != "pass":
                out.append(f"  - fix: {r.fix}")
        out.append("")
        acts = next_actions(results)
        if acts:
            out += ["## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(acts, 1)] + [""]
    out.append(verdict(results))
    return "\n".join(out)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Run DQ checks against tabular data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--data", help="Path to data file (CSV or JSON)")
    p.add_argument("--checks", help="Path to checks YAML or JSON")
    p.add_argument("--profile", action="store_true", help="Output dataset profile")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Output file path")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.json:
        args.format = "json"
    if not args.data:
        print("error: --data <file> is required", file=sys.stderr)
        return 2
    if not args.checks and not args.profile:
        print("error: pass --checks <file> and/or --profile", file=sys.stderr)
        return 2
    try:
        rows = load_data(Path(args.data))
    except (OSError, ValueError, UnicodeDecodeError, csv.Error) as e:  # JSONDecodeError is a ValueError
        print(f"error loading data: {e}", file=sys.stderr)
        return 2
    if not rows:
        print(f"error: no rows read from {args.data}", file=sys.stderr)
        return 2

    profile = profile_data(rows) if args.profile else None
    results: list[CheckResult] = []
    if args.checks:
        try:
            text = Path(args.checks).read_text()
            checks_doc = json.loads(text) if args.checks.lower().endswith(".json") else parse_yaml(text)
        except (OSError, ValueError, UnicodeDecodeError) as e:
            print(f"error loading checks: {e}", file=sys.stderr)
            return 2
        checks = checks_doc.get("checks") if isinstance(checks_doc, dict) else None
        if not isinstance(checks, list) or not any(isinstance(c, dict) for c in checks):
            print(f"error: no checks loaded from {args.checks} (expected a top-level 'checks' list)", file=sys.stderr)
            return 2
        for idx, check in enumerate(c for c in checks if isinstance(c, dict)):
            check.setdefault("id", check.get("name") or f"check_{idx + 1}")
            results.append(run_check(check, rows))

    if args.format == "json":
        out = json.dumps(
            {"verdict": verdict(results), "rows_read": len(rows), "profile": profile,
             "results": [asdict(r) for r in results], "next_actions": next_actions(results)},
            indent=2, default=str)
    else:
        out = render_markdown(results, profile, len(rows))
    if args.output:
        Path(args.output).write_text(out)
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if any(r.status in ("fail", "error") for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
