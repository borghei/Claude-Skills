#!/usr/bin/env python3
"""Investment Screener.

Ranks investment opportunities from a JSON file and flags the ones that fail
your criteria or show warning signs. Nothing is defaulted: a missing ROI or
risk level makes the opportunity unscorable, and optional metrics that are
absent are left out of the composite (weights renormalised) and listed.

Input: {"opportunities": [{"name", "expected_roi_pct", "risk_level", ...}]}
Optional per opportunity: type, sector, stage, amount, payback_months,
revenue, revenue_growth_pct, gross_margin_pct, burn_rate_monthly, runway_months.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 investment_screener.py opportunities.json --min-roi 15 --max-payback 36
    python3 investment_screener.py opportunities.json --format json
"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional

RISK_LEVELS = {"low": 1, "medium": 2, "high": 3, "very_high": 4}
RISK_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Very High"}
# Internal heuristic weights (not an external benchmark).
WEIGHTS = {"return": 0.30, "risk": 0.25, "growth": 0.20, "efficiency": 0.15, "payback": 0.10}
# Internal heuristic warning thresholds (rules of thumb, not sourced statistics).
MIN_RUNWAY_MONTHS = 12
MIN_GROSS_MARGIN_PCT = 50
MAX_BURN_TO_REVENUE = 2.0
MAX_PAYBACK_DEFAULT = 36


class InputError(Exception):
    pass


def num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def parse_risk(s: Any) -> Optional[int]:
    if not isinstance(s, str):
        return None
    return RISK_LEVELS.get(s.strip().lower().replace(" ", "_").replace("-", "_"))


def score_return(roi: float, risk: int) -> float:
    if roi >= 30:
        base = 90 + min((roi - 30) / 7, 10)
    elif roi >= 20:
        base = 70 + (roi - 20) * 2
    elif roi >= 10:
        base = 50 + (roi - 10) * 2
    elif roi >= 5:
        base = 30 + (roi - 5) * 4
    else:
        base = max(0, roi * 6)
    return max(0, min(100, base - (risk - 2) * 8))


def score_risk(risk: int, runway: Optional[float]) -> float:
    base = {1: 90, 2: 70, 3: 45, 4: 20}[risk]
    if runway is not None:
        if runway >= 18:
            base += 10
        elif runway >= 12:
            base += 5
        elif runway < 6:
            base -= 15
        else:
            base -= 5
    return max(0, min(100, base))


def score_growth(g: float) -> float:
    if g >= 100:
        return 90 + min((g - 100) / 10, 10)
    if g >= 50:
        return 70 + (g - 50) * 0.4
    if g >= 20:
        return 50 + (g - 20) * 0.67
    if g >= 0:
        return 30 + g
    return max(0, 30 + g)


def score_efficiency(margin: Optional[float], burn: Optional[float], revenue: Optional[float]) -> Optional[float]:
    parts = []
    if margin is not None:
        parts.append(90 if margin >= 75 else 70 if margin >= 50 else 50 if margin >= 30 else 30)
    if burn is not None and revenue is not None and revenue > 0:
        ratio = burn * 12 / revenue
        parts.append(90 if ratio < 1 else 65 if ratio < 2 else 35)
    return sum(parts) / len(parts) if parts else None


def score_payback(m: float) -> float:
    if m <= 12:
        return 90 + min(12 - m, 10)
    if m <= 24:
        return 70 + (24 - m) * 1.67
    if m <= 36:
        return 50 + (36 - m) * 1.67
    if m <= 60:
        return 20 + (60 - m) * 1.25
    return max(0, 20 - (m - 60) * 0.5)


def tier(c: float) -> str:
    if c >= 65:
        return "Advance to due diligence"
    if c >= 50:
        return "Investigate further"
    return "Decline unless the inputs change"


def evaluate(opp: Dict[str, Any], idx: int, args: argparse.Namespace) -> Dict[str, Any]:
    name = opp.get("name") if isinstance(opp.get("name"), str) and opp.get("name").strip() else f"opportunity #{idx}"
    findings: List[Dict[str, str]] = []
    out: Dict[str, Any] = {"name": name, "findings": findings, "missing": [], "composite_score": None}

    roi = num(opp.get("expected_roi_pct"))
    risk = parse_risk(opp.get("risk_level"))
    if roi is None:
        findings.append({"rule": "required field", "quote": f"expected_roi_pct={opp.get('expected_roi_pct')!r}",
                         "fix": f"Add a numeric expected_roi_pct to '{name}' (percent, e.g. 25)."})
    if risk is None:
        findings.append({"rule": "required field", "quote": f"risk_level={opp.get('risk_level')!r}",
                         "fix": f"Set risk_level on '{name}' to one of low, medium, high, very_high."})
    if roi is None or risk is None:
        out["status"] = "unscorable"
        return out

    runway = num(opp.get("runway_months"))
    growth = num(opp.get("revenue_growth_pct"))
    margin = num(opp.get("gross_margin_pct"))
    burn = num(opp.get("burn_rate_monthly"))
    revenue = num(opp.get("revenue"))
    payback = num(opp.get("payback_months"))
    amount = num(opp.get("amount"))

    comps = {"return": score_return(roi, risk), "risk": score_risk(risk, runway)}
    eff = score_efficiency(margin, burn, revenue)
    if growth is not None:
        comps["growth"] = score_growth(growth)
    else:
        out["missing"].append("revenue_growth_pct")
    if eff is not None:
        comps["efficiency"] = eff
    else:
        out["missing"].append("gross_margin_pct / burn_rate_monthly+revenue")
    if payback is not None:
        comps["payback"] = score_payback(payback)
    else:
        out["missing"].append("payback_months")
    wsum = sum(WEIGHTS[k] for k in comps)
    composite = sum(v * WEIGHTS[k] for k, v in comps.items()) / wsum

    out.update({
        "status": "scored", "sector": opp.get("sector"), "type": opp.get("type"), "stage": opp.get("stage"),
        "amount": amount, "expected_roi_pct": roi, "risk_level": RISK_LABELS[risk], "payback_months": payback,
        "scores": {k: round(v, 1) for k, v in comps.items()},
        "components_scored": len(comps), "composite_score": round(composite, 1), "tier": tier(composite),
    })

    # User criteria
    if args.min_roi is not None and roi < args.min_roi:
        findings.append({"rule": f"--min-roi {args.min_roi:g}", "quote": f"expected_roi_pct={roi:g}",
                         "fix": f"Drop it, or renegotiate terms so expected ROI reaches {args.min_roi:g}% (gap {args.min_roi - roi:.1f} points)."})
    if args.max_risk is not None and risk > RISK_LEVELS[args.max_risk]:
        findings.append({"rule": f"--max-risk {args.max_risk}", "quote": f"risk_level={RISK_LABELS[risk]}",
                         "fix": f"Exclude it, or accept {RISK_LABELS[risk]} risk explicitly and cap the cheque."})
    limit = args.max_payback if args.max_payback is not None else MAX_PAYBACK_DEFAULT
    src = f"--max-payback {limit:g}" if args.max_payback is not None else f"payback > {MAX_PAYBACK_DEFAULT} months (internal heuristic)"
    if payback is not None and payback > limit:
        findings.append({"rule": src, "quote": f"payback_months={payback:g}",
                         "fix": f"Ask for terms or milestones that cut payback by {payback - limit:g} months, or decline."})
    if args.sector is not None and str(opp.get("sector", "")).lower() != args.sector.lower():
        findings.append({"rule": f"--sector {args.sector}", "quote": f"sector={opp.get('sector')!r}",
                         "fix": f"Outside the sector filter; remove it from this screen or fix the sector label."})
    if amount is not None:
        if args.min_amount is not None and amount < args.min_amount:
            findings.append({"rule": f"--min-amount {args.min_amount:g}", "quote": f"amount={amount:g}",
                             "fix": f"Raise the cheque to at least {args.min_amount:g} or skip."})
        if args.max_amount is not None and amount > args.max_amount:
            findings.append({"rule": f"--max-amount {args.max_amount:g}", "quote": f"amount={amount:g}",
                             "fix": f"Cut the cheque to {args.max_amount:g} or less (syndicate {amount - args.max_amount:g})."})
    elif args.min_amount is not None or args.max_amount is not None:
        findings.append({"rule": "amount filter", "quote": "amount missing",
                         "fix": f"Add amount to '{name}' so the size filter can be checked."})

    # Warning signs (internal heuristics)
    if runway is not None and runway < MIN_RUNWAY_MONTHS:
        findings.append({"rule": f"runway < {MIN_RUNWAY_MONTHS} months (internal heuristic)", "quote": f"runway_months={runway:g}",
                         "fix": f"Make funding conditional on a raise or cost plan that extends runway by {MIN_RUNWAY_MONTHS - runway:g}+ months."})
    if margin is not None and margin < MIN_GROSS_MARGIN_PCT:
        findings.append({"rule": f"gross margin < {MIN_GROSS_MARGIN_PCT}% (internal heuristic)", "quote": f"gross_margin_pct={margin:g}",
                         "fix": "Request the cost-of-revenue breakdown and a plan to reach the threshold before pricing the deal."})
    if burn is not None and revenue is not None and revenue > 0 and burn * 12 / revenue > MAX_BURN_TO_REVENUE:
        r = burn * 12 / revenue
        findings.append({"rule": f"annual burn / revenue > {MAX_BURN_TO_REVENUE:g} (internal heuristic)",
                         "quote": f"burn_rate_monthly={burn:g}, revenue={revenue:g} -> {r:.1f}x",
                         "fix": f"Reduce burn to at most {revenue * MAX_BURN_TO_REVENUE / 12:,.0f}/month or require revenue to grow into it."})
    return out


def money(a: Optional[float]) -> str:
    if a is None:
        return "n/a"
    return f"${a/1e6:.1f}M" if a >= 1e6 else f"${a/1e3:.0f}K" if a >= 1e3 else f"${a:,.0f}"


def load(path: str) -> List[Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    opps = data.get("opportunities") if isinstance(data, dict) else None
    if not isinstance(opps, list) or not opps:
        raise InputError(f'{path} has no non-empty "opportunities" list')
    if not all(isinstance(o, dict) for o in opps):
        raise InputError('every entry in "opportunities" must be an object')
    return opps


def render_text(res: Dict[str, Any]) -> str:
    L: List[str] = []
    L.append(f"Read {res['read']} opportunities: {res['scored']} scored, {res['unscorable']} unscorable.")
    ranked = res["ranked"]
    if ranked:
        L += ["", "| Rank | Name | Score | ROI | Risk | Payback | Amount | Tier |", "|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(ranked, 1):
            pb = f"{r['payback_months']:g}mo" if r["payback_months"] is not None else "n/a"
            L.append(f"| {i} | {r['name']} | {r['composite_score']} | {r['expected_roi_pct']:g}% | {r['risk_level']} | {pb} | {money(r['amount'])} | {r['tier']} |")
        L.append("")
        L.append("Score = weighted heuristic (return 30, risk 25, growth 20, efficiency 15, payback 10), renormalised over the metrics supplied.")
    for r in res["opportunities"]:
        if r["findings"] or r["missing"]:
            L += ["", f"{r['name']}:"]
            for f in r["findings"]:
                L.append(f"  - {f['rule']}: {f['quote']}")
                L.append(f"    fix: {f['fix']}")
            if r["missing"]:
                L.append(f"  - not supplied, left out of the score: {', '.join(r['missing'])}")
    if res["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", res["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Screen and rank investment opportunities from a JSON file.")
    p.add_argument("file", help="JSON file with an 'opportunities' list")
    p.add_argument("--format", choices=["text", "human", "json"], default="text", help="Output format (default text)")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--min-roi", type=float, help="Minimum expected ROI percent")
    p.add_argument("--max-payback", type=float, help=f"Maximum payback months (default heuristic {MAX_PAYBACK_DEFAULT})")
    p.add_argument("--max-risk", choices=list(RISK_LEVELS), help="Maximum acceptable risk level")
    p.add_argument("--sector", help="Required sector")
    p.add_argument("--min-amount", type=float)
    p.add_argument("--max-amount", type=float)
    p.add_argument("--top", type=int, help="Show only the top N ranked")
    args = p.parse_args()
    fmt = "json" if args.json else ("text" if args.format == "human" else args.format)

    try:
        opps = load(args.file)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    results = [evaluate(o, i, args) for i, o in enumerate(opps, 1)]
    ranked = sorted([r for r in results if r["status"] == "scored"], key=lambda r: -r["composite_score"])
    if args.top:
        ranked = ranked[:args.top]
    n_find = sum(len(r["findings"]) for r in results)
    unscorable = [r for r in results if r["status"] == "unscorable"]
    clean = [r for r in ranked if not r["findings"]]

    actions: List[str] = []
    if unscorable:
        actions.append(f"Supply the required fields for: {', '.join(r['name'] for r in unscorable)}.")
    if clean:
        actions.append(f"Run due_diligence_checklist.py for '{clean[0]['name']}' (top-ranked with no findings).")
    elif ranked:
        actions.append(f"Resolve the findings on '{ranked[0]['name']}' (top-ranked) before diligence.")
    if len(clean) < len([r for r in results if r["status"] == "scored"]) and clean:
        actions.append("Clear or accept the remaining flagged opportunities in writing.")
    actions = actions[:3]

    verdict = "PASS: no findings" if n_find == 0 else f"FIX {n_find} issue{'s' if n_find != 1 else ''}"
    res = {"read": len(opps), "scored": len(ranked) if not args.top else len([r for r in results if r['status'] == 'scored']),
           "unscorable": len(unscorable), "ranked": ranked, "opportunities": results,
           "next_actions": actions, "verdict": verdict, "findings_count": n_find}
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 0 if n_find == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
