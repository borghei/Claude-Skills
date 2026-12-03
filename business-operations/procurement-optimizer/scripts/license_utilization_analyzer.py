#!/usr/bin/env python3
"""Analyse SaaS license utilisation and quantify wasted seat spend.

Usage:
    python3 license_utilization_analyzer.py assets/sample_spend.json
    python3 license_utilization_analyzer.py --input spend.json [--min-utilization 0.70]
                                            [--format text|json]

Input JSON: {"currency": "USD", "headcount": 420, "tools": [
    {"name": "...", "category": "crm", "annual_cost": 288000,
     "seats_purchased": 240, "seats_assigned": 231, "seats_active_30d": 198,
     "criticality": "critical"}]}
Required per tool: name, category, annual_cost, seats_purchased, seats_active_30d.
Optional: seats_assigned (adoption check skipped when absent), criticality.

Exit codes: 0 every tool at or above its benchmark, 1 at least one tool below it,
2 unusable input (message on stderr).
"""

import argparse
import json
import sys
from collections import defaultdict
from typing import Any, Dict

from procurement_common import (InputError, add_input_args, benchmark_for, currency,
                                load_inventory, recommended_seats, resolve_input,
                                wanted_format)

REQUIRED = ["category", "annual_cost", "seats_purchased", "seats_active_30d"]


def analyse_tool(tool: Dict[str, Any], override: float) -> Dict[str, Any]:
    name = tool["name"]
    category = tool["category"].strip().lower()
    cost = float(tool["annual_cost"])
    purchased = int(tool["seats_purchased"])
    active = int(tool["seats_active_30d"])
    assigned = int(tool["seats_assigned"]) if tool.get("seats_assigned") is not None else None
    active_ratio = active / purchased
    assigned_ratio = assigned / purchased if assigned is not None else None
    adoption = (active / assigned) if assigned else None

    bm = benchmark_for(category, override)
    benchmark = bm["value"]
    cost_per_seat = cost / purchased
    recommended = recommended_seats(active, purchased)
    reclaimable = purchased - recommended
    waste = round(reclaimable * cost_per_seat, 2)

    if active_ratio >= benchmark:
        verdict = "healthy"
        action = "No seat action. Renegotiate on price, not volume."
    elif adoption is not None and adoption < 0.5 and assigned_ratio > 0.7:
        verdict = "adoption failure"
        action = (f"{assigned} seats assigned but only {active} active. Fix adoption or cut "
                  f"deep (to ~{recommended} seats); reducing seats alone leaves the same "
                  "people not using it.")
    elif active_ratio < benchmark * 0.5:
        verdict = "severely over-licensed"
        action = (f"Cut from {purchased} to ~{recommended} seats at renewal and decide "
                  "whether the tool should survive at all.")
    else:
        verdict = "over-licensed"
        action = f"Cut from {purchased} to ~{recommended} seats at renewal."

    return {
        "name": name, "category": category,
        "criticality": tool.get("criticality") or "not stated",
        "annual_cost": round(cost, 2), "cost_per_seat": round(cost_per_seat, 2),
        "seats_purchased": purchased, "seats_assigned": assigned,
        "seats_active_30d": active,
        "assigned_utilization": round(assigned_ratio, 3) if assigned_ratio is not None else None,
        "active_utilization": round(active_ratio, 3),
        "adoption_of_assigned": round(adoption, 3) if adoption is not None else None,
        "benchmark": benchmark, "benchmark_source": bm["source"],
        "verdict": verdict, "recommended_seats": recommended,
        "reclaimable_seats": reclaimable if verdict != "healthy" else 0,
        "annual_waste": waste if verdict != "healthy" else 0.0,
        "action": action,
    }


