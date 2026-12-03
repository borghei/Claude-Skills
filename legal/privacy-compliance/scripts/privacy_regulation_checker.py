#!/usr/bin/env python3
"""
Privacy Regulation Checker

Determines which privacy regulations apply to an organization based on location,
data subjects, data types, and processing activities. Maps obligations per regulation
and flags gaps where current practices may not meet requirements.

Exit codes: 0 no gaps (or gap analysis not requested), 1 gaps found, 2 unusable input
(unknown location/data type/activity/practice, unreadable profile). Gap risk is an internal
heuristic (how many applicable regulations require the practice); penalties and deadlines are
statutory figures to verify against current law, not legal advice.

Usage:
    python privacy_regulation_checker.py --org-location DE --data-subjects EU,US --data-types personal,sensitive --processing-activities marketing,analytics
    python privacy_regulation_checker.py --org-location US-CA --data-subjects EU,BR --data-types personal --processing-activities ecommerce --json
    python privacy_regulation_checker.py --org-location SG --data-subjects SG,AU --data-types health --processing-activities healthcare --current-practices consent_mechanism,breach_process
"""

import argparse
import json
import sys
from typing import Dict, List, Optional, Set, Tuple


REGULATIONS: Dict[str, Dict] = {
    "gdpr": {
        "name": "GDPR (EU)",
        "full_name": "General Data Protection Regulation (EU) 2016/679",
        "territorial_scope": ["EU"],
        "applies_when": "Processing personal data of EU/EEA residents, or organization established in EU",
        "dpo_required": True,
        "breach_notification_hours": 72,
        "max_penalty_pct": 4.0,
        "max_penalty_amount": "EUR 20M",
        "dsr_deadline_days": 30,
        "dsr_extension_days": 60,
        "legal_bases": ["consent", "contract", "legal_obligation", "vital_interests", "public_task", "legitimate_interests"],
        "key_obligations": [
            "Lawful basis for processing (Art. 6)",
            "Data subject rights (Art. 15-22)",
            "Records of processing activities (Art. 30)",
            "Data Protection Impact Assessment (Art. 35)",
            "Data Protection Officer appointment (Art. 37)",
            "Breach notification within 72 hours (Art. 33)",
            "International transfer safeguards (Chapter V)",
            "Privacy by design and default (Art. 25)",
        ],
        "data_subject_rights": ["access", "rectification", "erasure", "restriction", "portability", "objection", "automated_decision"],
    },
    "ccpa": {
        "name": "CCPA/CPRA (California)",
        "full_name": "California Consumer Privacy Act / California Privacy Rights Act",
        "territorial_scope": ["US"],
        "applies_when": "For-profit business meeting revenue/data thresholds processing CA residents' data",
        "dpo_required": False,
        "breach_notification_hours": None,
        "max_penalty_pct": None,
        "max_penalty_amount": "USD 7,500 per violation",
        "dsr_deadline_days": 45,
        "dsr_extension_days": 45,
        "dsr_ack_business_days": 10,
        "legal_bases": ["notice_and_opt_out"],
        "key_obligations": [
            "Privacy notice at collection (§1798.100)",
            "Right to opt-out of sale/sharing (§1798.120)",
            "Do Not Sell or Share link (§1798.135)",
            "Honor Global Privacy Control signal",
            "Annual metrics disclosure",
            "Service provider contract requirements",
            "Risk assessments for high-risk processing (CPRA)",
            "Limit use of sensitive personal information",
        ],
        "data_subject_rights": ["access", "deletion", "correction", "opt_out_sale", "limit_sensitive", "portability"],
    },
    "lgpd": {
        "name": "LGPD (Brazil)",
        "full_name": "Lei Geral de Proteção de Dados (Law 13,709/2018)",
        "territorial_scope": ["BR"],
        "applies_when": "Processing personal data collected in Brazil or of individuals in Brazil",
        "dpo_required": True,
        "breach_notification_hours": None,
        "max_penalty_pct": 2.0,
        "max_penalty_amount": "BRL 50M per violation",
        "dsr_deadline_days": 15,
        "dsr_extension_days": 0,
        "legal_bases": ["consent", "legal_obligation", "public_policy", "research", "contract", "legitimate_interests",
                        "health_protection", "credit_protection", "life_protection", "regulatory_exercise"],
        "key_obligations": [
            "Lawful basis for processing (Art. 7)",
            "Data subject rights (Art. 18)",
            "DPO appointment (Art. 41) — called Encarregado",
            "International transfer restrictions (Art. 33)",
            "Breach notification to ANPD (Art. 48)",
            "Privacy Impact Assessment (Art. 38)",
            "Records of processing activities (Art. 37)",
        ],
        "data_subject_rights": ["access", "correction", "anonymization", "portability", "deletion", "information_sharing",
                                "consent_info", "objection", "review_automated"],
    },
    "popia": {
        "name": "POPIA (South Africa)",
        "full_name": "Protection of Personal Information Act 4 of 2013",
        "territorial_scope": ["ZA"],
        "applies_when": "Processing personal information of South African data subjects",
        "dpo_required": True,
        "breach_notification_hours": None,
        "max_penalty_pct": None,
        "max_penalty_amount": "ZAR 10M or imprisonment",
        "dsr_deadline_days": 30,
        "dsr_extension_days": 0,
        "legal_bases": ["consent", "contract", "legal_obligation", "legitimate_interests", "public_law", "public_interest"],
        "key_obligations": [
            "Lawful processing conditions (Section 9-12)",
            "Information Officer registration (Section 55)",
            "Security safeguards (Section 19)",
            "Breach notification to Information Regulator (Section 22)",
            "Cross-border transfer restrictions (Section 72)",
            "Data subject rights (Section 23-25)",
        ],
        "data_subject_rights": ["access", "correction", "deletion", "objection"],
    },
    "pipeda": {
        "name": "PIPEDA (Canada)",
        "full_name": "Personal Information Protection and Electronic Documents Act",
        "territorial_scope": ["CA"],
        "applies_when": "Commercial activity involving personal information in Canada",
        "dpo_required": True,
        "breach_notification_hours": None,
        "max_penalty_pct": None,
        "max_penalty_amount": "CAD 100,000 per violation",
        "dsr_deadline_days": 30,
        "dsr_extension_days": 30,
        "legal_bases": ["consent", "legitimate_purpose"],
        "key_obligations": [
            "10 fair information principles (Schedule 1)",
            "Meaningful consent requirements",
            "Breach notification to OPC and individuals",
            "Privacy Officer designation (Principle 1)",
            "Breach record-keeping",
            "Cross-border transfer accountability",
        ],
        "data_subject_rights": ["access", "correction", "withdrawal_consent", "complaint"],
    },
    "pdpa": {
        "name": "PDPA (Singapore)",
        "full_name": "Personal Data Protection Act 2012",
        "territorial_scope": ["SG"],
        "applies_when": "Organization collecting, using, or disclosing personal data in Singapore",
        "dpo_required": True,
        "breach_notification_hours": 72,
        "max_penalty_pct": None,
        "max_penalty_amount": "SGD 1M or 10% annual turnover",
        "dsr_deadline_days": 30,
        "dsr_extension_days": 0,
        "legal_bases": ["consent", "legitimate_interests", "business_improvement", "contractual_necessity"],
        "key_obligations": [
            "Consent obligation",
            "Purpose limitation obligation",
            "Data Protection Officer appointment",
            "Notification obligation (data breaches)",
            "Transfer limitation obligation",
            "Data portability obligation",
            "Do Not Call Registry compliance",
        ],
        "data_subject_rights": ["access", "correction", "portability"],
    },
    "privacy_act_au": {
        "name": "Privacy Act (Australia)",
        "full_name": "Privacy Act 1988 (Cth) with 2024 amendments",
        "territorial_scope": ["AU"],
        "applies_when": "Organization with AUD 3M+ annual turnover handling personal information in Australia",
        "dpo_required": False,
        "breach_notification_hours": None,
        "max_penalty_pct": None,
        "max_penalty_amount": "AUD 50M or 30% turnover or 3x benefit",
        "dsr_deadline_days": 30,
        "dsr_extension_days": 30,
        "legal_bases": ["consent", "reasonable_expectation"],
        "key_obligations": [
            "13 Australian Privacy Principles (APPs)",
            "Notifiable Data Breaches scheme (Part IIIC)",
            "Cross-border disclosure restrictions (APP 8)",
            "Privacy Impact Assessment (for high-risk activities)",
            "Direct marketing opt-out (APP 7)",
        ],
        "data_subject_rights": ["access", "correction", "complaint", "erasure"],
    },
    "pipl": {
        "name": "PIPL (China)",
        "full_name": "Personal Information Protection Law of the PRC",
        "territorial_scope": ["CN"],
        "applies_when": "Processing personal information of individuals in China",
        "dpo_required": True,
        "breach_notification_hours": None,
        "max_penalty_pct": 5.0,
        "max_penalty_amount": "CNY 50M or 5% annual revenue",
        "dsr_deadline_days": 15,
        "dsr_extension_days": 15,
        "legal_bases": ["consent", "contract", "legal_obligation", "public_health", "public_interest", "legitimate_interests"],
        "key_obligations": [
            "Separate consent for sensitive data and cross-border transfers",
            "Data localization (critical information infrastructure)",
            "Security assessment for cross-border transfers",
            "Personal Information Impact Assessment (Art. 55)",
            "DPO appointment for threshold processing",
            "Government access and cooperation requirements",
        ],
        "data_subject_rights": ["access", "correction", "deletion", "portability", "restriction", "automated_decision_explanation"],
    },
    "uk_gdpr": {
        "name": "UK GDPR",
        "full_name": "UK General Data Protection Regulation (retained EU law)",
        "territorial_scope": ["UK"],
        "applies_when": "Processing personal data of UK residents or organization established in UK",
        "dpo_required": True,
        "breach_notification_hours": 72,
        "max_penalty_pct": 4.0,
        "max_penalty_amount": "GBP 17.5M",
        "dsr_deadline_days": 30,
        "dsr_extension_days": 60,
        "legal_bases": ["consent", "contract", "legal_obligation", "vital_interests", "public_task", "legitimate_interests"],
        "key_obligations": [
            "Substantially mirrors GDPR obligations",
            "UK International Data Transfer Agreement (IDTA)",
            "UK Addendum to EU SCCs",
            "ICO registration and fee payment",
            "Breach notification to ICO within 72 hours",
            "UK-specific adequacy decisions for transfers",
        ],
        "data_subject_rights": ["access", "rectification", "erasure", "restriction", "portability", "objection", "automated_decision"],
    },
}

