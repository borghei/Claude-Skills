#!/usr/bin/env python3
"""
SLA Tracker - SLA compliance, breaches and trend from a CSV of tickets.

Usage:
    python3 sla_tracker.py tickets.csv
    python3 sla_tracker.py --file tickets.csv --threshold 95 --period month --format json

Input CSV (required: ticket_id, sla_target_hrs):
    ticket_id, category, priority, team, created_date (YYYY-MM-DD), resolved_date,
    sla_target_hrs, actual_hrs, status (open|resolved|closed|breached|escalated)

A ticket is measured when actual_hrs is present. If it is resolved with no
actual_hrs but has created_date and resolved_date, hours are derived from the dates
(flagged; day resolution when no time of day is given). A resolved ticket that
cannot be measured is reported as a data gap, never counted as met. Open tickets are
not scored (the tool has no clock). Dates are ISO only (YYYY-MM-DD, optional time).

Exit codes: 0 compliance meets --threshold and no findings, 1 findings, 2 unusable input.
"""

import argparse  # noqa: F401 (parser class lives in opscommon)
import math
import sys
from collections import OrderedDict, defaultdict
from datetime import datetime

from opscommon import (OneLineParser, add_format_args, fail, num, percentile, print_json, read_csv, top_actions,
                       verdict_line, want_json)

ESCALATE_AT = 0.70  # escalate at 70% of target elapsed (heuristic from SKILL.md troubleshooting)
TREND_DROP = 5.0    # percentage points, internal heuristic
MIN_GROUP = 5       # teams smaller than this are reported but not flagged
MIN_PRIORITY = 3    # same for priority groups (few P1 tickets still matter)

PRIORITY_MAP = {"p1": "P1-Critical", "critical": "P1-Critical", "p2": "P2-High", "high": "P2-High",
                "p3": "P3-Medium", "medium": "P3-Medium", "p4": "P4-Low", "low": "P4-Low"}


def parse_date(v):
    v = (v or "").strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(v, fmt), fmt == "%Y-%m-%d"
        except ValueError:
            pass
    return None, False


def period_key(dt, kind):
    if kind == "week":
        return f"{dt.year}-W{dt.isocalendar()[1]:02d}"
    if kind == "quarter":
        return f"{dt.year}-Q{(dt.month - 1) // 3 + 1}"
    return f"{dt.year}-{dt.month:02d}"


def build(rows, kind):
    tickets, skipped, seen = [], [], set()
    for r in rows:
        tid = r["ticket_id"]
        try:
            target, actual = num(r["sla_target_hrs"]), num(r.get("actual_hrs", ""))
        except ValueError:
            skipped.append(f"line {r['_line']} ticket {tid or '?'}: sla_target_hrs/actual_hrs is not a non-negative number")
            continue
        if not tid or not target:
            skipped.append(f"line {r['_line']}: ticket_id or sla_target_hrs is blank/0")
            continue
        if tid in seen:
            skipped.append(f"line {r['_line']} ticket {tid}: duplicate ticket_id")
            continue
        seen.add(tid)
        status = r.get("status", "").lower()
        created, _ = parse_date(r.get("created_date", ""))
        resolved, res_dateonly = parse_date(r.get("resolved_date", ""))
        derived = False
        if actual is None and status in ("resolved", "closed", "") and created and resolved:
            actual = round((resolved - created).total_seconds() / 3600, 1)
            derived = True
        pr = r.get("priority", "")
        t = {"ticket_id": tid, "category": r.get("category", "") or "(none)",
             "priority": PRIORITY_MAP.get(pr.lower(), pr) if pr else "(unspecified)",
             "team": r.get("team", "") or "(unassigned)", "status": status, "sla_target_hrs": target,
             "actual_hrs": actual, "derived": derived,
             "period": period_key(created, kind) if created else None, "met_sla": None, "breach_hours": None,
             "state": "open"}
        if actual is not None:
            t["met_sla"] = actual <= target
            t["breach_hours"] = round(max(0.0, actual - target), 1)
            t["state"] = "measured"
        elif status == "breached":
            t["met_sla"], t["state"] = False, "breached_unmeasured"
        elif status in ("resolved", "closed"):
            t["state"] = "unmeasurable"
        tickets.append(t)
    return tickets, skipped


def grp(tickets, field):
    d = defaultdict(lambda: {"total": 0, "met": 0, "actuals": [], "targets": []})
    for t in tickets:
        if t["met_sla"] is None:
            continue
        g = d[t[field]]
        g["total"] += 1
        g["met"] += bool(t["met_sla"])
        if t["actual_hrs"] is not None:
            g["actuals"].append(t["actual_hrs"])
        g["targets"].append(t["sla_target_hrs"])
    out = []
    for k, g in sorted(d.items()):
        out.append({field: k, "total": g["total"], "met": g["met"], "breached": g["total"] - g["met"],
                    "compliance_pct": round(g["met"] / g["total"] * 100, 1),
                    "avg_resolution_hrs": round(sum(g["actuals"]) / len(g["actuals"]), 1) if g["actuals"] else None,
                    "p90_hrs": round(percentile(g["actuals"], 90), 1) if g["actuals"] else None,
                    "median_target_hrs": percentile(g["targets"], 50)})
    return out


