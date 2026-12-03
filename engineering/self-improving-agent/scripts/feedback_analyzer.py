#!/usr/bin/env python3
"""Feedback Analyzer - Analyze feedback logs to extract patterns and improvement opportunities.

Reads feedback log files (JSON array or JSONL) containing agent session outcomes and reports
success rates, failure patterns and improvement opportunities, each with the entries it came
from and a concrete next step.

Expected log entry format (only "outcome" is required):
{
    "session_id": "abc123",
    "timestamp": "2026-03-15T10:30:00",
    "task_type": "code-review",
    "outcome": "SUCCESS|PARTIAL|FAILURE|REJECTION|TIMEOUT|ERROR",
    "corrections": 0,
    "turns": 5,
    "tools_used": ["Read", "Edit", "Bash"],
    "tool_errors": 0,
    "notes": "optional description"
}

Usage:
    python3 feedback_analyzer.py analyze --input feedback.jsonl
    python3 feedback_analyzer.py patterns --input feedback.jsonl --min-count 3
    python3 feedback_analyzer.py trends --input feedback.jsonl --window 7
    python3 feedback_analyzer.py opportunities --input feedback.jsonl --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, no usable entries).
"""

import argparse
import sys
from collections import Counter, defaultdict
from datetime import timedelta

from common import add_format, as_number, die, finish, load_records, parse_ts

VALID_OUTCOMES = ["SUCCESS", "PARTIAL", "FAILURE", "REJECTION", "TIMEOUT", "ERROR"]

# Internal heuristics, not published benchmarks: tune them to your own baseline.
THRESHOLDS = {
    "first_attempt_success": 0.70,
    "corrections_per_task": 2.0,
    "tool_error_rate": 0.05,
}


def load_feedback(path):
    """Load entries; returns (entries, skipped_line_numbers)."""
    entries, skipped = load_records(path, require="outcome")
    for e in entries:
        e["_dt"] = parse_ts(e.get("timestamp"))
    return entries, skipped


def num(e, key):
    """A recorded number, or None when the field is missing or not numeric (never defaulted to 0)."""
    v = e.get(key)
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) else v


def is_first_attempt(e):
    return e.get("outcome") == "SUCCESS" and num(e, "corrections") == 0


def recorded(entries, key):
    return [v for v in (num(e, key) for e in entries) if v is not None]


def mean(values):
    return sum(values) / len(values) if values else None


def missing_field_findings(entries):
    """Finding when no entry records corrections or turns: those metrics cannot be computed."""
    out = []
    for key in ("corrections", "turns"):
        if not recorded(entries, key):
            out.append({
                "rule": f"no_{key}_recorded",
                "quote": f"0 of {len(entries)} entries have a numeric '{key}' field; "
                         f"{'first-attempt success and correction metrics' if key == 'corrections' else 'turn metrics'} "
                         f"cannot be measured",
                "threshold": f"at least one entry with a numeric '{key}'",
                "fix": f"Log '{key}' on every entry, e.g. {{\"outcome\":\"SUCCESS\",\"{key}\":"
                       f"{'0' if key == 'corrections' else '5'}}}.",
            })
    return out


def fmt(v, spec):
    return "n/a (not recorded)" if v is None else format(v, spec)


def tools_of(e):
    tools = e.get("tools_used")
    return [t for t in tools if isinstance(t, str)] if isinstance(tools, list) else []


def note_of(e):
    return str(e.get("notes") or e.get("feedback") or "")


def label(e, index):
    return str(e.get("session_id") or f"entry {index}")


