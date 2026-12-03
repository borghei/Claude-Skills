#!/usr/bin/env python3
"""
flow_metrics.py - Kanban flow metrics analyzer.

Computes lead time, cycle time, throughput, WIP, aging WIP, and a cumulative
flow diagram from issue status-transition history. Outputs follow the shared
PM tool schema (json | markdown | mermaid | confluence | notion | linear).

Usage:
    python flow_metrics.py --input ../assets/sample_issues.json --format markdown
    python flow_metrics.py --demo --format mermaid
    python flow_metrics.py --input issues.json --type bug --as-of 2026-11-08

Exit codes: 0 no findings, 1 findings (aging WIP over the 85th-percentile cycle time,
unrecognised statuses, too few completed items, skipped records), 2 unusable input.
--format text (default) is the markdown report with a verdict line; json carries the same
findings. --demo prints DEMO DATA, never your numbers.

Input: {"issues": [{id, title, type, team, created_at,
         status_history: [{status, entered_at}]}]} - see assets/sample_issues.json.
"as of" defaults to the latest timestamp in the data. Exit 0 report, 2 bad input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import OrderedDict, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any


SCHEMA_ID = "pm/cycle-time-analyzer/v1"

DEFAULT_READY_STATES = ["Ready", "To Do", "Selected for Development"]
DEFAULT_IN_PROGRESS_STATES = ["In Progress", "In Development", "In Review", "Code Review"]
DEFAULT_DONE_STATES = ["Done", "Closed", "Deployed", "Accepted", "Resolved"]
DEFAULT_BACKLOG_STATES = ["Backlog", "Triage", "New", "Open", "Icebox"]
# Heuristic (not a published benchmark): a percentile from fewer completed items is noise.
MIN_COMPLETED = 5


# ---------- I/O helpers ----------

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(s: str) -> datetime:
    """Parse an ISO-8601 timestamp. Accept trailing Z."""
    if not isinstance(s, str):
        raise ValueError(f"timestamp must be text, got {s!r}")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def latest_event(issues: list) -> datetime | None:
    """Latest status-history timestamp in the data: the default as-of date,
    so a fixed sample (or an old export) reads the same on any day."""
    stamps = [h.get("entered_at") for i in issues if isinstance(i, dict)
              for h in (i.get("status_history") or []) if isinstance(h, dict)]
    parsed = []
    for st in stamps:
        try:
            parsed.append(parse_iso(st))
        except (TypeError, ValueError):
            continue
    return max(parsed) if parsed else None


def percentile(values: list[float], p: float) -> float | None:
    """Linear interpolation percentile. p in [0, 100]."""
    if not values:
        return None  # type: ignore[return-value]
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * (p / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


# ---------- demo data ----------

DEMO_DATA = {
    "issues": [
        # Recent completed - feature
        {
            "id": "ENG-101", "title": "Add CSV export", "type": "feature", "team": "platform",
            "created_at": "2026-04-01T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-01T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-10T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-12T10:00:00Z"},
                {"status": "In Review", "entered_at": "2026-04-15T16:00:00Z"},
                {"status": "Done", "entered_at": "2026-04-17T10:00:00Z"},
            ],
        },
        {
            "id": "ENG-102", "title": "Dashboard sharing", "type": "feature", "team": "platform",
            "created_at": "2026-04-02T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-02T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-15T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-17T10:00:00Z"},
                {"status": "Done", "entered_at": "2026-04-24T10:00:00Z"},
            ],
        },
        {
            "id": "ENG-103", "title": "OAuth provider", "type": "feature", "team": "platform",
            "created_at": "2026-03-25T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-03-25T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-05T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-10T10:00:00Z"},
                {"status": "In Review", "entered_at": "2026-04-20T16:00:00Z"},
                {"status": "Done", "entered_at": "2026-04-28T10:00:00Z"},
            ],
        },
        {
            "id": "ENG-104", "title": "Mobile push fix", "type": "bug", "team": "platform",
            "created_at": "2026-04-18T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-18T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-19T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-20T10:00:00Z"},
                {"status": "Done", "entered_at": "2026-04-21T16:00:00Z"},
            ],
        },
        {
            "id": "ENG-105", "title": "Billing rounding", "type": "bug", "team": "platform",
            "created_at": "2026-04-25T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-25T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-26T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-27T10:00:00Z"},
                {"status": "Done", "entered_at": "2026-04-28T16:00:00Z"},
            ],
        },
        {
            "id": "ENG-106", "title": "Audit log export", "type": "feature", "team": "platform",
            "created_at": "2026-04-08T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-08T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-18T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-22T10:00:00Z"},
                {"status": "Done", "entered_at": "2026-05-04T10:00:00Z"},
            ],
        },
        {
            "id": "ENG-107", "title": "SSO debug page", "type": "feature", "team": "platform",
            "created_at": "2026-04-22T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-22T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-25T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-04-29T10:00:00Z"},
                {"status": "Done", "entered_at": "2026-05-06T10:00:00Z"},
            ],
        },
        # Currently in flight
        {
            "id": "ENG-201", "title": "OAuth migration", "type": "feature", "team": "platform",
            "created_at": "2026-04-15T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-15T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-04-25T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-05-01T10:00:00Z"},
            ],
        },
        {
            "id": "ENG-202", "title": "Webhook retry", "type": "feature", "team": "platform",
            "created_at": "2026-04-20T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-04-20T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-05-05T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-05-10T10:00:00Z"},
                {"status": "In Review", "entered_at": "2026-05-18T16:00:00Z"},
            ],
        },
        {
            "id": "ENG-203", "title": "API rate limit error UX", "type": "bug", "team": "platform",
            "created_at": "2026-05-12T10:00:00Z",
            "status_history": [
                {"status": "Backlog", "entered_at": "2026-05-12T10:00:00Z"},
                {"status": "Ready", "entered_at": "2026-05-15T09:00:00Z"},
                {"status": "In Progress", "entered_at": "2026-05-17T10:00:00Z"},
            ],
        },
    ]
}


# ---------- core computation ----------

def classify_state(state: str, ready: set, in_progress: set, done: set) -> str:
    if state in done:
        return "done"
    if state in in_progress:
        return "in_progress"
    if state in ready:
        return "ready"
    return "backlog"


def first_entry_into(history: list[dict[str, Any]], category_states: set, classify_fn) -> datetime | None:
    """Return the earliest entered_at where the status falls in any of the target states.
    For 'in_progress' we want the earliest transition into the active category."""
    for entry in history:
        if entry["status"] in category_states:
            return parse_iso(entry["entered_at"])
    return None


def first_entry_into_category(
    history: list[dict[str, Any]],
    target: str,
    ready: set,
    in_progress: set,
    done: set,
) -> datetime | None:
    for entry in history:
        cat = classify_state(entry["status"], ready, in_progress, done)
        if cat == target:
            return parse_iso(entry["entered_at"])
    return None


def current_status(history: list[dict[str, Any]]) -> str:
    if not history:
        return "Unknown"
    return sorted(history, key=lambda h: parse_iso(h["entered_at"]))[-1]["status"]


def rnd(v: float | None) -> float | None:
    return None if v is None else round(v, 2)


def build_findings(in_flight, threshold, cycle_times, unknown, out_of_order, no_start,
                   rejected, in_progress_states) -> list[dict[str, Any]]:
    f: list[dict[str, Any]] = []
    n = len(cycle_times)
    if n < MIN_COMPLETED:
        f.append({"rule": "too-few-completed", "item": "(all)",
                  "quote": f"{n} completed item(s) with a start and a finish",
                  "threshold": f"need >= {MIN_COMPLETED} for a percentile (heuristic)",
                  "fix": "widen --window-days, drop --type, or export more history; percentiles show n/a until then"})
    for it in in_flight:
        if it["at_risk"]:
            f.append({"rule": "aging-wip", "item": it["id"],
                      "quote": f"{it['id']} '{it['title']}' in {it['status']} for {it['age_days']} days",
                      "threshold": f"cycle-time p85 = {threshold:.2f} days (this team's own history)",
                      "fix": f"swarm on {it['id']} or split it before starting anything new; if it is blocked, "
                             f"say so on the card and move it out of {it['status']}"})
    for st, ids in sorted(unknown.items()):
        f.append({"rule": "unrecognised-status", "item": ", ".join(sorted(set(ids))[:5]),
                  "quote": f"status '{st}' on {len(ids)} transition(s)",
                  "threshold": "status is not in the ready, in-progress, done or backlog lists",
                  "fix": f"rerun with --in-progress-state '{st}' (or --ready-state / --done-state) so it is classified"})
    if out_of_order:
        f.append({"rule": "out-of-order-history", "item": ", ".join(sorted(set(out_of_order))[:5]),
                  "quote": f"{len(set(out_of_order))} item(s) reach a later state before an earlier one",
                  "threshold": "done timestamp earlier than start/ready timestamp",
                  "fix": "correct the status_history timestamps in the export; these items are left out of lead/cycle time"})
    if no_start:
        f.append({"rule": "done-without-start", "item": ", ".join(sorted(set(no_start))[:5]),
                  "quote": f"{len(set(no_start))} item(s) went to done without ever entering an in-progress state",
                  "threshold": f"in-progress states: {', '.join(in_progress_states)}",
                  "fix": "if the board skips a column, pass it with --in-progress-state; otherwise these items have no cycle time"})
    if rejected:
        f.append({"rule": "no-status-history", "item": "(skipped)", "quote": f"{rejected} issue(s) with an empty status_history",
                  "threshold": "--ignore-missing skipped them", "fix": "export the transition history for these issues"})
    return f


def compute_metrics(
    issues: list[dict[str, Any]],
    ready_states: list[str],
    in_progress_states: list[str],
    done_states: list[str],
    as_of: datetime,
    window_days: int,
    type_filter: str | None,
    ignore_missing: bool,
) -> dict[str, Any]:
    ready = set(ready_states)
    in_progress = set(in_progress_states)
    done = set(done_states)

    lead_times: list[float] = []
    cycle_times: list[float] = []
    done_dates: list[date] = []
    in_flight: list[dict[str, Any]] = []
    rejected = 0
    read = 0
    unknown_statuses: dict[str, list[str]] = {}
    out_of_order: list[str] = []
    no_ready: list[str] = []
    no_start: list[str] = []
    known_backlog = set(DEFAULT_BACKLOG_STATES)

    for issue in issues:
        if type_filter and issue.get("type") != type_filter:
            continue
        read += 1

        history = sorted(issue.get("status_history", []), key=lambda h: parse_iso(h["entered_at"]))
        if not history:
            if ignore_missing:
                rejected += 1
                continue
            raise ValueError(f"Issue {issue.get('id', '?')} has no status_history. Use --ignore-missing to skip.")

        for h in history:
            st = h["status"]
            if st not in ready and st not in in_progress and st not in done and st not in known_backlog:
                unknown_statuses.setdefault(st, []).append(str(issue.get("id", "?")))

        ready_at = first_entry_into_category(history, "ready", ready, in_progress, done)
        in_progress_at = first_entry_into_category(history, "in_progress", ready, in_progress, done)
        done_at = first_entry_into_category(history, "done", ready, in_progress, done)

        if done_at:
            iid = str(issue.get("id", "?"))
            if ready_at and done_at >= ready_at:
                lead_times.append((done_at - ready_at).total_seconds() / 86400.0)
            elif ready_at:
                out_of_order.append(iid)
            else:
                no_ready.append(iid)
            if in_progress_at and done_at >= in_progress_at:
                cycle_times.append((done_at - in_progress_at).total_seconds() / 86400.0)
            elif in_progress_at:
                out_of_order.append(iid)
            else:
                no_start.append(iid)
            done_dates.append(done_at.date())
        else:
            if in_progress_at and in_progress_at <= as_of:
                age_days = (as_of - in_progress_at).total_seconds() / 86400.0
                in_flight.append({
                    "id": issue.get("id", "?"),
                    "title": issue.get("title", ""),
                    "type": issue.get("type", ""),
                    "status": current_status(history),
                    "started_at": in_progress_at.date().isoformat(),
                    "age_days": round(age_days, 2),
                })

    # Throughput: items finished within trailing window
    window_start = (as_of - timedelta(days=window_days)).date()
    recent_done = [d for d in done_dates if d >= window_start and d <= as_of.date()]
    weeks = max(window_days / 7.0, 1.0)
    throughput_per_week = len(recent_done) / weeks if recent_done else 0.0

    # Weekly bucket for trend
    weekly_buckets: dict[str, int] = OrderedDict()
    for i in range(int(weeks), 0, -1):
        end = as_of.date() - timedelta(days=(i - 1) * 7)
        weekly_buckets[end.isoformat()] = 0
    for d in recent_done:
        # Find bucket whose end is the first >= d
        for bucket_end_str in weekly_buckets:
            bucket_end = date.fromisoformat(bucket_end_str)
            if bucket_end >= d and (bucket_end - d).days < 7:
                weekly_buckets[bucket_end_str] += 1
                break

    p85_cycle = percentile(cycle_times, 85)
    aging_threshold = p85_cycle if len(cycle_times) >= MIN_COMPLETED else None
    for item in in_flight:
        item["at_risk"] = bool(aging_threshold and item["age_days"] > aging_threshold)
        item["days_over_threshold"] = round(item["age_days"] - aging_threshold, 2) if aging_threshold else None

    in_flight.sort(key=lambda x: x["age_days"], reverse=True)

    # Cumulative flow diagram: daily snapshot of state counts over the window
    cfd = build_cumulative_flow(issues, ready, in_progress, done, as_of, window_days, type_filter)

    findings = build_findings(in_flight, aging_threshold, cycle_times, unknown_statuses,
                              out_of_order, no_start, rejected, in_progress_states)
    return {
        "verdict": (f"FIX {len(findings)} finding(s)" if findings else "PASS: no flow findings"),
        "findings": findings,
        "read": {"issues_read": read, "completed": len(done_dates), "with_cycle_time": len(cycle_times),
                 "with_lead_time": len(lead_times), "in_flight": len(in_flight),
                 "skipped_no_history": rejected, "done_without_ready_state": len(no_ready)},
        "as_of": as_of.date().isoformat(),
        "window_days": window_days,
        "type_filter": type_filter,
        "rejected": rejected,
        "summary": {
            "lead_time_p50_days": rnd(percentile(lead_times, 50)),
            "lead_time_p85_days": rnd(percentile(lead_times, 85)),
            "lead_time_p95_days": rnd(percentile(lead_times, 95)),
            "cycle_time_p50_days": rnd(percentile(cycle_times, 50)),
            "cycle_time_p85_days": rnd(percentile(cycle_times, 85)),
            "cycle_time_p95_days": rnd(percentile(cycle_times, 95)),
            "throughput_per_week": round(throughput_per_week, 2),
            "wip_count": len(in_flight),
            "aging_wip_count": sum(1 for x in in_flight if x["at_risk"]),
            "completed_in_window": len(recent_done),
        },
        "throughput_trend": [
            {"week_ending": k, "completed": v} for k, v in weekly_buckets.items()
        ],
        "aging_wip": in_flight,
        "cumulative_flow": cfd,
    }


def build_cumulative_flow(
    issues: list[dict[str, Any]],
    ready: set,
    in_progress: set,
    done: set,
    as_of: datetime,
    window_days: int,
    type_filter: str | None,
) -> list[dict[str, Any]]:
    """Compute daily snapshot of items in each high-level state over the trailing window."""
    start_date = as_of.date() - timedelta(days=window_days)
    dates = [start_date + timedelta(days=i) for i in range(window_days + 1)]

    # For each date, count items in each category as of end of that day
    cfd_rows: list[dict[str, Any]] = []
    for d in dates:
        eod = datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc) + timedelta(days=1)
        counts = defaultdict(int)
        for issue in issues:
            if type_filter and issue.get("type") != type_filter:
                continue
            history = sorted(issue.get("status_history", []), key=lambda h: parse_iso(h["entered_at"]))
            if not history:
                continue
            # Find the last status entered at or before eod
            current = None
            for entry in history:
                if parse_iso(entry["entered_at"]) <= eod:
                    current = entry["status"]
                else:
                    break
            if current is None:
                continue
            cat = classify_state(current, ready, in_progress, done)
            counts[cat] += 1
        cfd_rows.append({
            "date": d.isoformat(),
            "backlog": counts["backlog"],
            "ready": counts["ready"],
            "in_progress": counts["in_progress"],
            "done": counts["done"],
        })
    return cfd_rows


# ---------- format renderers ----------

def disp(summary: dict[str, Any]) -> dict[str, Any]:
    """Missing values print as n/a, never as 0."""
    return {k: ("n/a" if v is None else v) for k, v in summary.items()}


def days(v: Any) -> str:
    return "n/a" if v is None else f"{v} days"


def render_json(data: dict[str, Any]) -> str:
    envelope = {
        "schema": SCHEMA_ID,
        "generated_at": now_utc().isoformat().replace("+00:00", "Z"),
        "data": data,
    }
    return json.dumps(envelope, indent=2)


def render_markdown(data: dict[str, Any]) -> str:
    s = disp(data["summary"])
    lines = []
    lines.append(data["verdict"] + (" [DEMO DATA]" if data.get("demo") else ""))
    lines.append("")
    lines.append(f"# Flow Metrics Report")
    lines.append("")
    rd = data["read"]
    lines.append(f"Read {rd['issues_read']} issues: {rd['completed']} completed ({rd['with_cycle_time']} with cycle time, "
                 f"{rd['with_lead_time']} with lead time), {rd['in_flight']} in flight.")
    lines.append("")
    lines.append(f"_As of {data['as_of']}; window {data['window_days']} days"
                 + (f"; type filter `{data['type_filter']}`" if data.get('type_filter') else "")
                 + "._")
    lines.append("")
    lines.append("## Findings")
    lines.append("")
    if not data["findings"]:
        lines.append("_None._")
    for i, fd in enumerate(data["findings"], 1):
        lines.append(f"{i}. **{fd['rule']}** ({fd['item']}): {fd['quote']}. Threshold: {fd['threshold']}. Fix: {fd['fix']}.")
    lines.append("")
    if data["findings"]:
        lines.append("## Next actions")
        lines.append("")
        for i, fd in enumerate(data["findings"][:3], 1):
            lines.append(f"{i}. {fd['fix']}")
        lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---:|")
    lines.append(f"| Lead time (median) | {s['lead_time_p50_days']}{'' if s['lead_time_p50_days']=='n/a' else ' days'} |")
    lines.append(f"| Lead time (85th percentile) | {s['lead_time_p85_days']}{'' if s['lead_time_p85_days']=='n/a' else ' days'} |")
    lines.append(f"| Lead time (95th percentile) | {s['lead_time_p95_days']}{'' if s['lead_time_p95_days']=='n/a' else ' days'} |")
    lines.append(f"| Cycle time (median) | {s['cycle_time_p50_days']}{'' if s['cycle_time_p50_days']=='n/a' else ' days'} |")
    lines.append(f"| Cycle time (85th percentile) | {s['cycle_time_p85_days']}{'' if s['cycle_time_p85_days']=='n/a' else ' days'} |")
    lines.append(f"| Cycle time (95th percentile) | {s['cycle_time_p95_days']}{'' if s['cycle_time_p95_days']=='n/a' else ' days'} |")
    lines.append(f"| Throughput (items/week) | {s['throughput_per_week']} |")
    lines.append(f"| Completed in window | {s['completed_in_window']} |")
    lines.append(f"| Current WIP | {s['wip_count']} |")
    lines.append(f"| Aging WIP (above 85th %ile) | {s['aging_wip_count']} |")
    lines.append("")

    lines.append("## Throughput Trend (weekly)")
    lines.append("")
    lines.append("| Week ending | Completed |")
    lines.append("|---|---:|")
    for row in data["throughput_trend"]:
        lines.append(f"| {row['week_ending']} | {row['completed']} |")
    lines.append("")

    lines.append("## Aging WIP")
    lines.append("")
    if not data["aging_wip"]:
        lines.append("_No items currently in flight._")
    else:
        lines.append("| ID | Title | Type | Status | Started | Age (days) | At Risk |")
        lines.append("|---|---|---|---|---|---:|:---:|")
        for item in data["aging_wip"]:
            risk = "AT RISK" if item["at_risk"] else "ok"
            lines.append(
                f"| {item['id']} | {item['title']} | {item['type']} | {item['status']} | "
                f"{item['started_at']} | {item['age_days']} | {risk} |"
            )
    lines.append("")

    lines.append("## Cumulative Flow (snapshot)")
    lines.append("")
    lines.append("| Date | Backlog | Ready | In Progress | Done |")
    lines.append("|---|---:|---:|---:|---:|")
    # Sample every 7 days to keep table compact
    for row in data["cumulative_flow"][::7]:
        lines.append(
            f"| {row['date']} | {row['backlog']} | {row['ready']} | "
            f"{row['in_progress']} | {row['done']} |"
        )
    return "\n".join(lines) + "\n"


def render_mermaid(data: dict[str, Any]) -> str:
    """Render a cumulative flow diagram using Mermaid xychart-beta."""
    cfd = data["cumulative_flow"]
    if not cfd:
        return "```mermaid\nxychart-beta\n    title \"Cumulative Flow (no data)\"\n```\n"

    # Sample every 7 days to keep readable
    sampled = cfd[::7]
    if sampled[-1] != cfd[-1]:
        sampled.append(cfd[-1])

    dates = [row["date"] for row in sampled]
    backlog = [row["backlog"] for row in sampled]
    ready = [row["ready"] for row in sampled]
    in_prog = [row["in_progress"] for row in sampled]
    done = [row["done"] for row in sampled]
    max_y = max([max(backlog or [0]), max(ready or [0]), max(in_prog or [0]), max(done or [0]), 1])

    lines = ["```mermaid"]
    lines.append("xychart-beta")
    lines.append('    title "Cumulative Flow Diagram"')
    lines.append(f"    x-axis [{', '.join(dates)}]")
    lines.append(f'    y-axis "Items" 0 --> {max_y + 2}')
    lines.append(f"    line [{', '.join(str(x) for x in backlog)}]")
    lines.append(f"    line [{', '.join(str(x) for x in ready)}]")
    lines.append(f"    line [{', '.join(str(x) for x in in_prog)}]")
    lines.append(f"    line [{', '.join(str(x) for x in done)}]")
    lines.append("```")
    return "\n".join(lines) + "\n"


def render_confluence(data: dict[str, Any]) -> str:
    s = disp(data["summary"])
    parts = []
    parts.append(f"<h2>Flow Metrics Report</h2>")
    parts.append(f"<p><em>As of {data['as_of']}; window {data['window_days']} days.</em></p>")
    parts.append("<h3>Summary</h3>")
    parts.append("<table><tr><th>Metric</th><th>Value</th></tr>")
    rows = [
        ("Lead time (median)", f"{s['lead_time_p50_days']}{'' if s['lead_time_p50_days']=='n/a' else ' days'}"),
        ("Lead time (85th)", f"{s['lead_time_p85_days']}{'' if s['lead_time_p85_days']=='n/a' else ' days'}"),
        ("Cycle time (median)", f"{s['cycle_time_p50_days']}{'' if s['cycle_time_p50_days']=='n/a' else ' days'}"),
        ("Cycle time (85th)", f"{s['cycle_time_p85_days']}{'' if s['cycle_time_p85_days']=='n/a' else ' days'}"),
        ("Throughput (items/week)", str(s['throughput_per_week'])),
        ("Current WIP", str(s['wip_count'])),
        ("Aging WIP", str(s['aging_wip_count'])),
    ]
    for k, v in rows:
        parts.append(f"<tr><td>{k}</td><td>{v}</td></tr>")
    parts.append("</table>")

    parts.append("<h3>Aging WIP</h3>")
    if not data["aging_wip"]:
        parts.append("<p>No items currently in flight.</p>")
    else:
        parts.append("<table><tr><th>ID</th><th>Title</th><th>Status</th><th>Age (days)</th><th>At Risk</th></tr>")
        for item in data["aging_wip"]:
            risk = "AT RISK" if item["at_risk"] else "ok"
            parts.append(
                f"<tr><td>{item['id']}</td><td>{item['title']}</td>"
                f"<td>{item['status']}</td><td>{item['age_days']}</td><td>{risk}</td></tr>"
            )
        parts.append("</table>")

    parts.append('<ac:structured-macro ac:name="info"><ac:rich-text-body>'
                 '<p>Flow metrics are team-level signals. Do not use for individual performance ranking.</p>'
                 '</ac:rich-text-body></ac:structured-macro>')
    return "\n".join(parts) + "\n"


def render_notion(data: dict[str, Any]) -> str:
    """Notion-compatible markdown with callouts."""
    s = disp(data["summary"])
    lines = []
    lines.append("## Flow Metrics Report")
    lines.append("")
    lines.append(f"_As of {data['as_of']}_")
    lines.append("")
    lines.append("### Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---:|")
    lines.append(f"| Lead time (median) | {s['lead_time_p50_days']}{'' if s['lead_time_p50_days']=='n/a' else ' days'} |")
    lines.append(f"| Cycle time (85th) | {s['cycle_time_p85_days']}{'' if s['cycle_time_p85_days']=='n/a' else ' days'} |")
    lines.append(f"| Throughput (items/week) | {s['throughput_per_week']} |")
    lines.append(f"| Current WIP | {s['wip_count']} |")
    lines.append(f"| Aging WIP | {s['aging_wip_count']} |")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("### Aging WIP")
    lines.append("")
    if not data["aging_wip"]:
        lines.append("> [!NOTE]")
        lines.append("> No items currently in flight.")
    else:
        for item in data["aging_wip"]:
            marker = "[ ]"
            tag = " (at risk)" if item["at_risk"] else ""
            lines.append(f"- {marker} **{item['id']}** {item['title']} — {item['age_days']}d{tag}")
    lines.append("")
    lines.append("> [!TIP]")
    lines.append("> Treat aging WIP as the most actionable daily-standup signal.")
    return "\n".join(lines) + "\n"


def render_linear(data: dict[str, Any]) -> str:
    s = disp(data["summary"])
    lines = []
    lines.append("**Flow Metrics Report**")
    lines.append("")
    lines.append(f"As of {data['as_of']}, window {data['window_days']}d.")
    lines.append("")
    lines.append(f"- Lead time (median): {s['lead_time_p50_days']}d")
    lines.append(f"- Cycle time (85th): {s['cycle_time_p85_days']}d")
    lines.append(f"- Throughput: {s['throughput_per_week']}/week")
    lines.append(f"- WIP: {s['wip_count']} (aging: {s['aging_wip_count']})")
    lines.append("")
    if data["aging_wip"]:
        lines.append("**Aging WIP**")
        for item in data["aging_wip"]:
            label = "~~High~~" if item["at_risk"] else "~~Medium~~"
            lines.append(f"- [{item['id']}] {item['title']} — {item['age_days']}d {label}")
    return "\n".join(lines) + "\n"


RENDERERS = {
    "text": render_markdown,
    "json": render_json,
    "markdown": render_markdown,
    "mermaid": render_mermaid,
    "confluence": render_confluence,
    "notion": render_notion,
    "linear": render_linear,
}


# ---------- CLI ----------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flow_metrics.py",
        description="Compute Kanban flow metrics (lead/cycle time, throughput, WIP, aging WIP, CFD).",
    )
    parser.add_argument("input_pos", nargs="?", metavar="FILE", help="Input JSON file with issue history (same as --input)")
    parser.add_argument("--input", help="Input JSON file with issue history")
    parser.add_argument("--demo", action="store_true", help="Use built-in demo data (labelled DEMO DATA)")
    parser.add_argument("--format", default="text", choices=list(RENDERERS.keys()),
                        help="text (markdown report + verdict, default) | json | legacy: markdown, mermaid, confluence, notion, linear")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--output", help="Output file path (default: stdout)")
    parser.add_argument("--ready-state", action="append", default=None,
                        help="State name(s) for committed-not-started (repeatable)")
    parser.add_argument("--in-progress-state", action="append", default=None,
                        help="State name(s) for active work (repeatable)")
    parser.add_argument("--done-state", action="append", default=None,
                        help="State name(s) for delivered (repeatable)")
    parser.add_argument("--type", default=None, help="Filter by issue type")
    parser.add_argument("--window-days", type=int, default=60,
                        help="Trailing window for throughput and CFD (default 60)")
    parser.add_argument("--ignore-missing", action="store_true",
                        help="Skip issues that lack status_history")
    parser.add_argument("--as-of", default=None, help="YYYY-MM-DD to compute metrics as of (default: latest timestamp in the data; "
                             "pass today's date for a live board)")
    args = parser.parse_args(argv)

    args.input = args.input or args.input_pos
    if args.json:
        args.format = "json"
    if not args.input and not args.demo:
        print("error: provide an input file (--input FILE) or --demo", file=sys.stderr)
        return 2
    if args.window_days < 1:
        print("error: --window-days must be at least 1", file=sys.stderr)
        return 2

    if args.demo:
        payload = DEMO_DATA
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot read {args.input}: {exc}", file=sys.stderr)
            return 2

    issues = payload.get("issues") if isinstance(payload, dict) else None
    if not isinstance(issues, list) or not issues:
        print("error: input must be a JSON object with a non-empty 'issues' list", file=sys.stderr)
        return 2

    try:
        as_of = parse_iso(args.as_of + "T00:00:00Z") if args.as_of else latest_event(issues)
    except ValueError:
        print(f"error: --as-of must be YYYY-MM-DD, got {args.as_of!r}", file=sys.stderr)
        return 2
    if as_of is None:
        bad_rec = next((i for i in issues if not isinstance(i, dict)), None)
        if bad_rec is not None:
            print(f"error: every entry in 'issues' must be an object, got {bad_rec!r}", file=sys.stderr)
            return 2
        bad_ts = next((h.get("entered_at") for i in issues for h in (i.get("status_history") or [])
                       if isinstance(h, dict)), None)
        if bad_ts is not None:
            print(f"error: unparseable entered_at timestamp {bad_ts!r}; use ISO-8601 "
                  "(e.g. 2026-03-01T09:00:00Z), or pass --as-of", file=sys.stderr)
        else:
            print("error: no status_history entries with entered_at timestamps; pass --as-of", file=sys.stderr)
        return 2

    ready = args.ready_state or DEFAULT_READY_STATES
    in_progress = args.in_progress_state or DEFAULT_IN_PROGRESS_STATES
    done = args.done_state or DEFAULT_DONE_STATES

    try:
        data = compute_metrics(
            issues=issues,
            ready_states=ready,
            in_progress_states=in_progress,
            done_states=done,
            as_of=as_of,
            window_days=args.window_days,
            type_filter=args.type,
            ignore_missing=args.ignore_missing,
        )
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        print(f"error: bad issue data: {exc}", file=sys.stderr)
        return 2

    if args.type and data["read"]["issues_read"] == 0:
        types = sorted({str(i.get("type")) for i in issues if isinstance(i, dict) and i.get("type")})
        print(f"error: --type {args.type!r} matched no issues; types in the data: "
              f"{', '.join(types) or '(none)'}", file=sys.stderr)
        return 2
    data["demo"] = bool(args.demo)
    output = RENDERERS[args.format](data)
    if args.demo and args.format not in ("json", "text", "markdown"):
        output = "DEMO DATA\n\n" + output

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)
    else:
        sys.stdout.write(output)

    return 1 if data["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
