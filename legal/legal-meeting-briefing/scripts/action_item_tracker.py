#!/usr/bin/env python3
"""Legal meeting action item tracker.

Stores action items in a JSON file (default ./action_items.json) and reports what needs
follow-up. Exit codes: 0 clean, 1 findings (overdue / stale / bad deadline items),
2 unusable input (missing or corrupt storage file, bad date, unknown id).

Usage:
    action_item_tracker.py add --title "Draft NDA" --owner Jane --priority high --deadline 2026-04-20
    action_item_tracker.py list --filter-status open
    action_item_tracker.py complete --id 3
    action_item_tracker.py dashboard --storage items.json --format json
"""

import argparse
import json
import os
import sys
from datetime import date, datetime
from typing import Any, Dict, List

STORAGE_FILE = "action_items.json"
VALID_STATUSES = ["open", "in-progress", "complete"]
VALID_PRIORITIES = ["high", "medium", "low"]
REQUIRED = ["id", "title", "owner", "priority", "deadline", "status"]
# Follow-up cadence (days since last update) from this skill's own SKILL.md policy; a heuristic, not a legal rule.
CADENCE_DAYS = {"high": 1, "medium": 7, "low": 30}
# Escalate after this many missed cadence periods (policy in SKILL.md: high 2 days, medium 1 week, low 1 month).
ESCALATE_AFTER = {"high": 2, "medium": 7, "low": 30}


class Unusable(Exception):
    """Input the tool cannot work with (exit 2)."""


def parse_date(value: Any, label: str) -> date:
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        raise Unusable(f"{label} {value!r} is not a valid YYYY-MM-DD date")


def load_items(filepath: str, must_exist: bool) -> List[Dict[str, Any]]:
    if not os.path.exists(filepath):
        if must_exist:
            raise Unusable(f"storage file not found: {filepath} (create items with the 'add' command first)")
        return []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Unusable(f"cannot read {filepath}: {e}")
    if not raw.strip():
        raise Unusable(f"{filepath} is empty; expected a JSON list of action items")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise Unusable(f"{filepath} is not valid JSON ({e.msg} at line {e.lineno}); refusing to overwrite it")
    if not isinstance(data, list):
        raise Unusable(f"{filepath} must hold a JSON list of action items, found {type(data).__name__}")
    seen = set()
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise Unusable(f"{filepath}: entry {i} is not an object")
        missing = [k for k in REQUIRED if k not in item]
        if missing:
            raise Unusable(f"{filepath}: entry {i} is missing {', '.join(missing)}")
        if item["status"] not in VALID_STATUSES:
            raise Unusable(f"{filepath}: entry {i} has status {item['status']!r}; expected one of {VALID_STATUSES}")
        if item["priority"] not in VALID_PRIORITIES:
            raise Unusable(f"{filepath}: entry {i} has priority {item['priority']!r}; expected one of {VALID_PRIORITIES}")
        if not isinstance(item["id"], int) or item["id"] in seen:
            raise Unusable(f"{filepath}: entry {i} has a missing, non-integer or duplicate id")
        seen.add(item["id"])
    return data


def save_items(items: List[Dict[str, Any]], filepath: str) -> None:
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


def stamp(today: date) -> str:
    return today.strftime("%Y-%m-%d")


def effective_status(item: Dict[str, Any], today: date) -> str:
    if item["status"] == "complete":
        return "complete"
    try:
        if datetime.strptime(str(item["deadline"]), "%Y-%m-%d").date() < today:
            return "overdue"
    except ValueError:
        return "bad-deadline"
    return item["status"]


def find_item(items: List[Dict[str, Any]], item_id: int) -> Dict[str, Any]:
    for it in items:
        if it["id"] == item_id:
            return it
    raise Unusable(f"item id {item_id} not found (ids present: {[i['id'] for i in items] or 'none'})")


def analyse(items: List[Dict[str, Any]], today: date) -> List[Dict[str, Any]]:
    """Findings for open items: overdue, unparseable deadline, stale follow-up."""
    findings: List[Dict[str, Any]] = []
    for it in items:
        if it["status"] == "complete":
            continue
        ref = f"#{it['id']} \"{it['title']}\" (owner {it['owner']}, {it['priority']})"
        eff = effective_status(it, today)
        if eff == "bad-deadline":
            findings.append({"id": it["id"], "rule": "deadline-unparseable", "threshold": "YYYY-MM-DD",
                             "quote": f"deadline={it['deadline']!r}", "item": ref,
                             "fix": f"python3 scripts/action_item_tracker.py update --id {it['id']} --deadline YYYY-MM-DD"})
            continue
        if eff == "overdue":
            days = (today - datetime.strptime(it["deadline"], "%Y-%m-%d").date()).days
            findings.append({"id": it["id"], "rule": "overdue", "threshold": "deadline before today",
                             "quote": f"deadline {it['deadline']} is {days} day(s) past", "item": ref,
                             "fix": (f"Escalate to the meeting owner, then run: complete --id {it['id']} "
                                     f"or update --id {it['id']} --deadline <new date> --notes \"<why>\"")})
        upd = str(it.get("updated", ""))[:10]
        try:
            idle = (today - datetime.strptime(upd, "%Y-%m-%d").date()).days
        except ValueError:
            idle = None
        if idle is not None and idle > ESCALATE_AFTER[it["priority"]]:
            findings.append({"id": it["id"], "rule": "stale-follow-up",
                             "threshold": f"{it['priority']} items need an update within {ESCALATE_AFTER[it['priority']]} day(s) (SKILL.md cadence, heuristic)",
                             "quote": f"last updated {upd}, {idle} day(s) ago", "item": ref,
                             "fix": f"Chase {it['owner']}, then record it: update --id {it['id']} --notes \"<status as of {stamp(today)}>\""})
    order = {"overdue": 0, "deadline-unparseable": 1, "stale-follow-up": 2}
    prio = {"high": 0, "medium": 1, "low": 2}
    by_id = {i["id"]: i for i in items}
    findings.sort(key=lambda f: (prio[by_id[f["id"]]["priority"]], order[f["rule"]], f["id"]))
    return findings


