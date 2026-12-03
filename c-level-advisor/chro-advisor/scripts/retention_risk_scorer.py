#!/usr/bin/env python3
"""Retention risk scorer: sums six 1-3 factor ratings per employee.

Bands come from SKILL.md (internal heuristic, not a validated model): total 6-8 low,
9-13 medium, 14-18 high. An employee with a missing or out-of-range factor is NOT scored.
Exit codes: 0 no medium/high risk and nothing unscored, 1 findings, 2 unusable input.
"""
import sys

from chro_io import Unusable, build_parser, emit, load_json, run

FACTORS = {
    "comp_competitiveness": "1 above P50, 2 at P50, 3 below P50",
    "manager_relationship": "1 strong trust, 2 adequate, 3 friction or distrust",
    "career_growth": "1 clear path, 2 slow, 3 no visible path",
    "engagement": "1 advocate, 2 neutral, 3 disengaged",
    "tenure_risk": "1 under 1yr or over 3yr, 2 1-2yr, 3 18-24 months (cliff)",
    "external_demand": "1 low demand, 2 moderate, 3 hot market",
}
FIX = {
    "comp_competitiveness": "run a comp review against P50 for the role and level; propose a base or equity adjustment",
    "manager_relationship": "hold a skip-level conversation this cycle",
    "career_growth": "write down the next level's criteria and a 6-month path with the manager",
    "engagement": "ask what would change the answer in a 1:1; assign a stretch project",
    "tenure_risk": "schedule an equity refresh or role-scope conversation before the 24-month mark",
    "external_demand": "pre-empt with a retention conversation; market value is the part you cannot change",
}
DEADLINE = {"high": "within 7 days", "medium": "within 30 days"}


def level(total):
    return "low" if total <= 8 else "medium" if total <= 13 else "high"


def analyse(data):
    emps = data["employees"]
    if not isinstance(emps, list):
        raise Unusable("'employees' must be a list")
    scored, unscored, findings = [], [], []
    for i, e in enumerate(emps, 1):
        if not isinstance(e, dict):
            unscored.append({"employee": f"#{i}", "problem": "entry is not an object"})
            findings.append({"rule": "unscored employee", "employee": f"#{i}", "quote": repr(e)[:60],
                             "fix": "replace with an object holding name and six 1-3 factor ratings"})
            continue
        name = e.get("name") or f"#{i}"
        bad = []
        for f in FACTORS:
            v = e.get(f)
            if isinstance(v, bool) or v not in (1, 2, 3):
                bad.append(f"{f}={v!r}")
        if bad:
            unscored.append({"employee": name, "problem": "missing or not 1-3: " + ", ".join(bad)})
            findings.append({
                "rule": "unscored employee", "employee": name,
                "quote": ", ".join(bad),
                "fix": "rate every factor 1-3 (" + "; ".join(f"{k}: {v}" for k, v in FACTORS.items()) + "); no default is assumed",
            })
            continue
        total = sum(e[f] for f in FACTORS)
        top = [f for f in FACTORS if e[f] == 3]
        lvl = level(total)
        row = {"name": name, "role": e.get("role", ""), "department": e.get("department", ""),
               "manager": e.get("manager", ""), "key_person": bool(e.get("key_person")),
               "score": total, "level": lvl, "factors_at_3": top}
        scored.append(row)
        if lvl != "low":
            fixes = [f"{f}: {FIX[f]}" for f in top] or ["no factor at 3; address the highest-rated factors in a 1:1"]
            findings.append({
                "rule": f"{lvl} retention risk (sum {total}/18; band 9-13 medium, 14-18 high; internal heuristic)",
                "employee": name, "quote": ", ".join(f"{f}={e[f]}" for f in FACTORS),
                "fix": f"act {DEADLINE[lvl]}" + (" with CEO involvement" if lvl == "high" and row["key_person"] else "")
                       + ": " + "; ".join(fixes[:2]),
            })
    mgr = {}
    dept = {}
    for e in emps:
        if isinstance(e, dict) and e.get("manager_relationship") == 3 and e.get("manager"):
            mgr.setdefault(e["manager"], []).append(e.get("name", "?"))
    for m, names in mgr.items():
        if len(names) >= 2:
            findings.append({"rule": "same manager rated friction (3) by 2+ reports (heuristic)",
                             "employee": m, "quote": ", ".join(names),
                             "fix": f"review {m}'s management with their skip-level before more reports leave"})
    for r in scored:
        d = dept.setdefault(r["department"] or "(none)", [0, 0])
        d[0] += 1
        d[1] += r["level"] == "high"
    for d, (n, h) in dept.items():
        if h >= 2:
            findings.append({"rule": "2+ high-risk employees in one department (heuristic)", "employee": d,
                             "quote": f"{h} of {n} scored employees high", "fix": f"run a {d} retention review this month"})
    order = {"high": 0, "medium": 1, "low": 2}
    scored.sort(key=lambda r: (order[r["level"]], -r["score"]))
    n_hi = sum(r["level"] == "high" for r in scored)
    n_med = sum(r["level"] == "medium" for r in scored)
    actions = [f"{r['name']}: {DEADLINE[r['level']]}" for r in scored if r["level"] != "low"][:3]
    if unscored and not actions:
        actions = ["complete the missing factor ratings, then re-run"]
    verdict = ("PASS: no medium or high retention risk" if not findings
               else f"FIX {len(findings)} issues: {n_hi} high, {n_med} medium, {len(unscored)} unscored")
    return {"verdict": verdict, "read": {"employees": len(emps), "scored": len(scored), "unscored": unscored},
            "scores": scored, "findings": findings, "next_actions": actions}


def text(r):
    out = [r["verdict"], f"Read {r['read']['employees']} employees, scored {r['read']['scored']}.", ""]
    for s in r["scores"]:
        out.append(f"  {s['name']:<18} {s['score']:>2}/18 {s['level']:<6}{' *' if s['key_person'] else ''}")
    for f in r["findings"]:
        out += ["", f"- {f['employee']}: {f['rule']}", f"    input: {f['quote']}", f"    fix:   {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append("* = key person")
    return "\n".join(out)


def main():
    p = build_parser("Score employee retention risk from a JSON file.", "JSON file with an 'employees' list")
    args = p.parse_args(sys.argv[1:])
    return emit(args, (res := analyse(load_json(args, "employees"))), text(res))


if __name__ == "__main__":
    run(main)
