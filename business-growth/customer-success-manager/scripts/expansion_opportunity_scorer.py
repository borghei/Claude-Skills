#!/usr/bin/env python3
"""
Expansion Opportunity Scorer

Finds seat, tier, module and department expansion opportunities from the
contract, product_usage and departments fields of each customer, and ranks
them by estimated revenue per unit of effort.

Revenue figures are internal heuristics (a fraction of current ARR, or a tier
price multiplier), NOT quotes or forecasts. Replace the constants with your
price list before using the numbers in a plan. Fields that are missing are
reported as missing and the opportunity is skipped, never guessed. A customer
whose adopted modules average under 30% usage is "not expansion-ready": the
tool reports an enablement finding instead of sales plays.

Usage:
    python3 expansion_opportunity_scorer.py customers.json
    python3 expansion_opportunity_scorer.py customers.json --format json

Exit codes: 0 nothing to act on, 1 opportunities / readiness findings / unscored, 2 unusable input.
"""

import argparse
import json
import sys
from typing import Any, Dict, List

from cs_common import Section, add_standard_args, die, ident, load_customers, money, parse_args, top_number

TIER_UPLIFT = {"starter": 1.0, "professional": 1.8, "enterprise": 3.0, "enterprise_plus": 4.5}
MODULE_FRACTION = {"analytics_module": 0.15, "integrations_module": 0.12, "api_access": 0.10,
                   "advanced_reporting": 0.18, "security_module": 0.20, "automation_module": 0.15,
                   "collaboration_module": 0.10, "data_export": 0.08, "custom_workflows": 0.22,
                   "sso_module": 0.08, "audit_module": 0.10}
SEAT_GROWTH = {"enterprise": 0.25, "mid-market": 0.20, "smb": 0.15}
SEAT_UTILISATION_TRIGGER = 0.90
READY_MIN_USAGE = 30.0
EFFORT_COST = {"low": 1.0, "medium": 2.0, "high": 3.0}
NOTE = "Revenue figures are heuristics (share of current ARR / tier multiplier), not quotes."


def opp(category: str, revenue: float, effort: str, evidence: str, fix: str) -> Dict[str, Any]:
    return {"category": category, "estimated_revenue": round(revenue), "effort": effort,
            "priority_value": round(revenue / EFFORT_COST[effort]), "evidence": evidence, "fix": fix}


