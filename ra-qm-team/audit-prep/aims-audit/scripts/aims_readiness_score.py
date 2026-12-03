#!/usr/bin/env python3
"""
aims_readiness_score.py - Check ISO 42001 AIMS readiness per clause + Annex A area.

Reads a controls YAML (areas -> control: true/false). Reports which controls are
claimed, which are open, which areas were not assessed, with the evidence to
produce for each open control. Missing areas are reported as "not assessed",
never scored as zero.

Exit codes: 0 all 12 areas assessed and every control true; 1 open controls or
unassessed areas; 2 unusable input (missing/empty/not a controls file).

Usage:
    python3 scripts/aims_readiness_score.py assets/sample_aims_controls.yaml
    python3 scripts/aims_readiness_score.py --config aims-controls.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from miniyaml import parse_yaml  # noqa: E402

# area -> {control: weight}. Weights are an internal heuristic (not from ISO 42001).
AIMS_CHECKLIST = {
    "Clause_4_Context": {"scope_documented": 25, "interested_parties_identified": 25,
                         "context_factors_documented": 25, "aims_structure_defined": 25},
    "Clause_5_Leadership": {"leadership_commitment_evident": 25, "ai_policy_signed_recent": 30,
                            "roles_responsibilities_defined": 25, "communication_internal_external": 20},
    "Clause_6_Planning": {"ai_risk_register_current": 25, "risk_treatment_plans": 25,
                          "aiia_per_system": 25, "ai_objectives_measurable": 25},
    "Clause_7_Support": {"resources_allocated": 20, "competence_records": 20, "awareness_training": 20,
                         "communication_procedures": 20, "documented_information_controlled": 20},
    "Clause_8_Operation": {"lifecycle_process_documented": 30, "lifecycle_records_per_system": 30,
                           "supplier_relationships_managed": 20, "aiia_applied_to_changes": 20},
    "Clause_9_Performance": {"monitoring_per_system": 30, "internal_audit_completed": 35,
                             "management_review_held": 35},
    "Clause_10_Improvement": {"nc_log_current": 35, "corrective_actions_with_effectiveness": 35,
                              "continual_improvement_evidence": 30},
    "AnnexA_2_Policies": {"ai_policy_in_place": 50, "policy_aligns_with_org_policies": 25,
                          "policy_reviewed_annually": 25},
    "AnnexA_5_Impact_Assessment": {"aiia_process_documented": 30, "aiia_per_in_scope_system": 35,
                                   "societal_impact_assessed": 35},
    "AnnexA_6_Lifecycle": {"objectives_for_responsible_dev": 15, "design_dev_process_documented": 15,
                           "system_requirements_per_system": 10, "design_dev_documented": 10,
                           "vv_per_system": 15, "deployment_controlled": 10,
                           "monitoring_per_system": 15, "tech_documentation_per_system": 10},
    "AnnexA_7_Data": {"data_sources_documented_per_system": 25, "data_quality_assessed": 25,
                      "data_lineage_tracked": 25, "sensitive_data_protected": 25},
    "AnnexA_10_Third_Party": {"third_party_ai_inventory": 30, "vendor_ai_assessment": 35,
                              "contract_terms_ai_specific": 35},
}

# control -> evidence the auditor will ask for (the fix for an open control)
EVIDENCE = {
    "scope_documented": "Write the AIMS scope statement (systems, sites, exclusions) and have it approved.",
    "interested_parties_identified": "List interested parties and their requirements in a register.",
    "context_factors_documented": "Document internal/external issues relevant to AI (regulation, market, tech).",
    "aims_structure_defined": "Document the AIMS processes and their interactions (process map).",
    "leadership_commitment_evident": "Record top-management commitment: minutes, resourcing decisions, policy sponsorship.",
    "ai_policy_signed_recent": "Re-issue the AI policy signed and dated by top management within the last 12 months.",
    "roles_responsibilities_defined": "Publish a RACI for AIMS roles with named owners.",
    "communication_internal_external": "Document who communicates what about the AIMS, to whom, and when.",
    "ai_risk_register_current": "Update the AI risk register; date the last review.",
    "risk_treatment_plans": "Add a treatment decision, owner and due date for each register risk.",
    "aiia_per_system": "Complete one AI impact assessment per in-scope system (run ai_impact_assessment_checker.py).",
    "ai_objectives_measurable": "Rewrite AI objectives with a metric, target and date.",
    "resources_allocated": "Show budget/headcount allocated to the AIMS.",
    "competence_records": "Keep competence records (role requirement vs evidence) for AIMS roles.",
    "awareness_training": "Keep training attendance records on the AI policy and individual duties.",
    "communication_procedures": "Write the communication procedure referenced by clause 7.4.",
    "documented_information_controlled": "Put AIMS documents under version control with owner and review date.",
    "lifecycle_process_documented": "Document the AI lifecycle process (design to decommission).",
    "lifecycle_records_per_system": "Produce lifecycle records for each in-scope system, not only the process.",
    "supplier_relationships_managed": "Show supplier selection and review records for AI suppliers.",
    "aiia_applied_to_changes": "Show a change record that triggered an AIIA re-assessment.",
    "monitoring_per_system": "Define metrics, frequency and thresholds per system and keep monitoring output.",
    "internal_audit_completed": "Run and report an internal AIMS audit covering all clauses.",
    "management_review_held": "Hold a management review with the clause 9.3 inputs; keep minutes.",
    "nc_log_current": "Maintain a nonconformity log with status and dates.",
    "corrective_actions_with_effectiveness": "For each closed corrective action, record the effectiveness check.",
    "continual_improvement_evidence": "Show improvements made from audit, incident or review outputs.",
    "ai_policy_in_place": "Approve and publish an AI policy.",
    "policy_aligns_with_org_policies": "Add a cross-reference table between the AI policy and security/privacy/quality policies.",
    "policy_reviewed_annually": "Record the annual review of the AI policy.",
    "aiia_process_documented": "Write the AIIA procedure (trigger, method, approval, review).",
    "aiia_per_in_scope_system": "Complete an AIIA for every in-scope system, including 'low-risk' ones.",
    "societal_impact_assessed": "Add a societal and environmental impact section to each AIIA.",
    "objectives_for_responsible_dev": "Document responsible-development objectives for AI.",
    "design_dev_process_documented": "Document the design and development process.",
    "system_requirements_per_system": "Keep a requirements specification per system.",
    "design_dev_documented": "Keep design and development records per system.",
    "vv_per_system": "Keep verification and validation reports per system.",
    "deployment_controlled": "Define deployment approval and rollback criteria.",
    "tech_documentation_per_system": "Maintain technical documentation per system.",
    "data_sources_documented_per_system": "List data sources, owners and licences per system.",
    "data_quality_assessed": "Measure data quality (completeness, bias, representativeness) and keep the results.",
    "data_lineage_tracked": "Document data lineage from source to training/inference.",
    "sensitive_data_protected": "Document controls for personal and sensitive data used by AI.",
    "third_party_ai_inventory": "Inventory third-party AI components and services, including shadow AI.",
    "vendor_ai_assessment": "Run an AI-specific due-diligence assessment per vendor.",
    "contract_terms_ai_specific": "Add AI clauses (data use, model change notice, audit rights) to vendor contracts.",
}

# Heuristic sprint lengths keyed on claimed-control score; not an ISO or certification-body rule.
def recommend_sprint(overall: int) -> tuple[int, str]:
    if overall >= 90:
        return 4, "Heuristic: ~4-week sprint (surveillance-level prep)"
    if overall >= 75:
        return 8, "Heuristic: ~8-week sprint (Stage 1 + Stage 2 prep)"
    if overall >= 60:
        return 12, "Heuristic: ~12-week sprint"
    return 0, "Heuristic: defer the audit; build out the AIMS first"


def analyse(doc: dict) -> dict:
    areas_data = doc.get("areas")
    if not isinstance(areas_data, dict) or not areas_data:
        raise ValueError("no 'areas:' mapping found (expected areas -> control: true/false)")
    known = [a for a in AIMS_CHECKLIST if isinstance(areas_data.get(a), dict) and areas_data.get(a)]
    unknown_areas = [a for a in areas_data if a not in AIMS_CHECKLIST]
    if not known:
        raise ValueError("none of the 12 known area names found; unrecognised: " + ", ".join(map(str, unknown_areas)))
    areas, findings = [], []
    for area in AIMS_CHECKLIST:
        controls = areas_data.get(area)
        if not isinstance(controls, dict) or not controls:
            findings.append({"area": area, "control": None, "input": "(area absent)",
                             "rule": "area must be assessed", "fix": f"Add '{area}:' with each control set true or false."})
            areas.append({"area": area, "assessed": False, "score": None, "open": []})
            continue
        earned, opened = 0, []
        for item, weight in AIMS_CHECKLIST[area].items():
            if item not in controls:
                findings.append({"area": area, "control": item, "input": "(key absent)",
                                 "rule": "control must be stated true/false", "fix": f"Add '{item}: true|false'. " + EVIDENCE[item]})
                opened.append(item)
            elif controls[item] is True:
                earned += weight
            else:
                val = controls[item]
                findings.append({"area": area, "control": item, "input": f"{item}: {val!r}",
                                 "rule": "control must be true with evidence", "fix": EVIDENCE[item]})
                opened.append(item)
        for k in controls:
            if k not in AIMS_CHECKLIST[area]:
                unknown_areas.append(f"{area}.{k}")
        areas.append({"area": area, "assessed": True, "score": earned, "open": opened})
    assessed = [a for a in areas if a["assessed"]]
    overall = sum(a["score"] for a in assessed) // len(assessed)
    complete = len(assessed) == len(AIMS_CHECKLIST)
    weeks, why = recommend_sprint(overall) if complete else (None, "Not given: not all 12 areas assessed")
    n = len(findings)
    ranked = sorted((a for a in assessed if a["open"]), key=lambda a: a["score"])
    actions = [f"{a['area']}: close {len(a['open'])} open control(s), start with {a['open'][0]}" for a in ranked[:3]]
    for a in areas:
        if not a["assessed"] and len(actions) < 3:
            actions.append(f"{a['area']}: assess it (not in the input)")
    return {
        "verdict": "PASS" if n == 0 else f"FIX {n} issues",
        "read": {"areas_assessed": len(assessed), "areas_total": len(AIMS_CHECKLIST),
                 "controls_read": sum(len(AIMS_CHECKLIST[a["area"]]) for a in assessed),
                 "unrecognised_keys": unknown_areas},
        "claimed_score": overall, "score_note": "Share of claimed controls (internal weights); measures claims, not effectiveness.",
        "recommended_sprint_weeks": weeks, "sprint_reasoning": why,
        "areas": areas, "findings": findings, "next_actions": actions,
    }


def render_text(r: dict) -> str:
    rd = r["read"]
    out = ["# AIMS Readiness (ISO 42001)", "",
           f"Read: {rd['areas_assessed']}/{rd['areas_total']} areas, {rd['controls_read']} controls."]
    if rd["unrecognised_keys"]:
        out.append("Ignored (not in checklist): " + ", ".join(map(str, rd["unrecognised_keys"])))
    out += ["", f"Claimed-control score (assessed areas): {r['claimed_score']}/100 - {r['score_note']}",
            f"Sprint: {r['sprint_reasoning']}", "", "| Area | Score | Open |", "|---|---|---|"]
    for a in r["areas"]:
        out.append(f"| {a['area']} | {'not assessed' if not a['assessed'] else str(a['score']) + '/100'} | {len(a['open'])} |")
    if r["findings"]:
        out += ["", "## Findings"]
        for f in r["findings"]:
            out.append(f"- {f['area']}: `{f['input']}` ({f['rule']}). Fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "## Next actions"] + [f"{i}. {x}" for i, x in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Check ISO 42001 AIMS readiness from a controls YAML")
    p.add_argument("input", nargs="?", help="AIMS controls YAML")
    p.add_argument("--config", help="same as the positional input")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    path = args.config or args.input
    if not path:
        print("error: give a controls YAML (positional or --config)", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text()
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    try:
        r = analyse(parse_yaml(text))
    except ValueError as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (args.json or args.format == "json") else render_text(r)
    if args.output:
        Path(args.output).write_text(out)
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
