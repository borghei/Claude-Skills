#!/usr/bin/env python3
"""
AIMS Readiness Checker

Assesses organizational readiness against all ISO 42001:2023 clauses
and Annex A controls. Scores each clause on a 0-100 scale with maturity
levels and identifies gaps for certification preparation.

Usage:
    python aims_readiness_checker.py --template > org_profile.json
    python aims_readiness_checker.py --input org_profile.json
    python aims_readiness_checker.py --input org_profile.json --json
    python aims_readiness_checker.py --input org_profile.json --output report.json
"""

import argparse
import json
import sys
from datetime import datetime
from typing import Any, Dict, List, Tuple


TEMPLATE = {
    "organization": {
        "name": "",
        "industry": "",
        "ai_systems_count": 0,
        "employees_in_ai_roles": 0,
        "assessment_date": ""
    },
    "clause4_context": {
        "internal_external_issues_documented": False,
        "ai_specific_issues_identified": False,
        "interested_parties_identified": False,
        "stakeholder_requirements_documented": False,
        "aims_scope_defined": False,
        "scope_includes_all_ai_systems": False,
        "aims_established": False,
        "aims_documented": False,
        "aims_maintained": False
    },
    "clause5_leadership": {
        "management_commitment_demonstrated": False,
        "ai_policy_established": False,
        "ai_policy_includes_ethical_principles": False,
        "ai_policy_includes_responsible_ai": False,
        "ai_policy_communicated": False,
        "ai_policy_reviewed_periodically": False,
        "roles_and_responsibilities_defined": False,
        "ai_governance_board_established": False,
        "ai_system_owners_assigned": False,
        "data_stewards_assigned": False,
        "ethics_review_function_exists": False,
        "aims_authority_assigned": False
    },
    "clause6_planning": {
        "risks_and_opportunities_assessed": False,
        "ai_specific_risks_identified": False,
        "risk_assessment_methodology_defined": False,
        "risk_criteria_established": False,
        "risk_acceptance_criteria_defined": False,
        "ai_objectives_defined": False,
        "objectives_measurable": False,
        "objectives_monitored": False,
        "impact_assessment_process_defined": False,
        "impact_assessments_conducted": False,
        "change_planning_process_exists": False
    },
    "clause7_support": {
        "compute_resources_adequate": False,
        "data_resources_adequate": False,
        "ai_expertise_available": False,
        "infrastructure_adequate": False,
        "competence_requirements_defined": False,
        "training_plan_established": False,
        "ai_literacy_program_exists": False,
        "awareness_program_implemented": False,
        "communication_plan_defined": False,
        "internal_communication_established": False,
        "external_communication_established": False,
        "documented_information_controlled": False,
        "document_creation_process": False,
        "document_retention_policy": False
    },
    "clause8_operation": {
        "operational_planning_documented": False,
        "ai_processes_controlled": False,
        "risk_assessments_executed": False,
        "risk_treatment_plans_implemented": False,
        "ai_lifecycle_defined": False,
        "design_controls_implemented": False,
        "development_standards_established": False,
        "testing_validation_procedures": False,
        "deployment_procedures_documented": False,
        "monitoring_in_production": False,
        "retirement_procedures_defined": False,
        "data_quality_management": False,
        "data_provenance_tracking": False,
        "bias_assessment_procedures": False,
        "data_governance_established": False,
        "third_party_evaluation_process": False,
        "supplier_agreements_include_ai_requirements": False,
        "outsourced_ai_controlled": False
    },
    "clause9_performance": {
        "monitoring_metrics_defined": False,
        "ai_performance_measured": False,
        "fairness_metrics_tracked": False,
        "drift_monitoring_implemented": False,
        "kpis_for_aims": False,
        "internal_audit_program": False,
        "audit_schedule_defined": False,
        "audit_findings_documented": False,
        "management_review_conducted": False,
        "review_includes_ai_performance": False,
        "review_includes_risk_status": False,
        "review_outputs_documented": False
    },
    "clause10_improvement": {
        "nonconformity_process_defined": False,
        "corrective_actions_implemented": False,
        "root_cause_analysis_performed": False,
        "continual_improvement_process": False,
        "improvement_opportunities_identified": False,
        "ai_incident_management_process": False,
        "incident_classification_defined": False,
        "incident_response_procedures": False,
        "lessons_learned_captured": False
    },
    "annex_a_controls": {
        "a2_ai_policies": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a3_internal_organization": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a4_resources_for_ai": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a5_impact_assessment": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a6_ai_lifecycle": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a7_data_for_ai": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a8_information_for_stakeholders": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a9_use_of_ai": {
            "implemented": False,
            "documented": False,
            "description": ""
        },
        "a10_third_party_relationships": {
            "implemented": False,
            "documented": False,
            "description": ""
        }
    }
}