def analyse(customer: Dict[str, Any], index: int) -> Dict[str, Any]:
    cid, name = ident(customer, index)
    invalid: List[str] = []
    arr = top_number(customer, "arr", invalid)
    seg_raw = customer.get("segment")
    segment = seg_raw.strip().lower() if isinstance(seg_raw, str) else None
    base = {"customer_id": cid, "name": name, "segment": segment, "arr": arr, "invalid": invalid}

    if arr is None or arr <= 0:
        return {**base, "scored": False, "reason": f"arr={customer.get('arr')!r} is missing or not a positive number; revenue cannot be estimated",
                "opportunities": [], "next_actions": ["Add the customer's current arr and re-run."]}
    contract = Section(customer, "contract", invalid)
    products = customer.get("product_usage")
    if products is not None and not isinstance(products, dict):
        invalid.append(f"product_usage={products!r} (expected an object)")
        products = None
    depts = Section(customer, "departments", invalid)
    if not contract.has_any() and not products and not depts.has_any():
        return {**base, "scored": False, "reason": "none of contract, product_usage or departments was provided",
                "opportunities": [], "next_actions": ["Add contract, product_usage and departments and re-run."]}

    missing: List[str] = []
    skipped: List[str] = []
    opps: List[Dict[str, Any]] = []
    findings: List[Dict[str, str]] = []

    # adoption readiness
    usage_vals = []
    adopted = 0
    total = 0
    for mod, data in (products or {}).items():
        if not isinstance(data, dict):
            invalid.append(f"product_usage.{mod}={data!r} (expected an object)")
            continue
        total += 1
        if data.get("adopted") is True:
            adopted += 1
            pct = data.get("usage_pct")
            if isinstance(pct, (int, float)) and not isinstance(pct, bool):
                usage_vals.append(float(pct))
    avg_usage = round(sum(usage_vals) / len(usage_vals), 1) if usage_vals else None
    ready = not (avg_usage is not None and avg_usage < READY_MIN_USAGE)
    if products is None or not total:
        missing.append("product_usage")
    elif avg_usage is None:
        missing.append("product_usage.*.usage_pct (readiness not checked)")
    if not ready:
        findings.append({"rule": f"adopted modules average {avg_usage:g}% usage, below the {READY_MIN_USAGE:g}% readiness floor (internal heuristic)",
                         "fix": "Do not sell yet: run an adoption plan on the adopted modules first, and re-run this tool when average usage is above 30%."})

    licensed, active = contract.num("licensed_seats"), contract.num("active_seats")
    utilisation = None
    if licensed and active is not None and licensed > 0:
        utilisation = active / licensed
        factor = SEAT_GROWTH.get(segment or "", None)
        if utilisation >= SEAT_UTILISATION_TRIGGER and ready:
            if factor is None:
                skipped.append("seat expansion: segment unknown, no growth factor")
            else:
                opps.append(opp("seat_expansion", arr * factor, "low",
                                f"contract.active_seats = {active:g} of licensed_seats = {licensed:g} ({utilisation:.0%}, trigger {SEAT_UTILISATION_TRIGGER:.0%})",
                                f"Offer about {int(licensed * factor)} extra seats ({factor:.0%} of licensed) before the next billing date."))
    else:
        missing.append("contract.licensed_seats/active_seats")

    tier = contract.text("plan_tier")
    avail = contract.data.get("available_tiers")
    if tier is None or not isinstance(avail, list):
        missing.append("contract.plan_tier/available_tiers")
    elif tier not in TIER_UPLIFT:
        skipped.append(f"tier upgrade: plan_tier={tier!r} has no price model (known: {', '.join(TIER_UPLIFT)})")
    elif ready:
        higher = sorted((t for t in (str(x).lower() for x in avail) if TIER_UPLIFT.get(t, 0) > TIER_UPLIFT[tier]),
                        key=lambda t: TIER_UPLIFT[t])
        if higher:
            nxt = higher[0]
            inc = arr / TIER_UPLIFT[tier] * TIER_UPLIFT[nxt] - arr
            opps.append(opp("tier_upgrade", inc, "medium", f"contract.plan_tier = {tier!r}, next available tier {nxt!r}",
                            f"Propose {nxt} (about +{money(inc)} ARR) only after naming one capability they already hit the limit of."))

    for mod, data in (products or {}).items():
        if not isinstance(data, dict) or data.get("adopted") is not False:
            continue
        frac = MODULE_FRACTION.get(mod.lower())
        if frac is None:
            if mod.lower() != "core_platform":
                skipped.append(f"module {mod}: no revenue model")
            continue
        if ready:
            opps.append(opp("module_cross_sell", arr * frac, "low", f"product_usage.{mod}.adopted = false",
                            f"Demo {mod} to the champion using their own data; target about {money(arr * frac)} ARR ({frac:.0%} of current)."))

    current = depts.data.get("current")
    potential = depts.data.get("potential")
    if not isinstance(current, list) or not isinstance(potential, list):
        missing.append("departments.current/potential")
    elif not current:
        skipped.append("department expansion: no current departments to base an estimate on")
    elif ready:
        have = {str(d).lower() for d in current}
        per = arr / len(current) * 0.8
        for d in potential:
            if str(d).lower() not in have:
                opps.append(opp("department_expansion", per, "high", f"departments.potential includes {d!r}, not in current",
                                f"Ask the champion for an intro to the {d} lead; offer a 2-week pilot (about {money(per)} ARR if it converts)."))

    opps.sort(key=lambda o: o["priority_value"], reverse=True)
    next_actions = [o["fix"] for o in opps[:3]] or [f["fix"] for f in findings[:1]]
    return {**base, "scored": True, "ready": ready, "adoption": {"modules_total": total, "modules_adopted": adopted,
            "avg_usage_pct": avg_usage, "seat_utilisation_pct": round(utilisation * 100, 1) if utilisation is not None else None},
            "total_estimated_revenue": sum(o["estimated_revenue"] for o in opps), "opportunities": opps,
            "findings": findings, "missing": missing, "skipped": skipped, "next_actions": next_actions}


