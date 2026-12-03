#!/usr/bin/env python3
"""Idea Scorer - Score and rank product ideas using weighted criteria.

Reads a list of ideas with scores across 5 criteria and produces a
weighted ranking with recommendations for validation.

Usage:
    python idea_scorer.py --ideas ideas.json
    python idea_scorer.py --ideas ideas.json --json
    python idea_scorer.py --example
"""

import argparse
import json
import sys


DEFAULT_WEIGHTS = {
    "customer_impact": 0.30,
    "strategic_alignment": 0.25,
    "feasibility": 0.20,
    "speed_to_validate": 0.15,
    "differentiation": 0.10,
}


VALIDATION_BY_RISK = {
    "value": "Value risk: fake-door or landing-page test, or 5 problem interviews, before building.",
    "usability": "Usability risk: put a clickable prototype in front of 5 target users and watch them try it.",
    "feasibility": "Feasibility risk: 2-3 day technical spike on real data to prove the core mechanism.",
    "viability": "Viability risk: price or cost test, plus a review with legal, finance or sales.",
}
RISK_KEYWORDS = {
    "feasibility": ("we can", "accurately", "technically", "predict", "integrat", "scale", "latency", "build"),
    "viability": ("pay", "price", "revenue", "margin", "cost", "legal", "compliance", "sales"),
    "usability": ("complete", "understand", "find", "skip", "learn", "confus", "navigate", "figure out"),
}


def classify_assumption(text: str) -> str:
    """Map an assumption to value/usability/feasibility/viability risk by keywords."""
    lowered = str(text).lower()
    for risk, words in RISK_KEYWORDS.items():
        if any(w in lowered for w in words):
            return risk
    return "value"


class InputError(Exception):
    """Unusable input: reported as one line, exit 2."""