REGION_MAPPING = {
    "EU": ["gdpr"],
    "US": ["ccpa"],
    "US-CA": ["ccpa"],
    "BR": ["lgpd"],
    "ZA": ["popia"],
    "CA": ["pipeda"],
    "SG": ["pdpa"],
    "AU": ["privacy_act_au"],
    "CN": ["pipl"],
    "UK": ["uk_gdpr"],
    "GB": ["uk_gdpr"],
}

EU_COUNTRIES = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
                "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
                "SI", "ES", "SE", "IS", "LI", "NO"}

CURRENT_PRACTICES_EXPECTED = {
    "consent_mechanism": "Consent collection and management",
    "breach_process": "Breach notification process",
    "retention_policy": "Data retention policy",
    "dpo_appointed": "Data Protection Officer appointed",
    "dsr_process": "Data subject request handling process",
    "privacy_notice": "Privacy notice published",
    "ropa": "Records of processing activities",
    "dpia_process": "Data protection impact assessment process",
    "transfer_mechanism": "International transfer safeguards",
    "vendor_management": "Processor/vendor DPA management",
}


KNOWN_DATA_TYPES = {"personal", "sensitive", "financial", "health", "biometric", "children"}
KNOWN_ACTIVITIES = {"marketing", "analytics", "hr", "ecommerce", "profiling", "healthcare", "research"}

