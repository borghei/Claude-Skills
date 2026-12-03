#!/usr/bin/env python3
"""
Retrospective Analyzer

Reads a JSON file with a "retrospectives" list and reports whether action items
land, which problems keep coming back, and which action items lack an owner or date.
Every finding quotes the retro data and gives a concrete fix.

Usage:
    python retrospective_analyzer.py sprint_data.json
    python retrospective_analyzer.py sprint_data.json --format json
    python retrospective_analyzer.py sprint_data.json --as-of 2024-03-01

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import os
import statistics
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprint_io import InputError, finding, load_object, number, render_findings, verdict  # noqa: E402

# Keyword themes are a heuristic: a retro line is tagged with every theme whose keyword it contains.
THEME_CATEGORIES = {
    "communication": ["communication", "standup", "feedback", "information", "clarity", "alignment",
                      "sync", "reporting", "transparency", "visibility"],
    "process": ["process", "workflow", "scrum", "ceremony", "planning", "estimation", "estimate",
                "refinement", "definition of done", "story definition"],
    "technical": ["technical", "code", "bug", "testing", "deployment", "architecture",
                  "infrastructure", "tools", "performance", "automation", "ci/cd", "tech debt"],
    "team_dynamics": ["collaboration", "support", "morale", "motivation", "engagement", "culture",
                      "trust", "conflict", "workload", "capacity", "burnout"],
    "external": ["customer", "stakeholder", "management", "product owner", "requirement", "priority",
                 "deadline", "dependency", "vendor", "third party", "third-party", "external", "api team"],
}

COMPLETION_STATUS_MAPPING = {
    "completed": ["done", "completed", "finished", "resolved", "closed", "achieved"],
    "in_progress": ["in progress", "in_progress", "ongoing", "working on", "started", "partial"],
    "blocked": ["blocked", "stuck", "waiting", "dependent", "impediment"],
    "cancelled": ["cancelled", "dropped", "abandoned", "not needed", "deprioritized"],
    "not_started": ["not started", "not_started", "pending", "todo", "planned", "upcoming", "open"],
}

# Heuristic thresholds (internal, not an external benchmark).
MIN_COMPLETION_RATE = 0.70
MAX_ACTIONS_PER_RETRO = 5
PERSISTENT_MIN_RETROS = 3
PERSISTENT_MIN_SHARE = 0.60


def _parse_date(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


class ActionItem:
    def __init__(self, data: Dict[str, Any], sprint_number: int):
        self.id: str = str(data.get("id") or "(no id)")
        self.description: str = str(data.get("description") or "").strip()
        self.owner: str = str(data.get("owner") or "").strip()
        self.due_date: Optional[str] = data.get("due_date") if isinstance(data.get("due_date"), str) else None
        self.status_raw: str = str(data.get("status") or "").strip()
        self.created_sprint: int = sprint_number
        completed = number(data.get("completed_sprint"))
        self.completed_sprint: Optional[int] = int(completed) if completed is not None else None
        self.normalized_status = self._normalize(self.status_raw.lower())

    @staticmethod
    def _normalize(status: str) -> str:
        if not status:
            return "unknown"
        for category, words in COMPLETION_STATUS_MAPPING.items():
            if status in words:  # exact match first: "not started" must not match "started"
                return category
        for category in ("not_started", "completed", "blocked", "cancelled", "in_progress"):
            if any(w in status for w in COMPLETION_STATUS_MAPPING[category]):
                return category
        return "unknown"

    @property
    def is_completed(self) -> bool:
        return self.normalized_status == "completed"

    @property
    def is_open(self) -> bool:
        return self.normalized_status not in ("completed", "cancelled")

    def quote(self) -> str:
        return f"{self.id} \"{self.description}\" (status {self.status_raw or 'missing'})"


class Retro:
    def __init__(self, data: Dict[str, Any]):
        self.sprint_number: int = int(data["sprint_number"])
        self.date: str = str(data.get("date") or "")
        self.attendees = data.get("attendees") if isinstance(data.get("attendees"), list) else None
        self.duration = number(data.get("duration_minutes"))
        self.went_well: List[str] = [str(x) for x in data.get("went_well") or [] if isinstance(x, str)]
        self.to_improve: List[str] = [str(x) for x in data.get("to_improve") or [] if isinstance(x, str)]
        items = data.get("action_items")
        self.actions_reported = isinstance(items, list)
        self.action_items = [ActionItem(i, self.sprint_number) for i in (items or []) if isinstance(i, dict)]

    def improve_themes(self) -> Dict[str, List[str]]:
        """theme -> the to_improve lines that matched it."""
        found: Dict[str, List[str]] = {}
        for line in self.to_improve:
            low = line.lower()
            for theme, words in THEME_CATEGORIES.items():
                if any(w in low for w in words):
                    found.setdefault(theme, []).append(line)
        return found


class RetroAnalysisResult:
    def __init__(self):
        self.data_read: Dict[str, Any] = {}
        self.summary: Dict[str, Any] = {}
        self.action_item_analysis: Dict[str, Any] = {}
        self.theme_analysis: Dict[str, Any] = {}
        self.findings: List[Dict[str, str]] = []
        self.as_of: str = ""


def load_retros(data: Dict[str, Any]):
    raw = data.get("retrospectives")
    if not isinstance(raw, list):
        raise InputError("no 'retrospectives' list found (see assets/sample_sprint_data.json)")
    retros, notes, seen = [], [], set()
    for index, record in enumerate(raw, 1):
        label = f"retrospectives[{index}]"
        if not isinstance(record, dict):
            notes.append(f"{label}: skipped, not an object")
        elif number(record.get("sprint_number")) is None:
            notes.append(f"{label}: skipped, missing or non-numeric sprint_number")
        elif not any(isinstance(record.get(k), list) for k in ("went_well", "to_improve", "action_items")):
            notes.append(f"{label}: skipped, none of went_well, to_improve, action_items is a list")
        elif record["sprint_number"] in seen:
            notes.append(f"{label}: skipped, duplicate sprint_number {record['sprint_number']}")
        else:
            seen.add(record["sprint_number"])
            retros.append(Retro(record))
    if not retros:
        detail = "; ".join(notes[:3]) if notes else "the list is empty"
        raise InputError(f"no usable retrospectives ({detail})")
    retros.sort(key=lambda r: r.sprint_number)
    return retros, notes


def analyze_retrospectives(data: Dict[str, Any], as_of: Optional[str] = None) -> RetroAnalysisResult:
    result = RetroAnalysisResult()
    retros, notes = load_retros(data)
    if as_of is not None and _parse_date(as_of) is None:
        raise InputError(f"--as-of must be YYYY-MM-DD, got '{as_of}'")
    dates = [d for d in (_parse_date(r.date) for r in retros) if d]
    ref = _parse_date(as_of) if as_of else (max(dates) if dates else None)
    result.as_of = ref.strftime("%Y-%m-%d") if ref else ""
    result.data_read = {"retros_in_file": len(data["retrospectives"]), "retros_used": len(retros), "skipped": notes,
                        "reference_date_for_overdue": result.as_of or "none (no retro dates; overdue not assessed)"}

    team = data.get("team_info") if isinstance(data.get("team_info"), dict) else {}
    team_size = number(team.get("size"))
    attendance = None
    if team_size and team_size > 0:
        rates = [len(r.attendees) / team_size for r in retros if r.attendees is not None]
        attendance = statistics.mean(rates) if rates else None
    durations = [r.duration for r in retros if r.duration]
    result.summary = {
        "total_retrospectives": len(retros),
        "first_sprint": retros[0].sprint_number,
        "last_sprint": retros[-1].sprint_number,
        "average_duration_minutes": statistics.mean(durations) if durations else None,
        "average_attendance": attendance,
        "attendance_note": None if attendance is not None else "not reported: needs team_info.size and attendees lists",
    }

    latest = retros[-1].sprint_number
    all_items = [i for r in retros for i in r.action_items]
    due_items = [i for i in all_items if i.created_sprint < latest]  # items from the latest retro are not yet due
    completed = [i for i in due_items if i.is_completed]
    cancelled = [i for i in due_items if i.normalized_status == "cancelled"]
    counted = [i for i in due_items if i.normalized_status != "cancelled"]
    open_items = [i for i in counted if i.is_open]
    overdue = []
    for item in all_items:
        due = _parse_date(item.due_date)
        if ref and due and due < ref and item.is_open:
            overdue.append(item)
    times = [i.completed_sprint - i.created_sprint for i in completed
             if i.completed_sprint is not None and i.completed_sprint >= i.created_sprint]
    result.action_item_analysis = {
        "total_action_items": len(all_items),
        "items_from_earlier_retros": len(due_items),
        "completed": len(completed),
        "cancelled_excluded": len(cancelled),
        "completion_rate": len(completed) / len(counted) if counted else None,
        "average_sprints_to_complete": statistics.mean(times) if times else None,
        "overdue": [{"id": i.id, "due_date": i.due_date, "status": i.status_raw} for i in overdue],
        "unknown_status": [i.id for i in all_items if i.normalized_status == "unknown"],
    }

    # Recurring problems: to_improve lines tagged with the same theme in many retros.
    per_theme: Dict[str, Dict[int, List[str]]] = {}
    for r in retros:
        for theme, lines in r.improve_themes().items():
            per_theme.setdefault(theme, {})[r.sprint_number] = lines
    persistent = []
    for theme, by_sprint in per_theme.items():
        share = len(by_sprint) / len(retros)
        if len(by_sprint) >= PERSISTENT_MIN_RETROS and share >= PERSISTENT_MIN_SHARE:
            persistent.append({"theme": theme, "retros": sorted(by_sprint), "share": share,
                               "examples": {str(s): by_sprint[s][0] for s in sorted(by_sprint)[:3]}})
    persistent.sort(key=lambda p: (-p["share"], p["theme"]))
    result.theme_analysis = {
        "method": "keyword match on to_improve lines (heuristic)",
        "themes": {t: {"retros_mentioning": len(v), "share": len(v) / len(retros)} for t, v in sorted(per_theme.items())},
        "persistent": persistent,
    }

    # ----- findings -----
    findings: List[Dict[str, str]] = []
    rate = result.action_item_analysis["completion_rate"]
    if rate is not None and rate < MIN_COMPLETION_RATE:
        listed = "; ".join(i.quote() for i in open_items[:3])
        findings.append(finding(
            "action-items-not-landing",
            f"{len(completed)} of {len(counted)} action items from retros before sprint {latest} are done "
            f"({rate:.0%}); still open: {listed}",
            f"at least {MIN_COMPLETION_RATE:.0%} completed by the next retro (internal heuristic)",
            f"Open sprint {latest + 1}'s retro by closing or dropping {open_items[0].id} and the other "
            f"{len(open_items) - 1} open item(s), and write at most 3 new actions, each with an owner and a date."))
    for item in overdue[:3]:
        findings.append(finding(
            "action-overdue", f"{item.quote()} was due {item.due_date}, reference date {result.as_of}",
            "open past its due date",
            f"Ask {item.owner or 'the owner (none recorded)'} on {item.id}: finish it this sprint, set a new date, or cancel it."))
    if len(overdue) > 3:
        findings.append(finding(
            "action-overdue", f"{len(overdue) - 3} more overdue: " + ", ".join(i.id for i in overdue[3:]),
            "open past its due date", "Triage these in the same retro opener: finish, re-date or cancel each."))
    unowned = [i for i in all_items if i.is_open and (not i.owner or not i.due_date)]
    if unowned:
        findings.append(finding(
            "action-missing-owner-or-date",
            "; ".join(f"{i.id} \"{i.description}\" (owner: {i.owner or 'missing'}, due: {i.due_date or 'missing'})" for i in unowned[:3]),
            "every open action needs an owner and a due date",
            "Set both fields on each listed item before the next sprint starts."))
    for r in retros:
        if len(r.action_items) > MAX_ACTIONS_PER_RETRO:
            findings.append(finding(
                "too-many-actions", f"sprint {r.sprint_number} retro produced {len(r.action_items)} action items",
                f"more than {MAX_ACTIONS_PER_RETRO} per retro (internal heuristic)",
                f"Keep the top 3 by impact for sprint {r.sprint_number + 1}; move the rest to the backlog."))
    for p in persistent[:2]:
        ex = "; ".join(f"S{s}: \"{line}\"" for s, line in p["examples"].items())
        findings.append(finding(
            "recurring-problem", f"theme '{p['theme']}' in to_improve in {len(p['retros'])} of {len(retros)} retros ({p['share']:.0%}) - {ex}",
            f"in {PERSISTENT_MIN_RETROS}+ retros and at least {PERSISTENT_MIN_SHARE:.0%} of them (internal heuristic, keyword match)",
            f"Spend the next retro on one 5-whys for '{p['theme']}' using those lines, and attach one owned experiment instead of a new generic action."))
    result.findings = findings
    return result


def format_text_output(result: RetroAnalysisResult) -> str:
    dr, s, a = result.data_read, result.summary, result.action_item_analysis
    lines = ["=" * 60, "RETROSPECTIVE ANALYSIS REPORT", "=" * 60, "",
             f"Read {dr['retros_used']} of {dr['retros_in_file']} retrospectives (sprints {s['first_sprint']}-{s['last_sprint']}). "
             f"Overdue reference date: {dr['reference_date_for_overdue']}."]
    lines += [f"  {n}" for n in dr["skipped"]]
    lines += ["", "ACTION ITEMS", "-" * 30,
              f"Total: {a['total_action_items']}; from earlier retros: {a['items_from_earlier_retros']}"]
    if a["completion_rate"] is None:
        lines.append("Completion rate: not measurable (no action items from earlier retros)")
    else:
        lines.append(f"Completion rate: {a['completion_rate']:.0%} ({a['completed']} done, {a['cancelled_excluded']} cancelled excluded)")
    if a["average_sprints_to_complete"] is not None:
        lines.append(f"Average sprints to complete: {a['average_sprints_to_complete']:.1f}")
    lines.append(f"Overdue: {len(a['overdue'])}")
    if a["unknown_status"]:
        lines.append(f"Unrecognised or missing status: {', '.join(a['unknown_status'])}")
    lines += ["", "SESSION", "-" * 30]
    lines.append("Average duration: " + (f"{s['average_duration_minutes']:.0f} min" if s["average_duration_minutes"] else "not reported"))
    lines.append("Average attendance: " + (f"{s['average_attendance']:.0%}" if s["average_attendance"] is not None else s["attendance_note"]))
    lines += ["", "THEMES IN to_improve (keyword heuristic)", "-" * 30]
    themes = result.theme_analysis["themes"]
    lines += [f"{t.replace('_', ' ')}: {v['retros_mentioning']} retros ({v['share']:.0%})" for t, v in themes.items()] or ["none matched"]
    lines.append("")
    lines += render_findings(result.findings)
    lines += ["", verdict(result.findings)]
    return "\n".join(lines)


def format_json_output(result: RetroAnalysisResult) -> Dict[str, Any]:
    return {"verdict": verdict(result.findings), "data_read": result.data_read, "summary": result.summary,
            "action_item_analysis": result.action_item_analysis, "theme_analysis": result.theme_analysis,
            "findings": result.findings, "next_actions": [f["fix"] for f in result.findings[:3]]}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze retrospective data: action-item follow-through and recurring problems. "
                    "Exit 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("data_file", help="JSON file with a 'retrospectives' list (see assets/sample_sprint_data.json)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    parser.add_argument("--as-of", help="YYYY-MM-DD reference date for overdue items (default: latest retro date in the file)")
    args = parser.parse_args()
    try:
        result = analyze_retrospectives(load_object(args.data_file), args.as_of)
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(format_json_output(result), indent=2, default=str))
    else:
        print(format_text_output(result))
    return 1 if result.findings else 0


if __name__ == "__main__":
    sys.exit(main())
