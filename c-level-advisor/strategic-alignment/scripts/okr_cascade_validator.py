#!/usr/bin/env python3
"""OKR Cascade Validator - check that team OKRs connect to company OKRs.

Finds orphan team OKRs (no parent, or a parent that matches no company OKR), company OKRs
with no team support, and likely conflicts between teams that share a parent.

Input (company OKRs and team OKRs, both required and non-empty):
    CSV:    --company-okrs company.csv   columns: id, objective   (or: okr)
            --team-okrs team.csv         columns: team, objective, parent   (parent = company
                                         objective text or its id)
    Inline: --company "Reach 5M ARR by Q4" --team "Sales:Close 50 new logos:Reach 5M ARR by Q4"
            (team format team:objective:parent; the parent may itself contain colons)

Parents match a company objective or id ignoring case and extra spaces. A near-miss is
reported with the closest company OKR as the fix.

The conflict check is a keyword heuristic (internal, not a benchmark): it flags two teams under
one parent when one objective uses growth/speed/cost-cut words and the other quality/security/
investment words. Treat each hit as a question to ask the two teams, not a verdict.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing file, empty, no rows).
"""

import argparse
import csv
import difflib
import json
import re
import sys
from datetime import datetime

CONFLICT_PAIRS = [
    (["new logos", "new customers", "acquisition", "volume"], ["nps", "retention", "satisfaction", "quality"]),
    (["ship fast", "velocity", "speed", "launch"], ["security", "compliance", "audit", "quality"]),
    (["reduce cost", "efficiency", "cut", "savings"], ["hire", "invest", "expand", "grow"]),
]


class Unusable(Exception):
    pass


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip()).casefold()


def has(text, words):
    return [w for w in words if re.search(r"\b" + re.escape(w.lower()) + r"\b", text)]


def load_csv(path, kind):
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise Unusable(f"cannot read {path}: {e}")
    out, skipped = [], 0
    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        obj = r.get("objective") or r.get("okr") or ""
        if not obj:
            skipped += 1
            continue
        if kind == "company":
            out.append({"id": r.get("id") or f"C{len(out)+1}", "objective": obj})
        else:
            out.append({"team": r.get("team") or "Unknown", "objective": obj,
                        "parent": r.get("parent") or r.get("company_okr") or ""})
    if not out:
        raise Unusable(f"{path}: no {kind} OKR rows with an 'objective' column")
    return out, skipped


def validate(company, team):
    by_key = {}
    for c in company:
        by_key[norm(c["objective"])] = c
        by_key[norm(c["id"])] = c
    orphans, connected = [], []
    for t in team:
        c = by_key.get(norm(t["parent"]))
        if c:
            connected.append({**t, "company": c["objective"]})
            continue
        if not t["parent"]:
            fix = (f"Set parent to the closest company OKR, e.g. "
                   f"'{(difflib.get_close_matches(t['objective'], [x['objective'] for x in company], 1, 0.0) or [company[0]['objective']])[0]}', or cut this goal")
            issue = "no parent given"
        else:
            m = difflib.get_close_matches(t["parent"], [x["objective"] for x in company], 1, 0.5)
            fix = (f"Change parent to '{m[0]}'" if m else
                   "Pick one of: " + "; ".join(f"'{x['objective']}'" for x in company[:3]) + ", or cut this goal")
            issue = f"parent '{t['parent']}' matches no company OKR"
        orphans.append({"team": t["team"], "objective": t["objective"], "stated_parent": t["parent"] or None,
                        "issue": issue, "fix": fix})

    coverage = []
    for c in company:
        sup = [t["team"] for t in connected if t["company"] == c["objective"]]
        coverage.append({"company_okr": c["objective"], "supporting_teams": sup, "support_count": len(sup),
                         "gap": not sup,
                         "fix": None if sup else f"Assign a team to own a key result under '{c['objective']}', or drop that company OKR"})
    gaps = [c for c in coverage if c["gap"]]

    conflicts = []
    groups = {}
    for t in connected:
        groups.setdefault(t["company"], []).append(t)
    for parent, ts in groups.items():
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                a, b = ts[i]["objective"].lower(), ts[j]["objective"].lower()
                for sa, sb in CONFLICT_PAIRS:
                    x1, y1, x2, y2 = has(a, sa), has(a, sb), has(b, sa), has(b, sb)
                    hit = (x1 and y2) or (y1 and x2)
                    if hit:
                        w1, w2 = (x1 or y1)[0], (y2 if x1 else x2)[0]
                        conflicts.append({
                            "parent_okr": parent, "team_1": ts[i]["team"], "objective_1": ts[i]["objective"],
                            "team_2": ts[j]["team"], "objective_2": ts[j]["objective"],
                            "signals": [w1, w2],
                            "fix": (f"Add one shared key result under '{parent}' that both {ts[i]['team']} and "
                                    f"{ts[j]['team']} own, balancing '{w1}' against '{w2}' (for example a floor on {w2} while {w1} grows)")})
                        break

    n = len(team)
    score = max(0.0, min(10.0, 10 - 1.5 * len(orphans) - 2 * len(gaps) - 1 * len(conflicts)))
    findings = len(orphans) + len(gaps) + len(conflicts)
    actions = []
    if orphans:
        actions.append(f"Reparent or cut {len(orphans)} orphan OKR(s), starting with {orphans[0]['team']}: {orphans[0]['fix']}")
    if gaps:
        actions.append(f"Cover {len(gaps)} unsupported company OKR(s), starting with: {gaps[0]['fix']}")
    if conflicts:
        actions.append(f"Resolve {len(conflicts)} possible conflict(s), starting with: {conflicts[0]['fix']}")
    return {
        "verdict": "PASS: cascade has no orphans, gaps or conflicts" if not findings else f"FIX {findings} issue(s)",
        "validation_date": datetime.now().strftime("%Y-%m-%d"),
        "read": {"company_okrs": len(company), "team_okrs": n},
        "cascade_score": round(score, 1),
        "score_basis": "internal heuristic: 10 - 1.5 per orphan - 2 per gap - 1 per conflict, floor 0",
        "cascade_health": "HEALTHY" if score >= 7 else "NEEDS WORK" if score >= 4 else "BROKEN",
        "orphans": {"count": len(orphans), "percentage": round(len(orphans) / n * 100, 1), "items": orphans},
        "coverage": {"fully_covered": len(company) - len(gaps), "gaps": len(gaps), "details": coverage},
        "conflicts": {"count": len(conflicts), "method": "keyword heuristic", "items": conflicts},
        "findings": findings,
        "next_actions": actions[:3],
    }


