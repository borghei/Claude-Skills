#!/usr/bin/env python3
"""
Deal Complexity Scorer

Scores a technology deal across 7 dimensions from a JSON parameter file and
reports tier, timeline, rounds and focus areas. Tier names, timelines, rounds
and approval levels are internal planning heuristics, not market benchmarks.

Usage:
    python3 deal_complexity_scorer.py deal_params.json
    python3 deal_complexity_scorer.py deal_params.json --format json
    python3 deal_complexity_scorer.py deal_params.json --deal-value 5000000

Required JSON fields (a missing field is an error, never defaulted):
    deal_value (number > 0), duration_months (int > 0), parties (int >= 2),
    regulatory_requirements (list, may be empty), multi_jurisdictional (bool),
    technical_complexity (low|moderate|high|very_high),
    strategic_importance (low|moderate|high|strategic),
    ip_sensitivity (low|moderate|high|critical)
Optional booleans that add technical complexity when true:
    custom_development, data_processing, system_integration

Exit codes: 0 scored with no dimension at 4 or above and no contradictions,
1 findings to act on, 2 unusable input.
"""

import argparse
import json
import math
import sys
import re
from typing import Any, Dict, List, Optional, Tuple


# Deal tier definitions
DEAL_TIERS: Dict[int, Dict[str, Any]] = {
    1: {
        "name": "Standard",
        "value_range": "$100K - $500K",
        "timeline_weeks": "2-4",
        "expected_rounds": "1-2",
        "focus": ["Standard terms review", "Basic SLA alignment", "Payment terms"],
        "approval_level": "Department Head",
    },
    2: {
        "name": "Enhanced",
        "value_range": "$500K - $1M",
        "timeline_weeks": "4-6",
        "expected_rounds": "2-3",
        "focus": ["Liability caps", "IP provisions", "SLA customization", "Data protection"],
        "approval_level": "VP / Director",
    },
    3: {
        "name": "Complex",
        "value_range": "$1M - $3M",
        "timeline_weeks": "6-10",
        "expected_rounds": "3-5",
        "focus": ["Full liability framework", "IP ownership structure", "Custom SLAs", "Regulatory compliance", "Indemnification"],
        "approval_level": "SVP / General Counsel",
    },
    4: {
        "name": "Strategic",
        "value_range": "$3M - $10M",
        "timeline_weeks": "10-16",
        "expected_rounds": "5-8",
        "focus": ["Enterprise liability framework", "Complex IP arrangements", "Multi-year SLAs with escalation", "Full regulatory suite", "Governance structure"],
        "approval_level": "C-Suite / Board Committee",
    },
    5: {
        "name": "Transformational",
        "value_range": "$10M+",
        "timeline_weeks": "16-26",
        "expected_rounds": "8-12",
        "focus": ["Bespoke liability and indemnification", "IP co-development framework", "Mission-critical SLAs", "Full regulatory and audit rights", "Joint governance", "Exit and transition planning"],
        "approval_level": "Board Approval",
    },
}

# Scoring criteria for each dimension (1-5 scale)
CRITICALITY_MAP = {"low": 1, "moderate": 2, "high": 4, "critical": 5}
COMPLEXITY_MAP = {"low": 1, "moderate": 2, "high": 4, "very_high": 5}
IMPORTANCE_MAP = {"low": 1, "moderate": 2, "high": 4, "strategic": 5}

# Regulatory complexity weights
REGULATORY_WEIGHTS: Dict[str, float] = {
    "GDPR": 1.5, "DORA": 2.0, "NIS2": 1.8, "SOX": 1.5,
    "HIPAA": 1.8, "PCI_DSS": 1.5, "ISO_27001": 1.0, "SOC_2": 1.0,
    "FedRAMP": 2.5, "CCPA": 1.0, "EU_AI_ACT": 2.0,
}


def score_value_dimension(deal_value: float) -> Tuple[int, str]:
    """Score the deal value dimension (1-5)."""
    if deal_value < 500_000:
        return 1, f"${deal_value:,.0f} -- Standard tier, minimal complexity from value alone"
    elif deal_value < 1_000_000:
        return 2, f"${deal_value:,.0f} -- Enhanced tier, moderate commercial scrutiny"
    elif deal_value < 3_000_000:
        return 3, f"${deal_value:,.0f} -- Complex tier, significant commercial and legal review"
    elif deal_value < 10_000_000:
        return 4, f"${deal_value:,.0f} -- Strategic tier, executive-level commercial terms"
    else:
        return 5, f"${deal_value:,.0f} -- Transformational tier, board-level commercial significance"


