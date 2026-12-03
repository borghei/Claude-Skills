#!/usr/bin/env python3
"""
evidence_gap_finder.py - find missing, undated, future-dated and stale SOC 2 evidence.

Reads an evidence inventory (YAML subset or JSON), compares it with the evidence
a SOC 2 audit normally requests per Trust Services Criterion, and lists each gap
with a severity, the sprint week to close it and the exact entry to add.

Input shape:
    evidence:
      CC6:
        mfa_enforcement_proof:
          date: 2026-09-14
          location: https://example.com/idp-export

Rules (internal heuristics from the punch list, not AICPA rules):
  - missing   : item absent
  - undated   : item present without a valid date
  - future    : date after --as-of
  - stale     : older than 365 days (quarterly access reviews: 120 days)

Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.

Usage:
    python3 evidence_gap_finder.py evidence.yaml
    python3 evidence_gap_finder.py --evidence evidence.yaml --tsc CC6 --format json
    python3 evidence_gap_finder.py evidence.yaml --as-of 2026-12-01
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

import miniyaml

# tsc -> [(item, severity, sprint week, what it is)]
REQUIRED = {
    "CC1": [
        ("information_security_policy_signed", "critical", 1, "approved security policy with sign-off"),
        ("background_check_records", "warning", 2, "background-check completion per hire"),
        ("training_completion_records", "warning", 2, "security training completion export"),
        ("code_of_conduct_signatures", "info", 3, "signed code-of-conduct acknowledgements"),
    ],
    "CC2": [
        ("security_policy_publication_proof", "warning", 2, "where staff can read the policy"),
        ("customer_security_documentation", "info", 3, "trust page or security whitepaper"),
    ],
    "CC3": [
        ("annual_risk_assessment", "critical", 1, "dated risk assessment"),
        ("risk_register_with_owners", "warning", 2, "risk register with owners"),
        ("risk_treatment_evidence", "warning", 2, "treatment decisions per risk"),
    ],
    "CC4": [
        ("vulnerability_scan_reports", "critical", 1, "scan reports for the period"),
        ("vulnerability_remediation_tracking", "critical", 1, "tickets closing scan findings"),
        ("pen_test_report", "warning", 2, "penetration test report"),
    ],
    "CC5": [
        ("control_catalog", "warning", 2, "control catalog with owners and frequency"),
    ],
    "CC6": [
        ("mfa_enforcement_proof", "critical", 1, "IdP MFA policy export"),
        ("sso_configuration", "critical", 1, "SSO configuration export"),
        ("quarterly_access_review_records", "critical", 1, "signed quarterly access review"),
        ("encryption_configuration", "critical", 1, "at-rest and in-transit encryption settings"),
        ("termination_access_revocation_logs", "warning", 2, "leaver tickets with access removed"),
    ],
    "CC7": [
        ("incident_response_runbook", "critical", 1, "approved incident response plan"),
        ("past_period_incident_records", "critical", 2, "incident tickets for the period"),
        ("dr_test_results", "critical", 2, "DR test report"),
        ("backup_restore_test_results", "critical", 2, "restore test record"),
        ("siem_configuration", "warning", 2, "log aggregation and alert configuration"),
    ],
    "CC8": [
        ("code_review_evidence", "critical", 1, "branch protection plus sample reviewed changes"),
        ("production_deploy_approvals", "critical", 1, "deploy records linked to approvals"),
        ("emergency_change_records", "warning", 3, "emergency change tickets"),
    ],
    "CC9": [
        ("vendor_inventory", "critical", 1, "current vendor inventory"),
        ("vendor_due_diligence_records", "critical", 2, "due diligence per vendor"),
        ("vendor_soc2_reports", "warning", 2, "current vendor SOC 2 reports"),
    ],
    "A1": [
        ("sla_monitoring_actuals", "warning", 2, "SLA monitoring export"),
        ("capacity_planning_records", "warning", 2, "capacity planning records"),
        ("rto_rpo_test_results", "critical", 2, "recovery objective test results"),
    ],
    "PI1": [
        ("data_validation_controls", "warning", 2, "validation control documentation"),
        ("reconciliation_records", "warning", 2, "reconciliation evidence"),
    ],
    "C1": [
        ("data_classification_policy", "warning", 2, "classification scheme"),
        ("disposal_records", "info", 3, "secure disposal evidence"),
    ],
    "P1": [
        ("privacy_notice", "warning", 2, "dated published privacy notice"),
        ("data_subject_request_log", "warning", 2, "handled request log"),
        ("consent_records", "info", 3, "consent capture records"),
    ],
}
MANDATORY = [f"CC{i}" for i in range(1, 10)]
MAX_AGE = {"quarterly_access_review_records": 120}
DEFAULT_MAX_AGE = 365
SEV_ORDER = {"critical": 0, "warning": 1, "info": 2}


def parse_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.fromisoformat(str(v).strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None


def find_gaps(doc: dict, tsc_filter: str | None, as_of: date) -> tuple[list[dict], dict]:
    ev = doc.get("evidence")
    if not isinstance(ev, dict) or not ev:
        raise ValueError("no 'evidence:' mapping found (expected evidence: {CC6: {item: {date: YYYY-MM-DD}}})")
    present_known = [k for k in ev if k in REQUIRED]
    if not present_known:
        raise ValueError(f"no known criteria under 'evidence:' (found: {', '.join(map(str, ev))}; "
                         f"expected e.g. {', '.join(MANDATORY[:3])}, ...)")
    if tsc_filter:
        scope = [tsc_filter]
    else:
        scope = MANDATORY + [k for k in ev if k in REQUIRED and k not in MANDATORY]
    gaps: list[dict] = []
    seen = 0
    for tsc in scope:
        block = ev.get(tsc)
        block = block if isinstance(block, dict) else {}
        for item, sev, week, what in REQUIRED[tsc]:
            data = block.get(item)
            path = f"evidence.{tsc}.{item}"
            if data is None or data is False:
                gaps.append(dict(tsc=tsc, item=item, severity=sev, week=week, status="missing",
                                 value="absent", rule="required SOC 2 evidence",
                                 fix=f"Collect {what}; add {path} with date: YYYY-MM-DD and location"))
                continue
            seen += 1
            raw = data.get("date") if isinstance(data, dict) else None
            d = parse_date(raw) if raw is not None else None
            if d is None:
                shown = repr(raw) if raw is not None else "no date"
                gaps.append(dict(tsc=tsc, item=item, severity="warning" if sev == "info" else sev, week=week,
                                 status="undated", value=shown, rule="evidence needs a valid ISO date",
                                 fix=f"Add date: YYYY-MM-DD to {path} (date the evidence was produced)"))
                continue
            age = (as_of - d).days
            limit = MAX_AGE.get(item, DEFAULT_MAX_AGE)
            if age < 0:
                gaps.append(dict(tsc=tsc, item=item, severity=sev, week=week, status="future",
                                 value=str(d), rule=f"date after as-of {as_of}",
                                 fix=f"Correct the date on {path}"))
            elif age > limit:
                gaps.append(dict(tsc=tsc, item=item, severity=sev, week=week, status="stale",
                                 value=f"{d} ({age} days old)", rule=f"older than {limit} days (internal heuristic)",
                                 fix=f"Regenerate {what} and set {path}.date to the new date"))
    gaps.sort(key=lambda g: (SEV_ORDER[g["severity"]], g["week"], g["tsc"], g["item"]))
    return gaps, {"criteria_checked": scope, "items_present": seen}


def render_text(gaps, meta, src, tsc_filter, as_of) -> str:
    out = ["# SOC 2 Evidence Gaps", "",
           f"Read {src}: checked {', '.join(meta['criteria_checked'])} as of {as_of}; "
           f"{meta['items_present']} evidence items present."]
    if gaps:
        out += ["", "| Sev | TSC | Item | Status | Value | Week |", "|---|---|---|---|---|---|"]
        for g in gaps:
            out.append(f"| {g['severity']} | {g['tsc']} | {g['item']} | {g['status']} | {g['value']} | W{g['week']} |")
        out += ["", "## Fixes", ""]
        out += [f"- {g['tsc']}.{g['item']}: {g['fix']}" for g in gaps]
        out += ["", "## Next actions", ""]
        out += [f"{i}. {g['fix']}" for i, g in enumerate(gaps[:3], 1)]
        out += ["", f"FIX {len(gaps)} gap{'s' if len(gaps) != 1 else ''}"]
    else:
        out += ["", "PASS: no missing, undated or stale evidence"]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Find SOC 2 evidence gaps",
                                epilog="Exit: 0 no gaps, 1 gaps, 2 unusable input.")
    p.add_argument("input", nargs="?", help="Evidence YAML/JSON file")
    p.add_argument("--evidence", help="Evidence file (alias of positional input)")
    p.add_argument("--tsc", help="Limit to one criterion (CC1..CC9, A1, PI1, C1, P1)")
    p.add_argument("--as-of", help="Reference date YYYY-MM-DD (default: today)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--output", help="Write output to this file")
    args = p.parse_args()
    path = args.evidence or args.input
    if not path:
        print("error: no input file given (pass an evidence file)", file=sys.stderr)
        return 2
    if args.tsc and args.tsc not in REQUIRED:
        print(f"error: unknown --tsc {args.tsc!r}; use one of {', '.join(REQUIRED)}", file=sys.stderr)
        return 2
    as_of = date.today()
    if args.as_of:
        as_of = parse_date(args.as_of)
        if as_of is None:
            print(f"error: --as-of {args.as_of!r} is not YYYY-MM-DD", file=sys.stderr)
            return 2
    try:
        doc = miniyaml.load(Path(path).read_text(encoding="utf-8"))
        gaps, meta = find_gaps(doc, args.tsc, as_of)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        out = json.dumps({"as_of": str(as_of), **meta, "gaps": gaps,
                          "next_actions": [g["fix"] for g in gaps[:3]]}, indent=2)
    else:
        out = render_text(gaps, meta, path, args.tsc, as_of)
    if args.output:
        Path(args.output).write_text(out + "\n")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
