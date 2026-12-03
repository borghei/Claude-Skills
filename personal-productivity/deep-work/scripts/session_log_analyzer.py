#!/usr/bin/env python3
"""Analyse a deep-work session log for volume, quality, and trend.

Reads logged focus sessions and reports weekly deep-work volume, session-length
distribution, interruption rate, plan-vs-actual drift, single-artefact
adherence, and whether the practice is improving or decaying. Deterministic: no
clock reads, no network, no randomness.

Exit codes: 0 no structural findings, 1 at least one finding, 2 unusable input
(missing file, bad JSON, empty log, bad date or number).

Usage:
    python3 session_log_analyzer.py --input assets/sample_sessions.json
    python3 session_log_analyzer.py --input sessions.json --weekly-target 600 --format json
"""

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

# All thresholds below are internal heuristics, not measurements of the user.
MIN_VIABLE_BLOCK_MIN = 90
# Heuristic ceiling on average deep-work minutes per active day.
DAILY_CEILING_MIN = 240
# Heuristic starting target; set --weekly-target from your own logged history.
DEFAULT_WEEKLY_TARGET_MIN = 600
# Heuristic: more than one interruption per hour means the block was not defended.
INTERRUPTION_RATE_CEILING = 1.0
# Heuristic: a session that delivers under 80% of its plan counts as short.
DRIFT_FLOOR = 0.8


def load_sessions(path: Path) -> List[Dict[str, Any]]:
    """Load session records from a JSON list or an object with a 'sessions' key."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if "sessions" not in data:
            raise ValueError(
                f"{path.name} is a JSON object with no 'sessions' key "
                f"(found: {', '.join(sorted(data)) or 'nothing'}) — expected a session log")
        sessions = data["sessions"]
    else:
        sessions = data
    if not isinstance(sessions, list):
        raise ValueError("session log must be a JSON list or an object with a 'sessions' list")
    if not sessions:
        raise ValueError("session log is empty — nothing to analyse")
    return sessions


def iso_week(date_str: str) -> str:
    """Return the ISO year-week label for a YYYY-MM-DD date."""
    try:
        parsed = datetime.strptime(str(date_str)[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"bad date {date_str!r} — expected YYYY-MM-DD")
    year, week, _ = parsed.isocalendar()
    return f"{year}-W{week:02d}"


def to_int(session: Dict[str, Any], field: str, required: bool = False) -> Any:
    """Read a non-negative integer field; None when absent and optional."""
    if session.get(field) is None:
        if required:
            raise ValueError(f"session missing required field {field!r}: {session}")
        return None
    try:
        value = int(session[field])
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number, got {session[field]!r}: {session}")
    if value < 0:
        raise ValueError(f"{field} cannot be negative: {session}")
    return value


def normalise(session: Any) -> Dict[str, Any]:
    """Validate one session record; absent optional fields stay None, never defaulted."""
    if not isinstance(session, dict):
        raise ValueError(f"session is not an object: {session!r}")
    if "date" not in session:
        raise ValueError(f"session missing required field 'date': {session}")
    actual = to_int(session, "actual_min", required=True)
    planned = to_int(session, "planned_min")
    interruptions = to_int(session, "interruptions")
    artefacts = session.get("artefacts")
    if artefacts is None:
        artefacts = [session["artefact"]] if session.get("artefact") else None
    return {
        "date": str(session["date"])[:10],
        "week": iso_week(session["date"]),
        "planned_min": planned,
        "actual_min": actual,
        "interruptions": interruptions,
        "artefacts": artefacts,
        "focus_rating": session.get("focus_rating"),
        "viable": actual >= MIN_VIABLE_BLOCK_MIN,
        "completion": round(actual / planned, 2) if planned else None,
        "interruptions_per_hour": (round(interruptions / (actual / 60), 2)
                                   if interruptions is not None and actual >= 15 else None),
    }


def weekly_rollup(sessions: List[Dict[str, Any]], target: int) -> List[Dict[str, Any]]:
    """Aggregate sessions into weekly totals against the volume target."""
    weeks: Dict[str, List[Dict[str, Any]]] = {}
    for session in sessions:
        weeks.setdefault(session["week"], []).append(session)
    rollup: List[Dict[str, Any]] = []
    for week in sorted(weeks):
        group = weeks[week]
        total = sum(s["actual_min"] for s in group)
        rollup.append({
            "week": week,
            "sessions": len(group),
            "total_min": total,
            "viable_sessions": sum(1 for s in group if s["viable"]),
            "median_session_min": int(statistics.median(s["actual_min"] for s in group)),
            "interruptions": sum(s["interruptions"] or 0 for s in group),
            "pct_of_target": round(total / target, 2) if target else 0.0,
            "days_active": len({s["date"] for s in group}),
        })
    return rollup


def trend(weeks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compare the first and second half of the period to detect drift."""
    if len(weeks) < 2:
        return {"direction": "insufficient-data", "change_pct": None,
                "note": "Need at least 2 weeks of sessions to detect a trend."}
    midpoint = len(weeks) // 2
    early = statistics.mean(w["total_min"] for w in weeks[:midpoint])
    late = statistics.mean(w["total_min"] for w in weeks[midpoint:])
    change = (late - early) / early if early else 0.0
    if change > 0.10:
        direction, note = "improving", "Weekly volume is rising; hold the current defence tactics."
    elif change < -0.10:
        direction, note = "decaying", "Volume is falling — check what started encroaching on the blocks."
    else:
        direction, note = "stable", "Volume is holding steady week to week."
    return {"direction": direction, "change_pct": round(change, 3),
            "early_mean_min": round(early), "late_mean_min": round(late), "note": note}


