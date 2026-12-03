#!/usr/bin/env python3
"""
Technical Debt Analyzer - turn a team's 0-100 debt ratings for one system into a ranked
debt register with a fix per item, a capacity allocation and a risk level.

Reads a JSON file (schema in --help and SKILL.md). Each indicator is rated 0 (no debt) to
100 (severe debt). Indicators and categories that are not rated are reported as missing
and left out of every score.

Usage:
    python3 tech_debt_analyzer.py system.json
    python3 tech_debt_analyzer.py system.json --format json
    python3 tech_debt_analyzer.py --demo

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

CATEGORIES = {
    "architecture": (0.25, ["tight_coupling", "legacy_patterns", "shared_database", "no_api_contracts",
                            "monolith_scaling_limits", "synchronous_only"]),
    "code_quality": (0.20, ["low_test_coverage", "high_complexity", "code_duplication", "no_documentation",
                            "inconsistent_standards", "legacy_language"]),
    "infrastructure": (0.20, ["manual_deployments", "no_ci_cd", "single_points_failure", "no_monitoring",
                              "no_auto_scaling", "outdated_servers"]),
    "security": (0.20, ["outdated_dependencies", "no_security_scans", "plain_text_secrets", "no_encryption",
                        "missing_auth", "no_audit_logs"]),
    "performance": (0.15, ["slow_response_times", "no_caching", "inefficient_queries", "memory_leaks",
                           "no_load_testing", "blocking_operations"]),
}
# Internal heuristics on the 0-100 rating scale, not external benchmarks.
HIGH_DEBT = 60                 # indicator at or above this is a finding
CRITICAL_DEBT = 80             # ... and at or above this it is critical
EXPOSURE_INDICATORS = {"plain_text_secrets", "missing_auth", "no_encryption"}
EXPOSURE_THRESHOLD = 40        # direct-exposure security items are findings from this rating
TARGET = 40                    # the rating a fix aims to bring an item below
MIN_CATEGORIES_FOR_SCORE = 3
# Share of engineering capacity for debt work by overall level (heuristic).
ALLOCATION = [(80, 40, "Critical"), (60, 30, "Medium-High"), (40, 20, "Medium"), (20, 15, "Medium-Low"), (0, 15, "Low")]
CONTEXT_BOOST = {"growth_phase": ("rapid", {"performance": 1.5, "architecture": 1.5}),
                 "compliance_required": (True, {"security": 2.0}),
                 "cost_pressure": (True, {"infrastructure": 1.3})}

FIX = {
    "tight_coupling": "Pick the two modules that change together most often, put an explicit interface between them, and add a dependency rule to CI that fails on new cross-imports.",
    "legacy_patterns": "Ban the legacy patterns for new code in the style guide and replace one per sprint where the code is already being changed.",
    "shared_database": "Give each service ownership of its tables; route other services through an API or read replica, starting with the table that has the most writers.",
    "no_api_contracts": "Write a schema for the most-called internal API (OpenAPI, protobuf or JSON Schema) and run consumer contract tests in CI.",
    "monolith_scaling_limits": "Profile which component hits the scaling limit first and extract only that component behind an interface.",
    "synchronous_only": "Move the slowest non-user-facing call chain (emails, exports, webhooks) onto a queue with retries and a dead-letter queue.",
    "low_test_coverage": "Fail CI when coverage drops on changed files and add tests to the 10 most-changed files first.",
    "high_complexity": "Set a cyclomatic-complexity limit (e.g. 15) in the linter for new code and refactor the top 5 functions by complexity x change frequency.",
    "code_duplication": "Run a duplication check in CI that fails on new duplicate blocks and merge the largest existing duplicate.",
    "no_documentation": "Add a README and an architecture decision record for each service on the on-call rota; add doc updates to the PR checklist.",
    "inconsistent_standards": "Adopt one formatter and linter config, apply it in a single formatting commit, and enforce it in CI and pre-commit.",
    "legacy_language": "Freeze new features in the legacy-language code and plan a strangler migration of its most-changed module with a dated milestone.",
    "manual_deployments": "Script the deployment end to end and make the pipeline the only path to production.",
    "no_ci_cd": "Stand up a pipeline that builds and tests every merge to main now, and deploys it within the quarter.",
    "single_points_failure": "List components with one instance or one owner; add a second instance, or a runbook and a second trained owner, starting with the database.",
    "no_monitoring": "Set availability and latency SLOs for the top user journey, alert on error-budget burn, and add error-rate and saturation dashboards per service.",
    "no_auto_scaling": "Enable autoscaling on the stateless tier with CPU or request-rate targets and load-test at 2x peak to confirm it scales.",
    "outdated_servers": "Inventory OS and runtime versions, upgrade everything past end of support first, and rebuild host images on a schedule.",
    "outdated_dependencies": "Turn on automated dependency-update pull requests, fail CI on known critical vulnerabilities, and clear the current critical and high backlog.",
    "no_security_scans": "Add static analysis and dependency scanning to CI with a break-the-build rule for critical findings.",
    "plain_text_secrets": "Move every secret to a secrets manager, rotate each one that was ever in code or config, and add a pre-commit secret scanner.",
    "no_encryption": "Enable TLS on every external and internal hop and encryption at rest for every datastore holding customer data.",
    "missing_auth": "Make authentication deny-by-default on every endpoint and review the list of unauthenticated endpoints this week.",
    "no_audit_logs": "Log actor, action and time for admin actions, data exports and permission changes to an append-only store with a set retention.",
    "slow_response_times": "Set a p95 latency target for the top three endpoints, trace them, and fix the largest span in each.",
    "no_caching": "Cache the most-read, least-changed responses with explicit TTLs and invalidation, and track the hit rate.",
    "inefficient_queries": "Turn on slow-query logging, index or rewrite the top 10 queries by total time, and catch N+1 queries in tests.",
    "memory_leaks": "Capture heap profiles before and after a soak test, fix the largest growing allocation, and alert on per-instance memory growth.",
    "no_load_testing": "Write a load test for the top user journey at 2x peak and run it before every release that touches that path.",
    "blocking_operations": "Move blocking I/O off request threads (async or a worker pool), starting with the call with the highest p95.",
}

EPILOG = """\
input schema (JSON object; every indicator is rated 0 = no debt to 100 = severe debt):
  system               text, optional
  system_criticality   optional: "low", "medium" or "high" (raises the risk level)
  team_size            optional: engineers on the system; turns the capacity share into people
  business_context     optional {growth_phase: "rapid"|..., compliance_required: bool, cost_pressure: bool}
                       raises the priority of performance/architecture, security, infrastructure
  architecture         {tight_coupling, legacy_patterns, shared_database, no_api_contracts,
                        monolith_scaling_limits, synchronous_only}
  code_quality         {low_test_coverage, high_complexity, code_duplication, no_documentation,
                        inconsistent_standards, legacy_language}
  infrastructure       {manual_deployments, no_ci_cd, single_points_failure, no_monitoring,
                        no_auto_scaling, outdated_servers}
  security             {outdated_dependencies, no_security_scans, plain_text_secrets, no_encryption,
                        missing_auth, no_audit_logs}
  performance          {slow_response_times, no_caching, inefficient_queries, memory_leaks,
                        no_load_testing, blocking_operations}
  At least one indicator is required. Unknown keys are listed as ignored.