def score_regulatory_dimension(regulations: List[str]) -> Tuple[int, str]:
    """Score regulatory complexity based on applicable frameworks."""
    if not regulations:
        return 1, "No specific regulatory requirements identified"

    total_weight = sum(REGULATORY_WEIGHTS.get(r.upper().replace(" ", "_"), 1.0) for r in regulations)
    count = len(regulations)

    if total_weight <= 1.5:
        score = 1
    elif total_weight <= 3.0:
        score = 2
    elif total_weight <= 5.0:
        score = 3
    elif total_weight <= 8.0:
        score = 4
    else:
        score = 5

    reg_list = ", ".join(regulations)
    return score, f"{count} framework(s): {reg_list} (weighted complexity: {total_weight:.1f})"


def score_technical_dimension(params: Dict[str, Any]) -> Tuple[int, str]:
    """Score technical complexity."""
    base = COMPLEXITY_MAP.get(params.get("technical_complexity", "low"), 1)
    factors: List[str] = []

    if params.get("custom_development", False):
        base = min(5, base + 1)
        factors.append("custom development")
    if params.get("data_processing", False):
        base = min(5, base + 1)
        factors.append("data processing")
    if params.get("system_integration", False):
        base = min(5, base + 1)
        factors.append("system integration")

    detail = f"Base: {params.get('technical_complexity', 'low')}"
    if factors:
        detail += f" + {', '.join(factors)}"
    return min(5, base), detail


def score_multiparty_dimension(parties: int, multi_jurisdictional: bool) -> Tuple[int, str]:
    """Score multi-party and jurisdictional complexity."""
    if parties <= 2 and not multi_jurisdictional:
        return 1, f"{parties} parties, single jurisdiction"
    elif parties <= 2 and multi_jurisdictional:
        return 3, f"{parties} parties, multi-jurisdictional"
    elif parties <= 4:
        score = 3 if not multi_jurisdictional else 4
        return score, f"{parties} parties, {'multi-jurisdictional' if multi_jurisdictional else 'single jurisdiction'}"
    else:
        return 5, f"{parties} parties, {'multi-jurisdictional' if multi_jurisdictional else 'single jurisdiction'}"


def score_duration_dimension(months: int) -> Tuple[int, str]:
    """Score contract duration complexity."""
    if months <= 12:
        return 1, f"{months} months -- short-term, minimal long-term risk exposure"
    elif months <= 24:
        return 2, f"{months} months -- medium-term, moderate renewal and escalation considerations"
    elif months <= 36:
        return 3, f"{months} months -- multi-year, requires escalation caps and exit planning"
    elif months <= 60:
        return 4, f"{months} months -- long-term, significant lock-in and exit complexity"
    else:
        return 5, f"{months} months -- extended commitment, full lifecycle planning required"


def score_strategic_dimension(importance: str) -> Tuple[int, str]:
    """Score strategic importance."""
    score = IMPORTANCE_MAP.get(importance, 1)
    descriptions = {
        1: "Low strategic importance -- commodity service, easily replaceable",
        2: "Moderate strategic importance -- enhances operations but alternatives exist",
        4: "High strategic importance -- core to business operations, limited alternatives",
        5: "Strategic/transformational -- defines competitive advantage, no viable alternatives",
    }
    return score, descriptions.get(score, "Unknown importance level")


def score_ip_dimension(sensitivity: str, custom_dev: bool) -> Tuple[int, str]:
    """Score IP sensitivity."""
    base = CRITICALITY_MAP.get(sensitivity, 1)
    if custom_dev and base < 5:
        base = min(5, base + 1)

    descriptions = {
        1: "Low IP sensitivity -- standard off-the-shelf services",
        2: "Moderate IP sensitivity -- some customization, clear ownership lines",
        3: "Notable IP sensitivity -- significant customization, ownership negotiation needed",
        4: "High IP sensitivity -- custom development with co-created IP",
        5: "Critical IP sensitivity -- core technology, trade secrets, or competitive advantage at stake",
    }
    return base, descriptions.get(base, "Unknown IP sensitivity level")


