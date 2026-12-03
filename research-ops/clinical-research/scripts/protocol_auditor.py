#!/usr/bin/env python3
"""
protocol_auditor.py — Audit a clinical study protocol outline for the elements
ICH E6 expects, plus the endpoint and eligibility defects that most often send a
protocol back from ethics or regulatory review.

Reports missing required sections, endpoint definition problems,
inclusion/exclusion conflicts, and gaps in the statistical and safety sections.
Stdlib only. Deterministic. Text (default) or JSON output.

Checks structure and internal consistency only. Not a regulatory review; does
not replace sign-off by qualified regulatory affairs and clinical personnel.

Usage:
    python3 protocol_auditor.py protocol.json [--format json]

Input schema (see assets/sample_protocol.json for a complete example):
{
  "title": str, "protocol_id": str, "phase": str,
  "sections_present": [str],          # keys from REQUIRED_SECTIONS, see
                                      # protocol_rules.py
  "endpoints": [{"name", "role", "measure", "timepoint", "analysis_population"}],
  "eligibility": {"inclusion": [str], "exclusion": [str]},
  "statistics": {"sample_size_justified", "analysis_populations",
                 "missing_data_strategy", "interim_analyses",
                 "alpha_spending_function", "multiple_primary_comparisons",
                 "multiplicity_adjustment"},
  "safety": {"ae_reporting_defined", "sae_reporting_window_hours", "dsmb",
             "stopping_rules_defined"},
  "governance": {"ethics_submission_planned", "registered",
                 "informed_consent_process_described"}
}
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# What a protocol must contain lives in its own module so clinical and
# regulatory readers can revise the domain content without touching the
# traversal and reporting logic here. Same-skill sibling import.
from protocol_rules import (
    DISCLAIMER,
    MAX_SAE_WINDOW_HOURS,
    PHASES_REQUIRING_DSMB,
    REQUIRED_SECTIONS,
    SEVERITY_ORDER,
    VAGUE_MEASURE_TERMS,
    Finding,
    Findings,
)


def check_sections(present: list[str]) -> Findings:
    """Flag every ICH E6 protocol section absent from the outline."""
    seen = {str(s).strip().lower().replace(" ", "_") for s in present}
    f = Findings()
    for key, description in REQUIRED_SECTIONS.items():
        if key not in seen:
            f.add("fail", "sections", f"missing section '{key}' ({description})",
                  f"add a '{key}' section covering: {description}; then list '{key}' "
                  "in sections_present")
    unknown = sorted(seen - set(REQUIRED_SECTIONS))
    if unknown:
        f.add("warn", "sections", f"unrecognised section key(s) {unknown} are not counted",
              "use the keys in protocol_rules.py REQUIRED_SECTIONS")
    return f


def check_endpoints(endpoints: list[Any]) -> Findings:
    """Check endpoint count, hierarchy, and definition completeness."""
    f = Findings()
    if not endpoints:
        f.add("fail", "endpoints", "no endpoints defined: nothing to power or analyse",
              "add endpoints with name, role, measure, timepoint, analysis_population")
        return f
    bad = [e for e in endpoints if not isinstance(e, dict)]
    if bad:
        raise ValueError(f"endpoints must be objects; got {bad[0]!r}")

    primaries = [e for e in endpoints if str(e.get("role", "")).lower() == "primary"]
    if not primaries:
        f.add("fail", "endpoints", "no primary endpoint designated",
              "set role to 'primary' on the one endpoint the sample size is powered for")
    elif len(primaries) > 1:
        names = [str(e.get("name", "unnamed")) for e in primaries]
        f.add("fail", "endpoints", f"{len(primaries)} co-primary endpoints {names}: needs "
              "an explicit multiplicity strategy and a larger sample; confirm it is intended",
              "demote all but one to 'secondary', or add a multiplicity adjustment "
              "(statistics.multiplicity_adjustment) and size for the co-primaries")

    for e in endpoints:
        name = e.get("name", "unnamed")
        role = str(e.get("role", "unspecified")).lower()
        sev = "fail" if role == "primary" else "warn"
        if not e.get("timepoint"):
            f.add(sev, "endpoints", f"'{name}' ({role}) has no timepoint: not analysable",
                  f"set timepoint for '{name}' (for example 'week 12 from randomisation')")
        if not e.get("measure"):
            f.add(sev, "endpoints", f"'{name}' ({role}) has no measure",
                  f"state the instrument, scale or event counted for '{name}'")
        elif str(e["measure"]).strip().lower() in VAGUE_MEASURE_TERMS:
            f.add("warn", "endpoints", f"'{name}' measure '{e['measure']}' is too vague",
                  f"replace '{e['measure']}' with a named instrument and the threshold "
                  "that defines the outcome")
        if role == "primary" and not e.get("analysis_population"):
            f.add("warn", "endpoints",
                  f"primary endpoint '{name}' names no analysis population",
                  "set analysis_population to ITT, mITT or PP")
    return f


def check_eligibility(eligibility: dict[str, Any]) -> Findings:
    """Check inclusion and exclusion criteria for conflicts and redundancy."""
    f = Findings()
    inclusion = [str(c) for c in (eligibility.get("inclusion") or [])]
    exclusion = [str(c) for c in (eligibility.get("exclusion") or [])]
    if not inclusion:
        f.add("fail", "eligibility", "no inclusion criteria defined",
              "list the inclusion criteria verbatim under eligibility.inclusion")
    if not exclusion:
        f.add("fail", "eligibility", "no exclusion criteria",
              "list the safety exclusions verbatim under eligibility.exclusion")

    inc = {c.strip().lower() for c in inclusion}
    overlap = inc & {c.strip().lower() for c in exclusion}
    if overlap:
        f.add("fail", "eligibility",
              f"criteria appear in both inclusion and exclusion: {sorted(overlap)}",
              "delete the duplicate from one list")

    # A criterion that merely negates an inclusion adds screening burden without
    # changing who is eligible.
    for exc in exclusion:
        low = exc.strip().lower()
        for prefix in ("not ", "no ", "absence of ", "does not "):
            if low.startswith(prefix) and low[len(prefix):] in inc:
                f.add("warn", "eligibility", f"exclusion '{exc}' negates inclusion "
                      f"'{low[len(prefix):]}': redundant, and it lengthens screening",
                      f"delete the exclusion '{exc}'")

    total = len(inclusion) + len(exclusion)
    if total > 30:
        f.add("warn", "eligibility", f"{total} eligibility criteria (internal heuristic: "
              "screen failure rises past roughly 25-30)",
              "write a one-line safety or interpretability justification for each criterion "
              "past 20, and delete those without one")
    if len(exclusion) > 2 * max(len(inclusion), 1):
        f.add("warn", "eligibility", f"{len(exclusion)} exclusions against "
              f"{len(inclusion)} inclusions (internal heuristic: more than 2x)",
              "review the exclusions for ones that restrict the population without a "
              "safety or interpretability reason")
    return f


def check_statistics(stats: dict[str, Any]) -> Findings:
    """Check the statistical section for the elements reviewers look for first."""
    f = Findings()
    if not stats:
        f.add("fail", "statistics", "no statistics section",
              "add a statistics block (sample size, populations, missing data, interim)")
        return f
    if not stats.get("sample_size_justified"):
        f.add("fail", "statistics", "sample size not justified",
              "state effect size, alpha, power and the source of the variance; run "
              "scripts/sample_size_calculator.py and set sample_size_justified")
    if not (stats.get("analysis_populations") or []):
        f.add("fail", "statistics", "no analysis populations defined",
              "list analysis_populations, for example ['ITT', 'PP', 'safety']")
    if not stats.get("missing_data_strategy"):
        f.add("fail", "statistics", "no missing-data strategy",
              "pre-specify missing_data_strategy before data are seen")
    interim = int(stats.get("interim_analyses", 0) or 0)
    if interim > 0 and not stats.get("alpha_spending_function"):
        f.add("fail", "statistics", f"interim_analyses is {interim} with no alpha spending "
              "function: unadjusted looks inflate type I error",
              "name an alpha spending function (for example O'Brien-Fleming) and boundaries")
    if stats.get("multiple_primary_comparisons") and not stats.get("multiplicity_adjustment"):
        f.add("fail", "statistics",
              "multiple_primary_comparisons is true with no multiplicity adjustment",
              "set multiplicity_adjustment (for example hierarchical or Holm)")
    return f


def check_safety(safety: dict[str, Any], phase: str) -> Findings:
    """Check safety reporting and oversight provisions."""
    f = Findings()
    if not safety:
        f.add("fail", "safety", "no safety section",
              "add a safety block (AE reporting, SAE window, DSMB, stopping rules)")
        return f
    if not safety.get("ae_reporting_defined"):
        f.add("fail", "safety", "AE definitions and reporting procedure not defined",
              "define AE and SAE terms and the reporting route; set ae_reporting_defined")
    window = safety.get("sae_reporting_window_hours")
    if window is None:
        f.add("fail", "safety", "no SAE reporting window stated",
              f"set sae_reporting_window_hours to {MAX_SAE_WINDOW_HOURS} or less")
    elif float(window) > MAX_SAE_WINDOW_HOURS:
        f.add("fail", "safety", f"sae_reporting_window_hours is {window}, above the "
              f"{MAX_SAE_WINDOW_HOURS}h expectation for immediate sponsor reporting "
              "(ICH E6(R2) 4.11.1)",
              f"set sae_reporting_window_hours to {MAX_SAE_WINDOW_HOURS} or less")
    if str(phase) in PHASES_REQUIRING_DSMB and not safety.get("dsmb"):
        f.add("warn", "safety",
              f"phase {phase} study with no DSMB",
              "constitute a DSMB, or justify its absence in the protocol")
    if not safety.get("stopping_rules_defined"):
        f.add("warn", "safety", "no stopping rules",
              "state futility and harm criteria before first enrolment; set "
              "stopping_rules_defined")
    return f


def check_governance(governance: dict[str, Any]) -> Findings:
    """Check ethics, registration, and consent provisions."""
    f = Findings()
    if not governance.get("informed_consent_process_described"):
        f.add("fail", "governance", "informed consent process not described",
              "describe the consent process; set informed_consent_process_described")
    if not governance.get("ethics_submission_planned"):
        f.add("fail", "governance", "no ethics committee submission planned",
              "plan the ethics submission; set ethics_submission_planned")
    if not governance.get("registered"):
        f.add("warn", "governance", "study not registered (ICMJE expects prospective "
              "registration before first enrolment)",
              "register the study in a public registry before enrolling")
    return f


KNOWN_KEYS = ("sections_present", "endpoints", "eligibility", "statistics", "safety",
              "governance")


def next_actions(findings: list[Finding]) -> list[str]:
    """Up to three actions, blocking areas with the most findings first."""
    fails = [f for f in findings if f.severity == "fail"] or findings
    by_area: dict[str, list[Finding]] = {}
    for f in fails:
        by_area.setdefault(f.area, []).append(f)
    ranked = sorted(by_area.items(), key=lambda kv: -len(kv[1]))[:3]
    return [f"{area}: {len(fs)} finding(s); start with: {fs[0].fix}" for area, fs in ranked]


def audit(protocol: dict[str, Any]) -> dict[str, Any]:
    """Run every protocol check and aggregate the findings."""
    if not any(protocol.get(k) for k in KNOWN_KEYS):
        raise ValueError("no protocol content found; expected at least one of "
                         f"{list(KNOWN_KEYS)}")
    for key, kind in (("sections_present", list), ("endpoints", list),
                      ("eligibility", dict), ("statistics", dict), ("safety", dict),
                      ("governance", dict)):
        if key in protocol and not isinstance(protocol[key], kind):
            raise ValueError(f"'{key}' must be a {kind.__name__}")
    findings: list[Finding] = [
        *check_sections(protocol.get("sections_present") or []),
        *check_endpoints(protocol.get("endpoints") or []),
        *check_eligibility(protocol.get("eligibility") or {}),
        *check_statistics(protocol.get("statistics") or {}),
        *check_safety(protocol.get("safety") or {}, str(protocol.get("phase", ""))),
        *check_governance(protocol.get("governance") or {}),
    ]
    counts = {"fail": 0, "warn": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    present = len(REQUIRED_SECTIONS) - sum(
        1 for f in findings if f.area == "sections" and f.severity == "fail")

    return {
        "title": protocol.get("title", ""),
        "protocol_id": protocol.get("protocol_id", ""),
        "phase": protocol.get("phase", ""),
        "sections_present": present,
        "sections_required": len(REQUIRED_SECTIONS),
        "verdict": (f"FIX {counts['fail']} blocking issue(s)" if counts["fail"]
                    else "PASS"),
        "ready": counts["fail"] == 0,
        "parsed": {"sections": len(protocol.get("sections_present") or []),
                   "endpoints": len(protocol.get("endpoints") or []),
                   "inclusion": len((protocol.get("eligibility") or {}).get("inclusion") or []),
                   "exclusion": len((protocol.get("eligibility") or {}).get("exclusion") or [])},
        "next_actions": next_actions(findings),
        "severity_counts": counts,
        "findings": [{"severity": f.severity, "area": f.area, "message": f.message,
                      "fix": f.fix}
                     for f in findings],
        "disclaimer": DISCLAIMER,
    }


def render_text(report: dict[str, Any]) -> str:
    """Render the audit as human-readable text."""
    lines = [f"Protocol audit — {report['title']}",
             f"ID: {report['protocol_id']} | Phase: {report['phase']}",
             f"Sections: {report['sections_present']}/{report['sections_required']}",
             f"Read: {report['parsed']['sections']} section keys, "
             f"{report['parsed']['endpoints']} endpoints, {report['parsed']['inclusion']} "
             f"inclusion and {report['parsed']['exclusion']} exclusion criteria",
             f"Verdict: {report['verdict']}", ""]
    counts = report["severity_counts"]
    lines.append(f"Findings: {counts.get('fail', 0)} fail, {counts.get('warn', 0)} warn")
    if not report["findings"]:
        lines.append("  none")
    for f in sorted(report["findings"],
                    key=lambda x: (SEVERITY_ORDER.get(x["severity"], 9), x["area"])):
        lines.append(f"  [{f['severity'].upper():4}] {f['area']}: {f['message']}")
        if f.get("fix"):
            lines.append(f"         fix: {f['fix']}")
    if report["next_actions"]:
        lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in
                                           enumerate(report["next_actions"], 1)]
    lines.append("")
    lines.append(f"NOTE: {report['disclaimer']}")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Audit a clinical protocol outline for required elements. "
                    "Exit 0 no blocking findings, 1 blocking findings, 2 unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("path", nargs="?", help="Path to the JSON protocol outline "
                        "(or use --input)")
    parser.add_argument("--input", help="Path to the JSON protocol outline")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format; text is the default")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--output", help="Write output to this file instead of stdout")
    return parser.parse_args()


def main() -> int:
    """CLI entry point."""
    args = parse_args()
    path = args.input or args.path
    if not path:
        print("error: give a protocol outline path (positional or --input)", file=sys.stderr)
        return 2
    try:
        protocol = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(protocol, dict) or not protocol:
            raise ValueError("input must be a non-empty JSON object")
        report = audit(protocol)
    except OSError as exc:
        print(f"error: cannot read file: {exc}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"error: input is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"error: invalid protocol outline: {exc}", file=sys.stderr)
        return 2
    out = (json.dumps(report, indent=2) if args.json or args.format == "json"
           else render_text(report))
    try:
        if args.output:
            Path(args.output).write_text(out, encoding="utf-8")
            print(f"wrote {args.output}", file=sys.stderr)
        else:
            print(out)
    except OSError as exc:
        print(f"error: cannot write file: {exc}", file=sys.stderr)
        return 2
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
