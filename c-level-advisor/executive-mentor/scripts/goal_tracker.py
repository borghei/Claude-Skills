#!/usr/bin/env python3
"""Goal Tracker - track executive development goals with progress and accountability.

Goals live in a JSON store (default ./goals.json in the current directory, never inside the
skill folder). `report` flags overdue goals, blocked goals and goals behind a straight-line
pace between their created date and deadline (heuristic: 20 points of slack).

Exit codes: 0 ok / nothing to act on, 1 `report` found overdue, blocked or behind-pace goals,
2 unusable input (bad date, bad value, unknown id, missing or corrupt store).

Usage:
    python3 goal_tracker.py add --goal "Delegate all operational decisions" --deadline 2027-06-01 --category delegation
    python3 goal_tracker.py list
    python3 goal_tracker.py update --id 1 --status in-progress --progress 50
    python3 goal_tracker.py report --store assets/flawed_goals.json --format json
"""

import argparse
import json
import os
import sys
from datetime import datetime

DEFAULT_STORE = "goals.json"
CATEGORIES = ["strategic", "communication", "delegation", "decision", "people", "eq",
              "execution", "self_awareness", "other"]
STATUSES = ["not-started", "in-progress", "completed", "blocked", "cancelled"]
SLACK = 20  # progress points behind the straight line before a goal counts as at risk (heuristic)


class InputError(Exception):
    pass


def parse_date(text, what):
    try:
        return datetime.strptime(text, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise InputError(f"{what} must be YYYY-MM-DD, got {text!r}")


def load_goals(path, must_exist=True):
    if not os.path.exists(path):
        if must_exist:
            raise InputError(f"store not found: {path} (create goals with `add`)")
        return {"goals": [], "next_id": 1}
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("goals"), list):
        raise InputError(f"{path} must be an object with a 'goals' list")
    for g in data["goals"]:
        if not isinstance(g, dict) or not {"id", "goal", "status", "progress", "deadline", "created"} <= set(g):
            raise InputError(f"{path}: every goal needs id, goal, status, progress, deadline, created")
        parse_date(g["deadline"], f"goal #{g['id']} deadline")
        parse_date(g["created"], f"goal #{g['id']} created")
        if g["status"] not in STATUSES:
            raise InputError(f"goal #{g['id']} has unknown status {g['status']!r}")
    data.setdefault("next_id", max([g["id"] for g in data["goals"]] + [0]) + 1)
    return data


