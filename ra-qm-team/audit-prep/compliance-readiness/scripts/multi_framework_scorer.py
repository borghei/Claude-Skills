#!/usr/bin/env python3
"""
multi_framework_scorer.py — Score compliance readiness across multiple frameworks.

Reads a controls YAML (control name -> true/false that you mark yourself) and scores
each requested framework over the controls you answered. Controls you did not answer
are reported as "not stated", never scored as failed. Weights are an internal
heuristic of this skill, not taken from any standard.

Stdlib only. Text or JSON.

Usage:
    python3 multi_framework_scorer.py --config controls.yaml --frameworks SOC2,ISO27001
    python3 multi_framework_scorer.py --config controls.yaml --frameworks SOC2,GDPR --format json

Exit codes: 0 every answered control passes and nothing is unanswered, 1 gaps found,
2 unusable input (missing/empty file, no controls map, unknown framework, non-boolean value).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, asdict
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


# Per-framework requirements (high-level; not exhaustive)
FRAMEWORK_REQUIREMENTS = {
    "SOC2": {
        "info_security_policy": 10,
        "access_controls": 10,
        "encryption_at_rest": 8,
        "encryption_in_transit": 8,
        "logging_monitoring": 10,
        "incident_response": 10,
        "vulnerability_management": 10,
        "change_management": 8,
        "vendor_management": 8,
        "backup_dr_tested": 8,
        "risk_assessment_annual": 10,
    },
    "ISO27001": {
        "info_security_policy": 8,
        "access_controls": 10,
        "encryption_at_rest": 8,
        "encryption_in_transit": 8,
        "logging_monitoring": 8,
        "incident_response": 10,
        "vulnerability_management": 8,
        "change_management": 8,
        "vendor_management": 8,
        "backup_dr_tested": 8,
        "risk_assessment_annual": 10,
        "isms_internal_audit": 8,
    },
    "NIST_CSF": {
        "info_security_policy": 8,
        "access_controls": 10,
        "encryption_at_rest": 8,
        "encryption_in_transit": 8,
        "logging_monitoring": 10,
        "incident_response": 12,
        "vulnerability_management": 10,
        "change_management": 8,
        "vendor_management": 10,
        "backup_dr_tested": 8,
        "risk_assessment_annual": 8,
    },
    "GDPR": {
        "ropa_current": 15,
        "privacy_notice_current": 10,
        "dpia_for_high_risk": 15,
        "dpa_with_processors": 15,
        "data_subject_rights_process": 15,
        "breach_notification_capability": 10,
        "international_transfers_mechanism": 10,
        "encryption_in_transit": 5,
        "encryption_at_rest": 5,
    },
    "HIPAA": {
        "info_security_policy": 8,
        "access_controls": 12,
        "encryption_at_rest": 10,
        "encryption_in_transit": 10,
        "logging_monitoring": 10,
        "incident_response": 10,
        "vulnerability_management": 8,
        "vendor_management": 12,  # BAAs
        "backup_dr_tested": 10,
        "risk_assessment_annual": 10,
    },
    "PCI_DSS": {
        "access_controls": 12,
        "encryption_at_rest": 12,
        "encryption_in_transit": 12,
        "logging_monitoring": 12,
        "incident_response": 8,
        "vulnerability_management": 12,  # quarterly ASV
        "change_management": 8,
        "physical_security": 8,
        "training": 8,
        "annual_audit": 8,
    },
}


FIXES = {
    "info_security_policy": "Write and approve a signed information security policy; store the signed PDF and review date.",
    "access_controls": "Run and sign off a user-access review for production systems; keep the review export.",
    "encryption_at_rest": "Enable encryption at rest on every datastore holding in-scope data; export the per-system config as evidence.",
    "encryption_in_transit": "Enforce TLS on all external and internal endpoints; keep a scan or config export per endpoint.",
    "logging_monitoring": "Centralise logs for production, set alert rules, and keep one reviewed-alert record per month.",
    "incident_response": "Write an incident response runbook with roles and notification steps; run and record one tabletop exercise.",
    "vulnerability_management": "Schedule recurring scans and track every finding to closure in a ticket queue; keep the reports.",
    "change_management": "Require pull-request review and a recorded approval before production deploys; export the PR records.",
    "vendor_management": "Keep a vendor register with due-diligence records (SOC 2 report, DPA or BAA) per vendor.",
    "backup_dr_tested": "Run a restore test from backup and a DR exercise; file the dated test report.",
    "risk_assessment_annual": "Complete a risk assessment with a risk register, owners and treatment decisions; date and sign it.",
    "isms_internal_audit": "Plan and perform an internal audit of the ISMS; file the report and finding closures.",
    "ropa_current": "Complete the record of processing activities (Art. 30) covering every processing purpose; assign an owner.",
    "privacy_notice_current": "Update the privacy notice to match actual processing and publish it with a version date.",
    "dpia_for_high_risk": "Run a DPIA for each high-risk processing activity and keep the signed assessments.",
    "dpa_with_processors": "Sign a data processing agreement with every processor on the vendor register.",
    "data_subject_rights_process": "Document how access, erasure and other requests are received, verified and answered; log each request.",
    "breach_notification_capability": "Write a breach-notification procedure naming who decides and who notifies the regulator; test it once.",
    "international_transfers_mechanism": "Record the transfer mechanism (adequacy decision, SCCs) for every non-EEA recipient.",
    "physical_security": "Document physical access controls for in-scope facilities and keep visitor and badge records.",
    "training": "Deliver security awareness training to all staff and keep completion records.",
    "annual_audit": "Schedule the annual assessment with a qualified assessor and keep the engagement letter.",
}


@dataclass
class FrameworkScore:
    framework: str
    score: int | None          # weighted % over answered controls; None if nothing answered
    answered: int
    total: int
    failed_controls: list[str]
    not_stated_controls: list[str]


def known_frameworks() -> list[str]:
    return sorted(FRAMEWORK_REQUIREMENTS)


def score_framework(framework: str, controls: dict[str, bool]) -> FrameworkScore:
    reqs = FRAMEWORK_REQUIREMENTS[framework]
    earned = answered_w = 0
    failed, unstated = [], []
    for control, weight in reqs.items():
        if control not in controls:
            unstated.append(control)
            continue
        answered_w += weight
        if controls[control]:
            earned += weight
        else:
            failed.append(control)
    score = round(100 * earned / answered_w) if answered_w else None
    return FrameworkScore(framework, score, len(reqs) - len(unstated), len(reqs), failed, unstated)


def analyze(controls: dict[str, bool], frameworks: list[str]) -> dict[str, Any]:
    scores = [score_framework(fw, controls) for fw in frameworks]
    per_fw = {fw: set(FRAMEWORK_REQUIREMENTS[fw]) for fw in frameworks}
    counts: dict[str, int] = {}
    for reqs in per_fw.values():
        for c in reqs:
            counts[c] = counts.get(c, 0) + 1
    all_required = set(counts)
    shared = sorted(c for c, n in counts.items() if n >= 2)
    fw_specific = {fw: sorted(c for c in reqs if counts[c] == 1) for fw, reqs in per_fw.items()}
    fw_specific = {k: v for k, v in fw_specific.items() if v}
    overlap_pct = round(100 * len(shared) / len(all_required)) if all_required else 0

    findings = []
    for s in scores:
        for c in s.failed_controls:
            findings.append({"framework": s.framework, "control": c, "status": "marked false",
                             "rule": "control marked false in your input",
                             "fix": FIXES.get(c, "Implement the control and keep dated evidence."),
                             "frameworks_helped": [fw for fw in frameworks if c in per_fw[fw]]})
        for c in s.not_stated_controls:
            findings.append({"framework": s.framework, "control": c, "status": "not stated",
                             "rule": "control absent from your input, so it was not scored",
                             "fix": f"Add `{c}: true` or `{c}: false` under controls:. If true: {FIXES.get(c, 'keep dated evidence').lower()}",
                             "frameworks_helped": [fw for fw in frameworks if c in per_fw[fw]]})
    # Next actions: marked-false controls first, then the ones that help the most frameworks
    seen, ranked = set(), []
    for f in sorted(findings, key=lambda f: (f["status"] != "marked false", -len(f["frameworks_helped"]))):
        if f["control"] in seen:
            continue
        seen.add(f["control"])
        ranked.append(f)
    next_actions = [f"{f['control']} ({', '.join(f['frameworks_helped'])}): {f['fix']}" for f in ranked[:3]]

    notes = []
    low = [s.framework for s in scores if s.score is not None and s.score < 60]
    if low:
        notes.append(f"Below 60 (internal heuristic): {', '.join(low)}. Fix these before pursuing in parallel.")
    names = {s.framework: s for s in scores}
    if "SOC2" in names and "ISO27001" in names and all(
            names[k].score is not None and names[k].score > 75 for k in ("SOC2", "ISO27001")):
        notes.append("SOC 2 and ISO 27001 both above 75 (internal heuristic): consider pursuing them in parallel.")
    if "GDPR" in names:
        notes.append("GDPR is a continuing obligation, not a certificate; fold it into the ongoing compliance program.")
    return {"frameworks": [asdict(s) for s in scores], "shared_controls": shared,
            "shared_controls_count": len(shared), "overlap_pct_of_requirements": overlap_pct,
            "framework_specific_controls": fw_specific, "findings": findings,
            "next_actions": next_actions, "notes": notes}


def render_text(r: dict[str, Any], read_info: str) -> str:
    n = len({f["control"] for f in r["findings"]})
    verdict = ("PASS: every requirement of the selected frameworks is answered and true" if n == 0
               else f"FIX {n} gaps ({len(r['findings'])} framework-level findings)")
    out = [verdict, "", f"Read: {read_info}", "", "## Scores (weighted over answered controls; weights are an internal heuristic)", "",
           "| Framework | Score | Answered | Failed | Not stated |", "|---|---|---|---|---|"]
    for s in r["frameworks"]:
        sc = "n/a" if s["score"] is None else f"{s['score']}/100"
        out.append(f"| {s['framework']} | {sc} | {s['answered']}/{s['total']} | {len(s['failed_controls'])} | {len(s['not_stated_controls'])} |")
    out += ["", f"Shared requirements across the selected frameworks: {r['shared_controls_count']} "
            f"({r['overlap_pct_of_requirements']}% of distinct requirements; internal tables)", ""]
    if r["findings"]:
        out += ["## Gaps", ""]
        for f in r["findings"]:
            out.append(f"- [{f['framework']}] `{f['control']}` {f['status']} ({f['rule']}). Fix: {f['fix']}")
        out.append("")
        out += ["## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)] + [""]
    if r["notes"]:
        out += ["## Notes", ""] + [f"- {x}" for x in r["notes"]]
    return "\n".join(out)


def fail(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 2


def main() -> int:
    ap = argparse.ArgumentParser(description="Score multi-framework compliance readiness from a controls YAML",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("config", nargs="?", help="Controls YAML (or use --config)")
    ap.add_argument("--config", dest="config_opt", help="Controls YAML")
    ap.add_argument("--frameworks", required=True, help="Comma-separated: " + ", ".join(known_frameworks()))
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="Write output to this file")
    args = ap.parse_args()
    path = args.config_opt or args.config
    if not path:
        return fail("no controls file given (positional or --config)")
    frameworks = [f.strip() for f in args.frameworks.split(",") if f.strip()]
    dups = sorted({f for f in frameworks if frameworks.count(f) > 1})
    if dups:
        return fail(f"duplicate framework {', '.join(dups)}")
    unknown = [f for f in frameworks if f not in FRAMEWORK_REQUIREMENTS]
    if not frameworks or unknown:
        return fail(f"unknown framework {', '.join(unknown) or '(none given)'}; known: {', '.join(known_frameworks())}")
    try:
        text = Path(path).read_text()
    except (OSError, UnicodeDecodeError) as e:
        return fail(f"cannot read {path}: {e}")
    if not text.strip():
        return fail(f"{path} is empty")
    doc = parse_yaml(text)
    controls = doc.get("controls")
    if not isinstance(controls, dict) or not controls:
        return fail(f"{path} has no non-empty `controls:` mapping")
    bad = [k for k, v in controls.items() if not isinstance(v, bool)]
    if bad:
        return fail("controls must be true/false; not boolean: " + ", ".join(f"{k}={controls[k]!r}" for k in bad))
    wanted = set().union(*(FRAMEWORK_REQUIREMENTS[f] for f in frameworks))
    if not (set(controls) & wanted):
        return fail("none of your control names match the selected frameworks; expected names such as: "
                    + ", ".join(sorted(wanted)[:6]))
    ignored = sorted(set(controls) - wanted)
    r = analyze(controls, frameworks)
    read_info = f"{len(controls)} controls from {path}; frameworks {', '.join(frameworks)}"
    if ignored:
        read_info += f"; ignored (not required by the selected frameworks): {', '.join(ignored)}"
        r["ignored_controls"] = ignored
    if args.format == "json" or args.json:
        out = json.dumps({"verdict": "PASS" if not r["findings"] else f"FIX {len({f['control'] for f in r['findings']})} gaps", "read": read_info, **r}, indent=2)
    else:
        out = render_text(r, read_info)
    if args.output:
        try:
            Path(args.output).write_text(out)
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
