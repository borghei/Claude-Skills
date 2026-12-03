#!/usr/bin/env python3
"""
NIS2 Compliance Checker

Assesses organizational compliance against all 10 minimum security measures
defined in Article 21 of the NIS2 Directive (EU 2022/2555). Validates incident
reporting readiness, supply chain security, and management accountability.
Generates per-measure scoring and gap analysis reports.

Usage:
    python nis2_compliance_checker.py --template > assessment.json
    python nis2_compliance_checker.py --config assessment.json
    python nis2_compliance_checker.py --config assessment.json --measures 1 2 4 --json
    python nis2_compliance_checker.py --config assessment.json --output gap_report.json --json
"""

import argparse
import json
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

# --- Assessment Structure ---

MEASURES = {
    1: {
        "title": "Risk analysis and information system security policies",
        "article": "Article 21(2)(a)",
        "controls": [
            {
                "id": "M1.1",
                "question": "Is there a formal risk assessment methodology documented and approved?",
                "weight": 20,
                "iso27001_map": "A.5.1, 6.1.2",
                "guidance": "Establish a documented risk assessment methodology covering identification, analysis, evaluation, and treatment of cybersecurity risks.",
            },
            {
                "id": "M1.2",
                "question": "Is a comprehensive asset inventory maintained covering all information systems?",
                "weight": 15,
                "iso27001_map": "A.5.9, A.5.10",
                "guidance": "Maintain an up-to-date inventory of all hardware, software, data, and network assets with ownership assignments.",
            },
            {
                "id": "M1.3",
                "question": "Are information security policies documented and approved by management?",
                "weight": 20,
                "iso27001_map": "A.5.1, A.5.2",
                "guidance": "Develop a policy framework including an overarching information security policy and supporting topic-specific policies.",
            },
            {
                "id": "M1.4",
                "question": "Are risk assessments performed at least annually or upon significant changes?",
                "weight": 15,
                "iso27001_map": "8.2",
                "guidance": "Conduct risk assessments at planned intervals and when significant changes occur to systems, services, or threat landscape.",
            },
            {
                "id": "M1.5",
                "question": "Are risk treatment plans documented with clear ownership and timelines?",
                "weight": 15,
                "iso27001_map": "6.1.3, 8.3",
                "guidance": "For each identified risk above tolerance, document a treatment plan specifying controls, responsible owner, and implementation deadline.",
            },
            {
                "id": "M1.6",
                "question": "Are policies reviewed and updated at least annually?",
                "weight": 15,
                "iso27001_map": "A.5.1",
                "guidance": "Implement a policy review cycle to ensure policies remain current with evolving threats and business changes.",
            },
        ],
    },
    2: {
        "title": "Incident handling",
        "article": "Article 21(2)(b)",
        "controls": [
            {
                "id": "M2.1",
                "question": "Are incident detection capabilities deployed (SIEM, IDS/IPS, EDR)?",
                "weight": 20,
                "iso27001_map": "A.8.16",
                "guidance": "Deploy monitoring tools capable of detecting security events across network, endpoint, and application layers.",
            },
            {
                "id": "M2.2",
                "question": "Is there a documented incident classification and triage procedure?",
                "weight": 15,
                "iso27001_map": "A.5.25",
                "guidance": "Define incident severity levels, classification criteria, and triage procedures to prioritize response.",
            },
            {
                "id": "M2.3",
                "question": "Are incident response plans and playbooks documented for key scenarios?",
                "weight": 20,
                "iso27001_map": "A.5.26",
                "guidance": "Develop response playbooks for common incident types (ransomware, data breach, DDoS, insider threat, supply chain compromise).",
            },
            {
                "id": "M2.4",
                "question": "Is there a 24/7 incident response capability or on-call rotation?",
                "weight": 15,
                "iso27001_map": "A.5.24",
                "guidance": "Ensure incidents can be detected and responded to at any time, including weekends and holidays.",
            },
            {
                "id": "M2.5",
                "question": "Are post-incident reviews conducted and lessons learned documented?",
                "weight": 15,
                "iso27001_map": "A.5.27",
                "guidance": "Conduct structured post-incident reviews to identify root causes and improve security measures.",
            },
            {
                "id": "M2.6",
                "question": "Are incident response exercises conducted at least annually?",
                "weight": 15,
                "iso27001_map": "A.5.24",
                "guidance": "Run tabletop exercises or simulated incident drills to validate response plans and team readiness.",
            },
        ],
    },
    3: {
        "title": "Business continuity and crisis management",
        "article": "Article 21(2)(c)",
        "controls": [
            {
                "id": "M3.1",
                "question": "Has a business impact analysis (BIA) been conducted?",
                "weight": 20,
                "iso27001_map": "A.5.30",
                "guidance": "Conduct BIA to identify critical business functions, acceptable downtimes (RTO), and data loss tolerances (RPO).",
            },
            {
                "id": "M3.2",
                "question": "Are business continuity plans (BCP) documented and approved?",
                "weight": 20,
                "iso27001_map": "A.5.30",
                "guidance": "Develop BCPs for all critical functions identified in the BIA with clear roles, procedures, and contact information.",
            },
            {
                "id": "M3.3",
                "question": "Are disaster recovery plans (DRP) in place for critical systems?",
                "weight": 20,
                "iso27001_map": "A.5.30",
                "guidance": "Create technical recovery procedures for each critical system including failover, restoration, and validation steps.",
            },
            {
                "id": "M3.4",
                "question": "Are backups performed regularly with tested restoration procedures?",
                "weight": 20,
                "iso27001_map": "A.8.13",
                "guidance": "Implement automated backups aligned with RPO requirements. Test restoration procedures at least quarterly.",
            },
            {
                "id": "M3.5",
                "question": "Are BCP/DRP plans tested at least annually?",
                "weight": 20,
                "iso27001_map": "A.5.30",
                "guidance": "Conduct annual BCP/DRP tests ranging from tabletop exercises to full failover tests for critical systems.",
            },
        ],
    },
    4: {
        "title": "Supply chain security",
        "article": "Article 21(2)(d)",
        "controls": [
            {
                "id": "M4.1",
                "question": "Is there a documented supplier risk assessment process?",
                "weight": 20,
                "iso27001_map": "A.5.19, A.5.21",
                "guidance": "Establish a process to assess cybersecurity risks of suppliers before onboarding and periodically thereafter.",
            },
            {
                "id": "M4.2",
                "question": "Do contracts with suppliers include cybersecurity requirements?",
                "weight": 20,
                "iso27001_map": "A.5.20",
                "guidance": "Include security clauses covering data protection, incident notification, right to audit, and sub-contractor requirements.",
            },
            {
                "id": "M4.3",
                "question": "Is supplier security posture monitored on an ongoing basis?",
                "weight": 15,
                "iso27001_map": "A.5.22",
                "guidance": "Monitor suppliers through periodic assessments, certification verification, and security rating services.",
            },
            {
                "id": "M4.4",
                "question": "Are suppliers required to notify of security incidents?",
                "weight": 15,
                "iso27001_map": "A.5.20",
                "guidance": "Require suppliers to report security incidents that could affect your organization within defined timelines.",
            },
            {
                "id": "M4.5",
                "question": "Are aggregate supply chain risks assessed (concentration, geographic, geopolitical)?",
                "weight": 15,
                "iso27001_map": "A.5.21",
                "guidance": "Assess risks from supply chain concentration, single points of failure, and geopolitical factors.",
            },
            {
                "id": "M4.6",
                "question": "Are supplier tiers defined with proportionate security requirements?",
                "weight": 15,
                "iso27001_map": "A.5.19",
                "guidance": "Categorize suppliers by criticality (Tier 1/2/3) with proportionate security assessment and monitoring requirements.",
            },
        ],
    },
    5: {
        "title": "Security in network and information systems acquisition, development, and maintenance",
        "article": "Article 21(2)(e)",
        "controls": [
            {
                "id": "M5.1",
                "question": "Is a secure development lifecycle (SDLC) implemented?",
                "weight": 20,
                "iso27001_map": "A.8.25, A.8.26",
                "guidance": "Integrate security requirements, threat modeling, secure coding, and security testing into the development lifecycle.",
            },
            {
                "id": "M5.2",
                "question": "Is there a vulnerability management program with defined SLAs?",
                "weight": 20,
                "iso27001_map": "A.8.8",
                "guidance": "Implement vulnerability scanning, prioritization, and remediation with defined timelines based on severity.",
            },
            {
                "id": "M5.3",
                "question": "Is patch management performed with defined timelines?",
                "weight": 20,
                "iso27001_map": "A.8.8",
                "guidance": "Establish patch management procedures with timelines: critical patches within 24-72 hours, high within 1-2 weeks.",
            },
            {
                "id": "M5.4",
                "question": "Are security reviews conducted for system changes?",
                "weight": 20,
                "iso27001_map": "A.8.32",
                "guidance": "Require security review and approval for all changes to production systems, including infrastructure and application changes.",
            },
            {
                "id": "M5.5",
                "question": "Is secure configuration management applied to all systems?",
                "weight": 20,
                "iso27001_map": "A.8.9",
                "guidance": "Define and enforce security baselines for operating systems, applications, network devices, and cloud services.",
            },
        ],
    },
    6: {
        "title": "Policies and procedures for assessing effectiveness of cybersecurity risk management",
        "article": "Article 21(2)(f)",
        "controls": [
            {
                "id": "M6.1",
                "question": "Are cybersecurity metrics and KPIs defined and tracked?",
                "weight": 20,
                "iso27001_map": "9.1",
                "guidance": "Define measurable KPIs (mean time to detect, mean time to respond, patch compliance, vulnerability counts, etc.).",
            },
            {
                "id": "M6.2",
                "question": "Are regular internal security assessments or audits conducted?",
                "weight": 20,
                "iso27001_map": "9.2",
                "guidance": "Conduct internal security audits at least annually covering all 10 NIS2 minimum measures.",
            },
            {
                "id": "M6.3",
                "question": "Is penetration testing performed at least annually?",
                "weight": 20,
                "iso27001_map": "A.8.8",
                "guidance": "Commission external penetration testing annually covering network, web application, and social engineering vectors.",
            },
            {
                "id": "M6.4",
                "question": "Is continuous vulnerability scanning operational?",
                "weight": 20,
                "iso27001_map": "A.8.8",
                "guidance": "Run automated vulnerability scans at least weekly for external assets and monthly for internal infrastructure.",
            },
            {
                "id": "M6.5",
                "question": "Is there a documented continuous improvement process?",
                "weight": 20,
                "iso27001_map": "10.1, 10.2",
                "guidance": "Implement a process to identify improvement opportunities from audits, incidents, metrics, and external threat intelligence.",
            },
        ],
    },
    7: {
        "title": "Basic cyber hygiene practices and cybersecurity training",
        "article": "Article 21(2)(g)",
        "controls": [
            {
                "id": "M7.1",
                "question": "Do all employees receive cybersecurity awareness training at onboarding and annually?",
                "weight": 25,
                "iso27001_map": "A.6.3",
                "guidance": "Implement mandatory cybersecurity awareness training for all staff upon hiring and at least annually thereafter.",
            },
            {
                "id": "M7.2",
                "question": "Do management body members receive dedicated cybersecurity training?",
                "weight": 25,
                "iso27001_map": "A.6.3, Article 20(2)",
                "guidance": "Mandatory under NIS2 Article 20(2). Management body members must have sufficient knowledge to assess cybersecurity risks.",
            },
            {
                "id": "M7.3",
                "question": "Are phishing simulation exercises conducted regularly?",
                "weight": 15,
                "iso27001_map": "A.6.3",
                "guidance": "Run phishing simulations at least quarterly to measure and improve employee resistance to social engineering.",
            },
            {
                "id": "M7.4",
                "question": "Is role-based security training provided for technical staff?",
                "weight": 20,
                "iso27001_map": "A.6.3",
                "guidance": "Provide specialized training for IT, security, and development staff on secure coding, incident response, and tool usage.",
            },
            {
                "id": "M7.5",
                "question": "Are training records maintained and effectiveness measured?",
                "weight": 15,
                "iso27001_map": "A.6.3",
                "guidance": "Track completion rates, quiz scores, phishing simulation results, and link to security incident trends.",
            },
        ],
    },
    8: {
        "title": "Policies and procedures regarding use of cryptography and encryption",
        "article": "Article 21(2)(h)",
        "controls": [
            {
                "id": "M8.1",
                "question": "Is there a documented cryptography and encryption policy?",
                "weight": 20,
                "iso27001_map": "A.8.24",
                "guidance": "Define approved cryptographic algorithms, key lengths, and use cases for data at rest, in transit, and in use.",
            },
            {
                "id": "M8.2",
                "question": "Is data encrypted at rest using strong algorithms (AES-256 or equivalent)?",
                "weight": 20,
                "iso27001_map": "A.8.24",
                "guidance": "Encrypt sensitive data at rest in databases, file systems, and backups using AES-256 or equivalent.",
            },
            {
                "id": "M8.3",
                "question": "Is data encrypted in transit using TLS 1.2+ for all communications?",
                "weight": 20,
                "iso27001_map": "A.8.24",
                "guidance": "Enforce TLS 1.2 minimum (TLS 1.3 preferred) for all external and internal network communications.",
            },
            {
                "id": "M8.4",
                "question": "Are key management procedures documented and followed?",
                "weight": 20,
                "iso27001_map": "A.8.24",
                "guidance": "Implement key lifecycle management covering generation, distribution, storage, rotation, and destruction.",
            },
            {
                "id": "M8.5",
                "question": "Are cryptographic implementations reviewed for weaknesses periodically?",
                "weight": 20,
                "iso27001_map": "A.8.24",
                "guidance": "Review cryptographic algorithms and implementations against current best practices and deprecation schedules.",
            },
        ],
    },
    9: {
        "title": "Human resources security, access control policies, and asset management",
        "article": "Article 21(2)(i)",
        "controls": [
            {
                "id": "M9.1",
                "question": "Are pre-employment background checks conducted for sensitive roles?",
                "weight": 15,
                "iso27001_map": "A.6.1",
                "guidance": "Conduct background verification proportionate to role sensitivity, classification of information accessed, and perceived risks.",
            },
            {
                "id": "M9.2",
                "question": "Is role-based access control (RBAC) implemented?",
                "weight": 20,
                "iso27001_map": "A.5.15, A.8.2",
                "guidance": "Implement RBAC with least privilege principle. Define roles, map to access permissions, and enforce consistently.",
            },
            {
                "id": "M9.3",
                "question": "Is privileged access management (PAM) deployed for administrative accounts?",
                "weight": 20,
                "iso27001_map": "A.8.2, A.8.18",
                "guidance": "Implement PAM solutions for just-in-time access, session recording, and credential vaulting for privileged accounts.",
            },
            {
                "id": "M9.4",
                "question": "Are access rights reviewed at least quarterly for critical systems?",
                "weight": 15,
                "iso27001_map": "A.5.18",
                "guidance": "Conduct regular access reviews to verify that permissions remain appropriate and remove stale accounts.",
            },
            {
                "id": "M9.5",
                "question": "Are departure procedures ensuring timely access revocation in place?",
                "weight": 15,
                "iso27001_map": "A.6.5",
                "guidance": "Implement automated access revocation triggered by HR departure workflow, effective within 24 hours of termination.",
            },
            {
                "id": "M9.6",
                "question": "Is there a comprehensive asset inventory with ownership?",
                "weight": 15,
                "iso27001_map": "A.5.9, A.5.10, A.5.11",
                "guidance": "Maintain a complete inventory of information assets (hardware, software, data, services) with designated owners.",
            },
        ],
    },
    10: {
        "title": "Multi-factor authentication, secured communications, and secured emergency communications",
        "article": "Article 21(2)(j)",
        "controls": [
            {
                "id": "M10.1",
                "question": "Is MFA enforced for all remote access?",
                "weight": 20,
                "iso27001_map": "A.8.5",
                "guidance": "Require MFA for VPN, remote desktop, cloud services, and any external access to organizational resources.",
            },
            {
                "id": "M10.2",
                "question": "Is MFA enforced for all privileged and administrative accounts?",
                "weight": 20,
                "iso27001_map": "A.8.5",
                "guidance": "Require MFA for all accounts with elevated privileges, including system administrators and security personnel.",
            },
            {
                "id": "M10.3",
                "question": "Is MFA enforced for access to critical systems and sensitive data?",
                "weight": 15,
                "iso27001_map": "A.8.5",
                "guidance": "Require MFA for access to systems classified as critical or containing sensitive/personal data.",
            },
            {
                "id": "M10.4",
                "question": "Are communications encrypted end-to-end for sensitive exchanges?",
                "weight": 15,
                "iso27001_map": "A.8.24, A.5.14",
                "guidance": "Deploy end-to-end encrypted communication tools for confidential business communications.",
            },
            {
                "id": "M10.5",
                "question": "Are out-of-band emergency communication channels established and tested?",
                "weight": 15,
                "iso27001_map": "A.5.24, A.5.30",
                "guidance": "Establish alternative communication channels (satellite phones, out-of-band messaging) for crisis situations.",
            },
            {
                "id": "M10.6",
                "question": "Are hardware security keys (FIDO2/WebAuthn) supported for high-risk accounts?",
                "weight": 15,
                "iso27001_map": "A.8.5",
                "guidance": "Support phishing-resistant authentication methods such as FIDO2 hardware keys for high-value targets.",
            },
        ],
    },
}

