#!/usr/bin/env python3
"""
Strategic Position Analyzer - score a company's self-assessed strategic factors, flag the
weak ones, read the industry's competitive forces and product portfolio, and rank the
initiatives that would close the biggest gaps.

Reads a JSON file (schema in --help and SKILL.md). Factors and forces are scored 0-100 by
the leadership team. Missing factors are reported as missing and left out of every score.

Usage:
    python3 strategy_analyzer.py company.json
    python3 strategy_analyzer.py company.json --format json
    python3 strategy_analyzer.py --demo

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

PILLARS = {
    "market_position": (0.25, ["market_share", "brand_strength", "competitive_advantage", "customer_loyalty"]),
    "financial_health": (0.25, ["revenue_growth", "profitability", "cash_flow", "unit_economics"]),
    "operational_excellence": (0.20, ["efficiency", "quality", "scalability", "innovation"]),
    "organizational_capability": (0.20, ["talent", "culture", "leadership", "agility"]),
    "growth_potential": (0.10, ["market_size", "expansion_opportunities", "product_pipeline", "partnerships"]),
}
FORCES = ["rivalry", "suppliers", "buyers", "substitutes", "new_entrants"]

# Internal heuristics on the 0-100 self-assessment scale, not external benchmarks.
WEAK_FACTOR = 40          # factor below this is a finding
WEAK_PILLAR = 50          # pillar average below this is a finding when no factor in it is already flagged
INITIATIVE_PILLAR = 60    # pillars below this get a ranked initiative
STRONG_FORCE = 70         # a competitive force at or above this is a finding
MIN_COVERAGE = 0.75       # share of the 20 factors needed before the picture is complete
SCORE_COVERAGE = 0.50     # below this share no overall score is shown
# Growth-share matrix cut-offs as conventionally taught: 10% market growth, relative share 1.0.
HIGH_GROWTH_PCT = 10.0
HIGH_REL_SHARE = 1.0

FACTOR_FIX = {
    "market_share": "Pick the segment where you win the most deals, set a quarterly share-of-new-logos target there, and stop chasing segments with a below-average win rate.",
    "brand_strength": "Name the one category claim you want to own and run every launch and case study against it for two quarters; track unaided recall in win/loss interviews.",
    "competitive_advantage": "Write down the advantage a competitor cannot copy within 12 months; if there is none, fund the one product bet that would create it and cut parity work.",
    "customer_loyalty": "Review the last 20 churned or downgraded accounts, fix the most-cited cause, and give one executive ownership of net revenue retention.",
    "revenue_growth": "Split growth into new, expansion and churned revenue and move next quarter's budget to the line with the shortest payback.",
    "profitability": "Rank products and segments by contribution margin and reprice or stop the bottom one this quarter.",
    "cash_flow": "Build a 13-week cash forecast, shorten collection terms, and set a minimum-cash trigger that freezes discretionary spend.",
    "unit_economics": "Compute CAC payback by channel and pause any channel above your payback target until it is fixed.",
    "efficiency": "Map the three slowest cross-team handoffs, remove one approval step from each, and measure cycle time before and after.",
    "quality": "Track defect escape rate and customer-reported incidents weekly; make the top recurring cause the next sprint's first item.",
    "scalability": "Load-test systems and processes at 3x current volume and fund the first bottleneck that breaks.",
    "innovation": "Ring-fence a fixed share of product capacity for experiments, each with a success metric and a kill date.",
    "talent": "List the five roles whose vacancy would stall the plan; give each a named successor or an open requisition this quarter.",
    "culture": "Run a pulse survey, publish the results, and commit to one visible change within 30 days.",
    "leadership": "Assign one accountable executive per company priority with a monthly review against a measurable target.",
    "agility": "Measure idea-to-release time for the last five initiatives and remove the stage that added the most delay.",
    "market_size": "Rebuild the serviceable market bottom-up (reachable accounts x price) and drop segments too small to reach the revenue goal.",
    "expansion_opportunities": "Score adjacent segments or regions on fit and cost to enter and run one low-cost test in the top candidate.",
    "product_pipeline": "Fill the next two quarters of roadmap with bets tied to a revenue or retention target, each with an owner.",
    "partnerships": "Pick two partners that already sell to your buyers and agree a joint pipeline target for one quarter.",
}
FORCE_FIX = {
    "rivalry": "Compete in the segment where you win most on the dimension rivals ignore; do not cut list price across the board.",
    "suppliers": "Qualify a second source for the input with the most pricing power and negotiate a multi-year price cap.",
    "buyers": "Cap any single customer's share of revenue and add switching value (integrations, stored data) to the largest accounts.",
    "substitutes": "Quantify cost and outcome against the closest substitute and lead sales conversations with that comparison.",
    "new_entrants": "Raise the barriers you control: exclusive distribution, multi-year contracts, or data that improves with use.",
}
PILLAR_INITIATIVE = {
    "market_position": "Differentiation and share programme",
    "financial_health": "Profitability and cash programme",
    "operational_excellence": "Operating-model fix",
    "organizational_capability": "Talent and leadership programme",
    "growth_potential": "Growth-option search",
}

EPILOG = """\
input schema (JSON object; every score is 0-100, higher = stronger):
  company                     text, optional
  market_position             {market_share, brand_strength, competitive_advantage, customer_loyalty}
  financial_health            {revenue_growth, profitability, cash_flow, unit_economics}
  operational_excellence      {efficiency, quality, scalability, innovation}
  organizational_capability   {talent, culture, leadership, agility}
  growth_potential            {market_size, expansion_opportunities, product_pipeline, partnerships}
  competitive_forces          optional {rivalry, suppliers, buyers, substitutes, new_entrants}
                              0-100, higher = stronger force = less attractive industry
  products                    optional list of {name, market_growth_pct, relative_market_share}
                              relative share = your share / largest competitor's share
  swot                        optional {strengths, weaknesses, opportunities, threats}: lists of text,
                              echoed into the report
  At least one factor is required. Unknown keys are listed as ignored.