def find_issues(tickets, overall, pri, teams, trend, thr):
    f = []
    m, met = overall["sla_measured"], overall["met_sla"]
    if overall["compliance_rate_pct"] < thr:
        need = math.ceil(thr / 100 * m) - met
        f.append({"rule": f"overall compliance < {thr:g}% (target set by --threshold)", "impact": need,
                  "quote": f"{met} of {m} measured tickets within target = {overall['compliance_rate_pct']}%",
                  "fix": f"Bring {need} more of the {overall['breached_sla']} breaches inside target "
                         "(same volume) to reach the threshold; start with the priorities and teams below."})
    for g in pri:
        if g["compliance_pct"] < thr and g["total"] >= MIN_PRIORITY:
            tgt = g["median_target_hrs"]
            f.append({"rule": f"{g['priority']} compliance < {thr:g}%", "impact": g["breached"],
                      "quote": f"{g['priority']}: {g['met']}/{g['total']} within target = {g['compliance_pct']}%, "
                               f"p90 resolution {g['p90_hrs']}h vs median target {tgt:g}h",
                      "fix": f"Page the owner at {ESCALATE_AT:.0%} of target ({tgt * ESCALATE_AT:.1f}h) for {g['priority']}. "
                             f"If the work cannot move, re-baseline the target to the observed p90 ({g['p90_hrs']}h) and record it as a decision."})
    for g in teams:
        if g["compliance_pct"] < thr and g["total"] >= MIN_GROUP:
            f.append({"rule": f"team compliance < {thr:g}% (n >= {MIN_GROUP})", "impact": g["breached"] * 0.9,
                      "quote": f"{g['team']}: {g['met']}/{g['total']} within target = {g['compliance_pct']}%, avg {g['avg_resolution_hrs']}h",
                      "fix": f"Review {g['team']}'s {g['breached']} breached tickets for a common cause "
                             f"(queue, skill, handoff); target {math.ceil(thr / 100 * g['total']) - g['met']} fewer breaches."})
    if len(trend) >= 2 and trend[-1]["compliance_pct"] < trend[-2]["compliance_pct"] - TREND_DROP:
        a, b = trend[-2], trend[-1]
        f.append({"rule": f"compliance fell > {TREND_DROP:g} points period over period [heuristic]", "impact": 0.5,
                  "quote": f"{a['period']} {a['compliance_pct']}% ({a['met']}/{a['total']}) -> {b['period']} {b['compliance_pct']}% ({b['met']}/{b['total']})",
                  "fix": f"Compare ticket volume and staffing in {b['period']} with {a['period']}; breached IDs in {b['period']}: "
                         + ", ".join(t["ticket_id"] for t in tickets if t["period"] == b["period"] and t["met_sla"] is False)[:80] + "."})
    gap = [t["ticket_id"] for t in tickets if t["state"] == "unmeasurable"]
    if gap:
        f.append({"rule": "resolved tickets that cannot be measured (data gap)", "impact": len(gap) * 0.1,
                  "quote": f"{len(gap)} resolved ticket(s) have no actual_hrs and no usable created/resolved dates: {', '.join(gap[:5])}",
                  "fix": "Fill actual_hrs (or ISO created_date and resolved_date) for these tickets; they are excluded from compliance until then."})
    return f