INCIDENT_REPORTING_CHECKS = [
    {
        "id": "IR.1",
        "question": "Can the organization issue an early warning within 24 hours of detecting a significant incident?",
        "weight": 25,
        "reference": "Article 23(4)(a)",
    },
    {
        "id": "IR.2",
        "question": "Can the organization submit an incident notification within 72 hours?",
        "weight": 25,
        "reference": "Article 23(4)(b)",
    },
    {
        "id": "IR.3",
        "question": "Can the organization produce a final report within 1 month of incident notification?",
        "weight": 20,
        "reference": "Article 23(4)(d)",
    },
    {
        "id": "IR.4",
        "question": "Is the national CSIRT contact information documented and accessible to incident responders?",
        "weight": 15,
        "reference": "Article 23",
    },
    {
        "id": "IR.5",
        "question": "Are templates prepared for early warning, notification, and final report submissions?",
        "weight": 15,
        "reference": "Article 23",
    },
]

MANAGEMENT_ACCOUNTABILITY_CHECKS = [
    {
        "id": "MA.1",
        "question": "Has the management body formally approved the cybersecurity risk management measures?",
        "weight": 30,
        "reference": "Article 20(1)",
    },
    {
        "id": "MA.2",
        "question": "Does the management body oversee implementation of cybersecurity measures?",
        "weight": 25,
        "reference": "Article 20(1)",
    },
    {
        "id": "MA.3",
        "question": "Have management body members completed cybersecurity training?",
        "weight": 25,
        "reference": "Article 20(2)",
    },
    {
        "id": "MA.4",
        "question": "Is cybersecurity a regular agenda item in management body meetings?",
        "weight": 20,
        "reference": "Article 20",
    },
]