def cmd_analyze(args, entries):
    total = len(entries)
    outcome_counts = Counter(str(e.get("outcome", "UNKNOWN")) for e in entries)
    with_corr = [e for e in entries if num(e, "corrections") is not None]
    first_attempt = sum(1 for e in with_corr if is_first_attempt(e))
    avg_corrections = mean(recorded(entries, "corrections"))
    avg_turns = mean(recorded(entries, "turns"))
    # tools_used lists tools, not calls, so the error rate is errors per listed tool use (a proxy).
    tool_uses = sum(len(tools_of(e)) for e in entries)
    tool_errors = sum(as_number(e.get("tool_errors")) for e in entries)
    tool_error_rate = tool_errors / tool_uses if tool_uses else None

    breakdown = {}
    for tt in sorted({str(e.get("task_type", "unknown")) for e in entries}):
        group = [e for e in entries if str(e.get("task_type", "unknown")) == tt]
        n = len(group)
        gc = [e for e in group if num(e, "corrections") is not None]
        gavg = mean(recorded(group, "corrections"))
        breakdown[tt] = {
            "total": n,
            "success_rate": round(sum(1 for e in group if e.get("outcome") == "SUCCESS") / n, 3),
            "first_attempt_rate": round(sum(1 for e in gc if is_first_attempt(e)) / len(gc), 3) if gc else None,
            "avg_corrections": None if gavg is None else round(gavg, 2),
        }

    findings = missing_field_findings(entries)
    fa_rate = first_attempt / len(with_corr) if with_corr else None
    measurable = {k: v for k, v in breakdown.items() if v["first_attempt_rate"] is not None}
    if fa_rate is not None and fa_rate < THRESHOLDS["first_attempt_success"]:
        worst = min(measurable.items(), key=lambda kv: kv[1]["first_attempt_rate"])
        findings.append({
            "rule": "first_attempt_success",
            "quote": f"{first_attempt} of {len(with_corr)} entries with recorded corrections succeeded with 0 corrections ({fa_rate:.0%}); "
                     f"lowest task type: {worst[0]} at {worst[1]['first_attempt_rate']:.0%} (n={worst[1]['total']})",
            "threshold": f"{THRESHOLDS['first_attempt_success']:.0%} (internal heuristic)",
            "fix": f"python3 scripts/feedback_analyzer.py patterns --input <file> --min-count 2, then record the "
                   f"correction for '{worst[0]}' with: python3 scripts/rule_manager.py add --rule \"<the correction>\" "
                   f"--source observed",
        })
    if avg_corrections is not None and avg_corrections > THRESHOLDS["corrections_per_task"]:
        findings.append({
            "rule": "corrections_per_task",
            "quote": f"average {avg_corrections:.2f} corrections per entry across {len(recorded(entries, 'corrections'))} entries",
            "threshold": f"{THRESHOLDS['corrections_per_task']} (internal heuristic)",
            "fix": "Review the entries with the most corrections and capture each correction as a rule candidate.",
        })
    if tool_error_rate is not None and tool_error_rate > THRESHOLDS["tool_error_rate"]:
        failing = Counter(t for e in entries if as_number(e.get("tool_errors")) > 0 for t in tools_of(e))
        findings.append({
            "rule": "tool_error_rate",
            "quote": f"{int(tool_errors)} tool errors over {tool_uses} listed tool uses ({tool_error_rate:.1%}); "
                     f"tools in sessions with errors: {', '.join(t for t, _ in failing.most_common(3)) or 'none listed'}",
            "threshold": f"{THRESHOLDS['tool_error_rate']:.0%} (internal heuristic)",
            "fix": "Open the sessions with tool_errors > 0 and fix the failing call (path, permission, argument) "
                   "before adding any rule.",
        })

    return {
        "action": "analyze",
        "total_entries": total,
        "outcome_distribution": dict(outcome_counts),
        "success_rate": round(outcome_counts.get("SUCCESS", 0) / total, 3),
        "first_attempt_success_rate": None if fa_rate is None else round(fa_rate, 3),
        "avg_corrections": None if avg_corrections is None else round(avg_corrections, 2),
        "avg_turns": None if avg_turns is None else round(avg_turns, 2),
        "entries_with_corrections": len(with_corr),
        "entries_with_turns": len(recorded(entries, "turns")),
        "tool_error_rate": None if tool_error_rate is None else round(tool_error_rate, 4),
        "task_breakdown": breakdown,
        "findings": findings,
    }