def analyse(payload: Dict[str, Any], override: float) -> Dict[str, Any]:
    results = [analyse_tool(t, override) for t in payload["tools"]]
    results.sort(key=lambda r: (-r["annual_waste"], r["name"]))
    total_spend = sum(r["annual_cost"] for r in results)
    total_waste = sum(r["annual_waste"] for r in results)
    by_category: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"spend": 0.0, "waste": 0.0, "tools": 0})
    for r in results:
        b = by_category[r["category"]]
        b["spend"] += r["annual_cost"]
        b["waste"] += r["annual_waste"]
        b["tools"] += 1
    headcount = payload.get("headcount")
    flagged = [r for r in results if r["verdict"] != "healthy"]
    return {
        "currency": currency(payload),
        "tool_count": len(results),
        "tools_without_assigned_count": sum(1 for r in results if r["seats_assigned"] is None),
        "total_annual_spend": round(total_spend, 2),
        "total_annual_waste": round(total_waste, 2),
        "waste_pct_of_spend": round(100.0 * total_waste / total_spend, 1) if total_spend else 0.0,
        "spend_per_head": round(total_spend / headcount, 2) if headcount else None,
        "by_category": {
            k: {"spend": round(v["spend"], 2), "waste": round(v["waste"], 2),
                "tools": int(v["tools"]),
                "waste_pct": round(100.0 * v["waste"] / v["spend"], 1) if v["spend"] else 0.0}
            for k, v in sorted(by_category.items(), key=lambda kv: -kv[1]["spend"])},
        "tools": results,
        "findings": len(flagged),
        "next_actions": [f"{r['name']}: {r['action']} (reclaimable {r['annual_waste']:,.0f})"
                         for r in flagged[:3]],
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return
    cur = result["currency"]
    print(f"Read {result['tool_count']} tools; {result['tools_without_assigned_count']} "
          "without seats_assigned (adoption check skipped for those).")
    print(f"  total spend  {cur} {result['total_annual_spend']:,.0f}")
    print(f"  reclaimable  {cur} {result['total_annual_waste']:,.0f} "
          f"({result['waste_pct_of_spend']}% of spend)")
    if result["spend_per_head"] is not None:
        print(f"  spend/head   {cur} {result['spend_per_head']:,.0f}")
    print("\nBy category:")
    for cat, v in result["by_category"].items():
        print(f"  {cat:<20} spend {v['spend']:>10,.0f}  waste {v['waste']:>9,.0f} "
              f"({v['waste_pct']}%)  {v['tools']} tool(s)")
    print("\nPer tool (sorted by reclaimable spend):")
    for t in result["tools"]:
        print(f"  {t['name']} [{t['category']}, {t['criticality']}] -> {t['verdict'].upper()}")
        print(f"    seats {t['seats_purchased']} purchased / "
              f"{t['seats_assigned'] if t['seats_assigned'] is not None else 'n/a'} assigned "
              f"/ {t['seats_active_30d']} active")
        print(f"    active utilisation {t['active_utilization']:.0%} vs benchmark "
              f"{t['benchmark']:.0%} [{t['benchmark_source']}]")
        print(f"    {t['annual_cost']:,.0f}/yr at {t['cost_per_seat']:,.0f}/seat; "
              f"reclaimable {t['annual_waste']:,.0f} ({t['reclaimable_seats']} seats)")
        print(f"    Fix: {t['action']}")
    if result["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    n = result["findings"]
    if n:
        print(f"\nFIX {n} tool(s) below benchmark: {cur} {result['total_annual_waste']:,.0f} "
              "reclaimable")
    else:
        print(f"\nPASS: all {result['tool_count']} tools at or above their benchmark")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyse SaaS license utilisation and quantify wasted seat spend. "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    add_input_args(parser)
    parser.add_argument("--min-utilization", type=float, default=0.0,
                        help="Override the per-category utilisation benchmark, e.g. 0.70. "
                             "Default 0 uses the built-in category heuristics.")
    args = parser.parse_args()
    try:
        if args.min_utilization and not 0.0 < args.min_utilization <= 1.0:
            raise InputError("--min-utilization must be between 0 and 1")
        payload = load_inventory(resolve_input(args), REQUIRED)
        result = analyse(payload, args.min_utilization)
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    output(result, wanted_format(args))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
