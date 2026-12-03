#!/usr/bin/env python3
"""
Legal Escalation Detector

Analyzes inquiry text for escalation triggers using keyword and pattern
matching against universal and category-specific trigger definitions.

Usage:
    python escalation_detector.py --text "We received a subpoena from the DOJ"
    python escalation_detector.py --text "vendor threatening litigation" --category vendor --json
    python escalation_detector.py --text "reporter asking about data breach" --category privacy
"""

import argparse
import json
import re
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


# Universal escalation triggers (always checked)
UNIVERSAL_TRIGGERS: List[Dict[str, Any]] = [
    {
        "id": "UT-001",
        "name": "Potential or Active Litigation",
        "patterns": [
            r"\blitigation\b", r"\blawsuit\b", r"\bsue\b", r"\bsuing\b",
            r"\bfiled\s+(a\s+)?complaint\b", r"\bcourt\s+order\b", r"\binjunction\b",
            r"\blegal\s+action\b", r"\bclass\s+action\b", r"\blitigate\b",
        ],
        "severity": "HIGH",
        "routing": "General Counsel",
        "reason": "Legal exposure requires immediate counsel assessment",
    },
    {
        "id": "UT-002",
        "name": "Regulatory Investigation",
        "patterns": [
            r"\bregulatory\s+investigation\b", r"\bregulator\b", r"\benforcement\s+action\b",
            r"\bcompliance\s+investigation\b", r"\baudit\s+by\s+\w+\s+authority\b",
            r"\bregulatory\s+inquiry\b", r"\bsanction\b",
        ],
        "severity": "HIGH",
        "routing": "General Counsel / Regulatory Affairs",
        "reason": "Regulatory response requires strategic legal approach",
    },
    {
        "id": "UT-003",
        "name": "Government or Law Enforcement",
        "patterns": [
            r"\bgovernment\s+inquiry\b", r"\blaw\s+enforcement\b", r"\bfbi\b",
            r"\bdoj\b", r"\bdepartment\s+of\s+justice\b", r"\bsec\b(?!\s*tion)",
            r"\bftc\b", r"\bfda\b", r"\bpolice\b", r"\bprosecutor\b",
            r"\bgrand\s+jury\b", r"\bsubpoena\b", r"\bwarrant\b",
            r"\bcivil\s+investigative\s+demand\b",
        ],
        "severity": "CRITICAL",
        "routing": "General Counsel (Immediate)",
        "reason": "Constitutional and procedural rights at stake",
    },
    {
        "id": "UT-004",
        "name": "Binding Legal Commitment",
        "patterns": [
            r"\bbinding\s+(legal\s+)?commitment\b", r"\bsign\s+(the\s+)?agreement\b",
            r"\bexecute\s+(the\s+)?contract\b", r"\bguarantee\b", r"\bindemnif",
            r"\bwaiver\b", r"\brelease\s+of\s+(all\s+)?claims\b",
        ],
        "severity": "HIGH",
        "routing": "Contracts / General Counsel",
        "reason": "Cannot create legal obligations without counsel review",
    },
    {
        "id": "UT-005",
        "name": "Criminal Liability",
        "patterns": [
            r"\bcriminal\b", r"\bfraud\b", r"\bbribery\b", r"\bcorruption\b",
            r"\bembezzlement\b", r"\bmoney\s+laundering\b", r"\bwhistleblow",
            r"\bcriminal\s+liability\b", r"\bcriminal\s+investigation\b",
        ],
        "severity": "CRITICAL",
        "routing": "General Counsel (Immediate)",
        "reason": "Requires immediate counsel involvement for defense strategy",
    },
    {
        "id": "UT-006",
        "name": "Media Attention",
        "patterns": [
            r"\bmedia\b", r"\bpress\b", r"\breporter\b", r"\bjournalist\b",
            r"\bnewspaper\b", r"\bnews\b.*\barticle\b", r"\bwall\s+street\s+journal\b",
            r"\bnew\s+york\s+times\b", r"\bbloomberg\b", r"\breuters\b",
            r"\bpublic\s+statement\b", r"\bpress\s+release\b",
        ],
        "severity": "HIGH",
        "routing": "General Counsel + Communications",
        "reason": "Reputational risk requires coordinated legal-comms response",
    },
    {
        "id": "UT-007",
        "name": "Unprecedented Situation",
        "patterns": [
            r"\bfirst\s+time\b", r"\bnever\s+(before|seen|encountered)\b",
            r"\bunprecedented\b", r"\bno\s+precedent\b", r"\bnovel\s+(issue|situation|question)\b",
            r"\buncharted\b",
        ],
        "severity": "MEDIUM",
        "routing": "Senior Counsel",
        "reason": "No template exists; bespoke legal analysis needed",
    },
    {
        "id": "UT-008",
        "name": "Multi-Jurisdictional Conflict",
        "patterns": [
            r"\bmulti.?jurisdictional\b", r"\bcross.?border\b", r"\binternational\s+dispute\b",
            r"\bconflict\s+of\s+laws\b", r"\bforeign\s+(government|authority|court)\b",
            r"\bjurisdiction\s+conflict\b", r"\bextraterritorial\b",
        ],
        "severity": "HIGH",
        "routing": "International / General Counsel",
        "reason": "Cross-border legal complexity requires expert analysis",
    },
]

