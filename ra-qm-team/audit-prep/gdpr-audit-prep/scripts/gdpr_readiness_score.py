#!/usr/bin/env python3
"""
gdpr_readiness_score.py - Score GDPR audit readiness per area from a controls YAML.

Input is a YAML you fill in under `areas:` (area -> control -> true/false/n/a).
Controls you leave out are reported as "not reported", never scored as failed or passed.
This tool checks what you declare; it does not test processing, notices or security.

Exit codes: 0 every reported control is met and every control is reported,
            1 findings (controls not met or not reported),
            2 unusable input (missing/unreadable/empty file, no known area).

Stdlib only.

Usage:
    python3 gdpr_readiness_score.py gdpr-controls.yaml
    python3 gdpr_readiness_score.py --config gdpr-controls.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def parse_yaml(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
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




# area -> control -> (weight, GDPR reference, fix)
GDPR_CHECKLIST: dict[str, dict[str, tuple[int, str, str]]] = {
    "ROPA": {
        "ropa_exists": (25, "Art. 30", "Create a record of processing activities with one entry per activity (run ropa_completeness_checker.py on it)."),
        "ropa_current_within_12mo": (25, "Art. 30; internal 12-month review heuristic", "Review every entry and set last_updated to today's date; schedule a yearly review."),
        "all_processing_activities_documented": (20, "Art. 30(1)", "Interview each team for processing missing from the ROPA (HR, marketing, support, analytics) and add entries."),
        "lawful_basis_per_activity": (15, "Art. 6", "Add one of the six Art. 6 bases to every ROPA entry."),
        "special_category_data_flagged": (15, "Art. 9", "Flag entries with health, biometric, political, religious or similar data and record the Art. 9(2) condition."),
    },
    "Privacy_Notices": {
        "notice_published": (20, "Art. 13/14", "Publish a privacy notice at a stable URL linked from every data-collection point."),
        "all_required_information_included": (30, "Art. 13(1)-(2)", "Check the notice against Art. 13: controller identity, DPO contact, purposes and bases, recipients, transfers, retention, rights, complaint right."),
        "easily_accessible_no_dark_patterns": (20, "Art. 12(1)", "Make the notice reachable in one click, in plain language, without consent-nudging UI."),
        "translations_for_member_states": (15, "Art. 12(1) (intelligible to the data subject)", "Translate the notice into the language of each member state you target."),
        "current_within_12mo": (15, "Art. 13; internal 12-month heuristic", "Re-read the notice against current processing and put a revision date on it."),
    },
    "Data_Subject_Rights": {
        "process_documented": (25, "Art. 12, 15-22", "Write a procedure covering access, rectification, erasure, restriction, portability and objection, with an owner."),
        "one_month_response_tracking": (25, "Art. 12(3)", "Log received-date and due-date (one month) for every request in a tracker."),
        "identity_verification_method": (20, "Art. 12(6)", "Define how requesters are verified, proportionate to the data held."),
        "request_records_maintained": (30, "Art. 5(2) accountability", "Keep a register of the last 12 months of requests and responses."),
    },
    "DPIA": {
        "high_risk_processing_identified": (25, "Art. 35(1), 35(3)", "List processing that is large-scale, profiling, special-category or systematic monitoring."),
        "dpia_conducted_per_high_risk": (30, "Art. 35", "Carry out a DPIA for each listed activity (see ra-qm-team/gdpr-dsgvo-expert)."),
        "dpo_consulted_per_dpia": (20, "Art. 35(2)", "Record the DPO's advice in each DPIA."),
        "mitigations_implemented": (25, "Art. 35(7)(d)", "Track each DPIA mitigation to done, with owner and date."),
    },
    "DPA_Vendor_Agreements": {
        "dpa_with_all_processors": (35, "Art. 28(3)", "Sign a data processing agreement with every processor; list the gaps from your vendor register."),
        "article_28_required_clauses": (25, "Art. 28(3)(a)-(h)", "Check each agreement for instructions-only processing, confidentiality, security, sub-processor terms, assistance, deletion/return, audit rights."),
        "sub_processor_list_current": (20, "Art. 28(2), 28(4)", "Collect a current sub-processor list from each processor."),
        "annual_dpa_review": (20, "Internal 12-month heuristic", "Put a yearly agreement review in the compliance calendar."),
    },
    "Security_Article_32": {
        "encryption_at_rest_in_transit": (20, "Art. 32(1)(a)", "Enable TLS for transport and encryption at rest for stores holding personal data."),
        "access_controls": (20, "Art. 32(1)(b)", "Apply least-privilege roles and quarterly access reviews."),
        "backup_with_restore_testing": (20, "Art. 32(1)(c)", "Run and document a restore test."),
        "regular_security_testing": (20, "Art. 32(1)(d)", "Schedule penetration tests or vulnerability scans and keep the reports."),
        "annual_review_of_measures": (20, "Art. 32; internal 12-month heuristic", "Document a yearly review of technical and organisational measures."),
    },
    "Breach_Notification": {
        "breach_response_process": (30, "Art. 33", "Write a breach response procedure with roles and a decision tree."),
        "72_hour_notification_capability": (30, "Art. 33(1)", "Name who files with the authority and rehearse reaching them within 72 hours of awareness."),
        "breach_register": (20, "Art. 33(5)", "Keep a register of all breaches, including those not notified, with reasoning."),
        "subject_notification_capability": (20, "Art. 34", "Prepare a template and channel for notifying affected individuals of high-risk breaches."),
    },
    "International_Transfers": {
        "mechanism_per_transfer": (30, "Chapter V (Art. 44-49)", "Record an adequacy decision, SCCs or BCRs for each transfer."),
        "scc_2021_version": (25, "Commission Decision (EU) 2021/914", "Replace pre-2021 SCCs with the 2021 clauses."),
        "tia_for_us_transfers": (25, "CJEU C-311/18 (Schrems II), 2020", "Complete a transfer impact assessment for each transfer to a non-adequate country."),
        "supplementary_measures_documented": (20, "EDPB Recommendations 01/2020", "Document supplementary measures (encryption, pseudonymisation) per transfer."),
    },
    "Consent": {
        "freely_given_no_bundling": (25, "Art. 7(4); Recital 43", "Unbundle consent from service access and from other purposes."),
        "specific_per_purpose": (25, "Art. 6(1)(a); Recital 32", "Offer a separate choice per purpose."),
        "unambiguous_affirmative_action": (25, "Art. 4(11); Recital 32", "Remove pre-ticked boxes and implied consent."),
        "withdrawable_easily": (25, "Art. 7(3)", "Make withdrawal as easy as giving consent, one click from the same place."),
    },
    "DPO": {
        "dpo_appointed_if_required": (50, "Art. 37", "Appoint a DPO if you are a public body or do large-scale monitoring or special-category processing; mark n/a if not required."),
        "dpo_contact_published": (25, "Art. 37(7)", "Publish the DPO contact and notify the supervisory authority."),
        "dpo_consulted_on_high_risk": (25, "Art. 38(1)", "Log DPO involvement in each high-risk decision."),
    },
}

# Heuristic, not a regulator threshold: maps average readiness to a sprint length from SKILL.md.
SPRINT_BANDS = [(90, 4), (75, 8), (60, 12)]


def _truthy(v: Any) -> bool | None:
    """True/False for a declared answer, None for n/a. Raises ValueError on anything else."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("n/a", "na", "not_applicable", "not applicable"):
        return None
    raise ValueError(repr(v))


