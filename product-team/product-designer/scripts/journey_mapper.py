#!/usr/bin/env python3
"""
User Journey Mapper

Creates structured user journey maps from stage definitions.
Identifies pain points, emotional curves, and opportunity areas, and flags
low points in the journey that have no opportunity recorded against them.

Pre-built templates live in references/journey-templates.json.
Uses ONLY Python standard library.

Usage:
    python journey_mapper.py --template saas
    python journey_mapper.py --stages stages.json
    python journey_mapper.py --template ecommerce --format json

Exit codes:
    0  journey mapped, every low point (emotion <= 2) has at least one opportunity
    1  a low point has no opportunity recorded (finding 'unaddressed-low-point')
    2  bad input (missing file, invalid JSON, no stages, emotion score outside 1-5)
"""

import argparse
import json
import os
import sys
from typing import Dict, List

DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "journey-templates.json")
LOW_POINT = 2

with open(DATA_PATH, "r", encoding="utf-8") as _f:
    JOURNEY_TEMPLATES = json.load(_f)


class InputError(Exception):
    """Raised for a journey file the mapper cannot read; reported with exit code 2."""


def validate_journey(journey: Dict) -> None:
    """Check the fields the map and metrics depend on."""
    if not isinstance(journey, dict):
        raise InputError("journey file must be a JSON object with 'name', 'persona', 'goal' and 'stages'")
    for key in ("name", "persona", "goal"):
        if not isinstance(journey.get(key), str) or not journey[key].strip():
            raise InputError(f"journey needs a non-empty '{key}'")
    stages = journey.get("stages")
    if not isinstance(stages, list) or not stages:
        raise InputError("journey needs a non-empty 'stages' list")
    for i, stage in enumerate(stages, 1):
        if not isinstance(stage, dict) or not isinstance(stage.get("name"), str) or not stage["name"].strip():
            raise InputError(f"stage {i} needs a 'name' (text)")
        score = (stage.get("emotions") or {}).get("score") if isinstance(stage.get("emotions"), dict) else None
        if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 5:
            raise InputError(f"stage '{stage['name']}': emotions.score must be an integer 1-5, got {score!r}")
        for key in ("actions", "touchpoints", "pain_points", "opportunities"):
            if not isinstance(stage.get(key, []), list):
                raise InputError(f"stage '{stage['name']}': '{key}' must be a list")
        stage.setdefault("actions", [])
        stage.setdefault("touchpoints", [])
        stage["emotions"].setdefault("label", "")


def calculate_journey_metrics(stages: List[Dict]) -> Dict:
    """Calculate journey health metrics."""
    emotion_scores = [s["emotions"]["score"] for s in stages]

    # Find biggest drops
    drops = []
    for i in range(1, len(emotion_scores)):
        diff = emotion_scores[i] - emotion_scores[i - 1]
        if diff < 0:
            drops.append({
                "from_stage": stages[i - 1]["name"],
                "to_stage": stages[i]["name"],
                "drop": abs(diff),
            })

    drops.sort(key=lambda x: -x["drop"])

    all_pain_points = []
    for stage in stages:
        for pp in stage.get("pain_points", []):
            all_pain_points.append({"stage": stage["name"], "pain_point": pp})

    total_opportunities = sum(len(s.get("opportunities", [])) for s in stages)

    return {
        "total_stages": len(stages),
        "avg_emotion_score": round(sum(emotion_scores) / len(emotion_scores), 1),
        "lowest_emotion_stage": stages[emotion_scores.index(min(emotion_scores))]["name"],
        "highest_emotion_stage": stages[emotion_scores.index(max(emotion_scores))]["name"],
        "biggest_drops": drops[:3],
        "total_pain_points": len(all_pain_points),
        "total_opportunities": total_opportunities,
        "critical_stage": stages[emotion_scores.index(min(emotion_scores))]["name"],
    }


def _thin(text) -> bool:
    """True for placeholder text: under 3 characters or without a single letter ('x', '-', '1')."""
    t = str(text).strip()
    return len(t) < 3 or not any(c.isalpha() for c in t)


def find_gaps(journey: Dict, custom: bool) -> List[Dict]:
    """Findings, each quoting the input and giving a fix. 'fail' sets exit 1, 'warn' does not."""
    findings = []

    def add(level, rule, stage, message, fix):
        findings.append({"level": level, "rule": rule, "stage": stage, "message": message, "fix": fix})

    for stage in journey["stages"]:
        name = stage["name"]
        label = stage["emotions"].get("label") or ""
        score = stage["emotions"]["score"]
        if custom:
            for key in ("actions", "touchpoints", "pain_points", "opportunities"):
                for text in stage.get(key, []):
                    if not isinstance(text, str) or _thin(text):
                        add("fail", "placeholder-text", name, f"{key} contains {text!r}, which says nothing",
                            f"replace {text!r} with a concrete observation (who did what, how often)")
            if not stage.get("actions") and not stage.get("touchpoints"):
                add("warn", "empty-stage", name, "stage has no actions and no touchpoints",
                    f"list what the user does in '{name}' and where (screen, email, call)")
        if score > LOW_POINT:
            continue
        pains = stage.get("pain_points") or []
        quote = pains[0] if pains else label
        if not stage.get("opportunities"):
            target = f'"{quote}"' if quote else "this low point"
            add("fail", "unaddressed-low-point", name,
                f"emotion is {score}/5 ({label!r}) and no opportunity is recorded",
                f"add at least one opportunity under '{name}' that removes {target}, or record why the team accepts it")
        if not pains:
            add("warn", "unexplained-low-point", name, f"emotion is {score}/5 ({label!r}) but no pain point says why",
                f"add the pain point behind {label!r} with its source (interview, ticket count)" if label
                else f"add the pain point behind the {score}/5 score with its source")
    scores = [s["emotions"]["score"] for s in journey["stages"]]
    if custom and len(scores) > 2 and len(set(scores)) == 1:
        add("warn", "flat-curve", None, f"every stage scores {scores[0]}/5, so the map cannot point to a stage to fix",
            "re-score each stage from the evidence; if users really feel the same throughout, say so in 'evidence'")
    evidence = journey.get("evidence")
    if custom and (not evidence or len(str(evidence).strip()) < 15):
        add("warn", "no-evidence", None,
            "no usable 'evidence' field" if not evidence else f"evidence is {evidence!r}",
            "name the interviews, tickets or analytics behind this map, e.g. '12 interviews (Oct 2026), 340 tickets'")
    return findings


