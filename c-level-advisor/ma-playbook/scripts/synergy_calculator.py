#!/usr/bin/env python3
"""Synergy Calculator: audit and risk-weight a list of M&A synergy line items.

Input is a JSON file you supply:
  {"deal_value": 5000000,            # optional, for payback
   "one_time_costs": 600000,         # optional, integration cost to recover
   "synergies": [{"name": "...", "type": "revenue"|"cost", "annual_run_rate": 400000,
                  "confidence": 0.5, "start_month": 6, "ramp_months": 12,
                  "owner": "CRO", "metric": "cross-sell ARR from acquired accounts"}]}

Every number comes from your file: confidence is yours per line, there is no built-in
discount. Revenue run-rate is treated as revenue; set "margin" (0-1) on a revenue line to
convert it to profit, otherwise it is reported separately and not added to profit.

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""
import argparse
import json
import os
import sys


class Bad(Exception):
    pass


def load(path):
    if not os.path.isfile(path):
        raise Bad(f"file not found: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (ValueError, OSError) as e:
        raise Bad(f"{path} is not valid JSON ({e})")
    if not isinstance(d, dict) or not isinstance(d.get("synergies"), list) or not d["synergies"]:
        raise Bad(f"{path}: expected an object with a non-empty 'synergies' list")
    for k in ("deal_value", "one_time_costs"):
        if d.get(k) is not None and (not isinstance(d[k], (int, float)) or d[k] < 0):
            raise Bad(f"{path}: '{k}' must be a non-negative number")
    for n, s in enumerate(d["synergies"], 1):
        if not isinstance(s, dict):
            raise Bad(f"{path}: synergy {n} is not an object")
        nm = s.get("name") or f"#{n}"
        if s.get("type") not in ("revenue", "cost"):
            raise Bad(f"{path}: synergy '{nm}' needs type 'revenue' or 'cost'")
        for k in ("annual_run_rate", "confidence", "start_month", "ramp_months"):
            if not isinstance(s.get(k), (int, float)) or isinstance(s.get(k), bool):
                raise Bad(f"{path}: synergy '{nm}' is missing numeric '{k}' (not defaulted, supply it)")
        if s["annual_run_rate"] < 0 or not 0 < s["confidence"] <= 1:
            raise Bad(f"{path}: synergy '{nm}': annual_run_rate must be >= 0 and confidence in (0, 1]")
        if s["start_month"] < 0 or s["ramp_months"] < 0:
            raise Bad(f"{path}: synergy '{nm}': start_month and ramp_months must be >= 0")
        if s.get("margin") is not None and not 0 <= s["margin"] <= 1:
            raise Bad(f"{path}: synergy '{nm}': margin must be between 0 and 1")
    return d


def realized(s, month):
    """Fraction of run-rate reached by `month` (linear ramp)."""
    if month <= s["start_month"]:
        return 0.0
    if s["ramp_months"] == 0:
        return 1.0
    return min(1.0, (month - s["start_month"]) / s["ramp_months"])


def profit_rate(s):
    if s["type"] == "cost":
        return s["annual_run_rate"]
    return s["annual_run_rate"] * s["margin"] if s.get("margin") is not None else 0.0


def analyse(d):
    syn = d["synergies"]
    findings = []
    for s in syn:
        nm = s.get("name", "?")
        q = f"{nm}: {s['annual_run_rate']:,.0f}/yr at confidence {s['confidence']}"
        if not s.get("owner") or not s.get("metric"):
            miss = " and ".join(k for k in ("owner", "metric") if not s.get(k))
            findings.append({"rule": "untracked", "quote": q, "detail": f"no {miss}: a synergy nobody owns or measures is not a target",
                             "fix": f"Add \"owner\" (a named role) and \"metric\" (what is counted, from which system) to '{nm}'."})
        if s["type"] == "revenue" and s["confidence"] > 0.6:
            findings.append({"rule": "revenue-confidence", "quote": q,
                             "detail": "revenue synergy above 0.6 confidence (internal heuristic: revenue synergies depend on customer behaviour you do not control)",
                             "fix": f"Set confidence for '{nm}' at or below 0.6 unless you hold signed intent or pilot data, and cite it in the metric."})
        if s["type"] == "revenue" and s.get("margin") is None:
            findings.append({"rule": "no-margin", "quote": q,
                             "detail": "revenue synergy without a margin: it cannot be compared to cost savings or deal price",
                             "fix": f"Add \"margin\" (contribution margin 0-1) to '{nm}'; until then it is excluded from profit totals."})
        if s["start_month"] + s["ramp_months"] > 36:
            findings.append({"rule": "slow-ramp", "quote": f"{nm}: starts month {s['start_month']}, ramps {s['ramp_months']} months",
                             "detail": "full run-rate lands after month 36 (internal heuristic: beyond that it is hope, not plan)",
                             "fix": f"Cut scope of '{nm}' to what lands by month 36, or exclude it from the case."})
    rev_raw = sum(s["annual_run_rate"] for s in syn if s["type"] == "revenue")
    cost_raw = sum(s["annual_run_rate"] for s in syn if s["type"] == "cost")
    cost_w = sum(s["annual_run_rate"] * s["confidence"] for s in syn if s["type"] == "cost")
    rev_w = sum(s["annual_run_rate"] * s["confidence"] for s in syn if s["type"] == "revenue")
    profit_w = sum(profit_rate(s) * s["confidence"] for s in syn)
    horizon = 36
    timeline = []
    for m in (6, 12, 18, 24, 36):
        timeline.append({"month": m, "weighted_profit_run_rate": round(sum(profit_rate(s) * s["confidence"] * realized(s, m) for s in syn))})
    out = {
        "read": {"synergies": len(syn), "revenue_lines": len([s for s in syn if s["type"] == "revenue"]),
                 "cost_lines": len([s for s in syn if s["type"] == "cost"])},
        "totals": {"cost_raw_annual": round(cost_raw), "cost_weighted_annual": round(cost_w),
                   "revenue_raw_annual": round(rev_raw), "revenue_weighted_annual": round(rev_w),
                   "weighted_profit_run_rate_annual": round(profit_w)},
        "timeline": timeline, "deal": None, "findings": findings,
    }
    dv, otc = d.get("deal_value"), d.get("one_time_costs")
    if otc is None:
        findings.append({"rule": "no-one-time-costs", "quote": "one_time_costs not provided",
                         "detail": "integration costs (severance, migration, retention) were not netted; payback would be overstated",
                         "fix": "Add \"one_time_costs\" (total integration spend in the same currency) to the input file."})
    if dv:
        share = profit_w / dv
        out["deal"] = {"deal_value": dv, "weighted_profit_run_rate_as_pct_of_deal": round(share * 100, 1)}
        if profit_w > 0 and otc is not None:
            pay = (otc / profit_w) * 12
            out["deal"]["months_to_recover_one_time_costs_at_full_run_rate"] = round(pay, 1)
        if cost_w and profit_w and cost_w / profit_w < 0.5:
            findings.append({"rule": "revenue-led-case", "quote": f"cost synergies are {cost_w / profit_w * 100:.0f}% of weighted profit synergies",
                             "detail": "the case leans on revenue synergies (internal heuristic: under 50% cost-backed is fragile)",
                             "fix": "Re-price the deal on cost synergies alone, and treat revenue synergies as upside."})
        if profit_w == 0:
            findings.append({"rule": "no-profit-synergy", "quote": f"weighted profit synergies = 0 against deal value {dv:,.0f}",
                             "detail": "no cost lines and no revenue margins: nothing offsets the price",
                             "fix": "Add cost synergies or margins on revenue lines."})
    order = {"untracked": 0, "revenue-led-case": 1, "no-profit-synergy": 1, "revenue-confidence": 2, "slow-ramp": 3, "no-margin": 4, "no-one-time-costs": 5}
    findings.sort(key=lambda f: order[f["rule"]])
    acts, seen = [], set()
    for f in findings:
        if f["rule"] not in seen and len(acts) < 3:
            seen.add(f["rule"])
            acts.append(f["fix"])
    out["next_actions"] = acts
    out["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue(s)"
    return out


def print_text(r):
    print(f"Read: {r['read']['synergies']} synergy lines ({r['read']['cost_lines']} cost, {r['read']['revenue_lines']} revenue)")
    t = r["totals"]
    print(f"Cost synergies/yr: raw {t['cost_raw_annual']:,} -> confidence-weighted {t['cost_weighted_annual']:,}")
    print(f"Revenue synergies/yr: raw {t['revenue_raw_annual']:,} -> confidence-weighted {t['revenue_weighted_annual']:,} (revenue, not profit)")
    print(f"Weighted profit run-rate/yr (cost + revenue x margin): {t['weighted_profit_run_rate_annual']:,}")
    print("Weighted profit run-rate by month: " + ", ".join(f"m{x['month']}={x['weighted_profit_run_rate']:,}" for x in r["timeline"]))
    if r["deal"]:
        for k, v in r["deal"].items():
            print(f"  {k}: {v}")
    for n, f in enumerate(r["findings"], 1):
        print(f"\n{n}. [{f['rule']}] {f['quote']}\n   Why: {f['detail']}\n   Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for n, a in enumerate(r["next_actions"], 1):
            print(f"  {n}. {a}")
    print(f"\n{r['verdict']}")


def main():
    ap = argparse.ArgumentParser(description="Audit and risk-weight M&A synergy line items from a JSON file. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="synergies JSON file")
    ap.add_argument("--input", dest="input_opt", help="same as the positional file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise Bad("no input file given: synergy_calculator.py FILE.json")
        r = analyse(load(path))
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_text(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
