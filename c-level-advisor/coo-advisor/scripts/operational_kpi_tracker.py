#!/usr/bin/env python3
"""
Operational KPI Tracker - check operational KPIs against the targets you supply.

Reads actual, target and optional history per metric (efficiency, quality,
scalability). Reports which metrics miss target, which are trending the wrong
way, what was missing, and a concrete value to reach. No invented scores.

Usage:
    python3 operational_kpi_tracker.py assets/sample_kpis.json
    python3 operational_kpi_tracker.py --input kpis.json --format json

Exit codes: 0 all metrics on target, 1 findings, 2 unusable input.
"""

import argparse
import sys

from ops_common import BadInput, build_parser, is_num, run

CATEGORIES = {
    "efficiency": ["cycle_time", "first_time_completion", "cost_per_transaction", "automation_rate"],
    "quality": ["error_rate", "rework_pct", "customer_satisfaction", "sla_compliance"],
    "scalability": ["volume_growth_handling", "cost_per_unit_trend", "capacity_utilization", "bottleneck_count"],
}
DIRECTIONS = {
    "cycle_time": "lower", "first_time_completion": "higher", "cost_per_transaction": "lower",
    "automation_rate": "higher", "error_rate": "lower", "rework_pct": "lower",
    "customer_satisfaction": "higher", "sla_compliance": "higher",
    "volume_growth_handling": "higher", "cost_per_unit_trend": "lower",
    "capacity_utilization": "lower", "bottleneck_count": "lower",
}
# Internal heuristics (not external benchmarks).
MISS_TOLERANCE = 0.10   # a metric more than 10% on the wrong side of target is a finding
TREND_CHANGE = 0.05     # first-to-last history change above 5% counts as a trend


def trend(history, direction):
    nums = [h for h in history if is_num(h)]
    if len(nums) < 2 or nums[0] == 0:
        return "insufficient_data"
    change = (nums[-1] - nums[0]) / abs(nums[0])
    if abs(change) <= TREND_CHANGE:
        return "stable"
    better = change > 0 if direction == "higher" else change < 0
    return "improving" if better else "worsening"


def fmt(v):
    return f"{v:g}"


