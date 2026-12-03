#!/usr/bin/env python3
"""Decision Tracker - lifecycle checks on a decision log (JSON).

Flags overdue action items, past-due reviews, stale decisions, missing
owners/dates, and decisions that share two or more tags (heuristic).

Usage:
    python3 decision_tracker.py decisions.json
    python3 decision_tracker.py --input decisions.json --format json --today 2026-06-01

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

CLOSED = ("completed", "superseded", "expired", "rejected")
KNOWN_STATUS = ("proposed", "approved", "active") + CLOSED
STALE_DAYS = 90  # internal heuristic, matches the SKILL.md stale rule


class InputError(Exception):
    pass


def parse_date(s):
    if not isinstance(s, str) or not s.strip():
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            pass
    return None


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
        raise InputError(f"cannot read {path} as JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("decisions"), list):
        raise InputError('expected a JSON object with a "decisions" list')
    if not data["decisions"]:
        raise InputError('"decisions" is empty: nothing to track')
    if not all(isinstance(d, dict) for d in data["decisions"]):
        raise InputError('every entry in "decisions" must be an object')
    return data


def analyze(data, today_override=None):
    decisions = data["decisions"]
    today = parse_date(today_override) if today_override else parse_date(data.get("analysis_date"))
    if today_override and not today:
        raise InputError(f"--today must be YYYY-MM-DD, got {today_override!r}")
    date_source = "--today" if today_override else ("analysis_date" if today else "system clock")
    today = today or datetime.now()

    findings = []

    def add(rule, decision, quote, threshold, fix):
        findings.append({"rule": rule, "decision": decision, "quote": quote,
                         "threshold": threshold, "fix": fix})

    status_counts, owner_counts = {}, {}
    total_actions = done_actions = 0
    for d in decisions:
        title = d.get("title") or "(untitled)"
        status = str(d.get("status", "")).lower()
        if not d.get("title"):
            add("missing-title", title, "title missing", "every decision needs a title",
                'add a "title" with one clear decision statement')
        if status not in KNOWN_STATUS:
            add("unknown-status", title, f'status = {d.get("status")!r}',
                "one of " + "/".join(KNOWN_STATUS),
                f'set "status" on "{title}" to one of: {", ".join(KNOWN_STATUS)}')
        status_counts[status or "missing"] = status_counts.get(status or "missing", 0) + 1
        owner = d.get("owner")
        if not owner:
            add("missing-owner", title, "owner missing", "one accountable owner per decision",
                f'name one accountable person or role in "owner" for "{title}"')
        else:
            owner_counts[owner] = owner_counts.get(owner, 0) + 1
        ddate = parse_date(d.get("date"))
        if not ddate:
            add("bad-date", title, f'date = {d.get("date")!r}', "YYYY-MM-DD",
                f'set "date" on "{title}" to the approval date as YYYY-MM-DD')

        is_open = status not in CLOSED
        for a in d.get("action_items") or []:
            if not isinstance(a, dict):
                continue
            total_actions += 1
            if a.get("completed"):
                done_actions += 1
                continue
            desc = a.get("description", "(no description)")
            due = parse_date(a.get("due_date"))
            if not due:
                add("action-no-due-date", title, f'"{desc}" due_date = {a.get("due_date")!r}',
                    "every open action has a YYYY-MM-DD due date",
                    f'set due_date for "{desc}" (owner: {a.get("owner", "unassigned")})')
            elif due < today:
                days = (today - due).days
                add("action-overdue", title,
                    f'"{desc}" owner={a.get("owner", "unassigned")} due {a.get("due_date")} ({days}d overdue)',
                    "due date before analysis date",
                    f'finish "{desc}" or move its due_date with a reason; escalate if >14d' if days > 14
                    else f'finish "{desc}" or move its due_date with a reason')

        if is_open:
            rd = parse_date(d.get("review_date"))
            if rd and rd < today:
                add("review-overdue", title,
                    f'review_date {d.get("review_date")} ({(today - rd).days}d ago)',
                    "review date before analysis date",
                    f'hold the review for "{title}" and set a new review_date, or mark it completed/expired')
            elif not rd:
                add("no-review-date", title, "review_date missing", "open decisions carry a review date",
                    f'add a review_date to "{title}"')
            last = parse_date(d.get("last_updated")) or ddate
            if last and (today - last).days > STALE_DAYS:
                add("stale", title, f'last update {(d.get("last_updated") or d.get("date"))} '
                    f'({(today - last).days}d ago)', f"> {STALE_DAYS} days (heuristic)",
                    f'update the status of "{title}" or mark it completed/expired')

    # tag-overlap conflicts (heuristic)
    live = [d for d in decisions if str(d.get("status", "")).lower() in ("approved", "active")]
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            ov = sorted(set(a.get("tags") or []) & set(b.get("tags") or []))
            if len(ov) >= 2:
                add("possible-conflict", a.get("title", "?"),
                    f'"{a.get("title")}" and "{b.get("title")}" share tags {ov}',
                    ">= 2 shared tags between live decisions (heuristic, may be false positive)",
                    f'read both; if they contradict, set "superseded" on the older one '
                    f'and fill "Supersedes" on the newer')

    # owner concentration
    if len(decisions) > 5 and owner_counts:
        top = max(owner_counts, key=owner_counts.get)
        if owner_counts[top] > len(decisions) / 2:
            add("owner-concentration", top, f"{top} owns {owner_counts[top]}/{len(decisions)} decisions",
                "> 50% of decisions with > 5 decisions (heuristic)",
                f"reassign some of {top}'s decisions to other owners")

    n_over = sum(1 for f in findings if f["rule"] == "action-overdue")
    recent = sorted(decisions, key=lambda x: str(x.get("date", "")), reverse=True)[:10]
    actions = []
    if n_over:
        actions.append(f"Close or re-date the {n_over} overdue action item(s), oldest first.")
    if any(f["rule"] in ("review-overdue", "stale") for f in findings):
        actions.append("Hold the overdue reviews and update or close stale decisions.")
    if any(f["rule"] in ("possible-conflict",) for f in findings):
        actions.append("Resolve the possible conflicts before logging new decisions.")
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
        "read": {"decisions": len(decisions), "action_items": total_actions,
                 "completed_action_items": done_actions,
                 "analysis_date": today.strftime("%Y-%m-%d"), "date_source": date_source},
        "status_distribution": status_counts,
        "owner_distribution": owner_counts,
        "findings": findings,
        "recent_decisions": [{"title": d.get("title"), "date": d.get("date"),
                              "status": d.get("status"), "owner": d.get("owner")} for d in recent],
        "next_actions": actions[:3],
    }


def render(r):
    rd = r["read"]
    out = [f"Read {rd['decisions']} decisions, {rd['action_items']} action items "
           f"({rd['completed_action_items']} done); as of {rd['analysis_date']} ({rd['date_source']})",
           "Status: " + ", ".join(f"{k}={v}" for k, v in sorted(r["status_distribution"].items()))]
    for f in r["findings"]:
        out += ["", f"[{f['rule']}] {f['decision']}", f"  Found: {f['quote']}",
                f"  Rule: {f['threshold']}", f"  Fix: {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Lifecycle checks on a decision log (JSON)")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="decisions JSON file")
    p.add_argument("--input", help="decisions JSON file (same as positional)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--today", help="analysis date YYYY-MM-DD (default: analysis_date in file, else today)")
    a = p.parse_args()
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given")
        r = analyze(load(path), a.today)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
