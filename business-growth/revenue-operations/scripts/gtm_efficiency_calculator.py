#!/usr/bin/env python3
"""GTM Efficiency Calculator - Magic Number, LTV:CAC, CAC payback, burn multiple,
Rule of 40 and net dollar retention from the user's own financials.

A metric whose inputs are missing, or whose denominator is zero, is reported as
"not computed" with the fields it needs; it is never scored as 0. Thresholds are
common rules of thumb (internal heuristics), not measured benchmarks. Only a Red
metric is a finding; Yellow is shown as "watch".

Exit codes: 0 no Red metric or data inconsistency, 1 findings, 2 unusable input.

Usage:
    python3 gtm_efficiency_calculator.py gtm.json
    python3 gtm_efficiency_calculator.py gtm.json --format json
"""

import argparse
import json
import sys


class InputError(Exception):
    pass


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def money(v):
    v = float(v)
    if abs(v) >= 1_000_000:
        return f"${v / 1_000_000:,.2f}M"
    if abs(v) >= 1_000:
        return f"${v / 1_000:,.1f}K"
    return f"${v:,.0f}"


def get(section, key, where):
    """Numeric field or None; raise on a present-but-wrong-type value."""
    v = section.get(key)
    if v is None:
        return None
    if not is_num(v):
        raise InputError(f"{where}.{key} must be a number, got {v!r}")
    return v


def rate(value, green_ok, red_if):
    return "Red" if red_if(value) else ("Green" if green_ok(value) else "Yellow")


