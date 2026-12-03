#!/usr/bin/env python3
"""Command-line entry point for the tech-stack-evaluator modules.

The analysis modules in this folder are libraries; this script loads a JSON input file,
runs one analysis and prints text or JSON. It adds the guard the libraries lack: a weighted
comparison is only as good as its scores, so every category score in `compare` must carry
an `evidence` note (a source, benchmark or measured fact). Scores without evidence are
reported, and the run fails, rather than being laundered into a confident-looking total.

Usage:
  python scripts/evaluate.py compare assets/sample_compare_evidenced.json
  python scripts/evaluate.py compare assets/sample_input_structured.json --format json
  python scripts/evaluate.py tco assets/sample_input_tco.json
  python scripts/evaluate.py ecosystem assets/sample_input_ecosystem.json
  python scripts/evaluate.py parse assets/sample_input_text.json   # free text -> structured request
  python scripts/evaluate.py compare assets/sample_compare_evidenced.json --format markdown  # paste-ready report

Exit codes:
  0  clean: compare has evidence on every score and a clear winner; ecosystem, security and
     migration raise no finding; tco and parse ran
  1  findings: compare UNSUPPORTED/TOO_CLOSE; ecosystem health below 60 or risk High;
     security score below 70, open critical CVEs or a compliance target not Ready;
     migration complexity 7 or higher
  2  unusable input: file missing, invalid JSON, section absent, a required field missing
     (the tool never fills a default for a number you did not give), or parse finds no candidates
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple
import os  # noqa: E402
import importlib.util as _ilu  # noqa: E402


def _sibling(name):
    """Load a sibling script as a module (keeps each script standalone)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = _ilu.spec_from_file_location(name, path)
    mod = _ilu.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


EcosystemAnalyzer = _sibling("ecosystem_analyzer").EcosystemAnalyzer
FormatDetector = _sibling("format_detector").FormatDetector
MigrationAnalyzer = _sibling("migration_analyzer").MigrationAnalyzer
SecurityAssessor = _sibling("security_assessor").SecurityAssessor
StackComparator = _sibling("stack_comparator").StackComparator
TCOCalculator = _sibling("tco_calculator").TCOCalculator
ReportGenerator = _sibling("report_generator").ReportGenerator



SECTIONS = {
    "compare": "comparison",
    "tco": "tco_analysis",
    "ecosystem": "ecosystem",
    "security": "security",
    "migration": "migration",
}
REQUIRED = {
    "compare": ["technologies"],
    "tco": ["initial_costs", "operational_costs"],
    "ecosystem": ["technology"],
    "security": ["technology"],
    "migration": ["source_technology", "target_technology"],
}


# Fields the analysis libraries would otherwise replace with an invented default.
# Missing data is an input error (exit 2), never a score.
NUM = "number"
FIELDS = {
    "tco": {
        "": ["team_size", "timeline_years"],
        "initial_costs": ["developer_hourly_rate", "training_hours_per_dev", "migration"],
        "operational_costs": ["monthly_hosting", "maintenance_hours_per_dev_monthly"],
        "scaling_params": ["annual_growth_rate", "initial_users", "initial_servers", "cost_per_server_monthly"],
        "productivity_factors": ["productivity_multiplier", "technical_debt_percentage", "vendor_lock_in_risk",
                                 "security_incidents_per_year", "avg_security_incident_cost",
                                 "downtime_hours_per_year", "downtime_cost_per_hour",
                                 "annual_turnover_rate", "cost_per_new_hire"],
    },
    "ecosystem": {
        "github": ["stars", "forks", "contributors", "commits_last_month", "open_issues",
                   "issue_resolution_rate", "avg_issue_response_hours", "releases_per_year", "active_maintainers"],
        "npm": ["weekly_downloads", "version", "dependencies_count", "days_since_last_publish"],
        "community": ["stackoverflow_questions", "job_postings", "tutorials_count", "forum_members"],
        "corporate_backing": ["type"],
    },
    "security": {
        "vulnerabilities": ["critical_last_12m", "high_last_12m", "medium_last_12m", "low_last_12m",
                            "critical_last_3y", "high_last_3y", "medium_last_3y", "low_last_3y",
                            "avg_critical_patch_days", "avg_high_patch_days", "years_since_major_incident",
                            "common_vulnerability_types"],
        "security_features": [],
    },
    "migration": {
        "codebase_stats": ["lines_of_code", "num_files", "num_components", "architecture_change_level",
                           "has_database", "breaking_api_changes", "num_dependencies",
                           "dependencies_to_replace", "current_test_coverage", "num_tests"],
        "constraints": ["downtime_tolerance"],
        "team": ["team_size", "hours_per_week", "target_tech_experience"],
    },
}
ENUMS = {
    ("migration", "codebase_stats", "architecture_change_level"): ["minimal", "moderate", "significant", "complete"],
    ("migration", "codebase_stats", "breaking_api_changes"): ["none", "minimal", "some", "many", "complete"],
    ("tco", "productivity_factors", "vendor_lock_in_risk"): ["low", "medium", "high"],
}


