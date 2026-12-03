#!/usr/bin/env python3
"""Compute KPIs from a data file and judge each one against its target.

Reads a KPI definition file (JSON array) and a data file (CSV or JSON array of
objects), aggregates each KPI column, and assigns a RAG status:

    higher_is_better (default)   GREEN  actual >= target * warning_pct
                                 YELLOW actual >= target * critical_pct
                                 RED    below that
    lower is better              GREEN  actual <= target / warning_pct
                                 YELLOW actual <= target / critical_pct
                                 RED    above that

warning_pct (default 0.9) and critical_pct (default 0.8) are tolerance
heuristics, not industry standards; set them per KPI.

Usage:
    python3 kpi_tracker.py --definitions kpis.json --data sales.csv
    python3 kpi_tracker.py --definitions kpis.json --data sales.csv --format json

Exit codes: 0 every KPI GREEN (or no target), 1 any KPI YELLOW/RED/error,
2 unusable input.
"""

import argparse
import csv
import json
import os
import sys


class InputError(Exception):
    pass


def _median(v):
    s = sorted(v)
    n = len(s)
    mid = n // 2
    return (s[mid - 1] + s[mid]) / 2.0 if n % 2 == 0 else s[mid]


AGG_MAP = {
    "sum": sum,
    "mean": lambda v: sum(v) / len(v),
    "average": lambda v: sum(v) / len(v),
    "count": lambda v: float(len(v)),
    "min": min,
    "max": max,
    "median": _median,
}
VALID_AGGS = sorted(list(AGG_MAP) + ["count_distinct"])