# Category-specific triggers
CATEGORY_TRIGGERS: Dict[str, List[Dict[str, Any]]] = {
    "dsr": [
        {
            "id": "DSR-001", "name": "Minor Data Subject",
            "patterns": [r"\bminor\b", r"\bchild\b", r"\bunder\s+\d+\b", r"\bparent\b.*\bconsent\b"],
            "severity": "HIGH", "routing": "Privacy Counsel",
            "reason": "Children's data requires special protections and counsel review",
        },
        {
            "id": "DSR-002", "name": "Litigation Hold Conflict",
            "patterns": [r"\blitigation\s+hold\b", r"\blegal\s+hold\b", r"\bpreserv"],
            "severity": "HIGH", "routing": "Litigation + Privacy Counsel",
            "reason": "DSR may conflict with preservation obligations",
        },
        {
            "id": "DSR-003", "name": "HR/Employment Matter",
            "patterns": [r"\bemployee\b.*\b(file|record)\b", r"\bhr\b", r"\bhuman\s+resources\b",
                         r"\btermination\b", r"\bdisciplinary\b"],
            "severity": "MEDIUM", "routing": "Employment Counsel + Privacy",
            "reason": "Employment-related DSRs need special handling",
        },
        {
            "id": "DSR-004", "name": "Special Category Data",
            "patterns": [r"\bhealth\b", r"\bmedical\b", r"\bbiometric\b", r"\bgenetic\b",
                         r"\bracial\b", r"\bethnic\b", r"\bsexual\b", r"\breligio",
                         r"\bpolitical\b", r"\btrade\s+union\b"],
            "severity": "HIGH", "routing": "Privacy Counsel",
            "reason": "Special category data requires elevated protections",
        },
    ],
    "discovery": [
        {
            "id": "DIS-001", "name": "Criminal Liability in Discovery",
            "patterns": [r"\bcriminal\b", r"\bfraud\b", r"\bdestruction\s+of\s+evidence\b",
                         r"\bspoliation\b"],
            "severity": "CRITICAL", "routing": "General Counsel (Immediate)",
            "reason": "Criminal exposure requires immediate counsel involvement",
        },
        {
            "id": "DIS-002", "name": "Unclear Hold Scope",
            "patterns": [r"\bunclear\s+scope\b", r"\bwhat\s+(documents|data)\b",
                         r"\bhow\s+far\s+back\b", r"\bscope\s+question\b"],
            "severity": "HIGH", "routing": "Litigation Counsel",
            "reason": "Hold scope ambiguity risks under/over-preservation",
        },
        {
            "id": "DIS-003", "name": "Deletion Conflict",
            "patterns": [r"\balready\s+deleted\b", r"\bpurged\b", r"\bdestroyed\b",
                         r"\bauto.?delete\b", r"\bretention\s+polic"],
            "severity": "CRITICAL", "routing": "Litigation Counsel (Immediate)",
            "reason": "Potential spoliation requires immediate counsel attention",
        },
    ],
    "vendor": [
        {
            "id": "VEN-001", "name": "Vendor Dispute/Threat",
            "patterns": [r"\bthreatening\b", r"\bdispute\b", r"\bbreach\s+of\s+contract\b",
                         r"\bterminate\b.*\bagreement\b", r"\bpenalt"],
            "severity": "HIGH", "routing": "Contracts / General Counsel",
            "reason": "Vendor disputes may escalate to litigation",
        },
    ],
    "nda": [
        {
            "id": "NDA-001", "name": "Competitor NDA",
            "patterns": [r"\bcompetitor\b", r"\bcompeting\b", r"\brival\b"],
            "severity": "HIGH", "routing": "General Counsel + Business",
            "reason": "Competitor NDAs require strategic review of scope and terms",
        },
        {
            "id": "NDA-002", "name": "Government/Military",
            "patterns": [r"\bgovernment\b", r"\bmilitary\b", r"\bdefense\b", r"\bclassified\b",
                         r"\bsecurity\s+clearance\b"],
            "severity": "HIGH", "routing": "Government Contracts Counsel",
            "reason": "Government NDAs have special requirements and restrictions",
        },
    ],
    "subpoena": [
        {
            "id": "SUB-001", "name": "Always Escalate Subpoena",
            "patterns": [r"[\s\S]+"],  # Matches any non-empty text; category rule
            "severity": "CRITICAL", "routing": "General Counsel (Immediate)",
            "reason": "ALL subpoena/legal process matters require counsel review",
        },
    ],
    "privacy": [
        {
            "id": "PRI-001", "name": "Data Breach",
            "patterns": [r"\bbreach\b", r"\bleak\b", r"\bunauthorized\s+access\b",
                         r"\bdata\s+incident\b", r"\bcompromised\b"],
            "severity": "CRITICAL", "routing": "Privacy Counsel + CISO",
            "reason": "Data breaches have mandatory notification timelines",
        },
    ],
    "insurance": [
        {
            "id": "INS-001", "name": "Coverage Dispute",
            "patterns": [r"\bden(y|ied|ial)\b", r"\bcoverage\s+dispute\b",
                         r"\breservation\s+of\s+rights\b", r"\bbad\s+faith\b"],
            "severity": "HIGH", "routing": "Insurance / General Counsel",
            "reason": "Coverage disputes require legal strategy assessment",
        },
    ],
}


