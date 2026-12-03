#!/usr/bin/env python3
"""
data_governance_audit.py — Audit a data governance program against a
DAMA-DMBOK-aligned control catalog.

Reads a JSON describing the current governance state, evaluates 29 controls
across 6 areas (governance, architecture, quality, security, privacy,
operations), assigns pass/partial/fail per control and emits a remediation
plan with owners and due dates.

Controls missing from the input are reported as "not assessed" and are never
scored as failures or passes. A "pass" with no evidence string is flagged as
unevidenced. The control catalog is an internal, DAMA-DMBOK-aligned rubric,
not a certification standard; the score is a heuristic over what was supplied.

Stdlib only.

Usage:
    python3 data_governance_audit.py governance_state.json
    python3 data_governance_audit.py --input governance_state.json --format json
    python3 data_governance_audit.py --list-controls

Exit codes: 0 every control assessed and passing with evidence, 1 findings,
2 unusable input (empty, wrong shape, no recognized control ids).

Input schema (flat dict of control_id -> boolean or string):
{
  "as_of": "2026-05-27",
  "scope": "Acme Group — global data org",
  "auditor": "Internal audit",
  "controls": {
      "GOV-01-policy-published": true,
      "GOV-02-council-active": true,
      "GOV-03-working-group-active": true,
      ...
  },
  "evidence": {
      "GOV-01-policy-published": "link to policy v2.3 dated 2026-04-10"
  },
  "owners": {
      "GOV-01-policy-published": "CDO"
  }
}
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any


@dataclass
class Control:
    control_id: str
    area: str
    title: str
    description: str
    weight: int = 1
    default_owner: str = "Data governance lead"
    remediation_days: int = 60


CONTROL_CATALOG: list[Control] = [
    # GOVERNANCE
    Control("GOV-01-policy-published", "governance", "Data governance policy published and signed",
            "A signed policy exists and is communicated to all employees.", weight=2,
            default_owner="CDO", remediation_days=45),
    Control("GOV-02-council-active", "governance", "Data council meets at least quarterly",
            "Executive council with documented agenda, decisions, and attendance.", weight=2,
            default_owner="CDO"),
    Control("GOV-03-working-group-active", "governance", "Governance working group meets at least monthly",
            "Technical working group with stewards, platform, privacy, security.", weight=1,
            default_owner="Head of data governance"),
    Control("GOV-04-roles-published", "governance", "Owners, stewards, custodians documented",
            "RACI per critical domain; ownership coverage ≥80% of in-scope domains.", weight=2,
            default_owner="Head of data governance"),
    Control("GOV-05-classification-scheme", "governance", "Classification scheme published and wired to access",
            "4-tier (or equivalent) scheme; classification drives access controls.", weight=2,
            default_owner="CISO + CDO"),
    Control("GOV-06-internal-audit-quarterly", "governance", "Internal audit runs at least quarterly",
            "Findings logged with owner and due date; resolution tracked.", weight=2,
            default_owner="Internal audit"),
    # ARCHITECTURE / METADATA
    Control("ARC-01-catalog-coverage", "architecture", "Catalog covers top 50 datasets",
            "Catalog certified for ≥50 datasets with owner, classification, lineage.", weight=2,
            default_owner="Head of data platform"),
    Control("ARC-02-lineage-critical", "architecture", "Lineage exists on critical datasets",
            "Column-level or dataset-level lineage on top critical datasets.", weight=1,
            default_owner="Head of data platform"),
    Control("ARC-03-reference-data", "architecture", "Reference data managed as code",
            "Country codes, currency, units, and equivalent maintained in versioned repo.", weight=1,
            default_owner="Head of data platform"),
    Control("ARC-04-master-data", "architecture", "MDM for customer or product (if needed)",
            "If MDM was identified as needed, an MDM process is operational.", weight=1,
            default_owner="Head of data governance"),
    # QUALITY
    Control("QUA-01-critical-slas", "quality", "Critical datasets have published SLAs",
            "SLA includes freshness, completeness, accuracy, owner, on-call.", weight=2,
            default_owner="Head of data governance"),
    Control("QUA-02-sla-hit-rate", "quality", "Critical-dataset SLA hit rate ≥95%",
            "Rolling 90-day hit rate.", weight=2,
            default_owner="Head of data platform"),
    Control("QUA-03-automated-tests", "quality", "Quality tests automated in pipelines",
            "Tests run in CI / orchestrator; failures fail the run.", weight=2,
            default_owner="Head of data platform"),
    Control("QUA-04-incident-runbook", "quality", "Data incident runbook exists and is tested",
            "Runbook + at least one annual tabletop.", weight=2,
            default_owner="Head of data platform"),
    Control("QUA-05-postmortems", "quality", "Postmortems completed within 5 business days",
            "Action items tracked to closure.", weight=1,
            default_owner="Head of data platform"),
    # SECURITY
    Control("SEC-01-access-rbac", "security", "RBAC enforced for analytic platforms",
            "Roles tied to job function; reviewed at least annually.", weight=2,
            default_owner="CISO + CDO"),
    Control("SEC-02-abac-sensitive", "security", "ABAC for restricted data",
            "Row/column policies enforced for restricted scope.", weight=2,
            default_owner="CISO + CDO"),
    Control("SEC-03-access-logging", "security", "Access to restricted data is logged",
            "Audit logs centralized; anomaly alerts active.", weight=2,
            default_owner="CISO"),
    Control("SEC-04-jit-elevation", "security", "Just-in-time elevation supported",
            "Time-bound elevation with auto-expiry.", weight=1,
            default_owner="CISO"),
    Control("SEC-05-encryption", "security", "Encryption at rest and in transit",
            "Keys managed; rotation policy in effect.", weight=2,
            default_owner="CISO"),
    # PRIVACY
    Control("PRI-01-dsar-process", "privacy", "DSAR fulfillment automated",
            "Subject access requests fulfilled within statutory window (≤30 days for GDPR).",
            weight=2, default_owner="DPO / Privacy"),
    Control("PRI-02-retention", "privacy", "Retention policies enforced automatically",
            "Deletion on schedule; verifiable.", weight=2,
            default_owner="DPO / Privacy"),
    Control("PRI-03-consent", "privacy", "Consent records durable and queryable",
            "Consent records linked to processing activities.", weight=2,
            default_owner="DPO / Privacy"),
    Control("PRI-04-cross-border", "privacy", "Cross-border transfer posture documented",
            "SCCs / adequacy / residency choices documented and enforced.", weight=1,
            default_owner="DPO / Privacy"),
    Control("PRI-05-dpia", "privacy", "DPIAs completed for high-risk processing",
            "DPIA register exists; high-risk activities have DPIAs.", weight=1,
            default_owner="DPO / Privacy"),
    # OPERATIONS
    Control("OPS-01-change-mgmt", "operations", "Change management for production pipelines",
            "Schema and contract changes go through review with consumer notice ≥14 days.",
            weight=2, default_owner="Head of data platform"),
    Control("OPS-02-cost-attribution", "operations", "Cost attributed per data product",
            "Spend allocated to owning team / domain.", weight=1,
            default_owner="Head of data platform"),
    Control("OPS-03-on-call", "operations", "On-call rotation for critical pipelines",
            "Documented escalation path; pager configured.", weight=2,
            default_owner="Head of data platform"),
    Control("OPS-04-vendor-mgmt", "operations", "Third-party data vendor reviews documented",
            "Active vendor list reviewed annually; DPAs in place.", weight=1,
            default_owner="DPO / Privacy + procurement"),
]


VALID = {"pass": "pass", "compliant": "pass", "true": "pass", "yes": "pass",
         "partial": "partial", "in-progress": "partial", "in_progress": "partial", "remediation": "partial",
         "fail": "fail", "non-compliant": "fail", "false": "fail", "no": "fail"}


class InputError(Exception):
    pass


def evaluate_status(control_id: str, value: Any) -> str:
    if isinstance(value, bool):
        return "pass" if value else "fail"
    if isinstance(value, str) and value.strip().lower() in VALID:
        return VALID[value.strip().lower()]
    raise InputError(f"controls.{control_id} must be true/false or pass|partial|fail, got {json.dumps(value)}")


def audit(state: dict[str, Any]) -> dict[str, Any]:
    controls_state = state.get("controls")
    if not isinstance(controls_state, dict) or not controls_state:
        raise InputError("missing or empty 'controls' object (map of control id to true/false/pass/partial/fail; see --list-controls)")
    evidence = state.get("evidence") or {}
    owners = state.get("owners") or {}
    if not isinstance(evidence, dict) or not isinstance(owners, dict):
        raise InputError("'evidence' and 'owners' must be objects keyed by control id")
    ids = {c.control_id for c in CONTROL_CATALOG}
    unknown = sorted(k for k in controls_state if k not in ids)
    if len(unknown) == len(controls_state):
        raise InputError("no recognized control ids; first unknown: " + unknown[0] + " (run --list-controls)")

    base = None
    if state.get("as_of"):
        try:
            base = date.fromisoformat(str(state["as_of"]))
        except ValueError:
            raise InputError(f"as_of must be YYYY-MM-DD, got {json.dumps(state['as_of'])}")

    results, remediation, not_assessed, unevidenced = [], [], [], []
    area = {}
    max_w = earned_w = 0.0
    for c in CONTROL_CATALOG:
        owner = owners.get(c.control_id, c.default_owner)
        if c.control_id not in controls_state:
            not_assessed.append(c.control_id)
            results.append({"control_id": c.control_id, "area": c.area, "title": c.title,
                            "status": "not assessed", "owner": owner, "evidence": ""})
            area.setdefault(c.area, {"max": 0, "earned": 0.0, "pass": 0, "partial": 0, "fail": 0, "not_assessed": 0})["not_assessed"] += 1
            continue
        status = evaluate_status(c.control_id, controls_state[c.control_id])
        ev = str(evidence.get(c.control_id, "") or "").strip()
        earned = c.weight if status == "pass" else (c.weight * 0.5 if status == "partial" else 0)
        max_w += c.weight
        earned_w += earned
        a = area.setdefault(c.area, {"max": 0, "earned": 0.0, "pass": 0, "partial": 0, "fail": 0, "not_assessed": 0})
        a["max"] += c.weight
        a["earned"] += earned
        a[status] += 1
        results.append({"control_id": c.control_id, "area": c.area, "title": c.title, "requirement": c.description,
                        "status": status, "weight": c.weight, "evidence": ev, "owner": owner})
        if status == "pass" and not ev:
            unevidenced.append(c.control_id)
        if status != "pass":
            days = c.remediation_days
            due = (base + timedelta(days=days)).isoformat() if base else f"within {days} days of audit"
            remediation.append({
                "control_id": c.control_id, "area": c.area,
                "finding": f"{c.control_id} reported {json.dumps(controls_state[c.control_id])}; requirement: {c.description}",
                "fix": f"bring '{c.title}' to pass and record evidence under evidence.{c.control_id}",
                "current_status": status, "owner": owner, "target_due": due,
                "priority": "high" if status == "fail" and c.weight >= 2 else "medium"})
    for cid in unevidenced:
        r = next(x for x in results if x["control_id"] == cid)
        remediation.append({
            "control_id": cid, "area": r["area"],
            "finding": f"{cid} is marked pass with no evidence string",
            "fix": f"add evidence.{cid}: a link or document id with a date (an auditor will ask for it)",
            "current_status": "unevidenced", "owner": r["owner"],
            "target_due": "before the next audit", "priority": "medium"})
    for cid in not_assessed:
        r = next(x for x in results if x["control_id"] == cid)
        remediation.append({
            "control_id": cid, "area": r["area"], "finding": f"{cid} was not in the input",
            "fix": f"assess it and add controls.{cid}: true|false|\"partial\"",
            "current_status": "not assessed", "owner": r["owner"],
            "target_due": "before the score is relied on", "priority": "medium"})

    assessed = len(CONTROL_CATALOG) - len(not_assessed)
    score = round(earned_w / max_w * 100) if max_w else None
    withheld = assessed < len(CONTROL_CATALOG) / 2
    area_scores = {k: (round(v["earned"] / v["max"] * 100) if v["max"] else None) for k, v in area.items()}
    order = {"high": 0, "medium": 1}
    remediation.sort(key=lambda r: (order[r["priority"]], r["control_id"]))
    return {
        "as_of": state.get("as_of", ""), "scope": state.get("scope", ""), "auditor": state.get("auditor", ""),
        "read": {"controls_in_catalog": len(CONTROL_CATALOG), "controls_assessed": assessed,
                 "not_assessed": not_assessed, "unrecognized_ids": unknown, "passes_without_evidence": unevidenced},
        "overall_score": None if withheld else score,
        "score_basis": ("withheld: fewer than half the controls were assessed" if withheld else
                        f"weighted pass/partial/fail over {assessed} assessed control(s); internal heuristic"),
        "area_scores": area_scores, "area_breakdown": area, "controls": results,
        "remediation_plan": remediation,
        "next_actions": [f"{r['control_id']}: {r['fix']}" for r in remediation[:3]],
        "verdict": f"FIX {len(remediation)} finding(s)" if remediation else "PASS",
    }


def render_text(rep: dict[str, Any]) -> str:
    rd = rep["read"]
    L = [f"# Data governance audit - {rep['scope'] or '(no scope given)'}",
         f"as of {rep['as_of'] or 'not given'} | auditor: {rep['auditor'] or 'not given'}",
         f"Read: {rd['controls_assessed']}/{rd['controls_in_catalog']} controls assessed."]
    if rd["unrecognized_ids"]:
        L.append("Ignored unrecognized control ids: " + ", ".join(rd["unrecognized_ids"]))
    sc = f"{rep['overall_score']}/100" if rep["overall_score"] is not None else "not shown"
    L += [f"Score: {sc} ({rep['score_basis']})", "",
          "| Area | Score | Pass | Partial | Fail | Not assessed |", "|---|---|---|---|---|---|"]
    for k, v in rep["area_breakdown"].items():
        s = rep["area_scores"][k]
        L.append(f"| {k} | {'-' if s is None else str(s) + '/100'} | {v['pass']} | {v['partial']} | {v['fail']} | {v['not_assessed']} |")
    if rep["remediation_plan"]:
        L += ["", "## Findings and fixes", "| Priority | Owner | Due | Finding | Fix |", "|---|---|---|---|---|"]
        for r in rep["remediation_plan"]:
            L.append(f"| {r['priority']} | {r['owner']} | {r['target_due']} | {r['finding']} | {r['fix']} |")
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    L += ["", rep["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit a data governance program against 29 DAMA-DMBOK-aligned controls (stdlib only).",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report here instead of stdout")
    p.add_argument("--list-controls", action="store_true", help="print every control id and exit")
    a = p.parse_args()
    if a.list_controls:
        for c in CONTROL_CATALOG:
            print(f"{c.control_id}  [{c.area}, weight {c.weight}]  {c.title}")
        return 0
    src = a.input_opt or a.input
    if not src:
        print("error: no input file given (pass a path, --input PATH or - for stdin)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        state = json.loads(text)
        if not isinstance(state, dict):
            raise InputError(f"top level must be a JSON object, got {type(state).__name__}")
        rep = audit(state)
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(rep, indent=2) if (a.json or a.format == "json") else render_text(rep)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if rep["remediation_plan"] else 0


if __name__ == "__main__":
    sys.exit(main())