def cmd_patterns(args, entries):
    min_count = args.min_count
    failures = defaultdict(list)
    for i, e in enumerate(entries, 1):
        if e.get("outcome") in ("FAILURE", "REJECTION", "ERROR"):
            failures[str(e.get("task_type", "unknown"))].append({
                "entry": label(e, i), "outcome": e["outcome"], "notes": note_of(e),
            })
    recurring_failures = {k: v for k, v in failures.items() if len(v) >= min_count}

    corrections = defaultdict(list)
    for e in entries:
        c = num(e, "corrections")
        if c is not None and c > 0:
            corrections[str(e.get("task_type", "unknown"))].append(c)
    high_correction = {
        tt: {"occurrences": len(c), "avg_corrections": round(sum(c) / len(c), 2), "max_corrections": max(c)}
        for tt, c in corrections.items() if len(c) >= min_count
    }

    tool_errors = Counter()
    for e in entries:
        if as_number(e.get("tool_errors")) > 0:
            tool_errors.update(tools_of(e))
    strong = Counter(str(e.get("task_type", "unknown")) for e in entries if is_first_attempt(e))

    findings = missing_field_findings(entries)[:1]
    for tt, items in recurring_failures.items():
        notes = [n["notes"] for n in items if n["notes"]][:2]
        findings.append({
            "rule": "recurring_failure",
            "quote": f"{tt}: {len(items)} failures ({', '.join(n['entry'] for n in items[:4])})"
                     + (f"; notes: {' | '.join(notes)}" if notes else ""),
            "threshold": f"{min_count} occurrences (--min-count)",
            "fix": f"python3 scripts/rule_manager.py add --rule \"<what prevents the '{tt}' failure>\" "
                   f"--source observed --category other",
        })
    for tt, stats in high_correction.items():
        findings.append({
            "rule": "high_correction_task",
            "quote": f"{tt}: {stats['occurrences']} entries needed corrections (avg {stats['avg_corrections']}, "
                     f"max {stats['max_corrections']})",
            "threshold": f"{min_count} occurrences (--min-count)",
            "fix": f"Write the repeated '{tt}' correction down as one rule and add it with rule_manager.py add.",
        })
    return {
        "action": "patterns",
        "min_count_threshold": min_count,
        "recurring_failures": recurring_failures,
        "high_correction_tasks": high_correction,
        "tool_error_frequency": dict(tool_errors),
        "strong_success_areas": dict(strong),
        "findings": findings,
    }


def cmd_trends(args, entries):
    window_days = args.window
    if window_days < 1:
        die("--window must be at least 1 day")
    dated = sorted((e for e in entries if e.get("_dt")), key=lambda e: e["_dt"])
    if not dated:
        die("no entry has a parseable ISO 'timestamp', so there is no time axis to analyze")
    start, end = dated[0]["_dt"], dated[-1]["_dt"]
    windows, current = [], start
    while current <= end:
        window_end = current + timedelta(days=window_days)
        group = [e for e in dated if current <= e["_dt"] < window_end]
        if group:
            n = len(group)
            gc = [e for e in group if num(e, "corrections") is not None]
            windows.append({
                "period_start": current.isoformat(),
                "period_end": window_end.isoformat(),
                "entries": n,
                "success_rate": round(sum(1 for e in group if e.get("outcome") == "SUCCESS") / n, 3),
                "first_attempt_rate": (round(sum(1 for e in gc if is_first_attempt(e)) / len(gc), 3) if gc else None),
                "avg_corrections": None if not gc else round(mean(recorded(group, "corrections")), 2),
                "avg_turns": None if not recorded(group, "turns") else round(mean(recorded(group, "turns")), 2),
            })
        current = window_end

    signals, findings = [], []
    if len(windows) < 2:
        signals.append("NOT ENOUGH DATA: need entries spanning at least two windows to compare")
    else:
        half = len(windows) // 2
        first, second = windows[:half], windows[half:]
        def avg(ws, k):
            vals = [w[k] for w in ws if w[k] is not None]
            return sum(vals) / len(vals) if vals else None
        fa1, fa2 = avg(first, "first_attempt_rate"), avg(second, "first_attempt_rate")
        delta = None if fa1 is None or fa2 is None else fa2 - fa1
        if delta is None:
            signals.append("NOT MEASURABLE: 'corrections' is not recorded in both halves of the log")
            findings.extend(missing_field_findings(entries)[:1])
        elif delta > 0.05:
            signals.append(f"IMPROVING: first-attempt success {delta:+.1%}")
        elif delta < -0.05:
            msg = f"first-attempt success {delta:+.1%} between the first and second half of the log"
            signals.append(f"DEGRADING: {msg}")
            findings.append({
                "rule": "first_attempt_trend",
                "quote": f"{windows[0]['period_start'][:10]} to {windows[-1]['period_end'][:10]}: {msg}",
                "threshold": "drop of more than 5 points (internal heuristic)",
                "fix": "List rules or memory changes made in the later windows and test each with "
                       "python3 scripts/regression_detector.py compare --input <metrics.json>.",
            })
        else:
            signals.append("STABLE: first-attempt success unchanged")
        c1, c2 = avg(first, "avg_corrections"), avg(second, "avg_corrections")
        corr_delta = 0 if c1 is None or c2 is None else c2 - c1
        if corr_delta > 0.3:
            signals.append(f"WARNING: average corrections up {corr_delta:+.2f}")
            findings.append({
                "rule": "corrections_trend",
                "quote": f"average corrections per entry rose {corr_delta:+.2f} between halves of the log",
                "threshold": "rise of more than 0.3 (internal heuristic)",
                "fix": "Look at the most recent windows for the task type that gained corrections, then capture it.",
            })
        elif corr_delta < -0.3:
            signals.append(f"IMPROVING: average corrections {corr_delta:+.2f}")
    return {
        "action": "trends",
        "window_days": window_days,
        "undated_entries_ignored": len(entries) - len(dated),
        "total_periods": len(windows),
        "windows": windows,
        "trend_signals": signals,
        "findings": findings,
    }


