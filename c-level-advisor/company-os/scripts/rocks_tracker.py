#!/usr/bin/env python3
"""90-Day Rocks Tracker - audit quarterly company and individual rocks.

Reads JSON (or stdin with "-i -"). Binary status only: on_track, off_track, complete.
A missing or invalid status is reported, never defaulted to on_track.

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import re
import sys
from datetime import date

STATUSES = ("on_track", "off_track", "complete")
MIN_ROCKS, MAX_ROCKS = 3, 7  # EOS rule of thumb: 3-7 rocks per person / company
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}$")

DEMO = {
    "quarter": "Q1",
    "company_rocks": [
        {"description": "Hit $3M ARR by Mar 31", "owner": "CRO", "status": "on_track", "due_date": "2026-03-31"},
        {"description": "Launch enterprise tier", "owner": "CPO", "status": "off_track", "due_date": "2026-03-31"},
        {"description": "Achieve SOC 2 Type I by Mar 31", "owner": "CISO", "status": "complete", "due_date": "2026-03-31"},
    ],
    "individual_rocks": [],
}


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def load(path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8-sig").read()
    except (OSError, UnicodeDecodeError) as exc:
        die(f"cannot read {path}: {exc}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        die(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict):
        die("top level must be a JSON object with 'company_rocks' and/or 'individual_rocks'")
    return data


def parse_date(s):
    if isinstance(s, str) and DATE_RE.match(s):
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    return None


def measurable(desc):
    """Heuristic: a rock names a number, a date or a month."""
    return bool(re.search(r"\d|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\bq[1-4]\b", desc, re.I))


def audit_rock(r, kind, today, f):
    desc = r.get("description")
    owner = r.get("owner")
    status = r.get("status")
    if not isinstance(desc, str) or not desc.strip():
        f.append({"rule": "no-description", "quote": json.dumps(r)[:80], "threshold": "every rock has a description",
                  "fix": "add a description: '<verb> <metric> from X to Y by <date>'"})
        return None
    q = f"{desc} ({owner or 'no owner'})"
    if not owner:
        f.append({"rule": "no-owner", "quote": q, "threshold": "exactly one owner", "fix": f"assign one named owner to '{desc}'"})
    if status not in STATUSES:
        f.append({"rule": "bad-status", "quote": f"{desc}: status={status!r}", "threshold": "binary: " + " | ".join(STATUSES),
                  "fix": f"set status of '{desc}' to on_track, off_track or complete (no percentages)"})
    if not measurable(desc):
        f.append({"rule": "not-measurable", "quote": desc, "threshold": "names a number or a date (heuristic)",
                  "fix": f"rewrite as: '{desc.rstrip('.')} from <current> to <target> by {r.get('due_date') or '<date>'}'"})
    due = parse_date(r.get("due_date"))
    if r.get("due_date") and due is None:
        f.append({"rule": "bad-date", "quote": f"{desc}: due_date={r.get('due_date')!r}", "threshold": "YYYY-MM-DD",
                  "fix": "write the due date as YYYY-MM-DD"})
    elif due is None:
        f.append({"rule": "no-due-date", "quote": desc, "threshold": "every rock has a due date", "fix": f"add due_date (quarter end) to '{desc}'"})
    elif status != "complete" and due < today:
        f.append({"rule": "overdue", "quote": f"{desc}: due {due.isoformat()}, status {status}", "threshold": f"due date before {today.isoformat()}",
                  "fix": f"mark '{desc}' complete or not done for the quarter review, then re-set it as a new rock if still needed"})
    if status == "off_track" and kind == "company" and not r.get("blocker"):
        f.append({"rule": "off-track-no-blocker", "quote": q, "threshold": "off-track rocks name a blocker",
                  "fix": f"add \"blocker\" for '{desc}' so it can go on the IDS list"})
    elif status == "off_track":
        f.append({"rule": "off-track", "quote": f"{q}" + (f": {r['blocker']}" if r.get("blocker") else ""), "threshold": "rocks are on_track or complete",
                  "fix": f"put '{desc}' on the next L10 issues list; decide to unblock, re-scope or drop it"})
    return status


def track(data, quarter, today):
    cr, ir = data.get("company_rocks", []), data.get("individual_rocks", [])
    if not isinstance(cr, list) or not isinstance(ir, list):
        die("'company_rocks' and 'individual_rocks' must be lists")
    rocks_c = [r for r in cr if isinstance(r, dict)]
    rocks_i = [r for r in ir if isinstance(r, dict)]
    if not rocks_c and not rocks_i:
        die("no rocks found: need 'company_rocks' and/or 'individual_rocks' with description, owner, status, due_date")
    f = []
    res = {"quarter": quarter or data.get("quarter") or "unspecified", "as_of": today.isoformat(),
           "company": {"total": len(rocks_c), "on_track": 0, "off_track": 0, "complete": 0, "invalid": 0},
           "individual_by_owner": {}, "findings": f, "next_actions": []}
    for r in rocks_c:
        s = audit_rock(r, "company", today, f)
        res["company"][s if s in STATUSES else "invalid"] += 1
    owners = {}
    for r in rocks_i:
        s = audit_rock(r, "individual", today, f)
        o = r.get("owner") or "(no owner)"
        d = owners.setdefault(o, {"total": 0, "on_track": 0, "off_track": 0, "complete": 0, "invalid": 0})
        d["total"] += 1
        d[s if s in STATUSES else "invalid"] += 1
    res["individual_by_owner"] = owners
    n = len(rocks_c)
    if n > MAX_ROCKS:
        f.append({"rule": "too-many-company-rocks", "quote": f"{n} company rocks", "threshold": f"max {MAX_ROCKS} (EOS guideline)",
                  "fix": f"drop or merge {n - MAX_ROCKS} rock(s); keep the ones that move the 1-year plan"})
    elif 0 < n < MIN_ROCKS:
        f.append({"rule": "few-company-rocks", "quote": f"{n} company rock(s)", "threshold": f"{MIN_ROCKS}-{MAX_ROCKS} (EOS guideline)",
                  "fix": f"add {MIN_ROCKS - n} company rock(s) or confirm the quarter really has fewer priorities"})
    for o, d in owners.items():
        if d["total"] > MAX_ROCKS:
            f.append({"rule": "owner-overloaded", "quote": f"{o}: {d['total']} rocks", "threshold": f"max {MAX_ROCKS} per person",
                      "fix": f"move {d['total'] - MAX_ROCKS} of {o}'s rocks to another owner or drop them"})
        if d["off_track"] >= 2:
            f.append({"rule": "owner-capacity", "quote": f"{o}: {d['off_track']} rocks off track", "threshold": ">= 2 off track (heuristic)",
                      "fix": f"cut {o}'s rock list to the single most important rock and reassign the rest"})
    order = ["overdue", "off-track-no-blocker", "off-track", "owner-capacity", "owner-overloaded", "too-many-company-rocks", "bad-status"]
    seen = []
    for rule in order:
        for x in f:
            if x["rule"] == rule and x["fix"] not in seen:
                seen.append(x["fix"])
    res["next_actions"] = seen[:3]
    return res


def text(res):
    c = res["company"]
    L = [f"ROCKS {res['quarter']} (as of {res['as_of']})",
         f"Company: {c['complete']} complete / {c['on_track']} on track / {c['off_track']} off track / {c['invalid']} invalid (of {c['total']})"]
    for o, d in res["individual_by_owner"].items():
        L.append(f"  {o}: {d['complete']} done / {d['on_track']} on track / {d['off_track']} off (of {d['total']})")
    if res["findings"]:
        L += ["", "FINDINGS"]
        for x in res["findings"]:
            L += [f"  [{x['rule']}] {x['quote']}  ({x['threshold']})", f"      fix: {x['fix']}"]
    if res["next_actions"]:
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", f"FIX {len(res['findings'])} issue(s)" if res["findings"] else "PASS"]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Audit 90-day rocks from JSON. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("--input", "-i", help="JSON file ('-' for stdin) with 'company_rocks' / 'individual_rocks' (description, owner, status, due_date, blocker)")
    ap.add_argument("--quarter", help="quarter label (overrides the file's 'quarter')")
    ap.add_argument("--as-of", help="review date YYYY-MM-DD for overdue checks (default today)")
    ap.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA instead of a file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    today = date.today()
    if a.as_of:
        today = parse_date(a.as_of) or die(f"--as-of must be YYYY-MM-DD, got {a.as_of!r}")
    if a.demo:
        data = DEMO
    elif a.input:
        data = load(a.input)
    else:
        die("give --input FILE (or --demo for labelled sample data)")
    res = track(data, a.quarter, today)
    if a.demo:
        res["demo"] = True
    if a.format == "json" or a.json:
        print(json.dumps(res, indent=2))
    else:
        print(("DEMO DATA\n" if a.demo else "") + text(res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