def check_fields(command: str, section: Dict[str, Any], path: str) -> None:
    """Exit 2 naming every missing or invalid required field."""
    problems = []
    for group, keys in FIELDS.get(command, {}).items():
        block = section if group == "" else section.get(group)
        if block is None or (group and not isinstance(block, dict)) or (group and not block):
            problems.append(f"{group} (section missing or empty)")
            continue
        for key in keys:
            if key not in block or block[key] is None:
                problems.append(f"{group + '.' if group else ''}{key}")
        for (cmd, grp, key), allowed in ENUMS.items():
            if cmd == command and grp == group and key in block and block[key] not in allowed:
                problems.append(f"{grp}.{key}={block[key]!r} (allowed: {', '.join(allowed)})")
    if problems:
        fail(f"{path}: missing or invalid for '{command}': " + "; ".join(problems))


def fail(message: str) -> None:
    """Print a one-line error and exit 2."""
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


def load_request(path: str) -> Dict[str, Any]:
    """Parse a free-text or JSON request (a file, or a JSON object with an 'input' string)."""
    file = Path(path)
    if not file.is_file():
        fail(f"input file not found: {path}")
    raw = file.read_text(encoding="utf-8", errors="replace")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            fail(f"{path} must contain a JSON object or plain text, not {type(data).__name__}")
        if isinstance(data.get("input"), str):
            raw = data["input"]
    except json.JSONDecodeError:
        pass
    if not raw.strip():
        fail(f"{path} is empty")
    try:
        result = FormatDetector(raw).parse()
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        fail(f"{path}: cannot parse the request: {exc}")
    if isinstance(result, dict):
        result["technologies"] = [t for t in (result.get("technologies") or [])
                                  if str(t).strip().lower() not in ("", "unknown")]
    return result