def next_actions(findings: List[Dict[str, Any]]) -> List[str]:
    return [f"{f['item']}: {f['fix']}" for f in findings[:3]]


def cmd_add(args, items, today):
    parse_date(args.deadline, "--deadline")
    new_id = max([i["id"] for i in items], default=0) + 1
    item = {"id": new_id, "title": args.title, "owner": args.owner, "priority": args.priority,
            "deadline": args.deadline, "status": "open", "meeting": args.meeting or "",
            "notes": args.notes or "", "created": stamp(today), "updated": stamp(today), "completed_date": None}
    items.append(item)
    save_items(items, args.storage)
    return {"action": "add", "verdict": f"PASS: item #{new_id} added", "item": item,
            "total_items": len(items), "findings": []}, 0


def cmd_list(args, items, today):
    if not items:
        raise Unusable(f"{args.storage} holds no action items; nothing to report")
    shown = []
    for it in items:
        eff = effective_status(it, today)
        fs = args.filter_status
        if fs == "overdue" and eff != "overdue":
            continue
        if fs == "open" and eff not in ("open", "overdue"):
            continue
        if fs in ("in-progress", "complete") and it["status"] != fs:
            continue
        if args.filter_priority != "all" and it["priority"] != args.filter_priority:
            continue
        if args.filter_owner and str(it["owner"]).lower() != args.filter_owner.lower():
            continue
        c = dict(it)
        c["effective_status"] = eff
        shown.append(c)
    findings = [f for f in analyse(items, today) if f["id"] in {s["id"] for s in shown}]
    verdict = f"FIX {len(findings)} issue(s)" if findings else "PASS"
    return {"action": "list", "read": {"items_in_file": len(items), "shown": len(shown)},
            "filters": {"status": args.filter_status, "priority": args.filter_priority, "owner": args.filter_owner},
            "items": shown, "verdict": verdict, "findings": findings, "next_actions": next_actions(findings)}, (1 if findings else 0)


def cmd_update(args, items, today):
    item = find_item(items, args.id)
    if not any([args.status, args.priority, args.deadline, args.notes]):
        raise Unusable("update needs at least one of --status, --priority, --deadline, --notes")
    if args.deadline:
        parse_date(args.deadline, "--deadline")
        item["deadline"] = args.deadline
    if args.status:
        item["status"] = args.status
        item["completed_date"] = stamp(today) if args.status == "complete" else None
    if args.priority:
        item["priority"] = args.priority
    if args.notes:
        item["notes"] = args.notes
    item["updated"] = stamp(today)
    save_items(items, args.storage)
    return {"action": "update", "verdict": f"PASS: item #{item['id']} updated", "item": item, "findings": []}, 0


def cmd_complete(args, items, today):
    item = find_item(items, args.id)
    item["status"] = "complete"
    item["completed_date"] = stamp(today)
    item["updated"] = stamp(today)
    save_items(items, args.storage)
    return {"action": "complete", "verdict": f"PASS: item #{item['id']} complete", "item": item, "findings": []}, 0


def cmd_dashboard(args, items, today):
    if not items:
        raise Unusable(f"{args.storage} holds no action items; nothing to report")
    counts = {"open": 0, "in_progress": 0, "complete": 0, "overdue": 0, "bad_deadline": 0}
    by_owner: Dict[str, Dict[str, int]] = {}
    by_meeting: Dict[str, int] = {}
    for it in items:
        eff = effective_status(it, today)
        key = {"in-progress": "in_progress", "bad-deadline": "bad_deadline"}.get(eff, eff)
        counts[key] += 1
        o = by_owner.setdefault(it["owner"], {"open": 0, "in_progress": 0, "complete": 0, "overdue": 0, "bad_deadline": 0})
        o[key] += 1
        if it.get("meeting"):
            by_meeting[it["meeting"]] = by_meeting.get(it["meeting"], 0) + 1
    findings = analyse(items, today)
    summary = {"total": len(items), **counts}
    verdict = f"FIX {len(findings)} issue(s)" if findings else "PASS"
    return {"action": "dashboard", "as_of": stamp(today), "read": {"items": len(items)}, "summary": summary,
            "by_owner": by_owner, "by_meeting": by_meeting, "verdict": verdict,
            "findings": findings, "next_actions": next_actions(findings)}, (1 if findings else 0)