thresholds (internal heuristics on the self-assessment scale, not external benchmarks):
  factor below 40                         -> finding
  pillar below 50 (no factor flagged)     -> finding
  fewer than 15 of 20 factors scored      -> finding; below 10 no overall score is shown
  competitive force at or above 70        -> finding
  product with market growth < 10% and relative share < 1.0 (conventional growth-share
  matrix cut-offs)                        -> finding

exit codes: 0 no findings, 1 findings to act on, 2 unusable input
"""

DEMO = {
    "company": "DEMO DATA - Example Co",
    "market_position": {"market_share": 35, "brand_strength": 65, "competitive_advantage": 70, "customer_loyalty": 60},
    "financial_health": {"revenue_growth": 45, "profitability": 38, "cash_flow": 55, "unit_economics": 60},
    "organizational_capability": {"talent": 70, "culture": 65, "leadership": 75, "agility": 60},
    "growth_potential": {"market_size": 80, "expansion_opportunities": 70, "product_pipeline": 60, "partnerships": 55},
    "competitive_forces": {"rivalry": 72, "suppliers": 40, "buyers": 60, "substitutes": 50, "new_entrants": 45},
}


class InputError(Exception):
    """The input cannot be analysed; message is one line for the user."""


def load_input(path: str) -> dict:
    if path == "-":
        label, text = "stdin", sys.stdin.read()
    else:
        p, label = Path(path), path
        if not p.is_file():
            raise InputError(f"{path}: file not found")
        try:
            text = p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"{path}: cannot read ({exc.__class__.__name__})")
    if not text.strip():
        raise InputError(f"{label}: input is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{label}: not valid JSON (line {exc.lineno}: {exc.msg})")
    if not isinstance(data, dict):
        raise InputError(f"{label}: top level must be a JSON object")
    return data


def score(v, where: str, lo: float = 0, hi: float | None = 100) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{where} must be a number, got {json.dumps(v)}")
    if v < lo or (hi is not None and v > hi):
        raise InputError(f"{where} must be between {lo} and {hi}, got {v}" if hi is not None else f"{where} must be >= {lo}, got {v}")
    return float(v)


def parse(data: dict) -> tuple[dict, list[str], list[str], list[str]]:
    """Validated model plus lists of what was read, what was missing and what was ignored."""
    read, missing, ignored = [], [], []
    known = set(PILLARS) | {"company", "competitive_forces", "products", "swot"}
    ignored += [k for k in data if k not in known]
    pillars = {}
    for pillar, (_, factors) in PILLARS.items():
        block = data.get(pillar)
        if block is None:
            block = {}
        if not isinstance(block, dict):
            raise InputError(f"{pillar} must be an object of factor scores")
        ignored += [f"{pillar}.{k}" for k in block if k not in factors]
        pillars[pillar] = {f: score(block[f], f"{pillar}.{f}") for f in factors if block.get(f) is not None}
        missing += [f"{pillar}.{f}" for f in factors if block.get(f) is None]
    n = sum(len(v) for v in pillars.values())
    if n == 0:
        raise InputError("no factor scores found: add at least one pillar object (see --help)")
    read.append(f"{n} of 20 factors")

    forces_raw = data.get("competitive_forces")
    forces = {}
    if forces_raw is not None:
        if not isinstance(forces_raw, dict):
            raise InputError("competitive_forces must be an object")
        forces = {f: score(forces_raw[f], f"competitive_forces.{f}") for f in FORCES if forces_raw.get(f) is not None}
        ignored += [f"competitive_forces.{k}" for k in forces_raw if k not in FORCES]
    missing += [f"competitive_forces.{f}" for f in FORCES if f not in forces]
    if forces:
        read.append(f"{len(forces)} of 5 competitive forces")

    products = []
    raw = data.get("products")
    if raw is not None:
        if not isinstance(raw, list):
            raise InputError("products must be a list of objects")
        for i, p in enumerate(raw, 1):
            if not isinstance(p, dict) or not isinstance(p.get("name"), str):
                raise InputError(f"products[{i}] needs a text 'name'")
            g, s = p.get("market_growth_pct"), p.get("relative_market_share")
            if g is None or s is None:
                missing.append(f"products[{i}] '{p['name']}': " + " and ".join(
                    k for k, v in (("market_growth_pct", g), ("relative_market_share", s)) if v is None) + " (not classified)")
                continue
            products.append({"name": p["name"], "growth": score(g, f"products[{i}].market_growth_pct", lo=-100, hi=None),
                             "share": score(s, f"products[{i}].relative_market_share", hi=None)})
        read.append(f"{len(products)} product(s) classified")
    else:
        missing.append("products: portfolio not classified")

    swot = {}
    raw = data.get("swot")
    if isinstance(raw, dict):
        for k in ("strengths", "weaknesses", "opportunities", "threats"):
            items = raw.get(k)
            if isinstance(items, list) and items:
                swot[k] = [str(x) for x in items]
            else:
                missing.append(f"swot.{k}")
        read.append(f"SWOT ({sum(len(v) for v in swot.values())} items)")
    elif raw is None:
        missing.append("swot: not echoed")
    else:
        raise InputError("swot must be an object of four lists")
    return ({"company": str(data.get("company") or "Company"), "pillars": pillars, "forces": forces,
             "products": products, "swot": swot}, read, missing, ignored)


def level(s: float) -> str:
    return "Excellent" if s >= 80 else "Strong" if s >= 70 else "Adequate" if s >= 50 else "Weak" if s >= 30 else "Critical"


def analyse(m: dict, missing: list) -> dict:
    pillar_rows, findings = {}, []
    scored = 0
    for pillar, (weight, factors) in PILLARS.items():
        vals = m["pillars"][pillar]
        scored += len(vals)
        avg = sum(vals.values()) / len(vals) if vals else None
        pillar_rows[pillar] = {"score": round(avg, 1) if avg is not None else None, "weight": weight,
                               "factors_scored": len(vals), "level": level(avg) if avg is not None else "not scored"}
        weak = [(f, v) for f, v in vals.items() if v < WEAK_FACTOR]
        for f, v in weak:
            findings.append({"rule": "weak-factor", "priority": weight * (100 - v), "pillar": pillar, "factor": f,
                             "value": f"{pillar}.{f} = {v:g}", "threshold": f"factor below {WEAK_FACTOR} (heuristic)",
                             "fix": FACTOR_FIX[f]})
        if avg is not None and avg < WEAK_PILLAR and not weak:
            low = min(vals, key=vals.get)
            findings.append({"rule": "weak-pillar", "priority": weight * (100 - avg), "pillar": pillar,
                             "value": f"{pillar} averages {avg:.1f} over {len(vals)} factor(s); lowest {low} = {vals[low]:g}",
                             "threshold": f"pillar below {WEAK_PILLAR} (heuristic)", "fix": FACTOR_FIX[low]})
    coverage = scored / 20
    overall = None
    if coverage >= SCORE_COVERAGE:
        w = sum(PILLARS[p][0] for p, r in pillar_rows.items() if r["score"] is not None)
        overall = round(sum(PILLARS[p][0] * r["score"] for p, r in pillar_rows.items() if r["score"] is not None) / w, 1)
    if coverage < MIN_COVERAGE:
        gaps = [x for x in missing if x.split(".")[0] in PILLARS]
        findings.append({"rule": "coverage", "priority": 15.0,
                         "value": f"{scored} of 20 factors scored ({coverage:.0%})",
                         "threshold": f"at least {int(MIN_COVERAGE * 20)} of 20 factors (heuristic)"
                                      + ("" if overall is not None else "; no overall score below 10"),
                         "fix": "Score these factors 0-100 with the leadership team: " + ", ".join(gaps) + "."})
    for f, v in sorted(m["forces"].items(), key=lambda kv: -kv[1]):
        if v >= STRONG_FORCE:
            findings.append({"rule": "strong-force", "priority": 0.2 * v, "force": f,
                             "value": f"competitive_forces.{f} = {v:g}",
                             "threshold": f"force at or above {STRONG_FORCE} (heuristic)", "fix": FORCE_FIX[f]})
    portfolio = {"stars": [], "cash_cows": [], "question_marks": [], "dogs": []}
    for p in m["products"]:
        hg, hs = p["growth"] >= HIGH_GROWTH_PCT, p["share"] >= HIGH_REL_SHARE
        key = "stars" if hg and hs else "cash_cows" if hs else "question_marks" if hg else "dogs"
        portfolio[key].append(p["name"])
        if key == "dogs":
            findings.append({"rule": "low-growth-low-share", "priority": 10.0, "product": p["name"],
                             "value": f"'{p['name']}': market growth {p['growth']:g}%, relative share {p['share']:g}",
                             "threshold": f"growth < {HIGH_GROWTH_PCT:g}% and relative share < {HIGH_REL_SHARE:g} "
                                          "(conventional growth-share matrix cut-offs)",
                             "fix": f"Put a harvest-or-exit decision on '{p['name']}' at the next planning review: freeze new "
                                    f"feature spend and keep it only if it covers its own costs."})
    attract = round(sum(100 - v for v in m["forces"].values()) / len(m["forces"]), 1) if m["forces"] else None
    findings.sort(key=lambda f: -f["priority"])

    initiatives = []
    for pillar, row in pillar_rows.items():
        if row["score"] is not None and row["score"] < INITIATIVE_PILLAR:
            vals = m["pillars"][pillar]
            low = min(vals, key=vals.get)
            initiatives.append({"initiative": PILLAR_INITIATIVE[pillar], "trigger": f"{pillar} = {row['score']}",
                                "first_step": FACTOR_FIX[low], "rank_score": round(row["weight"] * (INITIATIVE_PILLAR - row["score"]), 2)})
    gp, fh = pillar_rows["growth_potential"]["score"], pillar_rows["financial_health"]["score"]
    if gp is not None and gp >= 70 and fh is not None and fh >= WEAK_PILLAR:
        initiatives.append({"initiative": "Expansion bet", "trigger": f"growth_potential = {gp}, financial_health = {fh}",
                            "first_step": FACTOR_FIX["expansion_opportunities"], "rank_score": round(0.1 * (gp - 60), 2)})
    initiatives.sort(key=lambda i: -i["rank_score"])
    for f in findings:
        f["priority"] = round(f["priority"], 1)
    return {"overall_score": overall, "overall_level": level(overall) if overall is not None else "not scored",
            "coverage_pct": round(coverage * 100), "pillars": pillar_rows, "industry_attractiveness": attract,
            "portfolio": portfolio if m["products"] else None, "swot": m["swot"] or None,
            "initiatives": initiatives, "findings": findings, "next_actions": [f["fix"] for f in findings[:3]]}


def verdict(findings: list) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_text(m: dict, res: dict, read: list, missing: list, ignored: list, demo: bool) -> str:
    out = [f"{verdict(res['findings'])}: {m['company']} strategic position"]
    if demo:
        out.append("DEMO DATA - built-in example, not your company")
    out.append("Read: " + "; ".join(read))
    if missing:
        out.append(f"Missing ({len(missing)}): " + ", ".join(missing))
    if ignored:
        out.append("Ignored (unknown keys): " + ", ".join(ignored))
    score_txt = f"{res['overall_score']}/100 ({res['overall_level']})" if res["overall_score"] is not None else "not scored (under 50% of factors)"
    out += ["", f"Strategic health score: {score_txt}, from self-assessed factors, {res['coverage_pct']}% coverage",
            "| Pillar | Weight | Score | Level | Factors scored |", "|---|---|---|---|---|"]
    for p, r in res["pillars"].items():
        out.append(f"| {p} | {r['weight']:.0%} | {r['score'] if r['score'] is not None else 'n/a'} | {r['level']} | {r['factors_scored']}/4 |")
    if res["industry_attractiveness"] is not None:
        out.append(f"Industry attractiveness (100 - mean force): {res['industry_attractiveness']}")
    if res["portfolio"]:
        out.append("Portfolio: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in res["portfolio"].items() if v))
    if res["initiatives"]:
        out += ["", "Ranked initiatives", "| # | Initiative | Trigger | First step |", "|---|---|---|---|"]
        out += [f"| {i} | {x['initiative']} | {x['trigger']} | {x['first_step']} |" for i, x in enumerate(res["initiatives"], 1)]
    if res["swot"]:
        out += ["", "SWOT (as supplied)"] + [f"  {k}: {'; '.join(v)}" for k, v in res["swot"].items()]
    out += ["", "Findings" if res["findings"] else "Findings: none"]
    for i, f in enumerate(res["findings"], 1):
        out += [f"{i}. [{f['rule']}] {f['value']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if res["next_actions"]:
        out += ["", "Next actions (ranked)"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Score self-assessed strategic factors, flag weak ones and strong competitive forces, rank initiatives.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="JSON input file ('-' for stdin)")
    ap.add_argument("--input", dest="input_flag", metavar="FILE", help="same as the positional input")
    ap.add_argument("--demo", action="store_true", help="run on built-in example data (labelled DEMO DATA)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="legacy alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    src = args.input or args.input_flag
    try:
        if args.demo and src:
            raise InputError("give an input file or --demo, not both")
        if not args.demo and not src:
            raise InputError("no input: pass a JSON file (see --help for the schema) or --demo")
        model, read, missing, ignored = parse(DEMO if args.demo else load_input(src))
        res = analyse(model, missing)
    except InputError as exc:
        if fmt == "json":
            print(json.dumps({"verdict": "BLOCKED", "error": str(exc)}))
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    if fmt == "json":
        print(json.dumps({"verdict": verdict(res["findings"]), "exit_code": code, "demo": args.demo,
                          "company": model["company"], "read": read, "missing": missing, "ignored": ignored, **res}, indent=2))
    else:
        print(render_text(model, res, read, missing, ignored, args.demo))
    return code


if __name__ == "__main__":
    sys.exit(main())
