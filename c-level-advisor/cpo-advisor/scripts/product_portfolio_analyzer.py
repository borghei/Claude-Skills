#!/usr/bin/env python3
"""Product Portfolio Analyzer - BCG classification, investment posture and alignment.

Reads {"company", "growth_threshold_pct" (default 20), "share_threshold" (default 1.0),
"products": [{"name", "growth_rate_pct", "relative_market_share", "revenue",
"engineering_investment_pct", "retention_trend", optional "d30_retention_pct",
"quarters_as_qm"}]}. Missing required product fields exit 2; nothing is defaulted.

Usage:
    python3 product_portfolio_analyzer.py portfolio.json
    python3 product_portfolio_analyzer.py --input portfolio.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse

from cpo_common import InputError, add_common_args, number, run

REQUIRED = ["name", "growth_rate_pct", "relative_market_share", "revenue",
            "engineering_investment_pct", "retention_trend"]
TRENDS = ("improving", "stable", "declining")
# Posture -> engineering share bounds (percent). Internal heuristics, 2026.
BOUNDS = {"Invest": (25, None), "Maintain": (10, 30), "Harvest": (None, 15), "Kill": (None, 10)}


def classify(growth, share, g_thr, s_thr):
    hg, hs = growth >= g_thr, share >= s_thr
    return "Star" if hg and hs else "Cash Cow" if hs else "Question Mark" if hg else "Dog"


def posture_for(bcg, trend):
    if bcg == "Star":
        return "Invest"
    if bcg == "Cash Cow":
        return "Harvest" if trend == "declining" else "Maintain"
    if bcg == "Question Mark":
        return "Invest" if trend == "improving" else "Kill"
    return "Kill"


def analyze(data, args):
    raw = data.get("products")
    if not isinstance(raw, list) or not raw:
        raise InputError('"products" must be a non-empty list')
    g_thr = number(data.get("growth_threshold_pct", 20), "growth_threshold_pct")
    s_thr = number(data.get("share_threshold", 1.0), "share_threshold", 0)
    prods = []
    for i, p in enumerate(raw, 1):
        if not isinstance(p, dict):
            raise InputError(f"products[{i}] must be an object")
        missing = [k for k in REQUIRED if k not in p]
        if missing:
            raise InputError(f"products[{i}] ({p.get('name', 'unnamed')}) is missing: {', '.join(missing)}")
        if not isinstance(p["name"], str) or not p["name"].strip():
            raise InputError(f"products[{i}].name must be a non-empty string")
        n = p["name"]
        if p["retention_trend"] not in TRENDS:
            raise InputError(f'"{n}".retention_trend must be one of {", ".join(TRENDS)}')
        prods.append({
            "name": n,
            "growth": number(p["growth_rate_pct"], f'"{n}".growth_rate_pct'),
            "share": number(p["relative_market_share"], f'"{n}".relative_market_share', 0),
            "revenue": number(p["revenue"], f'"{n}".revenue', 0),
            "eng": number(p["engineering_investment_pct"], f'"{n}".engineering_investment_pct', 0, 100),
            "trend": p["retention_trend"],
            "d30": number(p["d30_retention_pct"], f'"{n}".d30_retention_pct', 0, 100) if "d30_retention_pct" in p else None,
            "qm_q": number(p["quarters_as_qm"], f'"{n}".quarters_as_qm', 0) if "quarters_as_qm" in p else None,
        })
    total_rev = sum(p["revenue"] for p in prods)
    if total_rev <= 0:
        raise InputError("total revenue is 0; revenue shares cannot be computed")

    findings, out = [], []
    for p in prods:
        bcg = classify(p["growth"], p["share"], g_thr, s_thr)
        posture = posture_for(bcg, p["trend"])
        rev_pct = round(p["revenue"] / total_rev * 100, 1)
        lo, hi = BOUNDS[posture]
        eng = p["eng"]
        issue = None
        if lo is not None and eng < lo:
            issue = f"{eng}% engineering is below the {lo}% floor for {posture}"
            fix = f'move at least {lo - eng:g} points of engineering capacity to "{p["name"]}" (take it from Kill/Harvest products), or lower its posture'
        elif hi is not None and eng > hi:
            issue = f"{eng}% engineering is above the {hi}% ceiling for {posture}"
            fix = f'cut "{p["name"]}" by {eng - hi:g} points of engineering and reassign to an Invest product'
        if issue:
            findings.append({"product": p["name"], "rule": "misaligned_investment", "quote": f'{p["name"]}: {issue}',
                             "threshold": "posture bounds (internal heuristic)", "fix": fix})
        if bcg == "Question Mark" and p["qm_q"] is not None and p["qm_q"] > 2:
            findings.append({"product": p["name"], "rule": "stale_question_mark",
                             "quote": f'{p["name"]}: Question Mark for {p["qm_q"]:g} quarters',
                             "threshold": "more than 2 quarters",
                             "fix": f'decide this quarter: fund "{p["name"]}" to reach share >= {s_thr}x or set a sunset date'})
        if bcg == "Dog":
            findings.append({"product": p["name"], "rule": "kill_candidate",
                             "quote": f'{p["name"]}: growth {p["growth"]}% < {g_thr}% and share {p["share"]}x < {s_thr}x',
                             "threshold": "BCG Dog",
                             "fix": f'set a sunset date and migration plan for "{p["name"]}", or document the strategic reason to keep it'})
        out.append({"name": p["name"], "bcg": bcg, "posture": posture, "revenue_pct": rev_pct,
                    "growth_rate_pct": p["growth"], "relative_market_share": p["share"],
                    "engineering_investment_pct": eng, "d30_retention_pct": p["d30"],
                    "retention_trend": p["trend"], "aligned": issue is None})

    eng_total = sum(p["eng"] for p in prods)
    if eng_total > 100:
        findings.append({"product": "ALL", "rule": "engineering_over_100",
                         "quote": f"engineering shares sum to {eng_total:g}%", "threshold": "<= 100%",
                         "fix": "correct engineering_investment_pct so the shares sum to at most 100"})
    invest_rev = round(sum(p["revenue_pct"] for p in out if p["posture"] == "Invest"), 1)
    kill_eng = round(sum(p["engineering_investment_pct"] for p in out if p["posture"] == "Kill"), 1)
    if invest_rev < 40:
        findings.append({"product": "ALL", "rule": "low_invest_revenue",
                         "quote": f"{invest_rev}% of revenue from Invest products",
                         "threshold": "< 40% unhealthy, > 60% healthy (portfolio scorecard, internal heuristic)",
                         "fix": "revenue is concentrated in non-growth products; fund the best Question Mark or Star to reach 40%+ of revenue within the plan horizon"})
    if kill_eng > 20:
        findings.append({"product": "ALL", "rule": "kill_engineering_high",
                         "quote": f"{kill_eng}% of engineering on Kill-posture products",
                         "threshold": "> 20% unhealthy, < 10% healthy (internal heuristic)",
                         "fix": "reassign engineers from Kill products to Invest products this quarter"})

    actions = []
    for f in findings:
        if f["fix"] not in actions:
            actions.append(f["fix"])
    bcg_dist = {k: sum(1 for p in out if p["bcg"] == k) for k in ("Star", "Cash Cow", "Question Mark", "Dog")}
    post_dist = {k: sum(1 for p in out if p["posture"] == k) for k in BOUNDS}
    return {
        "company": data.get("company"),
        "read": {"products": len(out), "total_revenue": total_rev, "growth_threshold_pct": g_thr, "share_threshold": s_thr},
        "products": out, "bcg_distribution": bcg_dist, "posture_distribution": post_dist,
        "invest_revenue_pct": invest_rev, "kill_engineering_pct": kill_eng,
        "findings": findings, "next_actions": actions[:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render(r):
    L = [f"{r['verdict']}  company={r['company'] or 'not given'}",
         f"Read: {r['read']['products']} products, total revenue {r['read']['total_revenue']:,.0f}; "
         f"BCG cut-offs growth >= {r['read']['growth_threshold_pct']:g}%, share >= {r['read']['share_threshold']:g}x",
         f"Invest products carry {r['invest_revenue_pct']}% of revenue; Kill products hold {r['kill_engineering_pct']}% of engineering", "",
         "| Product | BCG | Posture | Revenue % | Eng % | Aligned |", "|---|---|---|---|---|---|"]
    for p in r["products"]:
        L.append(f"| {p['name']} | {p['bcg']} | {p['posture']} | {p['revenue_pct']} | {p['engineering_investment_pct']:g} | {'yes' if p['aligned'] else 'NO'} |")
    if r["findings"]:
        L += ["", "## Findings"]
        for f in r["findings"]:
            L += [f"- [{f['rule']}] {f['quote']} (rule: {f['threshold']})", f"  Fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="BCG classification and investment alignment for a product portfolio. Exit 0 clean, 1 findings, 2 bad input.")
    add_common_args(p, "a portfolio file")
    run(p, analyze, render)


if __name__ == "__main__":
    main()
