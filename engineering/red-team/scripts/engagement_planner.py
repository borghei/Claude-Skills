#!/usr/bin/env python3
"""
Engagement Planner - Plan red team and penetration testing engagements.

Generates comprehensive engagement plans including scope, rules of engagement,
methodology selection, phase timelines, and deliverable checklists.

License: MIT
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional


ENGAGEMENT_TYPES = {
    "red-team": {
        "name": "Red Team Assessment",
        "description": "Full adversary simulation testing detection, response, and resilience capabilities.",
        "stealth": True,
        "default_phases": ["planning", "reconnaissance", "initial-access", "persistence",
                           "lateral-movement", "objective", "reporting"],
    },
    "pentest": {
        "name": "Penetration Test",
        "description": "Authorized vulnerability exploitation to identify security weaknesses.",
        "stealth": False,
        "default_phases": ["planning", "reconnaissance", "vulnerability-analysis",
                           "exploitation", "post-exploitation", "reporting"],
    },
    "purple-team": {
        "name": "Purple Team Exercise",
        "description": "Collaborative attack/defense exercise with real-time knowledge sharing.",
        "stealth": False,
        "default_phases": ["planning", "scenario-development", "execution",
                           "detection-tuning", "reporting"],
    },
    "app-security": {
        "name": "Application Security Assessment",
        "description": "Focused security testing of web/mobile/API applications.",
        "stealth": False,
        "default_phases": ["planning", "reconnaissance", "static-analysis",
                           "dynamic-testing", "business-logic", "reporting"],
    },
}

TARGET_TYPES = {
    "web-application": {
        "methodology": "OWASP Testing Guide v4.2",
        "tools_suggested": ["Burp Suite", "OWASP ZAP", "Nikto", "SQLMap", "ffuf"],
        "test_categories": [
            "Information Gathering", "Configuration Testing", "Identity Management",
            "Authentication", "Authorization", "Session Management",
            "Input Validation", "Error Handling", "Cryptography",
            "Business Logic", "Client-Side", "API Testing",
        ],
    },
    "network": {
        "methodology": "PTES + NIST SP 800-115",
        "tools_suggested": ["Nmap", "Metasploit", "Responder", "CrackMapExec", "BloodHound"],
        "test_categories": [
            "Network Mapping", "Service Enumeration", "Vulnerability Scanning",
            "Exploitation", "Credential Attacks", "Lateral Movement",
            "Active Directory Assessment", "Wireless Testing",
        ],
    },
    "api": {
        "methodology": "OWASP API Security Top 10",
        "tools_suggested": ["Postman", "Burp Suite", "ffuf", "jwt_tool", "GraphQL Voyager"],
        "test_categories": [
            "Broken Object Level Authorization", "Broken Authentication",
            "Excessive Data Exposure", "Lack of Resources & Rate Limiting",
            "Broken Function Level Authorization", "Mass Assignment",
            "Security Misconfiguration", "Injection", "Improper Assets Management",
            "Insufficient Logging & Monitoring",
        ],
    },
    "cloud": {
        "methodology": "CIS Benchmarks + Cloud-specific guides",
        "tools_suggested": ["ScoutSuite", "Prowler", "CloudSploit", "Pacu", "enumerate-iam"],
        "test_categories": [
            "IAM Configuration", "Storage Security", "Network Configuration",
            "Logging & Monitoring", "Encryption", "Serverless Security",
            "Container Security", "Data Exposure",
        ],
    },
    "full-org": {
        "methodology": "MITRE ATT&CK Enterprise",
        "tools_suggested": ["Cobalt Strike", "BloodHound", "Covenant", "Mythic", "Sliver"],
        "test_categories": [
            "OSINT/Reconnaissance", "Social Engineering", "Initial Access",
            "Privilege Escalation", "Lateral Movement", "Data Exfiltration",
            "Detection Evasion", "Persistence",
        ],
    },
}

COMPLIANCE_MAPPINGS = {
    "pci-dss": {
        "name": "PCI-DSS v4.0",
        "requirements": [
            "11.3.1: Internal vulnerability scans quarterly",
            "11.3.2: External vulnerability scans quarterly",
            "11.4.2: Internal penetration testing at least annually and after significant change",
            "11.4.3: External penetration testing at least annually and after significant change",
            "11.4.5: Segmentation controls tested at least annually (every 6 months for service providers, 11.4.6)",
            "6.2.4: Web application security testing",
        ],
        "scope_notes": "All systems in the Cardholder Data Environment (CDE) and connected systems.",
    },
    "soc2": {
        "name": "SOC 2 Type II",
        "requirements": [
            "CC7.1: Detect and respond to security incidents",
            "CC7.2: Monitor system components for anomalies",
            "CC6.1: Logical and physical access controls",
            "CC8.1: Change management controls",
        ],
        "scope_notes": "Systems processing, storing, or transmitting customer data per Trust Services Criteria.",
    },
    "hipaa": {
        "name": "HIPAA Security Rule",
        "requirements": [
            "164.308(a)(8): Periodic technical evaluation",
            "164.312(a): Access controls",
            "164.312(c): Integrity controls",
            "164.312(e): Transmission security",
        ],
        "scope_notes": "All systems handling Protected Health Information (PHI).",
    },
    "iso27001": {
        "name": "ISO 27001:2022",
        "requirements": [
            "A.5.35: Independent review of information security",
            "A.8.8: Management of technical vulnerabilities",
            "A.8.16: Monitoring activities",
        ],
        "scope_notes": "Systems within the Information Security Management System (ISMS) scope.",
    },
}

PHASE_DETAILS = {
    "planning": {"pct": 10, "desc": "Scope definition, ROE agreement, logistics, tool preparation"},
    "reconnaissance": {"pct": 15, "desc": "OSINT gathering, network mapping, service enumeration"},
    "initial-access": {"pct": 15, "desc": "Phishing, exploit public apps, credential attacks"},
    "vulnerability-analysis": {"pct": 15, "desc": "Vulnerability scanning, manual testing, analysis"},
    "exploitation": {"pct": 20, "desc": "Vulnerability exploitation, payload delivery, initial access"},
    "post-exploitation": {"pct": 15, "desc": "Privilege escalation, credential harvesting, pivoting"},
    "persistence": {"pct": 10, "desc": "Establishing persistent access, backdoor deployment"},
    "lateral-movement": {"pct": 15, "desc": "Moving through the network, accessing additional systems"},
    "objective": {"pct": 10, "desc": "Achieving engagement objectives, data access, impact demonstration"},
    "reporting": {"pct": 10, "desc": "Finding documentation, risk scoring, remediation recommendations"},
    "scenario-development": {"pct": 15, "desc": "Attack scenario design, TTP selection, detection mapping"},
    "execution": {"pct": 30, "desc": "Running attack scenarios with blue team observation"},
    "detection-tuning": {"pct": 15, "desc": "Analyzing detection gaps, tuning alerts, improving response"},
    "static-analysis": {"pct": 15, "desc": "Source code review, configuration analysis"},
    "dynamic-testing": {"pct": 25, "desc": "Runtime testing, fuzzing, injection testing"},
    "business-logic": {"pct": 15, "desc": "Business logic flaws, workflow bypasses, authorization issues"},
}


MAX_DAYS = 1000          # hard limit: beyond this the input is unusable (exit 2)
LONG_DAYS = 130          # heuristic: over about 6 months is a programme, not an engagement


class InputError(Exception):
    """Unusable input: reported as one line, exit 2."""


def parse_duration(duration_str: str) -> int:
    """Parse duration string to business days (e.g., '2w', '10d', '3w').

    Raises InputError for anything that is not <number><d|w|m> with number >= 1.
    """
    match = re.fullmatch(r'\s*(\d+)\s*([dwm])\s*', duration_str.lower())
    if not match:
        raise InputError(f"unreadable --duration {duration_str!r}; use <number><d|w|m>, e.g. 10d, 2w, 1m")

    num = int(match.group(1))
    unit = match.group(2)
    if num < 1:
        raise InputError(f"--duration must be at least 1 day, got {duration_str!r}")

    days = num if unit == 'd' else num * 5 if unit == 'w' else num * 22  # 22 business days per month (planning convention)
    if days > MAX_DAYS:
        raise InputError(f"--duration {duration_str!r} = {days} business days is not a plan; the limit is {MAX_DAYS} (about 4 years)")
    return days


def add_business_days(start: datetime, days: int) -> datetime:
    """Return the date `days` business days after start (weekends skipped)."""
    current = start
    remaining = days
    try:
        while remaining > 0:
            current += timedelta(days=1)
            if current.weekday() < 5:
                remaining -= 1
    except OverflowError:
        raise InputError(f"dates run past year 9999 ({days} business days from {start.strftime('%Y-%m-%d')}); use an earlier --start or shorter --duration")
    return current


@dataclass
class EngagementPlan:
    """Complete engagement plan."""
    engagement_type: str
    engagement_name: str
    description: str
    targets: List[str]
    duration_days: int
    start_date: str
    end_date: str
    methodology: List[str]
    phases: List[Dict]
    rules_of_engagement: Dict
    deliverables: List[str]
    tools_suggested: List[str]
    test_categories: List[str]
    compliance: Optional[Dict] = None
    risk_notes: List[str] = field(default_factory=list)
    findings: List[Dict] = field(default_factory=list)
    unknown_targets: List[str] = field(default_factory=list)


def generate_roe(engagement_type: Dict, targets: List[str],
                 authorization_ref: Optional[str] = None,
                 emergency_contact: Optional[str] = None) -> Dict:
    """Generate rules of engagement."""
    is_stealth = engagement_type.get("stealth", False)

    return {
        "authorization": "Written authorization required from asset owner before engagement begins.",
        "authorization_reference": authorization_ref or "NOT PROVIDED",
        "scope": f"Testing limited to: {', '.join(targets)}",
        "out_of_scope": [
            "Production data modification or deletion",
            "Denial of service attacks",
            "Physical security testing (unless explicitly authorized)",
            "Social engineering of non-consenting individuals",
            "Third-party systems or infrastructure",
        ],
        "testing_windows": {
            "primary": "Business hours (9am-6pm) unless stealth testing requires off-hours",
            "maintenance_window": "For high-risk tests: Saturday 2am-6am with on-call support",
            "blackout_periods": "No testing during: month-end processing, major releases, holidays",
        },
        "stealth_rules": {
            "stealth_required": is_stealth,
            "notification": "Blue team NOT notified" if is_stealth else "Blue team notified of testing",
            "detection_response": "If detected, testers will pause and coordinate with engagement lead" if is_stealth else "N/A",
        },
        "communication": {
            "daily_standup": not is_stealth,
            "critical_finding_notification": "Within 1 hour of discovery",
            "emergency_contact": emergency_contact or "NOT PROVIDED",
            "escalation_path": "Tester -> Engagement Lead -> CISO -> CTO",
        },
        "data_handling": {
            "credentials_found": "Log hash only, do not store plaintext",
            "sensitive_data": "Document existence, do not exfiltrate actual data",
            "evidence_retention": "Encrypted storage, destroyed 90 days after final report",
            "pii_handling": "No PII in reports, use anonymized references",
        },
        "prohibited_actions": [
            "Accessing systems outside defined scope",
            "Modifying production data",
            "Installing persistent backdoors without explicit approval",
            "Sharing findings with unauthorized parties",
            "Using zero-day exploits without prior approval",
            "Conducting denial of service attacks",
        ],
    }


def generate_phases(engagement_type: Dict, duration_days: int,
                    start_date: datetime) -> List[Dict]:
    """Generate phase breakdown with timeline."""
    phase_names = engagement_type["default_phases"]
    phases = []

    # Normalize percentages
    total_pct = sum(PHASE_DETAILS.get(p, {"pct": 10})["pct"] for p in phase_names)
    current_date = start_date

    # Round each share, then correct the entries with the largest rounding
    # error so the displayed percentages add up to exactly 100.
    raw_shares = [PHASE_DETAILS.get(p, {"pct": 10})["pct"] * 100 / total_pct for p in phase_names]
    allocations = [round(share) for share in raw_shares]
    drift = sum(allocations) - 100
    step = 1 if drift > 0 else -1
    by_error = sorted(range(len(raw_shares)),
                      key=lambda i: (allocations[i] - raw_shares[i]) * step, reverse=True)
    for i in by_error[:abs(drift)]:
        allocations[i] -= step

    for index, phase_name in enumerate(phase_names):
        details = PHASE_DETAILS.get(phase_name, {"pct": 10, "desc": phase_name})
        pct = details["pct"] / total_pct
        phase_days = max(1, round(duration_days * pct))

        end_date = add_business_days(current_date, phase_days)

        phases.append({
            "name": phase_name.replace("-", " ").title(),
            "duration_days": phase_days,
            "start": current_date.strftime("%Y-%m-%d"),
            "end": end_date.strftime("%Y-%m-%d"),
            "description": details["desc"],
            "allocation_pct": allocations[index],
        })

        current_date = end_date

    return phases


def generate_deliverables(engagement_type_key: str) -> List[str]:
    """Generate deliverables checklist."""
    base = [
        "Executive summary (1-2 pages, non-technical)",
        "Methodology description and scope confirmation",
        "Finding inventory with CVSS severity ratings",
        "Detailed finding descriptions with evidence",
        "Remediation recommendations (prioritized)",
        "Re-test plan and timeline",
    ]

    if engagement_type_key == "red-team":
        base.extend([
            "Attack narrative / kill chain documentation",
            "Detection gap analysis",
            "MITRE ATT&CK technique mapping",
            "Recommendations for detection improvements",
        ])
    elif engagement_type_key == "purple-team":
        base.extend([
            "Detection coverage matrix",
            "Alert tuning recommendations",
            "Updated detection rules/signatures",
            "Response procedure improvements",
        ])
    elif engagement_type_key == "app-security":
        base.extend([
            "OWASP Top 10 mapping",
            "API-specific findings (if applicable)",
            "Secure coding recommendations",
        ])

    base.append("Raw data and tool output appendix (encrypted)")
    return base


def plan_engagement(engagement_type_key: str, target_list: List[str],
                    duration_str: str, compliance_key: Optional[str] = None,
                    start_date: Optional[str] = None,
                    authorization_ref: Optional[str] = None,
                    emergency_contact: Optional[str] = None) -> EngagementPlan:
    """Generate a complete engagement plan."""
    eng_type = ENGAGEMENT_TYPES[engagement_type_key]
    duration_days = parse_duration(duration_str)
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d")
        except ValueError:
            raise InputError(f"unreadable --start {start_date!r}; use YYYY-MM-DD")
    else:
        start = datetime.now() + timedelta(days=7)  # 1 week lead time
    try:
        while start.weekday() >= 5:  # roll a Saturday or Sunday start to Monday
            start += timedelta(days=1)
    except OverflowError:
        raise InputError(f"--start {start_date!r} is past year 9999")
    authorization_ref = (authorization_ref or "").strip() or None
    emergency_contact = (emergency_contact or "").strip() or None

    # Collect methodologies and tools from targets
    methodologies = set()
    tools = set()
    categories = []
    for target in target_list:
        t = target.lower().replace(" ", "-")
        if t in TARGET_TYPES:
            info = TARGET_TYPES[t]
            methodologies.add(info["methodology"])
            tools.update(info["tools_suggested"])
            categories.extend(info["test_categories"])

    unknown = [t for t in target_list if t.lower().replace(" ", "-") not in TARGET_TYPES]
    if not methodologies:
        raise InputError("no recognised target in --target; choose from: " + ", ".join(TARGET_TYPES))

    phases = generate_phases(eng_type, duration_days, start)
    roe = generate_roe(eng_type, target_list, authorization_ref, emergency_contact)
    deliverables = generate_deliverables(engagement_type_key)

    end_date = add_business_days(start, duration_days)

    plan = EngagementPlan(
        engagement_type=eng_type["name"],
        engagement_name=f"{eng_type['name']} - {', '.join(target_list)}",
        description=eng_type["description"],
        targets=target_list,
        duration_days=duration_days,
        start_date=start.strftime("%Y-%m-%d"),
        end_date=end_date.strftime("%Y-%m-%d"),
        methodology=sorted(methodologies),
        phases=phases,
        rules_of_engagement=roe,
        deliverables=deliverables,
        tools_suggested=sorted(tools),
        test_categories=categories,
        unknown_targets=unknown,
    )

    if compliance_key and compliance_key in COMPLIANCE_MAPPINGS:
        plan.compliance = COMPLIANCE_MAPPINGS[compliance_key]

    # Findings: each quotes the input, names the rule and gives a fix. Thresholds are
    # internal planning heuristics, not published standards.
    def add(rule, quote, fix):
        plan.findings.append({"rule": rule, "input": quote, "fix": fix})

    if not authorization_ref:
        add("authorization reference missing (no engagement without written sign-off)",
            "--authorization-ref not given",
            "Re-run with --authorization-ref \"<signed ROE document id or date>\" once the asset owner has signed")
    if not emergency_contact:
        add("emergency contact missing (ROE needs a reachable on-call)",
            "--emergency-contact not given",
            "Re-run with --emergency-contact \"<name, phone>\" of the defender-side on-call")
    if duration_days < 5:
        add("very short engagement (heuristic: under 5 business days)",
            f"--duration {duration_str} = {duration_days} business days",
            "Use at least --duration 1w or cut the target list so each target gets a day or more")
    if engagement_type_key == "red-team" and 5 <= duration_days < 10:
        add("short red team (heuristic: adversary simulation under 10 business days)",
            f"--duration {duration_str} = {duration_days} business days",
            "Use --duration 2w or more, or switch to --type pentest")
    if engagement_type_key == "red-team" and 0 < duration_days < 5:
        add("short red team (heuristic: adversary simulation under 10 business days)",
            f"--duration {duration_str} = {duration_days} business days",
            "Use --duration 2w or more, or switch to --type pentest")
    if duration_days > LONG_DAYS:
        add("very long engagement (heuristic: over 130 business days, about 6 months)",
            f"--duration {duration_str} = {duration_days} business days",
            "Split into phased engagements of 6 months or less, each with its own signed ROE")
    if len(target_list) > 3:
        add("many target types (heuristic: more than 3 in one engagement)",
            f"--target {','.join(target_list)}",
            "Split into two engagements, or extend --duration so each target keeps 3+ business days")
    for u in unknown:
        add("unrecognised target ignored", f"--target ... {u!r}",
            "Use one of: " + ", ".join(TARGET_TYPES))
    plan.risk_notes = [f["rule"] for f in plan.findings]

    return plan


def format_human(plan: EngagementPlan) -> str:
    """Format for human reading."""
    lines = []
    lines.append("=" * 70)
    lines.append(f"ENGAGEMENT PLAN: {plan.engagement_name}")
    lines.append("=" * 70)
    lines.append(f"Type: {plan.engagement_type}")
    lines.append(f"Description: {plan.description}")
    lines.append(f"Targets: {', '.join(plan.targets)}")
    lines.append(f"Duration: {plan.duration_days} business days ({plan.start_date} to {plan.end_date})")
    lines.append(f"Methodology: {', '.join(plan.methodology)}")
    lines.append("")

    if plan.risk_notes:
        lines.append("Risk Notes:")
        for note in plan.risk_notes:
            lines.append(f"  ! {note}")
        lines.append("")

    if plan.compliance:
        lines.append(f"Compliance: {plan.compliance['name']}")
        lines.append(f"  Scope: {plan.compliance['scope_notes']}")
        lines.append("  Requirements:")
        for req in plan.compliance["requirements"]:
            lines.append(f"    - {req}")
        lines.append("")

    lines.append("PHASES:")
    lines.append("-" * 60)
    for p in plan.phases:
        lines.append(f"  {p['name']} ({p['duration_days']}d, {p['allocation_pct']}%)")
        lines.append(f"    {p['start']} to {p['end']}")
        lines.append(f"    {p['description']}")
    lines.append("")

    lines.append("RULES OF ENGAGEMENT:")
    lines.append("-" * 60)
    roe = plan.rules_of_engagement
    lines.append(f"  Authorization: {roe['authorization']}")
    lines.append(f"  Authorization reference: {roe['authorization_reference']}")
    lines.append(f"  Emergency contact: {roe['communication']['emergency_contact']}")
    lines.append(f"  Scope: {roe['scope']}")
    lines.append(f"  Stealth: {'Yes' if roe['stealth_rules']['stealth_required'] else 'No'}")
    lines.append("  Out of Scope:")
    for item in roe["out_of_scope"]:
        lines.append(f"    - {item}")
    lines.append("  Prohibited Actions:")
    for item in roe["prohibited_actions"]:
        lines.append(f"    - {item}")
    lines.append("")

    lines.append("TEST CATEGORIES:")
    for cat in plan.test_categories:
        lines.append(f"  [ ] {cat}")
    lines.append("")

    if plan.tools_suggested:
        lines.append(f"Suggested Tools: {', '.join(plan.tools_suggested)}")
        lines.append("")

    lines.append("DELIVERABLES:")
    for d in plan.deliverables:
        lines.append(f"  [ ] {d}")

    lines.append("")
    if plan.findings:
        lines.append("FINDINGS:")
        for n, f in enumerate(plan.findings, 1):
            lines.append(f"  {n}. {f['rule']}")
            lines.append(f"     Input: {f['input']}")
            lines.append(f"     Fix: {f['fix']}")
        lines.append("")
    lines.append(f"Read: type={plan.engagement_type}, {len(plan.targets)} target(s), {plan.duration_days} business days")
    lines.append(verdict(plan))
    return "\n".join(lines)


def verdict(plan: EngagementPlan) -> str:
    if plan.findings:
        n = len(plan.findings)
        return f"FIX {n} issue{'s' if n != 1 else ''} before this plan goes to sign-off"
    return "PASS: plan complete, authorization and contact recorded"


def format_json(plan: EngagementPlan) -> str:
    """Format as JSON."""
    data = asdict(plan)
    data["verdict"] = verdict(plan)
    return json.dumps(data, indent=2)


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    parser = OneLineParser(
        description="Engagement Planner - Plan red team and penetration testing engagements. "
                    "Exit codes: 0 plan complete, 1 plan has findings to resolve, 2 unusable input."
    )
    parser.add_argument("--type", required=True, choices=list(ENGAGEMENT_TYPES.keys()),
                        help="Engagement type")
    parser.add_argument("--target", required=True,
                        help="Comma-separated targets: web-application,network,api,cloud,full-org")
    parser.add_argument("--duration", default="2w",
                        help="Duration in business days: <n>d, <n>w or <n>m (default 2w)")
    parser.add_argument("--start", help="Start date YYYY-MM-DD (default: 7 days from today, weekends rolled to Monday)")
    parser.add_argument("--compliance", choices=list(COMPLIANCE_MAPPINGS.keys()),
                        help="Compliance framework to map against")
    parser.add_argument("--authorization-ref", help="Reference of the signed authorization / ROE document")
    parser.add_argument("--emergency-contact", help="Defender-side on-call contact for the ROE")
    parser.add_argument("--output", help="Write plan to file")
    parser.add_argument("--format", choices=["text", "human", "json"], default=None,
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")

    args = parser.parse_args()
    fmt = "json" if args.json else (args.format or "text")

    targets = [t.strip() for t in args.target.split(",") if t.strip()]
    try:
        if not targets:
            raise InputError("--target is empty; give at least one of: " + ", ".join(TARGET_TYPES))
        plan = plan_engagement(args.type, targets, args.duration, args.compliance, args.start,
                               args.authorization_ref, args.emergency_contact)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    output = format_json(plan) if fmt == "json" else format_human(plan)

    if args.output:
        try:
            Path(args.output).write_text(output)
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"Plan written to: {args.output}")
        print(verdict(plan))
    else:
        print(output)
    return 1 if plan.findings else 0


if __name__ == "__main__":
    sys.exit(main())