def generate_template() -> Dict[str, Any]:
    """Generate an assessment input template."""
    template = {
        "_instructions": "Fill in each response with: 'yes', 'partial', 'no', or 'not_applicable'. "
                         "Add optional 'notes' field for context.",
        "organization": {
            "name": "Your Organization Name",
            "entity_type": "essential or important",
            "sector": "e.g., energy",
            "assessment_date": datetime.now().strftime("%Y-%m-%d"),
        },
        "measures": {},
        "incident_reporting": {},
        "management_accountability": {},
    }

    for measure_num, measure_data in MEASURES.items():
        template["measures"][f"measure_{measure_num}"] = {
            "title": measure_data["title"],
            "controls": {},
        }
        for control in measure_data["controls"]:
            template["measures"][f"measure_{measure_num}"]["controls"][control["id"]] = {
                "question": control["question"],
                "response": "yes | partial | no | not_applicable",
                "notes": "",
            }

    for check in INCIDENT_REPORTING_CHECKS:
        template["incident_reporting"][check["id"]] = {
            "question": check["question"],
            "response": "yes | partial | no",
            "notes": "",
        }

    for check in MANAGEMENT_ACCOUNTABILITY_CHECKS:
        template["management_accountability"][check["id"]] = {
            "question": check["question"],
            "response": "yes | partial | no",
            "notes": "",
        }

    return template