def analyze(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with revenue, costs, customers")
    sections = {}
    for s in ("revenue", "costs", "customers"):
        v = data.get(s)
        if v is None:
            sections[s] = {}
        elif not isinstance(v, dict):
            raise InputError(f"{s} must be an object")
        else:
            sections[s] = v
    if not any(sections.values()):
        raise InputError("none of revenue, costs, customers found; nothing to compute")
    rv, co, cu = sections["revenue"], sections["costs"], sections["customers"]

    cur, pri = get(rv, "current_arr", "revenue"), get(rv, "prior_arr", "revenue")
    nn = get(rv, "net_new_arr", "revenue")
    arpa = get(rv, "arpa_monthly", "revenue")
    growth = get(rv, "revenue_growth_pct", "revenue")
    sm, cac = get(co, "sales_marketing_spend", "costs"), get(co, "cac", "costs")
    gm, burn = get(co, "gross_margin_pct", "costs"), get(co, "net_burn", "costs")
    fcf = get(co, "fcf_margin_pct", "costs")
    beg, exp = get(cu, "beginning_arr", "customers"), get(cu, "expansion_arr", "customers")
    con, chu = get(cu, "contraction_arr", "customers"), get(cu, "churned_arr", "customers")
    churn = get(cu, "annual_churn_rate_pct", "customers")

    findings, derived, inconsist = [], [], []
    if cur is not None and pri is not None and pri > 0:
        if nn is None:
            nn = cur - pri
            derived.append(f"net_new_arr = current_arr - prior_arr = {money(nn)}")
        elif abs(nn - (cur - pri)) > 0.01 * max(abs(cur - pri), 1):
            inconsist.append(f"net_new_arr {money(nn)} differs from current_arr - prior_arr = {money(cur - pri)}")
        if growth is None:
            growth = (cur / pri - 1) * 100
            derived.append(f"revenue_growth_pct = ARR growth = {growth:.1f}% (ARR growth used as a proxy for revenue growth)")
    if churn is None and beg and chu is not None:
        churn = chu / beg * 100
        derived.append(f"annual_churn_rate_pct = churned_arr / beginning_arr = {churn:.1f}% (dollar churn used as a proxy for logo churn)")
    if beg is None and pri is not None:
        beg = pri
        derived.append(f"beginning_arr = prior_arr = {money(pri)}")

    metrics, missing = {}, {}

    def need(name, **fields):
        gone = [k for k, v in fields.items() if v is None]
        if gone:
            missing[name] = gone
        return not gone

    # Magic number
    if need("magic_number", net_new_arr=nn, sales_marketing_spend=sm):
        if sm <= 0:
            missing["magic_number"] = ["sales_marketing_spend > 0"]
        else:
            v = nn / sm
            st = rate(v, lambda x: x >= 0.75, lambda x: x < 0.5)
            metrics["magic_number"] = {"value": round(v, 2), "status": st, "threshold": ">=0.75 green, <0.50 red (heuristic)",
                "inputs": f"net_new_arr {money(nn)} / sales_marketing_spend {money(sm)}",
                "fix": f"Reach 0.75 by lifting net new ARR to {money(0.75 * sm)} at the same spend, or cutting S&M spend to {money(nn / 0.75)} at the same net new ARR." if v < 0.5 else None}
    # LTV:CAC and payback
    if need("ltv_cac", arpa_monthly=arpa, gross_margin_pct=gm, annual_churn_rate_pct=churn, cac=cac):
        if churn <= 0 or cac <= 0:
            missing["ltv_cac"] = ["annual_churn_rate_pct > 0", "cac > 0"]
        else:
            ltv = arpa * 12 * (gm / 100) / (churn / 100)
            v = ltv / cac
            st = rate(v, lambda x: x >= 3, lambda x: x < 1)
            metrics["ltv_cac"] = {"value": round(v, 1), "status": st, "threshold": ">=3 green, <1 red (heuristic)",
                "inputs": f"LTV {money(ltv)} (arpa_monthly {money(arpa)} x12 x {gm}% margin / {churn:.1f}% churn) / cac {money(cac)}",
                "fix": f"Reach 3:1 by cutting CAC to {money(ltv / 3)} or raising LTV to {money(3 * cac)} (cut churn to {arpa * 12 * gm / 100 / (3 * cac) * 100:.1f}% or lift ARPA)." if v < 1 else None}
    if need("cac_payback", cac=cac, arpa_monthly=arpa, gross_margin_pct=gm):
        contrib = arpa * gm / 100
        if contrib <= 0:
            missing["cac_payback"] = ["arpa_monthly x gross_margin_pct > 0"]
        else:
            v = cac / contrib
            st = rate(v, lambda x: x <= 18, lambda x: x > 24)
            metrics["cac_payback"] = {"value": round(v, 1), "status": st, "threshold": "<=18 months green, >24 red (heuristic)",
                "inputs": f"cac {money(cac)} / monthly gross profit per account {money(contrib)}",
                "fix": f"Reach 18 months by cutting CAC to {money(18 * contrib)} or lifting ARPA to {money(cac / 18 / (gm / 100))}/month." if v > 24 else None}
    # Burn multiple
    if need("burn_multiple", net_burn=burn, net_new_arr=nn):
        if nn <= 0:
            missing["burn_multiple"] = ["net_new_arr > 0"]
        else:
            v = burn / nn
            st = rate(v, lambda x: x <= 2, lambda x: x > 4)
            metrics["burn_multiple"] = {"value": round(v, 2), "status": st, "threshold": "<=2 green, >4 red (heuristic)",
                "inputs": f"net_burn {money(burn)} / net_new_arr {money(nn)}",
                "fix": f"Reach 2x by holding net burn to {money(2 * nn)} at this growth, or adding {money(burn / 2 - nn)} of net new ARR at this burn." if v > 4 else None}
    # Rule of 40
    if need("rule_of_40", revenue_growth_pct=growth, fcf_margin_pct=fcf):
        v = growth + fcf
        st = rate(v, lambda x: x >= 40, lambda x: x < 20)
        metrics["rule_of_40"] = {"value": round(v, 1), "status": st, "threshold": ">=40 green, <20 red (heuristic)",
            "inputs": f"growth {growth:.1f}% + fcf_margin {fcf}%",
            "fix": f"Add {40 - v:.1f} points: faster growth or a higher free-cash-flow margin." if v < 20 else None}
    # NDR
    if need("ndr", beginning_arr=beg, expansion_arr=exp, contraction_arr=con, churned_arr=chu):
        if beg <= 0:
            missing["ndr"] = ["beginning_arr > 0"]
        else:
            v = (beg + exp - con - chu) / beg * 100
            st = rate(v, lambda x: x >= 110, lambda x: x < 100)
            metrics["ndr"] = {"value": round(v, 1), "status": st, "threshold": ">=110% green, <100% red (heuristic)",
                "inputs": f"({money(beg)} + {money(exp)} expansion - {money(con)} contraction - {money(chu)} churn) / {money(beg)}",
                "fix": f"Reach 100% by adding {money(beg - (beg + exp - con - chu))} of expansion or removing that much churn/contraction." if v < 100 else None}

    if not metrics:
        raise InputError("no metric could be computed; needs e.g. " + "; ".join(
            f"{k}: {', '.join(v)}" for k, v in list(missing.items())[:3]))

    for name, m in metrics.items():
        if m["status"] == "Red":
            findings.append({"rule": name, "severity": "high",
                             "quote": f"{name} = {m['value']} ({m['inputs']})",
                             "threshold": m["threshold"], "fix": m["fix"]})
    for s in inconsist:
        findings.append({"rule": "inconsistent_input", "severity": "medium", "quote": s,
                         "threshold": "net new ARR should equal current ARR minus prior ARR (within 1%)",
                         "fix": "Correct one of the two figures; every metric that uses net_new_arr is affected."})

    return {
        "read": {"metrics_computed": len(metrics), "metrics_not_computed": len(missing)},
        "metrics": metrics, "derived_inputs": derived,
        "not_computed": {k: "needs " + ", ".join(v) for k, v in missing.items()},
        "watch": [f"{n} = {m['value']} is Yellow ({m['threshold']})" for n, m in metrics.items() if m["status"] == "Yellow"],
        "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
        "note": "Thresholds are common rules of thumb, not measured benchmarks; see references/gtm-efficiency-benchmarks.md for sources and stage adjustments.",
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render_text(r):
    L = [f"Read: {r['read']['metrics_computed']} metric(s) computed, {r['read']['metrics_not_computed']} not computed", ""]
    L.append(f"{'Metric':16s} {'Value':>8s}  {'Status':7s} Inputs")
    for n, m in r["metrics"].items():
        L.append(f"{n:16s} {m['value']:>8}  {m['status']:7s} {m['inputs']}")
    if r["derived_inputs"]:
        L += ["", "Derived from your other fields"] + [f"- {d}" for d in r["derived_inputs"]]
    if r["not_computed"]:
        L += ["", "Not computed"] + [f"- {k}: {v}" for k, v in r["not_computed"].items()]
    if r["watch"]:
        L += ["", "Watch (Yellow, not a finding)"] + [f"- {w}" for w in r["watch"]]
    if r["findings"]:
        L += ["", "Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['severity']}] {f['rule']}: {f['quote']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
        L += ["", "Next actions (ranked)"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["note"], r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Compute GTM efficiency metrics (Magic Number, LTV:CAC, CAC payback, burn multiple, Rule of 40, NDR).")
    p.add_argument("file", nargs="?", help="GTM JSON file (or use --input)")
    p.add_argument("--input", help="GTM JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.file
    if not path:
        print("BLOCKED: no input file given (positional or --input)", file=sys.stderr)
        return 2
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError) as e:
        print(f"BLOCKED: cannot read {path}: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"BLOCKED: {path} is not valid JSON: {e}", file=sys.stderr)
        return 2
    try:
        r = analyze(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
