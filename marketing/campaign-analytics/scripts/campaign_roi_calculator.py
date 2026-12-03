#!/usr/bin/env python3
"""
Campaign ROI Calculator - ROI, ROAS, CPA, CPL, CAC, CTR, CVR from your own numbers.

Judges each campaign against break-even maths and against targets YOU supply
(top-level "targets" or per-campaign "targets"). It carries no built-in industry
benchmarks: those were unsourced and are not applied.

Input JSON:
  {"targets": {"min_roas": 3, "max_cpa": 60, "max_cpl": 25, "gross_margin_pct": 40},
   "campaigns": [{"name": "...", "channel": "email", "spend": 5000, "revenue": 25000,
                  "impressions": 50000, "clicks": 2500, "leads": 300, "customers": 45}]}
Only "spend" is required. Missing optional fields are reported as missing, never
scored as zero. With gross_margin_pct, loss is judged on margin, not on revenue.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python campaign_roi_calculator.py campaign_data.json
    python campaign_roi_calculator.py campaign_data.json --format json
"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional

OPTIONAL = ("revenue", "impressions", "clicks", "leads", "customers")


def div(n: float, d: float) -> Optional[float]:
    return None if d == 0 else n / d


def rnd(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(v, 2)


def num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return None
    return float(v)


def read_campaign(c: Any, idx: int) -> Dict[str, Any]:
    """Validate one campaign. Raises ValueError (exit 2) on unusable records."""
    if not isinstance(c, dict):
        raise ValueError(f"campaign #{idx + 1} is not an object")
    name = c.get("name") if isinstance(c.get("name"), str) and c.get("name").strip() else f"campaign #{idx + 1}"
    spend = num(c.get("spend"))
    if spend is None or spend < 0:
        raise ValueError(f"'{name}': spend = {json.dumps(c.get('spend'))}; spend is required and must be a number >= 0")
    out: Dict[str, Any] = {"name": name, "channel": c.get("channel") if isinstance(c.get("channel"), str) else "unspecified",
                           "spend": spend, "targets": c.get("targets") if isinstance(c.get("targets"), dict) else {},
                           "missing": [], "raw": {}}
    for k in OPTIONAL:
        if k not in c or c[k] is None:
            out["missing"].append(k)
            out[k] = None
            continue
        v = num(c[k])
        if v is None or v < 0:
            raise ValueError(f"'{name}': {k} = {json.dumps(c[k])}; must be a number >= 0 (omit it if unknown)")
        out[k] = v
    return out


def analyse(c: Dict[str, Any], global_targets: Dict[str, Any]) -> Dict[str, Any]:
    t = dict(global_targets)
    t.update(c["targets"])
    name, spend = c["name"], c["spend"]
    rev, imp, clk, leads, cust = c["revenue"], c["impressions"], c["clicks"], c["leads"], c["customers"]

    def ratio(a, b):
        return None if a is None or b is None else div(a, b)

    roas = ratio(rev, spend)
    profit = None if rev is None else rev - spend
    roi = None if rev is None or spend == 0 else (rev - spend) / spend * 100
    cpa = ratio(spend, cust)
    cpl = ratio(spend, leads)
    ctr = None if ratio(clk, imp) is None else ratio(clk, imp) * 100
    cvr = None if ratio(cust, leads) is None else ratio(cust, leads) * 100
    cpc = ratio(spend, clk)
    cpm = None if ratio(spend, imp) is None else ratio(spend, imp) * 1000
    click_to_lead = None if ratio(leads, clk) is None else ratio(leads, clk) * 100

    findings: List[Dict[str, str]] = []

    def add(problem, rule, fix):
        findings.append({"campaign": name, "problem": problem, "rule": rule, "fix": fix})

    if rev is None:
        add("revenue is missing", "ROI and ROAS need attributed revenue (not scored as zero)",
            f"add \"revenue\" for {name}; if unknown use customers x average order value and label it an estimate")
    # internal consistency
    if clk is not None and imp is not None and clk > imp:
        add(f"clicks = {clk:,.0f} exceeds impressions = {imp:,.0f}", "clicks cannot exceed impressions",
            "re-export both from the same platform and date range")
    if leads is not None and clk is not None and leads > clk:
        add(f"leads = {leads:,.0f} exceeds clicks = {clk:,.0f}", "leads normally cannot exceed clicks for one campaign",
            "count only leads attributed to this campaign's clicks, or fix the click count")
    if cust is not None and leads is not None and cust > leads:
        add(f"customers = {cust:,.0f} exceeds leads = {leads:,.0f}", "customers cannot exceed leads in a lead-to-customer funnel",
            "count only customers that came from these leads, or fix the lead count")

    margin = num(t.get("gross_margin_pct"))
    if margin is not None and not (0 < margin <= 100):
        raise ValueError(f"'{name}': gross_margin_pct = {margin}; must be > 0 and <= 100")
    if rev is not None:
        if margin:
            contribution = rev * margin / 100 - spend
            be_roas = 100 / margin
            if contribution < 0:
                add(f"revenue ${rev:,.2f} at {margin:g}% margin = ${rev * margin / 100:,.2f} contribution vs spend ${spend:,.2f} "
                    f"(ROAS {roas:.2f}x, loss ${-contribution:,.2f})",
                    f"contribution below spend; break-even ROAS = 100 / margin = {be_roas:.2f}x",
                    f"reach ${spend * be_roas:,.2f} revenue at this spend, or cut spend to at most ${rev * margin / 100:,.2f}")
        elif rev < spend:
            extra = f", or keep CPA under ${rev / cust:,.2f}" if cust else ""
            add(f"revenue ${rev:,.2f} is below spend ${spend:,.2f} (ROAS {roas:.2f}x, net -${spend - rev:,.2f})",
                "ROAS below 1.0x loses money even before cost of goods",
                f"lift revenue to ${spend:,.2f} at this spend, or cut spend to at most ${rev:,.2f}{extra}")
    mr, mc, ml = num(t.get("min_roas")), num(t.get("max_cpa")), num(t.get("max_cpl"))
    if mr is not None and roas is not None and roas < mr:
        add(f"ROAS {roas:.2f}x vs your target {mr:g}x", "below your min_roas target",
            f"reach ${spend * mr:,.2f} revenue at this spend, or cut spend to ${rev / mr:,.2f} at current revenue")
    if mc is not None and cpa is not None and cpa > mc:
        add(f"CPA ${cpa:,.2f} vs your target ${mc:,.2f}", "above your max_cpa target",
            f"need {spend / mc:,.0f} customers at this spend (have {cust:,.0f}), or cut spend to ${mc * cust:,.2f}")
    if ml is not None and cpl is not None and cpl > ml:
        add(f"CPL ${cpl:,.2f} vs your target ${ml:,.2f}", "above your max_cpl target",
            f"need {spend / ml:,.0f} leads at this spend (have {leads:,.0f}), or cut spend to ${ml * leads:,.2f}")

    return {
        "name": name, "channel": c["channel"],
        "metrics": {"spend": rnd(spend), "revenue": rnd(rev), "profit": rnd(profit), "roi_pct": rnd(roi), "roas": rnd(roas),
                    "cpa": rnd(cpa), "cpl": rnd(cpl), "cac": rnd(cpa), "ctr_pct": rnd(ctr), "cvr_pct": rnd(cvr),
                    "cpc": rnd(cpc), "cpm": rnd(cpm), "lead_conversion_rate_pct": rnd(click_to_lead),
                    "impressions": imp, "clicks": clk, "leads": leads, "customers": cust},
        "not_provided": c["missing"],
        "targets_applied": {k: v for k, v in t.items() if num(v) is not None},
        "findings": findings,
    }


def portfolio(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    def tot(key, rows):
        vals = [r["metrics"][key] for r in rows if r["metrics"][key] is not None]
        return sum(vals) if vals else None

    spend = sum(r["metrics"]["spend"] for r in results)
    with_rev = [r for r in results if r["metrics"]["revenue"] is not None]
    rev = tot("revenue", with_rev)
    rev_spend = sum(r["metrics"]["spend"] for r in with_rev)
    channels: Dict[str, Dict[str, float]] = {}
    for r in with_rev:
        ch = channels.setdefault(r["channel"], {"spend": 0.0, "revenue": 0.0})
        ch["spend"] += r["metrics"]["spend"]
        ch["revenue"] += r["metrics"]["revenue"]
    ranked = sorted([r for r in with_rev if r["metrics"]["roi_pct"] is not None], key=lambda r: r["metrics"]["roi_pct"], reverse=True)
    return {
        "campaigns": len(results), "campaigns_with_revenue": len(with_rev),
        "total_spend": rnd(spend), "total_revenue": rnd(rev),
        "roi_pct_on_campaigns_with_revenue": rnd(None if not rev_spend else (rev - rev_spend) / rev_spend * 100),
        "roas_on_campaigns_with_revenue": rnd(None if not rev_spend else rev / rev_spend),
        "best_roi_campaign": ranked[0]["name"] if ranked else None,
        "worst_roi_campaign": ranked[-1]["name"] if len(ranked) > 1 else None,
        "channels": {k: {"spend": rnd(v["spend"]), "revenue": rnd(v["revenue"]), "roas": rnd(div(v["revenue"], v["spend"]))}
                     for k, v in sorted(channels.items())},
        "flagged_campaigns": [r["name"] for r in results if r["findings"]],
    }


def money(v):
    return "n/a" if v is None else f"${v:,.2f}"


def format_text(res: Dict[str, Any]) -> str:
    p = res["portfolio"]
    L = ["=" * 70, "CAMPAIGN ROI ANALYSIS", "=" * 70,
         f"Read: {p['campaigns']} campaigns ({p['campaigns_with_revenue']} with revenue)", "",
         "PORTFOLIO",
         f"  Spend {money(p['total_spend'])}   Revenue {money(p['total_revenue'])}   "
         f"ROAS {p['roas_on_campaigns_with_revenue'] if p['roas_on_campaigns_with_revenue'] is not None else 'n/a'}x   "
         f"ROI {p['roi_pct_on_campaigns_with_revenue'] if p['roi_pct_on_campaigns_with_revenue'] is not None else 'n/a'}%"]
    if p["best_roi_campaign"]:
        L.append(f"  Best ROI: {p['best_roi_campaign']}" + (f"   Worst ROI: {p['worst_roi_campaign']}" if p["worst_roi_campaign"] else ""))
    for c in res["campaigns"]:
        m = c["metrics"]
        L += ["", "-" * 70, f"CAMPAIGN: {c['name']}  (channel: {c['channel']})", "-" * 70]
        for label, key, fmt in (("Spend", "spend", money), ("Revenue", "revenue", money), ("Profit", "profit", money),
                                ("ROI %", "roi_pct", str), ("ROAS", "roas", str), ("CPA / CAC", "cpa", money), ("CPL", "cpl", money),
                                ("CTR %", "ctr_pct", str), ("Lead-to-customer %", "cvr_pct", str),
                                ("CPC", "cpc", money), ("CPM", "cpm", money), ("Click-to-lead %", "lead_conversion_rate_pct", str)):
            if m[key] is not None:
                L.append(f"  {label:<20} {fmt(m[key]):>14}")
        if c["not_provided"]:
            L.append(f"  not provided: {', '.join(c['not_provided'])}")
        if c["findings"]:
            L.append("  FINDINGS")
            for i, f in enumerate(c["findings"], 1):
                L += [f"    {i}. {f['problem']}", f"       rule: {f['rule']}", f"       fix:  {f['fix']}"]
    L += ["", res["verdict"]]
    return "\n".join(L)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Campaign ROI, ROAS, CPA, CPL, CAC, CTR from your data, judged against break-even and your own "
                    "targets. Exit 0 clean, 1 findings, 2 unusable input.",
        epilog="Example: python campaign_roi_calculator.py campaigns.json --format json")
    parser.add_argument("input_file", help="Path to JSON file containing campaign data")
    parser.add_argument("--format", choices=["json", "text"], default="text", dest="output_format", help="Output format (default: text)")
    parser.add_argument("--json", action="store_const", const="json", dest="output_format", help="Alias for --format json")
    args = parser.parse_args()
    try:
        with open(args.input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        print(f"Error: cannot read {args.input_file}: {e}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"Error: invalid JSON in {args.input_file}: {e}", file=sys.stderr)
        sys.exit(2)
    try:
        if not isinstance(data, dict) or not isinstance(data.get("campaigns"), list) or not data["campaigns"]:
            raise ValueError("input must be a JSON object with a non-empty 'campaigns' array")
        gt = data.get("targets") if isinstance(data.get("targets"), dict) else {}
        results = [analyse(read_campaign(c, i), gt) for i, c in enumerate(data["campaigns"])]
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)
    n = sum(len(r["findings"]) for r in results)
    out = {"verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
           "portfolio": portfolio(results), "campaigns": results}
    print(json.dumps(out, indent=2) if args.output_format == "json" else format_text(out))
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
