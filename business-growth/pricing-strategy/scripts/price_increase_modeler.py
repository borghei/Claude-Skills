#!/usr/bin/env python3
"""Price Increase Modeler - revenue impact of a price increase at several retention levels.

Reads the customer count, current price and proposed price from a JSON file and
computes MRR at each retention scenario, the break-even retention, and (if you
give an expected retention) whether the increase pays off.

Usage:
    python3 price_increase_modeler.py increase.json
    python3 price_increase_modeler.py increase.json --format json
    cat increase.json | python3 price_increase_modeler.py -

Input (JSON):
    current.price_monthly            required, > 0
    current.customer_count           required, > 0
    proposed.new_price_monthly       required, > 0
    proposed.affected_customer_pct   optional, 0-100 (default 100, reported)
    proposed.retention_scenarios     optional list of 0-100 (default 100,95,90,85,80, reported)
    proposed.expected_retention_pct  optional; enables the verdict against break-even
    proposed.lock_in_offer           optional {lock_in_price_monthly, lock_in_months,
                                     expected_uptake_pct, non_locked_retention_pct} (all required if present)

Exit codes: 0 increase pays off (or no expectation given), 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

from pricing_io import InputError, finding, load_json_object, need_num, render_findings, is_num

DEFAULT_SCENARIOS = [100, 95, 90, 85, 80]
LARGE_INCREASE_PCT = 25  # heuristic
MAX_PRICE = 1e9  # sanity bound so arithmetic cannot overflow
MAX_CUSTOMERS = 1e12


def model(data):
    cur = data.get("current")
    prop = data.get("proposed")
    if not isinstance(cur, dict) or not isinstance(prop, dict):
        raise InputError("input needs 'current' and 'proposed' objects")
    price = need_num(cur, "price_monthly", "current", 0, True, MAX_PRICE)
    customers = need_num(cur, "customer_count", "current", 0, True, MAX_CUSTOMERS)
    new_price = need_num(prop, "new_price_monthly", "proposed", 0, True, MAX_PRICE)
    notes = []

    if "affected_customer_pct" in prop:
        affected_pct = need_num(prop, "affected_customer_pct", "proposed", 0, False, 100)
    else:
        affected_pct = 100
        notes.append("affected_customer_pct not given: assumed 100")
    if "retention_scenarios" in prop:
        sc = prop["retention_scenarios"]
        if not isinstance(sc, list) or not sc or not all(is_num(x) and 0 <= x <= 100 for x in sc):
            raise InputError("proposed.retention_scenarios must be a non-empty list of numbers 0-100")
        scenarios_in = sc
    else:
        scenarios_in = DEFAULT_SCENARIOS
        notes.append("retention_scenarios not given: used grid 100/95/90/85/80 (a grid, not a forecast)")
    expected = None
    if "expected_retention_pct" in prop:
        expected = need_num(prop, "expected_retention_pct", "proposed", 0, False, 100)

    affected = round(customers * affected_pct / 100)
    unaffected = round(customers) - affected
    mrr = price * customers
    inc_pct = (new_price - price) / price * 100
    break_even = price / new_price * 100  # retention at which affected MRR is unchanged

    def at(ret):
        kept = affected * ret / 100
        new_mrr = kept * new_price + unaffected * price
        return {
            "retention_pct": ret,
            "retained_customers": round(kept, 1),
            "churned_customers": round(affected - kept, 1),
            "new_mrr": round(new_mrr, 2),
            "mrr_change": round(new_mrr - mrr, 2),
            "annual_revenue_impact": round((new_mrr - mrr) * 12, 2),
            "net_positive": new_mrr > mrr,
        }

    scenarios = [at(r) for r in scenarios_in]
    findings = []

    if new_price <= price:
        findings.append(finding(
            "not-an-increase", f"new_price_monthly {new_price} <= current price_monthly {price}",
            "new price must exceed current price",
            "Enter the proposed higher price, or use a different tool for discounts."))
    elif expected is not None and expected < break_even:
        loss = affected * (expected / 100 * new_price - price) + 0  # affected-customer MRR change
        step = price + (new_price - price) / 2
        fix = (f"Do not ship at ${new_price:,.2f}: expected MRR change {loss:+,.2f}/mo. Pilot a smaller step "
               f"(e.g. ${step:,.2f}, break-even {price / step * 100:.1f}%) and proceed only if you expect retention above that, "
               f"or grandfather annual contracts.")
        findings.append(finding(
            "below-break-even",
            f"expected_retention_pct {expected} < break-even {break_even:.1f}% "
            f"(${price:,.2f} -> ${new_price:,.2f}, +{inc_pct:.1f}%)",
            f"retention must stay >= current/new price = {break_even:.1f}% (arithmetic, affected customers only)",
            fix, "arithmetic"))
    if new_price > price and inc_pct > LARGE_INCREASE_PCT and (expected is None or expected >= break_even):
        findings.append(finding(
            "large-increase", f"increase of {inc_pct:.1f}% in one step",
            f"> {LARGE_INCREASE_PCT}% in one step carries elevated churn risk",
            f"Consider two steps (about ${price * (1 + inc_pct / 200):,.2f} now, ${new_price:,.2f} later) or grandfather annual contracts.",
            "heuristic, not a measured benchmark"))

    lock = None
    if "lock_in_offer" in prop and prop["lock_in_offer"] not in (None, {}):
        lo = prop["lock_in_offer"]
        if not isinstance(lo, dict):
            raise InputError("proposed.lock_in_offer must be an object")
        lp = need_num(lo, "lock_in_price_monthly", "proposed.lock_in_offer", 0, True, MAX_PRICE)
        months = need_num(lo, "lock_in_months", "proposed.lock_in_offer", 0, True, 1200)
        uptake = need_num(lo, "expected_uptake_pct", "proposed.lock_in_offer", 0, False, 100)
        nl_ret = need_num(lo, "non_locked_retention_pct", "proposed.lock_in_offer", 0, False, 100)
        locked = affected * uptake / 100
        rest = affected - locked
        with_offer = locked * lp * months + rest * nl_ret / 100 * new_price * months
        baseline = affected * price * months
        lock = {
            "locked_in_customers": round(locked, 1), "lock_in_price": lp, "months": months,
            "revenue_with_offer": round(with_offer, 2), "baseline_revenue_same_period": round(baseline, 2),
            "net_impact": round(with_offer - baseline, 2),
        }
        if with_offer < baseline:
            findings.append(finding(
                "lock-in-loses-money",
                f"lock-in at ${lp:,.2f}/mo for {months:g} months nets {with_offer - baseline:+,.2f} vs baseline",
                "offer revenue must be >= baseline revenue for the same period (arithmetic)",
                f"Raise the lock-in price above ${price:,.2f}, shorten the period, or drop the offer.",
                "arithmetic"))

    if findings:
        verdict = f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    elif expected is None:
        verdict = f"PASS: break-even retention {break_even:.1f}% (no expected_retention_pct given, so no verdict on your case)"
    else:
        verdict = f"PASS: expected retention {expected}% is above break-even {break_even:.1f}%"

    nxt = []
    if expected is None:
        nxt.append("Add proposed.expected_retention_pct (from a pilot or past increases) to get a real verdict.")
    if findings and findings[0]["rule"] == "below-break-even":
        nxt.append("Re-run at the lower price named in the fix.")
    nxt.append("Validate on new customers first; compare observed churn with the break-even line.")

    rows = ["| Retention | New MRR | MRR change | Annual impact |", "|---|---|---|---|"]
    for s in scenarios:
        rows.append(f"| {s['retention_pct']:g}% | ${s['new_mrr']:,.2f} | ${s['mrr_change']:+,.2f} | ${s['annual_revenue_impact']:+,.2f} |")

    return {
        "verdict": verdict,
        "read": {"current_price": price, "new_price": new_price, "increase_pct": round(inc_pct, 1),
                 "customers": customers, "affected_customers": affected, "current_mrr": round(mrr, 2),
                 "break_even_retention_pct": round(break_even, 1), "expected_retention_pct": expected,
                 "assumptions": notes},
        "scenarios": scenarios,
        "lock_in": lock,
        "findings": findings,
        "next_actions": nxt[:3],
        "artifact_markdown": "\n".join(rows),
    }


def to_text(r):
    rd = r["read"]
    out = [r["verdict"], ""]
    out.append(f"Read: ${rd['current_price']:,.2f} -> ${rd['new_price']:,.2f}/mo ({rd['increase_pct']:+}%), "
               f"{rd['customers']:g} customers ({rd['affected_customers']} affected), MRR ${rd['current_mrr']:,.2f}")
    out.append(f"Break-even retention: {rd['break_even_retention_pct']}% (affected customers; MRR only, ignores expansion and acquisition cost)")
    for n in rd["assumptions"]:
        out.append(f"Assumption: {n}")
    out += ["", "Scenarios:", r["artifact_markdown"], ""]
    if r["lock_in"]:
        li = r["lock_in"]
        out.append(f"Lock-in: {li['locked_in_customers']} customers at ${li['lock_in_price']:,.2f} for {li['months']:g} months; "
                   f"revenue {li['revenue_with_offer']:,.2f} vs baseline {li['baseline_revenue_same_period']:,.2f} ({li['net_impact']:+,.2f})")
        out.append("")
    if r["findings"]:
        out.append("Findings:")
        out += render_findings(r["findings"])
        out.append("")
    out.append("Next actions:")
    out += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Model revenue impact of a price increase at several retention levels.")
    p.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given (pass a JSON file or - for stdin)")
        res = model(load_json_object(path))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else to_text(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
