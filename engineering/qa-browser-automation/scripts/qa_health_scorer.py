#!/usr/bin/env python3
"""QA Health Scorer — Computes a weighted health score (0-100) from QA findings.

Uses a 10-category weighted system with severity-based deductions to produce
an overall quality grade (A-F). Supports trend tracking against previous
baselines and machine-readable JSON output for CI integration.

Usage:
    python qa_health_scorer.py findings.json
    python qa_health_scorer.py findings.json --json
    python qa_health_scorer.py findings.json --baseline previous.json
    python qa_health_scorer.py findings.json --threshold 80
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CATEGORY_WEIGHTS: dict[str, float] = {
    "console_errors": 0.12,
    "broken_links": 0.08,
    "visual_consistency": 0.10,
    "functional": 0.18,
    "ux_flow": 0.12,
    "performance": 0.12,
    "content_quality": 0.05,
    "accessibility": 0.13,
    "security_headers": 0.05,
    "mobile_responsive": 0.05,
}

SEVERITY_DEDUCTIONS: dict[str, int] = {
    "P0": 30,
    "P1": 18,
    "P2": 10,
    "P3": 4,
    "P4": 1,
}

GRADE_THRESHOLDS: list[tuple[int, str]] = [
    (90, "A"),
    (80, "B"),
    (70, "C"),
    (60, "D"),
    (0, "F"),
]

CATEGORY_DISPLAY_NAMES: dict[str, str] = {
    "console_errors": "Console Errors",
    "broken_links": "Broken Links",
    "visual_consistency": "Visual Consistency",
    "functional": "Functional",
    "ux_flow": "UX Flow",
    "performance": "Performance",
    "content_quality": "Content Quality",
    "accessibility": "Accessibility",
    "security_headers": "Security Headers",
    "mobile_responsive": "Mobile Responsive",
}


# ---------------------------------------------------------------------------
# Scoring Logic
# ---------------------------------------------------------------------------

def compute_category_scores(findings: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute per-category scores from a list of findings.

    Each finding must have at minimum:
        - severity: P0-P4
        - category: one of the 10 category keys

    Returns a dict keyed by category with score, deductions, and finding counts.
    """
    category_deductions: dict[str, float] = {cat: 0.0 for cat in CATEGORY_WEIGHTS}
    category_counts: dict[str, dict[str, int]] = {
        cat: {sev: 0 for sev in SEVERITY_DEDUCTIONS} for cat in CATEGORY_WEIGHTS
    }

    for finding in findings:
        severity = finding.get("severity", "P3")
        category = finding.get("category", "functional")

        if severity not in SEVERITY_DEDUCTIONS:
            severity = "P3"
        if category not in CATEGORY_WEIGHTS:
            category = "functional"

        deduction = SEVERITY_DEDUCTIONS[severity]
        weight = CATEGORY_WEIGHTS[category]
        # Scale deduction by category weight so a P0 in a low-weight category
        # doesn't disproportionately crush the overall score.
        weighted_deduction = deduction * weight
        category_deductions[category] += weighted_deduction
        category_counts[category][severity] += 1

    results: dict[str, dict[str, Any]] = {}
    for cat, weight in CATEGORY_WEIGHTS.items():
        max_points = weight * 100
        raw_score = max(0.0, max_points - category_deductions[cat])
        pct = (raw_score / max_points * 100) if max_points > 0 else 100.0
        results[cat] = {
            "weight": weight,
            "max_points": round(max_points, 2),
            "deductions": round(category_deductions[cat], 2),
            "score_points": round(raw_score, 2),
            "score_pct": round(pct, 1),
            "finding_counts": category_counts[cat],
            "total_findings": sum(category_counts[cat].values()),
        }
    return results


def compute_overall_score(category_scores: dict[str, dict[str, Any]]) -> float:
    """Sum weighted category scores into an overall 0-100 score."""
    total = sum(cs["score_points"] for cs in category_scores.values())
    return round(max(0.0, min(100.0, total)), 1)


def score_to_grade(score: float) -> str:
    """Convert a numeric score to a letter grade."""
    for threshold, grade in GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return "F"


def passes_gate(overall_score: float, threshold: int, severity_summary: dict[str, int]) -> bool:
    """Pass needs the score at or above threshold and zero P0 findings: one blocker fails the gate."""
    return overall_score >= threshold and severity_summary.get("P0", 0) == 0


def summarize_findings(findings: list[dict[str, Any]]) -> dict[str, int]:
    """Count findings by severity."""
    counts: dict[str, int] = {sev: 0 for sev in SEVERITY_DEDUCTIONS}
    for f in findings:
        sev = f.get("severity", "P3")
        if sev in counts:
            counts[sev] += 1
        else:
            counts["P3"] += 1
    return counts


