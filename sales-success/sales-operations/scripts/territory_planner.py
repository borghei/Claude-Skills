#!/usr/bin/env python3
"""Assign accounts to reps and check how balanced the territories are.

Reads an account list (name + potential) and either a rep count or a rep roster.
Assigns accounts greedily to the least-loaded rep (loads divided by rep capacity),
then flags territories whose potential is outside a tolerance band and proposes
the account moves that would fix it.

Usage:
    python3 territory_planner.py --accounts accounts.csv --reps 8
    python3 territory_planner.py --accounts accounts.csv --reps reps.csv --strategy geographic
    python3 territory_planner.py accounts.json --reps reps.csv --format json

Account columns: name (or account_name, company), potential (or arr_potential,
revenue). Optional: region, industry, employees, engagement_score, rep.
Rep roster columns: name; optional region, capacity (default 1.0 = full), ramping.

The account priority score is a heuristic. It is built only from columns that
exist in your file and normalised to 0-100; it never affects balance.

Exit codes: 0 balanced, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import os
import sys

from common import InputError, blocked, has_column, load_rows, money, num, pick

NAME_COLS = ["name", "account_name", "company"]
POT_COLS = ["potential", "arr_potential", "revenue"]
INDUSTRY_POINTS = {"technology": 25, "finance": 25, "financial_services": 25, "healthcare": 20,
                   "manufacturing": 15, "retail": 15, "education": 10, "government": 10}  # heuristic fit weights


def priority_score(row, cols):
    """Heuristic 0-100 priority from the components present in the file."""
    pts = mx = 0
    if "employees" in cols:
        e = num(pick(row, ["employees", "employee_count"]))
        mx += 30
        if e is not None:
            pts += 30 if e > 5000 else 20 if e > 1000 else 10 if e > 200 else 5 if e > 50 else 0
    p = num(pick(row, POT_COLS))
    mx += 25
    if p is not None:
        pts += 25 if p > 500000 else 20 if p > 200000 else 15 if p > 100000 else 10 if p > 50000 else 5 if p > 0 else 0
    if "industry" in cols:
        mx += 25
        pts += INDUSTRY_POINTS.get(str(pick(row, ["industry"]) or "").lower().strip().replace(" ", "_"), 0)
    if "engagement" in cols:
        e = num(pick(row, ["engagement_score", "intent_score"]))
        mx += 20
        if e is not None:
            pts += 20 if e > 80 else 12 if e > 50 else 5 if e > 20 else 0
    return round(pts / mx * 100) if mx else 0


def tier(score):
    return "Tier 1" if score >= 70 else "Tier 2" if score >= 40 else "Tier 3"


def load_reps(spec):
    if spec.isdigit():
        n = int(spec)
        if n < 1:
            raise InputError("--reps must be at least 1")
        return [{"name": f"Rep {i + 1}", "region": "", "capacity": 1.0, "ramping": False} for i in range(n)], False
    rows = load_rows(spec) if os.path.exists(spec) else None
    if rows is None:
        raise InputError(f"--reps '{spec}' is neither a whole number nor an existing file")
    if not has_column(rows, ["name", "rep_name", "rep"]):
        raise InputError("rep roster needs a 'name' column")
    reps, seen = [], set()
    for i, r in enumerate(rows, start=2):
        nm = pick(r, ["name", "rep_name", "rep"])
        if nm is None:
            raise InputError(f"rep roster row {i} has no name")
        nm = str(nm).strip()
        if nm in seen:
            raise InputError(f"duplicate rep name '{nm}' in roster (row {i})")
        seen.add(nm)
        cap = num(pick(r, ["capacity"]))
        if cap is not None and cap <= 0:
            raise InputError(f"rep '{nm}' has capacity {cap:g}; capacity must be greater than 0")
        reps.append({"name": nm, "region": str(pick(r, ["region", "territory"]) or "").strip(),
                     "capacity": cap if cap is not None else 1.0,
                     "ramping": str(pick(r, ["ramping", "is_ramping"]) or "").lower() in ("true", "1", "yes")})
    return reps, True


def plan(rows, reps, from_file, strategy, tolerance):
    if not has_column(rows, NAME_COLS):
        raise InputError(f"accounts need a name column (accepted: {', '.join(NAME_COLS)})")
    if not has_column(rows, POT_COLS):
        raise InputError(f"accounts need a potential column (accepted: {', '.join(POT_COLS)})")
    if strategy == "geographic" and not any(r["region"] for r in reps):
        raise InputError("--strategy geographic needs a reps file with a 'region' column")
    cols = {"employees": has_column(rows, ["employees", "employee_count"]),
            "industry": has_column(rows, ["industry"]),
            "engagement": has_column(rows, ["engagement_score", "intent_score"])}
    accts, skipped = [], []
    for i, r in enumerate(rows, start=2):
        nm, pot = pick(r, NAME_COLS), num(pick(r, POT_COLS))
        if nm is None or pot is None or pot < 0:
            skipped.append({"row": i, "values": {k: v for k, v in r.items() if k is not None}})
            continue
        s = priority_score(r, cols)
        accts.append({"name": str(nm).strip(), "potential": pot, "region": str(pick(r, ["region", "geo"]) or "").strip(),
                      "score": s, "tier": tier(s), "industry": pick(r, ["industry"]) or ""})
    if not accts:
        raise InputError("no account row had a name and a numeric potential")

    terr = {r["name"]: {**r, "accounts": [], "potential": 0.0} for r in reps}
    unmatched = []
    for a in sorted(accts, key=lambda x: (-x["potential"], x["name"])):
        pool = list(terr.values())
        if strategy == "geographic":
            pool = [t for t in pool if t["region"] and a["region"] and t["region"].lower() == a["region"].lower()]
            if not pool:
                unmatched.append(a)
                continue
        t = min(pool, key=lambda x: (x["potential"] / x["capacity"], x["name"]))
        t["accounts"].append(a)
        t["potential"] += a["potential"]

    assigned = sum(t["potential"] for t in terr.values())
    cap_total = sum(t["capacity"] for t in terr.values())
    per_cap = assigned / cap_total if cap_total else 0
    findings = []
    for t in terr.values():
        t["fair_share"] = per_cap * t["capacity"]
        t["deviation_pct"] = round((t["potential"] - t["fair_share"]) / t["fair_share"] * 100, 1) if t["fair_share"] else 0.0
    over = sorted((t for t in terr.values() if t["deviation_pct"] > tolerance), key=lambda x: -x["deviation_pct"])
    under = sorted((t for t in terr.values() if t["deviation_pct"] < -tolerance), key=lambda x: x["deviation_pct"])
    for t in over + under:
        excess = t["potential"] - t["fair_share"]
        fix = ""
        if excess > 0 and t["accounts"]:
            best = None
            for a in sorted(t["accounts"], key=lambda x: -x["potential"]):
                if a["potential"] > excess:
                    continue
                recvs = [u for u in terr.values() if u is not t and
                         (strategy == "balanced" or (u["region"] and u["region"].lower() == a["region"].lower()))]
                if recvs:
                    best = (a, min(recvs, key=lambda u: u["potential"] / u["capacity"]))
                    break
            if best:
                fix = f"Move {best[0]['name']} ({money(best[0]['potential'])}) from {t['name']} to {best[1]['name']}."
            elif strategy == "geographic":
                fix = (f"No same-region rep can take {money(excess)} of {t['name']}'s accounts; add a rep in region "
                       f"{t['region']!r}, or re-run without --strategy geographic.")
            else:
                fix = f"No single account fits under the {money(excess)} excess; split or share {max(t['accounts'], key=lambda a: a['potential'])['name']}."
        elif excess < 0:
            fix = f"{t['name']} has room for {money(-excess)} more potential; take it from the heaviest territory."
        findings.append({"rule": "territory-imbalance", "where": t["name"],
                         "quote": f"{money(t['potential'])} potential vs fair share {money(t['fair_share'])} ({t['deviation_pct']:+.1f}%)",
                         "threshold": f"|deviation| > {tolerance:g}% of capacity-weighted share (--tolerance; 15 is a heuristic)",
                         "fix": fix})
    for a in unmatched[:20]:
        findings.append({"rule": "no-region-match", "where": a["name"],
                         "quote": f"region {a['region'] or '(blank)'!r}, potential {money(a['potential'])}",
                         "threshold": "geographic strategy needs a rep whose region equals the account's",
                         "fix": f"Assign a rep to region {a['region']!r} in the roster, or set a region on this account." if a["region"]
                                else "Add a region to this account."})
    if skipped:
        findings.append({"rule": "unreadable-rows", "where": "rows " + ", ".join(str(s["row"]) for s in skipped[:5]),
                         "quote": json.dumps(skipped[0]["values"])[:120],
                         "threshold": "each account needs a name and a numeric potential >= 0",
                         "fix": "Correct these rows; they are not in any territory."})
    pots = [t["potential"] / t["capacity"] for t in terr.values()]
    mean = sum(pots) / len(pots)
    cv = round(math.sqrt(sum((p - mean) ** 2 for p in pots) / len(pots)) / mean * 100, 1) if mean > 0 else 0.0
    summary = {"accounts_read": len(rows), "accounts_assigned": len(accts) - len(unmatched), "accounts_skipped": len(skipped),
               "accounts_unmatched": len(unmatched), "reps": len(reps), "strategy": strategy,
               "total_potential": round(assigned, 2), "capacity_weighted_cv_pct": cv, "tolerance_pct": tolerance,
               "score_components": [k for k, v in cols.items() if v] + ["potential"]}
    out_t = [{"rep": t["name"], "region": t["region"], "capacity": t["capacity"], "ramping": t["ramping"],
              "accounts": len(t["accounts"]), "potential": round(t["potential"], 2),
              "fair_share": round(t["fair_share"], 2), "deviation_pct": t["deviation_pct"],
              "assigned": [{"account": a["name"], "potential": a["potential"], "priority_score": a["score"], "tier": a["tier"]}
                           for a in sorted(t["accounts"], key=lambda x: -x["potential"])]} for t in terr.values()]
    return {"summary": summary, "territories": out_t,
            "unassigned": [{"account": a["name"], "region": a["region"], "potential": a["potential"]} for a in unmatched],
            "skipped_rows": skipped, "findings": findings}


def next_actions(res):
    acts, rules = [], [f["rule"] for f in res["findings"]]
    moves = [f for f in res["findings"] if f["rule"] == "territory-imbalance" and f["fix"].startswith("Move")]
    if moves:
        acts.append(moves[0]["fix"])
    if "no-region-match" in rules:
        acts.append("Add reps (or regions) for the unmatched accounts, then re-run with --strategy geographic.")
    if "unreadable-rows" in rules:
        acts.append("Fix the unreadable account rows and re-run.")
    if "territory-imbalance" in rules and not moves:
        acts.append("Rebalance by hand using the fair-share column; no single move fits.")
    return acts[:3]


def render_text(res):
    s, out = res["summary"], []
    out.append(f"Read {s['accounts_read']} accounts: {s['accounts_assigned']} assigned, {s['accounts_unmatched']} unmatched, "
               f"{s['accounts_skipped']} skipped. {s['reps']} reps, strategy {s['strategy']}.")
    out.append(f"Priority score (heuristic) uses: {', '.join(s['score_components'])}. Capacity-weighted CV {s['capacity_weighted_cv_pct']}%.")
    out.append("")
    out.append("| Rep | Accounts | Potential | Fair share | Deviation % |")
    out.append("|---|---:|---:|---:|---:|")
    for t in sorted(res["territories"], key=lambda x: -x["potential"]):
        out.append(f"| {t['rep']}{' (R)' if t['ramping'] else ''} | {t['accounts']} | {money(t['potential'])} | "
                   f"{money(t['fair_share'])} | {t['deviation_pct']:+.1f} |")
    out.append("")
    out.append("Assignments (paste-ready):")
    out.append("")
    out.append("| Account | Rep | Potential | Tier |")
    out.append("|---|---|---:|---|")
    for t in res["territories"]:
        for a in t["assigned"]:
            out.append(f"| {a['account']} | {t['rep']} | {money(a['potential'])} | {a['tier']} |")
    if res["findings"]:
        out.append("")
        out.append("Findings:")
        for i, f in enumerate(res["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['where']}: {f['quote']}")
            out.append(f"   Rule: {f['threshold']}")
            out.append(f"   Fix: {f['fix']}")
        out.append("")
        out.append("Next actions:")
        for i, a in enumerate(next_actions(res), 1):
            out.append(f"{i}. {a}")
        out.append("")
        out.append(f"FIX {len(res['findings'])} issue(s)")
    else:
        out.append("")
        out.append("PASS")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Assign accounts to reps and check territory balance.")
    p.add_argument("input", nargs="?", help="accounts .csv or .json (same as --accounts)")
    p.add_argument("--accounts", help="accounts .csv or .json")
    p.add_argument("--reps", required=True, help="number of reps, or a roster .csv/.json")
    p.add_argument("--strategy", choices=["balanced", "geographic"], default="balanced")
    p.add_argument("--tolerance", type=float, default=15.0,
                   help="allowed deviation from fair share in percent (default 15, a heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.accounts or a.input
    if not path:
        return blocked("no accounts file given (pass a path or --accounts)")
    try:
        reps, from_file = load_reps(a.reps)
        res = plan(load_rows(path), reps, from_file, a.strategy, a.tolerance)
    except InputError as exc:
        return blocked(str(exc))
    res["next_actions"] = next_actions(res)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issue(s)"
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render_text(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
