#!/usr/bin/env python3
"""Regression Detector - Compare before/after performance metrics to detect regressions.

Compares two sets of performance data (baseline vs current) to identify
regressions caused by rule changes, memory updates, or other modifications
to the self-improving agent's knowledge base.

Input format (JSON file with baseline and current periods):
{
    "baseline": {
        "period": "2026-02-01 to 2026-02-15",
        "sessions": [
            {
                "session_id": "s1",
                "task_type": "code-review",
                "outcome": "SUCCESS",
                "corrections": 0,
                "turns": 4,
                "tool_calls": 12,
                "tool_errors": 0,
                "context_items_retrieved": 5,
                "context_items_used": 4
            }
        ]
    },
    "current": {
        "period": "2026-03-01 to 2026-03-15",
        "sessions": [ ... ]
    },
    "changes": [
        {"type": "rule_added", "description": "Added style guide enforcement rule"},
        {"type": "rule_promoted", "description": "Promoted pnpm preference to CLAUDE.md"}
    ]
}

Usage:
    python regression_detector.py compare --input metrics.json
    python regression_detector.py diagnose --input metrics.json --metric first_attempt_rate
    python regression_detector.py report --input metrics.json
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime

from common import add_format, as_number, die, finish, read_text

# Internal heuristics from references/feedback-loop-patterns.md, not published benchmarks
REGRESSION_THRESHOLDS = {
    "first_attempt_rate": {"direction": "higher_is_better", "warning": -0.05, "critical": -0.10},
    "success_rate": {"direction": "higher_is_better", "warning": -0.05, "critical": -0.10},
    "avg_corrections": {"direction": "lower_is_better", "warning": 0.5, "critical": 1.0},
    "tool_error_rate": {"direction": "lower_is_better", "warning": 0.02, "critical": 0.05},
    "avg_turns": {"direction": "lower_is_better", "warning": 2.0, "critical": 4.0},
    "context_relevance": {"direction": "higher_is_better", "warning": -0.10, "critical": -0.20},
}


def load_data(path: str) -> dict:
    """Load and validate comparison data; exit 2 on anything unusable."""
    try:
        data = json.loads(read_text(path))
    except ValueError as exc:
        die(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        die(f"{path}: expected a JSON object with 'baseline' and 'current'")
    for period in ("baseline", "current"):
        block = data.get(period)
        sessions = block.get("sessions") if isinstance(block, dict) else None
        if not isinstance(sessions, list) or not sessions:
            die(f"{path}: '{period}.sessions' must be a non-empty list")
        if not all(isinstance(x, dict) for x in sessions):
            die(f"{path}: every entry in '{period}.sessions' must be an object")
    if not isinstance(data.get("changes", []), list):
        die(f"{path}: 'changes' must be a list")
    return data


def compute_metrics(sessions: list) -> dict:
    """Aggregate metrics. A metric with no data behind it is None, never 0."""
    total = len(sessions)
    successes = sum(1 for s in sessions if s.get("outcome") == "SUCCESS")
    first_attempt = sum(1 for s in sessions
                        if s.get("outcome") == "SUCCESS" and as_number(s.get("corrections")) == 0)
    has = lambda key: [s for s in sessions if isinstance(s.get(key), (int, float)) and not isinstance(s.get(key), bool)]  # noqa: E731
    corr, turns = has("corrections"), has("turns")
    tool_calls = sum(s["tool_calls"] for s in has("tool_calls"))
    tool_errors = sum(s["tool_errors"] for s in has("tool_errors"))
    ctx_retrieved = sum(s["context_items_retrieved"] for s in has("context_items_retrieved"))
    ctx_used = sum(as_number(s.get("context_items_used")) for s in has("context_items_retrieved"))
    return {
        "total_sessions": total,
        "success_rate": round(successes / total, 4),
        "first_attempt_rate": round(first_attempt / total, 4) if corr else None,
        "avg_corrections": round(sum(s["corrections"] for s in corr) / len(corr), 3) if corr else None,
        "avg_turns": round(sum(s["turns"] for s in turns) / len(turns), 2) if turns else None,
        "tool_error_rate": round(tool_errors / tool_calls, 4) if tool_calls else None,
        "context_relevance": round(ctx_used / ctx_retrieved, 4) if ctx_retrieved else None,
        "outcome_distribution": {
            outcome: sum(1 for s in sessions if s.get("outcome") == outcome)
            for outcome in ["SUCCESS", "PARTIAL", "FAILURE", "REJECTION", "TIMEOUT", "ERROR"]
            if any(s.get("outcome") == outcome for s in sessions)
        },
    }


def compute_per_task_metrics(sessions: list) -> dict:
    """Compute metrics broken down by task type."""
    by_type = defaultdict(list)
    for s in sessions:
        by_type[s.get("task_type", "unknown")].append(s)
    return {tt: compute_metrics(ss) for tt, ss in by_type.items()}


def classify_delta(metric_name: str, delta: float) -> str:
    """Classify a metric delta as ok, warning, or critical."""
    threshold = REGRESSION_THRESHOLDS.get(metric_name)
    if not threshold:
        return "unknown"

    # Express every metric as "how much worse did it get" (positive = worse), then compare to the
    # threshold magnitudes. (The old comparison treated any lower-is-better delta, even 0, as critical.)
    worse_by = -delta if threshold["direction"] == "higher_is_better" else delta
    if worse_by >= abs(threshold["critical"]):
        return "critical"
    if worse_by >= abs(threshold["warning"]):
        return "warning"
    return "ok"


FIXES = {
    "first_attempt_rate": "Find sessions that succeeded only after corrections and capture the correction as a rule.",
    "success_rate": "Open the FAILURE/ERROR sessions in the current period and compare them with the baseline.",
    "avg_corrections": "Check the rule added just before the current period; disable it with rule_manager.py demote.",
    "tool_error_rate": "Find the tool calls that errored in the current period; a new rule may be steering calls wrongly.",
    "avg_turns": "Check whether a new rule makes the agent ask or verify more; demote it if it adds turns without fewer corrections.",
    "context_relevance": "Memory is retrieving items that go unused; run memory_health_checker.py and prune stale entries.",
}


def fix_for(metric):
    return FIXES.get(metric, "")


def small_sample_warnings(data):
    """Heuristic: under 5 sessions in a period makes any delta noisy."""
    return [f"{p}: only {len(data[p]['sessions'])} sessions; treat deltas as noise below 5 (internal heuristic)"
            for p in ("baseline", "current") if len(data[p]["sessions"]) < 5]


NUMERIC_FIELDS = ("corrections", "turns", "tool_calls", "tool_errors",
                  "context_items_retrieved", "context_items_used")


def malformed_warnings(data):
    """Name every numeric field present with a non-numeric value; those values are excluded from the metrics."""
    out = []
    for period in ("baseline", "current"):
        for i, s in enumerate(data[period]["sessions"], 1):
            for key in NUMERIC_FIELDS:
                if key in s and (isinstance(s[key], bool) or not isinstance(s[key], (int, float))):
                    out.append(f"{period} session {i}: '{key}' is {json.dumps(s[key])}, not a number; "
                               f"ignored, so the metric may show n/a. Fix the value in the input.")
    return out


def low_confidence(data):
    """Heuristic: fewer than 5 sessions in either period cannot support a regression verdict."""
    return any(len(data[p]["sessions"]) < 5 for p in ("baseline", "current"))


def cmd_compare(args, data: dict) -> dict:
    """Compare baseline vs current metrics and flag regressions."""
    baseline_metrics = compute_metrics(data["baseline"]["sessions"])
    current_metrics = compute_metrics(data["current"]["sessions"])

    comparisons = []
    regressions = []

    for metric in REGRESSION_THRESHOLDS:
        b_val = baseline_metrics.get(metric)
        c_val = current_metrics.get(metric)
        if b_val is None or c_val is None:
            comparisons.append({"metric": metric, "baseline": b_val, "current": c_val, "delta": None,
                                "severity": "not_measurable"})
            continue
        delta = c_val - b_val
        severity = classify_delta(metric, delta)

        entry = {
            "metric": metric,
            "baseline": b_val,
            "current": c_val,
            "delta": round(delta, 4),
            "severity": severity,
            "fix": fix_for(metric),
        }
        comparisons.append(entry)
        if severity in ("warning", "critical"):
            regressions.append(entry)

    # Per-task-type comparison
    baseline_by_task = compute_per_task_metrics(data["baseline"]["sessions"])
    current_by_task = compute_per_task_metrics(data["current"]["sessions"])
    all_tasks = set(list(baseline_by_task.keys()) + list(current_by_task.keys()))

    task_regressions = []
    for tt in sorted(all_tasks):
        b = baseline_by_task.get(tt, {})
        c = current_by_task.get(tt, {})
        if "success_rate" not in b or "success_rate" not in c:
            continue  # task type present in only one period: nothing to compare
        b_rate = b["success_rate"]
        c_rate = c["success_rate"]
        delta = c_rate - b_rate
        if delta < -0.1:
            task_regressions.append({
                "task_type": tt,
                "baseline_success": b_rate,
                "current_success": c_rate,
                "delta": round(delta, 4),
            })

    return {
        "action": "compare",
        "baseline_period": data["baseline"].get("period", "unknown"),
        "current_period": data["current"].get("period", "unknown"),
        "baseline_sessions": baseline_metrics["total_sessions"],
        "current_sessions": current_metrics["total_sessions"],
        "comparisons": comparisons,
        "regressions": regressions,
        "task_regressions": task_regressions,
        "regression_detected": len(regressions) > 0,
        "warnings": malformed_warnings(data) + small_sample_warnings(data),
        "low_confidence": low_confidence(data),
        "changes_applied": data.get("changes", []),
    }


def cmd_diagnose(args, data: dict) -> dict:
    """Diagnose a specific metric regression by analyzing contributing factors."""
    metric = args.metric
    if metric not in REGRESSION_THRESHOLDS:
        return {"action": "diagnose", "error": f"Unknown metric: {metric}. Valid: {list(REGRESSION_THRESHOLDS.keys())}"}

    baseline_sessions = data["baseline"]["sessions"]
    current_sessions = data["current"]["sessions"]
    baseline_metrics = compute_metrics(baseline_sessions)
    current_metrics = compute_metrics(current_sessions)

    b_val = baseline_metrics.get(metric)
    c_val = current_metrics.get(metric)
    if b_val is None or c_val is None:
        die(f"metric '{metric}' cannot be measured: the sessions lack the fields it needs")
    delta = c_val - b_val
    severity = classify_delta(metric, delta)

    # Identify which task types contributed most to the regression
    baseline_by_task = compute_per_task_metrics(baseline_sessions)
    current_by_task = compute_per_task_metrics(current_sessions)

    contributing_tasks = []
    for tt in set(list(baseline_by_task.keys()) + list(current_by_task.keys())):
        b = baseline_by_task.get(tt, {}).get(metric)
        c = current_by_task.get(tt, {}).get(metric)
        if b is None or c is None:
            continue
        task_delta = c - b
        task_severity = classify_delta(metric, task_delta)
        if task_severity != "ok":
            contributing_tasks.append({
                "task_type": tt,
                "baseline": b,
                "current": c,
                "delta": round(task_delta, 4),
                "severity": task_severity,
            })

    contributing_tasks.sort(key=lambda x: abs(x["delta"]), reverse=True)

    # Generate recommendations
    recommendations = []
    changes = data.get("changes", [])

    if severity == "critical":
        recommendations.append("ROLLBACK: revert the most recent rule change (python3 scripts/rule_manager.py demote "
                               "--id <rule-id> --reason \"regression in " + metric + "\" --retire)")
    if contributing_tasks:
        top = contributing_tasks[0]
        recommendations.append(f"INVESTIGATE: '{top['task_type']}' tasks show largest change in {metric} ({top['delta']:+.4g})")
    if changes:
        recommendations.append(f"REVIEW: {len(changes)} changes applied between periods -- test each in isolation")
    recommendations.append(f"MONITOR: re-run compare after the next 5 sessions following any fix")

    return {
        "action": "diagnose",
        "metric": metric,
        "baseline_value": b_val,
        "current_value": c_val,
        "delta": round(delta, 4),
        "severity": severity,
        "contributing_tasks": contributing_tasks,
        "changes_between_periods": changes,
        "recommendations": recommendations,
        "fix": fix_for(metric),
    }


def cmd_report(args, data: dict) -> dict:
    """Generate a full regression report combining comparison and diagnosis."""
    compare_result = cmd_compare(args, data)

    diagnosed = []
    for reg in compare_result["regressions"]:
        diag_args = argparse.Namespace(metric=reg["metric"], input=args.input)
        diagnosis = cmd_diagnose(diag_args, data)
        diagnosed.append(diagnosis)

    overall_status = "PASS"
    if any(r["severity"] == "critical" for r in compare_result["regressions"]):
        overall_status = "CRITICAL"
    elif compare_result["regressions"]:
        overall_status = "WARNING"

    return {
        "action": "report",
        "overall_status": overall_status,
        "warnings": compare_result["warnings"],
        "low_confidence": compare_result["low_confidence"],
        "baseline_period": compare_result["baseline_period"],
        "current_period": compare_result["current_period"],
        "summary": {
            "total_metrics_checked": len(compare_result["comparisons"]),
            "regressions_found": len(compare_result["regressions"]),
            "critical_regressions": sum(1 for r in compare_result["regressions"] if r["severity"] == "critical"),
            "warning_regressions": sum(1 for r in compare_result["regressions"] if r["severity"] == "warning"),
            "task_type_regressions": len(compare_result["task_regressions"]),
        },
        "comparisons": compare_result["comparisons"],
        "diagnoses": diagnosed,
        "changes_applied": compare_result["changes_applied"],
        "generated_at": datetime.now().isoformat(),
    }


def metric_row(c, indent, width):
    tag = {"ok": "OK", "warning": "WARN", "critical": "CRIT", "not_measurable": "n/a"}.get(c["severity"], "?")
    if c["delta"] is None:
        cell = lambda v: f"{'n/a' if v is None else format(v, '.4f'):>10}"  # noqa: E731
        return f"{indent}{c['metric']:<25} {cell(c['baseline'])} {cell(c['current'])} {'n/a':>10} {tag:>{width}}"
    return (f"{indent}{c['metric']:<25} {c['baseline']:>10.4f} {c['current']:>10.4f} "
            f"{c['delta']:>+10.4f} {tag:>{width}}")


def format_human(result: dict) -> str:
    """Format result for human-readable output."""
    action = result.get("action", "unknown")
    lines = []

    if "error" in result:
        return f"Error: {result['error']}"

    if action == "compare":
        status = "REGRESSION DETECTED" if result["regression_detected"] else "NO REGRESSION"
        if result["regression_detected"] and result.get("low_confidence"):
            status = (f"POSSIBLE REGRESSION, LOW CONFIDENCE (n={result['baseline_sessions']} vs "
                      f"{result['current_sessions']} sessions; need 5+ per period to trust it)")
        lines.append(f"Regression Comparison: {status}")
        for w in result.get("warnings", []):
            lines.append(f"  note: {w}")
        lines.append(f"  Baseline: {result['baseline_period']} ({result['baseline_sessions']} sessions)")
        lines.append(f"  Current:  {result['current_period']} ({result['current_sessions']} sessions)")
        lines.append("")
        lines.append(f"{'Metric':<25} {'Baseline':>10} {'Current':>10} {'Delta':>10} {'Status':>10}")
        lines.append("-" * 70)
        for c in result["comparisons"]:
            lines.append(metric_row(c, "", 10))
        if result["task_regressions"]:
            lines.append("")
            lines.append("Task-Level Regressions:")
            for tr in result["task_regressions"]:
                lines.append(f"  {tr['task_type']}: {tr['baseline_success']:.0%} -> {tr['current_success']:.0%} ({tr['delta']:+.1%})")
        if result["changes_applied"]:
            lines.append("")
            lines.append("Changes Applied Between Periods:")
            for ch in result["changes_applied"]:
                lines.append(f"  [{ch.get('type', '?')}] {ch.get('description', '')}")

    elif action == "diagnose":
        lines.append(f"Diagnosis: {result['metric']}")
        lines.append(f"  Severity: {result['severity'].upper()}")
        lines.append(f"  Baseline: {result['baseline_value']:.4f}")
        lines.append(f"  Current:  {result['current_value']:.4f}")
        lines.append(f"  Delta:    {result['delta']:+.4f}")
        if result["contributing_tasks"]:
            lines.append("")
            lines.append("Contributing Task Types:")
            for ct in result["contributing_tasks"]:
                lines.append(f"  {ct['task_type']}: {ct['baseline']:.4f} -> {ct['current']:.4f} ({ct['delta']:+.4f}) [{ct['severity']}]")
        if result["changes_between_periods"]:
            lines.append("")
            lines.append("Changes to Review:")
            for ch in result["changes_between_periods"]:
                lines.append(f"  [{ch.get('type', '?')}] {ch.get('description', '')}")
        lines.append("")
        lines.append("Recommendations:")
        for rec in result["recommendations"]:
            lines.append(f"  -> {rec}")

    elif action == "report":
        lines.append(f"{'=' * 60}")
        lines.append(f"  REGRESSION REPORT: {result['overall_status']}"
                     + (" (LOW CONFIDENCE: under 5 sessions in a period)" if result.get("low_confidence") else ""))
        for w in result.get("warnings", []):
            lines.append(f"  note: {w}")
        lines.append(f"{'=' * 60}")
        lines.append(f"  Baseline: {result['baseline_period']}")
        lines.append(f"  Current:  {result['current_period']}")
        lines.append(f"  Generated: {result['generated_at'][:19]}")
        lines.append("")
        s = result["summary"]
        lines.append(f"  Metrics checked:          {s['total_metrics_checked']}")
        lines.append(f"  Regressions found:        {s['regressions_found']}")
        lines.append(f"    Critical:               {s['critical_regressions']}")
        lines.append(f"    Warning:                {s['warning_regressions']}")
        lines.append(f"  Task-type regressions:    {s['task_type_regressions']}")
        lines.append("")
        lines.append("Metric Details:")
        lines.append(f"  {'Metric':<25} {'Baseline':>10} {'Current':>10} {'Delta':>10} {'Status':>8}")
        lines.append("  " + "-" * 66)
        for c in result["comparisons"]:
            lines.append(metric_row(c, "  ", 8))
        for diag in result.get("diagnoses", []):
            lines.append("")
            lines.append(f"  --- Diagnosis: {diag['metric']} [{diag['severity'].upper()}] ---")
            if diag.get("contributing_tasks"):
                for ct in diag["contributing_tasks"]:
                    lines.append(f"    {ct['task_type']}: {ct['delta']:+.4f} [{ct['severity']}]")
            for rec in diag.get("recommendations", []):
                lines.append(f"    -> {rec}")
        if result["changes_applied"]:
            lines.append("")
            lines.append("  Changes Applied:")
            for ch in result["changes_applied"]:
                lines.append(f"    [{ch.get('type', '?')}] {ch.get('description', '')}")

    return "\n".join(lines)


def exit_code(result):
    if result["action"] == "compare":
        return 1 if result["regression_detected"] else 0
    if result["action"] == "diagnose":
        return 1 if result["severity"] in ("warning", "critical") else 0
    return 1 if result["overall_status"] != "PASS" else 0


def verdict_line(result):
    if result["action"] == "compare":
        n = len(result["regressions"])
    elif result["action"] == "diagnose":
        n = 1 if result["severity"] in ("warning", "critical") else 0
    else:
        n = result["summary"]["regressions_found"]
    if n:
        fixes = [c["fix"] for c in result.get("regressions", result.get("comparisons", []))
                 if c.get("severity") in ("warning", "critical") and c.get("fix")]
        if result["action"] == "diagnose" and result.get("fix"):
            fixes = [result["fix"]]
        lc = " (low confidence: fewer than 5 sessions in a period, collect more before acting)" \
            if result.get("low_confidence") else ""
        return f"\nFIX {n} regression{'s' if n != 1 else ''}{lc}" + "".join(f"\n  - {f}" for f in fixes[:3])
    return "\nPASS: no regression beyond the thresholds"


def main():
    parser = argparse.ArgumentParser(
        description="Regression Detector - Compare before/after performance metrics",
        epilog="Exit codes: 0 no regression, 1 regression found, 2 unusable input.",
    )
    add_format(parser)
    sub = parser.add_subparsers(dest="command", help="Available commands")

    p = sub.add_parser("compare", help="Compare baseline vs current metrics")
    p.add_argument("--input", required=True, help="Path to metrics JSON file")
    add_format(p, nested=True)

    p = sub.add_parser("diagnose", help="Diagnose a specific metric regression")
    p.add_argument("--input", required=True, help="Path to metrics JSON file")
    p.add_argument("--metric", required=True, choices=list(REGRESSION_THRESHOLDS.keys()), help="Metric to diagnose")
    add_format(p, nested=True)

    p = sub.add_parser("report", help="Generate full regression report")
    p.add_argument("--input", required=True, help="Path to metrics JSON file")
    add_format(p, nested=True)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(2)

    data = load_data(args.input)
    commands = {"compare": cmd_compare, "diagnose": cmd_diagnose, "report": cmd_report}
    result = commands[args.command](args, data)
    result["read"] = {"baseline_sessions": len(data["baseline"]["sessions"]),
                      "current_sessions": len(data["current"]["sessions"])}
    text = format_human(result) + "\n" + verdict_line(result)
    finish(args, result, text, exit_code(result))


if __name__ == "__main__":
    main()
