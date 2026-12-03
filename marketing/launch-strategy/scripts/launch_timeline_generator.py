#!/usr/bin/env python3
"""Launch Timeline Generator - Generate phased launch timelines with milestones.

Creates a dated week-by-week launch plan from a launch date and tier. The task
templates are an internal heuristic (lead times are not industry benchmarks);
dates, warnings and any custom tasks come from your input.

Usage:
    python3 launch_timeline_generator.py --date 2027-04-14 --tier 1
    python3 launch_timeline_generator.py config.json --format json
    config.json: {"launch_date": "2027-04-14", "tier": 2, "custom_tasks": [{"task": "...", "owner": "...", "week_offset": -3}]}

Exit codes: 0 timeline written, 2 unusable input (bad date, tier, file or config).
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta


TIER_1_TIMELINE = [
    {"week_offset": -8, "phase": "Foundation", "tasks": [
        {"task": "Define positioning and messaging", "owner": "PMM", "priority": "critical"},
        {"task": "Identify primary audience segment", "owner": "PMM", "priority": "critical"},
        {"task": "Draft competitive positioning", "owner": "PMM", "priority": "high"},
        {"task": "Begin asset creation brief", "owner": "Marketing", "priority": "high"},
    ]},
    {"week_offset": -6, "phase": "Asset Creation", "tasks": [
        {"task": "Write landing page copy", "owner": "Copywriter", "priority": "critical"},
        {"task": "Create product screenshots/demo video", "owner": "Design", "priority": "critical"},
        {"task": "Draft blog announcement post", "owner": "Content", "priority": "high"},
        {"task": "Draft email announcement", "owner": "Email", "priority": "high"},
        {"task": "Create social media content calendar", "owner": "Social", "priority": "medium"},
    ]},
    {"week_offset": -4, "phase": "Channel Preparation", "tasks": [
        {"task": "Build and test landing page", "owner": "Web", "priority": "critical"},
        {"task": "Set up tracking and UTMs", "owner": "Analytics", "priority": "critical"},
        {"task": "Prepare Product Hunt listing", "owner": "Marketing", "priority": "medium"},
        {"task": "Draft press release / media pitch", "owner": "PR", "priority": "medium"},
        {"task": "Begin audience warming on social", "owner": "Social", "priority": "medium"},
        {"task": "Set up waitlist if applicable", "owner": "Web", "priority": "medium"},
    ]},
    {"week_offset": -2, "phase": "Final Preparation", "tasks": [
        {"task": "Review all assets (final approval)", "owner": "Marketing Lead", "priority": "critical"},
        {"task": "Load email sequences and test", "owner": "Email", "priority": "critical"},
        {"task": "Schedule social posts", "owner": "Social", "priority": "high"},
        {"task": "Brief team on launch plan", "owner": "Marketing Lead", "priority": "critical"},
        {"task": "Brief support team", "owner": "Support Lead", "priority": "high"},
        {"task": "Configure paid ad campaigns", "owner": "Paid", "priority": "high"},
        {"task": "Document rollback plan", "owner": "Engineering", "priority": "medium"},
    ]},
    {"week_offset": -1, "phase": "Pre-Launch Week", "tasks": [
        {"task": "Final landing page QA", "owner": "QA", "priority": "critical"},
        {"task": "Test all tracking fires correctly", "owner": "Analytics", "priority": "critical"},
        {"task": "Confirm partner co-promotions", "owner": "Partnerships", "priority": "medium"},
        {"task": "Send pre-launch teaser to VIP list", "owner": "Email", "priority": "medium"},
        {"task": "Prepare launch day war room", "owner": "Marketing Lead", "priority": "high"},
    ]},
    {"week_offset": 0, "phase": "LAUNCH WEEK", "tasks": [
        {"task": "Launch Day: Flip page live, send emails, publish posts", "owner": "All", "priority": "critical"},
        {"task": "Monitor analytics every 2 hours", "owner": "Analytics", "priority": "critical"},
        {"task": "Respond to all comments/questions", "owner": "Social + Support", "priority": "critical"},
        {"task": "Product Hunt engagement (if applicable)", "owner": "Founders", "priority": "high"},
        {"task": "Send Day 2 follow-up content", "owner": "Content", "priority": "high"},
        {"task": "Share early results with team", "owner": "Marketing Lead", "priority": "medium"},
    ]},
    {"week_offset": 1, "phase": "Post-Launch Week 1", "tasks": [
        {"task": "Publish 'what we learned' content", "owner": "Content", "priority": "high"},
        {"task": "Collect early user testimonials", "owner": "CS", "priority": "high"},
        {"task": "Create comparison pages", "owner": "Content", "priority": "medium"},
        {"task": "Fix any reported issues", "owner": "Engineering", "priority": "critical"},
        {"task": "Share public metrics if impressive", "owner": "Social", "priority": "medium"},
    ]},
    {"week_offset": 3, "phase": "Post-Launch Month", "tasks": [
        {"task": "Publish case study or user story", "owner": "Content", "priority": "high"},
        {"task": "Submit to directories (G2, Capterra)", "owner": "Marketing", "priority": "medium"},
        {"task": "Run retargeting on non-converters", "owner": "Paid", "priority": "medium"},
        {"task": "Full launch retrospective", "owner": "Marketing Lead", "priority": "high"},
        {"task": "Document playbook for next launch", "owner": "Marketing Lead", "priority": "medium"},
    ]},
]

TIER_2_TIMELINE = [
    {"week_offset": -4, "phase": "Foundation & Assets", "tasks": [
        {"task": "Define messaging for feature", "owner": "PMM", "priority": "critical"},
        {"task": "Write feature page or update", "owner": "Copywriter", "priority": "critical"},
        {"task": "Draft blog post", "owner": "Content", "priority": "high"},
        {"task": "Create email announcement", "owner": "Email", "priority": "high"},
    ]},
    {"week_offset": -2, "phase": "Preparation", "tasks": [
        {"task": "Set up tracking", "owner": "Analytics", "priority": "critical"},
        {"task": "Schedule social posts", "owner": "Social", "priority": "high"},
        {"task": "Brief team", "owner": "Marketing Lead", "priority": "high"},
        {"task": "Load email sequences", "owner": "Email", "priority": "high"},
    ]},
    {"week_offset": 0, "phase": "LAUNCH", "tasks": [
        {"task": "Publish page, send email, post social", "owner": "All", "priority": "critical"},
        {"task": "Monitor analytics", "owner": "Analytics", "priority": "high"},
        {"task": "In-app notification active", "owner": "Product", "priority": "high"},
    ]},
    {"week_offset": 1, "phase": "Follow-Up", "tasks": [
        {"task": "Collect feedback and testimonials", "owner": "CS", "priority": "medium"},
        {"task": "Share results internally", "owner": "Marketing Lead", "priority": "medium"},
    ]},
]


TIER_3_TIMELINE = [
    {"week_offset": -1, "phase": "Preparation", "tasks": [
        {"task": "Write changelog entry or short post", "owner": "Content", "priority": "high"},
        {"task": "Update help docs and tooltips", "owner": "Support", "priority": "medium"},
        {"task": "Tell support what changed", "owner": "Product", "priority": "medium"},
    ]},
    {"week_offset": 0, "phase": "LAUNCH", "tasks": [
        {"task": "Publish changelog and send segment email", "owner": "Content", "priority": "high"},
    ]},
]

TEMPLATES = {1: TIER_1_TIMELINE, 2: TIER_2_TIMELINE, 3: TIER_3_TIMELINE}
PRIORITIES = ("critical", "high", "medium", "low")


class Unusable(Exception):
    pass


def parse_date(value, what="launch_date"):
    if not isinstance(value, str):
        raise Unusable(f"{what} is missing or not a string; expected YYYY-MM-DD")
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d")
    except ValueError:
        raise Unusable(f"{what} {value!r} is not a valid YYYY-MM-DD date")


def generate_timeline(launch_date, tier=1, custom_tasks=None, today=None):
    template = TEMPLATES[tier]
    today = today or date.today()
    phases, all_tasks, warnings = [], [], []
    for pt in template:
        start = launch_date + timedelta(weeks=pt["week_offset"])
        tasks = [dict(t, due_date=start.strftime("%Y-%m-%d"), status="pending") for t in pt["tasks"]]
        phases.append({"phase": pt["phase"], "start_date": start.strftime("%Y-%m-%d"),
                       "week_offset": pt["week_offset"], "tasks": tasks})
        all_tasks += tasks

    extra = []
    for i, ct in enumerate(custom_tasks or [], 1):
        if not isinstance(ct, dict) or not isinstance(ct.get("task"), str) or not ct["task"].strip():
            raise Unusable(f"custom_tasks[{i}] needs a 'task' string")
        wk = ct.get("week_offset", 0)
        if isinstance(wk, bool) or not isinstance(wk, (int, float)):
            raise Unusable(f"custom_tasks[{i}].week_offset must be a number of weeks relative to launch")
        pr = ct.get("priority", "medium")
        if pr not in PRIORITIES:
            raise Unusable(f"custom_tasks[{i}].priority {pr!r} must be one of {', '.join(PRIORITIES)}")
        entry = {"task": ct["task"].strip(), "owner": ct.get("owner", "unassigned"), "priority": pr,
                 "due_date": (launch_date + timedelta(weeks=wk)).strftime("%Y-%m-%d"), "status": "pending", "custom": True}
        extra.append(entry)
        all_tasks.append(entry)

    prep = launch_date + timedelta(weeks=template[0]["week_offset"])
    weekday = launch_date.strftime("%A")
    if launch_date.weekday() >= 5:
        warnings.append(f"Launch date {launch_date:%Y-%m-%d} is a {weekday}: weekend launches reach work audiences poorly (heuristic). Move to Tuesday-Thursday.")
    elif launch_date.weekday() in (0, 4):
        warnings.append(f"Launch date {launch_date:%Y-%m-%d} is a {weekday}: Monday and Friday launches are usually avoided (heuristic; Product Hunt guidance is Tuesday-Thursday). Move to Tuesday-Thursday.")
    if launch_date.date() < today:
        warnings.append(f"Launch date {launch_date:%Y-%m-%d} is in the past (today {today}). Pass a future date.")
    elif prep.date() < today:
        late = (today - prep.date()).days
        warnings.append(f"Preparation should have started {prep:%Y-%m-%d} ({late} days ago): compress phases or move the launch to {(today + (launch_date - prep)):%Y-%m-%d} or later.")

    return {
        "tier": tier, "launch_date": launch_date.strftime("%Y-%m-%d"), "launch_weekday": weekday,
        "preparation_start": prep.strftime("%Y-%m-%d"),
        "total_tasks": len(all_tasks), "critical_tasks": sum(t["priority"] == "critical" for t in all_tasks),
        "warnings": warnings, "phases": phases, "custom_tasks": extra,
    }


def format_report(tl):
    lines = [f"TIMELINE READY: Tier {tl['tier']} launch {tl['launch_date']} ({tl['launch_weekday']}), "
             f"prep starts {tl['preparation_start']}, {tl['total_tasks']} tasks ({tl['critical_tasks']} critical)", ""]
    for w in tl["warnings"]:
        lines.append(f"WARNING: {w}")
    if tl["warnings"]:
        lines.append("")
    lines += ["| Due | Phase | Priority | Task | Owner |", "|---|---|---|---|---|"]
    for ph in tl["phases"]:
        for t in ph["tasks"]:
            lines.append(f"| {t['due_date']} | {ph['phase']} | {t['priority']} | {t['task']} | {t['owner']} |")
    for t in tl["custom_tasks"]:
        lines.append(f"| {t['due_date']} | custom | {t['priority']} | {t['task']} | {t['owner']} |")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Generate a dated launch timeline from a launch date and tier")
    p.add_argument("input", nargs="?", help="JSON config file (launch_date, tier, custom_tasks)")
    p.add_argument("--date", help="Launch date (YYYY-MM-DD); overrides the file")
    p.add_argument("--tier", type=int, choices=[1, 2, 3], help="Launch tier (default: file value, else 1)")
    p.add_argument("--today", help="Treat this YYYY-MM-DD as today (for reproducible warnings)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    args = p.parse_args()
    try:
        config = {}
        if args.input:
            try:
                config = json.load(open(args.input, encoding="utf-8"))
            except (OSError, UnicodeDecodeError) as e:
                raise Unusable(f"cannot read {args.input}: {e.__class__.__name__}")
            except json.JSONDecodeError as e:
                raise Unusable(f"{args.input} is not valid JSON ({e.msg} at line {e.lineno})")
            if not isinstance(config, dict):
                raise Unusable("config must be a JSON object")
        raw = args.date or config.get("launch_date") or config.get("date")
        if raw is None:
            raise Unusable("no launch date: pass --date YYYY-MM-DD or a config file with launch_date")
        tier = args.tier or config.get("tier") or 1
        if tier not in TEMPLATES:
            raise Unusable(f"tier must be 1, 2 or 3 (got {tier!r}); Tier 4 changelog entries need no timeline")
        custom = config.get("custom_tasks") or []
        if not isinstance(custom, list):
            raise Unusable("custom_tasks must be a list")
        today = parse_date(args.today, "--today").date() if args.today else None
        tl = generate_timeline(parse_date(raw), tier, custom, today)
    except Unusable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(tl, indent=2) if (args.format == "json" or args.json_output) else format_report(tl))
    return 0


if __name__ == "__main__":
    sys.exit(main())