def evaluate(doc: dict[str, Any]) -> dict[str, Any]:
    areas_data = doc.get("areas")
    if not isinstance(areas_data, dict):
        raise ValueError("expected a top-level 'areas:' mapping")
    known = [a for a in GDPR_CHECKLIST if isinstance(areas_data.get(a), dict)]
    if not known:
        raise ValueError("no known area under 'areas:' (expected e.g. ROPA, Privacy_Notices, DPO)")
    findings: list[dict[str, str]] = []
    areas: list[dict[str, Any]] = []
    unknown = [str(k) for k in areas_data if k not in GDPR_CHECKLIST]
    for area, checklist in GDPR_CHECKLIST.items():
        data = areas_data.get(area)
        if not isinstance(data, dict):
            areas.append({"area": area, "score": None, "met": 0, "failed": 0, "not_reported": len(checklist)})
            findings.append({"area": area, "control": "(whole area)", "status": "not reported",
                             "quote": f"areas.{area}: <absent>", "rule": "area not covered by the input",
                             "fix": f"Add an '{area}:' block under areas: with one true/false per control ({', '.join(checklist)})."})
            continue
        earned = total = met = failed = missing = 0
        for ctrl, (weight, ref, fix) in checklist.items():
            if ctrl not in data:
                missing += 1
                findings.append({"area": area, "control": ctrl, "status": "not reported",
                                 "quote": f"areas.{area}.{ctrl}: <absent>", "rule": ref,
                                 "fix": f"Declare {ctrl}: true or false. {fix}"})
                continue
            try:
                val = _truthy(data[ctrl])
            except ValueError:
                missing += 1
                findings.append({"area": area, "control": ctrl, "status": "invalid value",
                                 "quote": f"areas.{area}.{ctrl}: {data[ctrl]!r}", "rule": ref,
                                 "fix": f"Use true, false or n/a for {ctrl}."})
                continue
            if val is None:
                continue
            total += weight
            if val:
                earned += weight
                met += 1
            else:
                failed += 1
                findings.append({"area": area, "control": ctrl, "status": "not met",
                                 "quote": f"areas.{area}.{ctrl}: false", "rule": f"{ref} (weight {weight}/100)",
                                 "fix": fix})
        score = round(100 * earned / total) if total else None
        areas.append({"area": area, "score": score, "met": met, "failed": failed, "not_reported": missing})
    scored = [a["score"] for a in areas if a["score"] is not None]
    reported_all = all(a["not_reported"] == 0 for a in areas)
    overall = round(sum(scored) / len(scored)) if scored else None
    weeks, reason = None, "No area could be scored."
    if overall is not None:
        weeks = next((w for t, w in SPRINT_BANDS if overall >= t), 0)
        reason = {4: "Strong readiness: 4-week sprint", 8: "Moderate gaps: 8-week sprint",
                  12: "Significant gaps: 12-week sprint or defer the audit",
                  0: "Substantial gaps: defer the audit; multi-quarter remediation"}[weeks]
        reason += " (heuristic bands 90/75/60, not a regulator threshold)"
        if not reported_all:
            reason += f"; based on {len(scored)} of {len(GDPR_CHECKLIST)} areas with answers, so treat as provisional"
    findings.sort(key=lambda f: (f["status"] != "not met", -int(re.search(r"weight (\d+)", f["rule"]).group(1)) if "weight" in f["rule"] else 0))
    top = [f"{f['area']}.{f['control']}: {f['fix']}" for f in findings[:3]]
    return {"overall_score": overall, "areas_scored": len(scored), "areas_total": len(GDPR_CHECKLIST),
            "recommended_sprint_weeks": weeks, "sprint_reasoning": reason,
            "area_scores": areas, "findings": findings, "unknown_areas_ignored": unknown,
            "next_actions": top}