VALID_RESPONSES = ("yes", "partial", "no", "not_applicable")
MIN_COVERAGE = 0.9  # heuristic: an overall score is only shown if >=90% of controls are answered


def score_response(response: Any) -> Optional[float]:
    """Numeric score for a valid response; None for not_applicable.

    Raises ValueError for anything that is not yes/partial/no/not_applicable
    (placeholders, typos, missing values) so it is never scored as a silent 0.
    """
    key = str(response).lower().strip() if response is not None else ""
    if key not in VALID_RESPONSES:
        raise ValueError(key)
    return {"yes": 1.0, "partial": 0.5, "no": 0.0, "not_applicable": None}[key]


def _read_answer(block: Any, cid: str):
    """Return (state, response, notes). state: answered | not_applicable | unanswered."""
    if not isinstance(block, dict) or cid not in block or not isinstance(block[cid], dict):
        return "unanswered", None, ""
    raw = block[cid].get("response")
    notes = str(block[cid].get("notes", ""))
    try:
        sc = score_response(raw)
    except ValueError:
        return "unanswered", raw, notes
    return ("not_applicable" if sc is None else "answered"), str(raw).lower().strip(), notes


def _assess_checks(checks: List[Dict[str, Any]], block: Any, category: str) -> Dict[str, Any]:
    """Shared scorer for incident-reporting and management-accountability checks."""
    result = {"category": category, "checks": [], "score": None, "gaps": [],
              "answered": 0, "total": len(checks), "unanswered": []}
    got = 0.0
    wsum = 0
    for check in checks:
        state, resp, notes = _read_answer(block, check["id"])
        entry = {"id": check["id"], "question": check["question"], "response": resp,
                 "notes": notes, "reference": check["reference"]}
        if state == "unanswered":
            entry["status"] = "unanswered"
            result["unanswered"].append(check["id"])
            result["gaps"].append({
                "check_id": check["id"], "question": check["question"],
                "current_status": "unanswered", "input_value": resp,
                "reference": check["reference"], "priority": "high",
                "fix": f"Answer {check['id']} with yes, partial or no in the assessment file.",
            })
        elif state == "not_applicable":
            entry["status"] = "not_applicable"
        else:
            sc = score_response(resp)
            got += sc * check["weight"]
            wsum += check["weight"]
            result["answered"] += 1
            entry["status"] = "compliant" if sc == 1.0 else ("partial" if sc == 0.5 else "non_compliant")
            if sc < 1.0:
                result["gaps"].append({
                    "check_id": check["id"], "question": check["question"],
                    "current_status": entry["status"], "input_value": resp, "notes": notes,
                    "reference": check["reference"],
                    "priority": "critical" if sc == 0.0 else "high",
                    "fix": f"Close {check['id']} ({check['reference']}): make the answer 'yes' by "
                           f"implementing the capability behind: {check['question']}",
                })
        result["checks"].append(entry)
    if wsum > 0:
        result["score"] = round(got / wsum * 100, 1)
        result["compliance_level"] = _compliance_level(result["score"])
    else:
        result["compliance_level"] = "not_assessed"
    return result