def load_section(path: str, command: str) -> Dict[str, Any]:
    """Load the input file and return the section the command needs."""
    file = Path(path)
    if not file.is_file():
        fail(f"input file not found: {path}")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        fail(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        fail(f"{path} is not valid JSON (line {exc.lineno}): {exc.msg}")
    if not isinstance(data, dict):
        fail(f"{path} must contain a JSON object")
    section = data.get(SECTIONS[command], data)
    if not isinstance(section, dict):
        fail(f"'{SECTIONS[command]}' must be a JSON object")
    missing = [key for key in REQUIRED[command] if key not in section]
    if missing:
        fail(f"{path}: '{SECTIONS[command]}' is missing {', '.join(missing)}")
    check_fields(command, section, path)
    return section


def evidence_gaps(technologies: List[Dict[str, Any]]) -> List[str]:
    """Return 'Tech.category' for every scored category without an evidence note."""
    gaps = []
    for tech in technologies:
        for category in StackComparator.DEFAULT_WEIGHTS:
            entry = tech.get(category)
            if isinstance(entry, dict) and "score" in entry and not str(entry.get("evidence", "")).strip():
                gaps.append(f"{tech.get('name', '?')}.{category}")
    return gaps


def run_compare(section: Dict[str, Any], margin: float) -> Tuple[Dict[str, Any], int]:
    techs = section["technologies"]
    if not isinstance(techs, list) or len(techs) < 2:
        fail("'technologies' must list at least two candidates")
    result = StackComparator(section).compare_technologies(techs)
    totals = sorted(((v["weighted_total"], k) for k, v in result["technologies"].items()), reverse=True)
    gap = round(totals[0][0] - totals[1][0], 1)
    gaps = evidence_gaps(techs)
    verdict = "CLEAR"
    if gaps:
        verdict = "UNSUPPORTED"
    elif gap < margin:
        verdict = "TOO_CLOSE"
    result.update({"verdict": verdict, "score_gap": gap, "unsupported_scores": gaps})
    return result, 0 if verdict == "CLEAR" else 1


def run_other(command: str, section: Dict[str, Any]) -> Dict[str, Any]:
    if command == "tco":
        return TCOCalculator(section).generate_tco_summary()
    if command == "ecosystem":
        return EcosystemAnalyzer(section).generate_ecosystem_report()
    if command == "security":
        return SecurityAssessor(section).generate_security_report()
    return MigrationAnalyzer(section).generate_migration_plan()


def findings_for(command: str, result: Dict[str, Any], section: Dict[str, Any]) -> List[Dict[str, str]]:
    """Findings quoting the input value, the threshold and a concrete fix. Thresholds are
    internal heuristics of this tool, not published benchmarks."""
    out: List[Dict[str, str]] = []
    if command == "ecosystem":
        h = result["health_scores"]
        if h["overall_health"] < 60:
            out.append({"finding": f"overall_health {h['overall_health']} is below 60 (heuristic)",
                        "fix": "shortlist an alternative with stronger activity, or budget to fork/maintain it"})
        for key, label in (("maintenance_health", "maintenance"), ("github_health", "GitHub activity"),
                           ("community_health", "community size"), ("npm_health", "registry adoption")):
            if h[key] < 50:
                gh = section.get("github", {})
                out.append({"finding": f"{label} score {round(h[key], 1)} is below 50 (heuristic); input: "
                                       f"commits_last_month={gh.get('commits_last_month')}, "
                                       f"active_maintainers={gh.get('active_maintainers')}",
                            "fix": f"check {label} against two alternatives before committing"})
    elif command == "security":
        sc = result["security_score"]
        crit = result["vulnerability_analysis"]["current_vulnerabilities"]["critical"]
        if crit:
            out.append({"finding": f"critical_last_12m={crit} open-window critical CVEs",
                        "fix": "pin to a patched release and confirm each advisory is fixed before adoption"})
        if sc["overall_security_score"] < 70:
            out.append({"finding": f"overall_security_score {sc['overall_security_score']} is below 70 (heuristic)",
                        "fix": result["recommendations"][0] if result["recommendations"] else "review the sub-scores"})
        for std, a in result["compliance_assessment"].items():
            if a["readiness_level"] != "Ready":
                out.append({"finding": f"{std}: {a['readiness_level']} ({a['features_met']}/{a['features_required']} controls)",
                            "fix": "implement: " + ", ".join(a["missing_features"])})
    elif command == "migration":
        c = result["complexity_analysis"]["overall_complexity"]
        if c >= 7:
            out.append({"finding": f"overall_complexity {c} is 7 or higher (heuristic, scale 1-10)",
                        "fix": "do not plan a direct cut-over; use the recommended phased approach and prototype the riskiest module first"})
    return out


def verdict_line(findings: List[Dict[str, str]]) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_findings(findings: List[Dict[str, str]]) -> str:
    lines = [verdict_line(findings)]
    for i, f in enumerate(findings[:3], 1):
        lines.append(f"  {i}. {f['finding']}\n     fix: {f['fix']}")
    if len(findings) > 3:
        lines.append(f"  (+{len(findings) - 3} more in --format json)")
    return "\n".join(lines)


def render_compare(result: Dict[str, Any]) -> str:
    lines = ["Weighted comparison", "-" * 40]
    ranked = sorted(result["technologies"].items(), key=lambda kv: kv[1]["weighted_total"], reverse=True)
    for name, data in ranked:
        lines.append(f"  {name:<20} {data['weighted_total']:6.1f}   strengths: {', '.join(data['strengths']) or '-'}")
    lines.append(f"Score gap: {result['score_gap']} points   Verdict: {result['verdict']}")
    if result["verdict"] == "CLEAR":
        lines.append(f"Recommendation: {result['recommendation']}")
    elif result["verdict"] == "TOO_CLOSE":
        lines.append("No recommendation: the gap is within the margin; decide on constraints the scores do not capture.")
    else:
        lines.append("No recommendation: these scores have no evidence attached:")
        lines += [f"  - {item}" for item in result["unsupported_scores"]]
    return "\n".join(lines)


def render_generic(result: Any, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(result, dict):
        out = []
        for key, value in result.items():
            if isinstance(value, (dict, list)):
                out.append(f"{pad}{key}:")
                out.append(render_generic(value, indent + 1))
            else:
                out.append(f"{pad}{key}: {value}")
        return "\n".join(out)
    if isinstance(result, list):
        return "\n".join(f"{pad}- {item}" if not isinstance(item, (dict, list))
                         else render_generic(item, indent) for item in result)
    return f"{pad}{result}"


def render_markdown(command: str, result: Dict[str, Any], section: Dict[str, Any]) -> str:
    """Paste-ready markdown report through report_generator.py.

    For `compare` the verdict line comes first and a recommendation is shown only when the
    verdict is CLEAR, so the report never presents unsupported or too-close scores as a pick.
    """
    data: Dict[str, Any] = {"use_case": section.get("use_case", "General Purpose")}
    sections: List[str]
    head = ""
    if command == "compare":
        ranked = sorted(result["technologies"].items(), key=lambda kv: kv[1]["weighted_total"], reverse=True)
        top = ranked[0][1]
        clear = result["verdict"] == "CLEAR"
        if clear:
            text = result["recommendation"]
        elif result["verdict"] == "TOO_CLOSE":
            text = (f"No recommendation: the top two are {result['score_gap']} points apart, "
                    "inside the margin; decide on constraints the scores do not capture")
        else:
            text = "No recommendation: some scores have no evidence attached"
        data.update({
            "technologies": [name for name, _ in ranked],
            "recommendation": {"text": text, "confidence": result.get("confidence", 0) if clear else 0,
                               "pros": top.get("strengths", []) if clear else [],
                               "cons": top.get("weaknesses", []) if clear else []},
            "decision_factors": result.get("decision_factors", []),
            "comparison_matrix": result.get("comparison_matrix", []),
        })
        sections = ["executive_summary", "comparison_matrix"]
        head = f"**Verdict: {result['verdict']}** (score gap {result['score_gap']} points)\n\n"
        if result["unsupported_scores"]:
            head += "Scores without evidence:\n" + "".join(f"- {s}\n" for s in result["unsupported_scores"]) + "\n"
    elif command == "tco":
        data.update({"technologies": [section.get("technology", "Unknown")],
                     "tco_analysis": TCOCalculator(section).calculate_total_tco()})
        sections = ["tco_analysis"]
    elif command == "ecosystem":
        scores = result.get("health_scores", {})
        data.update({"technologies": [result.get("technology", "Unknown")],
                     "ecosystem_health": {"overall_health": scores.get("overall_health", 0),
                                          "health_scores": scores,
                                          "viability_assessment": result.get("viability_assessment", {})}})
        sections = ["ecosystem_health"]
    elif command == "security":
        data.update({"technologies": [result.get("technology", "Unknown")], "security_assessment": result})
        sections = ["security_assessment"]
    else:
        data.update({"technologies": [result.get("source_technology", "?"), result.get("target_technology", "?")],
                     "migration_analysis": result})
        sections = ["migration_analysis"]
    return head + ReportGenerator(data, output_context="desktop").generate_full_report(sections)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a tech-stack evaluation from a JSON input file.")
    parser.add_argument("command", choices=sorted(SECTIONS) + ["parse"], help="analysis to run")
    parser.add_argument("input", help="JSON input file (see assets/ for each shape)")
    parser.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                        help="output format (markdown: paste-ready report; not for parse)")
    parser.add_argument("--json", dest="as_json", action="store_true", help="alias for --format json")
    parser.add_argument("--margin", type=float, default=5.0,
                        help="compare: minimum score gap (points) for a clear winner (default 5)")
    args = parser.parse_args()
    if args.as_json:
        args.format = "json"

    if args.command == "parse":
        if args.format == "markdown":
            fail("parse prints a structured request; use --format text or json")
        result = load_request(args.input)
        if not result.get("technologies"):
            fail(f"{args.input}: no technologies recognised in the request text")
        print(json.dumps(result, indent=2) if args.format == "json" else render_generic(result))
        return
    section = load_section(args.input, args.command)
    code = 0
    try:
        if args.command == "compare":
            result, code = run_compare(section, args.margin)
        else:
            result = run_other(args.command, section)
            found = findings_for(args.command, result, section)
            result["findings"] = found
            result["verdict"] = verdict_line(found)
            code = 1 if found else 0
    except (TypeError, ValueError, KeyError, AttributeError, ZeroDivisionError) as exc:
        fail(f"input has the wrong shape for '{args.command}': {exc}")

    if args.format == "json":
        print(json.dumps(result, indent=2, default=str))
    elif args.format == "markdown":
        try:
            print(render_markdown(args.command, result, section))
        except (TypeError, ValueError, KeyError, AttributeError, ZeroDivisionError) as exc:
            fail(f"input has the wrong shape for a '{args.command}' report: {exc}")
    elif args.command == "compare":
        print(render_compare(result))
    else:
        print(render_generic({k: v for k, v in result.items() if k not in ("findings", "verdict")}))
        if args.command != "tco":
            print()
            print(render_findings(result["findings"]))
        else:
            print("\nPASS (cost model ran on the figures you supplied; no threshold applies)")
    sys.exit(code)


if __name__ == "__main__":
    main()