def save_goals(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def analyse(data, today):
    goals = data["goals"]
    if not goals:
        raise InputError("the store has no goals; add one with `add` first")
    by_status, findings = {}, []
    for g in goals:
        by_status[g["status"]] = by_status.get(g["status"], 0) + 1
        if g["status"] in ("completed", "cancelled"):
            continue
        dl, cr = parse_date(g["deadline"], "deadline"), parse_date(g["created"], "created")
        ref = f"#{g['id']} \"{g['goal']}\""
        if dl < today:
            findings.append({"id": g["id"], "rule": "overdue", "quote": f"{ref} was due {g['deadline']}, status {g['status']}, {g['progress']}%",
                             "fix": f"python3 scripts/goal_tracker.py update --id {g['id']} --status cancelled   (or finish it and set --status completed)"})
            continue
        if g["status"] == "blocked":
            findings.append({"id": g["id"], "rule": "blocked", "quote": f"{ref} is blocked at {g['progress']}%",
                             "fix": f"Name the blocker and its owner: python3 scripts/goal_tracker.py update --id {g['id']} --note \"blocked by <who/what>, decision by <date>\""})
            continue
        span = max((dl - cr).days, 1)
        expected = max(0, min(100, round((today - cr).days * 100 / span)))
        if g["progress"] < expected - SLACK:
            findings.append({"id": g["id"], "rule": f"behind pace by more than {SLACK} points (heuristic)",
                             "quote": f"{ref} is at {g['progress']}% but the straight line to {g['deadline']} expects {expected}%",
                             "fix": f"Cut scope or re-date: python3 scripts/goal_tracker.py update --id {g['id']} --note \"re-planned, next step by <date>\""})
    n = len(goals)
    verdict = "PASS" if not findings else f"FIX {len(findings)} goal(s) need attention"
    return {
        "verdict": verdict, "report_date": today.strftime("%Y-%m-%d"),
        "read": {"goals": n, "missing": 0},
        "average_progress": round(sum(g["progress"] for g in goals) / n, 1),
        "completion_rate_percent": round(by_status.get("completed", 0) * 100 / n, 1),
        "by_status": by_status, "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def print_goals(goals):
    if not goals:
        print("No goals match.")
        return
    print(f"{'ID':>4}  {'Status':<12} {'Prog':>4}  {'Deadline':<11} {'Category':<15} Goal")
    for g in goals:
        print(f"{g['id']:>4}  {g['status']:<12} {g['progress']:>3}%  {g['deadline']:<11} {g.get('category', ''):<15} {g['goal'][:50]}")
    print(f"\nlisted {len(goals)} goal(s)")


def print_report(r):
    print(f"GOAL TRACKER REPORT {r['report_date']}: read {r['read']['goals']} goal(s)")
    print(f"Average progress {r['average_progress']}%, completed {r['completion_rate_percent']}%")
    print("By status: " + ", ".join(f"{k} {v}" for k, v in r["by_status"].items()))
    for f in r["findings"]:
        print(f"\n  - [{f['rule']}] {f['quote']}\n    Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNEXT ACTIONS")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def main():
    parser = argparse.ArgumentParser(description="Track executive development goals. "
                                     "Exit 0 ok, 1 report found goals to act on, 2 unusable input.")
    sub = parser.add_subparsers(dest="command")

    def common(p):
        p.add_argument("--store", default=DEFAULT_STORE, help="Goals file (default ./goals.json)")
        p.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
        p.add_argument("--json", action="store_true", help="Alias for --format json")

    a = sub.add_parser("add", help="Add a goal")
    a.add_argument("--goal", required=True, help="Goal description")
    a.add_argument("--deadline", required=True, help="Deadline YYYY-MM-DD")
    a.add_argument("--category", default="other", choices=CATEGORIES)
    a.add_argument("--owner", default="", help="Goal owner")
    common(a)
    l = sub.add_parser("list", help="List goals")
    l.add_argument("--status", choices=STATUSES)
    l.add_argument("--category", choices=CATEGORIES)
    common(l)
    u = sub.add_parser("update", help="Update a goal")
    u.add_argument("--id", type=int, required=True)
    u.add_argument("--status", choices=STATUSES)
    u.add_argument("--progress", type=int, help="0-100")
    u.add_argument("--note")
    common(u)
    r = sub.add_parser("report", help="Report overdue, blocked and behind-pace goals")
    r.add_argument("--today", help="Treat this YYYY-MM-DD as today (for reproducible reports)")
    common(r)
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(2)
    as_json = args.json or args.format == "json"
    stamp = datetime.now().strftime("%Y-%m-%d")
    try:
        if args.command == "add":
            parse_date(args.deadline, "--deadline")
            if not args.goal.strip():
                raise InputError("--goal is empty")
            data = load_goals(args.store, must_exist=False)
            goal = {"id": data["next_id"], "goal": args.goal, "category": args.category, "owner": args.owner,
                    "status": "not-started", "progress": 0, "deadline": args.deadline,
                    "created": stamp, "updated": stamp, "notes": []}
            data["goals"].append(goal)
            data["next_id"] += 1
            save_goals(data, args.store)
            print(json.dumps(goal, indent=2) if as_json else f"Goal #{goal['id']} added: {goal['goal']} (due {goal['deadline']})")
        elif args.command == "list":
            goals = load_goals(args.store)["goals"]
            if args.status:
                goals = [g for g in goals if g["status"] == args.status]
            if args.category:
                goals = [g for g in goals if g.get("category") == args.category]
            print(json.dumps(goals, indent=2) if as_json else "", end="" if as_json else "")
            if as_json:
                print()
            else:
                print_goals(goals)
        elif args.command == "update":
            if args.progress is not None and not 0 <= args.progress <= 100:
                raise InputError(f"--progress must be 0-100, got {args.progress}")
            if args.status is None and args.progress is None and not args.note:
                raise InputError("nothing to update: give --status, --progress or --note")
            data = load_goals(args.store)
            goal = next((g for g in data["goals"] if g["id"] == args.id), None)
            if goal is None:
                raise InputError(f"goal #{args.id} not found in {args.store}")
            if args.status:
                goal["status"] = args.status
            if args.progress is not None:
                goal["progress"] = args.progress
            if args.note:
                goal.setdefault("notes", []).append({"date": stamp, "text": args.note})
            goal["updated"] = stamp
            save_goals(data, args.store)
            print(json.dumps(goal, indent=2) if as_json else f"Goal #{goal['id']} updated: {goal['status']} ({goal['progress']}%)")
        else:
            today = parse_date(args.today, "--today") if args.today else datetime.strptime(stamp, "%Y-%m-%d")
            rep = analyse(load_goals(args.store), today)
            print(json.dumps(rep, indent=2) if as_json else "", end="" if as_json else "")
            if as_json:
                print()
            else:
                print_report(rep)
            sys.exit(1 if rep["findings"] else 0)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