def diagnose(sessions: List[Dict[str, Any]], weeks: List[Dict[str, Any]], target: int,
             tr: Dict[str, Any]) -> List[Dict[str, str]]:
    """Name the specific practice failures; each carries evidence from the log and a fix."""
    findings: List[Dict[str, str]] = []
    total = len(sessions)
    short = [s for s in sessions if not s["viable"]]
    if len(short) / total > 0.4:
        ex = ", ".join(f"{s['date']} ({s['actual_min']} min)" for s in short[:3])
        findings.append({"rule": "short-sessions",
            "evidence": f"{len(short)}/{total} sessions under {MIN_VIABLE_BLOCK_MIN} min, e.g. {ex}",
            "fix": f"Merge the short sessions into one block of at least {MIN_VIABLE_BLOCK_MIN} min per day "
                   "instead of adding more sessions."})

    rated = [s for s in sessions if s["interruptions_per_hour"] is not None]
    rates = [s["interruptions_per_hour"] for s in rated]
    if rates and statistics.mean(rates) > INTERRUPTION_RATE_CEILING:
        worst = max(rated, key=lambda s: s["interruptions_per_hour"])
        findings.append({"rule": "undefended-blocks",
            "evidence": f"mean {statistics.mean(rates):.1f} interruptions/hour over {len(rates)} sessions "
                        f"(ceiling {INTERRUPTION_RATE_CEILING}); worst {worst['date']} at {worst['interruptions_per_hour']}/h",
            "fix": f"Move the block to the day's first or last slot and set status busy; "
                   f"reschedule any block that passes {INTERRUPTION_RATE_CEILING}/h."})

    planned = [s for s in sessions if s["completion"] is not None]
    drift = [s for s in planned if s["completion"] < DRIFT_FLOOR]
    if planned and len(drift) / len(planned) > 0.5:
        ex = ", ".join(f"{s['date']} {s['actual_min']}/{s['planned_min']} min" for s in drift[:3])
        findings.append({"rule": "plan-drift",
            "evidence": f"{len(drift)}/{len(planned)} planned sessions delivered under {DRIFT_FLOOR:.0%} of plan, e.g. {ex}",
            "fix": "Plan the next block at the median delivered length "
                   f"({int(statistics.median(s['actual_min'] for s in planned))} min), not the aspiration."})

    known = [s for s in sessions if s["artefacts"] is not None]
    multi = [s for s in known if len(s["artefacts"]) > 1]
    if known and len(multi) / len(known) > 0.3:
        ex = "; ".join(f"{s['date']}: {', '.join(map(str, s['artefacts']))}" for s in multi[:2])
        findings.append({"rule": "multi-artefact",
            "evidence": f"{len(multi)}/{len(known)} sessions touched more than one artefact ({ex})",
            "fix": "Write one artefact and its done-state the night before; park everything else in a list."})

    over = [w for w in weeks if w["total_min"] / max(w["days_active"], 1) > DAILY_CEILING_MIN]
    if over:
        findings.append({"rule": "over-ceiling",
            "evidence": f"{', '.join(w['week'] for w in over)} averaged over {DAILY_CEILING_MIN} min per active day",
            "fix": f"Cap deep work at {DAILY_CEILING_MIN} min/day and add a rest day the week after."})

    below = [w for w in weeks if w["pct_of_target"] < 0.7]
    if below:
        findings.append({"rule": "below-target",
            "evidence": f"{', '.join(w['week'] + ' ' + format(w['pct_of_target'], '.0%') for w in below)} "
                        f"of the {target}-min weekly target (floor 70%)",
            "fix": f"If the target is aspirational, reset --weekly-target to your median week "
                   f"({int(statistics.median(w['total_min'] for w in weeks))} min)."})
    if tr["direction"] == "decaying":
        findings.append({"rule": "decaying",
            "evidence": f"weekly volume fell {abs(tr['change_pct']):.0%} (mean {tr['early_mean_min']} -> {tr['late_mean_min']} min)",
            "fix": "Find what started booking the blocks in the weaker weeks and defend that slot first."})
    return findings


