#!/usr/bin/env python3
"""Span of Control Analyzer - count direct reports per manager and flag unusual spans.

Input is either a CSV (columns employee_name, manager_name, optional manager_role) or an inline
list "Manager:reports,Manager:reports". Managers are classified by role from the optional
manager_role column, else from keywords in the manager's name/title. The 5-8 default range and
the per-role ranges are internal heuristics, not published statistics.

Usage:
    python span_of_control_analyzer.py --org-file assets/flawed_org.csv
    python span_of_control_analyzer.py --managers "VP Eng:8,Sales Manager:15" --format json

Exit codes:
    0  every manager within range
    1  at least one span too wide or too narrow
    2  unusable input (missing file, no rows, missing columns, bad inline pair)
"""

import argparse
import csv
import json
import math
import statistics
import sys
from datetime import datetime

RANGES = {
    "engineering": (5, 9), "sales": (6, 10), "support": (8, 15), "executive": (4, 7), "default": (5, 8),
}
KEYWORDS = [
    ("engineering", ["eng", "tech", "cto", "dev"]),
    ("sales", ["sale", "cro", "revenue"]),
    ("support", ["support", "cs ", "service"]),
    ("executive", ["ceo", "coo", "cfo", "vp", "chief", "svp"]),
]


def die(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def role_for(text):
    t = (text or "").lower().strip()
    if t in RANGES:
        return t
    for role, keys in KEYWORDS:
        if any(k in t for k in keys):
            return role
    return "default"


def analyze(counts, roles=None):
    roles = roles or {}
    out = []
    for mgr, n in counts.items():
        role = role_for(roles.get(mgr) or mgr)
        lo, hi = RANGES[role]
        if n < lo:
            status, color = "TOO_NARROW", "YELLOW"
            fix = (f"{mgr} has {n} reports (range {lo}-{hi} for {role}, heuristic): "
                   f"merge with a peer team or add {lo - n} direct report(s) to their scope")
        elif n > hi:
            status = "TOO_WIDE"
            color = "RED" if n > hi * 1.5 else "YELLOW"
            need = math.ceil(n / hi)
            fix = (f"{mgr} has {n} reports (range {lo}-{hi} for {role}, heuristic): "
                   f"split into {need} teams of about {math.ceil(n / need)} by adding {need - 1} lead(s)")
        else:
            status, color, fix = "HEALTHY", "GREEN", None
        out.append({"manager": mgr, "direct_reports": n, "role_type": role, "range": f"{lo}-{hi}",
                    "status": status, "color": color, "fix": fix})
    return out


def read_csv(path):
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fields = [h.strip() for h in (reader.fieldnames or [])]
            if "manager_name" not in fields and "manager" not in fields:
                die(f"{path} needs a manager_name (or manager) column; found: {', '.join(fields) or 'none'}")
            rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        die(f"cannot read {path}: {e}")
    counts, roles, employees = {}, {}, 0
    for r in rows:
        employees += 1
        mgr = r.get("manager_name") or r.get("manager") or ""
        if mgr:
            counts[mgr] = counts.get(mgr, 0) + 1
            roles.setdefault(mgr, r.get("manager_role") or r.get("role") or "")
    if not counts:
        die(f"{path} has no rows with a manager; nothing to analyse")
    return counts, roles, employees


def read_inline(text):
    counts = {}
    for pair in text.split(","):
        pair = pair.strip()
        if not pair:
            continue
        name, sep, num = pair.rpartition(":")
        if not sep or not name.strip() or not num.strip().isdigit() or int(num) < 1:
            die(f"bad pair {pair!r}; expected Manager:reports with reports a whole number >= 1")
        counts[name.strip()] = int(num)
    if not counts:
        die("no manager:reports pairs found")
    return counts


def report(results, employees):
    spans = [r["direct_reports"] for r in results]
    findings = sorted((r for r in results if r["status"] != "HEALTHY"),
                      key=lambda r: (r["color"] != "RED", -abs(r["direct_reports"] - 6.5)))
    healthy = len(results) - len(findings)
    return {
        "analysis_date": datetime.now().strftime("%Y-%m-%d"),
        "employees_read": employees,
        "total_managers": len(results),
        "average_span": round(statistics.mean(spans), 1),
        "median_span": statistics.median(spans),
        "healthy_percentage": round(healthy / len(results) * 100),
        "summary": {"healthy": healthy,
                    "too_narrow": sum(r["status"] == "TOO_NARROW" for r in results),
                    "too_wide": sum(r["status"] == "TOO_WIDE" for r in results)},
        "managers": sorted(results, key=lambda r: -r["direct_reports"]),
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else "FIX",
    }


def print_human(r):
    emp = f", {r['employees_read']} employees" if r["employees_read"] else ""
    print(f"SPAN OF CONTROL -- {r['analysis_date']}  ({r['total_managers']} managers{emp})")
    print(f"Average {r['average_span']}  Median {r['median_span']}  Healthy {r['healthy_percentage']}%")
    print("-" * 70)
    for m in r["managers"]:
        print(f"  [{m['color'][0]}] {m['manager']:<28s} {m['direct_reports']:>3} reports  "
              f"({m['role_type']}, {m['range']})  {m['status']}")
    if r["next_actions"]:
        print("\nNEXT ACTIONS (max 3, worst first)")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    s = r["summary"]
    if r["verdict"] == "PASS":
        print("\nPASS: all spans within range")
    else:
        print(f"\nFIX {s['too_wide'] + s['too_narrow']} manager(s): {s['too_wide']} too wide, {s['too_narrow']} too narrow")


def main():
    p = argparse.ArgumentParser(description="Analyze manager span of control")
    p.add_argument("--org-file", help="CSV with employee_name, manager_name[, manager_role]")
    p.add_argument("--managers", help="Inline: 'Manager1:reports,Manager2:reports'")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()

    if a.org_file:
        counts, roles, employees = read_csv(a.org_file)
    elif a.managers:
        counts, roles, employees = read_inline(a.managers), {}, 0
    else:
        die("provide --org-file or --managers")

    r = report(analyze(counts, roles), employees)
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)
    sys.exit(0 if r["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