def calculate_composite(dimensions: Dict[str, Dict[str, Any]]) -> Tuple[float, int]:
    """Calculate weighted composite score and determine deal tier."""
    weights = {
        "value": 1.5, "regulatory": 1.3, "technical": 1.0,
        "multi_party": 0.8, "duration": 0.8, "strategic": 1.2, "ip_sensitivity": 1.0,
    }

    weighted_sum = sum(dimensions[d]["score"] * weights[d] for d in dimensions)
    total_weight = sum(weights[d] for d in dimensions)
    composite = weighted_sum / total_weight

    # Map composite to tier
    if composite <= 1.5:
        tier = 1
    elif composite <= 2.5:
        tier = 2
    elif composite <= 3.3:
        tier = 3
    elif composite <= 4.2:
        tier = 4
    else:
        tier = 5

    return round(composite, 2), tier


REQUIRED: Dict[str, str] = {
    "deal_value": "number", "duration_months": "int", "parties": "int",
    "regulatory_requirements": "list", "multi_jurisdictional": "bool",
    "technical_complexity": "enum", "strategic_importance": "enum", "ip_sensitivity": "enum",
}
ENUMS: Dict[str, Dict[str, int]] = {
    "technical_complexity": COMPLEXITY_MAP,
    "strategic_importance": IMPORTANCE_MAP,
    "ip_sensitivity": CRITICALITY_MAP,
}
DATA_REGS = {"GDPR", "HIPAA", "CCPA", "PCI_DSS"}

DIM_FIX: Dict[str, str] = {
    "value": "Escalate approval to the tier's approval level before the first redline and agree a walk-away position in writing.",
    "regulatory": "List which listed frameworks bind each party; add only genuine regulatory clauses (see references/regulatory_leverage.md) and a compliance-change clause.",
    "technical": "Attach a statement of work with acceptance criteria and named integrations; negotiate change control before liability caps.",
    "multi_party": "Name one lead negotiator per party, fix governing law and venue early, and use a single consolidated draft.",
    "duration": "Add price-escalation caps, a termination-for-convenience or benchmarking clause, and an exit/transition plan.",
    "strategic": "Secure step-in/transition rights and an escrow or data-export clause so the service is replaceable.",
    "ip_sensitivity": "Settle background vs foreground IP and the licence-back before commercial terms; see references/three_position_framework.md.",
}


def die(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def validate(params: Any) -> None:
    if not isinstance(params, dict):
        die("input must be a JSON object of deal parameters.")
    missing = [k for k in REQUIRED if k not in params]
    if missing:
        die("missing required field(s): " + ", ".join(missing) + ".")
    for k, kind in REQUIRED.items():
        v = params[k]
        if kind == "number" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0):
            die(f"{k} must be a positive number, got {v!r}.")
        if kind == "int" and (isinstance(v, bool) or not isinstance(v, int) or v <= 0):
            die(f"{k} must be a positive whole number, got {v!r}.")
        if k == "parties" and params[k] < 2:
            die(f"parties must be at least 2, got {v!r}.")
        if kind == "list" and (not isinstance(v, list) or not all(isinstance(x, str) for x in v)):
            die(f"{k} must be a list of framework names (strings), got {v!r}.")
        if kind == "bool" and not isinstance(v, bool):
            die(f"{k} must be true or false, got {v!r}.")
        if kind == "enum" and v not in ENUMS[k]:
            die(f"{k} must be one of {', '.join(ENUMS[k])}, got {v!r}.")
    for k in ("custom_development", "data_processing", "system_integration"):
        if k in params and not isinstance(params[k], bool):
            die(f"{k} must be true or false, got {params[k]!r}.")


