#!/usr/bin/env python3
"""Scenario Builder - a war-room scenario from up to 3 variables you supply.

Variable format: 'description:probability:impact:timeline_days[:early_warning_signal]'.
Probability is a fraction from 0 to 1 or a percentage with a % sign ('20%'); a bare number above 1 is rejected as ambiguous. Impact is dollars
('500000', '500k', '1.2m') or a share of ARR ('25%', or a bare number between 0 and 1 such
as 0.25). Every field except the signal is required: nothing is defaulted. For one-variable
use, --probability/--impact/--timeline fill fields a variable omits (same formats).

Severity: base = first variable, stress = first two, severe = all. Runway effect = cash
impact / --monthly-burn (impact treated as a one-time cash hit). Existential = runway below
--runway-floor months (default 6, an internal heuristic).

Exit codes: 0 = no findings; 1 = findings (existential runway, no early-warning signal, a
variable above 25% probability); 2 = unusable input.

Usage:
    python3 scenario_builder.py --name "Concentration" --variable "Top customer churns:20%:25%:90:Renewal call slips past day 60" --arr 2000000 --runway-months 14 --monthly-burn 150000
"""
import argparse
import json
import re
import sys
from datetime import date, timedelta

CASCADES = [
    (("churn", "customer", "cancel", "terminate", "renewal"), "Revenue-to-Runway Death Spiral",
     "Customer churn -> lower runway -> hiring freeze -> slower product -> more churn",
     "Emergency revenue diversification or bridge financing"),
    (("leave", "depart", "quit", "engineer", "key person", "resign"), "Key Person Cascade",
     "Star leaves -> team morale drops -> followers leave -> velocity collapses",
     "Retention agreements before departure, succession planning"),
    (("competitor", "market", "price"), "Market Squeeze",
     "Competitor raises -> price war -> margins compress -> can't invest in product",
     "Differentiation (not price matching), niche down"),
    (("incident", "breach", "security", "trust", "outage"), "Trust Cascade",
     "Incident -> customer concern -> churn -> press -> more churn",
     "Swift, transparent communication"),
    (("fundraise", "series", "round", "investor", "raise", "funding"), "Fundraise-Burn Spiral",
     "Miss target -> raise delayed -> bridge at bad terms -> burn cuts -> team loss",
     "Parallel fundraise tracks, pre-negotiated bridge terms"),
]
HEDGES = {
    "Revenue-to-Runway Death Spiral": ("Cap any single customer's share of ARR", "CRO"),
    "Key Person Cascade": ("Retention agreements and a named successor for the critical role", "CHRO"),
    "Market Squeeze": ("Decide in advance which segment you defend and which you concede", "CEO"),
    "Trust Cascade": ("Pre-write the incident communication and name the spokesperson", "COO"),
    "Fundraise-Burn Spiral": ("Pre-negotiate bridge terms with existing investors", "CEO"),
}


class InputError(Exception):
    pass


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def parse_prob(t, label):
    t = t.strip()
    try:
        v = float(t[:-1]) / 100 if t.endswith("%") else float(t)
        if not t.endswith("%") and v > 1:
            raise InputError(f"{label}: probability '{t}' is ambiguous; a bare number is a fraction from 0 to 1, so write {v:g}% for percent")
    except ValueError:
        raise InputError(f"{label}: cannot read probability '{t}' (use 0.2 or 20%)")
    if not 0 <= v <= 1:
        raise InputError(f"{label}: probability '{t}' is outside 0-100%")
    return v


