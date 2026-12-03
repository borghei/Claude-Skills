#!/usr/bin/env python3
"""
Churn Risk Analyzer

Scores behavioural churn signals per customer (usage decline, engagement drop,
support issues, relationship signals, commercial factors) from the fields the
input contains. Signal groups that are absent are excluded and the weights
renormalised; a customer with fewer than 3 of the 5 groups is NOT SCORED. A
critical warning can never leave a customer in the LOW tier.

Weights, thresholds and the renewal multiplier are internal heuristics, not
industry benchmarks. The renewal multiplier uses --as-of (default: today).

Usage:
    python3 churn_risk_analyzer.py customers.json
    python3 churn_risk_analyzer.py customers.json --format json --as-of 2026-01-15

Exit codes: 0 no warning signals, 1 warnings or unscored customers, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from cs_common import Section, add_standard_args, clamp, ident, load_customers, money, parse_args, top_number, die

WEIGHTS = {"usage_decline": 0.30, "engagement_drop": 0.25, "support_issues": 0.20,
           "relationship_signals": 0.15, "commercial_factors": 0.10}
MIN_GROUPS = 3

TIERS = [("critical", 80, "Immediate executive escalation"), ("high", 60, "Urgent CSM intervention"),
         ("medium", 40, "Proactive outreach"), ("low", 0, "Standard monitoring")]
SEV_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}
SAT_TREND = {"improving": 10.0, "stable": 30.0, "declining": 70.0, "critical": 95.0}

PLAYBOOKS = {
    "critical": ["Executive-to-executive call within 48 hours", "Written save plan with value milestones",
                 "Dedicated rescue pair (CSM + solutions engineer)", "Daily internal stand-up until stable"],
    "high": ["CSM call within 1 week", "Root-cause review of the declining metrics",
             "30-day recovery plan with checkpoints", "Weekly touch until improved"],
    "medium": ["Check-in within 2 weeks", "Usage review against the success plan", "Bi-weekly monitoring"],
    "low": ["Standard cadence", "Monthly trend check", "Prepare renewal conversation if within 90 days"],
}


def warn(sev: str, signal: str, evidence: str, fix: str) -> Dict[str, str]:
    return {"severity": sev, "signal": signal, "evidence": evidence, "fix": fix}


def weighted(parts: List[Tuple[float, float]]) -> Optional[float]:
    if not parts:
        return None
    return round(sum(r * w for r, w in parts) / sum(w for _, w in parts), 1)


def usage_group(sec: Section):
    w: List[Dict[str, str]] = []
    parts: List[Tuple[float, float]] = []
    lt, fc, dm = sec.num("login_trend"), sec.num("feature_adoption_change"), sec.num("dau_mau_change")
    if lt is not None:
        parts.append((clamp(abs(min(lt, 0)) * 3.0), 0.40))
        ev = f"usage_decline.login_trend = {lt:g}"
        fix = "Ask the admin what changed, hold a 20-minute usage review this week and name the one workflow to re-adopt."
        if lt <= -20:
            w.append(warn("critical", f"Login frequency dropped {abs(lt):g}%", ev + " (critical at <= -20)", fix))
        elif lt <= -10:
            w.append(warn("high", f"Login frequency declined {abs(lt):g}%", ev + " (high at <= -10)", fix))
        elif lt < -5:
            w.append(warn("medium", f"Login frequency dipping {abs(lt):g}%", ev + " (medium at < -5)", fix))
    if fc is not None:
        parts.append((clamp(abs(min(fc, 0)) * 4.0), 0.35))
        ev = f"usage_decline.feature_adoption_change = {fc:g}"
        fix = "Find which feature was dropped, then re-train the owning team on it in a 30-minute session."
        if fc <= -15:
            w.append(warn("high", f"Feature adoption dropped {abs(fc):g}%", ev + " (high at <= -15)", fix))
        elif fc < -5:
            w.append(warn("medium", f"Feature adoption declining {abs(fc):g}%", ev + " (medium at < -5)", fix))
    if dm is not None:
        parts.append((clamp(abs(min(dm, 0)) * 500), 0.25))
        if dm <= -0.10:
            w.append(warn("high", f"DAU/MAU ratio fell by {abs(dm):.2f}", f"usage_decline.dau_mau_change = {dm:g} (high at <= -0.10)",
                          "Check whether a team or integration went inactive; ask the admin for the seat-level activity list."))
    return weighted(parts), w


def engagement_group(sec: Section):
    w: List[Dict[str, str]] = []
    parts: List[Tuple[float, float]] = []
    mc, rd, nc = sec.num("meeting_cancellations"), sec.num("response_time_days"), sec.num("nps_change")
    if mc is not None:
        parts.append((clamp(mc * 25.0), 0.30))
        ev = f"engagement_drop.meeting_cancellations = {mc:g}"
        fix = "Stop rescheduling: send a one-line email asking the sponsor for a 15-minute call on what is blocking the meetings."
        if mc >= 3:
            w.append(warn("critical", f"{mc:g} meeting cancellations", ev + " (critical at >= 3)", fix))
        elif mc >= 2:
            w.append(warn("high", f"{mc:g} meeting cancellations", ev + " (high at >= 2)", fix))
    if rd is not None:
        parts.append((clamp((rd - 1) * 15.0), 0.35))
        ev = f"engagement_drop.response_time_days = {rd:g}"
        fix = "Go multi-channel today: phone the champion, and email a second contact with a single yes/no question."
        if rd >= 7:
            w.append(warn("critical", f"Customer takes {rd:g} days to respond", ev + " (critical at >= 7)", fix))
        elif rd >= 4:
            w.append(warn("high", f"Customer takes {rd:g} days to respond", ev + " (high at >= 4)", fix))
    if nc is not None:
        parts.append((clamp(abs(min(nc, 0)) * 20.0), 0.35))
        ev = f"engagement_drop.nps_change = {nc:g}"
        fix = "Call the detractor(s) within a week, log the top reason, and send the fix owner and date back to them."
        if nc <= -4:
            w.append(warn("critical", f"NPS dropped {abs(nc):g} points", ev + " (critical at <= -4)", fix))
        elif nc <= -2:
            w.append(warn("high", f"NPS dropped {abs(nc):g} points", ev + " (high at <= -2)", fix))
    return weighted(parts), w


def support_group(sec: Section):
    w: List[Dict[str, str]] = []
    parts: List[Tuple[float, float]] = []
    oe, uc, st = sec.num("open_escalations"), sec.num("unresolved_critical"), sec.text("satisfaction_trend")
    if st is not None and st not in SAT_TREND:
        sec.invalid.append(f"support_issues.satisfaction_trend={st!r} (expected {', '.join(SAT_TREND)})")
        st = None
    if oe is not None:
        parts.append((clamp(oe * 35.0), 0.35))
        ev = f"support_issues.open_escalations = {oe:g}"
        fix = "Get an engineering owner and a dated update on each escalation, and send it to the customer this week."
        if oe >= 2:
            w.append(warn("high", f"{oe:g} open escalations", ev + " (high at >= 2)", fix))
        elif oe >= 1:
            w.append(warn("medium", "Open support escalation", ev + " (medium at >= 1)", fix))
    if uc is not None:
        parts.append((clamp(uc * 50.0), 0.35))
        ev = f"support_issues.unresolved_critical = {uc:g}"
        fix = "Assign a named owner and an ETA to each critical ticket within 24 hours; escalate to the support lead if none can be given."
        if uc >= 2:
            w.append(warn("critical", f"{uc:g} unresolved critical tickets", ev + " (critical at >= 2)", fix))
        elif uc >= 1:
            w.append(warn("high", "Unresolved critical ticket", ev + " (high at >= 1)", fix))
    if st is not None:
        parts.append((SAT_TREND[st], 0.30))
        ev = f"support_issues.satisfaction_trend = {st!r}"
        fix = "Review the last 5 low-rated tickets with the support lead and reply to each customer."
        if st == "critical":
            w.append(warn("critical", "Support satisfaction at critical level", ev, fix))
        elif st == "declining":
            w.append(warn("high", "Support satisfaction trending down", ev, fix))
    return weighted(parts), w


def relationship_group(sec: Section):
    w: List[Dict[str, str]] = []
    if not sec.has_any():
        return None, w
    pts = 0.0
    cl, sc, cm = sec.flag("champion_left"), sec.flag("sponsor_change"), sec.num("competitor_mentions")
    if cl:
        pts += 45.0
        w.append(warn("critical", "Internal champion has left", "relationship_signals.champion_left = true",
                      "Identify and meet a replacement champion within 2 weeks; ask the sponsor to nominate one."))
    if sc:
        pts += 30.0
        w.append(warn("high", "Executive sponsor changed", "relationship_signals.sponsor_change = true",
                      "Request an intro call with the new sponsor in the next 2 weeks and re-present the value delivered so far."))
    if cm is not None:
        ev = f"relationship_signals.competitor_mentions = {cm:g}"
        fix = "Ask which competitor and which gap is driving it; prepare a written comparison on that gap for the sponsor."
        if cm >= 3:
            pts += 35.0
            w.append(warn("critical", f"Competitors mentioned {cm:g} times", ev + " (critical at >= 3)", fix))
        elif cm >= 1:
            pts += cm * 12.0
            w.append(warn("medium", f"Competitor mentioned {cm:g} time(s)", ev + " (medium at >= 1)", fix))
    return round(clamp(pts), 1), w


def commercial_group(sec: Section):
    w: List[Dict[str, str]] = []
    if not sec.has_any():
        return None, w
    pts = 0.0
    ct, pc, bc = sec.text("contract_type"), sec.flag("pricing_complaints"), sec.flag("budget_cuts_mentioned")
    if ct == "month-to-month":
        pts += 30.0
        w.append(warn("medium", "Month-to-month contract", "commercial_factors.contract_type = 'month-to-month'",
                      "Offer an annual term with a defined incentive tied to a success-plan milestone."))
    elif ct == "quarterly":
        pts += 15.0
    if pc:
        pts += 35.0
        w.append(warn("high", "Pricing complaints raised", "commercial_factors.pricing_complaints = true",
                      "Prepare a value-versus-cost summary from their usage data and review it with the economic buyer."))
    if bc:
        pts += 40.0
        w.append(warn("high", "Budget cuts mentioned", "commercial_factors.budget_cuts_mentioned = true",
                      "Ask which budget line is under review; present a right-sized plan before renewal pricing is set."))
    return round(clamp(pts), 1), w


GROUPS = {"usage_decline": usage_group, "engagement_drop": engagement_group, "support_issues": support_group,
          "relationship_signals": relationship_group, "commercial_factors": commercial_group}


def multiplier(days: Optional[int]) -> float:
    if days is None:
        return 1.0
    return 1.5 if days <= 30 else 1.35 if days <= 60 else 1.2 if days <= 90 else 1.1 if days <= 180 else 1.0


def analyse(customer: Dict[str, Any], index: int, as_of: date) -> Dict[str, Any]:
    cid, name = ident(customer, index)
    invalid: List[str] = []
    arr = top_number(customer, "arr", invalid)
    base = {"customer_id": cid, "name": name, "segment": customer.get("segment"), "arr": arr, "invalid": invalid}
    scores: Dict[str, Optional[float]] = {}
    warnings: List[Dict[str, str]] = []
    for group, fn in GROUPS.items():
        score, ws = fn(Section(customer, group, invalid))
        scores[group] = score
        warnings += ws
    present = [g for g, s in scores.items() if s is not None]
    missing = [g for g in GROUPS if g not in present]
    if len(present) < MIN_GROUPS:
        return {**base, "scored": False, "groups_read": len(present), "groups_missing": missing,
                "reason": f"only {len(present)} of 5 signal groups present (need {MIN_GROUPS}); missing: {', '.join(missing)}",
                "warnings": [], "next_actions": ["Supply the missing signal groups and re-run."]}

    raw = sum(scores[g] * WEIGHTS[g] for g in present) / sum(WEIGHTS[g] for g in present)

    days: Optional[int] = None
    end = customer.get("contract_end_date")
    renewal_note = "contract_end_date not provided; no renewal-urgency adjustment applied"
    if end is not None:
        try:
            days = (datetime.strptime(str(end)[:10], "%Y-%m-%d").date() - as_of).days
            renewal_note = f"{days} days to renewal (as of {as_of})"
            if days < 0:
                warnings.append(warn("high", "Contract end date has passed", f"contract_end_date = {str(end)[:10]!r} is before {as_of}",
                                     "Confirm renewal status with the customer today and correct the date in the account record."))
        except ValueError:
            invalid.append(f"contract_end_date={end!r} (expected YYYY-MM-DD)")
            renewal_note = "contract_end_date unreadable; no renewal-urgency adjustment applied"
    mult = multiplier(days)
    adjusted = round(clamp(raw * mult), 1)
    tier = next(t for t in TIERS if adjusted >= t[1])[0]
    if tier == "low" and any(x["severity"] == "critical" for x in warnings):
        tier = "medium"
    action = next(t[2] for t in TIERS if t[0] == tier)
    warnings.sort(key=lambda x: SEV_RANK[x["severity"]], reverse=True)
    return {**base, "scored": True, "risk_score": adjusted, "raw_score": round(raw, 1), "risk_tier": tier,
            "tier_action": action, "urgency_multiplier": mult, "days_to_renewal": days, "renewal_note": renewal_note,
            "groups_read": len(present), "groups_missing": missing,
            "signal_scores": {g: scores[g] for g in GROUPS}, "warnings": warnings,
            "next_actions": [x["fix"] for x in warnings[:3]], "playbook": PLAYBOOKS[tier]}


def verdict(results: List[Dict[str, Any]]) -> str:
    bad = [r for r in results if not r["scored"] or r["warnings"]]
    if not bad:
        return f"PASS: {len(results)} customers scored, no churn warning signals"
    return f"FIX {len(bad)} of {len(results)} customers show churn warnings or could not be scored"


def format_text(results: List[Dict[str, Any]]) -> str:
    out = [verdict(results), ""]
    scored = [r for r in results if r["scored"]]
    out.append(f"Read {len(results)} customers; scored {len(scored)}. Weights and thresholds are internal heuristics.")
    at_risk = sum(r["arr"] or 0 for r in scored if r["risk_tier"] in ("critical", "high"))
    out.append(f"ARR in critical/high tiers (from supplied arr values): {money(at_risk)}")
    for r in sorted(results, key=lambda r: r.get("risk_score", -1), reverse=True):
        out.append("-" * 70)
        out.append(f"{r['name']} ({r['customer_id']})  ARR {money(r['arr']) if r['arr'] is not None else 'not given'}")
        if not r["scored"]:
            out.append(f"  NOT SCORED: {r['reason']}")
            continue
        out.append(f"  Risk {r['risk_score']}/100 [{r['risk_tier'].upper()}] -> {r['tier_action']}  ({r['renewal_note']}; x{r['urgency_multiplier']})")
        out.append("  Signal groups: " + ", ".join(f"{g} {s if s is not None else 'n/a'}" for g, s in r["signal_scores"].items()))
        if r["groups_missing"]:
            out.append(f"  Not provided (excluded, not scored as zero): {', '.join(r['groups_missing'])}")
        if r["invalid"]:
            out.append(f"  Ignored invalid values: {'; '.join(r['invalid'])}")
        for x in r["warnings"]:
            out.append(f"  - [{x['severity'].upper()}] {x['signal']}  <- {x['evidence']}")
            out.append(f"    Fix: {x['fix']}")
        if r["next_actions"]:
            out.append("  Next actions:")
            for i, a in enumerate(r["next_actions"], 1):
                out.append(f"    {i}. {a}")
    return "\n".join(out)


def main() -> None:
    parser = add_standard_args(argparse.ArgumentParser(description="Detect churn warning signals from the fields supplied."))
    parser.add_argument("--as-of", help="date used for days-to-renewal, YYYY-MM-DD (default: today)")
    args, path = parse_args(parser)
    as_of = date.today()
    if args.as_of:
        try:
            as_of = datetime.strptime(args.as_of, "%Y-%m-%d").date()
        except ValueError:
            die(f"--as-of {args.as_of!r} is not YYYY-MM-DD")
    customers = load_customers(path)
    results = [analyse(c, i, as_of) for i, c in enumerate(customers, 1)]
    if not any(r["scored"] for r in results):
        reasons = "; ".join(f"{r['customer_id']}: {r['reason']}" for r in results[:3])
        die(f"no customer could be scored ({reasons})")
    if args.fmt == "json":
        scored = [r for r in results if r["scored"]]
        print(json.dumps({"report": "churn_risk_analysis", "verdict": verdict(results), "as_of": str(as_of),
                          "summary": {"customers_read": len(results), "scored": len(scored),
                                      "not_scored": len(results) - len(scored),
                                      **{f"{t[0]}_count": sum(r["risk_tier"] == t[0] for r in scored) for t in TIERS},
                                      "arr_in_critical_high": sum(r["arr"] or 0 for r in scored if r["risk_tier"] in ("critical", "high"))},
                          "customers": sorted(results, key=lambda r: r.get("risk_score", -1), reverse=True)}, indent=2))
    else:
        print(format_text(results))
    sys.exit(0 if verdict(results).startswith("PASS") else 1)


if __name__ == "__main__":
    main()
