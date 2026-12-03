#!/usr/bin/env python3
"""Org Health Scorer - weight 8 dimension scores, assign traffic lights, trace cascades.

The dimension scores are YOUR inputs (1-10, derived from the metric tables in SKILL.md). This
tool only weights them by company stage, applies traffic-light thresholds and traces cascades.
Stage weights and the 7 / 4 thresholds are internal heuristics, not published benchmarks.
Dimensions you do not supply are excluded and the remaining weights renormalised; they are
never scored as a default.

Usage:
    python org_health_scorer.py --stage series-a --financial 7.5 --revenue 5.8 --product 7.2 \
        --engineering 5.0 --people 3.5 --operations 6.0 --security 7.8 --market 5.5
    python org_health_scorer.py --input assets/flawed_scores.json --format json

Exit codes:
    0  no RED dimension and overall not RED
    1  at least one RED dimension (or RED overall)
    2  unusable input (bad stage or score, fewer than 3 dimensions, unreadable file)
"""

import argparse
import json
import math
import sys
from datetime import datetime

MIN_DIMENSIONS = 3

DIMENSIONS = {
    "financial": {"name": "Financial Health", "owner": "CFO", "cascade_to": ["people", "engineering", "product"]},
    "revenue": {"name": "Revenue Health", "owner": "CRO", "cascade_to": ["financial", "people", "market"]},
    "product": {"name": "Product Health", "owner": "CPO", "cascade_to": ["revenue", "market", "people"]},
    "engineering": {"name": "Engineering Health", "owner": "CTO", "cascade_to": ["product", "revenue"]},
    "people": {"name": "People Health", "owner": "CHRO", "cascade_to": ["engineering", "product", "revenue"]},
    "operations": {"name": "Operational Health", "owner": "COO", "cascade_to": ["all"]},
    "security": {"name": "Security Health", "owner": "CISO", "cascade_to": ["revenue", "financial"]},
    "market": {"name": "Market Health", "owner": "CMO", "cascade_to": ["revenue", "financial"]},
}

STAGE_WEIGHTS = {
    "seed": {"financial": 0.20, "revenue": 0.10, "product": 0.25, "engineering": 0.15, "people": 0.10, "operations": 0.05, "security": 0.05, "market": 0.10},
    "series-a": {"financial": 0.15, "revenue": 0.20, "product": 0.20, "engineering": 0.15, "people": 0.10, "operations": 0.10, "security": 0.05, "market": 0.05},
    "series-b": {"financial": 0.15, "revenue": 0.20, "product": 0.15, "engineering": 0.15, "people": 0.15, "operations": 0.10, "security": 0.05, "market": 0.05},
    "series-c": {"financial": 0.15, "revenue": 0.20, "product": 0.10, "engineering": 0.10, "people": 0.15, "operations": 0.15, "security": 0.10, "market": 0.05},
    "growth": {"financial": 0.15, "revenue": 0.20, "product": 0.10, "engineering": 0.10, "people": 0.15, "operations": 0.15, "security": 0.10, "market": 0.05},
}


