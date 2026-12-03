#!/usr/bin/env python3
"""Track action-item ageing and follow-through across a series of meetings.

Deterministic: the reference date comes from --as-of or from the newest date in
the data, never from the system clock.

Usage:
    python3 commitment_tracker.py sample_commitments.json
    python3 commitment_tracker.py --input sample_commitments.json --format json
    python3 commitment_tracker.py --input sample_commitments.json --as-of 2026-07-21

Exit codes: 0 no findings; 1 findings (overdue, stale, unowned, undated or
carried-over actions, or weak completion); 2 unusable input.
Thresholds are internal heuristics, not published benchmarks.
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


def _die(msg: str) -> None:
    """Bad input: message on stderr, exit 2 (1 is reserved for findings)."""
    print(msg, file=sys.stderr)
    sys.exit(2)

OPEN_STATES = {"open", "in_progress", "blocked"}
CLOSED_STATES = {"done"}
DROPPED_STATES = {"dropped", "cancelled", "canceled"}  # explicitly abandoned: out of every rate
KNOWN_STATES = OPEN_STATES | CLOSED_STATES | DROPPED_STATES
CARRY_LIMIT = 3  # three-strike rule: heuristic
AGE_BANDS = [(7, "0-7 days"), (14, "8-14 days"), (30, "15-30 days"), (10**6, "31+ days")]
# Follow-through below this fraction marks an owner as over-committed.
FOLLOW_THROUGH_FLOOR = 0.6


def parse_date(value: Optional[str], field: str) -> Optional[date]:
    """Parse an ISO YYYY-MM-DD string, raising an actionable error on bad input."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        _die(f"error: '{value}' in field '{field}' is not an ISO date (YYYY-MM-DD)")


def load_actions(path: Path) -> List[Dict[str, Any]]:
    """Read and validate the action-item register."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _die(f"error: file not found: {path}")
    except json.JSONDecodeError as exc:
        _die(f"error: {path} is not valid JSON ({exc.msg}, line {exc.lineno})")
    except (UnicodeDecodeError, OSError) as exc:
        _die(f"error: cannot read {path}: {exc}")
    actions = doc.get("actions") if isinstance(doc, dict) else doc
    if not isinstance(actions, list) or not actions:
        _die("error: expected a non-empty 'actions' list")
    for n, a in enumerate(actions, 1):
        if not isinstance(a, dict):
            _die(f"error: action #{n} is not an object")
        if "id" not in a or "created" not in a:
            _die(f"error: action #{n} needs at least 'id' and 'created' (YYYY-MM-DD)")
        status = str(a.get("status", "open")).lower()
        if status not in KNOWN_STATES:
            _die(f"error: action {a['id']} has unknown status '{a.get('status')}' "
                 f"(use one of: {', '.join(sorted(KNOWN_STATES))})")
        try:
            int(a.get("carried_over", 0))
        except (TypeError, ValueError):
            _die(f"error: action {a['id']} has non-numeric 'carried_over'")
    return actions


def reference_date(actions: List[Dict[str, Any]], as_of: Optional[str]) -> date:
    """Resolve the reference date: --as-of when given, otherwise the newest date present."""
    if as_of:
        parsed = parse_date(as_of, "--as-of")
        if parsed:
            return parsed
    seen = []
    for a in actions:
        for field in ("created", "due", "closed"):
            parsed = parse_date(a.get(field), field)
            if parsed:
                seen.append(parsed)
    if not seen:
        _die("error: no parsable dates in the register; pass --as-of explicitly")
    return max(seen)


def band(days: int) -> str:
    """Return the ageing band label for a number of days open."""
    for limit, label in AGE_BANDS:
        if days <= limit:
            return label
    return AGE_BANDS[-1][1]


def enrich(actions: List[Dict[str, Any]], today: date) -> List[Dict[str, Any]]:
    """Annotate each action with age, overdue days and its accountability gaps."""
    rows = []
    for a in actions:
        created = parse_date(a["created"], "created")
        due = parse_date(a.get("due"), "due")
        closed = parse_date(a.get("closed"), "closed")
        status = str(a.get("status", "open")).lower()
        end = closed or today
        age = (end - created).days if created else 0
        overdue = (today - due).days if due and not closed and due < today else 0
        slipped = bool(due and closed and closed > due)
        gaps = []
        if not a.get("owner"):
            gaps.append("no owner")
        if not due:
            gaps.append("no due date")
        rows.append({
            "id": a["id"],
            "text": a.get("text", ""),
            "owner": a.get("owner"),
            "meeting": a.get("meeting", "unknown"),
            "created": a["created"],
            "due": a.get("due"),
            "closed": a.get("closed"),
            "status": status,
            "age_days": age,
            "age_band": band(age),
            "overdue_days": overdue,
            "slipped": slipped,
            "carried_over": int(a.get("carried_over", 0)),
            "gaps": gaps,
        })
    return rows


def per_owner(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Summarise follow-through, overdue load and slippage for each named owner."""
    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        buckets[r["owner"] or "(unowned)"].append(r)
    out = []
    for owner, items in buckets.items():
        done = [i for i in items if i["status"] == "done"]
        on_time = [i for i in done if not i["slipped"]]
        rate = len(done) / len(items)
        out.append({
            "owner": owner,
            "total": len(items),
            "done": len(done),
            "open": len([i for i in items if i["status"] in OPEN_STATES]),
            "overdue": len([i for i in items if i["overdue_days"] > 0]),
            "follow_through_pct": round(rate * 100, 1),
            "on_time_pct": round(len(on_time) / len(done) * 100, 1) if done else 0.0,
            "over_committed": rate < FOLLOW_THROUGH_FLOOR and len(items) >= 3,
        })
    return sorted(out, key=lambda o: (-o["overdue"], o["follow_through_pct"]))