def analyse(raw: List[Any], target: int) -> Dict[str, Any]:
    """Produce the full session-log report."""
    sessions = [normalise(s) for s in raw]
    weeks = weekly_rollup(sessions, target)
    total = sum(s["actual_min"] for s in sessions)
    tr = trend(weeks)
    findings = diagnose(sessions, weeks, target, tr)
    return {
        "missing_fields": {
            "planned_min": sum(1 for s in sessions if s["planned_min"] is None),
            "interruptions": sum(1 for s in sessions if s["interruptions"] is None),
            "artefact": sum(1 for s in sessions if s["artefacts"] is None),
        },
        "sessions": len(sessions),
        "weeks": len(weeks),
        "total_min": total,
        "mean_session_min": round(statistics.mean(s["actual_min"] for s in sessions)),
        "median_session_min": int(statistics.median(s["actual_min"] for s in sessions)),
        "viable_share": round(sum(1 for s in sessions if s["viable"]) / len(sessions), 2),
        "weekly_target_min": target,
        "weekly": weeks,
        "trend": tr,
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
    }


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the session report as text or JSON."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    print(f"Deep-work sessions - {report['sessions']} sessions over {report['weeks']} weeks")
    print(f"Total {report['total_min']} min ({report['total_min'] / 60:.1f} h) | "
          f"median session {report['median_session_min']} min | "
          f"{report['viable_share']:.0%} at or above {MIN_VIABLE_BLOCK_MIN} min")
    print("-" * 66)
    print(f"{'week':<12}{'sess':>6}{'total':>8}{'median':>8}{'intr':>6}{'vs target':>11}")
    for week in report["weekly"]:
        print(f"{week['week']:<12}{week['sessions']:>6}{week['total_min']:>7}m"
              f"{week['median_session_min']:>7}m{week['interruptions']:>6}{week['pct_of_target']:>10.0%}")
    tr = report["trend"]
    change = f"{tr['change_pct']:+.0%}" if tr["change_pct"] is not None else "n/a"
    print(f"\nTrend: {tr['direction'].upper()} ({change}) — {tr['note']}")
    miss = {k: v for k, v in report["missing_fields"].items() if v}
    if miss:
        print("Not logged (excluded from the related checks): "
              + ", ".join(f"{k} in {v} session(s)" for k, v in miss.items()))
    print(f"Weekly target {report['weekly_target_min']} min (heuristic default unless --weekly-target is set)")
    for f in report["findings"]:
        print(f"\n[{f['rule']}] {f['evidence']}\n    fix: {f['fix']}")
    if report["next_actions"]:
        print("\nNext actions:")
        for n, a in enumerate(report["next_actions"], 1):
            print(f"  {n}. {a}")
    print(f"\n{report['verdict']}")


def main() -> None:
    """Parse arguments, analyse the session log, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Analyse a deep-work session log for volume, quality, and trend.",
    )
    parser.add_argument("--input", required=True, help="Path to the JSON session log")
    parser.add_argument("--weekly-target", type=int, default=DEFAULT_WEEKLY_TARGET_MIN, help=f"Weekly deep-work target in minutes (default: {DEFAULT_WEEKLY_TARGET_MIN})")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    args = parser.parse_args()

    try:
        path = Path(args.input)
        if not path.exists():
            raise FileNotFoundError(f"session log not found: {path}")
        if args.weekly_target <= 0:
            raise ValueError("--weekly-target must be positive")
        report = analyse(load_sessions(path), args.weekly_target)
    except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError, statistics.StatisticsError, json.JSONDecodeError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        sys.exit(2)
    output(report, args.format)
    sys.exit(0 if not report["findings"] else 1)


if __name__ == "__main__":
    main()
