#!/usr/bin/env python3
"""Measure how badly a calendar fragments the working day, and propose a fix.

Reads a calendar export and reports, per day: the longest uninterrupted block,
the context-switch count, and the deep-work ratio against a target. For days
that miss the target it searches single-meeting moves and proposes the one that
buys back the most contiguous time. Deterministic: no clock reads, no network.

Exit codes: 0 every day meets the target, 1 at least one day is fragmented,
2 unusable input (missing file, bad JSON, empty calendar, bad time or date).

Usage:
    python3 calendar_fragmentation.py --input assets/sample_calendar.json
    python3 calendar_fragmentation.py --input cal.json --min-block 120 --target 0.5 --format json
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Internal heuristic (not a measurement of the user): a block shorter than this is
# assumed too short for deep work once warmup is paid. Override with --min-block.
MIN_VIABLE_BLOCK_MIN = 90
# Source: a 2008 CHI field study of interrupted work (UC Irvine) reported about 23 min
# to resume the original task. One study of office workers; treat as an estimate.
INTERRUPTION_RECOVERY_MIN = 23
# Internal heuristic for an individual contributor; managers should pass --target.
DEFAULT_TARGET_RATIO = 0.40
DEFAULT_DAY_START = "09:00"
DEFAULT_DAY_END = "17:00"

Interval = Tuple[int, int]


def to_minutes(hhmm: str) -> int:
    """Convert an HH:MM string to minutes past midnight."""
    try:
        hours, minutes = hhmm.strip().split(":")
        total = int(hours) * 60 + int(minutes)
    except (ValueError, AttributeError):
        raise ValueError(f"bad time value {hhmm!r} — expected HH:MM")
    if not (0 <= int(minutes) < 60 and 0 <= total <= 24 * 60):
        raise ValueError(f"time out of range: {hhmm!r}")
    return total


def to_hhmm(minutes: int) -> str:
    """Convert minutes past midnight back to an HH:MM string."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def load_events(path: Path) -> List[Dict[str, Any]]:
    """Load calendar events from a JSON list or an object with an 'events' key."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if "events" not in data:
            raise ValueError(
                f"{path.name} is a JSON object with no 'events' key "
                f"(found: {', '.join(sorted(data)) or 'nothing'}) — expected a calendar export")
        events = data["events"]
    else:
        events = data
    if not isinstance(events, list):
        raise ValueError("calendar must be a JSON list or an object with an 'events' list")
    if not events:
        raise ValueError("calendar has no events - nothing to analyse")
    return events


def validate_events(events: List[Any]) -> List[Dict[str, Any]]:
    """Check every event has a real date, a start before its end; raise ValueError otherwise."""
    for i, event in enumerate(events, 1):
        if not isinstance(event, dict):
            raise ValueError(f"event {i} is not an object: {event!r}")
        for field in ("date", "start", "end"):
            if field not in event:
                raise ValueError(f"event {i} missing required field {field!r}: {event}")
        try:
            datetime.strptime(str(event["date"])[:10], "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"event {i} has bad date {event['date']!r} - expected YYYY-MM-DD")
        if to_minutes(event["end"]) <= to_minutes(event["start"]):
            raise ValueError(
                f"event {i} ({event.get('title', 'untitled')!r}) ends at or before it starts: "
                f"{event['start']}-{event['end']}")
        event["date"] = str(event["date"])[:10]
    return events


def merge(intervals: List[Interval]) -> List[Interval]:
    """Merge overlapping or touching intervals into a minimal disjoint set."""
    if not intervals:
        return []
    merged = [intervals[0]]
    for start, end in sorted(intervals)[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def free_gaps(busy: List[Interval], window: Interval) -> List[Interval]:
    """Return the unbooked intervals inside the working window."""
    gaps: List[Interval] = []
    cursor = window[0]
    for start, end in merge(busy):
        start, end = max(start, window[0]), min(end, window[1])
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < window[1]:
        gaps.append((cursor, window[1]))
    return gaps


def score_day(busy: List[Interval], window: Interval, min_block: int) -> Dict[str, Any]:
    """Compute longest block, switch count, and deep-work ratio for one day."""
    gaps = free_gaps(busy, window)
    span = window[1] - window[0]
    deep = sum(e - s for s, e in gaps if e - s >= min_block)
    longest = max((e - s for s, e in gaps), default=0)
    meetings = len(merge(busy))
    return {
        "longest_block_min": longest,
        "deep_work_min": deep,
        "deep_work_ratio": round(deep / span, 3) if span else 0.0,
        "meeting_min": sum(min(e, window[1]) - max(s, window[0]) for s, e in merge(busy)),
        "meeting_count": meetings,
        "context_switches": meetings * 2,
        "recovery_cost_min": meetings * INTERRUPTION_RECOVERY_MIN,
        "viable_blocks": sum(1 for s, e in gaps if e - s >= min_block),
    }


def propose_move(
    events: List[Dict[str, Any]], window: Interval, min_block: int
) -> Optional[Dict[str, Any]]:
    """Find the single meeting move that most increases the longest free block."""
    movable = [e for e in events if not e.get("fixed")]
    if len(events) < 2 or not movable:
        return None
    busy = [(to_minutes(e["start"]), to_minutes(e["end"])) for e in events]
    base = max((e - s for s, e in free_gaps(busy, window)), default=0)
    best: Optional[Dict[str, Any]] = None

    for event in movable:
        start, end = to_minutes(event["start"]), to_minutes(event["end"])
        duration = end - start
        others = [(to_minutes(e["start"]), to_minutes(e["end"])) for e in events if e is not event]
        # Candidate slots: flush against the edge of any other meeting, or at either end of the day.
        candidates = {window[0], window[1] - duration}
        for other_start, other_end in others:
            candidates.add(other_end)
            candidates.add(other_start - duration)
        for slot in sorted(candidates):
            if slot < window[0] or slot + duration > window[1]:
                continue
            trial = others + [(slot, slot + duration)]
            if any(s < slot + duration and slot < e for s, e in others):
                continue
            longest = max((e - s for s, e in free_gaps(trial, window)), default=0)
            gain = longest - base
            if gain > 0 and (best is None or gain > best["gain_min"]):
                best = {
                    "move": event.get("title", "untitled"),
                    "from": f"{to_hhmm(start)}-{to_hhmm(end)}",
                    "to": f"{to_hhmm(slot)}-{to_hhmm(slot + duration)}",
                    "longest_block_before_min": base,
                    "longest_block_after_min": longest,
                    "gain_min": gain,
                    "clears_threshold": longest >= min_block,
                }
    return best


def analyse(
    events: List[Dict[str, Any]], window: Interval, min_block: int, target: float
) -> Dict[str, Any]:
    """Score every day in the export and attach a reschedule proposal where needed."""
    by_day: Dict[str, List[Dict[str, Any]]] = {}
    outside: List[str] = []
    for event in events:
        s_min, e_min = to_minutes(event["start"]), to_minutes(event["end"])
        if e_min <= window[0] or s_min >= window[1]:
            outside.append(f"{event['date']} {event['start']}-{event['end']} {event.get('title', 'untitled')}")
            continue
        by_day.setdefault(str(event["date"]), []).append(event)
    if not by_day:
        raise ValueError(
            f"all {len(events)} events fall outside the working window "
            f"{to_hhmm(window[0])}-{to_hhmm(window[1])}; set --day-start/--day-end")

    days: List[Dict[str, Any]] = []
    for date in sorted(by_day):
        day_events = by_day[date]
        busy = [(to_minutes(e["start"]), to_minutes(e["end"])) for e in day_events]
        stats = score_day(busy, window, min_block)
        stats["date"] = date
        stats["meetings"] = [
            f"{e['start']}-{e['end']} {e.get('title', 'untitled')}" for e in
            sorted(day_events, key=lambda e: to_minutes(e["start"]))]
        stats["movable_meetings"] = [e.get("title", "untitled") for e in day_events if not e.get("fixed")]
        stats["meets_target"] = stats["deep_work_ratio"] >= target
        stats["proposal"] = None if stats["meets_target"] else propose_move(day_events, window, min_block)
        days.append(stats)

    total_deep = sum(d["deep_work_min"] for d in days)
    span = (window[1] - window[0]) * len(days)
    return {
        "events_read": len(events),
        "events_outside_window": outside,
        "window": f"{to_hhmm(window[0])}-{to_hhmm(window[1])}",
        "days_analysed": len(days),
        "min_block_min": min_block,
        "target_ratio": target,
        "overall_deep_work_ratio": round(total_deep / span, 3) if span else 0.0,
        "days_meeting_target": sum(1 for d in days if d["meets_target"]),
        "total_recovery_cost_min": sum(d["recovery_cost_min"] for d in days),
        "days_failing": sum(1 for d in days if not d["meets_target"]),
        "verdict": "PASS" if all(d["meets_target"] for d in days) else
                   f"FIX {sum(1 for d in days if not d['meets_target'])} fragmented day(s)",
        "days": days,
    }


def next_actions(report: Dict[str, Any]) -> List[str]:
    """Up to three actions, ranked by minutes of contiguous time recovered."""
    actions: List[Tuple[int, str]] = []
    for day in report["days"]:
        if day["meets_target"]:
            continue
        p = day["proposal"]
        if p:
            actions.append((p["gain_min"],
                f'{day["date"]}: move "{p["move"]}" {p["from"]} -> {p["to"]} '
                f'(longest block {p["longest_block_before_min"]} -> {p["longest_block_after_min"]} min)'))
        elif day["movable_meetings"]:
            names = ", ".join(f'"{m}"' for m in day["movable_meetings"][:3])
            actions.append((0, f'{day["date"]}: no single move helps; decline or delegate one of {names}'))
        else:
            actions.append((0, f'{day["date"]}: every meeting is marked fixed; ask the organiser of one to move it'))
    actions.sort(key=lambda a: -a[0])
    return [a[1] for a in actions[:3]]


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the fragmentation report as text or JSON."""
    report["next_actions"] = next_actions(report)
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    print(f"Calendar fragmentation - read {report['events_read']} events over "
          f"{report['days_analysed']} days (window {report['window']})")
    if report["events_outside_window"]:
        print(f"Ignored {len(report['events_outside_window'])} event(s) outside the window: "
              + "; ".join(report["events_outside_window"][:3]))
    print(f"Deep-work ratio {report['overall_deep_work_ratio']:.0%} vs target {report['target_ratio']:.0%}"
          f" | {report['days_meeting_target']}/{report['days_analysed']} days on target")
    print(f"Interruption recovery cost (estimate, {INTERRUPTION_RECOVERY_MIN} min per meeting): "
          f"{report['total_recovery_cost_min']} min ({report['total_recovery_cost_min'] / 60:.1f} h)")
    print("-" * 68)
    print(f"{'date':<12}{'longest':>9}{'deep':>7}{'ratio':>8}{'mtgs':>6}{'switch':>8}  status")
    for day in report["days"]:
        status = "ok" if day["meets_target"] else "FRAGMENTED"
        print(f"{day['date']:<12}{day['longest_block_min']:>7} m{day['deep_work_min']:>6}"
              f"{day['deep_work_ratio']:>8.0%}{day['meeting_count']:>6}{day['context_switches']:>8}  {status}")
    bad = [d for d in report["days"] if not d["meets_target"]]
    for day in bad:
        print(f"\n{day['date']} below {report['target_ratio']:.0%} ({day['deep_work_ratio']:.0%}); meetings:")
        for m in day["meetings"]:
            print(f"    {m}")
    if report["next_actions"]:
        print("\nNext actions (largest recovery first):")
        for n, a in enumerate(report["next_actions"], 1):
            print(f"  {n}. {a}")
    print(f"\n{report['verdict']}")