CLAUSE_DEFINITIONS = {
    "clause4_context": {
        "title": "Context of the Organization",
        "clause": "4",
        "description": "Understanding the organization and its context, interested parties, "
                       "scope, and AIMS establishment.",
        "keys": [
            ("internal_external_issues_documented", "Internal and external issues documented", "critical"),
            ("ai_specific_issues_identified", "AI-specific issues identified", "high"),
            ("interested_parties_identified", "Interested parties identified", "critical"),
            ("stakeholder_requirements_documented", "Stakeholder requirements documented", "high"),
            ("aims_scope_defined", "AIMS scope defined", "critical"),
            ("scope_includes_all_ai_systems", "Scope includes all relevant AI systems", "high"),
            ("aims_established", "AIMS established", "critical"),
            ("aims_documented", "AIMS documented", "critical"),
            ("aims_maintained", "AIMS maintained and improved", "high")
        ]
    },
    "clause5_leadership": {
        "title": "Leadership",
        "clause": "5",
        "description": "Management commitment, AI policy, organizational roles and "
                       "responsibilities, governance structure.",
        "keys": [
            ("management_commitment_demonstrated", "Top management commitment demonstrated", "critical"),
            ("ai_policy_established", "AI policy established", "critical"),
            ("ai_policy_includes_ethical_principles", "AI policy includes ethical principles", "critical"),
            ("ai_policy_includes_responsible_ai", "AI policy includes responsible AI commitment", "high"),
            ("ai_policy_communicated", "AI policy communicated to organization", "high"),
            ("ai_policy_reviewed_periodically", "AI policy reviewed periodically", "medium"),
            ("roles_and_responsibilities_defined", "AIMS roles and responsibilities defined", "critical"),
            ("ai_governance_board_established", "AI governance board or committee established", "high"),
            ("ai_system_owners_assigned", "AI system owners assigned", "high"),
            ("data_stewards_assigned", "Data stewards assigned", "medium"),
            ("ethics_review_function_exists", "Ethics review function exists", "high"),
            ("aims_authority_assigned", "AIMS authority assigned to specific role", "critical")
        ]
    },
    "clause6_planning": {
        "title": "Planning",
        "clause": "6",
        "description": "Risks and opportunities, AI risk assessment, objectives, "
                       "and impact assessment.",
        "keys": [
            ("risks_and_opportunities_assessed", "Risks and opportunities assessed", "critical"),
            ("ai_specific_risks_identified", "AI-specific risks identified", "critical"),
            ("risk_assessment_methodology_defined", "Risk assessment methodology defined", "critical"),
            ("risk_criteria_established", "Risk criteria established", "high"),
            ("risk_acceptance_criteria_defined", "Risk acceptance criteria defined", "high"),
            ("ai_objectives_defined", "AI objectives defined", "critical"),
            ("objectives_measurable", "Objectives are measurable", "high"),
            ("objectives_monitored", "Objectives are monitored", "high"),
            ("impact_assessment_process_defined", "Impact assessment process defined", "critical"),
            ("impact_assessments_conducted", "Impact assessments conducted for AI systems", "critical"),
            ("change_planning_process_exists", "Change planning process exists", "medium")
        ]
    },
    "clause7_support": {
        "title": "Support",
        "clause": "7",
        "description": "Resources, competence, awareness, communication, "
                       "and documented information.",
        "keys": [
            ("compute_resources_adequate", "Compute resources adequate", "high"),
            ("data_resources_adequate", "Data resources adequate", "high"),
            ("ai_expertise_available", "AI expertise available", "critical"),
            ("infrastructure_adequate", "Infrastructure adequate", "high"),
            ("competence_requirements_defined", "Competence requirements defined for AI roles", "critical"),
            ("training_plan_established", "Training plan established", "high"),
            ("ai_literacy_program_exists", "AI literacy program exists", "high"),
            ("awareness_program_implemented", "Awareness program implemented", "medium"),
            ("communication_plan_defined", "Communication plan defined", "medium"),
            ("internal_communication_established", "Internal communication on AI established", "medium"),
            ("external_communication_established", "External communication on AI established", "medium"),
            ("documented_information_controlled", "Documented information controlled", "critical"),
            ("document_creation_process", "Document creation process defined", "high"),
            ("document_retention_policy", "Document retention policy exists", "high")
        ]
    },
    "clause8_operation": {
        "title": "Operation",
        "clause": "8",
        "description": "Operational planning, AI risk assessment execution, AI system "
                       "lifecycle, data management, and third-party management.",
        "keys": [
            ("operational_planning_documented", "Operational planning documented", "critical"),
            ("ai_processes_controlled", "AI processes controlled", "critical"),
            ("risk_assessments_executed", "Risk assessments executed per methodology", "critical"),
            ("risk_treatment_plans_implemented", "Risk treatment plans implemented", "critical"),
            ("ai_lifecycle_defined", "AI system lifecycle defined", "critical"),
            ("design_controls_implemented", "Design controls implemented", "high"),
            ("development_standards_established", "Development standards established", "high"),
            ("testing_validation_procedures", "Testing and validation procedures exist", "critical"),
            ("deployment_procedures_documented", "Deployment procedures documented", "high"),
            ("monitoring_in_production", "Production monitoring implemented", "critical"),
            ("retirement_procedures_defined", "Retirement/decommissioning procedures defined", "medium"),
            ("data_quality_management", "Data quality management in place", "critical"),
            ("data_provenance_tracking", "Data provenance tracking implemented", "high"),
            ("bias_assessment_procedures", "Bias assessment procedures exist", "critical"),
            ("data_governance_established", "Data governance established", "high"),
            ("third_party_evaluation_process", "Third-party/supplier evaluation process exists", "high"),
            ("supplier_agreements_include_ai_requirements", "Supplier agreements include AI requirements", "high"),
            ("outsourced_ai_controlled", "Outsourced AI services controlled", "high")
        ]
    },
    "clause9_performance": {
        "title": "Performance Evaluation",
        "clause": "9",
        "description": "Monitoring, measurement, internal audit, and management review.",
        "keys": [
            ("monitoring_metrics_defined", "Monitoring and measurement metrics defined", "critical"),
            ("ai_performance_measured", "AI system performance measured", "critical"),
            ("fairness_metrics_tracked", "Fairness metrics tracked", "high"),
            ("drift_monitoring_implemented", "Drift monitoring implemented", "high"),
            ("kpis_for_aims", "KPIs defined for AIMS effectiveness", "high"),
            ("internal_audit_program", "Internal audit program established", "critical"),
            ("audit_schedule_defined", "Audit schedule defined", "high"),
            ("audit_findings_documented", "Audit findings documented", "high"),
            ("management_review_conducted", "Management review conducted", "critical"),
            ("review_includes_ai_performance", "Review includes AI system performance", "high"),
            ("review_includes_risk_status", "Review includes risk treatment status", "high"),
            ("review_outputs_documented", "Management review outputs documented", "high")
        ]
    },
    "clause10_improvement": {
        "title": "Improvement",
        "clause": "10",
        "description": "Nonconformity, corrective action, continual improvement, "
                       "and AI incident management.",
        "keys": [
            ("nonconformity_process_defined", "Nonconformity and corrective action process defined", "critical"),
            ("corrective_actions_implemented", "Corrective actions implemented and tracked", "critical"),
            ("root_cause_analysis_performed", "Root cause analysis performed for nonconformities", "high"),
            ("continual_improvement_process", "Continual improvement process established", "high"),
            ("improvement_opportunities_identified", "Improvement opportunities identified and tracked", "medium"),
            ("ai_incident_management_process", "AI incident management process defined", "critical"),
            ("incident_classification_defined", "Incident classification scheme defined", "high"),
            ("incident_response_procedures", "Incident response procedures documented", "high"),
            ("lessons_learned_captured", "Lessons learned captured from incidents", "medium")
        ]
    }
}