# Concrete step per missing practice.
PRACTICE_FIX = {
    "consent_mechanism": "Add an opt-in consent capture with a timestamped log and a one-click withdrawal path",
    "breach_process": "Write a breach runbook: triage owner, 72-hour regulator clock (GDPR/UK GDPR/PDPA) and a notification template",
    "retention_policy": "Publish a retention schedule: one row per data category with period, trigger and deletion method",
    "dpo_appointed": "Appoint a DPO (or the designated accountable person where the law says so) and publish contact details",
    "dsr_process": "Stand up a DSR intake and tracker: python3 scripts/dsr_tracker.py add --type access --regulation <reg> ...",
    "privacy_notice": "Publish a privacy notice covering purposes, legal basis, recipients, retention, rights and contact",
    "ropa": "Start a record of processing: one row per activity with purpose, data categories, recipients, transfers, retention",
    "dpia_process": "Adopt a DPIA template and a screening rule (profiling, sensitive data, large-scale monitoring)",
    "transfer_mechanism": "List every cross-border transfer and attach a mechanism (adequacy, SCCs/IDTA, or the local equivalent)",
    "vendor_management": "Inventory processors and sign a DPA with each (see references/dpa_review_checklist.md)",
}


class InputError(Exception):
    """Unusable input: reported on one line, exit 2."""


