#!/usr/bin/env python3
"""Compare hire / contract / defer scenarios against a multi-quarter demand curve.

Models added capacity quarter by quarter (including ramp), accumulates cost,
and reports unmet demand, cost per delivered hour and the quarter each scenario
first clears demand. All rates, costs and hours come from the input file.

Usage:
    python3 scenario_compare.py --input assets/sample_scenarios.json
    python3 scenario_compare.py assets/flawed_scenarios.json --format json

Exit codes: 0 a scenario clears demand, 1 no scenario clears demand (scope must be cut),
2 unusable input.
"""

import argparse
import json
from typing import Any, Dict, List

from planning_io import InputError, load_json_object, need, need_list, number, run, verdict

# Internal heuristics: monthly productivity multipliers for a new permanent hire.
RAMP_CURVES: Dict[str, List[float]] = {
    "junior": [0.10, 0.25, 0.40, 0.55, 0.70, 0.85, 1.00],
    "mid": [0.15, 0.35, 0.55, 0.75, 0.90, 1.00],
    "senior": [0.25, 0.50, 0.75, 0.90, 1.00],
    "staff": [0.30, 0.55, 0.80, 1.00],
    "principal": [0.30, 0.55, 0.80, 1.00],
}
# Heuristic: contractors ramp faster on scoped work but cap below an insider's output.
CONTRACT_RAMP = [0.50, 0.85, 0.95]
CONTRACT_CEILING = 0.95
# A scenario meeting at least this share of its (post-deferral) demand counts as sufficient.
DEMAND_CLEARED_RATIO = 0.95


def ramp_for_quarter(curve: List[float], months: int, ceiling: float = 1.0) -> float:
    """Average a monthly ramp curve across the three months of one quarter."""
    return sum(min(curve[m], ceiling) if m < len(curve) else ceiling for m in range(months, months + 3)) / 3.0


def read_scenario(raw: Dict[str, Any], i: int, horizon: int) -> Dict[str, Any]:
    """Validate one scenario; every field its type needs must be present."""
    where = f"scenarios[{i}]"
    name = need(raw, "name", where)
    if not isinstance(name, str) or not name.strip():
        raise InputError(f"{where}: 'name' must be a non-empty string")
    where = f"{where} '{name}'"
    kind = str(need(raw, "type", where)).lower()
    if kind not in ("hire", "contract", "defer"):
        raise InputError(f"{where}: type {json.dumps(kind)} not one of hire, contract, defer")
    s: Dict[str, Any] = {"name": name, "type": kind, "start": int(number(raw.get("start_quarter", 0), f"{where} start_quarter", 0, horizon - 1))}
    if kind == "defer":
        s["deferred"] = number(need(raw, "deferred_hours_per_quarter", where), f"{where} deferred_hours_per_quarter", 0, low_open=True)
        return s
    s["count"] = number(need(raw, "count", where), f"{where} count", 0, low_open=True)
    if kind == "hire":
        sen = str(need(raw, "seniority", where)).lower()
        if sen not in RAMP_CURVES:
            raise InputError(f"{where}: seniority {json.dumps(sen)} not one of {', '.join(RAMP_CURVES)}")
        s["seniority"] = sen
        s["annual"] = number(need(raw, "annual_cost_per_head", where), f"{where} annual_cost_per_head", 0, low_open=True)
        s["loading"] = number(need(raw, "loading_multiplier", where), f"{where} loading_multiplier", 1)
        s["recruiting"] = number(need(raw, "recruiting_cost_per_head", where), f"{where} recruiting_cost_per_head", 0)
    else:
        s["rate"] = number(need(raw, "hourly_rate", where), f"{where} hourly_rate", 0, low_open=True)
    return s


def added_hours(s: Dict[str, Any], q: int, hours_per_fte: float) -> float:
    """Incremental delivered hours a scenario adds in quarter q."""
    if q < s["start"] or s["type"] == "defer":
        return 0.0
    months = (q - s["start"]) * 3
    if s["type"] == "hire":
        return s["count"] * hours_per_fte * ramp_for_quarter(RAMP_CURVES[s["seniority"]], months)
    return s["count"] * hours_per_fte * ramp_for_quarter(CONTRACT_RAMP, months, CONTRACT_CEILING)