# ---------------------------------------------------------------------------
# Trend Tracking
# ---------------------------------------------------------------------------

def compute_trend(current_score: float, baseline_path: str | None) -> dict[str, Any] | None:
    """Compare current score against a previous baseline if provided."""
    if baseline_path is None:
        return None

    path = Path(baseline_path)
    if not path.exists():
        return {"error": f"Baseline file not found: {baseline_path}"}

    try:
        with open(path, "r", encoding="utf-8") as f:
            baseline = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        return {"error": f"Failed to read baseline: {exc}"}

    prev_score = baseline.get("overall_score", baseline.get("score", 0))
    delta = round(current_score - prev_score, 1)
    direction = "improved" if delta > 0 else "declined" if delta < 0 else "unchanged"

    return {
        "previous_score": prev_score,
        "current_score": current_score,
        "delta": delta,
        "direction": direction,
        "baseline_file": str(path),
    }


# ---------------------------------------------------------------------------
# Output Formatting
# ---------------------------------------------------------------------------

def format_human_readable(
    overall_score: float,
    grade: str,
    category_scores: dict[str, dict[str, Any]],
    severity_summary: dict[str, int],
    trend: dict[str, Any] | None,
    threshold: int,
) -> str:
    """Format results as a human-readable text report."""
    lines: list[str] = []
    lines.append("=" * 60)
    lines.append("  QA HEALTH SCORE REPORT")
    lines.append("=" * 60)
    lines.append("")

    # Overall score
    pass_fail = "PASS" if passes_gate(overall_score, threshold, severity_summary) else "FAIL"
    lines.append(f"  Overall Score:  {overall_score}/100  (Grade: {grade})  [{pass_fail}]")
    lines.append(f"  Threshold:      {threshold}  (and zero P0 findings)")
    if severity_summary.get("P0", 0):
        lines.append(f"  Blocked by:     {severity_summary['P0']} P0 finding(s)")
    lines.append(f"  Timestamp:      {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    lines.append("")

    # Trend
    if trend and "error" not in trend:
        arrow = "^" if trend["delta"] > 0 else "v" if trend["delta"] < 0 else "="
        lines.append(f"  Trend:          {trend['direction']} ({arrow} {abs(trend['delta'])} pts from {trend['previous_score']})")
        lines.append("")

    # Severity summary
    lines.append("-" * 60)
    lines.append("  FINDINGS BY SEVERITY")
    lines.append("-" * 60)
    total_findings = sum(severity_summary.values())
    lines.append(f"  Total findings: {total_findings}")
    for sev in ["P0", "P1", "P2", "P3", "P4"]:
        count = severity_summary.get(sev, 0)
        deduction = SEVERITY_DEDUCTIONS[sev]
        marker = " !!!" if sev == "P0" and count > 0 else ""
        lines.append(f"    {sev} ({'-' + str(deduction)} pts each):  {count}{marker}")
    lines.append("")

    # Category breakdown
    lines.append("-" * 60)
    lines.append("  CATEGORY BREAKDOWN")
    lines.append("-" * 60)
    header = f"  {'Category':<22} {'Weight':>6} {'Score':>7} {'Findings':>8}"
    lines.append(header)
    lines.append("  " + "-" * 46)

    for cat, data in category_scores.items():
        name = CATEGORY_DISPLAY_NAMES.get(cat, cat)
        weight_str = f"{int(data['weight'] * 100)}%"
        score_str = f"{data['score_pct']:.0f}%"
        findings_str = str(data["total_findings"])
        lines.append(f"  {name:<22} {weight_str:>6} {score_str:>7} {findings_str:>8}")

    lines.append("")
    lines.append("=" * 60)

    # Recommendations
    critical_categories = [
        (cat, data) for cat, data in category_scores.items()
        if data["score_pct"] < 70
    ]
    if critical_categories:
        lines.append("  PRIORITY AREAS")
        lines.append("-" * 60)
        for cat, data in sorted(critical_categories, key=lambda x: x[1]["score_pct"]):
            name = CATEGORY_DISPLAY_NAMES.get(cat, cat)
            lines.append(f"  - {name}: {data['score_pct']:.0f}% ({data['total_findings']} findings)")
        lines.append("")

    return "\n".join(lines)


RECHECK = {
    "functional": "re-run the failing flow in the browser and attach the screenshot",
    "accessibility": "python3 scripts/accessibility_auditor.py <saved-page.html> --level AA",
    "console_errors": "reload the page with read_console_messages and confirm the error is gone",
    "broken_links": "re-request the URL with read_network_requests and confirm a 2xx/3xx",
    "visual_consistency": "python3 scripts/visual_regression_tracker.py --baseline <dir> --current <dir>",
    "ux_flow": "walk the flow again at 320px and 1440px and confirm the feedback state appears",
    "performance": "re-measure the page and compare to the budget in references/performance_benchmarks.md",
    "content_quality": "search the page text for the quoted string and confirm it is replaced",
    "security_headers": "re-fetch the response headers and confirm the header is present",
    "mobile_responsive": "resize to 320px and confirm no horizontal scroll and 44x44px targets",
}


def blocking_entry(f: dict[str, Any]) -> dict[str, str]:
    return {
        "title": str(f["title"]),
        "location": str(f.get("location", "")),
        "fix": str(f.get("fix") or f.get("recommendation") or "fix, then verify: " + RECHECK[f["category"]]),
    }


def next_actions(findings, category_scores, overall_score, threshold, severity_summary) -> list[str]:
    """At most three actions, highest severity first; each quotes the finding."""
    order = {s: i for i, s in enumerate(SEVERITY_DEDUCTIONS)}
    ranked = sorted(findings, key=lambda f: order[f["severity"]])
    actions = []
    for f in ranked[:3]:
        loc = f" at {f['location']}" if f.get("location") else ""
        fix = f.get("fix") or f.get("recommendation") or "fix, then verify: " + RECHECK[f["category"]]
        actions.append(f"[{f['severity']}] \"{f['title']}\"{loc} -> {fix}")
    return actions


def format_actions(findings, category_scores, overall_score, threshold, severity_summary) -> str:
    n = len(findings)
    gate = passes_gate(overall_score, threshold, severity_summary)
    lines = ["  NEXT ACTIONS (highest severity first)"] if findings else []
    for i, a in enumerate(next_actions(findings, category_scores, overall_score, threshold, severity_summary), 1):
        lines.append(f"  {i}. {a}")
    lines.append("")
    lines.append("  Score basis: heuristic (severity deductions scaled by category weight), not an industry benchmark.")
    lines.append(f"  Read: {n} finding(s).")
    if gate:
        lines.append(f"PASS score {overall_score} >= {threshold}, no P0")
    else:
        why = []
        if severity_summary.get("P0", 0):
            why.append(f"{severity_summary['P0']} P0")
        if overall_score < threshold:
            why.append(f"score {overall_score} < {threshold}")
        lines.append(f"FAIL {', '.join(why)}")
    return "\n".join(lines)


def format_json_output(
    overall_score: float,
    grade: str,
    category_scores: dict[str, dict[str, Any]],
    severity_summary: dict[str, int],
    trend: dict[str, Any] | None,
    threshold: int,
    findings: list[dict[str, Any]],
) -> str:
    """Format results as JSON for machine consumption."""
    result: dict[str, Any] = {
        "overall_score": overall_score,
        "grade": grade,
        "passed": passes_gate(overall_score, threshold, severity_summary),
        "threshold": threshold,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "severity_summary": severity_summary,
        "total_findings": sum(severity_summary.values()),
        "categories": {},
        "score_basis": "heuristic: severity deductions scaled by category weight; not an industry benchmark",
        "blocking_findings": [blocking_entry(f) for f in findings if f["severity"] == "P0"],
        "next_actions": next_actions(findings, category_scores, overall_score, threshold, severity_summary),
    }

    for cat, data in category_scores.items():
        result["categories"][cat] = {
            "display_name": CATEGORY_DISPLAY_NAMES.get(cat, cat),
            "weight": data["weight"],
            "score_pct": data["score_pct"],
            "deductions": data["deductions"],
            "total_findings": data["total_findings"],
            "finding_counts": data["finding_counts"],
        }

    if trend is not None:
        result["trend"] = trend

    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Input Handling
# ---------------------------------------------------------------------------

def load_findings(filepath: str) -> list[dict[str, Any]]:
    """Load findings from a JSON file.

    Accepts either a JSON array of findings directly, or an object with a
    'findings' key containing the array.
    """
    path = Path(filepath)
    if not path.exists():
        print(f"Error: File not found: {filepath}", file=sys.stderr)
        sys.exit(2)

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as exc:
        print(f"Error: Cannot read {filepath} as UTF-8 JSON: {exc}".splitlines()[0], file=sys.stderr)
        sys.exit(2)

    return validate_session(data, filepath)


def _fail(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def validate_session(data: Any, source: str) -> list[dict[str, Any]]:
    """Return the findings list or exit 2 with a one-line reason.

    Nothing is defaulted: a finding without a valid severity and category cannot
    be scored, and an empty list is only a clean sweep when the file says what
    was tested ("routes_tested": N).
    """
    if isinstance(data, list):
        findings, meta = data, {}
    elif isinstance(data, dict) and isinstance(data.get("findings"), list):
        findings, meta = data["findings"], data
    else:
        _fail(f"{source}: expected a JSON array of findings or an object with a \"findings\" array")
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            _fail(f"{source}: finding #{i} is not an object: {str(f)[:40]!r}")
        if f.get("severity") not in SEVERITY_DEDUCTIONS:
            _fail(f"{source}: finding #{i} has severity {f.get('severity')!r}; use one of P0, P1, P2, P3, P4")
        if f.get("category") not in CATEGORY_WEIGHTS:
            _fail(f"{source}: finding #{i} has category {f.get('category')!r}; use one of {', '.join(CATEGORY_WEIGHTS)}")
        if not str(f.get("title", "")).strip():
            _fail(f"{source}: finding #{i} has no title")
    if not findings:
        rt = meta.get("routes_tested")
        if not (isinstance(rt, int) and not isinstance(rt, bool) and rt > 0):
            _fail(f"{source}: no findings recorded. If the sweep was clean, add \"routes_tested\": <count>; otherwise there is nothing to score")
    return findings


def validate_findings(findings: list[dict[str, Any]]) -> list[str]:
    """Validate findings and return a list of warnings."""
    warnings: list[str] = []
    valid_severities = set(SEVERITY_DEDUCTIONS.keys())
    valid_categories = set(CATEGORY_WEIGHTS.keys())

    for i, finding in enumerate(findings):
        if not isinstance(finding, dict):
            warnings.append(f"Finding #{i}: not a dict, skipping")
            continue
        sev = finding.get("severity")
        if sev and sev not in valid_severities:
            warnings.append(f"Finding #{i}: unknown severity '{sev}', defaulting to P3")
        cat = finding.get("category")
        if cat and cat not in valid_categories:
            warnings.append(f"Finding #{i}: unknown category '{cat}', defaulting to 'functional'")

    return warnings


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(
        prog="qa_health_scorer",
        description="Compute a weighted QA health score (0-100) from findings.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python qa_health_scorer.py findings.json\n"
            "  python qa_health_scorer.py findings.json --json\n"
            "  python qa_health_scorer.py findings.json --baseline prev.json --threshold 85\n"
        ),
    )
    parser.add_argument(
        "findings_file",
        help="Path to JSON file containing QA findings",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        dest="output_format",
        help="Output format (default: text)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Alias for --format json",
    )
    parser.add_argument(
        "--baseline",
        default=None,
        help="Path to previous score JSON for trend comparison",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=70,
        help="Minimum passing score (default: 70)",
    )
    parser.add_argument(
        "--save-baseline",
        action="store_true",
        dest="save_baseline",
        help="Save current score to .qa-baselines/{date}.json for future trend comparison",
    )
    return parser


def main() -> None:
    """Entry point."""
    parser = build_parser()
    args = parser.parse_args()

    # Load and validate
    findings = load_findings(args.findings_file)
    args.json_output = args.json_output or args.output_format == "json"

    # Compute scores
    category_scores = compute_category_scores(findings)
    overall_score = compute_overall_score(category_scores)
    grade = score_to_grade(overall_score)
    severity_summary = summarize_findings(findings)
    trend = compute_trend(overall_score, args.baseline)

    # Output
    if args.json_output:
        print(format_json_output(
            overall_score, grade, category_scores,
            severity_summary, trend, args.threshold, findings,
        ))
    else:
        print(format_human_readable(
            overall_score, grade, category_scores,
            severity_summary, trend, args.threshold,
        ))
        print(format_actions(findings, category_scores, overall_score, args.threshold, severity_summary))

    # Save baseline if requested
    if args.save_baseline:
        baseline_dir = Path(".qa-baselines")
        baseline_dir.mkdir(parents=True, exist_ok=True)
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        baseline_path = baseline_dir / f"{date_str}.json"
        baseline_data = {
            "score": overall_score,
            "grade": grade,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "findings_count": sum(severity_summary.values()),
            "category_scores": {
                cat: {"score_pct": data["score_pct"], "findings": data["total_findings"]}
                for cat, data in category_scores.items()
            },
        }
        with open(baseline_path, "w", encoding="utf-8") as f:
            json.dump(baseline_data, f, indent=2)
        # Also save as "latest" for easy reference
        latest_path = baseline_dir / "latest.json"
        with open(latest_path, "w", encoding="utf-8") as f:
            json.dump(baseline_data, f, indent=2)
        if not args.json_output:
            print(f"\nBaseline saved to {baseline_path} and {latest_path}")

    # Exit code: 1 when the gate fails (below threshold or any P0)
    if not passes_gate(overall_score, args.threshold, severity_summary):
        sys.exit(1)


if __name__ == "__main__":
    main()
