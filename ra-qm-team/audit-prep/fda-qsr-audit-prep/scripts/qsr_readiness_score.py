#!/usr/bin/env python3
"""
qsr_readiness_score.py — Score FDA QSR / QMSR audit readiness per Subpart.

Reads a controls YAML (subparts -> item: true/false); reports per-subpart score,
the missing items with a fix each, and a sprint length (internal heuristic).

Stdlib only. Text or JSON.

Usage:
    python3 qsr_readiness_score.py qsr-controls.yaml
    python3 qsr_readiness_score.py --config qsr-controls.yaml --format json

Exit codes: 0 every reported item is in place, 1 gaps found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def parse_yaml(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    result, _ = _parse_block(lines, 0, 0)
    return result if isinstance(result, dict) else {}


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    first_indent = lines[idx][0]
    if first_indent < indent:
        return None, idx
    first_line = lines[idx][1]
    if first_line.startswith("- "):
        return _parse_seq(lines, idx, first_indent)
    return _parse_map(lines, idx, first_indent)


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            idx += 1
            continue
        if ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        if rest:
            out[key] = _scalar(rest)
            idx += 1
        else:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out[key] = value if value is not None else {}
            else:
                out[key] = {}
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest:
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _parse_map(synth, 0, indent + 2)
            out.append(value)
            idx = j
        else:
            out.append(_scalar(rest))
            idx += 1
    return out, idx


def _scalar(s: str):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    if s.lower() in ("null", "~", ""):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


QSR_CHECKLIST = {
    "Subpart_B_Management_Responsibility": {
        "quality_policy_signed": 20,
        "quality_objectives_measurable": 15,
        "annual_management_review": 25,
        "management_representative_appointed": 15,
        "internal_audit_schedule_followed": 25,
    },
    "Subpart_C_Design_Controls": {
        "design_planning_per_project": 15,
        "design_inputs_documented": 15,
        "design_outputs_traceable": 10,
        "design_reviews_at_stages": 15,
        "design_verification_documented": 10,
        "design_validation_documented": 10,
        "design_transfer_controlled": 10,
        "design_changes_controlled": 5,
        "dhf_complete_per_device": 10,
    },
    "Subpart_D_Document_Controls": {
        "document_approval_procedure": 30,
        "documents_approved_before_issue": 30,
        "obsolete_documents_removed": 20,
        "document_changes_controlled": 20,
    },
    "Subpart_E_Purchasing_Controls": {
        "supplier_qualification_process": 30,
        "per_supplier_records": 30,
        "supplier_agreements_signed": 20,
        "annual_supplier_evaluation": 20,
    },
    "Subpart_G_Production_Process_Controls": {
        "process_validation_complete": 30,
        "equipment_calibration_current": 25,
        "equipment_pm_current": 20,
        "environmental_monitoring": 25,
    },
    "Subpart_I_Nonconforming_Product": {
        "nonconforming_identification": 35,
        "disposition_documented": 35,
        "authority_matrix": 30,
    },
    "Subpart_J_CAPA": {
        "capa_log_current": 20,
        "rca_per_capa": 25,
        "corrective_action_completed": 20,
        "effectiveness_verification_per_capa": 25,
        "capa_trend_analysis": 10,
    },
    "Subpart_M_Records": {
        "dmr_per_device_complete": 30,
        "dhr_per_lot_complete": 30,
        "records_retention_policy": 20,
        "records_accessible_for_inspection": 20,
    },
    "MDR_Compliance": {
        "mdr_procedure_documented": 30,
        "reportable_events_identified": 30,
        "5_day_reporting_capability": 20,
        "30_day_reporting_capability": 20,
    },
    "Complaint_Handling": {
        "complaint_log_current": 25,
        "investigation_per_complaint": 25,
        "mdr_review_per_complaint": 25,
        "complaint_trend_analysis": 25,
    },
}



CITATIONS = {
    "Subpart_B_Management_Responsibility": "21 CFR 820.20",
    "Subpart_C_Design_Controls": "21 CFR 820.30",
    "Subpart_D_Document_Controls": "21 CFR 820.40",
    "Subpart_E_Purchasing_Controls": "21 CFR 820.50",
    "Subpart_G_Production_Process_Controls": "21 CFR 820.70-820.75",
    "Subpart_I_Nonconforming_Product": "21 CFR 820.90",
    "Subpart_J_CAPA": "21 CFR 820.100",
    "Subpart_M_Records": "21 CFR 820.180-820.198",
    "MDR_Compliance": "21 CFR Part 803",
    "Complaint_Handling": "21 CFR 820.198",
}
CRITICAL = ["Subpart_J_CAPA", "Subpart_C_Design_Controls", "Complaint_Handling", "MDR_Compliance"]
CRITICAL_BELOW = 60  # internal heuristic, not an FDA threshold


class InputError(Exception):
    pass


def _fix(subpart: str, item: str) -> str:
    return (f"Collect the evidence for '{item}' ({CITATIONS.get(subpart, '')}), file it where an "
            f"inspector can pull it, then set `{item}: true` under {subpart}.")


def assess(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict) or not isinstance(doc.get("subparts"), dict):
        raise InputError("no 'subparts:' mapping found; expected subparts -> <Subpart_name> -> item: true/false")
    data = doc["subparts"]
    known = [k for k in data if k in QSR_CHECKLIST]
    if not known:
        raise InputError("none of the subpart names are recognised (" + ", ".join(list(QSR_CHECKLIST)[:3]) + ", ...)")
    unknown = [k for k in data if k not in QSR_CHECKLIST]
    rows, gaps, notes = [], [], []
    for subpart, checklist in QSR_CHECKLIST.items():
        controls = data.get(subpart)
        if not isinstance(controls, dict) or not controls:
            rows.append({"subpart": subpart, "reported": False, "score": None, "missing_items": [], "not_reported_items": list(checklist)})
            continue
        earned, missing, unreported = 0, [], []
        for item, weight in checklist.items():
            v = controls.get(item)
            if isinstance(v, bool):
                if v:
                    earned += weight
                else:
                    missing.append(item)
                    gaps.append({"subpart": subpart, "item": item, "weight": weight, "citation": CITATIONS[subpart],
                                 "input": f"{item}: false", "fix": _fix(subpart, item)})
            elif item in controls:
                unreported.append(item)
                notes.append(f"{subpart}.{item}: value {v!r} is not true/false; not scored")
            else:
                unreported.append(item)
        total = sum(w for i, w in checklist.items() if i not in unreported)
        score = round(100 * earned / total) if total else None
        rows.append({"subpart": subpart, "reported": True, "score": score, "missing_items": missing, "not_reported_items": unreported})
    scored = [r["score"] for r in rows if r["score"] is not None]
    overall = round(sum(scored) / len(scored)) if scored else None
    not_reported = [r["subpart"] for r in rows if not r["reported"]]
    high_risk = [r["subpart"] for r in rows if r["subpart"] in CRITICAL and r["score"] is not None and r["score"] < CRITICAL_BELOW]
    if overall is None:
        raise InputError("no item in the file is a true/false value")
    if overall >= 90:
        weeks, why = 2, "mature; inspection-prep sprint"
    elif overall >= 75:
        weeks, why = 8, "moderate gaps"
    elif overall >= 60:
        weeks, why = 12, "significant gaps" + ("; CAPA/Design among them" if {"Subpart_J_CAPA", "Subpart_C_Design_Controls"} & set(high_risk) else "")
    else:
        weeks, why = None, "substantial gaps; multi-quarter remediation, discuss deferral with regulatory counsel"
    gaps.sort(key=lambda g: (g["subpart"] not in CRITICAL, -g["weight"], g["item"]))
    return {"rows": rows, "gaps": gaps, "overall": overall, "high_risk": high_risk, "not_reported": not_reported,
            "unknown_subparts": unknown, "notes": notes, "sprint_weeks": weeks,
            "sprint_basis": "internal heuristic (score bands 90/75/60), not FDA guidance: " + why,
            "next_actions": [f"{g['subpart']}: {g['item']} - {g['fix']}" for g in gaps[:3]]}


def verdict(r: dict[str, Any]) -> str:
    if r["gaps"]:
        return f"FIX {len(r['gaps'])} gaps (overall {r['overall']}/100 over {len(r['rows']) - len(r['not_reported'])} reported subparts)"
    return f"PASS: every reported item is in place (overall {r['overall']}/100)" + (
        f"; {len(r['not_reported'])} subparts not reported" if r["not_reported"] else "")


def render_text(r: dict[str, Any]) -> str:
    out = ["# QSR / QMSR Readiness", "", verdict(r), ""]
    sp = "defer / multi-quarter" if r["sprint_weeks"] is None else f"{r['sprint_weeks']} weeks"
    out += [f"Sprint: {sp} ({r['sprint_basis']})", ""]
    if r["high_risk"]:
        out += [f"High-risk (critical subpart below {CRITICAL_BELOW}): {', '.join(r['high_risk'])}", ""]
    out += ["| Subpart | Score | Missing |", "|---|---|---|"]
    for x in r["rows"]:
        out.append(f"| {x['subpart']} | " + (f"{x['score']}/100 | {len(x['missing_items'])}" if x["reported"] else "not reported | -") + " |")
    if r["unknown_subparts"]:
        out += ["", "Ignored (unrecognised subpart names): " + ", ".join(r["unknown_subparts"])]
    if r["notes"]:
        out += ["", "Not scored:"] + [f"- {n}" for n in r["notes"]]
    if r["gaps"]:
        out += ["", "## Gaps (critical subparts first, then largest weight)"]
        for g in r["gaps"]:
            out.append(f"- [ ] {g['subpart']} / `{g['input']}` (weight {g['weight']}, {g['citation']}). Fix: {g['fix']}")
        out += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Score FDA QSR/QMSR audit readiness from a controls YAML",
                                epilog="Exit codes: 0 clean, 1 gaps, 2 unusable input.")
    p.add_argument("input", nargs="?", help="QSR controls YAML")
    p.add_argument("--config", help="same as the positional input")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    path = args.config or args.input
    if not path:
        print("error: give a controls YAML file", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text(encoding="utf-8")
        r = assess(parse_yaml(text))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        out = json.dumps({"verdict": verdict(r), **r}, indent=2)
    else:
        out = render_text(r)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["gaps"] else 0


if __name__ == "__main__":
    sys.exit(main())
