#!/usr/bin/env python3
"""Milestone Tracker - status, variance and critical-path slips from a milestone file.

Reads a JSON file of milestones and reports overdue and due-soon work, late completions,
broken dependency links and missing dates. Every finding quotes the input and gives a fix.

Usage:
    python3 milestone_tracker.py --milestones milestones.json [--as-of YYYY-MM-DD] [--format text|json]
    python3 milestone_tracker.py --example

Exit codes: 0 nothing to act on, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

STATUSES = ("Complete", "In Progress", "Not Started")
DUE_SOON_DAYS = 7          # heuristic window for "due soon"
LATE_AMBER_DAYS = 5        # heuristic: a completed milestone up to 5 days late is AMBER


def fail(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_data(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (run --example for the format)")
    return data


def parse_date(s, where: str) -> datetime:
    if isinstance(s, str):
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                pass
    fail(f"{where}: cannot parse date {s!r} (use YYYY-MM-DD)")


def analyze_milestones(data: dict, as_of: str = None) -> dict:
    items = data.get("milestones")
    if not isinstance(items, list) or not items:
        fail("'milestones' must be a non-empty list (run --example for the format)")
    stamp = as_of or data.get("as_of")
    if stamp:
        today = parse_date(stamp, "as_of")
        as_of_source = "given"
    else:
        actuals = [m.get("actual_date") for m in items if isinstance(m, dict) and m.get("actual_date")]
        if not actuals:
            fail("no status date: set 'as_of' in the file or pass --as-of YYYY-MM-DD")
        today = max(parse_date(a, "actual_date") for a in actuals)
        as_of_source = "latest actual_date (no as_of given)"

    results, findings = [], []
    names = set()
    for i, ms in enumerate(items):
        where = f"milestones[{i}]"
        if not isinstance(ms, dict):
            fail(f"{where}: must be an object")
        for key in ("name", "planned_date", "status"):
            if not ms.get(key):
                fail(f"{where}: missing '{key}'")
        if ms["status"] not in STATUSES:
            fail(f"{where} ({ms['name']!r}): status {ms['status']!r} must be one of {', '.join(STATUSES)}")
        names.add(ms["name"])

    done = overdue = due_soon = on_track = 0
    by_name = {m["name"]: m for m in items}
    for ms in items:
        name, status = ms["name"], ms["status"]
        planned = parse_date(ms["planned_date"], f"{name!r} planned_date")
        actual = parse_date(ms["actual_date"], f"{name!r} actual_date") if ms.get("actual_date") else None
        critical = bool(ms.get("critical_path", False))
        deps = ms.get("dependencies") or []
        variance = 0
        rag = "GREEN"
        tag = " (critical path)" if critical else ""
        if status == "Complete":
            done += 1
            if actual is None:
                rag = "AMBER"
                findings.append({
                    "severity": 2, "rule": "complete-without-date", "quote": f"{name}: status Complete, no actual_date",
                    "message": f"'{name}' is Complete but has no actual_date, so its variance is unknown.",
                    "fix": f"Add \"actual_date\": \"YYYY-MM-DD\" to '{name}'."})
            else:
                variance = (actual - planned).days
                if variance > LATE_AMBER_DAYS:
                    rag = "RED"
                elif variance > 0:
                    rag = "AMBER"
                if variance > 0 and critical:
                    findings.append({
                        "severity": 2, "rule": "critical-late-finish",
                        "quote": f"{name}: planned {ms['planned_date']}, actual {ms['actual_date']} ({variance}d late)",
                        "message": f"Critical-path milestone '{name}' finished {variance} day(s) late; check that its successors still fit.",
                        "fix": f"Re-date the milestones that depend on '{name}' (start the list with: "
                               f"{', '.join(m['name'] for m in items if name in (m.get('dependencies') or [])) or 'none listed'})."})
        else:
            days_until = (planned - today).days
            if days_until < 0:
                overdue += 1
                variance = days_until
                rag = "RED"
                findings.append({
                    "severity": 0 if critical else 1, "rule": "overdue",
                    "quote": f"{name}: planned {ms['planned_date']}, status {status}, as of {today:%Y-%m-%d} ({-days_until}d late)",
                    "message": f"'{name}'{tag} is {-days_until} day(s) overdue"
                               + (" and sits on the critical path, so the program end date moves with it." if critical else "."),
                    "fix": f"Set a new planned_date for '{name}' (the earliest realistic one is {today:%Y-%m-%d} plus the remaining effort), "
                           f"or cut scope so it can close; then take the new date to the steering committee."})
            elif days_until <= DUE_SOON_DAYS and status != "Complete":
                due_soon += 1
                rag = "AMBER"
                findings.append({
                    "severity": 2, "rule": "due-soon",
                    "quote": f"{name}: planned {ms['planned_date']}, status {status}, {days_until}d away",
                    "message": f"'{name}'{tag} is due in {days_until} day(s) and is {status}.",
                    "fix": f"Ask the owner of '{name}' today for a yes/no on {ms['planned_date']}; if no, re-date it now rather than at the deadline."})
            else:
                on_track += 1
        for dep in deps:
            if dep not in by_name:
                findings.append({
                    "severity": 1, "rule": "unknown-dependency", "quote": f"{name}: dependencies = {deps}",
                    "message": f"'{name}' depends on '{dep}', which is not a milestone in the file.",
                    "fix": f"Add a milestone named exactly '{dep}' or correct the spelling in '{name}'.dependencies."})
            elif planned <= parse_date(by_name[dep]["planned_date"], f"{dep!r} planned_date") and dep != name:
                findings.append({
                    "severity": 1, "rule": "dependency-order",
                    "quote": f"{name} planned {ms['planned_date']}, but depends on {dep} planned {by_name[dep]['planned_date']}",
                    "message": f"'{name}' is planned no later than '{dep}', which it depends on.",
                    "fix": f"Move '{name}' to a date after {by_name[dep]['planned_date']} or drop the dependency."})
        results.append({"name": name, "project": ms.get("project") or "(not given)", "planned_date": ms["planned_date"],
                        "actual_date": ms.get("actual_date"), "status": status, "rag": rag,
                        "variance_days": variance, "critical_path": critical, "dependencies": deps})

    results.sort(key=lambda r: r["planned_date"])
    findings.sort(key=lambda f: f["severity"])
    for f in findings:
        del f["severity"]
    total = len(items)
    critical_overdue = sum(1 for r in results if r["critical_path"] and r["rag"] == "RED" and r["status"] != "Complete")
    return {
        "program": data.get("program") or "(not named)",
        "as_of": today.strftime("%Y-%m-%d"),
        "as_of_source": as_of_source,
        "read": {"milestones": total},
        "counts": {"complete": done, "on_track": on_track, "due_soon": due_soon, "overdue": overdue,
                   "critical_path": sum(1 for r in results if r["critical_path"]), "critical_overdue": critical_overdue},
        "completion_pct": round(done / total * 100, 1),
        "milestones": results,
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
    }


def print_report(r: dict) -> None:
    c = r["counts"]
    print(f"Milestone Tracker: {r['program']}")
    print(f"As of {r['as_of']} ({r['as_of_source']}). Read {r['read']['milestones']} milestones.")
    print(f"Complete {c['complete']}/{r['read']['milestones']} ({r['completion_pct']:.0f}%) | on track {c['on_track']} | "
          f"due within {DUE_SOON_DAYS}d {c['due_soon']} | overdue {c['overdue']} | critical-path overdue {c['critical_overdue']}")
    print(f"\n  {'RAG':<6} {'Milestone':<30} {'Project':<18} {'Planned':<11} {'Actual':<11} {'Var':>5} CP")
    for m in r["milestones"]:
        nm = m["name"] if len(m["name"]) <= 30 else m["name"][:28] + ".."
        pj = m["project"] if len(m["project"]) <= 18 else m["project"][:16] + ".."
        print(f"  {m['rag']:<6} {nm:<30} {pj:<18} {m['planned_date']:<11} {m['actual_date'] or '---':<11} "
              f"{m['variance_days']:+4d}d {'*' if m['critical_path'] else ''}")
    if r["findings"]:
        print("\nFindings:")
        for i, f in enumerate(r["findings"], 1):
            print(f"  {i}. [{f['rule']}] {f['message']}\n     Input: {f['quote']}\n     Fix: {f['fix']}")
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


EXAMPLE = {
    "program": "Digital Transformation",
    "as_of": "2026-03-25",
    "milestones": [
        {"name": "Requirements Complete", "project": "API Migration", "planned_date": "2026-02-01", "actual_date": "2026-02-01", "status": "Complete", "critical_path": True, "dependencies": []},
        {"name": "API v2 Released", "project": "API Migration", "planned_date": "2026-03-15", "actual_date": "2026-03-14", "status": "Complete", "critical_path": True, "dependencies": ["Requirements Complete"]},
        {"name": "Beta Launch", "project": "Frontend Rebuild", "planned_date": "2026-05-01", "status": "In Progress", "critical_path": True, "dependencies": ["API v2 Released"]},
        {"name": "Go Live", "project": "Frontend Rebuild", "planned_date": "2026-06-01", "status": "Not Started", "critical_path": True, "dependencies": ["Beta Launch"]},
    ],
}


def main():
    p = argparse.ArgumentParser(description="Milestone status, variance and critical-path slips. Exit 0 clean, 1 findings, 2 bad input.")
    p.add_argument("--milestones", help="Path to milestones JSON file")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    p.add_argument("--as-of", help="Status date YYYY-MM-DD (default: the file's as_of; with neither, the latest actual_date)")
    p.add_argument("--example", action="store_true", help="Print an input template and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return
    if not a.milestones:
        p.error("--milestones is required (use --example to see the expected format)")
    result = analyze_milestones(load_data(a.milestones), a.as_of)
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
