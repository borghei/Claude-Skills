#!/usr/bin/env python3
"""Validate metric definitions: required fields, names, aggregation, thresholds.

Usage:
    python3 metric_validator.py --definitions metrics.json
    python3 metric_validator.py --definitions metrics.json --strict --format json

Metric format: name, aggregation, data_source (required); owner, formula,
granularity, dimensions (recommended, flagged with --strict); optional column,
target, warning_pct, critical_pct, higher_is_better.

Exit codes: 0 no issues, 1 any issue (error or warning), 2 unusable input.
Every issue quotes the offending value and gives a concrete fix. Rules are
internal consistency heuristics, not an external standard.
"""

import argparse
import json
import os
import re
import sys

REQUIRED = ["name", "aggregation", "data_source"]
RECOMMENDED = ["owner", "formula", "granularity", "dimensions"]
AGGS = {"sum", "mean", "average", "count", "count_distinct", "min", "max", "median", "ratio", "rate"}
GRAINS = {"daily", "weekly", "monthly", "quarterly", "yearly", "hourly", "real_time"}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]{2,60}$")
FORMULA_AGG = [("COUNT(DISTINCT", "count_distinct"), ("SUM(", "sum"), ("AVG(", "mean"),
               ("AVERAGE(", "mean"), ("COUNT(", "count")]
MAX_DIMS = 10  # heuristic: dashboard usability


def _issue(metric, sev, rule, msg, fix):
    return {"metric": metric, "severity": sev, "rule": rule, "message": msg, "fix": fix}


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate_metric(m, i, strict):
    out = []
    name = m.get("name") if isinstance(m.get("name"), str) and m.get("name") else f"(unnamed #{i + 1})"
    for f in REQUIRED:
        if not m.get(f):
            out.append(_issue(name, "error", "MISSING_REQUIRED_FIELD", f"missing required field '{f}'",
                              f'add "{f}": "<value>"'))
    if strict:
        for f in RECOMMENDED:
            if not m.get(f):
                out.append(_issue(name, "warning", "MISSING_RECOMMENDED_FIELD", f"missing recommended field '{f}'",
                                  f'add "{f}" (owner: team accountable; granularity: one of {sorted(GRAINS)})'
                                  if f in ("owner", "granularity") else f'add "{f}"'))
    if isinstance(m.get("name"), str) and m["name"] and not NAME_RE.match(m["name"]):
        out.append(_issue(name, "warning", "INVALID_NAME_FORMAT", f"name {m['name']!r} breaks the 3-60 char pattern",
                          "use 3-60 chars, start with a letter, only letters, digits, space, - or _"))
    raw_agg = m.get("aggregation")
    agg = raw_agg.lower() if isinstance(raw_agg, str) else ""
    if raw_agg and (not isinstance(raw_agg, str) or agg not in AGGS):
        out.append(_issue(name, "error", "INVALID_AGGREGATION", f"aggregation {raw_agg!r} not recognised",
                          f"use one of: {', '.join(sorted(AGGS))}"))
    gran = m.get("granularity")
    if gran and (not isinstance(gran, str) or gran.lower() not in GRAINS):
        out.append(_issue(name, "warning", "INVALID_GRANULARITY", f"granularity {gran!r} is not standard",
                          f"use one of: {', '.join(sorted(GRAINS))}"))

    wp, cp, target = m.get("warning_pct"), m.get("critical_pct"), m.get("target")
    for key, v in (("warning_pct", wp), ("critical_pct", cp)):
        if v is not None and (not _is_num(v) or v <= 0 or v > 1):
            out.append(_issue(name, "error", "THRESHOLD_RANGE", f"{key} = {v!r} is outside (0, 1]",
                              f'set "{key}" to a fraction such as {0.9 if key == "warning_pct" else 0.8}'))
    if _is_num(wp) and _is_num(cp) and cp > wp:
        out.append(_issue(name, "error", "THRESHOLD_ORDER",
                          f"critical_pct ({cp}) is looser than warning_pct ({wp}); critical must be <= warning",
                          f'swap them: "warning_pct": {cp}, "critical_pct": {wp}'))
    if (wp is not None or cp is not None) and target is None:
        out.append(_issue(name, "warning", "THRESHOLD_WITHOUT_TARGET", "warning/critical set but no target",
                          'add "target": <number> or drop the thresholds'))
    if target is not None and not _is_num(target):
        out.append(_issue(name, "error", "INVALID_TARGET", f"target {target!r} is not a number", 'set "target" to a number'))
    elif _is_num(target) and target < 0:
        out.append(_issue(name, "error", "NEGATIVE_TARGET", f"target {target!r} is negative; percentage thresholds need a target >= 0",
                          'set "target" to a non-negative number'))
    hib = m.get("higher_is_better")
    if hib is not None and not isinstance(hib, bool):
        out.append(_issue(name, "error", "INVALID_HIGHER_IS_BETTER", f"higher_is_better {hib!r} is not a boolean",
                          f'write "higher_is_better": {"true" if str(hib).strip().lower() in ("yes","true","1") else "false"}'))

    dims = m.get("dimensions", [])
    if not isinstance(dims, list):
        out.append(_issue(name, "error", "INVALID_DIMENSIONS", f"dimensions {dims!r} is not a list",
                          f'write "dimensions": [{json.dumps(dims)}]' if isinstance(dims, str) else 'use a JSON list of column names'))
    elif len(dims) > MAX_DIMS:
        out.append(_issue(name, "warning", "EXCESSIVE_DIMENSIONS", f"{len(dims)} dimensions (heuristic limit {MAX_DIMS})",
                          f"keep the {MAX_DIMS} most used, move the rest to drill-down"))

    formula = m.get("formula")
    if isinstance(formula, str) and agg in AGGS:
        up = formula.strip().upper()
        for prefix, expect in FORMULA_AGG:
            if up.startswith(prefix):
                if expect != agg and not (expect == "mean" and agg == "average"):
                    out.append(_issue(name, "warning", "FORMULA_AGG_MISMATCH",
                                      f"formula {formula!r} implies '{expect}' but aggregation is '{agg}'",
                                      f'set "aggregation": "{expect}" or rewrite the formula'))
                break
    return out