def assess_measure(measure_num: int, responses: Dict[str, Any]) -> Dict[str, Any]:
    """Assess a single measure based on responses. Unanswered controls are excluded, not scored 0."""
    measure_data = MEASURES[measure_num]
    block = responses.get("measures", {})
    block = block.get(f"measure_{measure_num}", {}) if isinstance(block, dict) else {}
    block = block.get("controls", {}) if isinstance(block, dict) else {}

    result = {
        "measure": measure_num, "title": measure_data["title"], "article": measure_data["article"],
        "controls": [], "score": None, "gaps": [], "recommendations": [],
        "answered": 0, "total": len(measure_data["controls"]), "unanswered": [],
    }
    got = 0.0
    wsum = 0
    for control in measure_data["controls"]:
        state, resp, notes = _read_answer(block, control["id"])
        entry = {"id": control["id"], "question": control["question"], "response": resp,
                 "notes": notes, "weight": control["weight"], "iso27001_map": control["iso27001_map"]}
        if state == "unanswered":
            entry["status"] = "unanswered"
            result["unanswered"].append(control["id"])
            gap = {"control_id": control["id"], "question": control["question"],
                   "current_status": "unanswered", "input_value": resp,
                   "guidance": control["guidance"], "iso27001_map": control["iso27001_map"],
                   "priority": "high",
                   "fix": f"Answer {control['id']} with yes, partial or no; then: {control['guidance']}"}
            result["gaps"].append(gap)
            result["recommendations"].append({"control_id": control["id"], "action": gap["fix"], "priority": "high"})
        elif state == "not_applicable":
            entry["status"] = "not_applicable"
        else:
            sc = score_response(resp)
            got += sc * control["weight"]
            wsum += control["weight"]
            result["answered"] += 1
            entry["status"] = "compliant" if sc == 1.0 else ("partial" if sc == 0.5 else "non_compliant")
            if sc < 1.0:
                pr = "high" if sc == 0.0 else "medium"
                result["gaps"].append({"control_id": control["id"], "question": control["question"],
                                       "current_status": entry["status"], "input_value": resp, "notes": notes,
                                       "guidance": control["guidance"], "iso27001_map": control["iso27001_map"],
                                       "priority": pr, "fix": control["guidance"]})
                result["recommendations"].append({"control_id": control["id"], "action": control["guidance"], "priority": pr})
        result["controls"].append(entry)

    if wsum > 0:
        result["score"] = round(got / wsum * 100, 1)
        result["compliance_level"] = _compliance_level(result["score"])
    else:
        result["compliance_level"] = "not_assessed"
    return result