def check_known(values: List[str], known: Set[str], label: str) -> None:
    bad = [v for v in values if v.lower() not in known]
    if bad:
        raise InputError(f"unknown {label} {', '.join(repr(b) for b in bad)}; valid: {', '.join(sorted(known))}")


def resolve_regions(locations: List[str]) -> Set[str]:
    """Resolve location codes to applicable regulation keys."""
    regs: Set[str] = set()
    for loc in locations:
        loc_upper = loc.upper().strip()
        if loc_upper in EU_COUNTRIES:
            regs.update(REGION_MAPPING.get("EU", []))
        elif loc_upper in REGION_MAPPING:
            regs.update(REGION_MAPPING[loc_upper])
        elif loc_upper == "EU":
            regs.update(REGION_MAPPING["EU"])
    return regs


def determine_applicable(org_location: str, data_subjects: List[str],
                         data_types: List[str], processing_activities: List[str]) -> List[Dict]:
    """Determine which regulations apply and why."""
    applicable = []
    from_org = resolve_regions([org_location])
    from_subjects = resolve_regions(data_subjects)
    all_regs = from_org | from_subjects

    for reg_key in sorted(all_regs):
        reg = REGULATIONS[reg_key]
        reasons = []
        if reg_key in from_org:
            reasons.append(f"Organization established in scope territory ({org_location})")
        if reg_key in from_subjects:
            matching = [s for s in data_subjects if reg_key in resolve_regions([s])]
            reasons.append(f"Data subjects located in: {', '.join(matching)}")

        risk_factors = []
        if {"sensitive", "health", "biometric"} & set(data_types):
            risk_factors.append("Processes sensitive/special category data — heightened obligations")
        if "children" in data_types:
            risk_factors.append("Processes children's data — additional consent requirements")
        if "profiling" in processing_activities:
            risk_factors.append("Profiling activity — may trigger DPIA and Art. 22 obligations")

        applicable.append({
            "regulation": reg_key,
            "name": reg["name"],
            "full_name": reg["full_name"],
            "reasons": reasons,
            "risk_factors": risk_factors,
            "obligations": reg["key_obligations"],
            "data_subject_rights": reg["data_subject_rights"],
            "dsr_deadline_days": reg["dsr_deadline_days"],
            "dsr_extension_days": reg.get("dsr_extension_days", 0),
            "breach_notification_hours": reg.get("breach_notification_hours"),
            "dpo_required": reg["dpo_required"],
            "max_penalty": reg.get("max_penalty_amount", "N/A"),
            "verify_scope": reg["applies_when"],
        })
    return applicable