thresholds (internal heuristics on the rating scale, not external benchmarks):
  indicator at or above 60 (critical at 80)                -> finding
  plain_text_secrets, missing_auth, no_encryption at 40+   -> finding (direct exposure)
  a category with no rated indicator                       -> finding
  overall score needs 3 of 5 categories rated
  capacity for debt work: 40% at 80+, 30% at 60+, 20% at 40+, else 15%

exit codes: 0 no findings, 1 findings to act on, 2 unusable input
"""

DEMO = {
    "system": "DEMO DATA - Example e-commerce platform",
    "system_criticality": "high",
    "team_size": 8,
    "business_context": {"growth_phase": "rapid", "compliance_required": True},
    "architecture": {"tight_coupling": 70, "legacy_patterns": 60, "shared_database": 75},
    "code_quality": {"low_test_coverage": 75, "high_complexity": 65, "code_duplication": 55},
    "infrastructure": {"manual_deployments": 70, "no_ci_cd": 60, "no_monitoring": 40},
    "security": {"outdated_dependencies": 85, "no_security_scans": 70},
    "performance": {"slow_response_times": 60, "no_caching": 50},
}


class InputError(Exception):
    """The input cannot be analysed; message is one line for the user."""


def load_input(path: str) -> dict:
    if path == "-":
        label, text = "stdin", sys.stdin.read()
    else:
        p, label = Path(path), path
        if not p.is_file():
            raise InputError(f"{path}: file not found")
        try:
            text = p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"{path}: cannot read ({exc.__class__.__name__})")
    if not text.strip():
        raise InputError(f"{label}: input is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{label}: not valid JSON (line {exc.lineno}: {exc.msg})")
    if not isinstance(data, dict):
        raise InputError(f"{label}: top level must be a JSON object")
    return data


def rating(v, where: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 100:
        raise InputError(f"{where} must be a number from 0 to 100, got {json.dumps(v)}")
    return float(v)


def parse(data: dict) -> tuple[dict, list[str], list[str], list[str]]:
    read, missing, ignored = [], [], []
    known = set(CATEGORIES) | {"system", "name", "system_criticality", "team_size", "business_context"}
    ignored += [k for k in data if k not in known]
    cats = {}
    for cat, (_, indicators) in CATEGORIES.items():
        block = data.get(cat) or {}
        if not isinstance(block, dict):
            raise InputError(f"{cat} must be an object of indicator ratings")
        ignored += [f"{cat}.{k} (unknown indicator)" for k in block if k not in indicators]
        cats[cat] = {i: rating(block[i], f"{cat}.{i}") for i in indicators if block.get(i) is not None}
        if not cats[cat]:
            missing.append(f"{cat}: no indicator rated")
        elif len(cats[cat]) < len(indicators):
            missing.append(f"{cat}: " + ", ".join(i for i in indicators if i not in cats[cat]))
    n = sum(len(v) for v in cats.values())
    if n == 0:
        raise InputError("no indicator ratings found: add at least one category object (see --help)")
    read.append(f"{n} of 30 indicators in {sum(1 for v in cats.values() if v)} of 5 categories")

    crit = data.get("system_criticality")
    if crit is not None and crit not in ("low", "medium", "high"):
        raise InputError(f"system_criticality must be \"low\", \"medium\" or \"high\", got {json.dumps(crit)}")
    if crit is None:
        missing.append("system_criticality: risk level from debt score only")
    team = data.get("team_size")
    if team is not None and (isinstance(team, bool) or not isinstance(team, (int, float)) or team < 1):
        raise InputError(f"team_size must be a number >= 1, got {json.dumps(team)}")
    if team is None:
        missing.append("team_size: capacity shown as a percentage only")
    ctx = data.get("business_context") or {}
    if not isinstance(ctx, dict):
        raise InputError("business_context must be an object")
    boosts = {}
    for key, (trigger, mult) in CONTEXT_BOOST.items():
        if ctx.get(key) == trigger:
            for c, f in mult.items():
                boosts[c] = boosts.get(c, 1.0) * f
    if ctx:
        read.append("business context: " + ", ".join(f"{k}={json.dumps(v)}" for k, v in ctx.items()))
    return ({"system": str(data.get("system") or data.get("name") or "System"), "cats": cats, "criticality": crit,
             "team": float(team) if team is not None else None, "boosts": boosts}, read, missing, ignored)


def level(score: float) -> tuple[int, str]:
    for floor, share, name in ALLOCATION:
        if score >= floor:
            return share, name
    return ALLOCATION[-1][1], ALLOCATION[-1][2]


def analyse(m: dict) -> dict:
    rows, findings = {}, []
    for cat, (weight, _) in CATEGORIES.items():
        vals = m["cats"][cat]
        avg = sum(vals.values()) / len(vals) if vals else None
        rows[cat] = {"score": round(avg, 1) if avg is not None else None, "weight": weight, "rated": len(vals),
                     "level": level(avg)[1] if avg is not None else "not rated"}
        boost = m["boosts"].get(cat, 1.0)
        for ind, v in vals.items():
            limit = EXPOSURE_THRESHOLD if ind in EXPOSURE_INDICATORS else HIGH_DEBT
            if v >= limit:
                sev = "critical" if v >= CRITICAL_DEBT or ind in EXPOSURE_INDICATORS else "high"
                findings.append({"rule": "high-debt", "severity": sev, "category": cat, "indicator": ind, "rating": v,
                                 "priority": round(v * weight * boost * (1.5 if sev == "critical" else 1.0), 1),
                                 "value": f"{cat}.{ind} = {v:g}",
                                 "threshold": f"rating at or above {limit} (heuristic"
                                              + (", direct exposure" if ind in EXPOSURE_INDICATORS else "") + ")",
                                 "fix": FIX[ind], "target": f"below {TARGET}"})
    unrated = [c for c, r in rows.items() if r["score"] is None]
    if unrated:
        findings.append({"rule": "unrated-category", "severity": "high", "priority": 10.0 * len(unrated),
                         "value": "no indicator rated in: " + ", ".join(unrated),
                         "threshold": "every category rated (an unrated category can hide the worst debt)",
                         "fix": "Rate these with the team, 0-100: " + "; ".join(
                             f"{c}: {', '.join(CATEGORIES[c][1])}" for c in unrated) + "."})
    findings.sort(key=lambda f: -f["priority"])

    rated = [c for c, r in rows.items() if r["score"] is not None]
    overall = None
    if len(rated) >= MIN_CATEGORIES_FOR_SCORE:
        w = sum(CATEGORIES[c][0] for c in rated)
        overall = round(sum(CATEGORIES[c][0] * rows[c]["score"] for c in rated) / w, 1)
    share, lvl = level(overall) if overall is not None else (None, "not scored")
    crit = m["criticality"]
    if overall is None:
        risk = "unknown (too few categories rated)"
    elif overall > 70 and crit == "high":
        risk = "Critical"
    elif overall > 60 or (overall > 40 and crit == "high"):
        risk = "High"
    elif overall > 40 or crit == "high":
        risk = "Medium"
    else:
        risk = "Low"
    capacity = None
    if share is not None:
        capacity = {"share_pct": share, "engineers": round(m["team"] * share / 100, 1) if m["team"] else None}
    return {"debt_score": overall, "debt_level": lvl, "risk": risk, "categories": rows, "capacity": capacity,
            "register": [f for f in findings if f["rule"] == "high-debt"], "findings": findings,
            "next_actions": [f"{f['value']}: {f['fix']}" for f in findings[:3]]}


def verdict(findings: list) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_text(m: dict, res: dict, read: list, missing: list, ignored: list, demo: bool) -> str:
    out = [f"{verdict(res['findings'])}: {m['system']} technical debt"]
    if demo:
        out.append("DEMO DATA - built-in example, not your system")
    out.append("Read: " + "; ".join(read))
    if missing:
        out.append("Missing:")
        out += [f"  - {x}" for x in missing]
    if ignored:
        out.append("Ignored: " + ", ".join(ignored))
    score = f"{res['debt_score']}/100 ({res['debt_level']})" if res["debt_score"] is not None else "not scored (fewer than 3 categories rated)"
    out += ["", f"Debt score: {score}; risk: {res['risk']}" + (f" (criticality {m['criticality']})" if m["criticality"] else "")]
    if res["capacity"]:
        c = res["capacity"]
        out.append(f"Capacity for debt work: {c['share_pct']}% of engineering time"
                   + (f" = {c['engineers']} of {m['team']:g} engineers" if c["engineers"] is not None else "") + " (heuristic)")
    out += ["| Category | Weight | Score | Level | Rated |", "|---|---|---|---|---|"]
    out += [f"| {c} | {r['weight']:.0%} | {r['score'] if r['score'] is not None else 'n/a'} | {r['level']} | {r['rated']}/6 |"
            for c, r in res["categories"].items()]
    if res["register"]:
        out += ["", "Debt register (paste-ready)", "| # | Item | Rating | Severity | Priority | Fix | Target |",
                "|---|---|---|---|---|---|---|"]
        out += [f"| {i} | {f['category']}.{f['indicator']} | {f['rating']:g} | {f['severity']} | {f['priority']} | {f['fix']} | {f['target']} |"
                for i, f in enumerate(res["register"], 1)]
    out += ["", "Findings" if res["findings"] else "Findings: none"]
    for i, f in enumerate(res["findings"], 1):
        out += [f"{i}. [{f['rule']}] {f['value']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if res["next_actions"]:
        out += ["", "Next actions (ranked)"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Rank a system's technical debt from 0-100 team ratings: debt register, capacity share, risk level.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="JSON input file ('-' for stdin)")
    ap.add_argument("--input", dest="input_flag", metavar="FILE", help="same as the positional input")
    ap.add_argument("--demo", action="store_true", help="run on built-in example data (labelled DEMO DATA)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="legacy alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    src = args.input or args.input_flag
    try:
        if args.demo and src:
            raise InputError("give an input file or --demo, not both")
        if not args.demo and not src:
            raise InputError("no input: pass a JSON file (see --help for the schema) or --demo")
        model, read, missing, ignored = parse(DEMO if args.demo else load_input(src))
        res = analyse(model)
    except InputError as exc:
        if fmt == "json":
            print(json.dumps({"verdict": "BLOCKED", "error": str(exc)}))
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    if fmt == "json":
        print(json.dumps({"verdict": verdict(res["findings"]), "exit_code": code, "demo": args.demo,
                          "system": model["system"], "read": read, "missing": missing, "ignored": ignored, **res}, indent=2))
    else:
        print(render_text(model, res, read, missing, ignored, args.demo))
    return code


if __name__ == "__main__":
    sys.exit(main())