ANNEX_A_DEFINITIONS = {
    "a2_ai_policies": {
        "control": "A.2",
        "title": "AI Policies",
        "description": "Policies for responsible AI aligned with organizational objectives",
        "requirements": "Document and communicate AI policies covering ethical principles, "
                        "responsible development, deployment, and use of AI systems."
    },
    "a3_internal_organization": {
        "control": "A.3",
        "title": "Internal Organization for AI",
        "description": "Roles, responsibilities, and segregation of duties for AI",
        "requirements": "Define organizational structure for AI governance including "
                        "clear roles, responsibilities, and accountability."
    },
    "a4_resources_for_ai": {
        "control": "A.4",
        "title": "Resources for AI Systems",
        "description": "Compute, data, tools, and expertise management",
        "requirements": "Ensure adequate resources (compute, data, expertise, tools) "
                        "are available for AI system development and operation."
    },
    "a5_impact_assessment": {
        "control": "A.5",
        "title": "Assessing AI System Impact",
        "description": "Impact assessment processes for AI systems",
        "requirements": "Establish and conduct impact assessments for AI systems "
                        "evaluating effects on individuals, groups, and society."
    },
    "a6_ai_lifecycle": {
        "control": "A.6",
        "title": "AI System Lifecycle",
        "description": "Controls across design, development, deployment, and retirement",
        "requirements": "Implement controls across all AI system lifecycle stages "
                        "from design through retirement."
    },
    "a7_data_for_ai": {
        "control": "A.7",
        "title": "Data for AI Systems",
        "description": "Data quality, provenance, bias, governance, and protection",
        "requirements": "Manage data used in AI systems including quality, provenance, "
                        "bias assessment, governance, and protection measures."
    },
    "a8_information_for_stakeholders": {
        "control": "A.8",
        "title": "Information for Interested Parties",
        "description": "Transparency, disclosure, and communication",
        "requirements": "Provide appropriate information to interested parties about "
                        "AI systems including transparency and disclosure."
    },
    "a9_use_of_ai": {
        "control": "A.9",
        "title": "Use of AI Systems",
        "description": "Acceptable use policies, human oversight, and user guidance",
        "requirements": "Define acceptable use policies, implement human oversight, "
                        "and provide user guidance for AI systems."
    },
    "a10_third_party_relationships": {
        "control": "A.10",
        "title": "Third-Party Relationships",
        "description": "Supplier management, outsourced AI, and component evaluation",
        "requirements": "Manage third-party relationships including supplier evaluation, "
                        "outsourced AI controls, and component assessment."
    }
}