def parse_impact(t, arr, label):
    s = t.strip().lower().replace(",", "").replace("$", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(%|k|m)?", s)
    if not m:
        raise InputError(f"{label}: cannot read impact '{t}' (use 500000, 500k, 25% or 0.25)")
    v, suf = float(m.group(1)), m.group(2)
    if suf == "%" or (suf is None and 0 < v < 1):
        frac = v / 100 if suf == "%" else v
        if frac > 1:
            raise InputError(f"{label}: impact '{t}' is more than 100% of ARR")
        return frac * arr, f"{frac*100:g}% of ARR"
    return v * {None: 1, "k": 1e3, "m": 1e6}[suf], "dollars"


def parse_variable(s, arr, d_prob, d_impact, d_time):
    parts = s.split(":")
    if len(parts) > 5:
        raise InputError(f"variable '{s}' has {len(parts)} fields; the format is 'description:probability:impact:timeline_days[:signal]' (no colons inside the signal)")
    desc = parts[0].strip()
    if not desc:
        raise InputError(f"variable '{s}' has no description")
    label = f"variable '{desc}'"
    prob = parts[1] if len(parts) > 1 and parts[1].strip() else d_prob
    imp = parts[2] if len(parts) > 2 and parts[2].strip() else d_impact
    tl = parts[3] if len(parts) > 3 and parts[3].strip() else d_time
    signal = parts[4].strip() if len(parts) > 4 else ""
    for nm, val in (("probability", prob), ("impact", imp), ("timeline_days", tl)):
        if val is None:
            raise InputError(f"{label}: {nm} missing; use 'description:probability:impact:timeline_days'")
    try:
        days = int(tl)
    except ValueError:
        raise InputError(f"{label}: timeline_days '{tl}' is not a whole number of days")
    if days <= 0:
        raise InputError(f"{label}: timeline_days must be above 0")
    dollars, basis = parse_impact(str(imp), arr, label)
    return {"description": desc, "probability": parse_prob(str(prob), label), "impact": dollars,
            "impact_basis": basis, "timeline_days": days, "signal": signal, "raw": s}


def severity(name, vs, arr, burn, runway, floor, recovery):
    total = sum(v["impact"] for v in vs)
    new = runway - total / burn
    return {"name": name, "variables_hit": len(vs), "impact": round(total),
            "arr_impact_pct": round(total / arr * 100, 1), "runway_change_months": round(-total / burn, 1),
            "new_runway_months": round(new, 1), "existential": new < floor, "recovery": recovery}


def build(name, vs, arr, runway, burn, floor):
    sev = {"base": severity("Base (first variable)", vs[:1], arr, burn, runway, floor, "Manageable if the response is prepared"),
           "stress": severity("Stress (first two)", vs[:2], arr, burn, runway, floor, "Needs a plan change and board involvement"),
           "severe": severity("Severe (all variables)", vs, arr, burn, runway, floor, "Emergency action and board intervention")}
    text = " ".join(v["description"].lower() for v in vs)
    cascades = [c for c in CASCADES if any(k in text for k in c[0])]
    findings = []
    for k, s in sev.items():
        if s["existential"]:
            findings.append({"rule": f"{k} scenario leaves runway below {floor:g} months (internal heuristic)",
                             "quote": f"{s['name']}: ${s['impact']:,} against {runway:g} months at ${burn:,.0f}/mo burn = {s['new_runway_months']} months",
                             "fix": f"Arrange ${round(burn * (floor - s['new_runway_months'])):,} of contingent funding or cut burn to about ${round(max(0, runway*burn - s['impact'])/floor):,}/mo before this hits."})
            break
    signals = []
    for v in vs:
        if v["probability"] > 0.25:
            findings.append({"rule": "probability above 25% (internal heuristic)", "quote": v["raw"],
                             "fix": f"Plan for '{v['description']}' as expected: budget ${round(v['impact']*v['probability']):,} (probability x impact) and name an owner."})
        if v["probability"] == 0:
            findings.append({"rule": "probability of 0 means the variable cannot happen", "quote": v["raw"],
                             "fix": f"Give '{v['description']}' a real probability (for example 5%) or remove it from the scenario."})
        if v["impact"] == 0:
            findings.append({"rule": "impact of 0 adds nothing to the dollar math", "quote": v["raw"],
                             "fix": f"Put a dollar or %-of-ARR effect for '{v['description']}' in the impact field (for example 10%)."})
        if not v["signal"]:
            findings.append({"rule": "no early-warning signal supplied", "quote": v["raw"],
                             "fix": f"Append a measurable leading indicator, e.g. '{v['raw']}:<metric crossing a number>'."})
        signals.append({"variable": v["description"], "signal": v["signal"] or None,
                        "act_by_days": max(7, v["timeline_days"] // 4)})
    hedges = []
    for _, cname, _, _ in cascades:
        h, owner = HEDGES[cname]
        hedges.append({"hedge": h, "protects_against": cname, "owner": owner})
    return {"scenario_name": name, "review_by": (date.today() + timedelta(days=90)).isoformat(),
            "context": {"arr": arr, "runway_months": runway, "monthly_burn": burn, "existential_floor_months": floor},
            "variables_read": len(vs),
            "variables": [{"id": chr(65 + i), **{k: v[k] for k in ("description", "probability", "impact", "impact_basis", "timeline_days")}} for i, v in enumerate(vs)],
            "severity_matrix": sev,
            "cascade_patterns": [{"name": c[1], "pattern": c[2], "interruption_point": c[3]} for c in cascades],
            "cascade_note": None if cascades else "no cascade pattern matched the descriptions; trace the second-order effects by hand",
            "early_warning_signals": signals, "hedges": hedges, "findings": findings,
            "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS"}


def render(r):
    c = r["context"]
    o = [f"SCENARIO: {r['scenario_name']}  (review by {r['review_by']}, {r['variables_read']} variables read)",
         f"ARR ${c['arr']:,.0f}  runway {c['runway_months']:g} mo  burn ${c['monthly_burn']:,.0f}/mo", ""]
    for v in r["variables"]:
        o.append(f"[{v['id']}] {v['description']}: P {v['probability']*100:g}%  impact ${v['impact']:,.0f} ({v['impact_basis']})  within {v['timeline_days']} days")
    o.append("")
    for k in ("base", "stress", "severe"):
        s = r["severity_matrix"][k]
        o.append(f"{s['name']}: -${s['impact']:,} ({s['arr_impact_pct']}% of ARR), runway {s['new_runway_months']} mo{'  EXISTENTIAL' if s['existential'] else ''}")
    o.append("")
    for p in r["cascade_patterns"]:
        o.append(f"Cascade: {p['name']}: {p['pattern']}\n  break it at: {p['interruption_point']}")
    if r["cascade_note"]:
        o.append(f"Cascade: {r['cascade_note']}")
    for s in r["early_warning_signals"]:
        o.append(f"Signal [{s['variable']}]: {s['signal'] or 'MISSING'} (act within {s['act_by_days']} days)")
    for h in r["hedges"]:
        o.append(f"Hedge ({h['owner']}): {h['hedge']}")
    for f in r["findings"]:
        o += ["", f"FINDING: {f['rule']}", f"  input: {f['quote']}", f"  fix: {f['fix']}"]
    o += ["", r["verdict"]]
    return "\n".join(o)


def main():
    ap = OneLineParser(description="Build a war-room scenario from up to 3 variables.")
    ap.add_argument("--name", required=True)
    ap.add_argument("--variable", action="append", required=True,
                    help="'description:probability:impact:timeline_days[:signal]' (1-3)")
    ap.add_argument("--arr", type=float, required=True, help="current ARR in dollars")
    ap.add_argument("--runway-months", type=float, required=True)
    ap.add_argument("--monthly-burn", type=float, required=True, help="net monthly cash burn in dollars")
    ap.add_argument("--runway-floor", type=float, default=6, help="existential threshold in months (heuristic, default 6)")
    ap.add_argument("--probability", help="fills probability for variables that omit it")
    ap.add_argument("--impact", help="fills impact for variables that omit it")
    ap.add_argument("--timeline", help="fills timeline_days for variables that omit it")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        for n, v in (("--arr", a.arr), ("--monthly-burn", a.monthly_burn)):
            if v <= 0:
                raise InputError(f"{n} must be above 0")
        if not a.name.strip():
            raise InputError("--name must not be empty")
        if a.runway_floor < 0:
            raise InputError("--runway-floor must not be negative")
        if a.runway_months < 0:
            raise InputError("--runway-months must not be negative")
        if not 1 <= len(a.variable) <= 3:
            raise InputError(f"give 1-3 --variable values, got {len(a.variable)}")
        vs = [parse_variable(s, a.arr, a.probability, a.impact, a.timeline) for s in a.variable]
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = build(a.name, vs, a.arr, a.runway_months, a.monthly_burn, a.runway_floor)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