def verdict(results: List[Dict[str, Any]]) -> str:
    act = [r for r in results if not r["scored"] or r.get("findings")]
    n = sum(len(r["opportunities"]) for r in results)
    if not act:
        return f"PASS: {len(results)} customers read, none unscored or not expansion-ready ({n} opportunities listed for follow-up)"
    return f"FIX {len(act)} of {len(results)} customers are unscored or not expansion-ready ({n} opportunities listed)"


def format_text(results: List[Dict[str, Any]]) -> str:
    out = [verdict(results), "", NOTE]
    for r in sorted(results, key=lambda r: r.get("total_estimated_revenue", -1), reverse=True):
        out.append("-" * 70)
        out.append(f"{r['name']} ({r['customer_id']})  {r['segment'] or 'segment n/a'}  ARR {money(r['arr']) if r['arr'] is not None else 'not given'}")
        if not r["scored"]:
            out.append(f"  NOT SCORED: {r['reason']}")
            continue
        a = r["adoption"]
        out.append(f"  Adoption: {a['modules_adopted']}/{a['modules_total']} modules, avg usage {a['avg_usage_pct']}%, seat utilisation {a['seat_utilisation_pct']}%")
        for f in r["findings"]:
            out.append(f"  - NOT EXPANSION-READY: {f['rule']}")
            out.append(f"    Fix: {f['fix']}")
        for o in r["opportunities"]:
            out.append(f"  - {o['category']}: ~{money(o['estimated_revenue'])} ARR, effort {o['effort']}  <- {o['evidence']}")
            out.append(f"    Fix: {o['fix']}")
        if r["missing"]:
            out.append(f"  Not provided (skipped, not guessed): {', '.join(r['missing'])}")
        if r["skipped"]:
            out.append(f"  Not modelled: {'; '.join(r['skipped'])}")
        if r["invalid"]:
            out.append(f"  Ignored invalid values: {'; '.join(r['invalid'])}")
        if r["opportunities"]:
            out.append(f"  Total estimated: ~{money(r['total_estimated_revenue'])}")
        if r["next_actions"]:
            out.append("  Next actions:")
            for i, x in enumerate(r["next_actions"], 1):
                out.append(f"    {i}. {x}")
    return "\n".join(out)


def main() -> None:
    parser = add_standard_args(argparse.ArgumentParser(description="Find and rank expansion opportunities from the fields supplied."))
    args, path = parse_args(parser)
    customers = load_customers(path)
    results = [analyse(c, i) for i, c in enumerate(customers, 1)]
    if not any(r["scored"] for r in results):
        die("no customer could be scored (" + "; ".join(f"{r['customer_id']}: {r['reason']}" for r in results[:3]) + ")")
    if args.fmt == "json":
        print(json.dumps({"report": "expansion_opportunities", "verdict": verdict(results), "note": NOTE,
                          "summary": {"customers_read": len(results), "scored": sum(r["scored"] for r in results),
                                      "total_opportunities": sum(len(r["opportunities"]) for r in results),
                                      "total_estimated_revenue": sum(r.get("total_estimated_revenue", 0) for r in results)},
                          "customers": results}, indent=2))
    else:
        print(format_text(results))
    sys.exit(0 if verdict(results).startswith("PASS") else 1)


if __name__ == "__main__":
    main()
