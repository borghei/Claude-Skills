#!/usr/bin/env python3
"""
Market Landscape Mapper - tier competitors, find whitespace and positioning gaps.

Reads a JSON file you supply. Nothing is defaulted: a missing score is reported
as missing, never scored as zero, and dimensions come from your data.

Input shape:
  {"company_name": "Acme", "company_scores": {"product": 8},
   "dimensions": ["product", "pricing"],            (optional; else union of score keys)
   "competitors": [{"name": "Rival", "icp_overlap": "high|medium|low",
                    "same_problem": true, "scores": {"product": 7},
                    "funding_millions": 40, "growth_rate_pct": 25,
                    "market_share_pct": 12}]}
Scores are 0-10.

Usage:
    python3 market_landscape_mapper.py --input competitors.json [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

GAP_THRESHOLD = 1.0       # heuristic: company trails competitor average by >= 1 point (0-10 scale)
WHITESPACE_CEILING = 7    # heuristic: no competitor scores 7/10 or higher
HIGH_THREAT = 70          # heuristic cut-offs, see threat_score()
MEDIUM_THREAT = 40
ICP_VALUES = ("high", "medium", "low")


class InputError(Exception):
    pass


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a 'competitors' list")
    comps = data.get("competitors")
    if not isinstance(comps, list) or not comps:
        raise InputError("'competitors' must be a non-empty list")
    for i, c in enumerate(comps):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip():
            raise InputError(f"competitors[{i}] needs a 'name' string")
        sc = c.get("scores", {})
        if not isinstance(sc, dict):
            raise InputError(f"competitors[{i}] ({c['name']}): 'scores' must be an object")
        for k, v in sc.items():
            if not is_num(v) or not 0 <= v <= 10:
                raise InputError(f"competitors[{i}] ({c['name']}): score {k}={v!r} must be a number 0-10")
    cs = data.get("company_scores", {})
    if not isinstance(cs, dict) or any(not is_num(v) or not 0 <= v <= 10 for v in cs.values()):
        raise InputError("'company_scores' must be an object of numbers 0-10")
    return data


def classify_tier(c):
    """Tier from ICP overlap and same_problem. None when neither is stated."""
    icp = c.get("icp_overlap")
    icp = icp.lower() if isinstance(icp, str) else None
    same = c.get("same_problem")
    if icp not in ICP_VALUES or not isinstance(same, bool):
        return None
    if icp == "high" and same:
        return 1
    if icp in ("high", "medium") or same:
        return 2
    return 3


def threat_score(c, tier):
    """Heuristic 0-100 (not a market benchmark): weighted mean of the signals the input
    actually supplies. Returns (score or None, signals_used). Needs tier plus one signal."""
    parts = []  # (weight, 0..1 value)
    if tier is not None:
        parts.append((0.3, {1: 1.0, 2: 0.6, 3: 0.3}[tier]))
    for key, weight, cap in (("funding_millions", 0.2, 100), ("growth_rate_pct", 0.3, 100),
                             ("market_share_pct", 0.2, 50)):
        v = c.get(key)
        if is_num(v):
            parts.append((weight, min(max(v, 0) / cap, 1.0)))
    if tier is None or len(parts) < 2:
        return None, len(parts)
    total_w = sum(w for w, _ in parts)
    return round(sum(w * v for w, v in parts) / total_w * 100, 1), len(parts)


def analyze(data):
    comps = data["competitors"]
    company = data.get("company_name") or "Your company"
    cscores = data.get("company_scores", {})
    dims = data.get("dimensions")
    if dims is None:
        dims = sorted({k for c in comps for k in c.get("scores", {})} | set(cscores))
    findings = []
    rows = []
    for c in comps:
        tier = classify_tier(c)
        ts, used = threat_score(c, tier)
        level = None if ts is None else ("High" if ts >= HIGH_THREAT else "Medium" if ts >= MEDIUM_THREAT else "Low")
        vals = [c["scores"][d] for d in dims if d in c.get("scores", {})]
        missing = [d for d in dims if d not in c.get("scores", {})]
        rows.append({
            "name": c["name"], "tier": tier, "threat_score": ts, "threat_level": level,
            "average_score": round(sum(vals) / len(vals), 1) if vals else None,
            "dimensions_scored": len(vals), "dimensions_missing": missing,
        })
        if tier is None:
            findings.append({"rule": "tier-unknown", "quote": f"{c['name']}: icp_overlap={c.get('icp_overlap')!r}, same_problem={c.get('same_problem')!r}",
                             "fix": f"set icp_overlap to one of {'/'.join(ICP_VALUES)} and same_problem to true/false for {c['name']}"})
        if level == "High":
            findings.append({"rule": "high-threat", "quote": f"{c['name']}: threat {ts}/100 (Tier {tier})",
                             "fix": f"write or refresh the battlecard for {c['name']} and review it monthly (Tier {tier} cadence)"})
        if not c.get("scores"):
            findings.append({"rule": "no-scores", "quote": f"{c['name']}: no dimension scores",
                             "fix": f"add 0-10 scores for {c['name']} on {', '.join(dims) or 'your dimensions'}"})
    rows.sort(key=lambda r: (-1 if r["threat_score"] is None else r["threat_score"]), reverse=True)

    whitespace, gaps = [], []
    for d in dims:
        comp_vals = [c["scores"][d] for c in comps if d in c.get("scores", {})]
        if not comp_vals:
            continue
        mx = max(comp_vals)
        if mx < WHITESPACE_CEILING:
            whitespace.append({"dimension": d, "max_competitor_score": mx, "scored_by": len(comp_vals)})
        if d not in cscores:
            findings.append({"rule": "company-score-missing", "quote": f"{d}: {len(comp_vals)} competitor score(s), none for {company}",
                             "fix": f"add company_scores.{d} (0-10) so the gap can be measured"})
            continue
        avg = sum(comp_vals) / len(comp_vals)
        if avg - cscores[d] >= GAP_THRESHOLD:
            gaps.append({"dimension": d, "company_score": cscores[d], "avg_competitor_score": round(avg, 1),
                         "gap": round(avg - cscores[d], 1)})
            findings.append({"rule": "positioning-gap", "quote": f"{d}: {company}={cscores[d]}, competitor avg={round(avg, 1)}",
                             "fix": f"either raise {d} by {round(avg - cscores[d], 1)} points or stop competing on it and lead with a dimension where you score above average"})
    gaps.sort(key=lambda g: -g["gap"])
    return {
        "company": company, "dimensions": dims, "competitors_read": len(comps),
        "tier_summary": {str(t): sum(1 for r in rows if r["tier"] == t) for t in (1, 2, 3)},
        "tier_unknown": sum(1 for r in rows if r["tier"] is None),
        "competitors": rows, "whitespace": whitespace, "positioning_gaps": gaps,
        "findings": findings,
        "next_actions": [f["fix"] for f in sorted(findings, key=lambda f: {"positioning-gap": 0, "high-threat": 1}.get(f["rule"], 2))][:3],
        "notes": f"threat score is a heuristic weighting of tier, funding, growth and share; gap >= {GAP_THRESHOLD} and whitespace < {WHITESPACE_CEILING}/10 are heuristic cut-offs",
    }


def render(r):
    L = [f"LANDSCAPE: {r['company']} - read {r['competitors_read']} competitors across {len(r['dimensions'])} dimensions ({', '.join(r['dimensions'])})",
         f"Tiers: 1={r['tier_summary']['1']} 2={r['tier_summary']['2']} 3={r['tier_summary']['3']} unknown={r['tier_unknown']}", ""]
    L.append("COMPETITORS (by heuristic threat score)")
    for c in r["competitors"]:
        t = "unrated" if c["threat_score"] is None else f"{c['threat_level']} {c['threat_score']}/100"
        avg = "n/a" if c["average_score"] is None else f"{c['average_score']}/10"
        miss = f", missing: {', '.join(c['dimensions_missing'])}" if c["dimensions_missing"] else ""
        L.append(f"  {c['name']}: Tier {c['tier'] or '?'}, threat {t}, avg score {avg}{miss}")
    if r["whitespace"]:
        L += ["", f"WHITESPACE (no competitor at {WHITESPACE_CEILING}/10 or above)"]
        L += [f"  {w['dimension']}: best competitor {w['max_competitor_score']}/10 ({w['scored_by']} scored)" for w in r["whitespace"]]
    if r["findings"]:
        L += ["", "FINDINGS"]
        for f in r["findings"]:
            L += [f"  [{f['rule']}] {f['quote']}", f"    fix: {f['fix']}"]
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", f"note: {r['notes']}",
          f"FIX {len(r['findings'])} issues" if r["findings"] else "PASS: no gaps, high threats or missing data"]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Map the competitive landscape from a JSON file of competitors and 0-10 scores")
    p.add_argument("input_pos", nargs="?", help="path to the JSON file (same as --input)")
    p.add_argument("--input", help="path to the JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_pos
    if not path:
        print("error: give an input file (--input competitors.json)", file=sys.stderr)
        return 2
    try:
        r = analyze(load(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
