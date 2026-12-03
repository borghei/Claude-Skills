#!/usr/bin/env python3
"""Resource Allocator - allocation per person and project, over- and under-allocation.

Reads allocation rows (person, project, allocation_pct) and reports who is over 100%,
who is under 50%, who is split across many projects, and FTE per project. Every finding
quotes the person's rows and names the allocation to move.

Usage:
    python3 resource_allocator.py --resources resources.json [--format text|json]
    python3 resource_allocator.py --example

Exit codes: 0 nothing to act on, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from collections import OrderedDict

UNDER_PCT = 50        # heuristic: below 50% total is flagged as under-used
# Heuristic, not a benchmark: effective-capacity haircut for splitting one person across projects.
SWITCH_PENALTY = {2: 10, 3: 20}
SWITCH_PENALTY_4_PLUS = 40
SWITCH_FLAG_PROJECTS = 3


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


def penalty(n: int) -> int:
    return SWITCH_PENALTY_4_PLUS if n >= 4 else SWITCH_PENALTY.get(n, 0)


def analyze_resources(data: dict) -> dict:
    rows = data.get("allocations")
    if not isinstance(rows, list) or not rows:
        fail("'allocations' must be a non-empty list (run --example for the format)")
    people = OrderedDict()
    projects = OrderedDict()
    no_role = 0
    for i, a in enumerate(rows):
        where = f"allocations[{i}]"
        if not isinstance(a, dict):
            fail(f"{where}: must be an object")
        for k in ("person", "project"):
            if not isinstance(a.get(k), str) or not a[k].strip():
                fail(f"{where}: missing '{k}'")
        pct = a.get("allocation_pct")
        if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 < pct <= 100:
            fail(f"{where} ({a['person']} / {a['project']}): allocation_pct {pct!r} must be a number above 0 and at most 100")
        role = a.get("role")
        if not role:
            no_role += 1
            role = "(role not given)"
        row = {"project": a["project"], "allocation_pct": pct, "role": role}
        people.setdefault(a["person"], []).append(row)
        projects.setdefault(a["project"], []).append({"person": a["person"], "pct": pct, "role": role})

    plist, findings = [], []
    for person, allocs in people.items():
        total = sum(x["allocation_pct"] for x in allocs)
        n = len(allocs)
        status = "Over-Allocated" if total > 100 else "Under-Utilized" if total < UNDER_PCT else "Balanced"
        pen = penalty(n)
        plist.append({"person": person, "total_allocation_pct": total, "effective_capacity_pct": max(0, min(total, 100) - pen),
                      "project_count": n, "context_switching_penalty_pct": pen, "status": status, "allocations": allocs})
        rows_txt = ", ".join(f"{x['project']} {x['allocation_pct']:g}%" for x in allocs)
        if total > 100:
            excess = total - 100
            cand = sorted(allocs, key=lambda x: x["allocation_pct"])
            pick = next((x for x in cand if x["allocation_pct"] >= excess), None)
            if pick:
                fix = f"Release {excess:g} points: drop {person} from {pick['project']} ({pick['allocation_pct']:g}%) or cut it to {pick['allocation_pct'] - excess:g}%."
            else:
                fix = f"Release {excess:g} points by moving {person} off {cand[0]['project']} ({cand[0]['allocation_pct']:g}%) and trimming the next-smallest row."
            findings.append({"severity": 0, "rule": "over-allocated", "quote": f"{person}: {rows_txt} = {total:g}%",
                             "message": f"{person} is allocated {total:g}% (limit 100%).", "fix": fix})
        elif total < UNDER_PCT:
            gaps = sorted(projects, key=lambda p: -sum(r["pct"] for r in projects[p]))
            findings.append({"severity": 2, "rule": "under-utilized", "quote": f"{person}: {rows_txt} = {total:g}%",
                             "message": f"{person} is allocated {total:g}% (flag threshold {UNDER_PCT}%, internal heuristic).",
                             "fix": f"Give {person} {UNDER_PCT - total:g}+ more points on the project that needs it most (largest today: {gaps[0]}), or release the capacity to the portfolio."})
        if n >= SWITCH_FLAG_PROJECTS:
            findings.append({"severity": 1, "rule": "context-switching", "quote": f"{person}: {n} projects ({rows_txt})",
                             "message": f"{person} is split across {n} projects; planning heuristic cuts effective capacity by {pen} points.",
                             "fix": f"Consolidate {person} to at most 2 projects: keep {max(allocs, key=lambda x: x['allocation_pct'])['project']} and move the others to someone else."})
    plist.sort(key=lambda x: -x["total_allocation_pct"])
    prj = [{"project": p, "total_fte": round(sum(r["pct"] for r in rs) / 100, 2), "headcount": len(rs),
            "roles": sorted({r["role"] for r in rs}), "team": rs} for p, rs in projects.items()]
    prj.sort(key=lambda x: -x["total_fte"])
    n_people = len(plist)
    findings.sort(key=lambda f: f["severity"])
    for f in findings:
        del f["severity"]
    return {
        "program": data.get("program") or "(not named)",
        "read": {"allocation_rows": len(rows), "people": n_people, "projects": len(prj), "rows_without_role": no_role},
        "summary": {
            "total_fte": round(sum(p["total_allocation_pct"] for p in plist) / 100, 2),
            "avg_utilization_pct": round(sum(min(100, p["total_allocation_pct"]) for p in plist) / n_people, 1),
            "avg_demand_pct": round(sum(p["total_allocation_pct"] for p in plist) / n_people, 1),
            "over_allocated_count": sum(1 for p in plist if p["status"] == "Over-Allocated"),
            "under_utilized_count": sum(1 for p in plist if p["status"] == "Under-Utilized"),
        },
        "people": plist, "projects": prj, "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
    }


def print_report(r: dict) -> None:
    s, rd = r["summary"], r["read"]
    print(f"Resource Allocation: {r['program']}")
    print(f"Read {rd['allocation_rows']} rows: {rd['people']} people, {rd['projects']} projects"
          + (f" ({rd['rows_without_role']} without a role)" if rd["rows_without_role"] else ""))
    print(f"Total {s['total_fte']} FTE | utilization (capped at 100% each) {s['avg_utilization_pct']:.0f}% | demand {s['avg_demand_pct']:.0f}%")
    print(f"\n  {'Person':<20} {'Total':>6} {'Effective':>10} {'Projects':>9}  Status")
    for p in r["people"]:
        print(f"  {p['person']:<20} {p['total_allocation_pct']:>5g}% {p['effective_capacity_pct']:>9g}% {p['project_count']:>9}  {p['status']}")
    print("\n  Project staffing:")
    for pr in r["projects"]:
        print(f"    {pr['project']}: {pr['total_fte']:.2f} FTE, {pr['headcount']} people")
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
    "allocations": [
        {"person": "Alice Chen", "project": "API Migration", "allocation_pct": 80, "role": "Tech Lead"},
        {"person": "Alice Chen", "project": "Frontend Rebuild", "allocation_pct": 20, "role": "Advisor"},
        {"person": "Bob Martinez", "project": "Frontend Rebuild", "allocation_pct": 100, "role": "Engineer"},
        {"person": "Carol Davis", "project": "API Migration", "allocation_pct": 50, "role": "Engineer"},
        {"person": "Carol Davis", "project": "Analytics Platform", "allocation_pct": 50, "role": "Engineer"},
    ],
}


def main():
    p = argparse.ArgumentParser(description="Allocation per person and project. Exit 0 clean, 1 findings, 2 bad input.")
    p.add_argument("--resources", help="Path to resource allocation JSON file")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    p.add_argument("--example", action="store_true", help="Print an input template and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return
    if not a.resources:
        p.error("--resources is required (use --example to see the expected format)")
    result = analyze_resources(load_data(a.resources))
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
