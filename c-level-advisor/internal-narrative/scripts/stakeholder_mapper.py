#!/usr/bin/env python3
"""Stakeholder Mapper - influence/interest map with communication-gap findings.

Keeps a small JSON store (default ./stakeholder_data.json in the current directory).
Commands: add, contact (record a communication), list, matrix, report.
`report` is the checker: it flags stakeholders never contacted, overdue against their own
frequency, or on a frequency slower than their quadrant calls for (internal heuristic).

Exit codes: 0 done / no findings, 1 report has findings, 2 unusable input (corrupt or
wrong-shape store, empty store for list/matrix/report, unknown name, duplicate name, bad date).

Usage:
    python3 stakeholder_mapper.py add --name "Board" --influence high --interest high --frequency monthly
    python3 stakeholder_mapper.py contact --name "Board" --date 2026-11-20
    python3 stakeholder_mapper.py report --today 2026-12-03 --format json
"""

import argparse
import json
import os
import sys
from datetime import date, datetime

DEFAULT_STORE = "stakeholder_data.json"
LEVELS = {"low": 1, "medium": 2, "high": 3}
FREQ_DAYS = {"weekly": 7, "bi-weekly": 14, "monthly": 31, "quarterly": 92, "annually": 366}

# Slowest sensible cadence per quadrant, in days. Internal heuristic, not an external benchmark.
QUADRANTS = {
    "manage_closely": {"label": "High Influence / High Interest", "max_days": 31, "advice": "monthly or faster",
                       "strategy": "Manage closely: regular, detailed, two-way communication"},
    "keep_satisfied": {"label": "High Influence / Low Interest", "max_days": 92, "advice": "quarterly or faster",
                       "strategy": "Keep satisfied: short executive summaries on decisions in their domain"},
    "keep_informed": {"label": "Low Influence / High Interest", "max_days": 31, "advice": "monthly or faster",
                      "strategy": "Keep informed: scalable updates, invite feedback"},
    "monitor": {"label": "Low Influence / Low Interest", "max_days": 366, "advice": "annually or faster",
                "strategy": "Monitor: include in broad communications, reassess position"},
}


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def parse_date(s, what):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        die(f"{what} must be YYYY-MM-DD, got {s!r}")


def quadrant(influence, interest):
    hi_inf, hi_int = LEVELS[influence] >= 2, LEVELS[interest] >= 2  # medium counts as high
    return {(True, True): "manage_closely", (True, False): "keep_satisfied",
            (False, True): "keep_informed", (False, False): "monitor"}[(hi_inf, hi_int)]


def load(path, must_have=False):
    if not os.path.exists(path):
        if must_have:
            die(f"store not found: {path} (run `add` first or pass --store)")
        return {"stakeholders": [], "next_id": 1}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        die(f"cannot read store {path}: {exc.__class__.__name__}")
    ok = isinstance(data, dict) and isinstance(data.get("stakeholders"), list) and all(
        isinstance(s, dict) and s.get("name") and s.get("influence") in LEVELS and s.get("interest") in LEVELS
        and s.get("frequency") in FREQ_DAYS for s in data["stakeholders"])
    if not ok:
        die(f"{path} is not a stakeholder store (need stakeholders[] with name, influence, interest, frequency)")
    data.setdefault("next_id", len(data["stakeholders"]) + 1)
    if must_have and not data["stakeholders"]:
        die(f"{path} has no stakeholders")
    return data


