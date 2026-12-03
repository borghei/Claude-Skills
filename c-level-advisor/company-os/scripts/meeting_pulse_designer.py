#!/usr/bin/env python3
"""Meeting Pulse Designer - audit a company's meeting inventory against an EOS-style pulse.

Reads JSON (or stdin with "-i -") listing current meetings. Reports meeting load,
redundant meetings, missing core meetings and per-meeting problems, each with a fix.
The recommended pulse and L10 agenda are reference templates, printed with --template.

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

# Occurrences per week. Monthly = 12/52, quarterly = 4/52.
FREQ = {"daily": 5.0, "weekly": 1.0, "biweekly": 0.5, "monthly": 12 / 52, "quarterly": 4 / 52}
HEAVY_HOURS = 10  # hrs/person/week; the skill's success criterion (internal heuristic)
LONG_MIN = 90  # recurring meetings over 90 min (EOS L10 length; heuristic)

PULSE = [
    ("Daily standup", "Daily", "15 min", "Each team", "Blockers only"),
    ("L10 leadership", "Weekly", "90 min", "Leadership team", "Scorecard + IDS"),
    ("Department review", "Monthly", "60 min", "Dept + leadership", "Deep dive"),
    ("Quarterly planning", "Quarterly", "1-2 days", "Leadership", "Set rocks, review strategy"),
    ("Annual planning", "Annual", "2-3 days", "Leadership", "1-year + 3-year vision"),
]
L10 = [("Good news", 5), ("Scorecard review", 5), ("Rock review", 5), ("Customer/employee headlines", 5),
       ("Issues list (IDS)", 60), ("To-dos review", 5), ("Conclude", 5)]

# Core meetings and the words that identify them in a meeting's name or purpose.
CORE = {
    "scorecard": ("scorecard", "metrics", "kpi"),
    "issue solving (IDS)": ("ids", "issues", "problem"),
    "rocks / priorities": ("rock", "quarterly", "priorit", "okr"),
    "standup": ("standup", "stand-up", "daily"),
    "planning": ("planning", "strategy"),
}

DEMO = {
    "team_size": 35,
    "current_meetings": [
        {"name": "Engineering standup", "frequency": "daily", "duration_min": 15, "attendees": 12, "purpose": "daily standup", "has_agenda": True, "produces_decisions": False},
        {"name": "Leadership sync", "frequency": "weekly", "duration_min": 60, "attendees": 6, "purpose": "scorecard and updates", "has_agenda": True, "produces_decisions": True},
        {"name": "Status update", "frequency": "weekly", "duration_min": 60, "attendees": 6, "purpose": "scorecard and updates", "has_agenda": False, "produces_decisions": False},
    ],
}


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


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
        die("top level must be a JSON object with 'team_size' and 'current_meetings'")
    return data


def design(data, team_override):
    meetings = data.get("current_meetings")
    if not isinstance(meetings, list) or not meetings:
        die("input has no 'current_meetings' list (need name, frequency, duration_min, attendees per meeting)")
    team = team_override if team_override is not None else data.get("team_size")
    if not num(team) or team <= 0:
        die("team size is required: set 'team_size' in the file or pass --team-size N (> 0)")
    f, rows, skipped = [], [], []
    total = 0.0
    for i, m in enumerate(meetings, 1):
        ok = (isinstance(m, dict) and m.get("name") and m.get("frequency") in FREQ
              and num(m.get("duration_min")) and m["duration_min"] > 0 and num(m.get("attendees")) and m["attendees"] > 0)
        if not ok:
            q = json.dumps(m)[:80]
            skipped.append(q)
            f.append({"rule": "unreadable-meeting", "quote": q, "threshold": f"needs name, frequency in {sorted(FREQ)}, duration_min > 0, attendees > 0",
                      "fix": f"meeting #{i}: complete those four fields; it was not counted"})
            continue
        name, dur, att = m["name"], m["duration_min"], m["attendees"]
        hrs = dur / 60 * FREQ[m["frequency"]] * att
        total += hrs
        purpose = (m.get("purpose") or "").strip().lower()
        rows.append({"name": name, "frequency": m["frequency"], "duration_min": dur, "attendees": att, "weekly_person_hours": round(hrs, 1), "purpose": purpose})
        q = f"{name}: {m['frequency']}, {dur:g} min, {att:g} people"
        if att > team:
            f.append({"rule": "attendees-exceed-team", "quote": f"{name}: {att:g} attendees vs team_size {team:g}", "threshold": "attendees <= team size",
                      "fix": f"correct attendees or team_size for '{name}'"})
        if m.get("has_agenda") is False:
            f.append({"rule": "no-agenda", "quote": q, "threshold": "recurring meetings have a written agenda",
                      "fix": f"attach a fixed agenda to '{name}' (e.g. the L10 segments) or cancel it"})
        if m.get("produces_decisions") is False and dur > 30:
            f.append({"rule": "no-decisions", "quote": q, "threshold": "> 30 min with no decisions (heuristic)",
                      "fix": f"replace '{name}' with a written update, or cut it to 30 min with one decision owner"})
        if dur > LONG_MIN and m["frequency"] in ("daily", "weekly"):
            f.append({"rule": "too-long", "quote": q, "threshold": f"recurring > {LONG_MIN} min (EOS L10 length)",
                      "fix": f"cut '{name}' to {LONG_MIN} min or split it into two meetings with separate purposes"})
    if not rows:
        die("no meeting could be read; each needs name, frequency, duration_min and attendees")
    per_person = total / team
    load = {"total_weekly_person_hours": round(total, 1), "hours_per_person_per_week": round(per_person, 1),
            "pct_of_40h_week": round(per_person / 40 * 100, 1), "heavy": per_person > HEAVY_HOURS}
    if load["heavy"]:
        worst = sorted(rows, key=lambda r: -r["weekly_person_hours"])[:2]
        f.append({"rule": "meeting-load", "quote": f"{per_person:.1f} hrs/person/week across {team:g} people", "threshold": f"> {HEAVY_HOURS} hrs/person/week (internal heuristic)",
                  "fix": f"cut {per_person - HEAVY_HOURS:.1f} hrs/person: start with " + " and ".join(f"'{w['name']}' ({w['weekly_person_hours']} person-hrs/wk)" for w in worst)})
    groups = {}
    for r in rows:
        if r["purpose"]:
            groups.setdefault(r["purpose"], []).append(r["name"])
    for p, names in groups.items():
        if len(names) > 1:
            f.append({"rule": "redundant", "quote": f"'{p}' covered by: {', '.join(names)}", "threshold": "one meeting per purpose",
                      "fix": f"merge {' + '.join(names)} into one meeting, or give each a distinct purpose"})
    blob = " ".join(r["name"].lower() + " " + r["purpose"] for r in rows)
    gaps = [k for k, words in CORE.items() if not any(w in blob for w in words)]
    for g in gaps:
        f.append({"rule": "missing-core-meeting", "quote": f"no meeting name or purpose mentions {g}", "threshold": "core OS component (EOS pulse)",
                  "fix": f"add the '{g}' item to an existing meeting or schedule it (see --template)"})
    order = ["meeting-load", "redundant", "missing-core-meeting", "no-decisions", "no-agenda", "too-long"]
    acts = []
    for rule in order:
        for x in f:
            if x["rule"] == rule and x["fix"] not in acts:
                acts.append(x["fix"])
                break
    return {"team_size": team, "meetings_read": len(rows), "meetings_skipped": skipped, "meetings": rows, "load": load,
            "findings": f, "next_actions": acts[:3]}


def template():
    return {"recommended_pulse": [dict(zip(("meeting", "frequency", "duration", "who", "purpose"), p)) for p in PULSE],
            "l10_agenda": [{"segment": s, "minutes": m} for s, m in L10]}


def text(res):
    ld = res["load"]
    L = [f"MEETING PULSE  read {res['meetings_read']} meeting(s), skipped {len(res['meetings_skipped'])}, team {res['team_size']:g}",
         f"Load: {ld['hours_per_person_per_week']} hrs/person/week ({ld['pct_of_40h_week']}% of a 40h week), {ld['total_weekly_person_hours']} person-hrs total", ""]
    for m in res["meetings"]:
        L.append(f"  {m['name'][:28]:<28} {m['frequency']:<10} {m['duration_min']:>4g}min x{m['attendees']:g}  {m['weekly_person_hours']:>5} hrs/wk")
    if res["findings"]:
        L += ["", "FINDINGS"]
        for x in res["findings"]:
            L += [f"  [{x['rule']}] {x['quote']}  ({x['threshold']})", f"      fix: {x['fix']}"]
    if res["next_actions"]:
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", f"FIX {len(res['findings'])} issue(s)" if res["findings"] else "PASS"]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Audit a meeting inventory from JSON. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("--input", "-i", help="JSON file ('-' for stdin) with 'team_size' and 'current_meetings' (name, frequency, duration_min, attendees, purpose, has_agenda, produces_decisions)")
    ap.add_argument("--team-size", type=int, help="company headcount (overrides the file's 'team_size')")
    ap.add_argument("--template", action="store_true", help="print the reference pulse and L10 agenda (no input needed)")
    ap.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA instead of a file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    as_json = a.format == "json" or a.json
    if a.template:
        t = template()
        if as_json:
            print(json.dumps(t, indent=2))
        else:
            print("REFERENCE PULSE (template, not an audit)")
            for p in t["recommended_pulse"]:
                print(f"  {p['meeting']:<20} {p['frequency']:<10} {p['duration']:<9} {p['who']:<18} {p['purpose']}")
            print("L10 AGENDA (90 min)")
            for s in t["l10_agenda"]:
                print(f"  {s['minutes']:>2} min  {s['segment']}")
            print("PASS")
        sys.exit(0)
    if a.demo:
        data = DEMO
    elif a.input:
        data = load(a.input)
    else:
        die("give --input FILE (or --demo for labelled sample data, --template for the reference pulse)")
    res = design(data, a.team_size)
    if a.demo:
        res["demo"] = True
    print(json.dumps(res, indent=2) if as_json else ("DEMO DATA\n" if a.demo else "") + text(res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
