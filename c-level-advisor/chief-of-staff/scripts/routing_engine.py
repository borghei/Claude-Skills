#!/usr/bin/env python3
"""
Advisory Routing Engine - Route questions to the right C-suite advisor(s).

Analyzes topics, scores complexity, and determines optimal routing path
(single advisor, dual, multi-advisor, or full board meeting).

Exit codes: 0 routed, 1 question matched no topic (unrouted), 2 unusable input.
"""

import argparse
import json
import re
import sys

ROUTING_TABLE = {
    "fundraising": {"primary": "CFO", "secondary": "CEO", "tertiary": None},
    "financial_model": {"primary": "CFO", "secondary": "CEO", "tertiary": None},
    "burn_rate": {"primary": "CFO", "secondary": "COO", "tertiary": None},
    "hiring": {"primary": "CHRO", "secondary": "COO", "tertiary": "CEO"},
    "org_structure": {"primary": "CHRO", "secondary": "COO", "tertiary": "CEO"},
    "performance": {"primary": "CHRO", "secondary": "CEO", "tertiary": None},
    "product_roadmap": {"primary": "CPO", "secondary": "CTO", "tertiary": None},
    "prioritization": {"primary": "CPO", "secondary": "CTO", "tertiary": None},
    "architecture": {"primary": "CTO", "secondary": "CPO", "tertiary": None},
    "tech_debt": {"primary": "CTO", "secondary": "CFO", "tertiary": None},
    "revenue": {"primary": "CRO", "secondary": "CFO", "tertiary": "CMO"},
    "pricing": {"primary": "CMO", "secondary": "CFO", "tertiary": "CRO"},
    "process": {"primary": "COO", "secondary": "CFO", "tertiary": None},
    "okrs": {"primary": "COO", "secondary": "CEO", "tertiary": None},
    "security": {"primary": "CISO", "secondary": "COO", "tertiary": "CTO"},
    "compliance": {"primary": "CISO", "secondary": "CFO", "tertiary": None},
    "direction": {"primary": "CEO", "secondary": None, "tertiary": None},
    "investors": {"primary": "CEO", "secondary": "CFO", "tertiary": None},
    "market_strategy": {"primary": "CMO", "secondary": "CRO", "tertiary": "CPO"},
    "m_and_a": {"primary": "CEO", "secondary": "CFO", "tertiary": "CTO"},
    "culture": {"primary": "CHRO", "secondary": "CEO", "tertiary": None},
    "international": {"primary": "CEO", "secondary": "CFO", "tertiary": "CRO"},
    "competitive": {"primary": "CMO", "secondary": "CPO", "tertiary": "CRO"},
    "change_management": {"primary": "COO", "secondary": "CHRO", "tertiary": None},
    "board_prep": {"primary": "CEO", "secondary": "CFO", "tertiary": None},
}

TOPIC_KEYWORDS = {
    "fundraising": ["fundraise", "fundraising", "raise", "series a", "series b", "series c", "seed round", "investors", "term sheet", "valuation"],
    "financial_model": ["financial model", "forecast", "projections", "budget"],
    "burn_rate": ["burn", "runway", "cash", "extend runway"],
    "hiring": ["hire", "hiring", "recruiting", "headcount", "talent", "candidate"],
    "org_structure": ["reorg", "restructure", "org design", "reporting"],
    "performance": ["performance review", "pip", "underperformer", "promotion"],
    "product_roadmap": ["roadmap", "features", "backlog", "product strategy"],
    "architecture": ["architecture", "tech stack", "infrastructure", "platform"],
    "tech_debt": ["tech debt", "technical debt", "refactor", "legacy"],
    "revenue": ["revenue", "sales", "pipeline", "quota", "deals"],
    "pricing": ["pricing", "price", "packaging", "monetization"],
    "security": ["security", "breach", "vulnerability", "zero trust"],
    "compliance": ["compliance", "soc 2", "iso 27001", "gdpr", "hipaa", "audit"],
    "m_and_a": ["acquisition", "merger", "m&a", "acquire", "acquiring"],
    "market_strategy": ["positioning", "brand", "marketing strategy", "go to market", "go-to-market"],
    "culture": ["culture", "values", "engagement", "morale"],
    "direction": ["vision", "strategy", "direction", "pivot"],
}


