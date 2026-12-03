#!/usr/bin/env python3
"""
soc2_readiness_score.py - SOC 2 readiness check per Trust Services Criterion.

Reads a controls file (YAML subset or JSON) in which each control is answered
true/false, scores the weighted share of controls met per criterion, lists
every control not met with the evidence to produce, and suggests a sprint
length. Unanswered controls are reported as unanswered, not silently met.

Input shape:
    in_scope_tscs: [CC1, CC2, ..., CC9, A1]     # optional
    tsc:
      CC6:
        mfa_universal: true
        sso_enforced: false

Exit codes: 0 every in-scope control met, 1 gaps or invalid answers,
2 unusable input (missing, empty, not a controls file).

Usage:
    python3 soc2_readiness_score.py controls.yaml
    python3 soc2_readiness_score.py --config controls.yaml --format json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import miniyaml

# control -> (weight, fix). Weights sum to 100 per criterion (internal
# heuristic weighting, not an AICPA figure).
CHECKLIST: dict[str, dict[str, tuple[int, str]]] = {
    "CC1": {
        "policy_approved_recent": (15, "Get the information security policy re-approved and dated within the last 12 months"),
        "background_checks": (10, "Export background-check completion for every hire in the audit period"),
        "code_of_conduct_signed": (10, "Collect signed code-of-conduct acknowledgements from all staff"),
        "training_completion": (15, "Export security-awareness training completion; chase non-completers"),
        "org_chart_current": (10, "Refresh the org chart so it matches actual reporting lines"),
        "security_in_performance": (10, "Show security responsibilities in role descriptions or reviews"),
        "segregation_of_duties": (15, "Document duties that must not sit with one person and the role matrix enforcing it"),
        "ethics_hotline": (15, "Stand up and publish a way to report ethics/security concerns"),
    },
    "CC2": {
        "security_policy_published": (25, "Publish the security policy where all staff can read it"),
        "incident_communication_paths": (25, "Document who is told what, and how, during an incident"),
        "customer_security_docs": (25, "Publish customer-facing security documentation (trust page or whitepaper)"),
        "subservice_org_communication": (25, "Record how security expectations are communicated to subservice organizations"),
    },
    "CC3": {
        "annual_risk_assessment": (30, "Run and document a risk assessment dated within 12 months"),
        "risk_register_current": (25, "Update the risk register with owners and review dates"),
        "risk_treatment_plans": (25, "Add a treatment decision (mitigate/accept/transfer) to every open risk"),
        "fraud_risk_addressed": (20, "Add fraud scenarios to the risk assessment"),
    },
    "CC4": {
        "internal_audit_or_review": (20, "Perform and minute an internal control review"),
        "pen_test_annual": (20, "Commission a penetration test within the last 12 months"),
        "vuln_scans_with_remediation": (30, "Produce scan reports plus remediation tickets with SLA dates"),
        "findings_tracked_to_closure": (30, "Track every audit/scan finding to a closed ticket"),
    },
    "CC5": {
        "control_catalog_exists": (30, "Write a control catalog (ID, owner, frequency, evidence)"),
        "controls_mapped_to_risks": (30, "Map each control to the risk it mitigates"),
        "procedures_support_policies": (40, "Write a procedure for each policy statement"),
    },
    "CC6": {
        "sso_enforced": (15, "Enforce SSO on all production systems; export the IdP configuration"),
        "mfa_universal": (20, "Enforce MFA for every user with no exceptions; export the IdP policy"),
        "quarterly_access_review": (15, "Run and sign off a user access review each quarter; remove flagged access"),
        "privileged_access_management": (10, "Put admin/root access behind a PAM or just-in-time approval"),
        "encryption_at_rest": (10, "Export storage/database encryption settings"),
        "encryption_in_transit": (10, "Show TLS-only configuration (scan or load-balancer policy)"),
        "access_revoked_on_termination": (10, "Show leaver tickets with access removed within your stated SLA"),
        "physical_access_controls": (10, "Collect badge logs or a data-center provider attestation"),
    },
    "CC7": {
        "siem_deployed": (15, "Deploy log aggregation/alerting and export its configuration"),
        "monitoring_dashboards": (10, "Document monitoring dashboards and alert routes"),
        "incident_response_plan": (15, "Approve an incident response plan with named roles"),
        "past_incidents_documented": (15, "Document incidents (or the lack of any) for the audit period"),
        "vulnerability_management": (15, "Show a vulnerability management process with SLAs and recent results"),
        "dr_plan_with_testing": (15, "Run a DR test and record results against RTO/RPO"),
        "backup_with_restore_testing": (15, "Perform a restore test and keep the record"),
    },
    "CC8": {
        "code_review_on_changes": (30, "Enforce peer review on the main branch; export the branch-protection setting"),
        "production_deploy_approvals": (30, "Link every production deploy to an approved change ticket"),
        "emergency_change_process": (20, "Document the emergency change path with sample tickets"),
        "pre_production_testing": (20, "Show test/staging evidence for changes before release"),
    },
    "CC9": {
        "vendor_inventory_current": (25, "Refresh the vendor inventory with data classes and owners"),
        "vendor_due_diligence": (30, "Record due diligence for each in-scope vendor"),
        "vendor_soc2_reports_collected": (25, "Collect current SOC 2 reports from critical vendors"),
        "annual_vendor_reviews": (20, "Review each critical vendor annually and minute it"),
    },
    "A1": {
        "capacity_planning": (25, "Document capacity planning for the audit period"),
        "sla_monitoring": (25, "Export SLA monitoring and actuals"),
        "dr_testing_evidence": (25, "Keep recovery-test results with RTO/RPO achieved"),
        "backup_restore_testing": (25, "Perform and record a restore test"),
    },
    "PI1": {
        "data_validation_controls": (35, "Document input validation controls and where they run"),
        "error_handling_evidence": (30, "Show error handling and alerting for processing failures"),
        "reconciliation_evidence": (35, "Keep reconciliation records for processed data"),
    },
    "C1": {
        "data_classification": (35, "Publish a data classification scheme and label key data stores"),
        "encryption_per_classification": (35, "Show encryption mapped to each classification"),
        "disposal_procedures": (30, "Document and evidence secure disposal"),
    },
    "P1": {
        "privacy_notice_published": (20, "Publish a dated privacy notice"),
        "consent_management": (20, "Show consent capture and withdrawal records"),
        "data_subject_rights_process": (25, "Document the data-subject request process"),
        "retention_policy_enforced": (20, "Show retention schedule and deletion job evidence"),
        "data_subject_rights_records": (15, "Keep a log of handled requests with dates"),
    },
}
MANDATORY = [f"CC{i}" for i in range(1, 10)]


def recommend_sprint(overall: int) -> tuple[int, str]:
    # Thresholds are an internal planning heuristic, not an AICPA rule.
    if overall >= 90:
        return 4, "4-week sprint (Type I); heuristic threshold >= 90"
    if overall >= 75:
        return 8, "8-week sprint (Type I); heuristic threshold 75-89"
    if overall >= 60:
        return 12, "12-week sprint or postpone the audit; heuristic threshold 60-74"
    return 0, "Postpone the audit; multi-quarter remediation; heuristic threshold < 60"


def analyse(doc: dict) -> dict:
    tsc_data = doc.get("tsc")
    if not isinstance(tsc_data, dict) or not tsc_data:
        raise ValueError("no 'tsc:' mapping found (expected tsc: {CC1: {control: true, ...}})")
    known_present = [k for k in tsc_data if k in CHECKLIST]
    if not known_present:
        raise ValueError(f"no known criteria under 'tsc:' (found: {', '.join(map(str, tsc_data))}; "
                         f"expected e.g. CC1..CC9, A1, PI1, C1, P1)")
    declared = doc.get("in_scope_tscs")
    if isinstance(declared, list) and declared:
        scope = [str(t) for t in declared]
        scope_source = "in_scope_tscs"
    else:
        scope = list(tsc_data)
        scope_source = "keys under tsc"
    findings: list[dict] = []
    scores = []
    for t in MANDATORY:
        if t not in scope:
            findings.append({"tsc": t, "control": "-", "rule": "Security (Common Criteria CC1-CC9) is mandatory in SOC 2",
                             "value": f"{t} not in scope list", "fix": f"Add {t} to in_scope_tscs and answer its controls"})
    for t in scope:
        if t not in CHECKLIST:
            findings.append({"tsc": t, "control": "-", "rule": "unknown criterion", "value": t,
                             "fix": f"Use one of {', '.join(CHECKLIST)}"})
            continue
        answers = tsc_data.get(t)
        if not isinstance(answers, dict) or not answers:
            answers = {}
        earned = 0
        answered = 0
        for ctl, (weight, fix) in CHECKLIST[t].items():
            if ctl not in answers or answers[ctl] is None:
                findings.append({"tsc": t, "control": ctl, "rule": f"control weight {weight}", "value": "unanswered",
                                 "fix": f"Answer {t}.{ctl} true/false. If false: {fix}", "weight": weight})
                continue
            v = answers[ctl]
            if not isinstance(v, bool):
                findings.append({"tsc": t, "control": ctl, "rule": "answer must be true or false", "value": repr(v),
                                 "fix": f"Set {ctl}: true or false", "weight": weight})
                continue
            answered += 1
            if v:
                earned += weight
            else:
                findings.append({"tsc": t, "control": ctl, "rule": f"control weight {weight}", "value": "false",
                                 "fix": fix, "weight": weight})
        for extra in answers:
            if extra not in CHECKLIST[t]:
                findings.append({"tsc": t, "control": str(extra), "rule": "unknown control name (ignored)",
                                 "value": str(extra), "fix": f"Rename to one of: {', '.join(CHECKLIST[t])}"})
        scores.append({"tsc": t, "score": earned, "controls_answered": answered,
                       "controls_total": len(CHECKLIST[t])})
    overall = sum(s["score"] for s in scores) // len(scores) if scores else 0
    weeks, reasoning = recommend_sprint(overall)
    ranked = sorted((f for f in findings if "weight" in f), key=lambda f: -f["weight"])
    actions = [f"{f['tsc']}.{f['control']}: {f['fix']}" for f in ranked[:3]]
    if not actions:
        actions = [f["fix"] for f in findings[:3]]
    return {"overall_score": overall, "scope_source": scope_source, "tsc_scores": scores,
            "recommended_sprint_weeks": weeks, "sprint_reasoning": reasoning,
            "findings": findings, "next_actions": actions}


def render_text(r: dict, src: str) -> str:
    n = len(r["findings"])
    answered = sum(s["controls_answered"] for s in r["tsc_scores"])
    total = sum(s["controls_total"] for s in r["tsc_scores"])
    out = ["# SOC 2 Readiness", "",
           f"Read {src}: {len(r['tsc_scores'])} criteria, {answered}/{total} controls answered "
           f"(scope from {r['scope_source']}).", "",
           f"Overall: {r['overall_score']}/100. Sprint: {r['sprint_reasoning']}", "",
           "| TSC | Score | Answered |", "|-----|-------|----------|"]
    for s in r["tsc_scores"]:
        out.append(f"| {s['tsc']} | {s['score']}/100 | {s['controls_answered']}/{s['controls_total']} |")
    if n:
        out += ["", "## Findings", ""]
        for f in r["findings"]:
            out.append(f"- {f['tsc']}.{f['control']} = {f['value']} ({f['rule']}). Fix: {f['fix']}")
        out += ["", "## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
        out += ["", f"FIX {n} issue{'s' if n != 1 else ''}"]
    else:
        out += ["", "PASS: every in-scope control is met"]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="SOC 2 readiness per Trust Services Criterion",
                                epilog="Exit: 0 all met, 1 gaps, 2 unusable input.")
    p.add_argument("input", nargs="?", help="Controls YAML/JSON file")
    p.add_argument("--config", help="Controls file (alias of positional input)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--output", help="Write output to this file")
    args = p.parse_args()
    path = args.config or args.input
    if not path:
        print("error: no input file given (pass a controls file)", file=sys.stderr)
        return 2
    try:
        doc = miniyaml.load(Path(path).read_text(encoding="utf-8"))
        r = analyse(doc)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (args.json or args.format == "json") else render_text(r, path)
    if args.output:
        Path(args.output).write_text(out + "\n")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
