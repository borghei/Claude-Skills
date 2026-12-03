#!/usr/bin/env python3
"""Rank SaaS savings opportunities by value, effort, and renewal-timing leverage.

Usage:
    python3 savings_opportunity_ranker.py assets/sample_spend.json --as-of 2026-07-21
    python3 savings_opportunity_ranker.py --input spend.json --as-of 2026-07-21
                                          [--top 10] [--price-concession 0.08]
                                          [--min-utilization 0.70] [--format text|json]

Input JSON shape: the same dataset consumed by license_utilization_analyzer.py.
Required per tool: name, category, annual_cost, seats_purchased, seats_active_30d.
Optional: renewal_date (YYYY-MM-DD), notice_period_days and auto_renew (both needed to
place the contract in a notice window; when absent the contract is reported as
"terms-missing", never assumed).

Exit codes: 0 nothing to act on, 1 at least one seat reduction, time-boxed, locked,
lapsed or undated contract, 2 unusable input (message on stderr).
"""

import argparse
import json
import sys
from datetime import date, datetime
from typing import Any, Dict, List

from procurement_common import (InputError, add_input_args, benchmark_for, currency,
                                load_inventory, recommended_seats, resolve_input,
                                wanted_format)

REQUIRED = ["category", "annual_cost", "seats_purchased", "seats_active_30d"]

# HEURISTICS (skill author, not published figures): the leverage weights per renewal
# phase, the effort-days estimates, the default price concession and the negotiation
# window lengths below. They order the shortlist; they are not forecasts.
NEGOTIATION_OPEN = 120
NEGOTIATION_IDEAL = 90
DEFAULT_PRICE_CONCESSION = 0.08


def parse_date(value: str, field: str) -> date:
    """Parse an ISO-8601 date string, raising a clear error on bad input."""
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ValueError(f"{field} must be an ISO date (YYYY-MM-DD), got: {value!r}")


def renewal_window(tool: Dict[str, Any], as_of: date) -> Dict[str, Any]:
    """Classify where a contract sits relative to its notice and negotiation windows."""
    name = tool["name"]
    raw = tool.get("renewal_date")
    if raw is None or not str(raw).strip():
        return {"days_to_renewal": None, "phase": "unknown",
                "leverage": 0.3, "note": "No renewal_date recorded - find it first."}

    days = (parse_date(raw, f"{name} renewal_date") - as_of).days
    notice = tool.get("notice_period_days")
    auto = tool.get("auto_renew")
    if (isinstance(notice, bool) or not isinstance(notice, (int, float)) or notice < 0) \
            and notice is not None:
        raise ValueError(f"{name}: notice_period_days must be a non-negative number, got {notice!r}")
    if auto is not None and not isinstance(auto, bool):
        raise ValueError(f"{name}: auto_renew must be true or false, got {auto!r}")
    if days < 0:
        return {"days_to_renewal": days, "phase": "lapsed",
                "leverage": 0.2,
                "note": f"Renewal date {raw} has passed. Confirm what you are now committed to."}
    if notice is None or auto is None:
        missing = " and ".join(f for f, v in (("notice_period_days", notice),
                                              ("auto_renew", auto)) if v is None)
        return {"days_to_renewal": days, "phase": "terms-missing", "leverage": 0.3,
                "note": f"Renews in {days} days but {missing} not recorded. "
                        "Read the contract before assuming a window."}
    notice = int(notice)
    if auto and days <= notice:
        return {"days_to_renewal": days, "phase": "locked",
                "leverage": 0.1,
                "note": (f"Inside the {notice}-day notice window on an auto-renewing "
                         "contract. This term is committed - plan for the next one.")}
    if days <= notice + 15:
        return {"days_to_renewal": days, "phase": "urgent",
                "leverage": 0.5,
                "note": (f"Notice deadline in {days - notice} day(s). Serve notice now "
                         "to preserve optionality, even if you intend to renew.")}
    if days <= NEGOTIATION_IDEAL:
        return {"days_to_renewal": days, "phase": "late",
                "leverage": 0.7,
                "note": "Negotiating late. Expect to trade term length for price."}
    if days <= NEGOTIATION_OPEN:
        return {"days_to_renewal": days, "phase": "ideal",
                "leverage": 1.0,
                "note": "Ideal negotiation window. Open the conversation this week."}
    return {"days_to_renewal": days, "phase": "early",
            "leverage": 0.6,
            "note": f"Too early to negotiate. Calendar the opening at T-{NEGOTIATION_OPEN} days."}


