#!/usr/bin/env python3
"""Impact Matrix Calculator - compound impact of up to 3 co-occurring risks.

Variables are 'name:impact:probability'. Impact is a dollar loss ('500000', '500k', '$1.2m')
or a share of ARR ('25%', or a bare number between 0 and 1 such as 0.25). Probability is a
fraction from 0 to 1 or a percentage with a % sign ('20%'); a bare number above 1 is rejected as ambiguous. Runway effect = cash impact / monthly burn,
so impact is treated as a one-time cash hit.

Heuristics (internal, not external benchmarks), all overridable: pair cascade multiplier 1.3,
full cascade 1.6, existential below 6 months of runway, joint probability assumes
independence.

Exit codes: 0 = no findings; 1 = findings (existential runway, a variable above 25% probability,
a zero-probability or zero-impact variable, or HIGH/CRITICAL score); 2 = unusable input.

Usage:
    python3 impact_matrix_calculator.py --variables "churn:25%:0.2" "fundraise_delay:300k:0.3" --arr 2000000 --runway-months 14 --monthly-burn 150000
"""
import argparse
import json
import re
import sys
from itertools import combinations


class InputError(Exception):
    pass


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def parse_impact(text, arr, label):
    t = text.strip().lower().replace(",", "").replace("$", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(%|k|m)?", t)
    if not m:
        raise InputError(f"{label}: cannot read impact '{text}' (use 500000, 500k, 1.2m, 25% or 0.25)")
    v, suf = float(m.group(1)), m.group(2)
    if suf == "%" or (suf is None and 0 < v < 1):
        frac = v / 100 if suf == "%" else v
        if frac > 1:
            raise InputError(f"{label}: impact {text} is more than 100% of ARR")
        return frac * arr, f"{frac*100:g}% of ARR"
    return v * {None: 1, "k": 1e3, "m": 1e6}[suf], "dollars"


def parse_probability(text, label):
    t = text.strip()
    try:
        v = float(t[:-1]) / 100 if t.endswith("%") else float(t)
        if not t.endswith("%") and v > 1:
            raise InputError(f"{label}: probability '{text}' is ambiguous; a bare number is a fraction from 0 to 1, so write {v:g}% for percent")
    except ValueError:
        raise InputError(f"{label}: cannot read probability '{text}' (use 0.2 or 20%)")
    if not 0 <= v <= 1:
        raise InputError(f"{label}: probability '{text}' is outside 0-100%")
    return v


def parse_variable(s, arr):
    parts = s.split(":")
    if len(parts) != 3 or not parts[0].strip():
        raise InputError(f"variable '{s}' must be 'name:impact:probability'")
    name = parts[0].strip()
    impact, basis = parse_impact(parts[1], arr, f"variable '{name}'")
    return {"name": name, "impact": impact, "impact_basis": basis,
            "probability": parse_probability(parts[2], f"variable '{name}'"), "raw": s}


def compute(vars_, arr, runway, burn, pair_mult, all_mult, floor):
    combos = [([v], 1.0, "single") for v in vars_]
    for pr in combinations(vars_, 2):
        combos.append((list(pr), pair_mult, "stress"))
    if len(vars_) == 3:
        combos.append((vars_, all_mult, "severe"))
    scen = []
    for vs, mult, sev in combos:
        prob = 1.0
        for v in vs:
            prob *= v["probability"]
        impact = sum(v["impact"] for v in vs) * mult
        new_runway = runway - impact / burn
        scen.append({"variables": [v["name"] for v in vs], "severity": sev, "multiplier": mult,
                     "probability": round(prob, 4), "impact": round(impact),
                     "arr_impact_pct": round(impact / arr * 100, 1),
                     "runway_change_months": round(-impact / burn, 1), "new_runway_months": round(new_runway, 1),
                     "existential": new_runway < floor, "expected_loss": round(impact * prob)})
    scen.sort(key=lambda s: -s["impact"])
    worst = scen[0]["impact"]
    ev = sum(v["impact"] * v["probability"] for v in vars_)
    maxp = max(v["probability"] for v in vars_)
    score = round(min(100, worst / arr * 50 + maxp * 50))
    level = "CRITICAL" if score >= 70 else "HIGH" if score >= 50 else "MODERATE" if score >= 30 else "LOW"
    findings = []
    for s in scen:
        if s["existential"]:
            first = next(v for v in vars_ if v["name"] == s["variables"][0])
            findings.append({
                "rule": f"runway falls below {floor:g} months (internal heuristic)",
                "quote": f"{' + '.join(s['variables'])}: ${s['impact']:,} leaves {s['new_runway_months']} months of {runway:g}",
                "fix": f"Pre-arrange ${round(burn * (floor - s['new_runway_months'])):,} of contingent cash (credit line or bridge terms) or cut monthly burn below ${round(max(0, runway*burn - s['impact'])/floor):,}."})
            break
    for v in vars_:
        if v["probability"] > 0.25:
            findings.append({"rule": "probability above 25% (internal heuristic)", "quote": v["raw"],
                             "fix": f"Treat '{v['name']}' as planned, not tail risk: budget ${round(v['impact']*v['probability']):,} expected loss and assign an owner this month."})
        if v["probability"] == 0:
            findings.append({"rule": "probability of 0 means the variable cannot happen", "quote": v["raw"],
                             "fix": f"Give '{v['name']}' a real probability (for example '{v['raw'].split(':')[0]}:{v['raw'].split(':')[1]}:5%') or remove it."})
        if v["impact"] == 0:
            findings.append({"rule": "impact of 0 adds nothing to the dollar math", "quote": v["raw"],
                             "fix": f"Put a dollar or %-of-ARR effect for '{v['name']}' in the impact field (for example '{v['name']}:10%:{v['probability']:g}')."})
    if level in ("CRITICAL", "HIGH"):
        findings.append({"rule": f"risk score {score}/100 is {level} (internal heuristic: 50*worst-case/ARR + 50*max probability)",
                         "quote": f"worst case ${worst:,} = {worst/arr*100:.1f}% of ARR, highest probability {maxp*100:.0f}%",
                         "fix": "Reduce the largest variable's impact or probability first; rerun to confirm the score drops below 50."})
    return {"inputs": {"arr": arr, "runway_months": runway, "monthly_burn": burn, "variables_read": len(vars_),
                       "variables": [{k: v[k] for k in ("name", "impact", "impact_basis", "probability")} for v in vars_]},
            "heuristics": {"pair_multiplier": pair_mult, "full_multiplier": all_mult, "existential_floor_months": floor,
                           "note": "internal heuristics; joint probability assumes independence"},
            "expected_loss": round(ev), "expected_loss_pct_arr": round(ev / arr * 100, 1),
            "risk_score": score, "risk_level": level, "worst_case_impact": worst,
            "scenarios": scen, "findings": findings,
            "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS"}


def render(r):
    i = r["inputs"]
    o = [f"IMPACT MATRIX  ARR ${i['arr']:,.0f}  runway {i['runway_months']:g} mo  burn ${i['monthly_burn']:,.0f}/mo  ({i['variables_read']} variables read)",
         f"RISK {r['risk_score']}/100 {r['risk_level']}  expected loss ${r['expected_loss']:,} ({r['expected_loss_pct_arr']}% of ARR)  worst case ${r['worst_case_impact']:,}", ""]
    for v in i["variables"]:
        o.append(f"  {v['name']}: ${v['impact']:,.0f} ({v['impact_basis']}) at {v['probability']*100:g}%")
    o.append("")
    for s in r["scenarios"]:
        o.append(f"  [{s['severity']}] {' + '.join(s['variables'])}: P {s['probability']*100:.1f}%  impact ${s['impact']:,}  runway {s['new_runway_months']} mo{'  EXISTENTIAL' if s['existential'] else ''}")
    for f in r["findings"]:
        o += ["", f"FINDING: {f['rule']}", f"  input: {f['quote']}", f"  fix: {f['fix']}"]
    o += ["", r["verdict"]]
    return "\n".join(o)


def main():
    ap = OneLineParser(description="Compound impact of up to 3 co-occurring risks.")
    ap.add_argument("--variables", nargs="+", required=True, help="'name:impact:probability' (1-3)")
    ap.add_argument("--arr", type=float, required=True, help="current ARR in dollars")
    ap.add_argument("--runway-months", type=float, required=True)
    ap.add_argument("--monthly-burn", type=float, required=True, help="net monthly cash burn in dollars")
    ap.add_argument("--pair-multiplier", type=float, default=1.3, help="heuristic, default 1.3")
    ap.add_argument("--full-multiplier", type=float, default=1.6, help="heuristic, default 1.6")
    ap.add_argument("--runway-floor", type=float, default=6, help="existential threshold in months, default 6 (heuristic)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        for n, v in (("--arr", a.arr), ("--monthly-burn", a.monthly_burn)):
            if v <= 0:
                raise InputError(f"{n} must be above 0")
        if a.runway_floor < 0:
            raise InputError("--runway-floor must not be negative")
        for n, m in (("--pair-multiplier", a.pair_multiplier), ("--full-multiplier", a.full_multiplier)):
            if m < 1:
                raise InputError(f"{n} must be at least 1 (a cascade cannot reduce the loss)")
        if a.runway_months < 0:
            raise InputError("--runway-months must not be negative")
        if not 1 <= len(a.variables) <= 3:
            raise InputError(f"give 1-3 variables, got {len(a.variables)}")
        vs = [parse_variable(s, a.arr) for s in a.variables]
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = compute(vs, a.arr, a.runway_months, a.monthly_burn, a.pair_multiplier, a.full_multiplier, a.runway_floor)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