def main() -> None:
    """Parse arguments, analyse the calendar, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Analyse calendar fragmentation and propose a reschedule.",
    )
    parser.add_argument("--input", required=True, help="Path to the JSON calendar export")
    parser.add_argument("--day-start", default=DEFAULT_DAY_START, help=f"Working-window start HH:MM (default: {DEFAULT_DAY_START})")
    parser.add_argument("--day-end", default=DEFAULT_DAY_END, help=f"Working-window end HH:MM (default: {DEFAULT_DAY_END})")
    parser.add_argument("--min-block", type=int, default=MIN_VIABLE_BLOCK_MIN, help=f"Minutes for a viable deep-work block (default: {MIN_VIABLE_BLOCK_MIN})")
    parser.add_argument("--target", type=float, default=DEFAULT_TARGET_RATIO, help=f"Target deep-work ratio 0-1 (default: {DEFAULT_TARGET_RATIO})")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    args = parser.parse_args()

    try:
        path = Path(args.input)
        if not path.exists():
            raise FileNotFoundError(f"calendar export not found: {path}")
        if not 0 < args.target <= 1:
            raise ValueError("--target must be between 0 and 1")
        window = (to_minutes(args.day_start), to_minutes(args.day_end))
        if window[1] <= window[0]:
            raise ValueError("--day-end must be after --day-start")
        if args.min_block <= 0:
            raise ValueError("--min-block must be positive")
        report = analyse(validate_events(load_events(path)), window, args.min_block, args.target)
    except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        sys.exit(2)
    output(report, args.format)
    sys.exit(0 if report["days_failing"] == 0 else 1)


if __name__ == "__main__":
    main()