def cmd_opportunities(args, entries):
    opportunities = []
    outcomes = defaultdict(lambda: {"total": 0, "success": 0, "failures": []})
    for e in entries:
        tt = str(e.get("task_type", "unknown"))
        outcomes[tt]["total"] += 1
        if e.get("outcome") == "SUCCESS":
            outcomes[tt]["success"] += 1
        elif e.get("outcome") in ("FAILURE", "REJECTION"):
            outcomes[tt]["failures"].append(note_of(e))
    for tt, d in outcomes.items():
        rate = d["success"] / d["total"]
        if rate < 0.6 and d["total"] >= 3:
            opportunities.append({
                "type": "low_success_task", "priority": "high", "task_type": tt,
                "evidence": f"{d['success']} of {d['total']} '{tt}' entries succeeded ({rate:.0%})",
                "recommendation": f"python3 scripts/rule_manager.py add --rule \"<how to avoid the '{tt}' failure>\" "
                                  f"--source observed",
                "failure_notes": [n for n in d["failures"] if n][:3],
            })

    by_type = defaultdict(list)
    for e in entries:
        if num(e, "corrections") is not None:
            by_type[str(e.get("task_type", "unknown"))].append(num(e, "corrections"))
    for tt, corrs in by_type.items():
        avg = sum(corrs) / len(corrs)
        if avg > 1.5 and len(corrs) >= 3:
            opportunities.append({
                "type": "high_correction_task", "priority": "medium", "task_type": tt,
                "evidence": f"'{tt}': {sum(corrs)} corrections over {len(corrs)} entries (avg {avg:.2f})",
                "recommendation": f"Capture the repeated '{tt}' correction, then promote it: "
                                  f"python3 scripts/rule_promoter.py --memory <MEMORY.md> --list-candidates",
            })

    uses, errored = Counter(), Counter()
    for e in entries:
        for tool in tools_of(e):
            uses[tool] += 1
            if as_number(e.get("tool_errors")) > 0:
                errored[tool] += 1
    for tool, n in uses.items():
        rate = errored[tool] / n
        if rate > 0.1 and n >= 5:
            opportunities.append({
                "type": "tool_reliability", "priority": "medium", "tool": tool,
                "evidence": f"{errored[tool]} of {n} sessions using '{tool}' had tool errors ({rate:.0%}; "
                            f"attributed per session, not per call)",
                "recommendation": f"Open those sessions and find which '{tool}' call failed before adding a rule.",
            })

    timeouts = sum(1 for e in entries if e.get("outcome") == "TIMEOUT")
    if timeouts >= 2:
        opportunities.append({
            "type": "timeout_pattern", "priority": "high",
            "evidence": f"{timeouts} entries ended in TIMEOUT",
            "recommendation": "Split the timed-out tasks into smaller steps and write the scope limit into the task template.",
        })

    for f in missing_field_findings(entries)[:1]:
        opportunities.append({"type": "no_corrections_recorded", "priority": "high",
                              "evidence": f["quote"], "recommendation": f["fix"]})
    order = {"high": 0, "medium": 1, "low": 2}
    opportunities.sort(key=lambda o: order.get(o["priority"], 3))
    return {"action": "opportunities", "count": len(opportunities), "opportunities": opportunities,
            "findings": opportunities}


