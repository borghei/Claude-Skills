#!/usr/bin/env python3
"""
Sprint Capacity Calculator

Calculates sprint capacity from team data, accounting for ceremony overhead,
PTO, allocation percentages, and focus factor. Supports historical velocity
for story point estimation and provides both JSON and human-readable output.

Usage:
    python sprint_capacity_calculator.py team_data.json
    python sprint_capacity_calculator.py team_data.json --format json
    python sprint_capacity_calculator.py --demo
    python sprint_capacity_calculator.py --demo --format json

Input keys: sprint_length_days (required), team_members[] (each: name, available_days,
hours_per_day, allocation_percent, planned_pto_days), and optionally
historical_velocity + historical_net_hours (the net hours that velocity was produced with),
proposed_commitment_points, ceremony_hours_per_member.

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprint_io import InputError, finding, load_object, number, render_findings, verdict  # noqa: E402
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Constants and Configuration
# ---------------------------------------------------------------------------

# Focus factors and ceremony lengths below are planning heuristics (typical Scrum Guide
# time-boxes for a two-week sprint), not measured data. Override ceremonies with
# "ceremony_hours_per_member" in the input.
FOCUS_FACTOR_RANGE: Dict[str, float] = {
    "optimistic": 0.85,
    "realistic": 0.80,
}

# Ceremony durations in hours (for the entire sprint)
CEREMONY_DEFAULTS: Dict[str, Any] = {
    "sprint_planning_hours": 2.0,
    "daily_standup_minutes": 15,  # Per day
    "sprint_review_hours": 1.0,
    "sprint_retro_hours": 1.0,
    "backlog_refinement_hours": 1.0,
}

DEMO_DATA: Dict[str, Any] = {
    "sprint_length_days": 10,
    "historical_velocity": 42,
    "historical_net_hours": 190,
    "team_members": [
        {
            "name": "Alice Chen",
            "role": "Senior Developer",
            "available_days": 10,
            "hours_per_day": 6,
            "allocation_percent": 100,
            "planned_pto_days": 0,
        },
        {
            "name": "Bob Martinez",
            "role": "Developer",
            "available_days": 10,
            "hours_per_day": 6,
            "allocation_percent": 100,
            "planned_pto_days": 2,
        },
        {
            "name": "Carol Johnson",
            "role": "Developer",
            "available_days": 10,
            "hours_per_day": 6,
            "allocation_percent": 80,
            "planned_pto_days": 0,
        },
        {
            "name": "David Kim",
            "role": "QA Engineer",
            "available_days": 10,
            "hours_per_day": 6,
            "allocation_percent": 100,
            "planned_pto_days": 1,
        },
        {
            "name": "Eva Patel",
            "role": "Tech Lead",
            "available_days": 10,
            "hours_per_day": 6,
            "allocation_percent": 50,
            "planned_pto_days": 0,
        },
    ],
}


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

class TeamMember:
    """One team member. All numeric fields are required; nothing is defaulted."""

    FIELDS = ("available_days", "hours_per_day", "allocation_percent", "planned_pto_days")

    def __init__(self, data: Dict[str, Any], index: int):
        if not isinstance(data, dict):
            raise InputError(f"team_members[{index}] is not an object")
        self.name: str = str(data.get("name") or f"member {index}")
        missing = [k for k in self.FIELDS if number(data.get(k)) is None]
        if missing:
            raise InputError(f"team_members[{index}] ({self.name}) missing or non-numeric: {', '.join(missing)}")
        self.role: str = str(data.get("role") or "")
        self.available_days = float(data["available_days"])
        self.hours_per_day = float(data["hours_per_day"])
        self.allocation_percent = float(data["allocation_percent"])
        self.planned_pto_days = float(data["planned_pto_days"])
        if min(self.available_days, self.hours_per_day, self.allocation_percent, self.planned_pto_days) < 0 \
                or self.hours_per_day > 24 or self.allocation_percent > 100:
            raise InputError(f"team_members[{index}] ({self.name}) has a value out of range "
                             "(negative, hours_per_day > 24 or allocation_percent > 100)")
        override = number(data.get("ceremonies_hours"))
        self.ceremonies_hours_override: Optional[float] = override


class CapacityResult:
    """Complete capacity calculation results."""

    def __init__(self):
        self.team_size: int = 0
        self.sprint_length_days: float = 0
        self.findings: List[Dict[str, str]] = []
        self.demo: bool = False
        self.member_breakdown: List[Dict[str, Any]] = []
        self.ceremony_overhead: Dict[str, Any] = {}
        self.total_gross_hours: float = 0.0
        self.total_ceremony_hours: float = 0.0
        self.total_net_hours: float = 0.0
        self.focus_adjusted_hours: Dict[str, float] = {}
        self.estimated_story_points: Optional[Dict[str, Any]] = None
        self.warnings: List[str] = []


# ---------------------------------------------------------------------------
# Core Calculation Functions
# ---------------------------------------------------------------------------

def calculate_ceremony_overhead(sprint_length_days: float, override: Optional[float] = None) -> Dict[str, Any]:
    """Calculate total ceremony overhead for the sprint (heuristic time-boxes unless overridden)."""
    if override is not None:
        return {"sprint_planning": None, "daily_standups": None, "sprint_review": None, "sprint_retro": None,
                "backlog_refinement": None, "total_per_member": round(override, 2), "source": "input ceremony_hours_per_member"}
    daily_standup_total = (
        CEREMONY_DEFAULTS["daily_standup_minutes"] * sprint_length_days / 60.0
    )
    planning = CEREMONY_DEFAULTS["sprint_planning_hours"]
    review = CEREMONY_DEFAULTS["sprint_review_hours"]
    retro = CEREMONY_DEFAULTS["sprint_retro_hours"]
    refinement = CEREMONY_DEFAULTS["backlog_refinement_hours"]

    total = daily_standup_total + planning + review + retro + refinement

    return {
        "sprint_planning": planning,
        "daily_standups": round(daily_standup_total, 2),
        "sprint_review": review,
        "sprint_retro": retro,
        "backlog_refinement": refinement,
        "total_per_member": round(total, 2),
        "source": "heuristic default time-boxes",
    }


def calculate_member_capacity(
    member: TeamMember,
    ceremony_hours: float,
) -> Dict[str, Any]:
    """Calculate capacity for a single team member."""
    working_days = member.available_days - member.planned_pto_days
    if working_days < 0:
        working_days = 0

    gross_hours = working_days * member.hours_per_day * (member.allocation_percent / 100.0)

    if member.ceremonies_hours_override is not None:
        member_ceremony_hours = member.ceremonies_hours_override
    else:
        # Scale ceremony hours by allocation (partially allocated members attend fewer ceremonies)
        member_ceremony_hours = ceremony_hours * (member.allocation_percent / 100.0)

    net_hours = gross_hours - member_ceremony_hours
    if net_hours < 0:
        net_hours = 0.0

    return {
        "name": member.name,
        "role": member.role,
        "available_days": member.available_days,
        "pto_days": member.planned_pto_days,
        "working_days": working_days,
        "allocation_percent": member.allocation_percent,
        "gross_hours": round(gross_hours, 2),
        "ceremony_hours": round(member_ceremony_hours, 2),
        "net_hours": round(net_hours, 2),
    }


def calculate_capacity(data: Dict[str, Any]) -> CapacityResult:
    """Perform full sprint capacity calculation."""
    result = CapacityResult()

    sprint_length_days = number(data.get("sprint_length_days"))
    if sprint_length_days is None or sprint_length_days <= 0:
        raise InputError("'sprint_length_days' is required and must be a positive number (see assets/sample_team_data.json)")
    result.sprint_length_days = sprint_length_days
    team_members_data = data.get("team_members")
    if not isinstance(team_members_data, list) or not team_members_data:
        raise InputError("input needs a non-empty 'team_members' list (see assets/sample_team_data.json); "
                         "sprint history files belong to velocity_analyzer.py")

    members = [TeamMember(m, i) for i, m in enumerate(team_members_data, 1)]
    result.team_size = len(members)
    override = number(data.get("ceremony_hours_per_member"))
    ceremony_info = calculate_ceremony_overhead(sprint_length_days, override)
    result.ceremony_overhead = ceremony_info
    ceremony_hours_per_member = ceremony_info["total_per_member"]

    # Calculate per-member capacity
    total_gross = 0.0
    total_ceremony = 0.0
    total_net = 0.0

    for member in members:
        breakdown = calculate_member_capacity(member, ceremony_hours_per_member)
        result.member_breakdown.append(breakdown)
        total_gross += breakdown["gross_hours"]
        total_ceremony += breakdown["ceremony_hours"]
        total_net += breakdown["net_hours"]

    result.total_gross_hours = round(total_gross, 2)
    result.total_ceremony_hours = round(total_ceremony, 2)
    result.total_net_hours = round(total_net, 2)

    # Apply focus factor
    result.focus_adjusted_hours = {
        "optimistic_85pct": round(total_net * FOCUS_FACTOR_RANGE["optimistic"], 2),
        "realistic_80pct": round(total_net * FOCUS_FACTOR_RANGE["realistic"], 2),
    }

    # Story points only when the input says which net hours the historical velocity came from.
    velocity = number(data.get("historical_velocity"))
    hist_hours = number(data.get("historical_net_hours"))
    realistic_hours = result.focus_adjusted_hours["realistic_80pct"]
    if velocity and velocity > 0 and hist_hours and hist_hours > 0:
        points_per_hour = velocity / hist_hours
        result.estimated_story_points = {
            "historical_velocity": velocity,
            "historical_net_hours": hist_hours,
            "points_per_net_hour": points_per_hour,
            "basis": "velocity scaled by this sprint's net hours versus the sprint that produced the velocity",
            "estimate_from_net_hours": round(points_per_hour * total_net, 1),
            "realistic_estimate": round(points_per_hour * realistic_hours, 1),
            "optimistic_estimate": round(points_per_hour * result.focus_adjusted_hours["optimistic_85pct"], 1),
        }
    elif velocity is not None:
        result.warnings.append(f"historical_velocity {velocity:g} given without historical_net_hours: "
                               "points are not derived because velocity cannot be scaled to this team's hours.")
    proposed = number(data.get("proposed_commitment_points"))
    if proposed is not None and result.estimated_story_points:
        limit = result.estimated_story_points["realistic_estimate"]
        if proposed > limit:
            result.findings.append(finding(
                "commitment-over-capacity", f"proposed commitment {proposed:g} points vs realistic estimate {limit:g} points "
                f"({realistic_hours:.0f} focus-adjusted hours at {result.estimated_story_points['points_per_net_hour']:.2f} points/hour)",
                "commitment above the realistic estimate (heuristic 80% focus factor)",
                f"Lower the commitment to {limit:.0f} points or move {proposed - limit:.0f} points to the next sprint."))
    elif proposed is not None:
        result.warnings.append("proposed_commitment_points ignored: needs historical_velocity and historical_net_hours.")

    for b in result.member_breakdown:
        if b["pto_days"] > b["available_days"]:
            result.findings.append(finding(
                "pto-exceeds-days", f"{b['name']}: planned_pto_days {b['pto_days']:g} > available_days {b['available_days']:g}",
                "PTO cannot exceed available days", f"Correct {b['name']}'s days: capacity is counted as 0 hours until you do."))
        elif b["pto_days"] > b["available_days"] * 0.5:
            result.findings.append(finding(
                "pto-over-half", f"{b['name']}: {b['pto_days']:g} of {b['available_days']:g} days on PTO",
                "more than 50% of the sprint on PTO (heuristic)",
                f"Do not give {b['name']} sprint-critical stories; plan their items as stretch or pair them."))
        if b["allocation_percent"] < 50:
            result.findings.append(finding(
                "low-allocation", f"{b['name']}: allocation_percent {b['allocation_percent']:g}",
                "below 50% allocation (heuristic)",
                f"Count {b['name']} as a contributor, not an owner of committed stories, or raise the allocation."))
        if b["net_hours"] == 0:
            result.findings.append(finding(
                "no-net-hours", f"{b['name']}: gross {b['gross_hours']:g}h, ceremonies {b['ceremony_hours']:g}h, net 0h",
                "net hours must be above 0", f"Remove {b['name']} from the roster for this sprint or fix their inputs."))
    ceremony_share = result.total_ceremony_hours / result.total_gross_hours if result.total_gross_hours else 0
    if result.total_gross_hours and ceremony_share > 0.15:
        result.findings.append(finding(
            "ceremony-load", f"ceremonies take {result.total_ceremony_hours:.0f}h of {result.total_gross_hours:.0f}h gross ({ceremony_share:.0%})",
            "above 15% of gross hours (heuristic)",
            "Shorten stand-ups to 15 minutes or merge refinement into planning; or set ceremony_hours_per_member to the real figure."))
    return result


# ---------------------------------------------------------------------------
# Output Formatting
# ---------------------------------------------------------------------------

def format_text_output(result: CapacityResult) -> str:
    lines = ["=" * 60, "SPRINT CAPACITY CALCULATION REPORT", "=" * 60, ""]
    if result.demo:
        lines += ["DEMO DATA: built-in roster, not your team.", ""]
    lines += [f"Read {result.team_size} team members, sprint length {result.sprint_length_days:g} days.", ""]
    c = result.ceremony_overhead
    lines += ["CEREMONY OVERHEAD (per member, " + c["source"] + ")", "-" * 30]
    if c["sprint_planning"] is not None:
        lines += [f"Planning {c['sprint_planning']:.1f}h, standups {c['daily_standups']:.1f}h, review {c['sprint_review']:.1f}h, "
                  f"retro {c['sprint_retro']:.1f}h, refinement {c['backlog_refinement']:.1f}h"]
    lines += [f"Total per member: {c['total_per_member']:.1f}h", "", "TEAM MEMBER CAPACITY", "-" * 30]
    header = f"{'Name':<20} {'Days':<6} {'PTO':<5} {'Alloc%':<7} {'Gross':<7} {'Cere.':<7} {'Net':<7}"
    lines += [header, "-" * len(header)]
    for m in result.member_breakdown:
        lines.append(f"{m['name']:<20} {m['working_days']:<6g} {m['pto_days']:<5g} {m['allocation_percent']:<7.0f} "
                     f"{m['gross_hours']:<7.1f} {m['ceremony_hours']:<7.1f} {m['net_hours']:<7.1f}")
    f = result.focus_adjusted_hours
    lines += ["", "CAPACITY SUMMARY", "-" * 30,
              f"Gross {result.total_gross_hours:.1f}h, ceremonies {result.total_ceremony_hours:.1f}h, net {result.total_net_hours:.1f}h",
              f"Focus-adjusted (heuristic): realistic 80% = {f['realistic_80pct']:.1f}h, optimistic 85% = {f['optimistic_85pct']:.1f}h", ""]
    sp = result.estimated_story_points
    if sp:
        lines += ["STORY POINT ESTIMATE", "-" * 30,
                  f"Velocity {sp['historical_velocity']:g} on {sp['historical_net_hours']:g} net hours = {sp['points_per_net_hour']:.3f} points/hour",
                  f"Realistic: {sp['realistic_estimate']:g} points; optimistic: {sp['optimistic_estimate']:g} points", "",
                  "PASTE-READY COMMITMENT", f"- Sprint capacity: {sp['realistic_estimate']:.0f} points ({f['realistic_80pct']:.0f} focus-adjusted hours).", ""]
    if result.warnings:
        lines += ["NOTES", "-" * 30] + [f"- {w}" for w in result.warnings] + [""]
    lines += render_findings(result.findings)
    lines += ["", verdict(result.findings)]
    return "\n".join(lines)


def format_json_output(result: CapacityResult) -> Dict[str, Any]:
    return {
        "verdict": verdict(result.findings),
        "demo": result.demo,
        "data_read": {"team_members": result.team_size, "sprint_length_days": result.sprint_length_days},
        "ceremony_overhead": result.ceremony_overhead,
        "member_breakdown": result.member_breakdown,
        "capacity_summary": {"total_gross_hours": result.total_gross_hours,
                             "total_ceremony_hours": result.total_ceremony_hours,
                             "total_net_hours": result.total_net_hours,
                             "focus_adjusted_hours": result.focus_adjusted_hours},
        "estimated_story_points": result.estimated_story_points,
        "notes": result.warnings,
        "findings": result.findings,
        "next_actions": [x["fix"] for x in result.findings[:3]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Calculate sprint capacity from team data with ceremony overhead and focus factor. "
                    "Exit 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("data_file", nargs="?", help="JSON file with sprint_length_days and team_members (see assets/sample_team_data.json)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    parser.add_argument("--demo", action="store_true", help="Run the built-in roster (output is labelled DEMO DATA)")
    args = parser.parse_args()
    if not args.demo and not args.data_file:
        print("Error: provide a data_file or use --demo", file=sys.stderr)
        return 2
    try:
        data = DEMO_DATA if args.demo else load_object(args.data_file, "sample_team_data.json")
        result = calculate_capacity(data)
        result.demo = args.demo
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