def print_human(r):
    print(f"OKR CASCADE VALIDATION  ({r['validation_date']})")
    print(f"Read: {r['read']['company_okrs']} company OKR(s), {r['read']['team_okrs']} team OKR(s)\n")
    print(f"CASCADE SCORE: {r['cascade_score']}/10 ({r['cascade_health']})  [{r['score_basis']}]\n")
    o = r["orphans"]
    print(f"ORPHANS: {o['count']} ({o['percentage']}% of team OKRs)")
    for i in o["items"]:
        print(f"  [!] {i['team']}: \"{i['objective']}\" -- {i['issue']}\n      fix: {i['fix']}")
    c = r["coverage"]
    print(f"\nCOVERAGE: {c['fully_covered']}/{len(c['details'])} company OKRs have team support")
    for d in c["details"]:
        print(f"  [{'!' if d['gap'] else '+'}] \"{d['company_okr']}\" <- {', '.join(d['supporting_teams']) or 'NO TEAM'}")
        if d["fix"]:
            print(f"      fix: {d['fix']}")
    cf = r["conflicts"]
    if cf["items"]:
        print(f"\nPOSSIBLE CONFLICTS: {cf['count']} ({cf['method']})")
        for i in cf["items"]:
            print(f"  [!] {i['team_1']} \"{i['objective_1']}\" vs {i['team_2']} \"{i['objective_2']}\"\n      fix: {i['fix']}")
    if r["next_actions"]:
        print("\nNEXT ACTIONS (ranked):")
        for k, a in enumerate(r["next_actions"], 1):
            print(f"  {k}. {a}")
    print(f"\n{r['verdict']}")


def main():
    ap = argparse.ArgumentParser(description="Validate OKR cascade: orphans, gaps, conflicts (exit 0 clean, 1 findings, 2 bad input)")
    ap.add_argument("--company-okrs", help="CSV of company OKRs (columns: id, objective)")
    ap.add_argument("--team-okrs", help="CSV of team OKRs (columns: team, objective, parent)")
    ap.add_argument("--company", action="append", help="inline company OKR (repeatable)")
    ap.add_argument("--team", action="append", help="inline team OKR 'team:objective:parent' (repeatable)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.error = lambda msg: (print(f"BLOCKED: {msg}", file=sys.stderr), sys.exit(2))
    try:
        args = ap.parse_args()
    except SystemExit as e:
        sys.exit(0 if e.code == 0 else 2)
    try:
        company, team = [], []
        if args.company_okrs and args.team_okrs:
            company, s1 = load_csv(args.company_okrs, "company")
            team, s2 = load_csv(args.team_okrs, "team")
            if s1 + s2:
                print(f"note: skipped {s1 + s2} row(s) with no objective", file=sys.stderr)
        elif args.company and args.team:
            company = [{"id": f"C{i+1}", "objective": c.strip()} for i, c in enumerate(args.company) if c.strip()]
            for t in args.team:
                p = t.split(":", 2)
                if len(p) < 2 or not p[0].strip() or not p[1].strip():
                    raise Unusable(f"--team '{t}' must look like team:objective:parent")
                team.append({"team": p[0].strip(), "objective": p[1].strip(), "parent": p[2].strip() if len(p) > 2 else ""})
            if not company:
                raise Unusable("no company OKRs given")
        else:
            raise Unusable("provide --company-okrs and --team-okrs (CSV), or --company and --team (inline)")
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    r = validate(company, team)
    if args.json or args.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)
    sys.exit(1 if r["findings"] else 0)


if __name__ == "__main__":
    main()
