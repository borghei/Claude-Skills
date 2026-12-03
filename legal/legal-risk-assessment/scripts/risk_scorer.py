#!/usr/bin/env python3
"""
Legal Risk Scorer

Scores legal risks on a 5x5 Severity x Likelihood matrix and assigns
GREEN/YELLOW/ORANGE/RED levels with a recommended action. Single-risk mode
or batch mode from a JSON register. An optional "trigger" on a risk
(active_litigation, government_investigation, criminal_exposure) forces RED,
because those override the matrix.

Usage:
    python3 risk_scorer.py --severity 4 --likelihood 3 --category Contract --description "SLA breach"
    python3 risk_scorer.py --input risks.json --format json

Exit codes: 0 no ORANGE/RED risk, 1 at least one ORANGE/RED risk (needs action),
2 unusable input (one-line message on stderr).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

# Heuristic bands (see references/risk_framework.md); not published benchmarks.
SEVERITY_LABELS: Dict[int, str] = {1: "Negligible", 2: "Minor", 3: "Moderate", 4: "Major", 5: "Critical"}
SEVERITY_EXPOSURE: Dict[int, str] = {1: "<0.1% revenue", 2: "0.1-1% revenue", 3: "1-5% revenue", 4: "5-15% revenue", 5: ">15% revenue"}
LIKELIHOOD_LABELS: Dict[int, str] = {1: "Remote", 2: "Unlikely", 3: "Possible", 4: "Likely", 5: "Almost Certain"}
LIKELIHOOD_PROBABILITY: Dict[int, str] = {1: "<5%", 2: "5-20%", 3: "20-50%", 4: "50-80%", 5: ">80%"}

VALID_CATEGORIES: List[str] = [
    "Contract", "Regulatory", "Litigation", "IP",
    "Data Privacy", "Employment", "Corporate",
]
VALID_TRIGGERS: List[str] = ["active_litigation", "government_investigation", "criminal_exposure"]

ACTIONS: Dict[str, str] = {
    "GREEN": "Accept — document risk, monitor quarterly, no immediate action required",
    "YELLOW": "Monitor — assign risk owner, implement controls, review monthly",
    "ORANGE": "Mitigate — escalate to senior counsel, develop contingency plan, consider outside counsel",
    "RED": "Escalate — immediate escalation, assemble response team, engage outside counsel, board reporting",
}


class InputError(Exception):
    """Unusable input; main() turns it into exit 2."""


def get_risk_level(score: int) -> str:
    if score <= 4:
        return "GREEN"
    if score <= 9:
        return "YELLOW"
    if score <= 15:
        return "ORANGE"
    return "RED"


def get_recommended_action(level: str) -> str:
    return ACTIONS[level]


def validate_risk(risk: Any) -> Tuple[bool, str]:
    """Strictly validate one risk entry. No defaults are invented."""
    if not isinstance(risk, dict):
        return False, f"entry must be an object, got {type(risk).__name__}"
    for field in ("severity", "likelihood", "category", "description"):
        if field not in risk:
            return False, f"missing required field: {field}"
    for field in ("severity", "likelihood"):
        v = risk[field]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
            return False, f"{field} must be an integer 1-5, got: {v!r}"
    if risk["category"] not in VALID_CATEGORIES:
        return False, f"invalid category {risk['category']!r}; valid: {', '.join(VALID_CATEGORIES)}"
    if not isinstance(risk["description"], str) or not risk["description"].strip():
        return False, "description must be non-empty text"
    trig = risk.get("trigger")
    if trig is not None and trig not in VALID_TRIGGERS:
        return False, f"invalid trigger {trig!r}; valid: {', '.join(VALID_TRIGGERS)}"
    return True, ""


def score_risk(risk: Dict[str, Any]) -> Dict[str, Any]:
    sev, lik = risk["severity"], risk["likelihood"]
    score = sev * lik
    level = get_risk_level(score)
    trigger = risk.get("trigger")
    result: Dict[str, Any] = {
        "description": risk["description"],
        "category": risk["category"],
        "severity": sev,
        "severity_label": SEVERITY_LABELS[sev],
        "severity_exposure": SEVERITY_EXPOSURE[sev],
        "likelihood": lik,
        "likelihood_label": LIKELIHOOD_LABELS[lik],
        "likelihood_probability": LIKELIHOOD_PROBABILITY[lik],
        "score": score,
        "matrix_level": level,
        "trigger": trigger,
    }
    if trigger:
        level = "RED"
        result["override"] = f"mandatory trigger '{trigger}' forces RED regardless of score {score}"
    result["level"] = level
    result["recommended_action"] = get_recommended_action(level)
    return result


def generate_summary(scored: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(scored)
    dist = {"GREEN": 0, "YELLOW": 0, "ORANGE": 0, "RED": 0}
    for r in scored:
        dist[r["level"]] += 1
    scores = [r["score"] for r in scored]
    top = max(scored, key=lambda r: r["score"])
    return {
        "total": total,
        "distribution": dist,
        "average_score": round(sum(scores) / total, 1),
        "max_score": max(scores),
        "highest_risk": top["description"],
        "red_count": dist["RED"],
        "orange_count": dist["ORANGE"],
        "requires_escalation": dist["RED"] > 0,
    }


def load_risks(filepath: str) -> List[Dict[str, Any]]:
    path = Path(filepath)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {filepath}: {exc.__class__.__name__}")
    if not text.strip():
        raise InputError(f"{filepath} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {filepath}: {exc}")
    if isinstance(data, dict) and isinstance(data.get("risks"), list):
        risks = data["risks"]
    elif isinstance(data, list):
        risks = data
    else:
        raise InputError("JSON must be a top-level array or an object with a 'risks' array")
    if not risks:
        raise InputError("no risks in input")
    for i, r in enumerate(risks, 1):
        ok, msg = validate_risk(r)
        if not ok:
            raise InputError(f"risk #{i}: {msg}")
    return risks


def format_single(r: Dict[str, Any]) -> str:
    lines = [
        "=" * 60, "LEGAL RISK ASSESSMENT", "=" * 60, "",
        f"Description:    {r['description']}",
        f"Category:       {r['category']}", "",
        f"Severity:       {r['severity']} — {r['severity_label']} ({r['severity_exposure']}, heuristic band)",
        f"Likelihood:     {r['likelihood']} — {r['likelihood_label']} ({r['likelihood_probability']}, heuristic band)", "",
        f"Risk Score:     {r['score']} / 25",
        f"Risk Level:     {r['level']}",
    ]
    if r.get("override"):
        lines.append(f"Override:       {r['override']}")
    lines += ["", f"Action:         {r['recommended_action']}", "", "=" * 60]
    return "\n".join(lines)


def format_batch(scored: List[Dict[str, Any]], s: Dict[str, Any]) -> str:
    lines = ["=" * 70, "LEGAL RISK REGISTER — SCORED RESULTS", "=" * 70, "", "SUMMARY", "-" * 40,
             f"  Total Risks:      {s['total']}",
             f"  Average Score:    {s['average_score']}",
             f"  Highest Score:    {s['max_score']} ({s['highest_risk']})", "", "  Distribution:"]
    for level in ("RED", "ORANGE", "YELLOW", "GREEN"):
        c = s["distribution"][level]
        lines.append(f"    {level:8s}  {c:3d}  {'#' * c}")
    lines.append("")
    if s["requires_escalation"]:
        lines += ["  *** ESCALATION REQUIRED: RED-level risks detected ***", ""]
    lines += ["RISKS (highest score first)", "-" * 70]
    for i, r in enumerate(scored, 1):
        lines.append(f"\n  [{i}] {r['description']}")
        lines.append(f"      Category:    {r['category']}")
        lines.append(f"      Severity:    {r['severity']} ({r['severity_label']})   Likelihood: {r['likelihood']} ({r['likelihood_label']})")
        lines.append(f"      Score:       {r['score']}  Level: {r['level']}")
        if r.get("override"):
            lines.append(f"      Override:    {r['override']}")
        lines.append(f"      Action:      {r['recommended_action']}")
    lines += ["", "=" * 70]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Legal Risk Scorer — 5x5 Severity x Likelihood matrix. "
                    "Exit 0 = no ORANGE/RED risk, 1 = ORANGE/RED present, 2 = unusable input.")
    p.add_argument("--severity", type=int, help="Severity rating (1-5)")
    p.add_argument("--likelihood", type=int, help="Likelihood rating (1-5)")
    p.add_argument("--category", type=str, help=f"Risk category: {', '.join(VALID_CATEGORIES)}")
    p.add_argument("--description", type=str, help="Risk description")
    p.add_argument("--trigger", type=str, help=f"Optional mandatory trigger forcing RED: {', '.join(VALID_TRIGGERS)}")
    p.add_argument("--input", type=str, help="JSON risk register (batch mode)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    return p


def run(args: argparse.Namespace) -> int:
    as_json = args.json or args.format == "json"
    if args.input:
        risks = load_risks(args.input)
        scored = sorted((score_risk(r) for r in risks), key=lambda r: r["score"], reverse=True)
        summary = generate_summary(scored)
        if as_json:
            print(json.dumps({"risks": scored, "summary": summary, "generated": datetime.now().isoformat()}, indent=2))
        else:
            print(format_batch(scored, summary))
        return 1 if summary["red_count"] or summary["orange_count"] else 0
    single = [args.severity, args.likelihood, args.category, args.description]
    if any(v is None for v in single):
        raise InputError("give --input FILE, or all of --severity --likelihood --category --description")
    risk: Dict[str, Any] = {"severity": args.severity, "likelihood": args.likelihood,
                            "category": args.category, "description": args.description}
    if args.trigger:
        risk["trigger"] = args.trigger
    ok, msg = validate_risk(risk)
    if not ok:
        raise InputError(msg)
    result = score_risk(risk)
    print(json.dumps(result, indent=2) if as_json else format_single(result))
    return 1 if result["level"] in ("ORANGE", "RED") else 0


def main() -> int:
    args = build_parser().parse_args()
    try:
        return run(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