def per_meeting(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Summarise how well each meeting's commitments actually get closed."""
    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        buckets[r["meeting"]].append(r)
    out = []
    for meeting, items in buckets.items():
        done = [i for i in items if i["status"] == "done"]
        out.append({
            "meeting": meeting,
            "actions": len(items),
            "completion_pct": round(len(done) / len(items) * 100, 1),
            "unowned": len([i for i in items if not i["owner"]]),
            "undated": len([i for i in items if not i["due"]]),
            "avg_carry_over": round(sum(i["carried_over"] for i in items) / len(items), 2),
        })
    return sorted(out, key=lambda m: m["completion_pct"])


def _q(r: Dict[str, Any]) -> str:
    return f"[{r['id']}] \"{r['text'][:70]}\" (owner {r['owner'] or 'none'}, due {r['due'] or 'none'})"


def build_findings(rows: List[Dict[str, Any]], open_items: List[Dict[str, Any]],
                   completion: float) -> List[Dict[str, Any]]:
    """One finding per problem action, each quoting the register row and giving a fix."""
    out: List[Dict[str, Any]] = []
    for r in open_items:
        if r["overdue_days"] > 0:
            out.append({"id": r["id"], "quote": _q(r), "rule": f"{r['overdue_days']} days past due",
                        "fix": f"Set a new due date for {r['id']} (owner says it aloud) or close it: "
                               f"\"due\": \"<YYYY-MM-DD>\" / \"status\": \"dropped\"."})
        if r["age_days"] > 30:
            out.append({"id": r["id"], "quote": _q(r), "rule": f"open {r['age_days']} days (limit 30, heuristic)",
                        "fix": "Close, reassign or set \"status\": \"dropped\"."})
        if r["carried_over"] >= CARRY_LIMIT:
            out.append({"id": r["id"], "quote": _q(r), "rule": f"carried over {r['carried_over']}x (three-strike rule: {CARRY_LIMIT}+ carries, heuristic)",
                        "fix": "Re-commit with an owner-stated date or drop it."})
    for r in rows:
        if r["gaps"]:
            out.append({"id": r["id"], "quote": _q(r), "rule": ", ".join(r["gaps"]),
                        "fix": "Add " + " and ".join('"owner": "<Name>"' if g == "no owner" else
                                                       '"due": "<YYYY-MM-DD>"' for g in r["gaps"]) + "."})
    if completion < 50:
        out.append({"id": None, "quote": f"{completion}% of actions done", "rule": "completion below 50% (heuristic)",
                    "fix": "Cap new actions per meeting at what the team closed last time."})
    return out


def build_report(rows: List[Dict[str, Any]], today: date) -> Dict[str, Any]:
    """Assemble register-wide totals, ageing distribution and the headline verdict."""
    dropped = [r for r in rows if r["status"] in DROPPED_STATES]
    rows = [r for r in rows if r["status"] not in DROPPED_STATES]
    if not rows:
        _die("error: every action is dropped/cancelled - nothing to track")
    done = [r for r in rows if r["status"] == "done"]
    open_items = [r for r in rows if r["status"] in OPEN_STATES]
    overdue = [r for r in open_items if r["overdue_days"] > 0]
    ageing: Dict[str, int] = defaultdict(int)
    for r in open_items:
        ageing[r["age_band"]] += 1
    completion = round(len(done) / len(rows) * 100, 1)
    stale = [r for r in open_items if r["age_days"] > 30]
    if completion < 50:
        verdict = (f"BROKEN FOLLOW-THROUGH — {completion}% of commitments closed. "
                   "The meetings are producing intentions, not commitments.")
    elif overdue and len(overdue) / max(len(open_items), 1) > 0.4:
        verdict = (f"OVERDUE BACKLOG — {len(overdue)} of {len(open_items)} open actions are past due. "
                   "Re-negotiate dates publicly rather than letting them lapse silently.")
    elif stale:
        verdict = (f"STALE TAIL — {len(stale)} action(s) open beyond 30 days. "
                   "Close, reassign, or explicitly drop them.")
    else:
        verdict = f"HEALTHY — {completion}% closed with no stale tail."
    findings = build_findings(rows, open_items, completion)
    nxt = []
    if overdue:
        nxt.append(f"Re-date or close the {len(overdue)} overdue action(s) in the next meeting; owner states the date aloud.")
    if any(r["carried_over"] >= CARRY_LIMIT for r in open_items):
        nxt.append("Re-commit or drop every action carried over 3+ times; there is no fourth carry.")
    if any(not r["owner"] or not r["due"] for r in rows):
        nxt.append("Fill the missing owners and due dates (ask the room; do not infer them).")
    return {
        "as_of": today.isoformat(),
        "read": {"actions": len(rows), "dropped_excluded": len(dropped)},
        "findings": findings,
        "next_actions": nxt[:3],
        "totals": {
            "actions": len(rows),
            "done": len(done),
            "open": len(open_items),
            "overdue": len(overdue),
            "unowned": len([r for r in rows if not r["owner"]]),
            "undated": len([r for r in rows if not r["due"]]),
            "completion_pct": completion,
        },
        "dropped_excluded": len(dropped),
        "ageing_open": dict(ageing),
        "verdict": verdict,
        "by_owner": per_owner(rows),
        "by_meeting": per_meeting(rows),
        "oldest_open": sorted(open_items, key=lambda r: -r["age_days"])[:5],
    }


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the commitment report as JSON or as a human-readable report."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    t = report["totals"]
    print(f"COMMITMENT FOLLOW-THROUGH — as of {report['as_of']} "
          f"(read {report['read']['actions']} actions, {report['read']['dropped_excluded']} dropped excluded)")
    print("=" * 66)
    print(f"{t['actions']} actions | {t['done']} done ({t['completion_pct']}%) | "
          f"{t['open']} open | {t['overdue']} overdue")
    print(f"Accountability gaps: {t['unowned']} unowned, {t['undated']} undated")
    print(f"\n{report['verdict']}\n")
    print(f"FINDINGS ({len(report['findings'])})")
    for f in report["findings"]:
        print(f"  - {f['quote']}: {f['rule']}")
        print(f"    fix: {f['fix']}")
    if report["next_actions"]:
        print("\nNEXT ACTIONS")
        for i, n in enumerate(report["next_actions"], 1):
            print(f"  {i}. {n}")
    print("\nAGEING OF OPEN ACTIONS")
    for _, label in AGE_BANDS:
        print(f"  {label:<12}{report['ageing_open'].get(label, 0)}")
    print("\nBY OWNER")
    print(f"  {'owner':<14}{'total':>6}{'done':>6}{'overdue':>9}{'follow-thru':>13}{'on-time':>9}")
    for o in report["by_owner"]:
        flag = "  << over-committed" if o["over_committed"] else ""
        print(f"  {o['owner']:<14}{o['total']:>6}{o['done']:>6}{o['overdue']:>9}"
              f"{o['follow_through_pct']:>12.1f}%{o['on_time_pct']:>8.1f}%{flag}")
    print("\nBY MEETING")
    for m in report["by_meeting"]:
        print(f"  {m['meeting']:<26}{m['actions']:>3} actions  {m['completion_pct']:>5.1f}% closed  "
              f"{m['unowned']} unowned  {m['undated']} undated")
    print("\nOLDEST OPEN")
    for r in report["oldest_open"]:
        due = f"due {r['due']}" if r["due"] else "no due date"
        print(f"  {r['age_days']:>4}d  [{r['owner'] or 'unowned'}] {r['text'][:52]} ({due})")


def main() -> None:
    """Parse arguments, analyse the commitment register and print the report."""
    parser = argparse.ArgumentParser(
        description="Track action-item ageing and follow-through across a meeting series.")
    parser.add_argument("register", nargs="?", help="path to an action-item register JSON")
    parser.add_argument("--input", dest="input_opt", help="same as the positional path")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default: text)")
    parser.add_argument("--as-of", help="reference date YYYY-MM-DD (default: newest date in the data)")
    args = parser.parse_args()
    target = args.input_opt or args.register
    if not target:
        _die("error: give a register JSON file (positional or --input)")
    try:
        actions = load_actions(Path(target))
        today = reference_date(actions, args.as_of)
        report = build_report(enrich(actions, today), today)
        output(report, "json" if args.json else args.format)
        sys.exit(1 if (report["findings"] or not report["verdict"].startswith("HEALTHY")) else 0)
    except SystemExit:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        print(f"error: malformed commitment data — {exc}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
