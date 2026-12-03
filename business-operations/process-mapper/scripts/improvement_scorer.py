#!/usr/bin/env python3
"""Score and sequence process-improvement opportunities into a prioritised backlog.

Only touch-time savings are costed as labour; lead-time (wait) reductions are
tracked separately because removing a queue frees no one's hours. Benefit is
discounted by confidence and delivery risk, payback is computed against
implementation cost, and dependencies are checked for sequencing.

Input needs 'hourly_cost' (your loaded labour rate; no default is assumed) and
'opportunities', each with name, type, touch_minutes_saved_per_unit,
units_per_month, effort_days, confidence and risk.

Usage:
    python3 improvement_scorer.py assets/sample_opportunities.json
    python3 improvement_scorer.py --input assets/sample_opportunities.json --format json

Exit codes: 0 no findings, 1 findings (notes, DROP items, sequencing), 2 unusable input.
"""

import argparse
import os
import sys
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (InputError, build_parser, finding, md_table, num, print_findings,  # noqa: E402
                    run, text)

# Internal heuristics of this skill, not published benchmarks.
CONFIDENCE_FACTOR = {"high": 1.00, "medium": 0.75, "low": 0.50}
RISK_FACTOR = {"low": 1.00, "medium": 0.85, "high": 0.65}
TYPE_RANK = {"eliminate": 1, "consolidate": 2, "parallelise": 3, "standardise": 4, "automate": 5}
TIER_NOW_MONTHS, TIER_NEXT_MONTHS, TIER_LATER_MONTHS = 3.0, 6.0, 12.0
PROJECT_EFFORT_DAYS = 20.0
TIER_ORDER = {"NOW": 0, "NEXT": 1, "LATER": 2, "DROP": 3}


