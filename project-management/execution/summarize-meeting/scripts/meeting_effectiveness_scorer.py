#!/usr/bin/env python3
"""Meeting Effectiveness Scorer - heuristic review of each meeting's outputs.

Usage:
    python3 meeting_effectiveness_scorer.py assets/sample_meetings.json
    python3 meeting_effectiveness_scorer.py --meetings meetings.json --format json
    python3 meeting_effectiveness_scorer.py --example

The 0-100 score is an internal heuristic (thresholds below are rules of thumb, not published
benchmarks). It is computed only over the fields a meeting actually provides; missing fields
are listed, never scored as zero or filled with a default.

Exit codes: 0 every meeting clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

MAX_ATTENDEES = 8      # heuristic
MAX_MINUTES = 60       # heuristic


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


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def score_meeting(m):
    topic = m.get("topic", "(no topic)")
    findings, missing, parts = [], [], []   # parts: (earned, max)
    dur = num(m.get("duration_minutes"))
    people = m.get("participants")
    decs = m.get("decisions")
    acts = m.get("action_items")
    ai = num(m.get("agenda_items"))
    cov = num(m.get("agenda_items_covered"))

    def add(rule, quote, detail, fix):
        findings.append({"rule": rule, "quote": quote, "detail": detail, "fix": fix})

    if isinstance(decs, list):
        n = len(decs)
        parts.append((min(25, n * 8), 25))
        if n == 0:
            add("no-decision", f"{topic}: 0 decisions", "meeting recorded no decision",
                "Record the decision made, or relabel it an information update and send it as a written note.")
    else:
        missing.append("decisions")
    if isinstance(acts, list):
        good = [a for a in acts if isinstance(a, dict) and a.get("owner") and a.get("due_date")]
        n = len(acts)
        parts.append((round(25 * len(good) / n) if n else 0, 25))
        if n == 0:
            add("no-action", f"{topic}: 0 action items", "no follow-up was recorded",
                "List who does what by when, or state explicitly that none were agreed.")
        for a in acts:
            if isinstance(a, dict) and not (a.get("owner") and a.get("due_date")):
                text = str(a.get("action", "")).strip() or "(no text)"
                gap = [w for w, k in (("owner", "owner"), ("date", "due_date")) if not a.get(k)]
                add("action-incomplete", f"{topic}: {text}", f"missing {' and '.join(gap)}",
                    f'Rewrite as "{text} - [owner?] by [date?]" with a name and a calendar date.')
    else:
        missing.append("action_items")
    if dur is not None and dur > 0:
        parts.append((20 if dur <= 30 else 15 if dur <= MAX_MINUTES else 5, 20))
        if dur > MAX_MINUTES:
            add("long-meeting", f"{topic}: {dur:g} min", f"over {MAX_MINUTES} min (heuristic)",
                f"Cut to {MAX_MINUTES} min or split into a decision meeting and a working session.")
    else:
        missing.append("duration_minutes")
    if ai is not None and cov is not None:
        if ai > 0:
            parts.append((round(15 * min(cov, ai) / ai), 15))
            if cov < ai:
                add("agenda-gap", f"{topic}: {cov:g}/{ai:g} agenda items covered", "agenda not finished",
                    f"Carry the {ai - cov:g} uncovered item(s) to the next meeting by name, or drop them.")
        else:
            parts.append((0, 15))
            add("no-agenda", f"{topic}: agenda_items = 0", "no agenda defined",
                "Send 3 agenda items with a desired outcome each before the meeting.")
    else:
        missing.append("agenda_items/agenda_items_covered")
    if isinstance(people, list):
        k = len(people)
        parts.append((15 if k <= 5 else 10 if k <= MAX_ATTENDEES else 0, 15))
        if k > MAX_ATTENDEES:
            add("too-many-attendees", f"{topic}: {k} participants", f"more than {MAX_ATTENDEES} (heuristic)",
                f"Keep decision-makers only; send the notes to the other {k - MAX_ATTENDEES}.")
    else:
        missing.append("participants")

    got, mx = sum(p[0] for p in parts), sum(p[1] for p in parts)
    return {"topic": topic, "date": m.get("date", "(no date)"),
            "score": round(got / mx * 100) if mx else None,
            "scored_on_points": mx, "not_provided": missing, "findings": findings}


def analyze(data):
    meetings = data.get("meetings")
    if not isinstance(meetings, list) or not meetings:
        fail("'meetings' must be a non-empty list (see --example)")
    if not all(isinstance(m, dict) for m in meetings):
        fail("every entry in 'meetings' must be an object")
    results = [score_meeting(m) for m in meetings]
    scored = [r for r in results if r["score"] is not None]
    if not scored:
        fail("no meeting has any scoreable field (decisions, action_items, duration_minutes, agenda_items, participants)")
    findings = [dict(f, meeting=r["topic"]) for r in results for f in r["findings"]]
    order = {"no-decision": 0, "action-incomplete": 1, "no-action": 1, "no-agenda": 2}
    counts = {}
    for f in findings:
        counts[f["rule"]] = counts.get(f["rule"], 0) + 1
    nxt = [f"Fix {c} '{r}' finding(s)." for r, c in sorted(counts.items(), key=lambda x: (order.get(x[0], 3), -x[1]))]
    return {
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
        "read": {"meetings": len(meetings), "scored": len(scored)},
        "score_note": "heuristic 0-100 over the fields provided; compare meetings, do not treat as a benchmark",
        "average_score": round(sum(r["score"] for r in scored) / len(scored), 1),
        "meetings": results,
        "findings": findings,
        "next_actions": nxt[:3],
    }


def print_report(r):
    print(f"Meeting Effectiveness - read {r['read']['meetings']} meeting(s), scored {r['read']['scored']}")
    print(f"Average {r['average_score']:.0f}/100 ({r['score_note']})\n")
    for m in sorted(r["meetings"], key=lambda x: (x["score"] is None, x["score"] or 0)):
        s = "n/a" if m["score"] is None else f"{m['score']}/100"
        print(f"{m['date']}  {m['topic']}: {s}" + (f"  (not provided: {', '.join(m['not_provided'])})" if m["not_provided"] else ""))
        for f in m["findings"]:
            print(f"  [{f['rule']}] \"{f['quote']}\" - {f['detail']}")
            print(f"      Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, n in enumerate(r["next_actions"], 1):
            print(f"  {i}. {n}")
    print(f"\n{r['verdict']}")


EXAMPLE = {"meetings": [{"date": "2026-03-14", "topic": "Sprint Planning", "duration_minutes": 45,
    "participants": ["Alice", "Bob"], "agenda_items": 3, "agenda_items_covered": 3,
    "decisions": [{"decision": "Focus on onboarding"}],
    "action_items": [{"action": "Create tickets", "owner": "Alice", "due_date": "2026-03-15"}]}]}


def main():
    p = argparse.ArgumentParser(description="Heuristic effectiveness review of meetings (JSON).")
    p.add_argument("input", nargs="?", help="meetings JSON file (same as --meetings)")
    p.add_argument("--meetings", help="meetings JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--example", action="store_true", help="print the input format and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.meetings or a.input
    if not path:
        p.error("give a meetings JSON file (positional or --meetings)")
    r = analyze(load_data(path))
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
