#!/usr/bin/env python3
"""
dhf_completeness_checker.py — Validate Design History File (DHF) completeness
per 21 CFR 820.30.

Reads a DHF YAML (sections -> item: true/false); reports per-section completeness,
missing components with a fix each, and stale or invalid dates.

Stdlib only. Text or JSON.

Usage:
    python3 dhf_completeness_checker.py device-dhf.yaml
    python3 dhf_completeness_checker.py --dhf device-dhf.yaml --format json

Exit codes: 0 complete, 1 gaps found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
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


# Required DHF sections per 21 CFR 820.30
DHF_SECTIONS = {
    "design_plan": {
        "required": ["plan_document", "responsibilities_defined", "interfaces_identified"],
        "weight": 10,
    },
    "design_inputs": {
        "required": ["user_needs", "intended_use", "regulatory_requirements", "performance_requirements", "safety_requirements"],
        "weight": 15,
    },
    "design_outputs": {
        "required": ["specifications_documented", "outputs_traceable_to_inputs", "approved_for_release"],
        "weight": 15,
    },
    "design_reviews": {
        "required": ["preliminary_review", "intermediate_review", "final_review", "review_records_with_attendance"],
        "weight": 15,
    },
    "design_verification": {
        "required": ["verification_protocols", "verification_reports", "outputs_meet_inputs"],
        "weight": 15,
    },
    "design_validation": {
        "required": ["validation_protocols", "validation_reports", "intended_use_validated", "actual_or_simulated_use"],
        "weight": 15,
    },
    "design_transfer": {
        "required": ["transfer_procedures", "production_readiness", "transfer_acceptance"],
        "weight": 5,
    },
    "design_changes": {
        "required": ["change_control_process", "all_changes_documented", "changes_reviewed_and_approved"],
        "weight": 5,
    },
    "risk_management": {
        "required": ["iso_14971_risk_analysis", "risk_management_file_present", "risks_mitigated_or_accepted"],
        "weight": 5,
    },
}



STALE_DAYS = 365  # internal heuristic, not a regulatory limit


class InputError(Exception):
    pass


def _age_days(raw: Any) -> int:
    d = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - d).days


def assess(dhf: Any) -> dict[str, Any]:
    if not isinstance(dhf, dict) or not isinstance(dhf.get("sections"), dict):
        raise InputError("no 'sections:' mapping found; expected sections -> <design_section> -> item: true/false")
    data = dhf["sections"]
    if not any(k in DHF_SECTIONS for k in data):
        raise InputError("none of the section names are recognised (" + ", ".join(list(DHF_SECTIONS)[:3]) + ", ...)")
    rows, gaps, notes = [], [], []
    for name, spec in DHF_SECTIONS.items():
        sd = data.get(name)
        if not isinstance(sd, dict) or not sd:
            rows.append({"section": name, "reported": False, "score": None, "weight": spec["weight"], "missing_items": []})
            continue
        missing, unreported = [], []
        for item in spec["required"]:
            v = sd.get(item)
            if v is True:
                continue
            if v is False:
                missing.append(item)
                gaps.append({"section": name, "item": item, "weight": spec["weight"], "input": f"{item}: false",
                             "fix": f"Add the {item.replace('_', ' ')} record to the DHF ({name}, 21 CFR 820.30) and set `{item}: true`."})
            else:
                unreported.append(item)
                notes.append(f"{name}.{item}: " + ("not given" if v is None and item not in sd else f"value {v!r} is not true/false") + "; counted as missing")
                missing.append(item)
                gaps.append({"section": name, "item": item, "weight": spec["weight"], "input": f"{item}: {v!r}" if item in sd else f"{item}: (absent)",
                             "fix": f"State whether the {item.replace('_', ' ')} record exists: `{item}: true` or `false`."})
        if sd.get("last_updated") is not None:
            try:
                age = _age_days(sd["last_updated"])
                if age > STALE_DAYS and name in ("design_inputs", "design_outputs"):
                    notes.append(f"{name}: last_updated {sd['last_updated']} is {age} days old (> {STALE_DAYS}, internal heuristic); confirm it still reflects the design")
            except ValueError:
                notes.append(f"{name}: last_updated '{sd['last_updated']}' is not an ISO date (use YYYY-MM-DD)")
        score = round(spec["weight"] * (len(spec["required"]) - len(missing)) / len(spec["required"]), 1)
        rows.append({"section": name, "reported": True, "score": score, "weight": spec["weight"], "missing_items": missing})
    reported = [r for r in rows if r["reported"]]
    possible = sum(r["weight"] for r in reported)
    if not possible:
        raise InputError("no recognised section is a non-empty mapping of item: true/false; nothing to score")
    completeness = round(100 * sum(r["score"] for r in reported) / possible)
    qmsr = []
    rm = data.get("risk_management")
    if not (isinstance(rm, dict) and rm.get("iso_14971_risk_analysis") is True):
        qmsr.append({"input": "risk_management.iso_14971_risk_analysis", "gap": "ISO 14971 risk analysis not confirmed",
                     "fix": "Add the ISO 14971 risk analysis to the DHF and set `iso_14971_risk_analysis: true`."})
    if dhf.get("contains_software") is True:
        sw = data.get("software_lifecycle")
        if not (isinstance(sw, dict) and sw.get("iec_62304_compliance") is True):
            qmsr.append({"input": "software_lifecycle.iec_62304_compliance", "gap": "IEC 62304 lifecycle not confirmed for a software device",
                         "fix": "Add a software_lifecycle section with `iec_62304_compliance: true` once the IEC 62304 records exist."})
    us = data.get("usability_engineering")
    if not (isinstance(us, dict) and us.get("iec_62366_usability") is True):
        qmsr.append({"input": "usability_engineering.iec_62366_usability", "gap": "IEC 62366 usability engineering not confirmed (recommended)",
                     "fix": "Add the IEC 62366 usability file and set `iec_62366_usability: true`."})
    gaps.sort(key=lambda g: (-g["weight"], g["item"]))
    n = len(gaps) + len(qmsr)
    name = dhf.get("device_name") if isinstance(dhf.get("device_name"), str) else None
    return {"device_name": name, "rows": rows, "gaps": gaps, "qmsr_gaps": qmsr, "completeness": completeness,
            "not_reported": [r["section"] for r in rows if not r["reported"]], "notes": notes,
            "finding_count": n, "next_actions": [g["fix"] + f" [{g['section']}]" for g in gaps[:3]] or [q["fix"] for q in qmsr[:3]]}


def verdict(r: dict[str, Any]) -> str:
    if r["finding_count"]:
        return f"FIX {r['finding_count']} gaps (completeness {r['completeness']}/100 over reported sections)"
    return f"PASS: DHF complete for {len(r['rows']) - len(r['not_reported'])} reported sections" + (
        f"; {len(r['not_reported'])} sections not reported" if r["not_reported"] else "")


def render_text(r: dict[str, Any]) -> str:
    out = [f"# DHF Completeness: {r['device_name'] or '(device_name not given)'}", "", verdict(r), "",
           "| Section | Score | Missing |", "|---|---|---|"]
    for x in r["rows"]:
        out.append(f"| {x['section']} | " + (f"{x['score']}/{x['weight']} | {len(x['missing_items'])}" if x["reported"] else "not reported | -") + " |")
    if r["notes"]:
        out += ["", "Notes:"] + [f"- {n}" for n in r["notes"]]
    if r["gaps"]:
        out += ["", "## Missing DHF items (largest weight first)"]
        out += [f"- [ ] {g['section']} / `{g['input']}` (weight {g['weight']}). Fix: {g['fix']}" for g in r["gaps"]]
    if r["qmsr_gaps"]:
        out += ["", "## QMSR gaps"] + [f"- [ ] `{q['input']}`: {q['gap']}. Fix: {q['fix']}" for q in r["qmsr_gaps"]]
    if r["finding_count"]:
        out += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Check DHF completeness per 21 CFR 820.30 from a DHF YAML",
                                epilog="Exit codes: 0 complete, 1 gaps, 2 unusable input.")
    p.add_argument("input", nargs="?", help="DHF YAML")
    p.add_argument("--dhf", help="same as the positional input")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    path = args.dhf or args.input
    if not path:
        print("error: give a DHF YAML file", file=sys.stderr)
        return 2
    try:
        r = assess(parse_yaml(Path(path).read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    out = json.dumps({"verdict": verdict(r), **r}, indent=2) if (args.json or args.format == "json") else render_text(r)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["finding_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