def cost(s: Dict[str, Any], q: int, hours_per_fte: float) -> float:
    """Cash cost a scenario incurs in quarter q (paid in full from the start quarter, including ramp)."""
    if q < s["start"] or s["type"] == "defer":
        return 0.0
    if s["type"] == "hire":
        c = s["count"] * s["annual"] * s["loading"] / 4.0
        return c + (s["count"] * s["recruiting"] if q == s["start"] else 0.0)
    return s["count"] * hours_per_fte * s["rate"]


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Project every scenario across the horizon, rank them and list findings."""
    raw_demand = need(data, "demand_hours_per_quarter", "input")
    if not isinstance(raw_demand, list) or not raw_demand:
        raise InputError("'demand_hours_per_quarter' must be a non-empty array of numbers")
    demand = [number(x, f"demand_hours_per_quarter[{i}]", 0) for i, x in enumerate(raw_demand)]
    horizon = len(demand)
    if "horizon_quarters" in data and int(number(data["horizon_quarters"], "horizon_quarters", 1)) != horizon:
        raise InputError(f"horizon_quarters ({data['horizon_quarters']}) does not match the {horizon} demand entries")
    baseline = number(need(data, "baseline_effective_hours_per_quarter", "input"), "baseline_effective_hours_per_quarter", 0)
    hours_per_fte = number(need(data, "hours_per_fte_quarter", "input"), "hours_per_fte_quarter", 0, low_open=True)
    scenarios = [read_scenario(r, i, horizon) for i, r in enumerate(need_list(data, "scenarios"))]

    results: List[Dict[str, Any]] = []
    for s in scenarios:
        deferred = s.get("deferred", 0.0)
        quarters, cum_added, cum_cost, cum_unmet, cleared = [], 0.0, 0.0, 0.0, None
        for q in range(horizon):
            add, c = added_hours(s, q, hours_per_fte), cost(s, q, hours_per_fte)
            q_demand = max(demand[q] - deferred, 0.0)
            supply = baseline + add
            unmet = max(q_demand - supply, 0.0)
            cum_added, cum_cost, cum_unmet = cum_added + add, cum_cost + c, cum_unmet + unmet
            if unmet == 0 and cleared is None:
                cleared = q
            quarters.append({"quarter_index": q, "demand_hours": round(q_demand, 1), "supply_hours": round(supply, 1),
                             "added_hours": round(add, 1), "unmet_hours": round(unmet, 1), "cost": round(c)})
        total_demand = sum(max(d - deferred, 0.0) for d in demand)
        results.append({
            "name": s["name"], "type": s["type"], "quarters": quarters,
            "total_added_hours": round(cum_added, 1), "total_cost": round(cum_cost),
            "total_unmet_hours": round(cum_unmet, 1), "scope_deferred_hours": round(deferred * horizon, 1),
            "demand_met_ratio": round((total_demand - cum_unmet) / total_demand, 3) if total_demand else 1.0,
            "cost_per_added_hour": round(cum_cost / cum_added, 2) if cum_added else None,
            "clears_demand_at_quarter": cleared,
        })

    sufficient = [r for r in results if r["demand_met_ratio"] >= DEMAND_CLEARED_RATIO]
    if sufficient:
        best = min(sufficient, key=lambda r: (r["scope_deferred_hours"] > 0, r["total_cost"]))
        rationale = (f"'{best['name']}' meets {best['demand_met_ratio']:.0%} of demand at the lowest total cost "
                     f"({best['total_cost']:,}) among sufficient options"
                     + (f"; it cuts {best['scope_deferred_hours']:.0f}h of scope, which is not delivered work." if best["scope_deferred_hours"] else "."))
    else:
        best = max(results, key=lambda r: r["demand_met_ratio"])
        rationale = (f"No scenario meets {DEMAND_CLEARED_RATIO:.0%} of demand; '{best['name']}' gets closest "
                     f"({best['demand_met_ratio']:.0%}).")

    findings: List[Dict[str, str]] = []
    if not sufficient:
        worst_q = max(range(horizon), key=lambda q: best["quarters"][q]["unmet_hours"])
        wq = best["quarters"][worst_q]
        findings.append({
            "rule": "no-scenario-clears-demand",
            "quote": f"best option '{best['name']}' leaves {best['total_unmet_hours']:.0f}h unmet; "
                     f"Q{worst_q} demand {wq['demand_hours']:.0f}h vs supply {wq['supply_hours']:.0f}h",
            "threshold": f"demand met below {DEMAND_CLEARED_RATIO:.0%} (internal heuristic)",
            "fix": f"Cut or defer at least {best['total_unmet_hours'] / horizon:.0f}h per quarter of scope, "
                   f"or add a scenario with more capacity (try count {max(1, round(wq['unmet_hours'] / hours_per_fte))} more at {hours_per_fte:g}h per FTE-quarter).",
        })
    for r in results:
        if r is best and r["type"] != "defer" and r["clears_demand_at_quarter"] not in (None, 0) and r["demand_met_ratio"] >= DEMAND_CLEARED_RATIO:
            findings.append({
                "rule": "late-relief", "quote": f"'{r['name']}' first clears demand in Q{r['clears_demand_at_quarter']}",
                "threshold": "demand unmet in earlier quarters",
                "fix": f"Bridge Q0-Q{r['clears_demand_at_quarter'] - 1} with a contract or deferral; "
                       f"unmet hours before relief: {sum(q['unmet_hours'] for q in r['quarters'][:r['clears_demand_at_quarter']]):.0f}h.",
            })
    return {
        "horizon_quarters": horizon, "baseline_effective_hours_per_quarter": baseline,
        "hours_per_fte_quarter": hours_per_fte,
        "read": {"scenarios": len(results), "quarters": horizon},
        "scenarios": results,
        "recommendation": {"scenario": best["name"], "rationale": rationale},
        "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
    }


def render_text(r: Dict[str, Any]) -> str:
    """Human-readable report ending in the verdict line."""
    out = ["SCENARIO COMPARISON", "=" * 78,
           f"Read {r['read']['scenarios']} scenarios over {r['horizon_quarters']} quarters | baseline "
           f"{r['baseline_effective_hours_per_quarter']:.0f}h/qtr | {r['hours_per_fte_quarter']:.0f}h per FTE-quarter"]
    for s in r["scenarios"]:
        out += ["", f"{s['name'].upper()}  ({s['type']})",
                f"  {'Qtr':<6}{'Demand':>10}{'Supply':>10}{'Added':>10}{'Unmet':>10}{'Cost':>14}"]
        for q in s["quarters"]:
            out.append(f"  Q{q['quarter_index']:<5}{q['demand_hours']:>10.0f}{q['supply_hours']:>10.0f}"
                       f"{q['added_hours']:>10.0f}{q['unmet_hours']:>10.0f}{q['cost']:>14,}")
        cph = "n/a (no capacity added)" if s["cost_per_added_hour"] is None else f"{s['cost_per_added_hour']:,.2f}/h"
        cl = "never" if s["clears_demand_at_quarter"] is None else f"Q{s['clears_demand_at_quarter']}"
        out.append(f"  -> {s['total_added_hours']:.0f}h added, {s['total_cost']:,} cost, {cph}, demand met "
                   f"{s['demand_met_ratio']:.0%}, clears at {cl}")
    out += ["", "RECOMMENDATION", f"  {r['recommendation']['scenario']}: {r['recommendation']['rationale']}"]
    if r["findings"]:
        out += ["", "FINDINGS"]
        for f in r["findings"]:
            out += [f"  [{f['rule']}] {f['quote']}", f"      rule: {f['threshold']}", f"      fix: {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", verdict(len(r["findings"]))]
    return "\n".join(out)


def main() -> int:
    """Parse arguments, run the comparison, print the report, return the exit code."""
    p = argparse.ArgumentParser(description="Compare hire / contract / defer staffing scenarios over a planning horizon.")
    p.add_argument("path", nargs="?", help="scenarios JSON file (positional form of --input)")
    p.add_argument("--input", help="scenarios JSON file (see assets/sample_scenarios.json)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.path
    if not path:
        raise InputError("no input file; pass a scenarios JSON path or --input")
    result = analyse(load_json_object(path))
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    run(main)