def gap_analysis(applicable: List[Dict], current_practices: List[str]) -> List[Dict]:
    """Analyze gaps between current practices and regulatory requirements."""
    gaps = []
    practice_set = set(p.strip().lower() for p in current_practices if p.strip())

    required_map = {
        "consent_mechanism": ["gdpr", "lgpd", "popia", "pipeda", "pdpa", "pipl", "uk_gdpr"],
        "breach_process": ["gdpr", "ccpa", "lgpd", "popia", "pipeda", "pdpa", "privacy_act_au", "pipl", "uk_gdpr"],
        "retention_policy": ["gdpr", "ccpa", "lgpd", "popia", "pipeda", "pdpa", "privacy_act_au", "pipl", "uk_gdpr"],
        "dpo_appointed": ["gdpr", "lgpd", "popia", "pipeda", "pdpa", "pipl", "uk_gdpr"],
        "dsr_process": ["gdpr", "ccpa", "lgpd", "popia", "pipeda", "pdpa", "privacy_act_au", "pipl", "uk_gdpr"],
        "privacy_notice": ["gdpr", "ccpa", "lgpd", "popia", "pipeda", "pdpa", "privacy_act_au", "pipl", "uk_gdpr"],
        "ropa": ["gdpr", "lgpd", "uk_gdpr"],
        "dpia_process": ["gdpr", "lgpd", "pipl", "uk_gdpr"],
        "transfer_mechanism": ["gdpr", "lgpd", "popia", "pipl", "uk_gdpr"],
        "vendor_management": ["gdpr", "ccpa", "lgpd", "uk_gdpr"],
    }

    applicable_keys = {a["regulation"] for a in applicable}

    for practice_key, required_by in required_map.items():
        affected_regs = [r for r in required_by if r in applicable_keys]
        if not affected_regs:
            continue
        if practice_key not in practice_set:
            risk = "critical" if len(affected_regs) >= 3 else ("high" if len(affected_regs) >= 2 else "medium")
            gaps.append({
                "practice": practice_key,
                "description": CURRENT_PRACTICES_EXPECTED.get(practice_key, practice_key),
                "missing": True,
                "required_by": [REGULATIONS[r]["name"] for r in affected_regs],
                "risk": risk,
                "fix": PRACTICE_FIX[practice_key],
            })
    return sorted(gaps, key=lambda g: {"critical": 0, "high": 1, "medium": 2}.get(g["risk"], 3))


def next_actions(gaps: Optional[List[Dict]]) -> List[str]:
    return [f"{g['fix']} ({g['description']}; required by {', '.join(g['required_by'])})" for g in (gaps or [])[:3]]