def seat_opportunity(tool: Dict[str, Any], override: float, concession: float) -> Dict[str, Any]:
    """Size the seat-reduction or price opportunity for one tool."""
    purchased = int(tool["seats_purchased"])
    active = int(tool["seats_active_30d"])
    cost = float(tool["annual_cost"])
    category = tool["category"].strip().lower()
    benchmark = benchmark_for(category, override)["value"]
    util = active / purchased

    if util >= benchmark:
        return {"kind": "price-only", "value": round(cost * concession, 2), "effort_days": 3.0,
                "detail": (f"Utilisation {util:.0%} meets the {benchmark:.0%} benchmark. Ask for "
                           f"a price concession of {concession:.0%} (planning assumption), "
                           "not a volume cut.")}

    recommended = recommended_seats(active, purchased)
    reclaimable = purchased - recommended
    value = round(reclaimable * (cost / purchased), 2)
    effort = 2.0 if reclaimable < 30 else 5.0
    return {"kind": "seat-reduction", "value": value, "effort_days": effort,
            "detail": (f"Cut {reclaimable} of {purchased} seats to ~{recommended} "
                       f"(active {active}, utilisation {util:.0%} vs {benchmark:.0%} "
                       "benchmark).")}


def rank(payload: Dict[str, Any], as_of: date, top: int,
         override: float = 0.0, concession: float = DEFAULT_PRICE_CONCESSION) -> Dict[str, Any]:
    """Rank every savings opportunity by risk-adjusted value per unit of effort."""
    tools = payload["tools"]

    opportunities: List[Dict[str, Any]] = []
    for tool in tools:
        window = renewal_window(tool, as_of)
        opp = seat_opportunity(tool, override, concession)
        # Leverage discounts value: a saving you cannot act on this cycle is
        # worth less than the same saving inside the negotiation window.
        realisable = round(opp["value"] * window["leverage"], 2)
        opportunities.append({
            "tool": tool["name"],
            "category": tool["category"],
            "criticality": tool.get("criticality") or "not stated",
            "annual_cost": round(float(tool["annual_cost"]), 2),
            "opportunity": opp["kind"],
            "gross_annual_value": opp["value"],
            "realisable_this_cycle": realisable,
            "effort_days": opp["effort_days"],
            "roi_per_day": round(realisable / opp["effort_days"], 2) if opp["effort_days"] else 0.0,
            "renewal_phase": window["phase"],
            "days_to_renewal": window["days_to_renewal"],
            "leverage": window["leverage"],
            "detail": opp["detail"],
            "timing_note": window["note"],
        })

    def sort_key(opp: Dict[str, Any]) -> Any:
        # Contracts inside their notice or ideal negotiation window are
        # time-boxed: missing the window costs a full contract year, so they
        # outrank a better ROI on a renewal that is nine months away.
        timeboxed = 0 if opp["renewal_phase"] in ("urgent", "ideal") else 1
        return (timeboxed, -opp["roi_per_day"], -opp["realisable_this_cycle"], opp["tool"])

    opportunities.sort(key=sort_key)
    shortlist = opportunities[:max(top, 1)]

    calendar = sorted(
        [o for o in opportunities if o["days_to_renewal"] is not None],
        key=lambda o: o["days_to_renewal"])
    act_now = [o for o in opportunities if o["renewal_phase"] in ("urgent", "ideal")]
    locked = [o for o in opportunities if o["renewal_phase"] == "locked"]

    flagged = [o for o in opportunities
               if o["opportunity"] == "seat-reduction"
               or o["renewal_phase"] in ("urgent", "ideal", "locked", "lapsed", "unknown",
                                         "terms-missing")]
    return {
        "as_of": as_of.isoformat(),
        "currency": currency(payload),
        "tool_count": len(opportunities),
        "findings": len(flagged),
        "next_actions": [f"{o['tool']}: {o['detail']} {o['timing_note']}"
                         for o in sorted(flagged, key=sort_key)[:3]],
        "total_annual_spend": round(sum(o["annual_cost"] for o in opportunities), 2),
        "gross_annual_opportunity": round(sum(o["gross_annual_value"] for o in opportunities), 2),
        "realisable_this_cycle": round(sum(o["realisable_this_cycle"] for o in opportunities), 2),
        "locked_this_cycle": round(sum(o["gross_annual_value"] for o in locked), 2),
        "total_effort_days": round(sum(o["effort_days"] for o in opportunities), 1),
        "act_now_count": len(act_now),
        "shortlist": shortlist,
        "shortlist_value": round(sum(o["realisable_this_cycle"] for o in shortlist), 2),
        "shortlist_effort_days": round(sum(o["effort_days"] for o in shortlist), 1),
        "undated": [o["tool"] for o in opportunities if o["days_to_renewal"] is None],
        "renewal_calendar": [
            {"tool": o["tool"], "days_to_renewal": o["days_to_renewal"],
             "phase": o["renewal_phase"], "note": o["timing_note"]}
            for o in calendar],
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the ranked opportunities as JSON or human-readable text."""
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    cur = result["currency"]
    print(f"Read {result['tool_count']} tools. Savings opportunities as of {result['as_of']}")
    print(f"  spend              {cur} {result['total_annual_spend']:>12,.0f}")
    print(f"  gross opportunity  {cur} {result['gross_annual_opportunity']:>12,.0f}")
    print(f"  realisable now     {cur} {result['realisable_this_cycle']:>12,.0f}")
    print(f"  locked this cycle  {cur} {result['locked_this_cycle']:>12,.0f} "
          "(inside notice window on auto-renew)")
    print(f"  {result['act_now_count']} contract(s) in an urgent or ideal negotiation window")

    print(f"\nShortlist ({len(result['shortlist'])} items, "
          f"{cur} {result['shortlist_value']:,.0f}, "
          f"{result['shortlist_effort_days']} days effort):")
    for i, opp in enumerate(result["shortlist"], 1):
        days = opp["days_to_renewal"]
        days_s = f"T-{days}d" if days is not None else "no date"
        print(f"  {i:>2}. {opp['tool']} [{opp['category']}] - {opp['opportunity']}")
        print(f"      {cur} {opp['realisable_this_cycle']:,.0f} realisable of "
              f"{cur} {opp['gross_annual_value']:,.0f} gross | "
              f"{opp['effort_days']}d effort | {opp['roi_per_day']:,.0f}/day")
        print(f"      renewal {days_s} ({opp['renewal_phase']}, leverage {opp['leverage']})")
        print(f"      {opp['detail']}")
        print(f"      {opp['timing_note']}")

    print("\nRenewal calendar:")
    for entry in result["renewal_calendar"]:
        print(f"  {'T-' + str(entry['days_to_renewal']) + 'd':<7} [{entry['phase']:>8}]  {entry['tool']}")
    undated = result["undated"]
    if undated:
        print(f"  no renewal date: {', '.join(undated)}")
    if result["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    n = result["findings"]
    if n:
        print(f"\nFIX {n} contract(s) need action: {cur} "
              f"{result['realisable_this_cycle']:,.0f} realisable this cycle "
              "(leverage weights are heuristics)")
    else:
        print("\nPASS: no seat reductions or time-boxed renewals")


def main() -> int:
    """Parse arguments, rank the opportunities, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Rank SaaS savings opportunities by value, effort, and renewal timing.")
    add_input_args(parser)
    parser.add_argument("--as-of", required=True,
                        help="Reference date as YYYY-MM-DD; required so runs are reproducible")
    parser.add_argument("--top", type=int, default=10,
                        help="How many opportunities to shortlist (default: 10)")
    parser.add_argument("--price-concession", type=float, default=DEFAULT_PRICE_CONCESSION,
                        help="Planning assumption for healthy tools, as a fraction "
                             "(default 0.08; a heuristic, not a market figure)")
    parser.add_argument("--min-utilization", type=float, default=0.0,
                        help="Override the per-category utilisation benchmark")
    args = parser.parse_args()

    try:
        if args.min_utilization and not 0.0 < args.min_utilization <= 1.0:
            raise InputError("--min-utilization must be between 0 and 1")
        if not 0.0 <= args.price_concession < 1.0:
            raise InputError("--price-concession must be between 0 and 1")
        as_of = parse_date(args.as_of, "--as-of")
        payload = load_inventory(resolve_input(args), REQUIRED)
        result = rank(payload, as_of, args.top, args.min_utilization, args.price_concession)
    except (InputError, ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    output(result, wanted_format(args))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