def score_opportunity(opp: Any, i: int, hourly: float) -> Dict[str, Any]:
    """Savings, payback, tier and notes for one opportunity."""
    if not isinstance(opp, dict):
        raise InputError(f"opportunities[{i}] must be an object")
    name = text(opp, "name", f"opportunities[{i}]")
    label = f"opportunity '{name}'"
    touch = num(opp, "touch_minutes_saved_per_unit", label)
    lead = num(opp, "lead_minutes_saved_per_unit", label, required=False)
    units = num(opp, "units_per_month", label)
    effort = num(opp, "effort_days", label)
    cycle_year = num(opp, "annual_cycle_time_value", label, required=False) or 0.0
    recurring = num(opp, "recurring_monthly_cost", label, required=False) or 0.0
    if lead is not None and lead < touch:
        raise InputError(f"{label} saves more touch time than lead time; "
                         "lead_minutes_saved_per_unit must include the touch time saved")
    kind = text(opp, "type", label).lower()
    if kind not in TYPE_RANK:
        raise InputError(f"{label} has type '{kind}'; expected one of {sorted(TYPE_RANK)}")
    conf = text(opp, "confidence", label).lower()
    risk = text(opp, "risk", label).lower()
    if conf not in CONFIDENCE_FACTOR:
        raise InputError(f"{label} has confidence '{conf}'; expected high/medium/low")
    if risk not in RISK_FACTOR:
        raise InputError(f"{label} has risk '{risk}'; expected high/medium/low")
    deps = opp.get("dependencies", [])
    if not isinstance(deps, list):
        raise InputError(f"{label} 'dependencies' must be a list of opportunity names")

    hours = touch * units / 60.0
    labour = hours * hourly
    gross = labour + cycle_year / 12.0
    adjusted = gross * CONFIDENCE_FACTOR[conf] * RISK_FACTOR[risk]
    impl = effort * 8 * hourly
    net = adjusted - recurring
    if net <= 0:
        payback, tier = None, "DROP"
    else:
        payback = impl / net
        if effort > PROJECT_EFFORT_DAYS:
            tier = "LATER"
        elif payback <= TIER_NOW_MONTHS:
            tier = "NOW"
        elif payback <= TIER_NEXT_MONTHS:
            tier = "NEXT"
        elif payback <= TIER_LATER_MONTHS:
            tier = "LATER"
        else:
            tier = "DROP"

    notes: List[Dict[str, str]] = []
    if kind == "automate" and str(opp.get("targets_value_type", "")).lower() == "non_value_added":
        notes.append({"rule": "automating-waste",
                      "quote": f"type automate on a non_value_added step, saving {touch:.0f} min/unit",
                      "fix": "Eliminate the step first; automate only what survives."})
    if effort > PROJECT_EFFORT_DAYS:
        notes.append({"rule": "project-size",
                      "quote": f"effort_days {effort:.0f} (threshold {PROJECT_EFFORT_DAYS:.0f}, heuristic)",
                      "fix": "Split into deliverables of 20 days or less and score each separately."})
    if conf == "low":
        notes.append({"rule": "low-confidence", "quote": "confidence low",
                      "fix": "Time the current step for two weeks, then re-score with measured minutes."})
    if risk == "high" and opp.get("reversible") is False:
        notes.append({"rule": "irreversible-high-risk", "quote": "risk high, reversible false",
                      "fix": "Pilot on one segment or customer group before rolling out."})
    if lead and touch == 0 and cycle_year == 0:
        notes.append({"rule": "lead-time-only",
                      "quote": f"saves {lead:.0f} min of lead time, 0 labour minutes, no annual_cycle_time_value",
                      "fix": "Put a money value on the faster cycle (annual_cycle_time_value) or justify it on "
                             "customer experience; the payback shown ignores it."})
    drop_fix = None
    if tier == "DROP":
        if net <= 0:
            drop_fix = (f"Net saving is {net:,.0f}/month after the {recurring:,.0f} recurring cost; "
                        "raise units or minutes saved, or cut the recurring cost, or drop it.")
        else:
            max_days = net * TIER_LATER_MONTHS / (8 * hourly)
            drop_fix = (f"Payback {payback:.1f} months exceeds {TIER_LATER_MONTHS:.0f}; "
                        f"cut effort from {effort:.0f} to {max_days:.1f} days or drop it.")
    return {
        "name": name, "type": kind, "type_rank": TYPE_RANK[kind],
        "touch_minutes_saved_per_unit": touch, "lead_minutes_saved_per_unit": lead,
        "units_per_month": units, "hours_saved_per_month": round(hours, 1),
        "monthly_labour_saving": round(labour), "monthly_cycle_time_value": round(cycle_year / 12.0),
        "adjusted_monthly_saving": round(adjusted), "recurring_monthly_cost": round(recurring),
        "net_monthly_saving": round(net), "annual_net_saving": round(net * 12),
        "effort_days": effort, "implementation_cost": round(impl),
        "payback_months": round(payback, 1) if payback is not None else None,
        "confidence": conf, "risk": risk, "tier": tier, "dependencies": deps,
        "notes": notes, "drop_fix": drop_fix,
    }


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Score every opportunity, order the backlog and check sequencing."""
    opps = data.get("opportunities")
    if not isinstance(opps, list) or not opps:
        raise InputError("input needs a non-empty 'opportunities' array")
    hourly = num(data, "hourly_cost", "input")
    if hourly <= 0:
        raise InputError("'hourly_cost' must be greater than zero")
    scored = [score_opportunity(o, i, hourly) for i, o in enumerate(opps)]
    names = [s["name"] for s in scored]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise InputError(f"opportunity names must be unique; repeated: {', '.join(dup)}")
    scored.sort(key=lambda s: (TIER_ORDER[s["tier"]],
                               s["payback_months"] if s["payback_months"] is not None else 9999,
                               s["type_rank"]))
    by_name = {s["name"]: s for s in scored}

    f: List[Dict[str, Any]] = []
    for s in scored:
        for n in s["notes"]:
            f.append(finding(n["rule"], f"'{s['name']}': {n['quote']}", n["fix"], abs(s["annual_net_saving"]) / 10))
        if s["drop_fix"]:
            f.append(finding("drop",
                             f"'{s['name']}': tier DROP, payback "
                             f"{'never' if s['payback_months'] is None else str(s['payback_months']) + ' months'} "
                             f"(DROP above {TIER_LATER_MONTHS:.0f} months, heuristic)",
                             s["drop_fix"], 1))
        for dep in s["dependencies"]:
            t = by_name.get(dep)
            if t is None:
                f.append(finding("missing-dependency", f"'{s['name']}' depends on '{dep}', not in this backlog",
                                 f"Add '{dep}' to the opportunities list or remove the dependency.", 50))
            elif TIER_ORDER[t["tier"]] > TIER_ORDER[s["tier"]]:
                f.append(finding("sequencing",
                                 f"'{s['name']}' is {s['tier']} but depends on '{dep}' which is {t['tier']}",
                                 f"Promote '{dep}' to {s['tier']} or demote '{s['name']}' to {t['tier']}.",
                                 abs(s["annual_net_saving"]) / 5))

    counts: Dict[str, int] = {}
    for s in scored:
        counts[s["tier"]] = counts.get(s["tier"], 0) + 1
    committed = [s for s in scored if s["tier"] in ("NOW", "NEXT")]
    table = md_table(
        ["Tier", "Opportunity", "Type", "Annual net saving", "Lead min/unit", "Effort days", "Payback"],
        [[s["tier"], s["name"], s["type"], f"{s['annual_net_saving']:,}",
          "n/a" if s["lead_minutes_saved_per_unit"] is None else f"{s['lead_minutes_saved_per_unit']:.0f}",
          f"{s['effort_days']:.0f}",
          "never" if s["payback_months"] is None else f"{s['payback_months']:.1f} mo"] for s in scored])
    return {
        "process_name": data.get("process_name") or "unnamed process",
        "read": {"opportunities": len(scored), "hourly_cost": hourly},
        "opportunities": scored, "tier_counts": counts,
        "portfolio": {
            "annual_saving_now_and_next": round(sum(s["annual_net_saving"] for s in committed)),
            "effort_days_now_and_next": round(sum(s["effort_days"] for s in committed), 1),
            "lead_minutes_removed_now_and_next": round(
                sum(s["lead_minutes_saved_per_unit"] or 0 for s in committed), 1),
        },
        "artifact": table, "findings": f,
    }


def render(r: Dict[str, Any]) -> None:
    """Print markdown backlog, findings and verdict."""
    print(f"# Improvement backlog: {r['process_name']}")
    print(f"Read {r['read']['opportunities']} opportunities at hourly cost {r['read']['hourly_cost']:,.0f} (from your input).\n")
    print(r["artifact"])
    print("\nAnnual = labour plus supplied cycle-time value, discounted by confidence and risk factors "
          "(heuristic: high 1.0 / medium 0.75 / low 0.5; risk low 1.0 / medium 0.85 / high 0.65). "
          "Lead min/unit is elapsed time removed and carries no labour saving.")
    p = r["portfolio"]
    print(f"\nNOW + NEXT: {p['annual_saving_now_and_next']:,} annual saving for "
          f"{p['effort_days_now_and_next']:.0f} days of effort, "
          f"{p['lead_minutes_removed_now_and_next']:.0f} min of lead time removed per unit")
    print_findings(r["findings"])


def main() -> int:
    """Parse arguments and run."""
    args: argparse.Namespace = build_parser("Score and sequence process-improvement opportunities into a backlog.",
                        "sample_opportunities.json").parse_args()
    return run(analyse, render, args)


if __name__ == "__main__":
    sys.exit(main())
