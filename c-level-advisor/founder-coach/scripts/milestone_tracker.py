#!/usr/bin/env python3
"""Milestone Tracker - record founder development milestones and see what is left.

Milestones come from a fixed catalogue per category (delegation, leadership, succession, wellbeing,
self_awareness). `add` only accepts catalogue text (case-insensitive) so the percentages mean
something; free text needs --custom and is listed but never counted. Recording the same milestone
twice is a no-op. The catalogue is an internal checklist of this skill, not a published benchmark.

The store is a JSON file in the current directory (default ./founder_milestones.json), never in the
skill folder. Use --store to choose another.

Usage:
    python3 milestone_tracker.py add --category delegation --milestone "Hired first manager"
    python3 milestone_tracker.py list --category leadership
    python3 milestone_tracker.py progress --store assets/sample_store.json
    python3 milestone_tracker.py report --format json

Exit codes: add/list 0 on success. progress/report: 0 when every category has at least one
milestone, 1 when some category has none (the gaps are listed with the next milestone to take).
2 for an unreadable or malformed store, an unknown milestone, or a missing store.
"""

import argparse
import json
import os
import sys
from datetime import datetime

DEFAULT_STORE = "founder_milestones.json"

CATEGORIES = {
    "delegation": {
        "name": "Delegation Progress",
        "milestones": [
            "Identified 5 tasks to delegate",
            "Hired first manager",
            "3 tasks at delegation Level 3",
            "Written decision parameters for direct reports",
            "5+ tasks at Level 4-5",
            "Calendar shows < 15% execution time",
            "Team makes decisions without waiting for founder"
        ]
    },
    "leadership": {
        "name": "Leadership Evolution",
        "milestones": [
            "Transitioned from IC to Manager (teaching not doing)",
            "Hired 2+ managers you trust",
            "Leadership team can run company for 2 weeks",
            "Built institutional leadership systems",
            "Potential successor identified",
            "Can articulate leadership style and blind spots",
            "360 feedback shows improving leadership scores"
        ]
    },
    "succession": {
        "name": "Succession Readiness",
        "milestones": [
            "Level 0: Key knowledge documented",
            "Level 1: Processes written down",
            "Level 2: Someone can cover each key function for 2 weeks",
            "Level 3: Leadership team runs company for a quarter",
            "Level 4: Potential successor identified and developing"
        ]
    },
    "wellbeing": {
        "name": "Founder Wellbeing",
        "milestones": [
            "Established exercise routine (3+ days/week)",
            "Sleep consistently 7+ hours",
            "Joined founder peer group",
            "Started therapy or coaching",
            "Protected recovery time on calendar",
            "Took 5+ consecutive days off",
            "Work hours consistently under 55/week"
        ]
    },
    "self_awareness": {
        "name": "Self-Awareness Development",
        "milestones": [
            "Completed founder archetype assessment",
            "Identified top 3 blind spots",
            "Ran first 360 feedback",
            "Created evidence file (wins, mistakes, patterns)",
            "Active mitigation strategy for each blind spot",
            "Re-ran 360 showing improvement",
            "Modeling vulnerability with team"
        ]
    }
}


class BadInput(Exception):
    pass