def assess_incident_reporting(responses: Dict[str, Any]) -> Dict[str, Any]:
    """Assess incident reporting readiness."""
    return _assess_checks(INCIDENT_REPORTING_CHECKS, responses.get("incident_reporting", {}),
                          "Incident Reporting Readiness")


def assess_management_accountability(responses: Dict[str, Any]) -> Dict[str, Any]:
    """Assess management accountability compliance."""
    return _assess_checks(MANAGEMENT_ACCOUNTABILITY_CHECKS, responses.get("management_accountability", {}),
                          "Management Accountability")


def _compliance_level(score: float) -> str:
    """Band a score (internal heuristic bands, not a regulatory grade)."""
    if score >= 90:
        return "strong"
    elif score >= 70:
        return "adequate"
    elif score >= 50:
        return "partial"
    elif score >= 25:
        return "weak"
    else:
        return "non_compliant"


def run_full_assessment(
    responses: Dict[str, Any], measure_filter: Optional[List[int]] = None
) -> Dict[str, Any]:
    """Run a complete NIS2 compliance assessment."""
    measures_to_check = measure_filter if measure_filter else list(MEASURES.keys())
    result = {
        "timestamp": datetime.now().isoformat(),
        "organization": responses.get("organization", {}),
        "measures": [assess_measure(m, responses) for m in measures_to_check],
        "incident_reporting": assess_incident_reporting(responses),
        "management_accountability": assess_management_accountability(responses),
    }
    ir, ma = result["incident_reporting"], result["management_accountability"]
    areas = result["measures"] + [ir, ma]
    scores = [a["score"] for a in areas if a["score"] is not None]

    total = sum(a["total"] for a in areas)
    answered = sum(a["answered"] for a in areas)
    unanswered = sum(len(a["unanswered"]) for a in areas)
    na = total - answered - unanswered
    coverage = round((answered + na) / total, 3) if total else 0.0
    result["coverage"] = {"controls_total": total, "answered": answered, "not_applicable": na,
                          "unanswered": unanswered, "ratio": coverage}

    if scores and coverage >= MIN_COVERAGE:
        result["overall_score"] = round(sum(scores) / len(scores), 1)
        result["overall_compliance_level"] = _compliance_level(result["overall_score"])
    else:
        result["overall_score"] = None
        result["overall_compliance_level"] = "not_scored"
        result["score_withheld_reason"] = (
            f"only {coverage:.0%} of controls answered (need >= {MIN_COVERAGE:.0%}); "
            "answer the listed controls to get an overall score")

    ms = [m["score"] for m in result["measures"] if m["score"] is not None]
    result["summary"] = {
        "total_measures_assessed": len(measures_to_check),
        "measures_compliant": sum(1 for x in ms if x >= 90),
        "measures_partial": sum(1 for x in ms if 50 <= x < 90),
        "measures_non_compliant": sum(1 for x in ms if x < 50),
        "overall_score": result["overall_score"],
        "compliance_level": result["overall_compliance_level"],
        "incident_reporting_score": ir["score"],
        "management_accountability_score": ma["score"],
    }

    result["critical_gaps"] = []
    for m in result["measures"]:
        for gap in m["gaps"]:
            if gap["priority"] == "high":
                result["critical_gaps"].append({"measure": m["measure"], "measure_title": m["title"], **gap})
    for area, name in ((ir, "Incident Reporting"), (ma, "Management Accountability")):
        for gap in area["gaps"]:
            if gap["priority"] in ("critical", "high") and gap["current_status"] in ("non_compliant", "unanswered"):
                result["critical_gaps"].append({"area": name, **gap})

    allg = []
    for m in result["measures"]:
        for rec in m["recommendations"]:
            allg.append({"measure": m["measure"], "measure_title": m["title"], **rec})
    allg.sort(key=lambda x: (0 if x["priority"] == "high" else 1, x.get("measure", 0)))
    result["remediation_priorities"] = allg

    result["gap_count"] = sum(len(a["gaps"]) for a in areas)
    top = []
    for g in result["critical_gaps"][:3]:
        cid = g.get("control_id") or g.get("check_id")
        top.append(f"{cid}: {g.get('fix')}")
    result["next_actions"] = top
    result["verdict"] = ("PASS: every assessed control answered yes or not_applicable" if result["gap_count"] == 0
                         else f"FIX {result['gap_count']} gaps ({unanswered} unanswered)")
    return result


