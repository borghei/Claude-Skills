#!/usr/bin/env python3
"""Trend Evaluator - decide whether to pursue, test, monitor or skip a marketing trend.

Input: JSON list (or {"trends": [...]}) where each trend has a name and a "scores" object
with all six criteria rated 1-5 by YOU (relevance, competitor_adoption, timing, risk,
brand_alignment, resource_fit). For "risk", 5 means HIGH risk and counts against the trend.
Missing, non-integer or out-of-range ratings are reported, never defaulted or clamped,
and that trend is not scored.

Weights and the action thresholds (75/55/35 percent) are internal heuristics, not
published benchmarks.

Exit codes: 0 clean, 1 findings (unscorable trends), 2 unusable input.

Usage:
    python3 trend_evaluator.py trends.json
    python3 trend_evaluator.py trends.json --format json
"""
import argparse
import json
import sys

CRITERIA = {
    "relevance": (25, "Is this trend relevant to our audience?"),
    "competitor_adoption": (15, "Are competitors acting on it? (5 = widely adopted)"),
    "timing": (20, "Can we be early or best? (5 = clear window)"),
    "risk": (15, "Downside risk (5 = HIGH risk; inverted in the score)"),
    "brand_alignment": (15, "Does it align with our brand?"),
    "resource_fit": (10, "Do we have the resources to execute?"),
}


class Unusable(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise Unusable(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise Unusable(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if isinstance(data, dict):
        data = data.get("trends")
    if not isinstance(data, list) or not data or not all(isinstance(t, dict) for t in data):
        raise Unusable("expected a non-empty JSON list of trend objects (or {\"trends\": [...]})")
    return data


def evaluate(trend, idx):
    name = trend.get("name") if isinstance(trend.get("name"), str) and trend.get("name").strip() else None
    label = name or f"trend #{idx}"
    problems = []
    if not name:
        problems.append({"trend": label, "problem": "name is missing", "fix": 'add "name": "<trend>"'})
    scores = trend.get("scores")
    if not isinstance(scores, dict):
        problems.append({"trend": label, "problem": "no scores object",
                         "fix": 'add "scores": {' + ", ".join(f'"{c}": 1-5' for c in CRITERIA) + "}"})
        return label, None, problems
    total = 0.0
    rows = []
    for crit, (weight, desc) in CRITERIA.items():
        v = scores.get(crit)
        if v is None:
            problems.append({"trend": label, "problem": f"{crit} is missing", "fix": f'rate it: "{crit}": 1-5 ({desc})'})
            continue
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
            problems.append({"trend": label, "problem": f'{crit} is {json.dumps(v)}', "fix": f'use an integer 1-5 for "{crit}"'})
            continue
        eff = 6 - v if crit == "risk" else v
        total += eff / 5 * weight
        rows.append({"criterion": crit, "rating": v, "weight": weight, "points": round(eff / 5 * weight, 1)})
    if problems:
        return label, None, problems
    pct = round(total, 1)  # weights sum to 100
    if pct >= 75:
        action, why = "PURSUE", "strong across criteria; allocate budget and an owner"
    elif pct >= 55:
        action, why = "EXPERIMENT", "promising but uncertain; run a small, time-boxed test"
    elif pct >= 35:
        action, why = "MONITOR", "not ready; reassess next quarter"
    else:
        action, why = "SKIP", "poor fit now; spend the effort elsewhere"
    weakest = min(rows, key=lambda r: r["points"] / r["weight"])
    return label, {"trend": label, "category": trend.get("category", ""), "percent": pct, "action": action,
                   "rationale": why, "weakest_criterion": weakest["criterion"], "criteria": rows}, []


def analyse(trends):
    scored, findings = [], []
    for i, t in enumerate(trends, 1):
        _, res, problems = evaluate(t, i)
        findings += problems
        if res:
            scored.append(res)
    scored.sort(key=lambda r: (-r["percent"], r["trend"]))
    actions = []
    if findings:
        actions.append("Complete the missing or invalid ratings and rerun; those trends were not scored.")
    for r in scored:
        if r["action"] in ("PURSUE", "EXPERIMENT") and len(actions) < 3:
            actions.append(f"{r['action'].capitalize()} '{r['trend']}' ({r['percent']}%); weakest criterion is {r['weakest_criterion']}, address it first.")
    return {"read": {"trends": len(trends), "scored": len(scored)}, "weights": {k: v[0] for k, v in CRITERIA.items()},
            "ranking": scored, "findings": findings, "next_actions": actions[:3],
            "verdict": "FIX" if findings else "PASS"}


def render(res):
    out = [f"{res['verdict']}: read {res['read']['trends']} trends, scored {res['read']['scored']}, {len(res['findings'])} finding(s)",
           "Percent and thresholds (75/55/35) are internal heuristics built from your own 1-5 ratings; risk is inverted.\n"]
    for f in res["findings"]:
        out.append(f"- {f['trend']}: {f['problem']}. Fix: {f['fix']}")
    if res["findings"]:
        out.append("")
    if res["ranking"]:
        out.append("| Rank | Trend | Score | Action | Weakest |\n|---|---|---|---|---|")
        for n, r in enumerate(res["ranking"], 1):
            out.append(f"| {n} | {r['trend']} | {r['percent']}% | {r['action']} | {r['weakest_criterion']} |")
    out.append("\nNext actions:")
    out += [f"{n}. {a}" for n, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Evaluate marketing trends from your own 1-5 ratings")
    p.add_argument("input", nargs="?", help="JSON file with trends")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        print("error: no input file given (see --help)", file=sys.stderr)
        return 2
    try:
        trends = load(path)
    except Unusable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    res = analyse(trends)
    print(json.dumps(res, indent=2) if (a.format == "json" or a.json) else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