def build_result(params: Dict[str, Any]) -> Dict[str, Any]:
    dims: Dict[str, Dict[str, Any]] = {}
    s, d = score_value_dimension(params["deal_value"]); dims["value"] = {"score": s, "detail": d}
    s, d = score_regulatory_dimension(params["regulatory_requirements"]); dims["regulatory"] = {"score": s, "detail": d}
    s, d = score_technical_dimension(params); dims["technical"] = {"score": s, "detail": d}
    s, d = score_multiparty_dimension(params["parties"], params["multi_jurisdictional"]); dims["multi_party"] = {"score": s, "detail": d}
    s, d = score_duration_dimension(params["duration_months"]); dims["duration"] = {"score": s, "detail": d}
    s, d = score_strategic_dimension(params["strategic_importance"]); dims["strategic"] = {"score": s, "detail": d}
    s, d = score_ip_dimension(params["ip_sensitivity"], params.get("custom_development", False)); dims["ip_sensitivity"] = {"score": s, "detail": d}
    composite, tier = calculate_composite(dims)

    findings: List[Dict[str, Any]] = []
    for name, v in dims.items():
        if v["score"] >= 4:
            findings.append({"dimension": name, "score": v["score"], "quote": f"{name}: {v['detail']}",
                             "rule": "dimension score 4 or 5 of 5 (internal heuristic threshold)", "fix": DIM_FIX[name]})
    regs = {r.upper().replace(" ", "_") for r in params["regulatory_requirements"]}
    unknown = sorted(r for r in params["regulatory_requirements"] if r.upper().replace(" ", "_") not in REGULATORY_WEIGHTS)
    if unknown:
        findings.append({"dimension": "regulatory", "score": None,
                         "quote": "regulatory_requirements: " + ", ".join(unknown),
                         "rule": "framework name not in the scorer's table, weighted 1.0 by default",
                         "fix": "Use one of: " + ", ".join(sorted(REGULATORY_WEIGHTS)) + ", or confirm the default weight is acceptable."})
    if regs & DATA_REGS and not params.get("data_processing", False):
        findings.append({"dimension": "technical", "score": None,
                         "quote": f"regulatory_requirements lists {', '.join(sorted(regs & DATA_REGS))} but data_processing is not true",
                         "rule": "data-protection frameworks imply personal-data processing",
                         "fix": "Set \"data_processing\": true (adds technical complexity) or remove the framework."})
    if params.get("custom_development") and params["ip_sensitivity"] == "low":
        findings.append({"dimension": "ip_sensitivity", "score": None,
                         "quote": "custom_development is true but ip_sensitivity is \"low\"",
                         "rule": "custom work creates ownership questions",
                         "fix": "Raise ip_sensitivity to at least \"moderate\" or confirm no custom IP is created."})
    findings.sort(key=lambda f: -(f["score"] or 0))
    actions: List[str] = []
    for f in findings:
        if len(actions) < 3:
            actions.append(f"{f['dimension'].replace('_', ' ').title()}: {f['fix']}")
    return {
        "verdict": f"FIX {len(findings)} issues" if findings else "PASS",
        "composite_score": composite,
        "tier": tier,
        "tier_details": DEAL_TIERS[tier],
        "dimensions": dims,
        "findings": findings,
        "next_actions": actions,
        "read": {"fields": sorted(params.keys())},
        "note": "Tier, timeline, rounds and approval levels are internal heuristics, not market benchmarks.",
        "input_parameters": params,
    }


def format_text_output(r: Dict[str, Any]) -> str:
    t = r["tier_details"]
    out = ["DEAL COMPLEXITY ASSESSMENT",
           f"Read: {len(r['read']['fields'])} fields ({', '.join(r['read']['fields'])})", "",
           f"Composite score: {r['composite_score']:.2f} / 5.00 (weighted mean of 7 dimensions, heuristic)",
           f"Deal tier:       {r['tier']} - {t['name']} (heuristic; typical value {t['value_range']})",
           f"Timeline:        {t['timeline_weeks']} weeks, {t['expected_rounds']} rounds (planning heuristic)",
           f"Approval level:  {t['approval_level']}", "", "Dimensions:"]
    for name, v in r["dimensions"].items():
        bar = "#" * v["score"] + "." * (5 - v["score"])
        out.append(f"  {name.replace('_', ' ').title():<16} [{bar}] {v['score']}/5  {v['detail']}")
    out.append("")
    out.append("Focus areas: " + "; ".join(t["focus"]))
    out.append("")
    if r["findings"]:
        out.append("Findings:")
        for i, f in enumerate(r["findings"], 1):
            out.append(f"  {i}. {f['quote']}")
            out.append(f"     Rule: {f['rule']}")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
        out.append("Next actions:")
        for i, a in enumerate(r["next_actions"], 1):
            out.append(f"  {i}. {a}")
        out.append("")
    out.append(r["verdict"])
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Score deal complexity across 7 dimensions. Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input_file", help="Path to JSON file with deal parameters")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--deal-value", type=float, help="Override deal value in dollars")
    args = parser.parse_args()

    try:
        with open(args.input_file, "r", encoding="utf-8") as f:
            params = json.load(f)
    except FileNotFoundError:
        die(f"file not found: {args.input_file}")
    except json.JSONDecodeError as e:
        die(f"invalid JSON in {args.input_file}: {e}")
    except (OSError, UnicodeDecodeError) as e:
        die(f"cannot read {args.input_file}: {e}")

    if args.deal_value is not None and isinstance(params, dict):
        params["deal_value"] = args.deal_value
    validate(params)
    result = build_result(params)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_text_output(result))
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