def main():
    p = OneLineParser(description="SLA compliance, breaches and trend from a CSV of tickets.")
    p.add_argument("input", nargs="?", help="tickets CSV")
    p.add_argument("--file", "--input", dest="file", help="tickets CSV (same as positional)")
    p.add_argument("--threshold", type=float, default=95.0, help="compliance target in percent (default 95)")
    p.add_argument("--period", default="month", choices=["week", "month", "quarter"], help="trend grouping (default month)")
    add_format_args(p)
    a = p.parse_args()
    if not 0 < a.threshold <= 100:
        fail("--threshold must be in (0, 100]")
    path = a.file or a.input
    rows, header = read_csv(path, ["ticket_id", "sla_target_hrs"], "tickets")
    tickets, skipped = build(rows, a.period)
    meas = [t for t in tickets if t["met_sla"] is not None]
    if not meas:
        fail(f"no measurable tickets in {path}: need sla_target_hrs plus actual_hrs (or created/resolved dates) on at least one ticket")
    met = [t for t in meas if t["met_sla"]]
    br = [t for t in meas if not t["met_sla"]]
    amounts = [t["breach_hours"] for t in br if t["breach_hours"] is not None]
    acts = [t["actual_hrs"] for t in meas if t["actual_hrs"] is not None]
    overall = {"total_tickets": len(tickets), "sla_measured": len(meas), "met_sla": len(met), "breached_sla": len(br),
               "open_or_unscored": sum(1 for t in tickets if t["met_sla"] is None),
               "derived_from_dates": sum(1 for t in meas if t["derived"]),
               "compliance_rate_pct": round(len(met) / len(meas) * 100, 1),
               "avg_resolution_hrs": round(sum(acts) / len(acts), 1) if acts else None,
               "avg_breach_hrs": round(sum(amounts) / len(amounts), 1) if amounts else None,
               "max_breach_hrs": max(amounts) if amounts else None}
    pri, teams = grp(tickets, "priority"), grp(tickets, "team")
    tr = defaultdict(lambda: [0, 0])
    nodate = 0
    for t in meas:
        if t["period"] is None:
            nodate += 1
            continue
        tr[t["period"]][0] += 1
        tr[t["period"]][1] += bool(t["met_sla"])
    trend = [{"period": k, "total": v[0], "met": v[1], "breached": v[0] - v[1], "compliance_pct": round(v[1] / v[0] * 100, 1)}
             for k, v in sorted(tr.items())]
    worst = sorted((t for t in br if t["breach_hours"] is not None), key=lambda t: -t["breach_hours"])[:5]
    findings = find_issues(tickets, overall, pri, teams, trend, a.threshold)
    actions = top_actions(findings)
    art = ["| Ticket | Priority | Team | Target (h) | Actual (h) | Over by (h) |", "|---|---|---|---|---|---|"]
    art += [f"| {t['ticket_id']} | {t['priority']} | {t['team']} | {t['sla_target_hrs']:g} | {t['actual_hrs']:g} | {t['breach_hours']:g} |" for t in worst]
    art = "\n".join(art) if worst else "none: no measured breaches"
    verdict = verdict_line(findings)
    notes = [f"{field} '{g[field]}' has only {g['total']} measured tickets (below {mn}); not flagged"
             for field, grps, mn in (("priority", pri, MIN_PRIORITY), ("team", teams, MIN_GROUP)) for g in grps
             if g["total"] < mn and g["compliance_pct"] < a.threshold]
    if nodate:
        notes.append(f"{nodate} measured ticket(s) have no parseable created_date and are left out of the trend")
    if overall["derived_from_dates"]:
        notes.append(f"{overall['derived_from_dates']} ticket(s) had hours derived from dates (check day resolution)")
    read = {"file": path, "rows": len(rows), "tickets": len(tickets), "measured": len(meas), "skipped": skipped, "notes": notes}
    if want_json(a):
        print_json({"verdict": verdict, "read": read, "threshold_pct": a.threshold, "overall": overall, "by_priority": pri,
                    "by_team": teams, "trend": trend, "worst_breaches": worst, "findings": findings,
                    "next_actions": actions, "artifact": {"breach_review_table_markdown": art}})
    else:
        L = [verdict, "", f"Read {len(rows)} rows from {path}: {len(meas)} measured of {len(tickets)} tickets" +
             (f", skipped {len(skipped)}" if skipped else "")]
        L += [f"  skipped {s}" for s in skipped] + [f"  note: {n}" for n in notes]
        L.append(f"Compliance {overall['compliance_rate_pct']}% ({len(met)}/{len(meas)}), target {a.threshold:g}%; "
                 f"avg resolution {overall['avg_resolution_hrs']}h; unscored (open/unmeasurable) {overall['open_or_unscored']}")
        for title, grps, f_ in (("By priority", pri, "priority"), ("By team", teams, "team")):
            L += ["", title + ":"]
            L += [f"  {g[f_]:<18} {g['met']}/{g['total']} = {g['compliance_pct']}%  p90 {g['p90_hrs']}h" for g in grps]
        if trend:
            L += ["", "Trend:"] + [f"  {t['period']:<10} {t['compliance_pct']:>5}% ({t['met']}/{t['total']})" for t in trend]
        L += ["", "Findings:"]
        if not findings:
            L.append("  none")
        for i, x in enumerate(findings, 1):
            L += [f"  {i}. {x['rule']}", f"     input: {x['quote']}", f"     fix:   {x['fix']}"]
        L += ["", "Next actions (ranked by breaches addressed):"] + [f"  {i}. {x}" for i, x in enumerate(actions, 1)]
        if not actions:
            L.append("  none")
        L += ["", "Worst breaches (paste-ready):", art, ""]
        print("\n".join(L))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
