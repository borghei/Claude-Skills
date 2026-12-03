#!/usr/bin/env python3
"""Action Item Tracker - find overdue, unowned and undated action items in meeting notes.

Usage:
    python3 action_item_tracker.py assets/sample_meetings.json
    python3 action_item_tracker.py --meetings meetings.json --as-of 2026-03-14 --format json
    python3 action_item_tracker.py --example

Exit codes: 0 no findings, 1 findings (overdue, no owner, no/invalid date), 2 unusable input.
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime

DONE = ("done", "complete", "completed", "closed")


def fail(msg):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_data(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (see --example)")
    return data


def parse_date(s):
    if not isinstance(s, str):
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


def analyze(data, as_of=None):
    meetings = data.get("meetings")
    if not isinstance(meetings, list) or not meetings:
        fail("'meetings' must be a non-empty list (see --example)")
    if not all(isinstance(m, dict) for m in meetings):
        fail("every entry in 'meetings' must be an object")
    if not any(isinstance(m.get("action_items"), list) for m in meetings):
        fail("no meeting has an 'action_items' list; nothing to track")
    if as_of:
        today = parse_date(as_of)
        if not today:
            fail(f"--as-of must be YYYY-MM-DD, got {as_of!r}")
        basis = "--as-of"
    else:
        dates = [d for d in (parse_date(m.get("date")) for m in meetings) if d]
        if not dates:
            fail("no meeting has a valid YYYY-MM-DD 'date'; pass --as-of")
        today = max(dates)
        basis = "latest meeting date"

    items, skipped = [], 0
    for m in meetings:
        raw = m.get("action_items") or []
        if not isinstance(raw, list):
            skipped += 1
            continue
        for a in raw:
            if not isinstance(a, dict) or not str(a.get("action", "")).strip():
                skipped += 1
                continue
            items.append({**a, "_topic": m.get("topic", "(no topic)"), "_date": m.get("date", "(no date)")})
    if not items:
        fail("no readable action items (each needs an 'action' text)")

    stats = defaultdict(lambda: {"total": 0, "completed": 0, "overdue": 0})
    done, overdue, upcoming, findings = [], [], [], []
    for a in items:
        owner = str(a.get("owner") or "").strip()
        status = str(a.get("status", "open")).strip().lower()
        raw_due = a.get("due_date")
        due = parse_date(raw_due) if raw_due else None
        stats[owner or "(unassigned)"]["total"] += 1
        text = a["action"].strip()
        is_done = status in DONE
        if is_done:
            done.append(a)
            stats[owner or "(unassigned)"]["completed"] += 1
            continue
        if not owner:
            findings.append({"rule": "no-owner", "quote": text, "meeting": a["_topic"],
                             "detail": "open action has no owner",
                             "fix": f'Assign one person: "{text} [owner?]" - ask in the meeting channel who takes it.'})
        if raw_due and not due:
            findings.append({"rule": "invalid-date", "quote": f"{text} (due: {raw_due})", "meeting": a["_topic"],
                             "detail": f"due_date {raw_due!r} is not YYYY-MM-DD",
                             "fix": "Rewrite the date as YYYY-MM-DD."})
        elif not due:
            findings.append({"rule": "no-date", "quote": text, "meeting": a["_topic"],
                             "detail": "open action has no due date",
                             "fix": f'Set a calendar date: "{text} - due [date?]".'})
        elif due < today:
            days = (today - due).days
            stats[owner or "(unassigned)"]["overdue"] += 1
            a["_days"] = days
            overdue.append(a)
            findings.append({"rule": "overdue", "quote": f"{text} (owner: {owner or 'none'}, due {raw_due})",
                             "meeting": a["_topic"],
                             "detail": f"{days} day(s) past due as of {today:%Y-%m-%d}",
                             "fix": f"Ask {owner or 'the owner'} for done / new date: "
                                    f'"{text} - new due [date?]" or mark it dropped.'})
        else:
            upcoming.append(a)

    people = [{"person": p, **s, "completion_rate_pct": round(s["completed"] / s["total"] * 100)}
              for p, s in sorted(stats.items())]
    people.sort(key=lambda x: (x["completion_rate_pct"], x["person"]))
    findings.sort(key=lambda f: (f["rule"] != "overdue", f["rule"]))

    open_items = [a for a in items if str(a.get("status", "open")).strip().lower() not in DONE]
    rows = ["| Action | Owner | Due | Meeting |", "|---|---|---|---|"]
    for a in open_items:
        rows.append(f"| {a['action'].strip()} | {a.get('owner') or '[owner?]'} | {a.get('due_date') or '[date?]'} | {a['_topic']} |")

    top = []
    if overdue:
        top.append(f"Chase {len(overdue)} overdue item(s), oldest first: "
                   f"{overdue[0]['action'].strip()!r} ({max(a['_days'] for a in overdue)}d).")
    unowned = sum(1 for f in findings if f["rule"] == "no-owner")
    if unowned:
        top.append(f"Assign owners to {unowned} item(s).")
    undated = sum(1 for f in findings if f["rule"] in ("no-date", "invalid-date"))
    if undated:
        top.append(f"Give {undated} item(s) a valid due date.")

    return {
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
        "as_of": today.strftime("%Y-%m-%d"),
        "as_of_basis": basis,
        "read": {"meetings": len(meetings), "action_items": len(items), "skipped_unreadable": skipped},
        "done": len(done), "overdue": len(overdue), "upcoming": len(upcoming),
        "done_pct": round(len(done) / len(items) * 100, 1),
        "findings": findings,
        "person_accountability": people,
        "next_actions": top[:3],
        "artifact": {"open_items_table_markdown": "\n".join(rows) if open_items else ""},
    }


def print_report(r):
    rd = r["read"]
    print(f"Action Item Tracker - as of {r['as_of']} ({r['as_of_basis']})")
    print(f"Read: {rd['meetings']} meeting(s), {rd['action_items']} action item(s), {rd['skipped_unreadable']} unreadable skipped")
    print(f"Done {r['done']} ({r['done_pct']:.0f}%) | overdue {r['overdue']} | upcoming {r['upcoming']}")
    print()
    for f in r["findings"]:
        print(f"[{f['rule']}] \"{f['quote']}\" ({f['meeting']})")
        print(f"    {f['detail']}")
        print(f"    Fix: {f['fix']}")
    print(f"\n{'Person':<20} {'Total':>5} {'Done':>5} {'Overdue':>8}")
    for p in r["person_accountability"]:
        print(f"{p['person']:<20} {p['total']:>5} {p['completed']:>5} {p['overdue']:>8}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, n in enumerate(r["next_actions"], 1):
            print(f"  {i}. {n}")
    if r["artifact"]["open_items_table_markdown"]:
        print("\nOpen items (paste-ready):\n" + r["artifact"]["open_items_table_markdown"])
    print(f"\n{r['verdict']}")


EXAMPLE = {"meetings": [{"date": "2026-03-14", "topic": "Sprint Planning", "action_items": [
    {"action": "Draft API spec", "owner": "Alice", "due_date": "2026-03-18", "status": "complete"},
    {"action": "Set up staging", "owner": "Bob", "due_date": "2026-03-16", "status": "open"}]}]}


def main():
    p = argparse.ArgumentParser(description="Find overdue, unowned and undated action items in meeting notes (JSON).")
    p.add_argument("input", nargs="?", help="meetings JSON file (same as --meetings)")
    p.add_argument("--meetings", help="meetings JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--as-of", help="date for overdue checks, YYYY-MM-DD (default: latest meeting date)")
    p.add_argument("--example", action="store_true", help="print the input format and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.meetings or a.input
    if not path:
        p.error("give a meetings JSON file (positional or --meetings)")
    r = analyze(load_data(path), a.as_of)
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
