#!/usr/bin/env python3
"""
ai_impact_assessment_checker.py - Check an AI Impact Assessment (AIIA) is complete
per ISO 42001 Annex A.5.

Reads an AIIA YAML (system_name + sections -> item: value). An item counts only if
it has real content: empty values and placeholders (TBD, TODO, N/A, none, ?) are
reported as open. Also checks the next review date.

Exit codes: 0 complete and current; 1 open items or review-date problems;
2 unusable input (missing/empty/no 'sections' mapping/none of the known sections).

Usage:
    python3 scripts/ai_impact_assessment_checker.py assets/sample_aiia.yaml
    python3 scripts/ai_impact_assessment_checker.py --aiia system-aiia.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from miniyaml import parse_yaml  # noqa: E402

# Required sections per ISO 42001 Annex A.5 plus common practice (internal checklist).
AIIA_SECTIONS = {
    "system_overview": ["system_name", "purpose", "intended_use", "deployment_context", "system_owner", "developer"],
    "stakeholder_identification": ["individuals_affected", "organizational_stakeholders",
                                   "societal_stakeholders", "stakeholder_engagement_record"],
    "potential_impacts": ["individual_impacts_identified", "societal_impacts_identified",
                          "environmental_impacts_identified", "positive_impacts", "negative_impacts",
                          "magnitude_assessment", "likelihood_assessment"],
    "risk_assessment": ["risks_identified", "risk_ratings", "risk_owners", "treatment_decisions",
                        "residual_risk_acceptance"],
    "mitigations": ["technical_mitigations", "organizational_mitigations", "mitigation_owners",
                    "mitigation_effectiveness_planned"],
    "human_oversight": ["oversight_role_defined", "intervention_mechanism", "stop_mechanism",
                        "explainability_mechanism"],
    "monitoring_plan": ["monitoring_metrics", "monitoring_frequency", "drift_detection", "incident_response_link"],
    "review_and_approval": ["reviewed_by_ai_governance", "approved_by_authorized_person",
                            "approval_date", "next_review_date"],
}
PLACEHOLDERS = {"tbd", "tbc", "todo", "n/a", "na", "none", "?", "-", "pending", "unknown", "false", "no"}


def has_content(v) -> bool:
    if v is None or v is False:
        return False
    if isinstance(v, str):
        return v.strip().lower() not in PLACEHOLDERS and bool(v.strip())
    if isinstance(v, (list, dict)):
        return bool(v)
    return True


def parse_date(v):
    if isinstance(v, date):
        return v
    try:
        return datetime.fromisoformat(str(v).strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None


def check(doc: dict, today: date) -> dict:
    sections = doc.get("sections")
    if not isinstance(sections, dict) or not sections:
        raise ValueError("no 'sections:' mapping found (expected sections -> item: value)")
    if not any(isinstance(sections.get(s), dict) and sections.get(s) for s in AIIA_SECTIONS):
        raise ValueError("none of the 8 known AIIA sections found: " + ", ".join(AIIA_SECTIONS))
    name = doc.get("system_name") or (sections.get("system_overview") or {}).get("system_name")
    findings, checks = [], []
    present_total = required_total = 0
    for sec, items in AIIA_SECTIONS.items():
        data = sections.get(sec)
        data = data if isinstance(data, dict) else {}
        missing = []
        for it in items:
            if has_content(data.get(it)):
                continue
            missing.append(it)
            shown = f"{it}: {data[it]!r}" if it in data else "(key absent)"
            findings.append({"section": sec, "item": it, "input": shown,
                             "rule": "item must have real content (not empty/TBD)",
                             "fix": f"Fill '{sec}.{it}' with the actual content (owner, value or document link)."})
        checks.append({"section": sec, "present": len(items) - len(missing), "required": len(items), "missing": missing})
        present_total += len(items) - len(missing)
        required_total += len(items)
    nr = (sections.get("review_and_approval") or {}).get("next_review_date") if isinstance(sections.get("review_and_approval"), dict) else None
    current = False
    if not has_content(nr):
        pass  # already an open item above
    else:
        d = parse_date(nr)
        if d is None:
            findings.append({"section": "review_and_approval", "item": "next_review_date", "input": f"next_review_date: {nr}",
                             "rule": "must be an ISO date (YYYY-MM-DD)", "fix": "Write the date as YYYY-MM-DD."})
        elif d < today:
            findings.append({"section": "review_and_approval", "item": "next_review_date", "input": f"next_review_date: {nr}",
                             "rule": f"review date must not be before today ({today.isoformat()})",
                             "fix": "Re-review the AIIA and set a future next_review_date."})
        else:
            current = True
    n = len(findings)
    return {"verdict": "PASS" if n == 0 else f"FIX {n} issues", "system_name": name or "(not stated)",
            "read": {"sections_total": len(AIIA_SECTIONS), "items_required": required_total, "items_filled": present_total},
            "completeness_pct": int(100 * present_total / required_total), "is_current": current,
            "sections": checks, "findings": findings,
            "next_actions": [f"{c['section']}: fill {', '.join(c['missing'][:3])}"
                             for c in sorted((c for c in checks if c["missing"]), key=lambda c: c["present"] / c["required"])[:3]]}


def render_text(r: dict) -> str:
    out = [f"# AIIA Completeness: {r['system_name']}", "",
           f"Read: {r['read']['items_filled']}/{r['read']['items_required']} items filled across "
           f"{r['read']['sections_total']} sections ({r['completeness_pct']}%). Review current: {'yes' if r['is_current'] else 'no'}.",
           "", "| Section | Filled |", "|---|---|"]
    out += [f"| {c['section']} | {c['present']}/{c['required']} |" for c in r["sections"]]
    if r["findings"]:
        out += ["", "## Findings"]
        out += [f"- {f['section']}: `{f['input']}` ({f['rule']}). Fix: {f['fix']}" for f in r["findings"]]
    if r["next_actions"]:
        out += ["", "## Next actions"] + [f"{i}. {x}" for i, x in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Check AI Impact Assessment completeness (ISO 42001 Annex A.5)")
    p.add_argument("input", nargs="?", help="AIIA YAML")
    p.add_argument("--aiia", help="same as the positional input")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    path = args.aiia or args.input
    if not path:
        print("error: give an AIIA YAML (positional or --aiia)", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text()
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    try:
        r = check(parse_yaml(text), date.today())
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
