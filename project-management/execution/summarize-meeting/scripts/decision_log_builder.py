#!/usr/bin/env python3
"""Decision Log Builder - numbered decision log from meeting notes, with quality checks.

Usage:
    python3 decision_log_builder.py assets/sample_meetings.json
    python3 decision_log_builder.py --meetings meetings.json --search postgres --format json
    python3 decision_log_builder.py --example

Exit codes: 0 no findings, 1 findings (no rationale, no decider, high-impact reversible without
rollback, no date), 2 unusable input. --search never changes the exit code logic beyond
checking only the matching decisions.
"""

import argparse
import json
import re
import sys
from datetime import datetime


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


def valid_date(s):
    try:
        datetime.strptime(str(s), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def build_log(data, search=None):
    meetings = data.get("meetings")
    if not isinstance(meetings, list) or not meetings:
        fail("'meetings' must be a non-empty list (see --example)")
    if not all(isinstance(m, dict) for m in meetings):
        fail("every entry in 'meetings' must be an object")
    if not any(isinstance(m.get("decisions"), list) for m in meetings):
        fail("no meeting has a 'decisions' list; nothing to log")

    all_dec, skipped, per_day = [], 0, {}
    for m in meetings:
        raw = m.get("decisions") or []
        if not isinstance(raw, list):
            skipped += 1
            continue
        date = m.get("date")
        ok_date = valid_date(date)
        for d in raw:
            if not isinstance(d, dict) or not str(d.get("decision", "")).strip():
                skipped += 1
                continue
            key = str(date).replace("-", "") if ok_date else "NODATE"
            per_day[key] = per_day.get(key, 0) + 1
            all_dec.append({
                "id": f"DEC-{key}-{per_day[key]:03d}",
                "date": date if ok_date else None,
                "meeting_topic": m.get("topic", "(no topic)"),
                "decision": str(d["decision"]).strip(),
                "rationale": str(d.get("rationale") or "").strip(),
                "decided_by": str(d.get("decided_by") or "").strip(),
                "category": d.get("category"),
                "impact": d.get("impact"),
                "reversible": d.get("reversible"),
                "rollback": str(d.get("rollback") or "").strip(),
            })
    if not all_dec:
        fail("no readable decisions (each needs a 'decision' text)")

    decisions = sorted(all_dec, key=lambda d: d["date"] or "", reverse=True)
    if search:
        needle = search.lower()
        decisions = [d for d in decisions if needle in d["decision"].lower() or needle in d["rationale"].lower()]

    findings = []
    for d in decisions:
        q = f"{d['id']}: {d['decision']}"
        if not d["date"]:
            findings.append({"rule": "no-date", "id": d["id"], "quote": q,
                             "detail": "meeting date missing or not YYYY-MM-DD, so the id has no date",
                             "fix": f"Set the meeting's \"date\" to YYYY-MM-DD."})
        if not d["rationale"]:
            findings.append({"rule": "no-rationale", "id": d["id"], "quote": q,
                             "detail": "no rationale recorded",
                             "fix": f'Add "rationale": "We chose this because ..." for "{d["decision"]}".'})
        if not d["decided_by"]:
            findings.append({"rule": "no-decider", "id": d["id"], "quote": q,
                             "detail": "no decided_by",
                             "fix": 'Add "decided_by": a named person or body.'})
        if str(d["impact"]).lower() == "high" and d["reversible"] is True and not d["rollback"]:
            findings.append({"rule": "high-impact-no-rollback", "id": d["id"], "quote": q,
                             "detail": "impact High, marked reversible, but no rollback recorded",
                             "fix": 'Add "rollback": the trigger and the owner who would undo it, or set "reversible": false.'})

    cats, impacts = {}, {}
    for d in decisions:
        cats[str(d["category"] or "(not given)")] = cats.get(str(d["category"] or "(not given)"), 0) + 1
        impacts[str(d["impact"] or "(not given)")] = impacts.get(str(d["impact"] or "(not given)"), 0) + 1
    with_r = sum(1 for d in decisions if d["rationale"])

    rows = ["| ID | Date | Decision | Rationale | Decided by |", "|---|---|---|---|---|"]
    for d in decisions:
        rows.append(f"| {d['id']} | {d['date'] or '[date?]'} | {d['decision']} | {d['rationale'] or '[rationale?]'} | {d['decided_by'] or '[decider?]'} |")

    order = ["no-rationale", "high-impact-no-rollback", "no-decider", "no-date"]
    nxt = []
    for rule in order:
        n = sum(1 for f in findings if f["rule"] == rule)
        if n:
            nxt.append(f"Fix {n} '{rule}' finding(s).")
    return {
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
        "read": {"meetings": len(meetings), "decisions": len(all_dec), "skipped_unreadable": skipped,
                 "matched_search": len(decisions) if search else None},
        "search_query": search,
        "total_decisions": len(decisions),
        "rationale_coverage_pct": round(with_r / len(decisions) * 100, 1) if decisions else None,
        "categories": cats,
        "impact_distribution": impacts,
        "decisions": decisions,
        "findings": findings,
        "next_actions": nxt[:3],
        "artifact": {"decision_log_markdown": "\n".join(rows) if decisions else ""},
    }


def print_report(r):
    rd = r["read"]
    print(f"Decision Log - read {rd['meetings']} meeting(s), {rd['decisions']} decision(s), {rd['skipped_unreadable']} unreadable skipped")
    if r["search_query"]:
        print(f"Search {r['search_query']!r}: {r['total_decisions']} match(es)")
    if r["rationale_coverage_pct"] is not None:
        print(f"Rationale coverage: {r['rationale_coverage_pct']:.0f}%  |  impact: {r['impact_distribution']}")
    print()
    for f in r["findings"]:
        print(f"[{f['rule']}] \"{f['quote']}\"")
        print(f"    {f['detail']}")
        print(f"    Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, n in enumerate(r["next_actions"], 1):
            print(f"  {i}. {n}")
    if r["artifact"]["decision_log_markdown"]:
        print("\nDecision log (paste-ready):\n" + r["artifact"]["decision_log_markdown"])
    print(f"\n{r['verdict']}")


EXAMPLE = {"meetings": [{"date": "2026-03-14", "topic": "Architecture Review", "decisions": [
    {"decision": "Use PostgreSQL for analytics", "rationale": "80% relational queries", "decided_by": "Eng leads",
     "category": "Technical", "impact": "High", "reversible": False}]}]}


def main():
    p = argparse.ArgumentParser(description="Build a numbered decision log from meeting notes (JSON) and check it.")
    p.add_argument("input", nargs="?", help="meetings JSON file (same as --meetings)")
    p.add_argument("--meetings", help="meetings JSON file")
    p.add_argument("--search", help="keep only decisions whose text or rationale contains this (plain text, case-insensitive)")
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
    r = build_log(load_data(path), a.search)
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