def format_text_report(result: Dict[str, Any]) -> str:
    """Format assessment result as human-readable text."""
    L = ["=" * 70, "NIS2 COMPLIANCE ASSESSMENT REPORT", "=" * 70]
    org = result.get("organization") or {}
    if isinstance(org, dict) and org:
        L.append(f"Organization: {org.get('name', 'N/A')} | entity type: {org.get('entity_type', 'N/A')} | sector: {org.get('sector', 'N/A')}")
    cov = result["coverage"]
    L.append(f"Read: {cov['controls_total']} controls: {cov['answered']} answered, "
             f"{cov['not_applicable']} not_applicable, {cov['unanswered']} unanswered/invalid")
    L.append("")
    sc = result["overall_score"]
    L.append("SUMMARY (score bands are an internal heuristic, not a regulatory grade)")
    L.append("-" * 40)
    L.append(f"  Overall score: {'withheld - ' + result['score_withheld_reason'] if sc is None else str(sc) + '/100 (' + result['overall_compliance_level'] + ')'}")
    L.append("")
    L.append("MEASURE SCORES (answered controls only)")
    L.append("-" * 40)
    def fmt(x):
        return "n/a" if x is None else f"{x:.1f}"
    for m in result["measures"]:
        L.append(f"  M{m['measure']:<2d} {m['title'][:52]:<52s} {fmt(m['score']):>6s}  ({m['answered']}/{m['total']} answered)")
    for k, nm in (("incident_reporting", "Incident reporting readiness"), ("management_accountability", "Management accountability")):
        a = result[k]
        L.append(f"  {nm:<56s} {fmt(a['score']):>6s}  ({a['answered']}/{a['total']} answered)")
    L.append("")
    if result["critical_gaps"]:
        L.append("CRITICAL GAPS")
        L.append("-" * 40)
        for g in result["critical_gaps"]:
            cid = g.get("control_id") or g.get("check_id")
            given = g.get("input_value")
            L.append(f"  [!!!] {cid}: {g.get('question')}")
            L.append(f"        Your answer: {given!r} ({g['current_status']})" + (f"; notes: {g['notes']}" if g.get("notes") else ""))
            L.append(f"        Fix: {g.get('fix')}")
        L.append("")
    if result["remediation_priorities"]:
        L.append("REMEDIATION PRIORITIES (top 10 of %d)" % len(result["remediation_priorities"]))
        L.append("-" * 40)
        for i, r in enumerate(result["remediation_priorities"][:10], 1):
            L.append(f"  {i}. [{r['priority'].upper()}] {r['control_id']} (Measure {r['measure']}): {r['action']}")
        L.append("")
    if result["next_actions"]:
        L.append("NEXT ACTIONS")
        for i, t in enumerate(result["next_actions"], 1):
            L.append(f"  {i}. {t}")
        L.append("")
    L.append(result["verdict"])
    return "\n".join(L)


