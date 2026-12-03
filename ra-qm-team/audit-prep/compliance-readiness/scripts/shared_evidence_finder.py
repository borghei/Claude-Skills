#!/usr/bin/env python3
"""
shared_evidence_finder.py — Identify controls shared across multiple compliance frameworks.

For specified frameworks, emit list of overlapping controls and the evidence
that satisfies multiple frameworks simultaneously. Output is a shared-control
catalog to guide GRC platform mapping or manual evidence organization.

The catalog below is this skill's own curated mapping (internal, not an official crosswalk).
Verify clause numbers against the current text of each standard before citing them to an auditor.

Stdlib only. Text or JSON.

Usage:
    python3 shared_evidence_finder.py --frameworks SOC2,ISO27001,NIST_CSF
    python3 shared_evidence_finder.py --frameworks SOC2,GDPR --format json

Exit codes: 0 shared controls found, 1 the frameworks share no catalogued control,
2 unusable input (unknown framework, fewer than two frameworks).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


# Shared-control catalog: control name → frameworks it satisfies + evidence type
SHARED_CONTROLS = {
    "info_security_policy_signed": {
        "frameworks": ["SOC2:CC1.1", "ISO27001:5.2", "NIST_CSF:GV.PO", "HIPAA:§164.308(a)(1)", "PCI_DSS:12.1"],
        "evidence_type": "Signed policy document with approval signatures",
        "cadence": "Annual review",
        "owner": "CISO / Information Security Manager",
    },
    "annual_risk_assessment": {
        "frameworks": ["SOC2:CC3.1", "ISO27001:6.1.2", "NIST_CSF:ID.RA", "HIPAA:§164.308(a)(1)", "GDPR:Art.35"],
        "evidence_type": "Risk assessment report; risk register",
        "cadence": "Annual",
        "owner": "Risk Manager / Compliance",
    },
    "access_review_quarterly": {
        "frameworks": ["SOC2:CC6.3", "ISO27001:A.5.18", "NIST_CSF:PR.AA-04", "HIPAA:§164.308(a)(4)", "PCI_DSS:7.2.4"],
        "evidence_type": "Quarterly access review records with sign-off",
        "cadence": "Quarterly",
        "owner": "IT Security",
    },
    "mfa_universal_production": {
        "frameworks": ["SOC2:CC6.1", "ISO27001:A.8.5", "NIST_CSF:PR.AA-02", "PCI_DSS:8.4", "DORA:Art.9"],
        "evidence_type": "IdP MFA enforcement screenshot + exception register",
        "cadence": "Continuous",
        "owner": "IT Security",
    },
    "encryption_at_rest_in_transit": {
        "frameworks": ["SOC2:CC6.7", "ISO27001:A.8.24", "NIST_CSF:PR.DS-01/02", "HIPAA:§164.312(a)(2)(iv)", "PCI_DSS:3.4/4.1", "GDPR:Art.32"],
        "evidence_type": "Encryption configuration evidence per system; KMS access logs",
        "cadence": "Continuous; annual review",
        "owner": "IT Security",
    },
    "vulnerability_scanning_with_remediation": {
        "frameworks": ["SOC2:CC7.1", "ISO27001:A.8.8", "NIST_CSF:ID.RA-01", "PCI_DSS:11.3"],
        "evidence_type": "Scan reports + remediation tracking",
        "cadence": "Monthly minimum; weekly preferred",
        "owner": "Security Operations",
    },
    "annual_pen_test": {
        "frameworks": ["SOC2:CC4.1", "ISO27001:A.5.7", "PCI_DSS:11.4"],
        "evidence_type": "Pen test report from qualified 3rd party",
        "cadence": "Annual",
        "owner": "Security",
    },
    "incident_response_runbook": {
        "frameworks": ["SOC2:CC7.3", "ISO27001:A.5.24", "NIST_CSF:RS.MA", "HIPAA:§164.308(a)(6)", "PCI_DSS:12.10", "GDPR:Art.33", "NIS2:Art.23"],
        "evidence_type": "IR runbook + past-period incident records",
        "cadence": "Quarterly review; per-incident records",
        "owner": "Security Operations / SRE",
    },
    "vendor_due_diligence_records": {
        "frameworks": ["SOC2:CC9.2", "ISO27001:A.5.19", "NIST_CSF:GV.SC-04", "HIPAA:§164.308(b)", "PCI_DSS:12.8", "DORA:Art.28", "GDPR:Art.28"],
        "evidence_type": "Vendor SOC 2 reports, DPAs, BAAs, qualification records",
        "cadence": "Annual per vendor",
        "owner": "Vendor Manager / Procurement",
    },
    "code_review_and_change_approval": {
        "frameworks": ["SOC2:CC8.1", "ISO27001:A.5.36/A.8.32", "NIST_CSF:PR.PS-06", "PCI_DSS:6.5"],
        "evidence_type": "PR records + production deploy approvals",
        "cadence": "Per change",
        "owner": "Engineering Lead",
    },
    "dr_test_results": {
        "frameworks": ["SOC2:A1.3", "ISO27001:A.5.30", "NIST_CSF:RC.RP", "HIPAA:§164.308(a)(7)", "NIS2:Art.21.2(c)", "DORA:Art.11"],
        "evidence_type": "Annual DR test report",
        "cadence": "Annual",
        "owner": "DR Coordinator / IT Ops",
    },
    "backup_restore_testing": {
        "frameworks": ["SOC2:A1.2", "ISO27001:A.8.13", "NIST_CSF:PR.DS-11", "HIPAA:§164.308(a)(7)(ii)(A)"],
        "evidence_type": "Quarterly restore test records",
        "cadence": "Quarterly",
        "owner": "IT Ops",
    },
    "security_awareness_training": {
        "frameworks": ["SOC2:CC1.4", "ISO27001:A.6.3", "NIST_CSF:PR.AT-01", "HIPAA:§164.308(a)(5)", "PCI_DSS:12.6", "NIS2:Art.21.2(g)", "DORA:Art.13", "GDPR:Art.39"],
        "evidence_type": "Training completion records (annual)",
        "cadence": "Annual",
        "owner": "HR + Security",
    },
    "background_checks": {
        "frameworks": ["SOC2:CC1.1", "ISO27001:A.6.1"],
        "evidence_type": "Background check records per hire",
        "cadence": "Per hire",
        "owner": "HR",
    },
    "management_review_annual": {
        "frameworks": ["SOC2:CC1.2", "ISO27001:9.3", "ISO42001:9.3"],
        "evidence_type": "Annual management review minutes + actions",
        "cadence": "Annual",
        "owner": "Compliance / Quality",
    },
    "internal_audit": {
        "frameworks": ["SOC2:CC4.1", "ISO27001:9.2", "ISO42001:9.2"],
        "evidence_type": "Internal audit reports + finding closures",
        "cadence": "Annual",
        "owner": "Internal Audit",
    },
}


def catalog_frameworks() -> list[str]:
    names = set()
    for info in SHARED_CONTROLS.values():
        for e in info["frameworks"]:
            names.add(e.split(":", 1)[0])
    return sorted(names)


def find_shared_controls(target_frameworks: list[str]) -> dict:
    shared = []
    fully = 0
    by_owner: dict[str, int] = {}
    for name, info in SHARED_CONTROLS.items():
        hits = []
        for fw in target_frameworks:
            for entry in info["frameworks"]:
                if entry.split(":", 1)[0] == fw:
                    hits.append(entry)
                    break
        if len(hits) >= 2:
            shared.append({"control": name, "frameworks_satisfied": hits, "evidence_type": info["evidence_type"],
                           "cadence": info["cadence"], "owner": info["owner"], "framework_count": len(hits)})
            fully += len(hits) == len(target_frameworks)
            by_owner[info["owner"]] = by_owner.get(info["owner"], 0) + 1
    shared.sort(key=lambda x: (-x["framework_count"], x["control"]))
    return {"target_frameworks": target_frameworks, "total_shared_controls": len(shared),
            "fully_shared_controls_count": fully, "shared_controls": shared, "summary_by_owner": by_owner,
            "next_actions": [f"Collect `{s['control']}` once ({s['evidence_type']}; {s['cadence']}) and tag it to {', '.join(s['frameworks_satisfied'])}"
                             for s in shared[:3]]}


def render_text(r: dict) -> str:
    if not r["shared_controls"]:
        return f"NO OVERLAP: the catalog has no control shared by two or more of {', '.join(r['target_frameworks'])}"
    out = [f"FOUND {r['total_shared_controls']} shared controls ({r['fully_shared_controls_count']} cover all of {', '.join(r['target_frameworks'])})", "",
           "# Shared-Control Catalog", "", "| Control | Frameworks satisfied | Evidence | Cadence | Owner |", "|---|---|---|---|---|"]
    for sc in r["shared_controls"]:
        out.append(f"| {sc['control']} | {', '.join(sc['frameworks_satisfied'])} | {sc['evidence_type']} | {sc['cadence']} | {sc['owner']} |")
    out += ["", "## Workload by owner", "", "| Owner | Shared controls |", "|---|---|"]
    for owner, n in sorted(r["summary_by_owner"].items(), key=lambda x: (-x[1], x[0])):
        out.append(f"| {owner} | {n} |")
    out += ["", "## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Find shared controls across compliance frameworks",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--frameworks", required=True, help="Comma-separated, two or more of: " + ", ".join(catalog_frameworks()))
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="Write output to this file")
    args = ap.parse_args()
    fws = list(dict.fromkeys(f.strip() for f in args.frameworks.split(",") if f.strip()))
    known = catalog_frameworks()
    unknown = [f for f in fws if f not in known]
    if unknown or len(fws) < 2:
        why = f"unknown framework {', '.join(unknown)}" if unknown else "give at least two frameworks"
        print(f"error: {why}; known: {', '.join(known)}", file=sys.stderr)
        return 2
    r = find_shared_controls(fws)
    out = json.dumps(r, indent=2) if (args.format == "json" or args.json) else render_text(r)
    if args.output:
        try:
            Path(args.output).write_text(out)
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if r["shared_controls"] else 1


if __name__ == "__main__":
    sys.exit(main())