def match_topics(question: str) -> list:
    """Return [(topic, [matched keywords])] ranked by number of keyword hits.

    Keywords match on word boundaries so 'iso' never fires inside 'decision'.
    """
    q = question.lower()
    found = []
    for topic, keywords in TOPIC_KEYWORDS.items():
        hits = [kw for kw in keywords if re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", q)]
        if hits:
            found.append((topic, hits))
    found.sort(key=lambda t: -len(t[1]))
    return found


def estimate_complexity(domain_count: int) -> int:
    """Heuristic from the number of distinct topics matched (not a benchmark)."""
    return {0: 0, 1: 3, 2: 5, 3: 7}.get(domain_count, 9)


def route_question(question: str, topic: str = None, complexity: int = None) -> dict:
    matches = match_topics(question) if question else []
    notes = []
    if topic:
        primary_topic = topic
        evidence = [f"--topic {topic}"]
    elif matches:
        primary_topic = matches[0][0]
        evidence = matches[0][1]
    else:
        return {"verdict": "UNROUTED", "question": question, "matched": [],
                "fix": "Name the topic: re-run with --topic <name> (see --list-topics), or reword the question with the decision's subject (e.g. 'raise', 'hire', 'pricing').",
                "activated_advisors": []}

    routing = ROUTING_TABLE[primary_topic]
    other_topics = [t for t, _ in matches if t != primary_topic]
    if complexity is None:
        complexity = estimate_complexity(max(1, len(matches)))
        notes.append(f"Complexity {complexity}/10 estimated from {max(1, len(matches))} matched topic(s) (heuristic). Pass --complexity to override with the 5-factor score from SKILL.md.")
    else:
        notes.append(f"Complexity {complexity}/10 supplied by caller.")

    if complexity <= 3:
        rtype, depth = "SINGLE ADVISOR", 1
    elif complexity <= 6:
        rtype, depth = "DUAL ADVISOR", 2
    elif complexity <= 8:
        rtype, depth = "MULTI-ADVISOR", 3
    else:
        rtype, depth = "FULL BOARD MEETING", 3
    chain = [a for a in (routing["primary"], routing.get("secondary"), routing.get("tertiary")) if a]
    advisors = chain[:depth]
    # Other matched topics pull in their primary advisor when the route has room.
    if depth > 1:
        for t in other_topics:
            a = ROUTING_TABLE[t]["primary"]
            if a not in advisors and len(advisors) < 4:
                advisors.append(a)
                notes.append(f"Added {a}: question also matches topic '{t}'.")
    if rtype == "FULL BOARD MEETING":
        notes.append("Score 9-10: invoke the board-meeting protocol.")

    return {
        "verdict": "ROUTED",
        "question": question,
        "topic": primary_topic,
        "matched_keywords": evidence,
        "other_topics_matched": other_topics,
        "complexity_score": complexity,
        "routing_type": rtype,
        "activated_advisors": advisors,
        "notes": notes,
        "quality_checks": [
            {"check": "Company context loaded", "required": True},
            {"check": "Decision history checked for conflicts", "required": complexity >= 5},
            {"check": "Bottom line appears first in output", "required": True},
            {"check": "Actions have owners and deadlines", "required": True},
            {"check": "Conflicts named explicitly", "required": complexity >= 6},
            {"check": "Maximum 5 bullets per section", "required": True},
        ],
        "next_actions": [
            f"Send the question to {advisors[0]} first with company context.",
            "Check the decision log for earlier decisions on this topic." if complexity >= 5 else "Answer directly; log the decision.",
        ],
    }


def format_text(r: dict) -> str:
    q = r["question"]
    if r["verdict"] == "UNROUTED":
        return f'Question: "{q}"\nMatched topics: none\nFix: {r["fix"]}\nBLOCKED: question matched no topic'
    lines = [
        f'Question: "{q}"',
        f"Topic: {r['topic']} (matched: {', '.join(r['matched_keywords'])})",
        f"Complexity: {r['complexity_score']}/10",
        f"Routing: {r['routing_type']}",
        f"Advisors: {' -> '.join(r['activated_advisors'])}",
        "", "Notes:",
    ]
    lines += [f"  - {n}" for n in r["notes"]]
    lines += ["", "Quality checks:"]
    for qc in r["quality_checks"]:
        lines.append(f"  [{'Required' if qc['required'] else 'Optional'}] {qc['check']}")
    lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    lines.append(f"PASS: routed to {r['routing_type']}")
    return "\n".join(lines)


def die(msg: str):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    parser = argparse.ArgumentParser(description="Route advisory questions to appropriate C-suite role(s)")
    parser.add_argument("input", nargs="?", help="Text file holding the question (or use --question)")
    parser.add_argument("--question", "-q", help="Question to route")
    parser.add_argument("--topic", help="Pre-classified topic (see --list-topics)")
    parser.add_argument("--complexity", "-c", type=int, help="Complexity score 1-10 (default: estimated from topics matched)")
    parser.add_argument("--list-topics", action="store_true", help="List all topic routing")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()

    if args.list_topics:
        print("Topic Routing Table:")
        for topic, route in sorted(ROUTING_TABLE.items()):
            adv = [a for a in (route["primary"], route.get("secondary"), route.get("tertiary")) if a]
            print(f"  {topic:<22} -> {' -> '.join(adv)}")
        return

    question = args.question
    if not question and args.input:
        try:
            question = open(args.input, encoding="utf-8").read().strip()
        except (OSError, UnicodeDecodeError) as e:
            die(f"cannot read {args.input}: {e}")
    if not question or not question.strip():
        die("no question given: pass --question \"...\" or a text file")
    if args.topic and args.topic not in ROUTING_TABLE:
        die(f"unknown topic '{args.topic}'; valid: {', '.join(sorted(ROUTING_TABLE))}")
    if args.complexity is not None and not 1 <= args.complexity <= 10:
        die("--complexity must be 1-10")

    result = route_question(question.strip(), args.topic, args.complexity)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result))
    sys.exit(0 if result["verdict"] == "ROUTED" else 1)


if __name__ == "__main__":
    main()
