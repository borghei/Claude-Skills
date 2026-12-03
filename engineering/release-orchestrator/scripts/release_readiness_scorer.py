#!/usr/bin/env python3
"""
Release Readiness Scorer for Release Orchestration.

Computes a weighted readiness score (0-100) from release checklist data
with 7 categories. Provides detailed breakdown, recommendations, and
trend tracking across releases.

Gate Logic:
  80-100 = GO (proceed with deployment)
  60-79  = CONDITIONAL (proceed with documented mitigations)
  0-59   = NO-GO (address blockers before release)

Usage:
    python release_readiness_scorer.py --input release_data.json
    python release_readiness_scorer.py --input release_data.json --history history.json
    python release_readiness_scorer.py --input release_data.json --json
    python release_readiness_scorer.py --input release_data.json --format summary
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Scoring configuration
# ---------------------------------------------------------------------------

CATEGORY_WEIGHTS: Dict[str, float] = {
    "tests": 0.25,
    "code_quality": 0.20,
    "documentation": 0.15,
    "security": 0.15,
    "breaking_changes": 0.10,
    "dependencies": 0.10,
    "rollback_plan": 0.05,
}

CATEGORY_DISPLAY_NAMES: Dict[str, str] = {
    "tests": "Tests",
    "code_quality": "Code Quality",
    "documentation": "Documentation",
    "security": "Security",
    "breaking_changes": "Breaking Changes",
    "dependencies": "Dependencies",
    "rollback_plan": "Rollback Plan",
}

DECISION_THRESHOLDS = {
    "go": 80,
    "conditional": 60,
}

CATEGORY_BLOCKER_THRESHOLD = 40


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class CategoryScore:
    """Score for a single category (weights are an internal heuristic)."""
    name: str
    display_name: str
    score: float  # 0-100
    weight: float
    weighted_score: float
    checks: Dict[str, Any] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)
    is_blocker: bool = False
    missing: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "score": None if self.missing else round(self.score, 1),
            "weight": self.weight,
            "checks": self.checks,
            "missing": self.missing,
            "fixes": self.recommendations,
            "is_blocker": self.is_blocker,
        }


@dataclass
class ReadinessReport:
    """Complete readiness assessment."""
    version: Optional[str]
    timestamp: str
    overall_score: Optional[float]  # None when input is incomplete
    decision: str  # GO, CONDITIONAL, NO-GO, INCOMPLETE
    categories: List[CategoryScore]
    blockers: List[str]
    recommendations: List[str]
    has_category_blocker: bool
    findings: List[Dict[str, Any]] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    fields_read: int = 0

    def to_dict(self) -> Dict:
        return {
            "version": self.version,
            "decision": self.decision,
            "overall_score": None if self.overall_score is None else round(self.overall_score, 1),
            "score_note": "weights and penalties are an internal heuristic; hard gates decide NO-GO",
            "fields_read": self.fields_read,
            "missing": self.missing,
            "blockers": self.blockers,
            "findings": self.findings,
            "categories": [c.to_dict() for c in self.categories],
        }


@dataclass
class TrendEntry:
    """Historical release score entry."""
    version: str
    date: str
    score: float
    decision: str


# ---------------------------------------------------------------------------
# Input model: every field is required unless noted; absent fields are
# reported as missing and never scored as clean.
# ---------------------------------------------------------------------------

NUM, BOOL = "number", "boolean"

# category -> {field: (type, required)}
SCHEMA: Dict[str, Dict[str, Tuple[str, bool]]] = {
    "tests": {"total_tests": (NUM, True), "passed_tests": (NUM, True),
              "coverage_percent": (NUM, True), "flaky_tests": (NUM, True),
              "coverage_delta": (NUM, False)},
    "code_quality": {"lint_errors": (NUM, True), "type_errors": (NUM, True),
                     "complexity_violations": (NUM, True), "duplication_percent": (NUM, True),
                     "dead_code_count": (NUM, True)},
    "documentation": {"readme_updated": (BOOL, True), "api_docs_current": (BOOL, True),
                      "changelog_generated": (BOOL, True), "migration_guide": (BOOL, True)},
    "security": {"secrets_found": (NUM, True), "critical_cves": (NUM, True),
                 "high_cves": (NUM, True), "medium_cves": (NUM, True), "sast_clean": (BOOL, True)},
    "breaking_changes": {"breaking_changes_count": (NUM, True),
                         "breaking_changes_documented": (BOOL, False),
                         "migration_path_provided": (BOOL, False),
                         "deprecation_notice_given": (BOOL, False)},
    "dependencies": {"lock_files_consistent": (BOOL, True), "yanked_packages": (NUM, True),
                     "major_upgrades_pending": (NUM, True), "major_upgrades_reviewed": (BOOL, False),
                     "outdated_dependencies": (NUM, True)},
    "rollback_plan": {"rollback_documented": (BOOL, True), "db_migration_reversible": (BOOL, True),
                      "feature_flags_in_place": (BOOL, True), "monitoring_configured": (BOOL, True)},
}


class InputError(Exception):
    """Unusable input (exit 2)."""


def validate(data: Any) -> None:
    """Raise InputError when the shape or a field type is wrong. Absent fields are fine here."""
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with one key per category")
    if not any(isinstance(data.get(c), dict) and data[c] for c in SCHEMA):
        raise InputError("no category data found; expected objects named "
                         + ", ".join(SCHEMA))
    for cat, fields in SCHEMA.items():
        section = data.get(cat)
        if section is None:
            continue
        if not isinstance(section, dict):
            raise InputError(f"'{cat}' must be an object")
        for name, (kind, _) in fields.items():
            if name not in section:
                continue
            v = section[name]
            if kind == BOOL and not isinstance(v, bool):
                raise InputError(f"{cat}.{name} must be true or false (got {v!r})")
            if kind == NUM and (isinstance(v, bool) or not isinstance(v, (int, float)) or (v < 0 and name != "coverage_delta")):
                raise InputError(f"{cat}.{name} must be a non-negative number (got {v!r})")
    t = data.get("tests") or {}
    if "passed_tests" in t and "total_tests" in t and t["passed_tests"] > t["total_tests"]:
        raise InputError(f"tests.passed_tests ({t['passed_tests']}) exceeds tests.total_tests ({t['total_tests']})")
    for pct in ("coverage_percent",):
        if pct in t and t[pct] > 100:
            raise InputError(f"tests.{pct} must be 0-100 (got {t[pct]})")


def _rec(cat: str, field_: str, value: Any, rule: str, fix: str, hard: bool = False) -> Dict[str, Any]:
    return {"category": cat, "field": field_, "value": value, "rule": rule, "fix": fix, "hard": hard}


def _missing(cat: str, section: Dict, data_present: bool) -> List[str]:
    out = []
    for name, (_, req) in SCHEMA[cat].items():
        if req and name not in section:
            out.append(name)
    # conditional requirements
    if cat == "breaking_changes" and section.get("breaking_changes_count", 0) > 0:
        out += [n for n in ("breaking_changes_documented", "migration_path_provided",
                            "deprecation_notice_given") if n not in section]
    if cat == "dependencies" and section.get("major_upgrades_pending", 0) > 0 \
            and "major_upgrades_reviewed" not in section:
        out.append("major_upgrades_reviewed")
    return out


# Each rule: (penalty_fn(section) -> penalty, finding or None). Penalties are an internal
# heuristic; the hard gates, not the score, decide NO-GO.

def score_tests(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    if "total_tests" in d and "passed_tests" in d:
        failing = d["total_tests"] - d["passed_tests"]
        if d["total_tests"] == 0:
            pen += 50
            f.append(_rec("tests", "total_tests", 0, "a release needs at least one test",
                          "run the suite and record its counts", hard=True))
        elif failing > 0:
            pen += min(100, failing / d["total_tests"] * 200)
            f.append(_rec("tests", "passed_tests", f"{d['passed_tests']}/{d['total_tests']}",
                          "every test must pass (hard gate)",
                          f"fix or remove the {failing:g} failing test(s), then re-run", hard=True))
    if "coverage_percent" in d and d["coverage_percent"] < 80:
        pen += (80 - d["coverage_percent"]) * 0.5
        f.append(_rec("tests", "coverage_percent", d["coverage_percent"], "coverage >= 80% (internal heuristic)",
                      f"add tests until coverage reaches 80% (now {d['coverage_percent']}%)"))
    if d.get("flaky_tests", 0) > 0:
        pen += d["flaky_tests"] * 5
        f.append(_rec("tests", "flaky_tests", d["flaky_tests"], "no flaky tests",
                      "quarantine and fix each flaky test before tagging"))
    if d.get("coverage_delta", 0) < -2:
        pen += abs(d["coverage_delta"]) * 2
        f.append(_rec("tests", "coverage_delta", d["coverage_delta"], "coverage drop <= 2 points",
                      "restore the tests that were removed or add tests for new code"))
    return pen, f


def score_code_quality(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    rules = [("lint_errors", 3, 40, "fix {v} lint error(s)"),
             ("type_errors", 5, 30, "fix {v} type error(s)"),
             ("complexity_violations", 4, 25, "split {v} high-complexity function(s)"),
             ("dead_code_count", 2, 15, "delete {v} dead code block(s)")]
    for name, per, cap, fix in rules:
        v = d.get(name, 0)
        if v > 0:
            pen += min(v * per, cap)
            f.append(_rec("code_quality", name, v, f"{name} = 0", fix.format(v=v)))
    dup = d.get("duplication_percent", 0)
    if dup > 5:
        pen += min((dup - 5) * 2, 20)
        f.append(_rec("code_quality", "duplication_percent", dup, "duplication <= 5% (internal heuristic)",
                      f"extract shared code to bring duplication from {dup}% to 5%"))
    return pen, f


def score_documentation(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    items = {"readme_updated": (20, "update the README for this release"),
             "api_docs_current": (25, "regenerate the API docs"),
             "changelog_generated": (30, "run scripts/changelog_generator.py and commit the result"),
             "migration_guide": (25, "write a migration guide (docs/MIGRATION.md)")}
    for name, (per, fix) in items.items():
        if name in d and d[name] is False:
            pen += per
            f.append(_rec("documentation", name, False, f"{name} must be true", fix))
    return pen, f


def score_security(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    if d.get("secrets_found", 0) > 0:
        pen += 50
        f.append(_rec("security", "secrets_found", d["secrets_found"], "no secrets in the repo (hard gate)",
                      "rotate each secret, remove it from history, re-run preflight_checker.py", hard=True))
    if d.get("critical_cves", 0) > 0:
        pen += d["critical_cves"] * 25
        f.append(_rec("security", "critical_cves", d["critical_cves"], "no critical CVEs (hard gate)",
                      "upgrade or replace each affected dependency", hard=True))
    if d.get("high_cves", 0) > 0:
        pen += d["high_cves"] * 10
        f.append(_rec("security", "high_cves", d["high_cves"], "no high-severity CVEs",
                      "upgrade the affected dependencies or record a signed exception"))
    if d.get("medium_cves", 0) > 3:
        pen += d["medium_cves"] * 3
        f.append(_rec("security", "medium_cves", d["medium_cves"], "at most 3 medium CVEs (internal heuristic)",
                      "triage the medium CVEs and upgrade the reachable ones"))
    if d.get("sast_clean") is False:
        pen += 20
        f.append(_rec("security", "sast_clean", False, "static analysis must be clean",
                      "fix or suppress-with-reason each SAST finding"))
    return pen, f


def score_breaking_changes(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    n = d.get("breaking_changes_count", 0)
    if n > 0:
        for name, per, fix in (("breaking_changes_documented", 40, "list every breaking change in the release notes"),
                               ("migration_path_provided", 30, "add upgrade steps for each breaking change"),
                               ("deprecation_notice_given", 20, "ship a deprecation notice one release ahead")):
            if d.get(name) is False:
                pen += per
                f.append(_rec("breaking_changes", name, False, f"{n:g} breaking change(s) need {name}", fix,
                              hard=(name == "breaking_changes_documented")))
        if n > 3:
            pen += 10
            f.append(_rec("breaking_changes", "breaking_changes_count", n, "at most 3 per release (internal heuristic)",
                          "split the breaking changes across two releases"))
    return pen, f


def score_dependencies(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    if d.get("lock_files_consistent") is False:
        pen += 30
        f.append(_rec("dependencies", "lock_files_consistent", False, "lock files match manifests",
                      "regenerate the lock file and commit it"))
    if d.get("yanked_packages", 0) > 0:
        pen += d["yanked_packages"] * 15
        f.append(_rec("dependencies", "yanked_packages", d["yanked_packages"], "no yanked packages (hard gate)",
                      "pin each yanked package to a non-yanked release", hard=True))
    if d.get("major_upgrades_pending", 0) > 0 and d.get("major_upgrades_reviewed") is False:
        pen += 20
        f.append(_rec("dependencies", "major_upgrades_reviewed", False, "pending major upgrades need review",
                      f"review the {d['major_upgrades_pending']:g} pending major upgrade(s) and record the outcome"))
    if d.get("outdated_dependencies", 0) > 10:
        pen += 10
        f.append(_rec("dependencies", "outdated_dependencies", d["outdated_dependencies"],
                      "at most 10 outdated dependencies (internal heuristic)", "batch-update the outdated dependencies"))
    return pen, f


def score_rollback_plan(d: Dict) -> Tuple[float, List[Dict]]:
    pen, f = 0.0, []
    items = {"rollback_documented": (35, "write the rollback runbook (previous tag, command, owner)", True),
             "db_migration_reversible": (30, "add a down-migration or make the migration additive", False),
             "feature_flags_in_place": (20, "put new behaviour behind a flag", False),
             "monitoring_configured": (15, "add an alert on error rate for this release", False)}
    for name, (per, fix, hard) in items.items():
        if d.get(name) is False:
            pen += per
            f.append(_rec("rollback_plan", name, False, f"{name} must be true", fix, hard=hard))
    return pen, f


SCORERS = {
    "tests": score_tests,
    "code_quality": score_code_quality,
    "documentation": score_documentation,
    "security": score_security,
    "breaking_changes": score_breaking_changes,
    "dependencies": score_dependencies,
    "rollback_plan": score_rollback_plan,
}


# ---------------------------------------------------------------------------
# Scoring engine
# ---------------------------------------------------------------------------

def compute_readiness(data: Dict) -> ReadinessReport:
    """Compute the readiness report. Missing fields block a GO and are never scored as clean."""
    categories: List[CategoryScore] = []
    findings: List[Dict[str, Any]] = []
    missing: List[str] = []
    read = 0

    for cat_name, scorer in SCORERS.items():
        section = data.get(cat_name)
        section = section if isinstance(section, dict) else {}
        read += sum(1 for k in SCHEMA[cat_name] if k in section)
        miss = _missing(cat_name, section, bool(section))
        pen, cat_findings = scorer(section)
        findings.extend(cat_findings)
        missing.extend(f"{cat_name}.{m}" for m in miss)
        score = max(0.0, 100.0 - pen)
        weight = CATEGORY_WEIGHTS[cat_name]
        categories.append(CategoryScore(
            name=cat_name, display_name=CATEGORY_DISPLAY_NAMES[cat_name],
            score=score, weight=weight, weighted_score=score * weight,
            checks={k: section[k] for k in SCHEMA[cat_name] if k in section},
            recommendations=[x["fix"] for x in cat_findings],
            is_blocker=any(x["hard"] for x in cat_findings),
            missing=miss,
        ))

    complete = not missing
    overall = sum(c.weighted_score for c in categories) if complete else None
    hard = [x for x in findings if x["hard"]]

    if hard:
        decision = "NO-GO"
    elif missing:
        decision = "INCOMPLETE"
    elif overall < DECISION_THRESHOLDS["conditional"]:
        decision = "NO-GO"
    elif findings or overall < DECISION_THRESHOLDS["go"]:
        decision = "CONDITIONAL"
    else:
        decision = "GO"

    return ReadinessReport(
        version=data.get("version") if isinstance(data.get("version"), str) else None,
        timestamp=datetime.now().isoformat(timespec="seconds"),
        overall_score=overall,
        decision=decision,
        categories=categories,
        blockers=[f"{x['category']}.{x['field']} = {x['value']}: {x['rule']}" for x in hard],
        recommendations=[f"{x['category']}.{x['field']} = {x['value']}: {x['fix']}" for x in findings],
        has_category_blocker=bool(hard),
        findings=findings,
        missing=missing,
        fields_read=read,
    )


# ---------------------------------------------------------------------------
# Trend tracking
# ---------------------------------------------------------------------------

def load_history(filepath: str) -> List[TrendEntry]:
    """Load release score history from file."""
    if not os.path.isfile(filepath):
        return []
    try:
        with open(filepath, "r") as f:
            data = json.load(f)
        return [
            TrendEntry(
                version=e["version"],
                date=e["date"],
                score=e["score"],
                decision=e["decision"],
            )
            for e in data.get("releases", [])
        ]
    except (json.JSONDecodeError, KeyError, OSError):
        return []


def save_history(filepath: str, history: List[TrendEntry], report: ReadinessReport) -> None:
    """Append current release to history file."""
    entries = [
        {"version": e.version, "date": e.date, "score": e.score, "decision": e.decision}
        for e in history
    ]
    entries.append({
        "version": report.version or "unreleased",
        "date": datetime.now().strftime("%Y-%m-%d"),
        "score": None if report.overall_score is None else round(report.overall_score, 1),
        "decision": report.decision,
    })
    with open(filepath, "w") as f:
        json.dump({"releases": entries}, f, indent=2)


def render_trend(history: List[TrendEntry]) -> str:
    """Render a trend summary."""
    if not history:
        return "  No release history available."

    lines: List[str] = []
    lines.append("  Release Score Trend:")
    lines.append("  " + "-" * 50)

    for entry in history[-10:]:  # Last 10 releases
        bar_len = int((entry.score or 0) / 2)
        bar = "#" * bar_len
        lines.append(
            f"    {entry.version:12s} {entry.date}  {(entry.score if entry.score is not None else 0):5.1f}  [{entry.decision:11s}]  {bar}"
        )

    if len(history) >= 2:
        delta = history[-1].score - history[-2].score
        direction = "UP" if delta > 0 else "DOWN" if delta < 0 else "FLAT"
        lines.append(f"\n  Trend: {direction} ({delta:+.1f} from previous release)")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def verdict_line(report: ReadinessReport) -> str:
    n = len(report.findings)
    if report.decision == "GO":
        return "GO: all gates clear"
    if report.decision == "INCOMPLETE":
        return f"BLOCKED: {len(report.missing)} required field(s) missing, cannot clear a release on absent data"
    if report.decision == "NO-GO":
        return f"NO-GO: {len(report.blockers)} hard blocker(s), {n} finding(s)"
    return f"CONDITIONAL: {n} finding(s) to resolve or accept in writing"


def render_text_report(report: ReadinessReport, history: Optional[List[TrendEntry]] = None) -> str:
    lines: List[str] = []
    lines.append(f"RELEASE READINESS {report.version or '(no version given)'}")
    lines.append(f"Read {report.fields_read} field(s); {len(report.missing)} required field(s) missing.")
    score = "n/a (incomplete input)" if report.overall_score is None else f"{report.overall_score:.0f}/100 (heuristic weights)"
    lines.append(f"Score: {score}")
    lines.append("")
    for cat in report.categories:
        if cat.missing:
            tag = "MISSING " + ", ".join(cat.missing)
        else:
            tag = f"{cat.score:3.0f}/100" + ("  [HARD BLOCKER]" if cat.is_blocker else "")
        lines.append(f"  {cat.display_name:18s} {tag}")
    if report.blockers:
        lines += ["", "Hard blockers:"] + [f"  [!] {b}" for b in report.blockers]
    if report.findings:
        lines += ["", "Findings (field = value: fix):"]
        for x in report.findings:
            lines.append(f"  - {x['category']}.{x['field']} = {x['value']}  [{x['rule']}]")
            lines.append(f"      fix: {x['fix']}")
    if report.missing:
        lines += ["", "Missing (supply these, then re-run):"] + [f"  - {m}" for m in report.missing]
    if history:
        lines += ["", render_trend(history)]
    nxt = []
    if report.blockers:
        nxt.append(report.findings[[x["hard"] for x in report.findings].index(True)]["fix"])
    if report.missing:
        nxt.append("fill in the missing fields listed above")
    if report.findings and not report.blockers:
        nxt.append(report.findings[0]["fix"])
    if nxt:
        lines += ["", "Next actions:"] + [f"  {i}. {t}" for i, t in enumerate(nxt[:3], 1)]
    lines += ["", verdict_line(report)]
    return "\n".join(lines)


def render_summary(report: ReadinessReport) -> str:
    return f"Release {report.version or 'unversioned'}: {verdict_line(report)}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Release readiness gate: GO / CONDITIONAL / NO-GO from release data. "
                    "Exit 0 = GO, 1 = CONDITIONAL, NO-GO or INCOMPLETE, 2 = unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s assets/sample_release_data.json
  %(prog)s --input release_data.json --format json
  %(prog)s --input release_data.json --history history.json
  %(prog)s --input release_data.json --format summary
        """,
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="Path to release data JSON (or use --input)")
    parser.add_argument("--input", "-i", dest="input_opt", help="Path to release data JSON file")
    parser.add_argument("--history", help="Release history JSON; the result is appended to it for trend tracking")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    parser.add_argument("--format", choices=["text", "json", "summary", "full"], default="text", dest="fmt",
                        help="Output format (full = text)")

    args = parser.parse_args()
    input_path = args.input_opt or args.input_pos
    if not input_path:
        print("Error: give the release data file as INPUT or --input", file=sys.stderr)
        sys.exit(2)
    if not os.path.isfile(input_path):
        print(f"Error: {input_path} not found", file=sys.stderr)
        sys.exit(2)

    try:
        with open(input_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        validate(data)
    except json.JSONDecodeError as e:
        print(f"Error: invalid JSON in {input_path}: {e}", file=sys.stderr)
        sys.exit(2)
    except (OSError, UnicodeDecodeError) as e:
        print(f"Error: cannot read {input_path}: {e}", file=sys.stderr)
        sys.exit(2)
    except InputError as e:
        print(f"Error: {input_path}: {e}", file=sys.stderr)
        sys.exit(2)

    report = compute_readiness(data)

    history: Optional[List[TrendEntry]] = None
    if args.history:
        history = load_history(args.history)
        save_history(args.history, history, report)

    fmt = "json" if args.json_output else args.fmt
    if fmt == "json":
        output = report.to_dict()
        if history:
            output["trend"] = [
                {"version": e.version, "date": e.date, "score": e.score, "decision": e.decision}
                for e in history
            ]
        print(json.dumps(output, indent=2))
    elif fmt == "summary":
        print(render_summary(report))
    else:
        print(render_text_report(report, history))

    sys.exit(0 if report.decision == "GO" else 1)


if __name__ == "__main__":
    main()