def check_triggers(text: str, triggers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Check text against a list of triggers. Returns matched triggers."""
    matched = []
    text_lower = text.lower()

    for trigger in triggers:
        for pattern in trigger["patterns"]:
            m = re.search(pattern, text_lower)
            if m:
                quote = m.group(0) if m.group(0) else text.strip()[:60]
                matched.append({
                    "quote": quote[:80],
                    "id": trigger["id"],
                    "name": trigger["name"],
                    "severity": trigger["severity"],
                    "routing": trigger["routing"],
                    "reason": trigger["reason"],
                    "matched_pattern": pattern,
                })
                break  # One match per trigger is enough

    return matched


def detect_escalation(text: str, category: Optional[str] = None) -> Dict[str, Any]:
    """Run escalation detection on inquiry text."""
    universal_matches = check_triggers(text, UNIVERSAL_TRIGGERS)

    category_matches = []
    if category and category in CATEGORY_TRIGGERS:
        category_matches = check_triggers(text, CATEGORY_TRIGGERS[category])

    all_matches = universal_matches + category_matches
    should_escalate = len(all_matches) > 0

    # Determine highest severity
    severity_order = {"CRITICAL": 3, "HIGH": 2, "MEDIUM": 1, "LOW": 0}
    max_severity = "NONE"
    if all_matches:
        max_severity = max(all_matches, key=lambda m: severity_order.get(m["severity"], 0))["severity"]

    # Collect unique routing recommendations
    routing = list(set(m["routing"] for m in all_matches))

    return {
        "analysis_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "input_text": text[:200] + ("..." if len(text) > 200 else ""),
        "category": category,
        "escalate": should_escalate,
        "max_severity": max_severity,
        "trigger_count": len(all_matches),
        "universal_triggers": len(universal_matches),
        "category_triggers": len(category_matches),
        "recommended_routing": routing,
        "matched_triggers": all_matches,
        "action": _build_action(should_escalate, max_severity, routing),
    }


def _build_action(escalate: bool, severity: str, routing: List[str]) -> str:
    """Build recommended action string."""
    if not escalate:
        return ("No keyword trigger matched. This is not a legal clearance: keyword matching misses "
                "paraphrase. Read the inquiry yourself before using a template.")

    if severity == "CRITICAL":
        return (f"IMMEDIATE ESCALATION REQUIRED. Route to: {', '.join(routing)}. "
                "Do not send any templated response. Contact counsel immediately.")
    elif severity == "HIGH":
        return (f"ESCALATION REQUIRED. Route to: {', '.join(routing)}. "
                "Mark any draft response 'FOR COUNSEL REVIEW ONLY'.")
    else:
        return (f"ESCALATION RECOMMENDED. Route to: {', '.join(routing)}. "
                "Seek counsel guidance before proceeding with response.")


def format_text(result: Dict[str, Any]) -> str:
    """Format escalation result as human-readable text."""
    lines = []
    lines.append(f"Read: {result['words']} words; category: {result['category'] or 'none (universal triggers only)'}")
    lines.append(f"Input: {result['input_text']}")
    lines.append("")
    if result["escalate"]:
        lines.append(f"ESCALATE ({result['max_severity']}): {result['trigger_count']} trigger(s) "
                     f"({result['universal_triggers']} universal, {result['category_triggers']} category)")
        for t in result["matched_triggers"]:
            lines.append(f"  [{t['severity']}] {t['id']} {t['name']}: matched \"{t['quote']}\"")
            lines.append(f"      why: {t['reason']}")
            lines.append(f"      fix: route to {t['routing']}; send no templated reply")
    else:
        lines.append("NO TRIGGER MATCHED")
    lines.append("")
    lines.append(f"ACTION: {result['action']}")
    lines.append("Method: keyword/regex heuristic, internal; it is not legal advice.")
    return "\n".join(lines)


def read_text(args: argparse.Namespace) -> str:
    if args.text is not None:
        return args.text
    src = args.input
    if src in (None, "-"):
        if src is None and sys.stdin.isatty():
            return ""
        return sys.stdin.read()
    try:
        with open(src, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"cannot read {src}: {e}")


COMMON_WORDS = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "we", "you", "i",
                "our", "your", "my", "this", "that", "for", "with", "on", "about", "from",
                "have", "has", "received", "request", "please", "was", "be", "not", "it"}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze inquiry text for legal escalation triggers. "
                    "Exit 0 = no trigger matched, 1 = escalate, 2 = unusable input."
    )
    parser.add_argument("input", nargs="?", default=None,
                        help="File with the inquiry text ('-' for stdin); alternative to --text")
    parser.add_argument("--text", default=None, help="Inquiry text to analyze")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--category", default=None,
                        choices=["dsr", "discovery", "privacy", "vendor",
                                 "nda", "subpoena", "insurance"],
                        help="Optional category for category-specific triggers")

    args = parser.parse_args()
    try:
        text = read_text(args)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if not re.search(r"\w{2,}", text):
        print("ERROR: no inquiry text given (use --text, a file path, or stdin)", file=sys.stderr)
        return 2

    tokens = set(re.findall(r"[a-z']+", text.lower()))
    if len(tokens) < 3 or not tokens & COMMON_WORDS:
        print("ERROR: input does not look like an English inquiry (too short or no "
              "recognisable words); refusing to screen it, which would read as a clearance",
              file=sys.stderr)
        return 2

    result = detect_escalation(text, args.category)
    result["words"] = len(text.split())
    print(json.dumps(result, indent=2) if (args.json or args.format == "json")
          else format_text(result))
    return 1 if result["escalate"] else 0


if __name__ == "__main__":
    sys.exit(main())