def render_text(res: Dict[str, Any]) -> str:
    a = res["action"]
    lines: List[str] = []
    if a in ("add", "update", "complete"):
        it = res["item"]
        lines += [res["verdict"], f"  Title: {it['title']}", f"  Owner: {it['owner']}   Priority: {it['priority']}   "
                  f"Deadline: {it['deadline']}   Status: {it['status']}"]
        return "\n".join(lines)
    if a == "list":
        lines.append(f"Read {res['read']['items_in_file']} item(s); showing {res['read']['shown']} "
                     f"(status={res['filters']['status']}, priority={res['filters']['priority']}, owner={res['filters']['owner'] or 'all'})")
        if res["items"]:
            lines.append(f"{'ID':<4} {'Priority':<9} {'Status':<12} {'Owner':<14} {'Deadline':<11} Title")
            for it in res["items"]:
                lines.append(f"{it['id']:<4} {it['priority']:<9} {it['effective_status']:<12} {str(it['owner']):<14} {it['deadline']:<11} {it['title']}")
        else:
            lines.append("No items match the filters.")
    else:
        s = res["summary"]
        lines.append(f"Action item dashboard as of {res['as_of']}: {s['total']} item(s): {s['open']} open, "
                     f"{s['in_progress']} in progress, {s['complete']} complete, {s['overdue']} overdue"
                     + (f", {s['bad_deadline']} with unreadable deadline" if s["bad_deadline"] else ""))
        lines.append(f"{'Owner':<16} {'Open':>5} {'InProg':>7} {'Done':>5} {'Overdue':>8}")
        for o, c in res["by_owner"].items():
            lines.append(f"{o:<16} {c['open']:>5} {c['in_progress']:>7} {c['complete']:>5} {c['overdue']:>8}")
    if res["findings"]:
        lines.append("")
        lines.append("Findings:")
        for f in res["findings"]:
            lines.append(f"  [{f['rule']}] {f['item']}")
            lines.append(f"    input: {f['quote']}  rule: {f['threshold']}")
            lines.append(f"    fix: {f['fix']}")
        lines.append("")
        lines.append("Next actions:")
        for i, n in enumerate(res["next_actions"], 1):
            lines.append(f"  {i}. {n}")
    lines.append("")
    lines.append(res["verdict"])
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    def common(p, top):
        d = {} if top else {"default": argparse.SUPPRESS}
        p.add_argument("--storage", **({"default": STORAGE_FILE} if top else d),
                       help=f"storage file (default: {STORAGE_FILE})")
        p.add_argument("--format", choices=["text", "json"], **({"default": "text"} if top else d),
                       help="output format (default text)")
        p.add_argument("--json", action="store_true", **({} if top else {"default": argparse.SUPPRESS}),
                       help="alias for --format json")
        p.add_argument("--today", **({"default": None} if top else d),
                       help="treat this YYYY-MM-DD as today (default: system date)")

    parser = argparse.ArgumentParser(description="Manage and audit action items from legal meetings. "
                                     "Exit 0 clean, 1 findings, 2 unusable input.")
    common(parser, True)
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("add", help="add an action item"); common(p, False)
    p.add_argument("--title", required=True); p.add_argument("--owner", required=True)
    p.add_argument("--priority", required=True, choices=VALID_PRIORITIES)
    p.add_argument("--deadline", required=True, help="YYYY-MM-DD")
    p.add_argument("--meeting", default=""); p.add_argument("--notes", default="")
    p = sub.add_parser("list", help="list items with findings"); common(p, False)
    p.add_argument("--filter-status", choices=["open", "in-progress", "complete", "overdue", "all"], default="all")
    p.add_argument("--filter-priority", choices=VALID_PRIORITIES + ["all"], default="all")
    p.add_argument("--filter-owner", default=None)
    p = sub.add_parser("update", help="update an item"); common(p, False)
    p.add_argument("--id", required=True, type=int); p.add_argument("--status", choices=VALID_STATUSES)
    p.add_argument("--priority", choices=VALID_PRIORITIES); p.add_argument("--deadline"); p.add_argument("--notes")
    p = sub.add_parser("complete", help="mark an item complete"); common(p, False)
    p.add_argument("--id", required=True, type=int)
    p = sub.add_parser("dashboard", help="summary plus overdue/stale findings"); common(p, False)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 2
    try:
        today = parse_date(args.today, "--today") if args.today else date.today()
        handler = {"add": cmd_add, "list": cmd_list, "update": cmd_update,
                   "complete": cmd_complete, "dashboard": cmd_dashboard}[args.command]
        items = load_items(args.storage, must_exist=args.command != "add")
        res, code = handler(args, items, today)
    except Unusable as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"Error: cannot write {args.storage}: {e}", file=sys.stderr)
        return 2
    if args.format == "json" or args.json:
        print(json.dumps(res, indent=2))
    else:
        print(render_text(res))
    return code


if __name__ == "__main__":
    sys.exit(main())