def verdict(r: dict[str, Any]) -> str:
    n = len(r["findings"])
    if n == 0:
        return f"PASS: all controls reported and met (overall {r['overall_score']}/100)"
    return f"FIX {n} issue{'s' if n != 1 else ''}: overall {r['overall_score']}/100 on {r['areas_scored']}/{r['areas_total']} areas" \
        if r["overall_score"] is not None else f"FIX {n} issues: nothing scorable"


def render_text(r: dict[str, Any], source: str) -> str:
    out = ["# GDPR Readiness", "", f"_Read: {source}; {r['areas_scored']}/{r['areas_total']} areas had answers_", "",
           f"**Verdict**: {verdict(r)}", f"**Sprint**: {r['sprint_reasoning']}", ""]
    out += ["| Area | Score | Met | Not met | Not reported |", "|---|---|---|---|---|"]
    for a in r["area_scores"]:
        s = "n/a" if a["score"] is None else f"{a['score']}/100"
        out.append(f"| {a['area']} | {s} | {a['met']} | {a['failed']} | {a['not_reported']} |")
    out.append("")
    if r["unknown_areas_ignored"]:
        out += [f"Ignored unknown areas: {', '.join(r['unknown_areas_ignored'])}", ""]
    if r["findings"]:
        out += ["## Findings", ""]
        for f in r["findings"]:
            out += [f"- **{f['area']} / {f['control']}** ({f['status']}): `{f['quote']}`", f"  - Rule: {f['rule']}", f"  - Fix: {f['fix']}"]
        out += ["", "## Next actions", ""] + [f"{i}. {t}" for i, t in enumerate(r["next_actions"], 1)]
    out += ["", verdict(r)]
    return "\n".join(out)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Score GDPR audit readiness from a controls YAML",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="GDPR controls YAML")
    p.add_argument("--config", dest="config", help="GDPR controls YAML (same as the positional argument)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.config or args.input
    if not path:
        print("error: give a controls YAML file (positional or --config)", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    if not text.strip():
        print(f"error: {path} is empty", file=sys.stderr)
        return 2
    try:
        r = evaluate(parse_yaml(text))
    except ValueError as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        out = json.dumps({**r, "verdict": verdict(r), "source": path}, indent=2)
    else:
        out = render_text(r, path)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