def load_data(store_path, must_exist=True):
    if not os.path.exists(store_path):
        if must_exist:
            raise BadInput(f"no store at {store_path}; record a milestone first with the add command")
        return {"milestones": [], "next_id": 1}
    try:
        with open(store_path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise BadInput(f"cannot read store {store_path}: {e}")
    ok = isinstance(data, dict) and isinstance(data.get("milestones"), list) and \
        all(isinstance(m, dict) and m.get("category") in CATEGORIES and isinstance(m.get("milestone"), str)
            and isinstance(m.get("date_achieved"), str) for m in data["milestones"])
    if not ok:
        raise BadInput(f"{store_path} is not a milestone store (need a JSON object with a \"milestones\" list of "
                       "{category, milestone, date_achieved} entries using known categories)")
    data.setdefault("next_id", max([m.get("id", 0) for m in data["milestones"]] + [0]) + 1)
    return data


def save_data(data, store_path):
    try:
        with open(store_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError as e:
        raise BadInput(f"cannot write store {store_path}: {e.strerror or e}")


def catalogue_match(category, text):
    for ms in CATEGORIES[category]["milestones"]:
        if ms.lower() == text.strip().lower():
            return ms
    return None


def add_milestone(data, category, text, notes="", custom=False):
    canon = catalogue_match(category, text)
    if canon is None and not custom:
        options = "; ".join(CATEGORIES[category]["milestones"])
        raise BadInput(f"'{text}' is not a {category} milestone. Use one of: {options} "
                       "(or pass --custom to record free text that is not counted)")
    name = canon or text.strip()
    for m in data["milestones"]:
        if m["category"] == category and m["milestone"].lower() == name.lower():
            return m, False
    m = {"id": data["next_id"], "category": category, "milestone": name, "counted": canon is not None,
         "date_achieved": datetime.now().strftime("%Y-%m-%d"), "notes": notes}
    data["milestones"].append(m)
    data["next_id"] += 1
    return m, True


def calculate_progress(data):
    progress = {}
    for key, info in CATEGORIES.items():
        done = {m["milestone"].lower() for m in data["milestones"] if m["category"] == key}
        remaining = [ms for ms in info["milestones"] if ms.lower() not in done]
        total = len(info["milestones"])
        achieved = total - len(remaining)
        progress[key] = {"name": info["name"], "achieved": achieved, "total_milestones": total,
                         "percentage": round(achieved / total * 100), "remaining": remaining}
    return progress


def generate_report(data):
    progress = calculate_progress(data)
    total = sum(p["total_milestones"] for p in progress.values())
    got = sum(p["achieved"] for p in progress.values())
    recent = sorted(data["milestones"], key=lambda m: (m["date_achieved"], m.get("id", 0)), reverse=True)[:5]
    gaps = [p for p in progress.values() if p["achieved"] == 0]
    custom = [m for m in data["milestones"] if m.get("counted") is False or
              catalogue_match(m["category"], m["milestone"]) is None]
    findings = [{"category": CATEGORIES[m["category"]]["name"],
                 "input": f"\"{m['milestone']}\" is recorded but is not a catalogue milestone, so it is not counted",
                 "fix": f"Replace it with the catalogue milestone it matches, or pick the next one: "
                        f"{next(iter(progress[m['category']]['remaining']), 'none left')}"} for m in custom]
    seen = set()
    for m in data["milestones"]:
        k = (m["category"], m["milestone"].strip().lower())
        if k in seen:
            findings.append({"category": CATEGORIES[m["category"]]["name"],
                             "input": f"\"{m['milestone']}\" is recorded more than once",
                             "fix": "Delete the duplicate entry from the store; it counts once"})
        seen.add(k)
    not_started = [p["name"] for p in gaps]
    ordered = sorted(progress.values(), key=lambda p: p["percentage"])
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "not_started": not_started,
        "read": {"milestones_in_store": len(data["milestones"]), "counted_milestones": got,
                 "catalogue_size": total, "custom_not_counted": len(custom)},
        "overall": f"{got}/{total}",
        "category_progress": progress,
        "recent": [{"milestone": m["milestone"], "category": m["category"], "date": m["date_achieved"]}
                   for m in recent],
        "findings": findings,
        "next_actions": [p["remaining"][0] for p in ordered if p["remaining"]][:3],
    }


def bar(pct):
    n = int(pct / 5)
    return "#" * n + "." * (20 - n)


def render_progress(progress):
    L = []
    for p in progress.values():
        L.append(f"{p['name']:<30s} [{bar(p['percentage'])}] {p['achieved']}/{p['total_milestones']}")
        if p["remaining"]:
            L.append(f"    Next: {p['remaining'][0]}")
    return "\n".join(L)


def render_report(r):
    L = [f"Verdict: {r['verdict']}", "",
         f"Read: {r['read']['milestones_in_store']} milestones in store, {r['read']['counted_milestones']} "
         f"counted of {r['read']['catalogue_size']} in the catalogue"
         + (f"; {r['read']['custom_not_counted']} custom not counted" if r["read"]["custom_not_counted"] else ""),
         "", render_progress(r["category_progress"])]
    if r.get("not_started"):
        L += ["", "Not started yet (not a defect): " + ", ".join(r["not_started"])]
    if r["findings"]:
        L += ["", "## Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. {f['category']}: {f['input']}", f"   Fix: {f['fix']}"]
    if r["recent"]:
        L += ["", "Recent:"] + [f"- [{a['date']}] {a['category']}: {a['milestone']}" for a in r["recent"]]
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", f"Verdict: {r['verdict']}"]
    return "\n".join(L)


class _OneLine(argparse.ArgumentParser):
    def error(self, message):
        print(f"BLOCKED: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    parser = _OneLine(description="Track founder development milestones")
    sub = parser.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("--store", default=DEFAULT_STORE, help="JSON store (default ./founder_milestones.json)")
        sp.add_argument("--format", choices=["text", "json"], default="text")
        sp.add_argument("--json", action="store_true", help="Alias for --format json")

    ap = sub.add_parser("add", help="Record a milestone achievement")
    ap.add_argument("--category", required=True, choices=list(CATEGORIES))
    ap.add_argument("--milestone", required=True, help="Catalogue milestone text")
    ap.add_argument("--notes", default="")
    ap.add_argument("--custom", action="store_true", help="Record free text that is not in the catalogue (not counted)")
    common(ap)
    lp = sub.add_parser("list", help="List recorded milestones")
    lp.add_argument("--category", choices=list(CATEGORIES))
    common(lp)
    common(sub.add_parser("progress", help="Progress per category"))
    common(sub.add_parser("report", help="Full report"))
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(2)
    as_json = args.json or args.format == "json"
    try:
        data = load_data(args.store, must_exist=args.command != "add")
        if args.command == "add":
            m, created = add_milestone(data, args.category, args.milestone, args.notes, args.custom)
            if created:
                save_data(data, args.store)
            if as_json:
                print(json.dumps({"verdict": "PASS", "created": created, "milestone": m}, indent=2))
            else:
                print(f"Verdict: PASS\n" + (f"Milestone #{m['id']} recorded: {m['milestone']}" if created
                      else f"Already recorded as #{m['id']} on {m['date_achieved']}: {m['milestone']}"))
            sys.exit(0)
        if args.command == "list":
            ms = [m for m in data["milestones"] if not args.category or m["category"] == args.category]
            if as_json:
                print(json.dumps({"verdict": "PASS", "milestones": ms}, indent=2))
            else:
                print(f"Verdict: PASS ({len(ms)} milestones)")
                for m in ms:
                    print(f"[{m['date_achieved']}] #{m.get('id', '?')} {m['category']}: {m['milestone']}")
            sys.exit(0)
        report = generate_report(data)
        if args.command == "progress":
            report = {k: report[k] for k in ("verdict", "read", "overall", "category_progress", "not_started", "findings", "next_actions")}
            if as_json:
                print(json.dumps(report, indent=2))
            else:
                print(f"Verdict: {report['verdict']}\n\n{render_progress(report['category_progress'])}\n\n"
                      f"Verdict: {report['verdict']}")
        elif as_json:
            print(json.dumps(report, indent=2))
        else:
            print(render_report(report))
        sys.exit(1 if report["findings"] else 0)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