def die(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def get_traffic_light(score):
    if score >= 7:
        return "GREEN"
    if score >= 4:
        return "YELLOW"
    return "RED"


def score_health(stage, scores):
    """scores: dict of dimension key -> float, only for dimensions that have data."""
    base = STAGE_WEIGHTS[stage]
    present = [k for k in DIMENSIONS if k in scores]
    missing = [k for k in DIMENSIONS if k not in scores]
    total_w = sum(base[k] for k in present)

    dims = []
    weighted_total = 0.0
    for key in present:
        info = DIMENSIONS[key]
        score = scores[key]
        weight = base[key] / total_w
        weighted_total += score * weight
        dims.append({
            "dimension": info["name"], "key": key, "owner": info["owner"],
            "score": score, "weight": round(weight, 3),
            "weighted_score": round(score * weight, 2),
            "traffic_light": get_traffic_light(score),
        })

    overall = round(weighted_total, 1)
    overall_light = get_traffic_light(overall)
    red = [d for d in dims if d["traffic_light"] == "RED"]
    yellow = [d for d in dims if d["traffic_light"] == "YELLOW"]
    green = [d for d in dims if d["traffic_light"] == "GREEN"]

    cascades = []
    for r in red:
        at_risk = []
        for ck in DIMENSIONS[r["key"]]["cascade_to"]:
            if ck == "all":
                at_risk = [d["dimension"] for d in dims if d["key"] != r["key"] and d["traffic_light"] != "GREEN"]
                break
            at_risk.extend(d["dimension"] for d in dims if d["key"] == ck and d["traffic_light"] != "GREEN")
        if at_risk:
            cascades.append({
                "source": r["dimension"], "source_score": r["score"],
                "at_risk_dimensions": at_risk,
                "type": "SYSTEMIC" if len(at_risk) >= 2 else "ISOLATED",
                "recommendation": f"Fix {r['dimension']} ({r['owner']}) first: it feeds {', '.join(at_risk)}, which are already below 7.",
            })

    findings = []
    for d in sorted(dims, key=lambda x: x["score"]):
        if d["traffic_light"] == "GREEN":
            continue
        if d["traffic_light"] == "RED":
            gap = round(4 - d["score"], 1)
            fix = (f"{d['owner']}: re-score {d['dimension']} from its SKILL.md metric table and name the "
                   f"worst metric within 30 days; it needs +{gap} to leave RED")
        else:
            gap = round(7 - d["score"], 1)
            fix = f"{d['owner']}: check the trend this quarter; +{gap} reaches GREEN"
        findings.append({
            "dimension": d["dimension"], "input": f"--{d['key']} {d['score']}",
            "rule": "RED < 4, YELLOW 4-6.9, GREEN >= 7 (internal heuristic)",
            "severity": d["traffic_light"], "fix": fix,
        })

    top = [{
        "dimension": f["dimension"], "traffic_light": f["severity"], "fix": f["fix"],
        "urgency": "Immediate (30 days)" if f["severity"] == "RED" else "This quarter",
    } for f in findings[:3]]

    return {
        "diagnostic_date": datetime.now().strftime("%Y-%m-%d"),
        "company_stage": stage,
        "dimensions_read": len(present),
        "overall_score": overall,
        "overall_traffic_light": overall_light,
        "dimensions": dims,
        "findings": findings,
        "cascade_warnings": cascades,
        "top_priorities": top,
        "data_gaps": [DIMENSIONS[k]["name"] for k in missing],
        "red_count": len(red), "yellow_count": len(yellow), "green_count": len(green),
        "verdict": "FIX" if (red or overall_light == "RED") else "PASS",
    }


def print_human(result):
    print(f"ORG HEALTH DIAGNOSTIC -- {result['diagnostic_date']}")
    print(f"Stage: {result['company_stage']}   Dimensions read: {result['dimensions_read']}/8   "
          f"Overall: {result['overall_score']}/10 [{result['overall_traffic_light']}]")
    print("-" * 70)
    for d in sorted(result["dimensions"], key=lambda x: -x["score"]):
        n = int(d["score"])
        print(f"  [{d['traffic_light'][0]}] {d['dimension']:<20s} {d['score']:>4.1f}  {'#' * n}{'.' * (10 - n)}  "
              f"({d['owner']}, weight {d['weight']})")
    print(f"\n  {result['green_count']} Green, {result['yellow_count']} Yellow, {result['red_count']} Red")
    if result["top_priorities"]:
        print("\nTOP PRIORITIES (max 3, lowest score first)")
        for i, p in enumerate(result["top_priorities"], 1):
            print(f"  {i}. [{p['traffic_light']}] {p['dimension']} -- {p['urgency']}")
            print(f"     Fix: {p['fix']}")
    if result["cascade_warnings"]:
        print("\nCASCADE WARNINGS")
        for cw in result["cascade_warnings"]:
            print(f"  [{cw['type']}] {cw['source']} ({cw['source_score']}) -> {', '.join(cw['at_risk_dimensions'])}")
    if result["data_gaps"]:
        print("\nNOT SCORED (no input; excluded, weights renormalised)")
        for dg in result["data_gaps"]:
            print(f"  [?] {dg}")
    if result["verdict"] == "PASS":
        print("\nPASS: no RED dimension")
    else:
        print(f"\nFIX {result['red_count']} RED dimension(s), overall {result['overall_traffic_light']}")


def load_input(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        die(f"cannot read {path}: {e}")
    if not isinstance(data, dict) or "stage" not in data or not isinstance(data.get("scores"), dict):
        die(f'{path} must look like {{"stage": "seed", "scores": {{"financial": 7, ...}}}}')
    return data["stage"], data["scores"]


def main():
    parser = argparse.ArgumentParser(description="Score organizational health across 8 dimensions (1-10 scores are your input)")
    parser.add_argument("--input", help='JSON file: {"stage": "seed", "scores": {"financial": 6, ...}}')
    parser.add_argument("--stage", help="seed | series-a | series-b | series-c | growth")
    for k, v in DIMENSIONS.items():
        parser.add_argument(f"--{k}", type=float, help=f"{v['name']} (1-10); omit if not measured")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()

    if args.input:
        stage, raw = load_input(args.input)
    else:
        stage = args.stage
        raw = {k: getattr(args, k) for k in DIMENSIONS if getattr(args, k) is not None}
    if stage not in STAGE_WEIGHTS:
        die(f"stage must be one of {', '.join(STAGE_WEIGHTS)} (got {stage!r})")

    scores = {}
    for key, val in raw.items():
        if key not in DIMENSIONS:
            die(f"unknown dimension {key!r}; expected one of {', '.join(DIMENSIONS)}")
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 1 or val > 10:
            die(f"{key} must be a number between 1 and 10 (got {val!r})")
        scores[key] = float(val)
    if len(scores) < MIN_DIMENSIONS:
        die(f"need at least {MIN_DIMENSIONS} dimension scores, got {len(scores)}")

    result = score_health(stage, scores)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_human(result)
    sys.exit(1 if result["verdict"] == "FIX" else 0)


if __name__ == "__main__":
    main()