def analyze(data):
    kpis = data.get("kpis")
    if not isinstance(kpis, dict) or not kpis:
        raise BadInput('no "kpis" object found; expected {"kpis": {"efficiency": {"cycle_time": {"actual": .., "target": ..}}}}')
    known = {m for ms in CATEGORIES.values() for m in ms}
    metrics, missing, unrecognized, findings, warnings = [], [], [], [], []

    for cat, body in kpis.items():
        if cat not in CATEGORIES:
            unrecognized.append(cat)
            continue
        if not isinstance(body, dict):
            unrecognized.append(cat)
            continue
        for name, info in body.items():
            if name not in known:
                unrecognized.append(f"{cat}.{name}")
    for cat, names in CATEGORIES.items():
        body = kpis.get(cat) if isinstance(kpis.get(cat), dict) else {}
        for name in names:
            info = body.get(name)
            if not isinstance(info, dict):
                missing.append(f"{cat}.{name}: not provided")
                continue
            actual, target = info.get("actual"), info.get("target")
            if not is_num(actual) or not is_num(target):
                missing.append(f"{cat}.{name}: needs numeric actual and target (got actual={actual!r}, target={target!r})")
                continue
            if target == 0:
                raise BadInput(f"{cat}.{name}: target is 0, which cannot be used to measure a gap; supply a non-zero target")
            d = DIRECTIONS[name]
            hist_raw = info.get("history")
            if isinstance(hist_raw, list):
                bad = [h for h in hist_raw if not is_num(h)]
                if bad:
                    warnings.append(f"{cat}.{name}: history has non-numeric entries {bad!r}; they were ignored")
            elif hist_raw is not None:
                warnings.append(f"{cat}.{name}: history must be a list of numbers; ignored")
            tr = trend(info.get("history", []), d) if isinstance(info.get("history"), list) else "no_history"
            if d == "lower":
                off = actual > target * (1 + MISS_TOLERANCE) if target > 0 else actual > 0
            else:
                off = actual < target * (1 - MISS_TOLERANCE)
            met = (actual <= target) if d == "lower" else (actual >= target)
            m = {"category": cat, "metric": name, "actual": actual, "target": target,
                 "direction": f"{d}_is_better", "on_target": met, "trend": tr}
            metrics.append(m)
            if off:
                pct = abs(actual - target) / abs(target) * 100 if target else None
                verb = "reduce" if d == "lower" else "raise"
                sign = "<=" if d == "lower" else ">="
                findings.append({
                    "metric": f"{cat}.{name}",
                    "rule": f"misses target by more than {MISS_TOLERANCE:.0%} (internal heuristic)",
                    "quote": f"actual={fmt(actual)}, target={fmt(target)}" + (f" ({pct:.0f}% off)" if pct is not None else ""),
                    "fix": f"{verb} {name} from {fmt(actual)} to {sign} {fmt(target)}",
                    "gap_pct": round(pct, 1) if pct is not None else None,
                })
            elif tr == "worsening":
                hist = [h for h in info["history"] if is_num(h)]
                findings.append({
                    "metric": f"{cat}.{name}",
                    "rule": f"worsening trend above {TREND_CHANGE:.0%} first-to-last (internal heuristic)",
                    "quote": f"history={[fmt(h) for h in hist]}, target={fmt(target)}",
                    "fix": f"find the cause of the drift in {name} now; it is on target at {fmt(actual)} but moving away from {fmt(target)}",
                    "gap_pct": None,
                })
    if not metrics:
        raise BadInput("no recognised KPI had a numeric actual and target; known metrics: " + ", ".join(sorted(known)))

    findings.sort(key=lambda f: -(f["gap_pct"] if f["gap_pct"] is not None else 0))
    actions = [f"{f['fix']}" for f in findings[:3]]
    verdict = "PASS: all scored metrics are on target" if not findings else f"FIX {len(findings)} issues"
    return {
        "verdict": verdict,
        "organization": data.get("organization"),
        "read": {"metrics_scored": len(metrics), "not_scored": len(missing), "unrecognized_keys": unrecognized},
        "not_scored": missing,
        "warnings": warnings,
        "metrics": metrics,
        "findings": findings,
        "next_actions": actions,
    }


def render(r):
    lines = [f"OPERATIONAL KPI CHECK  {r['organization'] or ''}".rstrip(),
             f"Read: {r['read']['metrics_scored']} metrics scored, {r['read']['not_scored']} not scored"]
    if r["read"]["unrecognized_keys"]:
        lines.append("Ignored unrecognised keys: " + ", ".join(r["read"]["unrecognized_keys"]))
    lines.append("")
    for m in r["metrics"]:
        mark = "ok  " if m["on_target"] else "MISS"
        lines.append(f"  [{mark}] {m['category']}.{m['metric']}: {fmt(m['actual'])} vs target {fmt(m['target'])} ({m['trend']})")
    if r["warnings"]:
        lines += ["", "WARNINGS"] + [f"  - {x}" for x in r["warnings"]]
    if r["not_scored"]:
        lines += ["", "NOT SCORED (missing data, not counted as zero)"] + [f"  - {x}" for x in r["not_scored"]]
    if r["findings"]:
        lines += ["", "FINDINGS"]
        for i, f in enumerate(r["findings"], 1):
            lines += [f"  {i}. {f['metric']}: {f['quote']}", f"     rule: {f['rule']}", f"     fix: {f['fix']}"]
        lines += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    lines += ["", r["verdict"]]
    return "\n".join(lines)


def main():
    p: argparse.ArgumentParser = build_parser("Check operational KPIs against supplied targets", "JSON file with kpis, targets and optional history")
    sys.exit(run(p.parse_args(), analyze, render))


if __name__ == "__main__":
    main()
