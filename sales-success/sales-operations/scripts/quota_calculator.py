#!/usr/bin/env python3
"""Quota attainment, pacing and gap analysis per rep.

Reads one row per rep (quota, closed bookings, optional open pipeline) and, when
you give the week of the quarter, projects the finish at the current run rate.
Flags reps who will miss quota and says how much must still close.

Usage:
    python3 quota_calculator.py team.csv --weeks-elapsed 8 --total-weeks 13
    python3 quota_calculator.py --data team.json --format json --quarter Q4-2026

Input columns: rep (or name, rep_name), quota, closed (or closed_won, bookings).
Optional: commit, best_case, pipeline (open amounts), team, ramping.

Without --weeks-elapsed/--total-weeks the tool reports attainment and gap only;
it does not assume a point in the quarter.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

from common import InputError, blocked, has_column, load_rows, money, num, pick


def rep_record(row, i, weeks_elapsed, total_weeks, min_coverage, target_pct):
    name = pick(row, ["rep", "name", "rep_name"]) or f"row {i}"
    quota = num(pick(row, ["quota"]))
    closed = num(pick(row, ["closed", "closed_won", "bookings"]))
    if quota is None or quota <= 0:
        return None, {"row": i, "rep": str(name), "reason": f"quota missing or not positive ({pick(row, ['quota']) or 'blank'})"}, []
    if closed is None or closed < 0:
        return None, {"row": i, "rep": str(name), "reason": f"closed missing or invalid ({pick(row, ['closed', 'closed_won', 'bookings'])!r})"}, []
    stages = {k: num(pick(row, [k, alias])) for k, alias in
              (("commit", "commit_pipeline"), ("best_case", "best_case_pipeline"), ("pipeline", "open_pipeline"))}
    have_pipe = any(v is not None for v in stages.values())
    open_pipe = sum(v for v in stages.values() if v is not None) if have_pipe else None
    ramping = str(pick(row, ["ramping"]) or "").lower() in ("true", "1", "yes")
    gap = max(quota - closed, 0.0)
    rec = {"rep": str(name), "team": pick(row, ["team", "segment"]) or "", "ramping": ramping,
           "quota": quota, "closed": closed, "attainment_pct": round(closed / quota * 100, 1),
           "gap": round(gap, 2), "open_pipeline": open_pipe,
           "required_win_rate_pct": None, "pacing": None, "projection": None}
    if open_pipe is not None and gap > 0:
        rec["required_win_rate_pct"] = round(gap / open_pipe * 100, 1) if open_pipe > 0 else None
    if weeks_elapsed is not None:
        remaining = total_weeks - weeks_elapsed
        expected = quota * weeks_elapsed / total_weeks
        run_rate = closed / weeks_elapsed
        proj = closed + run_rate * remaining
        rec["pacing"] = {"expected_at_pace": round(expected, 2), "delta": round(closed - expected, 2),
                         "weeks_remaining": remaining}
        rec["projection"] = {"weekly_run_rate": round(run_rate, 2), "projected_finish": round(proj, 2),
                             "projected_attainment_pct": round(proj / quota * 100, 1),
                             "required_weekly_rate": round(gap / remaining, 2) if remaining > 0 else None}
    findings = []
    tag = " (ramping)" if ramping else ""
    if rec["projection"] is not None:
        pa = rec["projection"]["projected_attainment_pct"]
        if pa < target_pct and gap > 0:
            rw = rec["projection"]["required_weekly_rate"]
            findings.append({
                "rule": "projected-miss", "where": f"{name}{tag}",
                "quote": f"closed {money(closed)} of {money(quota)} after {weeks_elapsed:g}/{total_weeks:g} weeks; "
                         f"run rate {money(rec['projection']['weekly_run_rate'])}/wk projects {pa}%",
                "threshold": f"projected attainment < {target_pct:g}% of quota",
                "fix": (f"Close {money(gap)} more: that is {money(rw)}/wk for {remaining:g} weeks versus "
                        f"{money(rec['projection']['weekly_run_rate'])}/wk so far." if remaining > 0
                        else f"Quarter is over: {money(gap)} short of quota.")})
    if gap > 0 and open_pipe is not None and (weeks_elapsed is None or total_weeks - weeks_elapsed > 0):
        if open_pipe < gap:
            findings.append({
                "rule": "pipeline-below-gap", "where": f"{name}{tag}",
                "quote": f"gap {money(gap)} but open pipeline only {money(open_pipe)}",
                "threshold": "open pipeline must at least equal the gap",
                "fix": f"Add at least {money(gap - open_pipe)} of qualified pipeline, or re-forecast to "
                       f"{money(closed + open_pipe)} at a 100% win rate."})
        elif open_pipe < gap * min_coverage:
            findings.append({
                "rule": "thin-coverage", "where": f"{name}{tag}",
                "quote": f"open pipeline {money(open_pipe)} is {open_pipe / gap:.1f}x the {money(gap)} gap",
                "threshold": f"coverage < {min_coverage:g}x gap (--min-coverage; 3x is a common rule of thumb, a heuristic)",
                "fix": f"Add {money(gap * min_coverage - open_pipe)} of pipeline to reach {min_coverage:g}x; "
                       f"closing the gap needs a {rec['required_win_rate_pct']}% win rate today."})
    return rec, None, findings


def run(rows, weeks_elapsed, total_weeks, min_coverage, target_pct):
    for col, names in (("quota", ["quota"]), ("closed", ["closed", "closed_won", "bookings"])):
        if not has_column(rows, names):
            raise InputError(f"missing required column '{col}' (accepted: {', '.join(names)})")
    recs, skipped, findings = [], [], []
    for i, r in enumerate(rows, start=2):
        rec, skip, fs = rep_record(r, i, weeks_elapsed, total_weeks, min_coverage, target_pct)
        if skip:
            skipped.append(skip)
            continue
        recs.append(rec)
        findings.extend(fs)
    if not recs:
        raise InputError("no row had a positive quota and a numeric closed amount")
    if skipped:
        findings.append({
            "rule": "unreadable-rows", "where": ", ".join(f"row {s['row']}" for s in skipped[:5]),
            "quote": "; ".join(f"{s['rep']}: {s['reason']}" for s in skipped[:3]),
            "threshold": "each rep needs a positive quota and a numeric closed amount",
            "fix": "Correct these rows; they are excluded from team totals."})
    tq, tc = sum(r["quota"] for r in recs), sum(r["closed"] for r in recs)
    summary = {"reps": len(recs), "rows_skipped": len(skipped), "team_quota": round(tq, 2),
               "team_closed": round(tc, 2), "team_attainment_pct": round(tc / tq * 100, 1),
               "team_gap": round(max(tq - tc, 0), 2),
               "reps_at_quota": sum(1 for r in recs if r["attainment_pct"] >= 100),
               "weeks_elapsed": weeks_elapsed, "total_weeks": total_weeks,
               "pacing": "not computed (no --weeks-elapsed/--total-weeks given)" if weeks_elapsed is None else "computed"}
    if weeks_elapsed is not None:
        pf = sum(r["projection"]["projected_finish"] for r in recs)
        summary["team_projected_attainment_pct"] = round(pf / tq * 100, 1)
    return {"summary": summary, "reps": recs, "skipped_rows": skipped, "findings": findings}


def next_actions(res):
    acts, fs = [], res["findings"]
    miss = [f for f in fs if f["rule"] in ("projected-miss", "pipeline-below-gap")]
    if miss:
        acts.append(f"Review {', '.join(sorted({f['where'] for f in miss})[:3])} first: they miss quota on current pipeline or pace.")
    if any(f["rule"] == "thin-coverage" for f in fs):
        acts.append("Source pipeline for the reps flagged thin-coverage before the next forecast call.")
    if any(f["rule"] == "unreadable-rows" for f in fs):
        acts.append("Fix the unreadable rows so team totals are complete.")
    return acts[:3]


def render_text(res):
    s, out = res["summary"], []
    out.append(f"Read {s['reps'] + s['rows_skipped']} rows: {s['reps']} reps used, {s['rows_skipped']} skipped. Pacing: {s['pacing']}.")
    out.append(f"Team: {money(s['team_closed'])} of {money(s['team_quota'])} ({s['team_attainment_pct']}%), "
               f"gap {money(s['team_gap'])}, {s['reps_at_quota']} rep(s) at 100%+."
               + (f" Projected {s['team_projected_attainment_pct']}%." if "team_projected_attainment_pct" in s else ""))
    out.append("")
    out.append("| Rep | Quota | Closed | Attain % | Gap | Projected % | Open pipeline |")
    out.append("|---|---:|---:|---:|---:|---:|---:|")
    for r in sorted(res["reps"], key=lambda x: x["attainment_pct"]):
        proj = f"{r['projection']['projected_attainment_pct']}" if r["projection"] else "n/a"
        pipe = money(r["open_pipeline"]) if r["open_pipeline"] is not None else "n/a"
        out.append(f"| {r['rep']}{' (R)' if r['ramping'] else ''} | {money(r['quota'])} | {money(r['closed'])} | "
                   f"{r['attainment_pct']} | {money(r['gap'])} | {proj} | {pipe} |")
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
    p = argparse.ArgumentParser(description="Quota attainment, pacing and gap analysis from a rep CSV/JSON.")
    p.add_argument("input", nargs="?", help="rep performance .csv or .json")
    p.add_argument("--data", help="same as the positional input")
    p.add_argument("--quarter", default=None, help="label for the report, e.g. Q4-2026")
    p.add_argument("--weeks-elapsed", type=float, default=None, help="weeks elapsed in the quarter (enables pacing)")
    p.add_argument("--total-weeks", type=float, default=None, help="weeks in the quarter (enables pacing)")
    p.add_argument("--target", type=float, default=100.0, help="projected attainment %% below which a rep is flagged (default 100)")
    p.add_argument("--min-coverage", type=float, default=3.0, help="open pipeline / gap multiple (default 3, a heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.data or a.input
    if not path:
        return blocked("no input file given (pass a .csv or .json path)")
    if (a.weeks_elapsed is None) != (a.total_weeks is None):
        return blocked("give both --weeks-elapsed and --total-weeks, or neither")
    if a.weeks_elapsed is not None and not (0 < a.weeks_elapsed <= a.total_weeks):
        return blocked("--weeks-elapsed must be greater than 0 and not more than --total-weeks")
    try:
        res = run(load_rows(path), a.weeks_elapsed, a.total_weeks, a.min_coverage, a.target)
    except InputError as exc:
        return blocked(str(exc))
    res["summary"]["quarter"] = a.quarter
    res["next_actions"] = next_actions(res)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issue(s)"
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render_text(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