def format_human_output(journey: Dict, metrics: Dict) -> str:
    """Format journey map as human-readable text."""
    lines = []
    lines.append("=" * 60)
    lines.append(f"USER JOURNEY MAP: {journey['name']}")
    lines.append("=" * 60)
    lines.append(f"\n  Persona: {journey['persona']}")
    lines.append(f"  Goal:    {journey['goal']}")
    if journey.get("evidence"):
        lines.append(f"  Evidence: {journey['evidence']}")

    lines.append("\n  EMOTION CURVE")
    lines.append("  " + "-" * 50)
    width = max([15] + [len(s["name"]) for s in journey["stages"]])  # long names keep the bars aligned
    for stage in journey["stages"]:
        score = stage["emotions"]["score"]
        bar = "*" * (score * 6)
        label = stage["emotions"]["label"]
        lines.append(f"  {stage['name']:<{width}} {'|' + bar:<32} {score}/5 - {label}")

    for stage in journey["stages"]:
        lines.append(f"\n  STAGE: {stage['name'].upper()}")
        lines.append("  " + "-" * 40)
        for title, key, mark in (("Actions", "actions", "-"), ("Touchpoints", "touchpoints", "-"),
                                 ("Pain Points", "pain_points", "!"), ("Opportunities", "opportunities", ">")):
            lines.append(f"  {title}:")
            for item in stage.get(key, []):
                lines.append(f"    {mark} {item}")

    lines.append("\n  JOURNEY HEALTH METRICS")
    lines.append("  " + "-" * 50)
    lines.append(f"  Avg emotion score:   {metrics['avg_emotion_score']}/5")
    lines.append(f"  Lowest point:        {metrics['lowest_emotion_stage']}")
    lines.append(f"  Highest point:       {metrics['highest_emotion_stage']}")
    lines.append(f"  Total pain points:   {metrics['total_pain_points']}")
    lines.append(f"  Total opportunities: {metrics['total_opportunities']}")

    if metrics["biggest_drops"]:
        lines.append("\n  BIGGEST EMOTION DROPS (prioritize these transitions)")
        for drop in metrics["biggest_drops"]:
            lines.append(f"    {drop['from_stage']} -> {drop['to_stage']} (dropped {drop['drop']} points)")

    return "\n".join(lines)


def format_findings(findings: List[Dict]) -> str:
    """Text block for gaps; empty when the map has none."""
    if not findings:
        return ""
    lines = ["\n  FINDINGS"]
    for f in findings:
        where = f" [{f['stage']}]" if f["stage"] else ""
        lines.append(f"    {f['level'].upper():<4} {f['rule']}{where}: {f['message']}")
        lines.append(f"         fix: {f['fix']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Create structured user journey maps with emotion curves and opportunity analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python journey_mapper.py --template saas
  python journey_mapper.py --template mobile_app --format json
  python journey_mapper.py --stages my_journey.json

Available templates: saas, ecommerce, mobile_app
Exit codes: 0 mapped, 1 a low point (emotion <= 2) has no opportunity, 2 bad input
        """,
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--template", "-t", choices=list(JOURNEY_TEMPLATES.keys()), help="Use pre-built journey template")
    group.add_argument("--stages", "-s", help="Path to custom stages JSON file")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Same as --format json")

    args = parser.parse_args()
    as_json = args.json or args.format == "json"

    try:
        if args.template:
            journey = JOURNEY_TEMPLATES[args.template]
        else:
            with open(args.stages, "r", encoding="utf-8") as f:
                journey = json.load(f)
        validate_journey(journey)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    metrics = calculate_journey_metrics(journey["stages"])
    findings = find_gaps(journey, custom=bool(args.stages))

    if as_json:
        fails = sum(f["level"] == "fail" for f in findings)
        output = {"verdict": f"FIX {fails} issues" if fails else "PASS", "journey": journey, "metrics": metrics}
        if args.template:
            output["note"] = "TEMPLATE: a starting point, not your data"
        if findings:
            output["findings"] = findings
        print(json.dumps(output, indent=2))
    else:
        if args.template:
            print("TEMPLATE: a starting point, not your data. Copy it to JSON, replace every stage with research, run --stages.\n")
        print(format_human_output(journey, metrics) + format_findings(findings))
    fails = sum(f["level"] == "fail" for f in findings)
    if not as_json:
        print(f"\n  {'FIX ' + str(fails) + ' issues' if fails else 'PASS'}"
              f"{' (' + str(len(findings) - fails) + ' warnings)' if fails != len(findings) else ''}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