def _die(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


class _OneLineParser(argparse.ArgumentParser):
    """Argument errors are one line on stderr, exit 2 (no usage block)."""

    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    parser = _OneLineParser(
        description="NIS2 Compliance Checker: assess answers against the Article 21 minimum measures. "
                    "Exit 0 = no gaps, 1 = gaps or unanswered controls, 2 = unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --template > assessment.json
  %(prog)s assessment.json
  %(prog)s --config assessment.json --measures 1 2 4 --format json
  %(prog)s assessment.json --output gap_report.json --format json
        """,
    )
    parser.add_argument("input", nargs="?", help="Path to JSON assessment file (same as --config)")
    parser.add_argument("--config", help="Path to JSON assessment file (use --template to generate)")
    parser.add_argument("--template", action="store_true", help="Print a blank assessment input template")
    parser.add_argument("--measures", nargs="+", type=int, help="Assess specific measures only (e.g., 1 2 4)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--output", help="Write output to file")

    args = parser.parse_args()
    as_json = args.json or args.format == "json"

    if args.template:
        print(json.dumps(generate_template(), indent=2))
        return

    path = args.config or args.input
    if not path:
        _die("an assessment file is required (create one with --template)")

    try:
        with open(path, encoding="utf-8") as f:
            responses = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        _die(f"cannot read assessment {path}: {e}")
    if not isinstance(responses, dict) or not isinstance(responses.get("measures"), dict) or not responses["measures"]:
        _die("assessment must be a JSON object with a non-empty 'measures' object (see --template)")

    if args.measures:
        invalid = [m for m in args.measures if m not in MEASURES]
        if invalid:
            _die(f"invalid measure numbers {invalid}; valid: 1-10")

    result = run_full_assessment(responses, measure_filter=args.measures)
    if result["coverage"]["answered"] == 0:
        _die("no control has a valid response (yes/partial/no/not_applicable); nothing to assess")

    output = json.dumps(result, indent=2) if as_json else format_text_report(result)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output)
        except OSError as e:
            _die(f"cannot write {args.output}: {e}")
        print(f"Report written to {args.output}")
    else:
        print(output)
    sys.exit(1 if result["gap_count"] else 0)


if __name__ == "__main__":
    main()