# Where an auditor looks for evidence, per clause (ISO/IEC 42001:2023 clause numbers).
EVIDENCE_HINTS = {
    "clause4_context": "Clause 4.1-4.4: context register, interested-party list, AIMS scope statement (4.3).",
    "clause5_leadership": "Clause 5.1-5.3: signed AI policy (5.2), role and authority assignments (5.3).",
    "clause6_planning": "Clause 6.1-6.3: AI risk assessment and treatment records (6.1.2-6.1.3), AI impact assessment process (6.1.4), AI objectives (6.2).",
    "clause7_support": "Clause 7.1-7.5: resource plan, competence records, awareness records, documented information control.",
    "clause8_operation": "Clause 8.1-8.4: operational controls, executed risk assessments and treatments, impact assessment records.",
    "clause9_performance": "Clause 9.1-9.3: monitoring records, internal audit programme and reports (9.2), management review minutes (9.3).",
    "clause10_improvement": "Clause 10.1-10.2: nonconformity and corrective action log, improvement records.",
}

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class InputError(Exception):
    pass


def load_profile(path: str) -> Dict:
    """Read the profile. Raises InputError (exit 2) when it cannot be assessed."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise InputError(f"invalid JSON in {path}: {e}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object (see --template)")
    known = set(CLAUSE_DEFINITIONS) | {"annex_a_controls"}
    if not any(isinstance(data.get(k), dict) and data.get(k) for k in known):
        raise InputError("no assessable section found; expected at least one of: "
                         + ", ".join(sorted(known)) + " (see --template)")
    for ck in CLAUSE_DEFINITIONS:
        sec = data.get(ck)
        if sec is None:
            continue
        if not isinstance(sec, dict):
            raise InputError(f"{ck} must be an object of true/false answers")
        for k, v in sec.items():
            if not isinstance(v, bool):
                raise InputError(f"{ck}.{k} must be true or false, got {json.dumps(v)}")
    annex = data.get("annex_a_controls")
    if annex is not None:
        if not isinstance(annex, dict):
            raise InputError("annex_a_controls must be an object")
        for ck, cv in annex.items():
            if not isinstance(cv, dict):
                raise InputError(f"annex_a_controls.{ck} must be an object with implemented/documented")
            for k in ("implemented", "documented"):
                if k in cv and not isinstance(cv[k], bool):
                    raise InputError(f"annex_a_controls.{ck}.{k} must be true or false, got {json.dumps(cv[k])}")
    return data


def score_clause(data: Dict, clause_key: str) -> Tuple[Any, List[Dict]]:
    """Score a clause over the checks the user answered. None if none answered."""
    clause_def = CLAUSE_DEFINITIONS[clause_key]
    section = data.get(clause_key) or {}
    findings = []
    passed = answered = 0

    for key, description, severity in clause_def["keys"]:
        if key not in section:
            status, value = "not_answered", None
        else:
            value = section[key]
            answered += 1
            status = "pass" if value else "fail"
            passed += 1 if value else 0
        findings.append({
            "key": f"{clause_key}.{key}",
            "check": description,
            "status": status,
            "input_value": value,
            "severity": severity,
            "clause": clause_def["clause"],
            "fix": (f"Create or update the evidence for '{description}', then set "
                    f"{clause_key}.{key} to true. Auditors look for: {EVIDENCE_HINTS[clause_key]}")
                   if status == "fail" else None,
        })

    score = (passed / answered * 100) if answered else None
    return score, findings


def score_annex_a(data: Dict) -> Tuple[Any, List[Dict]]:
    """Score Annex A controls over the controls the user supplied."""
    annex = data.get("annex_a_controls") or {}
    findings = []
    total_score = 0
    assessed = 0

    for control_key, control_def in ANNEX_A_DEFINITIONS.items():
        if control_key not in annex:
            findings.append({
                "key": f"annex_a_controls.{control_key}", "control": control_def["control"],
                "title": control_def["title"], "status": "Not Provided", "implemented": None,
                "documented": None, "requirements": control_def["requirements"],
                "score": None, "fix": None})
            continue
        control_data = annex[control_key]
        implemented = control_data.get("implemented", False)
        documented = control_data.get("documented", False)
        assessed += 1

        if implemented and documented:
            status, control_score, fix = "Implemented", 100, None
        elif implemented:
            status, control_score = "Partial", 60
            fix = (f"Document the implemented control {control_def['control']} "
                   f"and set annex_a_controls.{control_key}.documented to true.")
        elif documented:
            status, control_score = "Partial", 30
            fix = (f"Implement what is documented for {control_def['control']} and set "
                   f"annex_a_controls.{control_key}.implemented to true. Requirement: "
                   f"{control_def['requirements']}")
        else:
            status, control_score = "Not Implemented", 0
            fix = (f"Implement and document {control_def['control']} {control_def['title']}. "
                   f"Requirement: {control_def['requirements']}")

        total_score += control_score
        findings.append({
            "key": f"annex_a_controls.{control_key}", "control": control_def["control"],
            "title": control_def["title"], "status": status, "implemented": implemented,
            "documented": documented, "requirements": control_def["requirements"],
            "score": control_score, "fix": fix})

    avg = (total_score / assessed) if assessed else None
    return avg, findings


def get_maturity_level(score: Any) -> str:
    """Heuristic band (internal, not defined by ISO 42001)."""
    if score is None:
        return "Not assessed"
    if score >= 90:
        return "Optimized"
    elif score >= 70:
        return "Managed"
    elif score >= 50:
        return "Defined"
    elif score >= 25:
        return "Developing"
    return "Initial"


def get_certification_readiness(overall_score: float, clause_scores: Dict, not_assessed: int) -> str:
    """Heuristic readiness band (internal thresholds, not an ISO rule)."""
    if not clause_scores:
        return "Not assessable"
    min_clause = min(clause_scores.values())
    if overall_score >= 80 and min_clause >= 60:
        band = "Ready"
    elif overall_score >= 60 and min_clause >= 40:
        band = "Near Ready"
    else:
        band = "Significant Gaps"
    if not_assessed and band == "Ready":
        band = "Near Ready"
    return band


def run_assessment(data: Dict) -> Dict:
    """Run the ISO 42001 readiness assessment over what the user supplied."""
    org = data.get("organization") if isinstance(data.get("organization"), dict) else {}
    results = {
        "assessment_date": datetime.now().isoformat(timespec="seconds"),
        "framework": "ISO/IEC 42001:2023",
        "organization": org.get("name") or "(not provided)",
        "industry": org.get("industry") or "(not provided)",
        "ai_systems_count": org.get("ai_systems_count", "(not provided)"),
        "clauses": {},
        "annex_a": {},
        "overall_score": None,
        "certification_readiness": "",
        "read": {},
        "not_assessed": [],
        "summary": {"critical_gaps": [], "high_gaps": [], "other_gaps": [],
                    "recommendations": [], "next_actions": []},
    }

    clause_scores = {}
    answered_total = check_total = 0
    for clause_key, clause_def in CLAUSE_DEFINITIONS.items():
        score, findings = score_clause(data, clause_key)
        n_ans = sum(1 for f in findings if f["status"] != "not_answered")
        answered_total += n_ans
        check_total += len(findings)
        if score is not None:
            clause_scores[clause_key] = score
        else:
            results["not_assessed"].append(f"Clause {clause_def['clause']} {clause_def['title']}: no answers supplied")
        results["clauses"][clause_key] = {
            "title": clause_def["title"], "clause": clause_def["clause"],
            "score": None if score is None else round(score, 1),
            "answered": n_ans, "of": len(findings),
            "maturity": get_maturity_level(score), "findings": findings}

    annex_score, annex_findings = score_annex_a(data)
    n_annex = sum(1 for c in annex_findings if c["status"] != "Not Provided")
    results["annex_a"] = {
        "score": None if annex_score is None else round(annex_score, 1),
        "answered": n_annex, "of": len(annex_findings),
        "maturity": get_maturity_level(annex_score), "controls": annex_findings}
    if annex_score is None:
        results["not_assessed"].append("Annex A: no controls supplied")

    results["read"] = {"clause_checks_answered": answered_total, "clause_checks_total": check_total,
                       "annex_controls_supplied": n_annex, "annex_controls_total": len(annex_findings)}

    # Overall = 70% clause average + 30% Annex A (internal weighting, a heuristic).
    # If a part is missing, the weight moves to the part that was supplied.
    clause_avg = sum(clause_scores.values()) / len(clause_scores) if clause_scores else None
    if clause_avg is not None and annex_score is not None:
        overall = clause_avg * 0.7 + annex_score * 0.3
    else:
        overall = clause_avg if clause_avg is not None else annex_score
    results["overall_score"] = None if overall is None else round(overall, 1)
    results["certification_readiness"] = (
        get_certification_readiness(overall, clause_scores, len(results["not_assessed"]))
        if overall is not None else "Not assessable")

    gaps = []
    for clause_key, clause_data in results["clauses"].items():
        for f in clause_data["findings"]:
            if f["status"] == "fail":
                gaps.append({"clause": clause_data["title"], "clause_number": clause_data["clause"],
                             "key": f["key"], "check": f["check"], "input_value": False,
                             "severity": f["severity"], "fix": f["fix"]})
    for c in annex_findings:
        if c["status"] in ("Not Implemented", "Partial"):
            gaps.append({"clause": f"Annex A - {c['title']}", "clause_number": c["control"],
                         "key": c["key"], "check": f"{c['control']} is {c['status']} "
                         f"(implemented={c['implemented']}, documented={c['documented']})",
                         "input_value": {"implemented": c["implemented"], "documented": c["documented"]},
                         "severity": "high" if c["status"] == "Not Implemented" else "medium",
                         "fix": c["fix"]})
    gaps.sort(key=lambda g: SEVERITY_ORDER.get(g["severity"], 9))
    for g in gaps:
        bucket = {"critical": "critical_gaps", "high": "high_gaps"}.get(g["severity"], "other_gaps")
        results["summary"][bucket].append(g)

    # Next actions: at most three, ranked by severity then by clause weakness.
    weakest = sorted(clause_scores.items(), key=lambda x: x[1])
    for g in gaps[:3]:
        results["summary"]["next_actions"].append(f"[{g['severity']}] {g['clause_number']} {g['check']}: {g['fix']}")
    for clause_key, score in weakest[:3]:
        if score < 70:
            cd = CLAUSE_DEFINITIONS[clause_key]
            results["summary"]["recommendations"].append(
                f"Clause {cd['clause']} {cd['title']} answers {score:.0f}% of the checks you supplied; "
                f"evidence to build: {EVIDENCE_HINTS[clause_key]}")
    results["summary"]["gap_count"] = len(gaps)
    return results


def format_text_report(results: Dict) -> str:
    """Format results as a text report ending in one verdict line."""
    L = []
    rd = results["read"]
    L.append("ISO 42001:2023 AIMS READINESS (self-attested checklist coverage)")
    L.append(f"Organization: {results['organization']}  |  Industry: {results['industry']}  "
             f"|  AI systems: {results['ai_systems_count']}")
    L.append(f"Read: {rd['clause_checks_answered']}/{rd['clause_checks_total']} clause checks answered, "
             f"{rd['annex_controls_supplied']}/{rd['annex_controls_total']} Annex A controls supplied")
    ov = results["overall_score"]
    L.append(f"Overall coverage: {'n/a' if ov is None else f'{ov}/100'}  "
             f"(70% clauses + 30% Annex A; internal heuristic)")
    L.append(f"Readiness band (heuristic): {results['certification_readiness']}")
    L.append("")
    L.append("CLAUSES")
    for cd in results["clauses"].values():
        if cd["score"] is None:
            L.append(f"  Clause {cd['clause']:<2} {cd['title']:<34} not assessed (0/{cd['of']} answered)")
        else:
            L.append(f"  Clause {cd['clause']:<2} {cd['title']:<34} {cd['score']:>5.1f}  "
                     f"{cd['answered']}/{cd['of']} answered  ({cd['maturity']})")
    L.append("")
    L.append("ANNEX A")
    for c in results["annex_a"]["controls"]:
        L.append(f"  {c['control']:<5} {c['title']:<40} {c['status']}")
    for label, key in (("CRITICAL", "critical_gaps"), ("HIGH", "high_gaps"), ("OTHER", "other_gaps")):
        gaps = results["summary"][key]
        if gaps:
            L.append("")
            L.append(f"{label} GAPS ({len(gaps)})")
            for g in gaps:
                L.append(f"  - {g['clause_number']} {g['check']}  [{g['key']} = {json.dumps(g['input_value'])}]")
                L.append(f"    Fix: {g['fix']}")
    if results["not_assessed"]:
        L.append("")
        L.append("NOT ASSESSED (missing from input, not scored as failures)")
        for n in results["not_assessed"]:
            L.append(f"  - {n}")
    if results["summary"]["next_actions"]:
        L.append("")
        L.append("NEXT ACTIONS (max 3)")
        for i, a in enumerate(results["summary"]["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append("")
    n = results["summary"]["gap_count"]
    L.append("PASS: no gaps in the supplied answers" if n == 0 and not results["not_assessed"]
             else (f"FIX {n} gap{'s' if n != 1 else ''}" if n else "PASS: no gaps, but some areas were not supplied"))
    return "\n".join(L)


def main():
    parser = argparse.ArgumentParser(
        description="AIMS Readiness Checker: checks a self-attested ISO/IEC 42001:2023 "
                    "profile (true/false per clause check) and lists gaps with fixes. "
                    "Exit 0 no gaps, 1 gaps, 2 unusable input."
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="Path to the JSON profile")
    parser.add_argument("--input", "-i", help="Path to JSON file with organization AIMS profile")
    parser.add_argument("--template", "-t", action="store_true",
                        help="Output a blank AIMS profile template (JSON) and exit 0")
    parser.add_argument("--output", "-o", help="Path to write the assessment report")
    parser.add_argument("--format", "-f", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", "-j", action="store_true", help="Alias for --format json")
    args = parser.parse_args()

    if args.template:
        print(json.dumps(TEMPLATE, indent=2))
        return 0

    path = args.input or args.input_pos
    if not path:
        print("Error: give a profile path (INPUT or --input), or use --template", file=sys.stderr)
        return 2
    try:
        data = load_profile(path)
    except InputError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    results = run_assessment(data)
    as_json = args.json or args.format == "json"
    output = json.dumps(results, indent=2) if as_json else format_text_report(results)

    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output + "\n")
        except OSError as e:
            print(f"Error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"Report written to {args.output}")
    else:
        print(output)
    return 1 if results["summary"]["gap_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