def load_data(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("ideas"), list) or not data["ideas"]:
        raise InputError(f"{path} needs an object with a non-empty \"ideas\" list (see --example)")
    return data


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def score_ideas(data: dict) -> dict:
    ideas = data["ideas"]
    weights = data.get("weights", DEFAULT_WEIGHTS)
    context = data.get("context", {}) if isinstance(data.get("context"), dict) else {}
    if not isinstance(weights, dict) or not weights or not all(_num(w) and w >= 0 for w in weights.values()) \
            or sum(weights.values()) <= 0:
        raise InputError('"weights" must map criterion names to non-negative numbers')
    total_w = sum(weights.values())
    weights = {k: w / total_w for k, w in weights.items()}  # normalise so weights always sum to 1

    results, findings = [], []
    for n, idea in enumerate(ideas, 1):
        if not isinstance(idea, dict):
            raise InputError(f"ideas[{n - 1}] must be an object")
        name = str(idea.get("name") or "").strip()
        label = name or f"idea #{n}"
        if not name:
            findings.append({"idea": label, "rule": "unnamed idea", "quote": json.dumps(idea)[:80],
                             "fix": 'add a short "name" so the idea can be discussed and ranked'})
        scores = idea.get("scores")
        scores = scores if isinstance(scores, dict) else {}
        missing, bad = [], []
        weighted = 0.0
        for criterion, weight in weights.items():
            raw = scores.get(criterion)
            if raw is None:
                missing.append(criterion)
            elif not _num(raw) or not 1 <= raw <= 10:
                bad.append(f"{criterion}={raw!r}")
            else:
                weighted += raw * weight
        for c in missing:
            findings.append({"idea": label, "rule": "missing score", "quote": f'scores has no "{c}"',
                             "fix": f'add "{c}": a 1-10 integer; the idea is not ranked until all {len(weights)} criteria are scored'})
        for b in bad:
            findings.append({"idea": label, "rule": "score outside 1-10", "quote": b,
                             "fix": "use a number from 1 to 10"})
        complete = not missing and not bad

        assumption = idea.get("riskiest_assumption")
        has_assumption = isinstance(assumption, str) and assumption.strip()
        if not has_assumption:
            findings.append({"idea": label, "rule": "no riskiest assumption", "quote": '"riskiest_assumption" absent',
                             "fix": 'write the one belief that, if false, kills the idea, e.g. "Users will complete the wizard rather than skip it"'})
        risk_type = idea.get("assumption_type") or (classify_assumption(assumption) if has_assumption else None)
        if risk_type is not None and risk_type not in VALIDATION_BY_RISK:
            raise InputError(f'ideas[{n - 1}].assumption_type must be one of {", ".join(VALIDATION_BY_RISK)}')
        confidence = idea.get("confidence")
        if confidence is None:
            findings.append({"idea": label, "rule": "confidence not stated", "quote": '"confidence" absent',
                             "fix": 'add "confidence": 1-10 and say what evidence it rests on (interviews, data, or a hunch)'})
        elif not _num(confidence) or not 1 <= confidence <= 10:
            findings.append({"idea": label, "rule": "confidence outside 1-10", "quote": f"confidence={confidence!r}",
                             "fix": "use a number from 1 to 10"})
        elif confidence < 5:
            findings.append({"idea": label, "rule": "low confidence (<5, internal heuristic)", "quote": f"confidence={confidence}",
                             "fix": (VALIDATION_BY_RISK[risk_type] if risk_type else "run the cheapest test") + " Then re-score."})

        valid_scores = {k: v for k, v in scores.items() if _num(v) and k in weights}
        weakest = min(valid_scores.items(), key=lambda x: x[1])[0] if valid_scores else None
        results.append({
            "rank": None,
            "name": label,
            "source": idea.get("source"),
            "description": idea.get("description", ""),
            "weighted_score": round(weighted, 2) if complete else None,
            "scores": scores,
            "missing_scores": missing + bad,
            "effort": idea.get("effort"),
            "riskiest_assumption": assumption if has_assumption else None,
            "assumption_type": risk_type,
            "confidence": confidence,
            "validation_suggestion": VALIDATION_BY_RISK.get(risk_type),
            "weakest_criterion": weakest,
        })

    ranked = sorted([r for r in results if r["weighted_score"] is not None], key=lambda x: -x["weighted_score"])
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    unranked = [r for r in results if r["weighted_score"] is None]
    return {
        "context": context,
        "weights": {k: round(w, 3) for k, w in weights.items()},
        "read": {"ideas": len(results), "ranked": len(ranked), "unranked": len(unranked)},
        "ideas": ranked + unranked,
        "top_5": ranked[:5],
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def print_report(result: dict) -> None:
    ctx = result.get("context", {})
    print(f"\nIdea Scoring: {ctx.get('target_outcome', 'no target_outcome given')}")
    print("=" * 70)
    rd = result["read"]
    print(f"Read {rd['ideas']} ideas: {rd['ranked']} fully scored, {rd['unranked']} not ranked (missing scores).")
    print("Weights (normalised): " + ", ".join(f"{k} {w}" for k, w in result["weights"].items()))
    print(f"\n  {'Rank':>4} {'Name':<27} {'Score':>6} {'Effort':<6} Weakest")
    for idea in result["ideas"]:
        name = idea["name"][:25] + ".." if len(idea["name"]) > 27 else idea["name"]
        score = f"{idea['weighted_score']:.2f}" if idea["weighted_score"] is not None else "n/a"
        rank = idea["rank"] if idea["rank"] else "-"
        print(f"  {rank:>4} {name:<27} {score:>6} {idea['effort'] or '-':<6} {idea['weakest_criterion'] or '-'}")
    print("\nTop 5:")
    for idea in result["top_5"]:
        print(f"  #{idea['rank']} {idea['name']} ({idea['weighted_score']:.2f}, confidence {idea['confidence'] if idea['confidence'] is not None else 'not stated'})")
        if idea["riskiest_assumption"]:
            print(f"     Riskiest assumption ({idea['assumption_type']}): {idea['riskiest_assumption']}")
            print(f"     Test: {idea['validation_suggestion']}")
    if result["findings"]:
        print("\nFindings:")
        for f in result["findings"]:
            print(f"  - {f['idea']}: {f['rule']} [{f['quote']}]\n      Fix: {f['fix']}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    """Input template only (not analysis output)."""
    example = {
        "context": {"target_outcome": "Reduce time-to-value from 14 days to 3 days"},
        "ideas": [
            {
                "name": "Guided Onboarding Wizard",
                "source": "PM",
                "description": "Step-by-step wizard for first-time setup",
                "effort": "M",
                "riskiest_assumption": "Users will complete the wizard rather than skip it",
                "confidence": 7,
                "scores": {"customer_impact": 9, "strategic_alignment": 8, "feasibility": 7, "speed_to_validate": 6, "differentiation": 5},
            },
            {
                "name": "Smart Defaults Engine",
                "source": "Engineer",
                "description": "Auto-configure settings based on industry and company size",
                "effort": "L",
                "riskiest_assumption": "We can accurately predict useful defaults from limited signup data",
                "confidence": 3,
                "scores": {"customer_impact": 7, "strategic_alignment": 7, "feasibility": 5, "speed_to_validate": 4, "differentiation": 8},
            },
            {
                "name": "Interactive Demo Mode",
                "source": "Designer",
                "description": "Pre-populated demo environment users can explore before committing",
                "effort": "S",
                "riskiest_assumption": "Exploring a demo translates to higher activation",
                "scores": {"customer_impact": 6, "strategic_alignment": 6, "feasibility": 8, "speed_to_validate": 9, "differentiation": 6},
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Score and rank product ideas. Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("--ideas", type=str, help="Path to ideas JSON file")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--example", action="store_true", help="print an input template and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    if not args.ideas:
        raise InputError("--ideas is required (or --example for the input shape)")
    result = score_ideas(load_data(args.ideas))
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
