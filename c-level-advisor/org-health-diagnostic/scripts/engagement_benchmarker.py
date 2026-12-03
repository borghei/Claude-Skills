#!/usr/bin/env python3
"""Engagement Benchmarker - compare people metrics with reference bands.

Metrics: eNPS, annual attrition, time to fill, internal promotion rate. Supply any subset
(at least one); metrics you omit are reported as not provided, never scored.

IMPORTANT: the bands below are internal rules of thumb (heuristics) used to sort values into
GREEN / YELLOW / RED. They are NOT published industry statistics. Replace them with your own
survey vendor or HR-benchmark data for board use.

Usage:
    python engagement_benchmarker.py --enps -5 --attrition 28 --time-to-fill 90 --promotion-rate 10 --industry saas
    python engagement_benchmarker.py --input assets/flawed_metrics.json --format json

Exit codes:
    0  every supplied metric GREEN
    1  at least one metric YELLOW or RED
    2  unusable input (no metrics, non-numeric / out-of-range value, unreadable file)
"""

import argparse
import json
import math
import sys
from datetime import datetime

# green / yellow are the cut-offs (inclusive). reference = heuristic midpoint.
BANDS = {
    "saas": ("SaaS / Technology", {
        "enps": (20, 30, 0), "attrition": (15, 10, 20), "time_to_fill": (45, 35, 75), "promotion_rate": (25, 30, 15)}),
    "fintech": ("Fintech", {
        "enps": (18, 25, -5), "attrition": (18, 12, 25), "time_to_fill": (55, 40, 85), "promotion_rate": (22, 28, 12)}),
    "enterprise": ("Enterprise Software", {
        "enps": (15, 25, -5), "attrition": (12, 8, 18), "time_to_fill": (50, 40, 80), "promotion_rate": (20, 28, 12)}),
    "startup": ("Startup (Early Stage)", {
        "enps": (25, 35, 5), "attrition": (20, 12, 30), "time_to_fill": (40, 30, 70), "promotion_rate": (20, 30, 10)}),
}
META = {
    "enps": ("eNPS", "score", True, -100, 100),
    "attrition": ("Annual attrition", "% annual", False, 0, 100),
    "time_to_fill": ("Time to fill", "days", False, 0, 1000),
    "promotion_rate": ("Internal promotion rate", "% internal", True, 0, 100),
}
# Concrete levers per metric (what to do), applied together with the numeric gap
LEVERS = {
    "enps": "run stay interviews with your top performers and fix the top 3 survey themes",
    "attrition": "list the 10 highest-risk people, compare their pay to market data, start retention talks this week",
    "time_to_fill": "cut the interview loop to at most 4 stages and set a 5-day feedback SLA per stage",
    "promotion_rate": "publish the career ladder and run a promotion-readiness review for every IC",
}


def die(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def benchmark(values, industry):
    name, bands = BANDS[industry]
    rows = []
    for key in META:
        if key not in values:
            continue
        label, unit, higher, _, _ = META[key]
        ref, green, yellow = bands[key]
        v = values[key]
        if higher:
            status = "GREEN" if v >= green else "YELLOW" if v >= yellow else "RED"
            gap = round(green - v, 1)
            target = f">= {green}"
        else:
            status = "GREEN" if v <= green else "YELLOW" if v <= yellow else "RED"
            gap = round(v - green, 1)
            target = f"<= {green}"
        fix = None
        if status != "GREEN":
            fix = (f"{label} is {v} {unit}; target {target} ({gap} away). To move: {LEVERS[key]}")
        rows.append({
            "metric": key, "label": label, "input": v, "unit": unit,
            "reference": ref, "green_threshold": target,
            "rule": f"RED beyond {yellow}, GREEN {target} (internal heuristic, {name})",
            "status": status, "gap_to_green": gap if status != "GREEN" else 0, "fix": fix,
        })
    order = {"RED": 0, "YELLOW": 1, "GREEN": 2}
    findings = sorted((r for r in rows if r["status"] != "GREEN"), key=lambda r: (order[r["status"]], -r["gap_to_green"]))
    red = sum(r["status"] == "RED" for r in rows)
    yellow = sum(r["status"] == "YELLOW" for r in rows)
    overall = "CRITICAL" if red >= 2 else "AT RISK" if red else "NEEDS ATTENTION" if yellow else "HEALTHY"
    return {
        "benchmark_date": datetime.now().strftime("%Y-%m-%d"),
        "industry": name,
        "bands_source": "internal heuristic, not published statistics",
        "metrics_read": len(rows),
        "metrics_not_provided": [k for k in META if k not in values],
        "overall_status": overall,
        "metrics": rows,
        "summary": {"green": len(rows) - red - yellow, "yellow": yellow, "red": red},
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else "FIX",
    }


def print_human(r):
    print(f"ENGAGEMENT BENCHMARK -- {r['industry']} -- {r['benchmark_date']}")
    print(f"Metrics read: {r['metrics_read']}/4   Overall: {r['overall_status']}   (bands: {r['bands_source']})")
    print("-" * 70)
    for m in r["metrics"]:
        print(f"  [{m['status'][0]}] {m['label']:<24s} {m['input']:>6} {m['unit']:<11s} target {m['green_threshold']}")
    if r["metrics_not_provided"]:
        print(f"\nNot provided (not scored): {', '.join(r['metrics_not_provided'])}")
    if r["next_actions"]:
        print("\nNEXT ACTIONS (max 3, worst first)")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    s = r["summary"]
    if r["verdict"] == "PASS":
        print("\nPASS: every supplied metric is GREEN")
    else:
        print(f"\nFIX {s['red'] + s['yellow']} metric(s): {s['red']} RED, {s['yellow']} YELLOW")


def load_input(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        die(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        die(f"{path} must be a JSON object with keys like enps, attrition, time_to_fill, promotion_rate, industry")
    return data


def main():
    p = argparse.ArgumentParser(description="Compare people metrics with heuristic reference bands")
    p.add_argument("--input", help='JSON file: {"industry": "saas", "enps": 15, "attrition": 18, ...}')
    p.add_argument("--enps", type=float, help="Employee NPS (-100..100)")
    p.add_argument("--attrition", type=float, help="Annual attrition rate (%%)")
    p.add_argument("--time-to-fill", type=float, help="Average days to fill a position")
    p.add_argument("--promotion-rate", type=float, help="Internal promotion rate (%%)")
    p.add_argument("--industry", default=None, help="saas | fintech | enterprise | startup (default saas)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()

    if a.input:
        data = load_input(a.input)
        industry = data.get("industry", a.industry or "saas")
        raw = {k: data[k] for k in META if k in data}
    else:
        industry = a.industry or "saas"
        raw = {k: v for k, v in {"enps": a.enps, "attrition": a.attrition,
                                 "time_to_fill": a.time_to_fill, "promotion_rate": a.promotion_rate}.items() if v is not None}
    if industry not in BANDS:
        die(f"industry must be one of {', '.join(BANDS)} (got {industry!r})")
    values = {}
    for k, v in raw.items():
        lo, hi = META[k][3], META[k][4]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < lo or v > hi:
            die(f"{k} must be a number between {lo} and {hi} (got {v!r})")
        values[k] = float(v)
    if not values:
        die("no metrics provided; pass at least one of --enps, --attrition, --time-to-fill, --promotion-rate (or --input)")

    r = benchmark(values, industry)
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)
    sys.exit(0 if r["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