def format_human(result, read_note):
    action = result["action"]
    lines = [read_note]

    if action == "analyze":
        tre = result["tool_error_rate"]
        lines += [f"Feedback Analysis ({result['total_entries']} entries)", "=" * 50,
                  f"  Success rate:           {result['success_rate']:.1%}",
                  "  First-attempt success:  " + ("n/a (not recorded)" if result["first_attempt_success_rate"] is None
                                              else f"{result['first_attempt_success_rate']:.1%}"),
                  f"  Avg corrections/task:   {fmt(result['avg_corrections'], '.2f')}",
                  f"  Avg turns/task:         {fmt(result['avg_turns'], '.1f')}",
                  "  Tool error rate:        " + ("not measurable (no tools_used listed)" if tre is None else f"{tre:.2%}"),
                  "", "Outcome Distribution:"]
        for outcome, count in sorted(result["outcome_distribution"].items()):
            lines.append(f"  {outcome:<12} {count:>4}  {'#' * min(count, 40)}")
        lines += ["", "Per-Task Breakdown:"]
        for tt, s in result["task_breakdown"].items():
            lines.append(f"  {tt}: {s['total']} tasks, {s['success_rate']:.0%} success, "
                         f"{fmt(s['avg_corrections'], '.1f')} avg corrections")
    elif action == "patterns":
        lines += ["Feedback Patterns", "=" * 50]
        if result["recurring_failures"]:
            lines.append("Recurring Failures:")
            for tt, items in result["recurring_failures"].items():
                lines.append(f"  {tt}: {len(items)} occurrences")
        if result["high_correction_tasks"]:
            lines.append("High-Correction Tasks:")
            for tt, s in result["high_correction_tasks"].items():
                lines.append(f"  {tt}: avg {s['avg_corrections']} corrections ({s['occurrences']} occurrences)")
        if result["strong_success_areas"]:
            lines.append("Strong Areas (first-attempt success):")
            for tt, n in sorted(result["strong_success_areas"].items(), key=lambda kv: -kv[1]):
                lines.append(f"  {tt}: {n} first-attempt successes")
    elif action == "trends":
        lines += [f"Trend Analysis ({result['window_days']}-day windows)", "=" * 50]
        if result["undated_entries_ignored"]:
            lines.append(f"  ({result['undated_entries_ignored']} entries without a usable timestamp ignored)")
        for w in result["windows"]:
            lines.append(f"  {w['period_start'][:10]} - {w['period_end'][:10]}: {w['entries']} entries, "
                         f"{w['success_rate']:.0%} success, {fmt(w['avg_corrections'], '.1f')} avg corrections")
        lines += [""] + [f"  >> {s}" for s in result["trend_signals"]]
    elif action == "opportunities":
        lines += [f"Improvement Opportunities ({result['count']} found)", "=" * 50]
        for i, o in enumerate(result["opportunities"], 1):
            lines += [f"\n  {i}. [{o['priority'].upper()}] {o['type']}", f"     Evidence: {o['evidence']}",
                      f"     Fix: {o['recommendation']}"]
        return "\n".join(lines) + verdict(result)

    findings = result["findings"]
    if findings and action != "opportunities":
        lines.append("")
        lines.append("Findings:")
        for i, f in enumerate(findings[:3], 1):
            lines += [f"  {i}. {f['rule']}: {f['quote']}", f"     Threshold: {f['threshold']}", f"     Fix: {f['fix']}"]
        if len(findings) > 3:
            lines.append(f"  (+{len(findings) - 3} more in --format json)")
    return "\n".join(lines) + verdict(result)


def verdict(result):
    n = len(result["findings"])
    return f"\n\nFIX {n} issue{'s' if n != 1 else ''}" if n else "\n\nPASS"


def main():
    parser = argparse.ArgumentParser(
        description="Feedback Analyzer - Extract patterns and opportunities from agent feedback logs",
    )
    add_format(parser)
    sub = parser.add_subparsers(dest="command", help="Available commands")

    p = sub.add_parser("analyze", help="Summary statistics of feedback data")
    p.add_argument("--input", required=True, help="Path to feedback log file (JSON array or JSONL)")
    add_format(p, nested=True)

    p = sub.add_parser("patterns", help="Extract recurring patterns")
    p.add_argument("--input", required=True, help="Path to feedback log file")
    p.add_argument("--min-count", type=int, default=3, help="Minimum occurrences to flag a pattern (default: 3)")
    add_format(p, nested=True)

    p = sub.add_parser("trends", help="Analyze trends over time")
    p.add_argument("--input", required=True, help="Path to feedback log file")
    p.add_argument("--window", type=int, default=7, help="Window size in days (default: 7)")
    add_format(p, nested=True)

    p = sub.add_parser("opportunities", help="Identify improvement opportunities")
    p.add_argument("--input", required=True, help="Path to feedback log file")
    add_format(p, nested=True)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(2)

    entries, skipped = load_feedback(args.input)
    commands = {"analyze": cmd_analyze, "patterns": cmd_patterns, "trends": cmd_trends,
                "opportunities": cmd_opportunities}
    result = commands[args.command](args, entries)
    result["read"] = {"entries": len(entries), "skipped_lines": skipped}
    note = f"Read {len(entries)} entries from {args.input}" + (
        f"; skipped {len(skipped)} unusable line(s): {skipped[:5]}" if skipped else "")
    finish(args, result, format_human(result, note), 1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
