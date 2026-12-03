#!/usr/bin/env python3
"""Audit a team's recurring-meeting calendar for load, cost, overlap and low-value recurrences.

Reads a calendar JSON ({"people": [...], "meetings": [...]}). Facts the audit turns on
(decisions_last_month, has_agenda, has_notes, hourly_cost) are never defaulted: a meeting missing
them gets verdict UNKNOWN, and cost totals say which people have no rate.

Usage:
    python3 meeting_load_auditor.py assets/sample_calendar.json
    python3 meeting_load_auditor.py --input assets/sample_calendar.json --format json
    python3 meeting_load_auditor.py --input cal.json --maker-hours-target 24 --work-week-hours 40

Exit codes: 0 every meeting KEEP, nobody under the maker-hours target, no double bookings;
1 findings; 2 unusable input (missing file, invalid JSON, wrong shape, bad values).
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DECISION_FLOOR = 1.0   # decisions/month below which a series is low-value (heuristic)
BIG_ROOM = 8           # attendees at/above which a "working session" is really a broadcast (heuristic)
OVERLAP_MERGE = 0.6    # audience overlap (Jaccard) at/above which two series are merge candidates (heuristic)
FACTS = ["decisions_last_month", "has_agenda", "has_notes"]


def _die(msg: str) -> None:
    """Unusable input: one line on stderr, exit 2."""
    print(msg, file=sys.stderr)
    sys.exit(2)


def _num(value: Any, label: str, minimum: float = 0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < minimum:
        _die(f"error: {label}={value!r} must be a number >= {minimum:g}")
    return float(value)


def _minutes(clock: str, label: str) -> int:
    try:
        hh, mm = clock.split(":")
        h, m = int(hh), int(mm)
    except (ValueError, AttributeError):
        _die(f"error: {label}={clock!r} is not an HH:MM clock time")
    if not (0 <= h < 24 and 0 <= m < 60):
        _die(f"error: {label}={clock!r} is not a valid 24-hour time")
    return h * 60 + m


def load_calendar(path: Path) -> Dict[str, Any]:
    """Read and validate the calendar export; exit 2 on any structural problem."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _die(f"error: calendar file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        _die(f"error: cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        _die(f"error: {path} is not valid JSON ({exc.msg}, line {exc.lineno})")
    if not isinstance(doc, dict) or not isinstance(doc.get("people"), list) \
            or not isinstance(doc.get("meetings"), list):
        _die("error: calendar JSON needs top-level 'people' and 'meetings' lists")
    if not doc["people"] or not doc["meetings"]:
        _die("error: 'people' and 'meetings' must not be empty")
    ids = set()
    for p in doc["people"]:
        if not isinstance(p, dict) or not p.get("id"):
            _die("error: every person needs an 'id'")
        ids.add(p["id"])
        if "hourly_cost" in p:
            _num(p["hourly_cost"], f"person {p['id']}: hourly_cost")
    if "default_hourly_cost" in doc:
        _num(doc["default_hourly_cost"], "default_hourly_cost")
    for i, m in enumerate(doc["meetings"], 1):
        if not isinstance(m, dict):
            _die(f"error: meeting {i} is not an object")
        label = m.get("id") or m.get("title") or f"#{i}"
        m["_key"] = str(label)
        if not isinstance(m.get("attendees"), list) or not m["attendees"]:
            _die(f"error: meeting {label}: 'attendees' must be a non-empty list")
        unknown = [a for a in m["attendees"] if a not in ids]
        if unknown:
            _die(f"error: meeting {label}: attendees not in 'people': {', '.join(map(str, unknown))}")
        for key in ("duration_min", "occurrences_per_week"):
            if key not in m:
                _die(f"error: meeting {label}: missing '{key}'")
            _num(m[key], f"meeting {label}: {key}", 0.0001)
        if "decisions_last_month" in m:
            _num(m["decisions_last_month"], f"meeting {label}: decisions_last_month")
        if m.get("start_utc") is not None:
            _minutes(m["start_utc"], f"meeting {label}: start_utc")
    return doc


def verdict_for(m: Dict[str, Any]) -> Tuple[str, List[str], List[str]]:
    """Classify a meeting as KEEP/TRIM/ASYNC/KILL/UNKNOWN; return (verdict, reasons, fixes)."""
    missing = [k for k in FACTS if k not in m]
    if missing:
        return "UNKNOWN", [f"not given: {', '.join(missing)}"], \
            [f"Ask the owner of '{m.get('title', m['_key'])}' for {', '.join(missing)} and add them to the file."]
    title = m.get("title", m["_key"])
    decisions = float(m["decisions_last_month"])
    n = len(m["attendees"])
    agenda, notes = bool(m["has_agenda"]), bool(m["has_notes"])
    big = n >= BIG_ROOM and m.get("type") != "broadcast"
    reasons: List[str] = []
    if not agenda:
        reasons.append("no standing agenda")
    if not notes:
        reasons.append("no written record, so absentees cannot catch up")
    if decisions < DECISION_FLOOR:
        reasons.append(f"{decisions:g} decisions in the last month (floor {DECISION_FLOOR:g})")
    if big:
        reasons.append(f"{n} attendees (>= {BIG_ROOM}): a broadcast wearing a working-session badge")
    if float(m["duration_min"]) >= 60 and decisions < 2:
        reasons.append("60+ minutes for fewer than 2 decisions per month")
    if decisions < DECISION_FLOOR and not agenda:
        return "KILL", reasons, [f"Cancel '{title}'; announce a written weekly update (comment window 24h) as the replacement."]
    if decisions < DECISION_FLOOR or big:
        return "ASYNC", reasons, [f"Replace '{title}' with a written update and a 24h comment window; "
                                  "keep a call only for items that draw disagreement."]
    if reasons:
        fixes = []
        if not agenda:
            fixes.append("add a standing agenda")
        if not notes:
            fixes.append("publish notes within 24h")
        if float(m["duration_min"]) >= 60 and decisions < 2:
            fixes.append(f"cut the slot from {m['duration_min']:g} to {round(float(m['duration_min']) * 0.75):d} minutes")
        return "TRIM", reasons, [f"For '{title}': " + "; ".join(fixes) + "."]
    return "KEEP", reasons, []


def analyse(doc: Dict[str, Any], maker_target: float, work_week: float, weeks: float) -> Dict[str, Any]:
    """Compute per-meeting cost and verdicts, per-person load, overlaps and merge proposals."""
    default = doc.get("default_hourly_cost")
    rates: Dict[str, Optional[float]] = {p["id"]: p.get("hourly_cost", default) for p in doc["people"]}
    no_rate = sorted(k for k, v in rates.items() if v is None)
    rows = []
    for m in doc["meetings"]:
        hours_each = float(m["duration_min"]) / 60.0
        occ = float(m["occurrences_per_week"])
        att = m["attendees"]
        ph = hours_each * occ * len(att)
        cost: Optional[float] = None
        if all(rates[a] is not None for a in att):
            cost = hours_each * occ * sum(float(rates[a]) for a in att)
        v, reasons, fixes = verdict_for(m)
        rows.append({"id": m["_key"], "title": m.get("title", m["_key"]), "attendees": len(att),
                     "weekly_person_hours": round(ph, 2),
                     "weekly_cost": None if cost is None else round(cost, 2),
                     "annual_cost": None if cost is None else round(cost * weeks, 2),
                     "verdict": v, "reasons": reasons, "fixes": fixes})
    rows.sort(key=lambda r: (r["weekly_cost"] if r["weekly_cost"] is not None else r["weekly_person_hours"]),
              reverse=True)
    load: Dict[str, float] = defaultdict(float)
    for m in doc["meetings"]:
        for a in m["attendees"]:
            load[a] += float(m["duration_min"]) / 60.0 * float(m["occurrences_per_week"])
    people = []
    for p in doc["people"]:
        h = round(load.get(p["id"], 0.0), 2)
        maker = round(work_week - h, 2)
        people.append({"id": p["id"], "name": p.get("name", p["id"]), "meeting_hours": h,
                       "share_of_week_pct": round(h / work_week * 100, 1), "maker_hours": maker,
                       "below_maker_target": maker < maker_target,
                       "hours_over_target": round(max(0.0, maker_target - maker), 2)})
    people.sort(key=lambda r: r["meeting_hours"], reverse=True)
    overlaps = []
    timed = [m for m in doc["meetings"] if m.get("day") and m.get("start_utc")]
    for i, a in enumerate(timed):
        for b in timed[i + 1:]:
            if a["day"] != b["day"]:
                continue
            a0, b0 = _minutes(a["start_utc"], "start_utc"), _minutes(b["start_utc"], "start_utc")
            if a0 < b0 + float(b["duration_min"]) and b0 < a0 + float(a["duration_min"]):
                shared = sorted(set(a["attendees"]) & set(b["attendees"]))
                if shared:
                    overlaps.append({"day": a["day"], "meetings": [a.get("title", a["_key"]), b.get("title", b["_key"])],
                                     "double_booked": shared})
    by_key = {r["id"]: r for r in rows}
    merges = []
    for i, a in enumerate(doc["meetings"]):
        for b in doc["meetings"][i + 1:]:
            sa, sb = set(a["attendees"]), set(b["attendees"])
            j = len(sa & sb) / len(sa | sb)
            if j >= OVERLAP_MERGE and a.get("type") == b.get("type"):
                merges.append({"merge": [a.get("title", a["_key"]), b.get("title", b["_key"])],
                               "audience_overlap_pct": round(j * 100, 1),
                               "weekly_person_hours_reclaimed": min(by_key[a["_key"]]["weekly_person_hours"],
                                                                    by_key[b["_key"]]["weekly_person_hours"])})
    merges.sort(key=lambda p: p["weekly_person_hours_reclaimed"], reverse=True)

    costs = [r["weekly_cost"] for r in rows]
    complete = all(c is not None for c in costs)
    totals = {"meetings": len(rows), "weekly_person_hours": round(sum(r["weekly_person_hours"] for r in rows), 2),
              "weekly_cost": round(sum(costs), 2) if complete else None,
              "annual_cost": round(sum(costs) * weeks, 2) if complete else None,
              "cost_note": None if complete else "cost not computed: no hourly_cost (or default_hourly_cost) for "
                                                 + ", ".join(no_rate),
              "reclaimable_person_hours": round(sum(r["weekly_person_hours"] for r in rows
                                                    if r["verdict"] in ("KILL", "ASYNC")), 2),
              "currency": doc.get("currency", "USD"),
              "assumptions": f"{work_week:g}h work week, {weeks:g} meeting weeks per year, maker target {maker_target:g}h"}
    findings: List[Dict[str, str]] = []
    for r in rows:
        if r["verdict"] != "KEEP":
            findings.append({"rule": f"verdict {r['verdict']}", "quote": f"{r['title']}: " + "; ".join(r["reasons"]),
                             "threshold": f"decisions/month >= {DECISION_FLOOR:g}, agenda, notes, < {BIG_ROOM} attendees (heuristic)",
                             "fix": r["fixes"][0], "_w": r["weekly_cost"] if r["weekly_cost"] is not None else r["weekly_person_hours"]})
    for p in people:
        if p["below_maker_target"]:
            findings.append({"rule": "maker time below target",
                             "quote": f"{p['name']}: {p['meeting_hours']}h meetings, {p['maker_hours']}h left",
                             "threshold": f"maker hours >= {maker_target:g}",
                             "fix": f"Remove {p['hours_over_target']}h/week of meetings for {p['name']} (start with ASYNC/KILL rows).",
                             "_w": p["hours_over_target"]})
    for o in overlaps:
        findings.append({"rule": "double booking", "quote": f"{o['day']}: {o['meetings'][0]} vs {o['meetings'][1]} -> "
                         + ", ".join(o["double_booked"]), "threshold": "no shared attendee in two overlapping slots",
                         "fix": f"Move '{o['meetings'][1]}' to a slot that does not overlap on {o['day']}.", "_w": 0})
    findings.sort(key=lambda f: -f["_w"])
    for f in findings:
        del f["_w"]
    return {"team": doc.get("team", "unnamed team"), "totals": totals, "meetings": rows, "people": people,
            "overlaps": overlaps, "consolidation": merges, "findings": findings,
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def render(rep: Dict[str, Any]) -> str:
    """Human-readable report."""
    t, cur = rep["totals"], rep["totals"]["currency"]
    cost = (f"{cur} {t['weekly_cost']:,.0f}/week (annualised {cur} {t['annual_cost']:,.0f})"
            if t["weekly_cost"] is not None else t["cost_note"])
    out = [f"MEETING LOAD AUDIT - {rep['team']}", rep["verdict"],
           f"Read: {t['meetings']} meetings, {len(rep['people'])} people; {t['weekly_person_hours']} person-hours/week",
           f"Cost: {cost}", f"Reclaimable (KILL+ASYNC): {t['reclaimable_person_hours']} person-hours/week",
           f"Assumptions: {t['assumptions']}", "", "PER-MEETING VERDICTS",
           f"{'verdict':<9}{'h/wk':>6}{'cost/wk':>10}  title"]
    for r in rep["meetings"]:
        c = "n/a" if r["weekly_cost"] is None else f"{r['weekly_cost']:,.0f}"
        out.append(f"{r['verdict']:<9}{r['weekly_person_hours']:>6.1f}{c:>10}  {r['title']}")
        out += [f"{'':<25}- {x}" for x in r["reasons"]]
    out += ["", "PER-PERSON LOAD"]
    for p in rep["people"]:
        flag = "  << below maker-time target" if p["below_maker_target"] else ""
        out.append(f"  {p['name']:<18}{p['meeting_hours']:>5.1f}h ({p['share_of_week_pct']:>4.1f}% of week), "
                   f"maker {p['maker_hours']:>5.1f}h{flag}")
    if rep["overlaps"]:
        out += ["", "DOUBLE BOOKINGS"] + [f"  {c['day']}: {c['meetings'][0]} vs {c['meetings'][1]} -> "
                                          f"{', '.join(c['double_booked'])}" for c in rep["overlaps"]]
    if rep["consolidation"]:
        out += ["", "CONSOLIDATION PROPOSAL"] + [
            f"  Merge '{p['merge'][0]}' + '{p['merge'][1]}' ({p['audience_overlap_pct']}% same audience) "
            f"-> reclaims {p['weekly_person_hours_reclaimed']}h/week" for p in rep["consolidation"]]
    if rep["findings"]:
        out += ["", "FINDINGS"]
        for i, f in enumerate(rep["findings"], 1):
            out += [f"{i}. {f['rule']}: {f['quote']}", f"   rule: {f['threshold']}", f"   fix:  {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"  {i}. {f['fix']}" for i, f in enumerate(rep["findings"][:3], 1)]
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Audit recurring meetings for load, cost, overlap and low-value recurrences.")
    parser.add_argument("path", nargs="?", help="calendar JSON (people + meetings)")
    parser.add_argument("--input", help="calendar JSON (people + meetings)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--maker-hours-target", type=float, default=24.0,
                        help="uninterrupted hours per week each person needs (default: 24, a heuristic)")
    parser.add_argument("--work-week-hours", type=float, default=40.0,
                        help="hours in the working week (default: 40, stated as an assumption in the report)")
    parser.add_argument("--weeks-per-year", type=float, default=46.0,
                        help="meeting weeks per year used to annualise cost (default: 46, i.e. 52 minus leave and holidays)")
    args = parser.parse_args(argv)
    src = args.input or args.path
    if not src:
        _die("error: give a calendar JSON file (positional or --input)")
    if args.work_week_hours <= 0 or args.weeks_per_year <= 0 or args.maker_hours_target < 0:
        _die("error: --work-week-hours and --weeks-per-year must be > 0 and --maker-hours-target >= 0")
    rep = analyse(load_calendar(Path(src)), args.maker_hours_target, args.work_week_hours, args.weeks_per_year)
    print(json.dumps(rep, indent=2) if (args.json or args.format == "json") else render(rep))
    sys.exit(0 if not rep["findings"] else 1)


if __name__ == "__main__":
    main()