def format_text(applicable: List[Dict], gaps: Optional[List[Dict]], params: Dict) -> str:
    lines = [f"PRIVACY REGULATION CHECK: org in {params['org_location']}, subjects in {', '.join(params['data_subjects'])}; "
             f"read {len(params['data_types'])} data type(s), {len(params['processing_activities'])} activity(ies)"]
    if not applicable:
        lines.append("\nNo regulation in this tool's table matches those locations (nine regimes are covered).")
    for reg in applicable:
        lines.append(f"\n{reg['name']}  ({reg['full_name']})")
        lines += [f"  Why: {r}" for r in reg["reasons"]]
        lines += [f"  Risk factor: {rf}" for rf in reg["risk_factors"]]
        lines.append(f"  Verify scope: {reg['verify_scope']} (thresholds are not tested here)")
        lines.append(f"  DPO / accountable person required: {'yes' if reg['dpo_required'] else 'no'}")
        lines.append(f"  DSR deadline: {reg['dsr_deadline_days']} days (+{reg['dsr_extension_days']}d extension)")
        b = reg.get("breach_notification_hours")
        lines.append(f"  Breach notification: {f'{b} hours' if b else 'no fixed hour limit in this table; notify without undue delay'}")
        lines.append(f"  Max penalty: {reg['max_penalty']}")
        lines.append("  Obligations: " + "; ".join(reg["obligations"]))
        lines.append("  Data subject rights: " + ", ".join(reg["data_subject_rights"]))
    if gaps is None:
        lines.append("\nGap analysis not run: pass --current-practices to compare against "
                     + ", ".join(sorted(CURRENT_PRACTICES_EXPECTED)) + ".")
    else:
        lines.append("\nGAPS (risk = how many applicable regulations require it; internal heuristic)")
        for g in gaps:
            lines.append(f"  [{g['risk'].upper()}] {g['description']}: MISSING, required by {', '.join(g['required_by'])}")
            lines.append(f"    Fix: {g['fix']}")
        acts = next_actions(gaps)
        if acts:
            lines.append("\nNext actions:")
            lines += [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    lines.append("\n" + (f"FIX {len(gaps)} gap(s)" if gaps else "PASS" if gaps is not None else f"DONE: {len(applicable)} regulation(s) apply"))
    return "\n".join(lines)


def split(text) -> List[str]:
    if isinstance(text, list):
        return [str(t).strip() for t in text if str(t).strip()]
    return [t.strip() for t in str(text or "").split(",") if t.strip()]


def load_profile(path: str) -> Dict:
    try:
        with open(path) as f:
            prof = json.load(f)
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read profile {path}: {e}")
    if not isinstance(prof, dict):
        raise InputError(f"profile {path} must be a JSON object")
    return prof


def main():
    parser = argparse.ArgumentParser(
        description="Determine applicable privacy regulations for an organization. "
                    "Exit 0 clean, 1 gaps found, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="JSON profile (keys: org_location, data_subjects, data_types, processing_activities, current_practices); flags override it")
    parser.add_argument("--org-location", help="Organization HQ (ISO code: DE, US-CA, SG, UK, etc.)")
    parser.add_argument("--data-subjects", help="Data subject locations (comma-separated: EU,US,BR)")
    parser.add_argument("--data-types", help="Data types: " + ",".join(sorted(KNOWN_DATA_TYPES)))
    parser.add_argument("--processing-activities", help="Activities: " + ",".join(sorted(KNOWN_ACTIVITIES)))
    parser.add_argument("--current-practices", default=None, help="Practices in place, for gap analysis: " + ",".join(sorted(CURRENT_PRACTICES_EXPECTED)))
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()

    try:
        prof = load_profile(args.input) if args.input else {}
        org = (args.org_location or prof.get("org_location") or "").strip()
        subjects = split(args.data_subjects if args.data_subjects is not None else prof.get("data_subjects"))
        data_types = [d.lower() for d in split(args.data_types if args.data_types is not None else prof.get("data_types"))]
        activities = [a.lower() for a in split(args.processing_activities if args.processing_activities is not None else prof.get("processing_activities"))]
        cp = args.current_practices if args.current_practices is not None else prof.get("current_practices")
        practices = None if cp is None else [p.lower() for p in split(cp)]

        missing = [n for n, v in (("org location", org), ("data subjects", subjects), ("data types", data_types),
                                  ("processing activities", activities)) if not v]
        if missing:
            raise InputError("missing " + ", ".join(missing) + " (flags or a JSON profile)")
        valid_loc = set(REGION_MAPPING) | EU_COUNTRIES
        for label, locs in (("org location", [org]), ("data subject location", subjects)):
            bad = [l for l in locs if l.upper() not in valid_loc]
            if bad:
                raise InputError(f"unknown {label} {', '.join(repr(b) for b in bad)}; valid: EU/EEA country codes, "
                                 + ", ".join(sorted(REGION_MAPPING)))
        check_known(data_types, KNOWN_DATA_TYPES, "data type")
        check_known(activities, KNOWN_ACTIVITIES, "processing activity")
        if practices is not None:
            check_known(practices, set(CURRENT_PRACTICES_EXPECTED), "practice")

        applicable = determine_applicable(org, subjects, data_types, activities)
        gaps = gap_analysis(applicable, practices) if practices is not None else None
        params = {"org_location": org, "data_subjects": subjects, "data_types": data_types,
                  "processing_activities": activities}

        if args.json or args.format == "json":
            out = {"verdict": f"FIX {len(gaps)} gap(s)" if gaps else "PASS" if gaps is not None else f"DONE: {len(applicable)} regulation(s) apply",
                   "parameters": params, "applicable_regulations": applicable, "total_applicable": len(applicable)}
            if gaps is not None:
                out.update(gap_analysis=gaps, total_gaps=len(gaps), next_actions=next_actions(gaps))
            print(json.dumps(out, indent=2))
        else:
            print(format_text(applicable, gaps, params))
        sys.exit(1 if gaps else 0)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
