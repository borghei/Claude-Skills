#!/usr/bin/env python3
"""Alignment Scorer - Calculate alignment score across 5 dimensions with trend tracking.

Scores strategy clarity, cascade completeness, conflict resolution, coverage,
and communication effectiveness. Compares to previous score for trend analysis.

Usage:
    python alignment_scorer.py --clarity 8 --cascade 6 --conflicts 7 --coverage 5 --communication 6
    python alignment_scorer.py --clarity 8 --cascade 6 --conflicts 7 --coverage 5 --communication 6 --previous-score 28 --format json

The five ratings are YOUR evidence-based judgments (run the 5-person test, count orphan\nOKRs, ...). The tool does not measure them; it applies the rubric below and ranks the fixes.
The 45/35/20 bands are an internal heuristic of this skill, not an external benchmark.

Exit codes: 0 total >= 35 (Good or better), 1 total < 35, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

DIMENSIONS = {
    "clarity": {
        "name": "Strategy Clarity",
        "question": "Can 5 people from different teams state the strategy consistently?",
        "scoring_guide": {
            "9-10": "All 5 give the same answer with specifics",
            "7-8": "4 of 5 give similar answers",
            "5-6": "3 agree, some confusion on details",
            "3-4": "Only 2 agree, strategy unclear to most",
            "1-2": "No shared understanding of strategy"
        },
        "improvement_actions": {
            "low": [
                "Rewrite strategy as one falsifiable sentence",
                "CEO communicates strategy through 7+ channels over 2 weeks",
                "Re-run 5-person test after 2 weeks"
            ],
            "medium": [
                "Clarify the specific parts causing confusion",
                "Add visual strategy map to all team areas",
                "Include strategy restatement in monthly all-hands"
            ]
        }
    },
    "cascade": {
        "name": "Cascade Completeness",
        "question": "Do all team goals connect to company goals?",
        "scoring_guide": {
            "9-10": "Every team OKR traces to a company OKR with clear impact",
            "7-8": "90%+ connected, minor gaps",
            "5-6": "70-90% connected, some orphan goals",
            "3-4": "50-70% connected, significant orphan goals",
            "1-2": "Most team goals disconnected from company strategy"
        },
        "improvement_actions": {
            "low": [
                "Map every team OKR to a company OKR (connect or cut workshop)",
                "Require parent OKR for every new team goal",
                "Review cascade at start of every quarter"
            ],
            "medium": [
                "Address specific orphan goals identified",
                "Strengthen goal-setting process with cascade template",
                "Quarterly cascade validation review"
            ]
        }
    },
    "conflicts": {
        "name": "Conflict Detection",
        "question": "Have cross-team OKR conflicts been reviewed and resolved?",
        "scoring_guide": {
            "9-10": "All potential conflicts identified and resolved with shared metrics",
            "7-8": "Most conflicts addressed, minor tensions remain",
            "5-6": "Some conflicts identified but not all resolved",
            "3-4": "Known conflicts unaddressed",
            "1-2": "No conflict detection process exists"
        },
        "improvement_actions": {
            "low": [
                "Run cross-functional OKR review to identify conflicts",
                "Create shared metrics for conflicting team pairs",
                "Establish escalation process for unresolved conflicts"
            ],
            "medium": [
                "Review and resolve remaining identified conflicts",
                "Add conflict check to quarterly planning process",
                "Track shared metrics monthly"
            ]
        }
    },
    "coverage": {
        "name": "Coverage",
        "question": "Does each company OKR have explicit team ownership?",
        "scoring_guide": {
            "9-10": "Every company OKR has 2+ teams supporting it with clear ownership",
            "7-8": "Most company OKRs covered, 1 may be light",
            "5-6": "1-2 company OKRs have no team support",
            "3-4": "Multiple company OKRs unsupported",
            "1-2": "Company OKRs exist on paper but no teams actively support them"
        },
        "improvement_actions": {
            "low": [
                "Assign explicit team ownership to every company OKR",
                "Ensure resource allocation matches stated priorities",
                "CEO reviews coverage gaps with leadership team"
            ],
            "medium": [
                "Strengthen support for lightly-covered OKRs",
                "Review resource allocation vs priority ranking",
                "Add coverage check to quarterly planning"
            ]
        }
    },
    "communication": {
        "name": "Communication",
        "question": "Do teams' behaviors reflect the strategy?",
        "scoring_guide": {
            "9-10": "Team decisions and resource allocation clearly reflect strategy",
            "7-8": "Mostly aligned, occasional drift",
            "5-6": "Strategy communicated but not consistently reflected in daily work",
            "3-4": "Significant gap between stated strategy and team behavior",
            "1-2": "Strategy is a document nobody references"
        },
        "improvement_actions": {
            "low": [
                "Increase communication frequency (weekly, not quarterly)",
                "Add skip-level communication to reduce message decay",
                "Show resource proof: money and time follow stated words"
            ],
            "medium": [
                "Vary communication format (written, visual, verbal)",
                "Include strategy connection in team standups",
                "Monthly strategy check-in at all-hands"
            ]
        }
    }
}

BANDS = [(45, "Excellent", "Maintain. Quarterly check sufficient."),
         (35, "Good", "Address specific weak areas in next OKR cycle."),
         (20, "Misalignment Costing You", "Immediate attention. Workshop within 2 weeks."),
         (0, "Strategic Drift", "Crisis-level intervention. CEO-led realignment.")]


def band_key(score):
    for key in ("9-10", "7-8", "5-6", "3-4", "1-2"):
        lo, hi = (int(x) for x in key.split("-"))
        if lo <= score <= hi:
            return key


def score_alignment(scores, previous_score=None):
    total = sum(scores.values())
    dims = []
    for key, score in scores.items():
        info = DIMENSIONS[key]
        level = "low" if score < 5 else "medium"
        band = band_key(score)
        dims.append({
            "dimension": info["name"], "key": key, "score": score,
            "question": info["question"],
            "matched_band": band, "matched_description": info["scoring_guide"][band],
            "improvement_actions": info["improvement_actions"][level] if score < 8 else [],
        })
    status, action = next((n, a) for lo, n, a in BANDS if total >= lo)
    trend = None
    if previous_score is not None:
        delta = total - previous_score
        trend = {"direction": "IMPROVING" if delta > 2 else "DECLINING" if delta < -2 else "STABLE",
                 "delta": delta, "previous": previous_score}
    ranked = sorted(dims, key=lambda d: d["score"])
    findings = [d for d in ranked if d["score"] < 7]
    next_actions = []
    for d in findings[:3]:
        next_actions.append(f"{d['dimension']} is {d['score']}/10 (\"{d['matched_description']}\"): {d['improvement_actions'][0]}")
    verdict = f"PASS: {total}/50 ({status})" if total >= 35 else f"FIX {len(findings)} dimension(s): {total}/50 ({status})"
    return {
        "verdict": verdict,
        "assessment_date": datetime.now().strftime("%Y-%m-%d"),
        "total_score": total, "max_score": 50, "status": status, "recommended_action": action,
        "threshold_source": "internal heuristic of this skill (45/35/20 bands, dimension < 7 flagged)",
        "trend": trend, "dimensions": dims,
        "weakest": {"dimension": ranked[0]["dimension"], "score": ranked[0]["score"]},
        "strongest": {"dimension": ranked[-1]["dimension"], "score": ranked[-1]["score"]},
        "findings": findings, "next_actions": next_actions,
    }


def print_human(r):
    print(f"STRATEGIC ALIGNMENT SCORE  ({r['assessment_date']})")
    print(f"Read: 5 self-rated dimensions (not measured by this tool)\n")
    print(f"TOTAL: {r['total_score']}/{r['max_score']} ({r['status']}) -- {r['recommended_action']}")
    t = r["trend"]
    if t:
        print(f"Trend: {t['direction']} ({t['delta']:+d} from {t['previous']})")
    print()
    for d in sorted(r["dimensions"], key=lambda x: -x["score"]):
        bar = "#" * d["score"] + "." * (10 - d["score"])
        print(f"  {d['dimension']:<22s} {d['score']:>2}/10 [{bar}]  {d['matched_description']}")
    if r["findings"]:
        print("\nFINDINGS (dimension below 7, heuristic):")
        for d in r["findings"]:
            print(f"  {d['dimension']} {d['score']}/10 -- \"{d['matched_description']}\"")
            for a in d["improvement_actions"]:
                print(f"    fix: {a}")
        print("\nNEXT ACTIONS (ranked):")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\nThreshold source: {r['threshold_source']}")
    print(r["verdict"])


def main():
    ap = argparse.ArgumentParser(description="Score strategic alignment from five 1-10 self-ratings (exit 0 total>=35, 1 below, 2 bad input)")
    for k, h in [("clarity", "Strategy clarity"), ("cascade", "Cascade completeness"), ("conflicts", "Conflict detection/resolution"),
                 ("coverage", "OKR coverage"), ("communication", "Communication effectiveness")]:
        ap.add_argument(f"--{k}", type=int, required=True, help=f"{h} (1-10)")
    ap.add_argument("--previous-score", type=int, default=None, help="Previous total (5-50) for trend")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.error = lambda msg: (print(f"BLOCKED: {msg}", file=sys.stderr), sys.exit(2))
    try:
        args = ap.parse_args()
    except SystemExit as e:
        sys.exit(0 if e.code == 0 else 2)
    scores = {k: getattr(args, k) for k in DIMENSIONS}
    bad = [f"--{k} {v} (must be 1-10)" for k, v in scores.items() if not 1 <= v <= 10]
    if args.previous_score is not None and not 5 <= args.previous_score <= 50:
        bad.append(f"--previous-score {args.previous_score} (must be 5-50)")
    if bad:
        print("BLOCKED: out-of-range input: " + "; ".join(bad), file=sys.stderr)
        sys.exit(2)
    r = score_alignment(scores, args.previous_score)
    if args.json or args.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)
    sys.exit(0 if r["total_score"] >= 35 else 1)


if __name__ == "__main__":
    main()