def validate_all(metrics, strict=False):
    issues = []
    for i, m in enumerate(metrics):
        issues.extend(validate_metric(m, i, strict))
    seen = set()
    for m in metrics:
        n = m.get("name")
        if isinstance(n, str) and n in seen:
            issues.append(_issue(n, "error", "DUPLICATE_NAME", f"name {n!r} appears more than once",
                                 f'rename one, e.g. "{n} (2)", or merge the definitions'))
        if isinstance(n, str):
            seen.add(n)
    e = sum(1 for x in issues if x["severity"] == "error")
    w = len(issues) - e
    return {"metrics_read": len(metrics), "errors": e, "warnings": w,
            "verdict": "PASS" if not issues else f"FIX {len(issues)} issue(s)",
            "next_actions": [f"{x['metric']}: {x['fix']}" for x in
                             sorted(issues, key=lambda x: x["severity"] != "error")][:3],
            "issues": issues}


def main():
    p = argparse.ArgumentParser(description="Validate metric definitions.")
    p.add_argument("--definitions", "--input", dest="definitions", required=True, help="metric definitions JSON array")
    p.add_argument("--strict", action="store_true", help="also flag missing recommended fields")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    if not os.path.isfile(a.definitions):
        print(f"ERROR: file not found: {a.definitions}", file=sys.stderr)
        return 2
    try:
        with open(a.definitions, encoding="utf-8") as f:
            metrics = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        print(f"ERROR: cannot read {a.definitions}: {e}", file=sys.stderr)
        return 2
    if not isinstance(metrics, list) or not metrics or not all(isinstance(m, dict) for m in metrics):
        print("ERROR: definitions must be a non-empty JSON array of objects", file=sys.stderr)
        return 2
    r = validate_all(metrics, a.strict)
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print(f"Read {r['metrics_read']} metric definitions: {r['errors']} errors, {r['warnings']} warnings"
              f"{'' if a.strict else ' (run --strict for recommended fields)'}")
        for x in r["issues"]:
            print(f"[{x['severity'].upper()}] {x['metric']}: {x['rule']} - {x['message']}\n        fix: {x['fix']}")
        if r["next_actions"]:
            print("\nNext actions:")
            for i, s in enumerate(r["next_actions"], 1):
                print(f"  {i}. {s}")
        print(f"\n{r['verdict']}")
    return 0 if not r["issues"] else 1


if __name__ == "__main__":
    sys.exit(main())