def save(data, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def find(data, name):
    for s in data["stakeholders"]:
        if s["name"].lower() == name.lower():
            return s
    return None


def findings_for(data, today):
    out = []
    for s in sorted(data["stakeholders"], key=lambda x: -LEVELS[x["influence"]]):
        q = QUADRANTS[quadrant(s["influence"], s["interest"])]
        last = s.get("last_communication")
        if not last:
            out.append({"stakeholder": s["name"], "kind": "never-contacted",
                        "evidence": f"{s['name']} ({s['influence']} influence) has no recorded communication",
                        "rule": f"planned cadence is {s['frequency']}",
                        "fix": f"Send the first update now, then record it: stakeholder_mapper.py contact --name \"{s['name']}\""})
        else:
            age = (today - parse_date(last, "last_communication")).days
            limit = FREQ_DAYS[s["frequency"]]
            if age > limit:
                out.append({"stakeholder": s["name"], "kind": "overdue",
                            "evidence": f"last contact {last}, {age} days before {today}",
                            "rule": f"{s['frequency']} cadence allows {limit} days",
                            "fix": f"Contact {s['name']} this week, then record it with the contact command"})
        if FREQ_DAYS[s["frequency"]] > q["max_days"]:
            out.append({"stakeholder": s["name"], "kind": "cadence-too-slow",
                        "evidence": f"{s['influence']} influence / {s['interest']} interest, cadence {s['frequency']}",
                        "rule": f"{q['label']} calls for {q['advice']} (internal heuristic)",
                        "fix": f"Change {s['name']} to a faster cadence ({q['advice']}), e.g. re-run add with --frequency "
                               f"{'monthly' if q['max_days'] == 31 else 'quarterly'}"})
    return out


def table(data):
    return [f"  #{s['id']} {s['name']:<25s} inf:{s['influence']:<6s} int:{s['interest']:<6s} {s['frequency']:<10s} "
            f"{QUADRANTS[quadrant(s['influence'], s['interest'])]['label']}" for s in data["stakeholders"]]


def matrix(data):
    m = {q: [] for q in QUADRANTS}
    for s in data["stakeholders"]:
        m[quadrant(s["influence"], s["interest"])].append(s["name"])
    return m


def main():
    ap = argparse.ArgumentParser(description="Map stakeholders by influence and interest")
    sub = ap.add_subparsers(dest="command")

    def common(p):
        p.add_argument("--store", default=DEFAULT_STORE, help=f"JSON store (default ./{DEFAULT_STORE})")
        p.add_argument("--format", choices=["text", "json"], default="text")
        p.add_argument("--json", action="store_true", help="alias for --format json")

    p = sub.add_parser("add", help="add a stakeholder"); common(p)
    p.add_argument("--name", required=True)
    p.add_argument("--influence", required=True, choices=list(LEVELS))
    p.add_argument("--interest", required=True, choices=list(LEVELS))
    p.add_argument("--frequency", default="monthly", choices=list(FREQ_DAYS))
    p.add_argument("--role", default="")
    p.add_argument("--notes", default="")
    p = sub.add_parser("contact", help="record a communication"); common(p)
    p.add_argument("--name", required=True)
    p.add_argument("--date", help="YYYY-MM-DD (default today)")
    p = sub.add_parser("list", help="list stakeholders"); common(p)
    p = sub.add_parser("matrix", help="influence/interest matrix"); common(p)
    p = sub.add_parser("report", help="communication-gap report"); common(p)
    p.add_argument("--today", help="YYYY-MM-DD reference date (default today)")

    args = ap.parse_args()
    if not args.command:
        ap.print_help()
        sys.exit(2)
    fmt = "json" if args.json else args.format

    if args.command == "add":
        data = load(args.store)
        if not args.name.strip():
            die("name is empty")
        if find(data, args.name):
            die(f"{args.name!r} already exists; names must be unique")
        q = quadrant(args.influence, args.interest)
        s = {"id": data["next_id"], "name": args.name.strip(), "role": args.role, "influence": args.influence,
             "interest": args.interest, "frequency": args.frequency, "quadrant": q,
             "quadrant_label": QUADRANTS[q]["label"], "strategy": QUADRANTS[q]["strategy"], "notes": args.notes,
             "last_communication": None}
        data["stakeholders"].append(s)
        data["next_id"] += 1
        save(data, args.store)
        print(json.dumps(s, indent=2) if fmt == "json" else f"OK: #{s['id']} {s['name']} -> {s['quadrant_label']} (saved to {args.store})")
        return

    data = load(args.store, must_have=True)

    if args.command == "contact":
        s = find(data, args.name)
        if not s:
            die(f"no stakeholder named {args.name!r}")
        d = parse_date(args.date, "--date") if args.date else date.today()
        s["last_communication"] = d.isoformat()
        save(data, args.store)
        print(json.dumps(s, indent=2) if fmt == "json" else f"OK: {s['name']} last contacted {s['last_communication']}")
    elif args.command == "list":
        if fmt == "json":
            print(json.dumps(data["stakeholders"], indent=2))
        else:
            print(f"Read {len(data['stakeholders'])} stakeholders from {args.store}")
            print("\n".join(table(data)))
    elif args.command == "matrix":
        m = matrix(data)
        if fmt == "json":
            print(json.dumps(m, indent=2))
        else:
            for q, names in m.items():
                print(f"{QUADRANTS[q]['label']}: {', '.join(names) or '-'}")
    else:
        today = parse_date(args.today, "--today") if args.today else date.today()
        fs = findings_for(data, today)
        verdict = f"FIX {len(fs)} issue{'s' if len(fs) != 1 else ''}" if fs else \
            f"PASS: {len(data['stakeholders'])} stakeholders, no communication gaps as of {today}"
        res = {"verdict": verdict, "as_of": today.isoformat(), "stakeholders_read": len(data["stakeholders"]),
               "matrix": matrix(data), "findings": fs, "next_actions": [f["fix"] for f in fs[:3]]}
        if fmt == "json":
            print(json.dumps(res, indent=2))
        else:
            print(f"STAKEHOLDER REPORT as of {today}: read {res['stakeholders_read']} stakeholders from {args.store}")
            for q, names in res["matrix"].items():
                print(f"  {QUADRANTS[q]['label']}: {', '.join(names) or '-'}")
            for n, f in enumerate(fs, 1):
                print(f"{n}. [{f['kind']}] {f['stakeholder']}: {f['evidence']}\n   rule: {f['rule']}\n   fix: {f['fix']}")
            if fs:
                print("NEXT ACTIONS")
                for k, a in enumerate(res["next_actions"], 1):
                    print(f"  {k}. {a}")
            print(verdict)
        sys.exit(1 if fs else 0)


if __name__ == "__main__":
    main()