def load_data(path):
    if not os.path.isfile(path):
        raise InputError(f"data file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "r", newline="", encoding="utf-8-sig") as f:
            if ext == ".csv":
                rows = list(csv.DictReader(f))
            elif ext == ".json":
                rows = json.load(f)
            else:
                raise InputError(f"unsupported data file type '{ext}' (use .csv or .json)")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InputError(f"cannot read data file {path}: {e}")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise InputError("data must contain at least one row (CSV with header, or JSON array of objects)")
    return rows


def load_definitions(path):
    if not os.path.isfile(path):
        raise InputError(f"definitions file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            defs = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InputError(f"cannot read definitions {path}: {e}")
    if not isinstance(defs, list) or not defs or not all(isinstance(d, dict) for d in defs):
        raise InputError("definitions must be a non-empty JSON array of objects")
    return defs


def _num(x):
    try:
        v = float(str(x).replace(",", "").strip())
    except ValueError:
        return None
    return v if v == v and abs(v) != float("inf") else None


def compute_kpi(d, rows):
    name = d.get("name") or "(unnamed)"
    column = d.get("column")
    agg = str(d.get("aggregation", "sum")).lower()
    res = {"name": name, "column": column, "aggregation": agg, "rows_total": len(rows)}

    if not column:
        res.update(status="ERROR", error="no 'column' in definition",
                   fix='add "column": "<csv header>" to this KPI')
        return res
    if agg not in VALID_AGGS:
        res.update(status="ERROR", error=f"unknown aggregation '{agg}'",
                   fix=f"set aggregation to one of: {', '.join(VALID_AGGS)}")
        return res
    present = [r for r in rows if column in r]
    if not present:
        cols = sorted({k for r in rows for k in r})
        res.update(status="ERROR", error=f"column '{column}' not in data",
                   fix=f"use one of the data columns: {', '.join(cols)}")
        return res

    if agg == "count_distinct":
        vals = {str(r[column]).strip() for r in present if r[column] not in (None, "")}
        used, skipped = len(vals), []
        if not vals:
            res.update(status="ERROR", error=f"column '{column}' is empty", fix="check the data export")
            return res
        actual = float(len(vals))
        res["rows_used"] = len([r for r in present if r[column] not in (None, "")])
    else:
        nums, skipped = [], []
        for r in present:
            v = _num(r[column]) if r[column] not in (None, "") else None
            if v is None:
                skipped.append(r[column])
            else:
                nums.append(v)
        res["rows_used"] = len(nums)
        if not nums:
            res.update(status="ERROR", error=f"no numeric values in column '{column}' (e.g. {skipped[:3]!r})",
                       fix="point 'column' at a numeric column or clean the data")
            return res
        actual = AGG_MAP[agg](nums)
    if skipped:
        res["rows_skipped"] = len(skipped)
        res["skipped_examples"] = [str(s) for s in skipped[:3]]
    res["actual"] = round(actual, 4)

    target = d.get("target")
    if target is None:
        res["status"] = "NO_TARGET"
        return res
    t = _num(target)
    wp, cp = d.get("warning_pct", 0.9), d.get("critical_pct", 0.8)
    if t is None or _num(wp) is None or _num(cp) is None or not (0 < cp <= wp <= 1):
        res.update(status="ERROR", error="target/warning_pct/critical_pct invalid (need numbers, 0 < critical_pct <= warning_pct <= 1)",
                   fix='e.g. "warning_pct": 0.9, "critical_pct": 0.8')
        return res
    higher = d.get("higher_is_better", True)
    if t < 0 or not isinstance(higher, bool):
        res.update(status="ERROR", error="target must be >= 0 and higher_is_better must be true/false",
                   fix='set "target" to a non-negative number and "higher_is_better": true or false')
        return res
    res.update(target=t, higher_is_better=bool(higher), variance=round(actual - t, 4))
    if t != 0:
        res["variance_pct"] = round((actual - t) / abs(t) * 100, 2)
    if higher:
        g, y = t * wp, t * cp
        status = "GREEN" if actual >= g else "YELLOW" if actual >= y else "RED"
        if status != "GREEN":
            res["fix"] = (f"{name}: {actual:,.2f} is below the {wp:.0%} line ({g:,.2f}); "
                          f"raise it by {t - actual:,.2f} to hit target {t:,.2f}")
    else:
        g, y = t / wp, t / cp
        status = "GREEN" if actual <= g else "YELLOW" if actual <= y else "RED"
        if status != "GREEN":
            res["fix"] = (f"{name}: {actual:,.2f} is above the tolerated {g:,.2f}; "
                          f"cut it by {actual - t:,.2f} to hit target {t:,.2f}")
    res["status"] = status
    return res


def build_report(defs, rows):
    kpis = [compute_kpi(d, rows) for d in defs]
    c = {s: sum(1 for k in kpis if k["status"] == s) for s in ("GREEN", "YELLOW", "RED", "ERROR", "NO_TARGET")}
    bad = [k for k in kpis if k["status"] in ("YELLOW", "RED", "ERROR")]
    bad.sort(key=lambda k: (k["status"] != "ERROR", k["status"] != "RED", -abs(k.get("variance_pct", 0))))
    actions = [k.get("fix") for k in bad if k.get("fix")][:3]
    return {"rows_read": len(rows), "kpis_read": len(kpis), "counts": c,
            "verdict": "PASS" if not bad else f"FIX {len(bad)} KPI(s)",
            "next_actions": actions, "kpis": kpis}


def main():
    p = argparse.ArgumentParser(description="Compute KPIs from CSV/JSON data and judge them against targets.")
    p.add_argument("--definitions", "--input", dest="definitions", required=True, help="KPI definitions JSON array")
    p.add_argument("--data", required=True, help="data file (.csv or .json array of objects)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        rep = build_report(load_definitions(a.definitions), load_data(a.data))
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    if a.json or a.format == "json":
        print(json.dumps(rep, indent=2))
    else:
        c = rep["counts"]
        print(f"Read {rep['rows_read']} data rows, {rep['kpis_read']} KPI definitions.")
        print(f"GREEN {c['GREEN']}  YELLOW {c['YELLOW']}  RED {c['RED']}  ERROR {c['ERROR']}  NO_TARGET {c['NO_TARGET']}")
        print()
        for k in rep["kpis"]:
            if k["status"] == "ERROR":
                print(f"[ERROR] {k['name']}: {k['error']}\n        fix: {k['fix']}")
                continue
            tgt = f"target {k['target']:,.2f} ({k.get('variance_pct', 0):+.1f}%)" if "target" in k else "no target"
            print(f"[{k['status']}] {k['name']}: {k['aggregation']}({k['column']}) = {k['actual']:,.2f}  {tgt}"
                  f"  [{k['rows_used']}/{k['rows_total']} rows used]")
            if k.get("rows_skipped"):
                print(f"        skipped {k['rows_skipped']} non-numeric value(s), e.g. {k['skipped_examples']}")
            if k.get("fix"):
                print(f"        fix: {k['fix']}")
        if rep["next_actions"]:
            print("\nNext actions:")
            for i, x in enumerate(rep["next_actions"], 1):
                print(f"  {i}. {x}")
        print(f"\n{rep['verdict']}")
    return 0 if rep["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
