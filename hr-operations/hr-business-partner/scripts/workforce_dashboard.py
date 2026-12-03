#!/usr/bin/env python3
"""
Workforce Dashboard - headcount, attrition, tenure and calibration flags from an HRIS export.

Reads one row per employee (active and former) and builds a markdown dashboard
plus findings. Attrition is computed over an explicit window (default: the 12
months ending --as-of, which defaults to today): exits dated inside the window
divided by the average of start-of-window and end-of-window headcount. Exits
without a term_date cannot be placed in a window and are reported, not guessed.
Missing columns are reported as "not provided", never as zero.

Usage:
    python workforce_dashboard.py workforce.csv
    python workforce_dashboard.py --file workforce.csv --as-of 2026-03-31 --period Q1-2026 --format json

Input CSV columns:
    employee_id, department, status      (required; status: Active, Terminated, Resigned)
    hire_date, term_date                 (YYYY-MM-DD, MM/DD/YYYY or DD/MM/YYYY)
    term_type                            (Voluntary | Involuntary)
    level, salary, performance (1-5), gender, ethnicity, location, manager_id   (optional)

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

ATTRITION_FLAG = 15.0   # department voluntary attrition %, heuristic
CAL_TOP, CAL_BOTTOM = 40.0, 20.0  # calibration outlier shares from SKILL.md guide
MIN_DEPT_HC = 5         # departments smaller than this are not rate-flagged (noisy)
SPAN_LOW, SPAN_HIGH = 3, 12   # heuristic

ACTIVE = {"active"}
EXITED = {"terminated", "resigned"}


class InputError(Exception):
    pass


def parse_date(v):
    v = (v or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            pass
    return None


def num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def read_rows(path):
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            rows = list(rd)
            header = [h.strip() for h in (rd.fieldnames or [])]
    except (UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot read {path} as CSV: {e}")
    miss = {"employee_id", "department", "status"} - set(header)
    if miss:
        raise InputError("missing required columns: " + ", ".join(sorted(miss)))
    rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]
    rows = [r for r in rows if any(r.values())]
    if not rows:
        raise InputError("no data rows")
    return rows, header


def months_between(a, b):
    return (b.year - a.year) * 12 + (b.month - a.month) - (1 if b.day < a.day else 0)


def avg_hc(rows, start, end):
    """Average of headcount at window start and end. Needs hire dates; returns None if absent."""
    def at(d):
        n = 0
        for r in rows:
            h = r["_hire"]
            if h is None or h > d:
                continue
            t = r["_term"]
            if t is not None and t <= d:
                continue
            if r["_st"] in EXITED and t is None:
                continue
            n += 1
        return n
    return at(start), at(end)


def build(rows, header, as_of, months, period):
    start = as_of - timedelta(days=round(months * 30.4375))
    for r in rows:
        r["_st"] = r["status"].lower()
        r["_hire"] = parse_date(r.get("hire_date"))
        r["_term"] = parse_date(r.get("term_date"))
    findings = []

    def add(kind, where, value, rule, fix):
        findings.append({"kind": kind, "where": where, "value": value, "rule": rule, "fix": fix})

    known = ACTIVE | EXITED
    odd = [r for r in rows if r["_st"] not in known]
    if odd:
        vals = sorted({r["status"] for r in odd})
        add("data", f"{len(odd)} rows", "status = " + ", ".join(repr(v) for v in vals),
            "status must be Active, Terminated or Resigned; other rows are excluded from counts",
            "Map these statuses (e.g. leave of absence) to Active or Terminated in the export and rerun.")
    active = [r for r in rows if r["_st"] in ACTIVE]
    exited = [r for r in rows if r["_st"] in EXITED]
    if not active and not exited:
        raise InputError("no row has status Active, Terminated or Resigned")

    # exit typing
    def kind(r):
        t = r.get("term_type", "").lower()
        if t in ("voluntary", "involuntary"):
            return t
        return "voluntary" if r["_st"] == "resigned" else None
    untyped = [r for r in exited if kind(r) is None]
    if untyped:
        add("data", ", ".join(r["employee_id"] for r in untyped[:5]) + (" ..." if len(untyped) > 5 else ""),
            f"{len(untyped)} exits with no term_type",
            "voluntary and involuntary exits cannot be separated",
            "Fill term_type (Voluntary or Involuntary) for these employees.")
    undated = [r for r in exited if r["_term"] is None]
    if exited and undated:
        add("data", ", ".join(r["employee_id"] for r in undated[:5]) + (" ..." if len(undated) > 5 else ""),
            f"{len(undated)} of {len(exited)} exits have no usable term_date",
            "exits cannot be placed in the attrition window",
            "Add term_date (YYYY-MM-DD) for these employees.")
    for r in rows:
        if r["_hire"] and r["_term"] and r["_term"] < r["_hire"]:
            add("data", r["employee_id"], f"term_date {r['_term']} before hire_date {r['_hire']}",
                "dates out of order", f"Correct the dates for {r['employee_id']}.")
    hired = sum(1 for r in rows if r["_hire"])
    no_hire = len(rows) - hired

    # headcount
    by_dept = defaultdict(int)
    for r in active:
        by_dept[r["department"] or "(blank)"] += 1

    # attrition in window
    window_exits = [r for r in exited if r["_term"] and start < r["_term"] <= as_of]
    attr = {"window_start": str(start), "window_end": str(as_of), "exits_in_window": len(window_exits),
            "available": False, "by_department": []}
    if hired >= len(rows) * 0.5 and not (exited and len(undated) == len(exited)):
        s_hc, e_hc = avg_hc(rows, start, as_of)
        mean = (s_hc + e_hc) / 2
        attr.update(available=True, start_headcount=s_hc, end_headcount=e_hc, average_headcount=mean)
        if mean > 0:
            vol = [r for r in window_exits if kind(r) == "voluntary"]
            inv = [r for r in window_exits if kind(r) == "involuntary"]
            attr.update(total_pct=round(len(window_exits) / mean * 100, 1),
                        voluntary_pct=round(len(vol) / mean * 100, 1),
                        involuntary_pct=round(len(inv) / mean * 100, 1),
                        voluntary_exits=len(vol), involuntary_exits=len(inv))
            for d in sorted({r["department"] for r in rows}):
                sub = [r for r in rows if r["department"] == d]
                a, b = avg_hc(sub, start, as_of)
                m = (a + b) / 2
                v = [r for r in window_exits if r["department"] == d and kind(r) == "voluntary"]
                if m > 0:
                    pct = round(len(v) / m * 100, 1)
                    attr["by_department"].append({"department": d, "avg_headcount": m,
                                                  "voluntary_exits": len(v), "voluntary_pct": pct})
                    if pct > ATTRITION_FLAG and m >= MIN_DEPT_HC:
                        add("attrition", d, f"{len(v)} voluntary exits on average headcount {m:g} = {pct}%",
                            f"voluntary attrition above {ATTRITION_FLAG:g}% over {months} months (heuristic)",
                            f"Pull exit reasons and manager for the {len(v)} {d} leavers and run stay interviews with {d} high performers this month.")
    else:
        add("data", "all rows", f"hire_date present on {hired} of {len(rows)} rows" if hired < len(rows) * 0.5 else "exit dates missing",
            "attrition rate needs hire_date and term_date to compute window headcount",
            "Add hire_date and term_date columns; the attrition rate is not shown until then.")

    # tenure
    ten = [months_between(r["_hire"], as_of) for r in active if r["_hire"] and r["_hire"] <= as_of]
    tenure = {"available": bool(ten), "active_with_hire_date": len(ten), "active_without": len(active) - len(ten)}
    if ten:
        s = sorted(ten)
        tenure.update(avg_months=round(sum(ten) / len(ten), 1),
                      median_months=s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2)

    # performance + calibration
    perf = {"available": False}
    rated = [(r, num(r.get("performance"))) for r in active]
    rated = [(r, v) for r, v in rated if v is not None and 1 <= v <= 5]
    if rated:
        dist = defaultdict(int)
        for _, v in rated:
            dist[int(v + 0.5)] += 1
        perf = {"available": True, "rated": len(rated), "unrated_active": len(active) - len(rated),
                "distribution": {k: dist.get(k, 0) for k in range(1, 6)},
                "top_pct": round(sum(1 for _, v in rated if v >= 4) / len(rated) * 100, 1),
                "bottom_pct": round(sum(1 for _, v in rated if v <= 2) / len(rated) * 100, 1)}
        by = defaultdict(list)
        for r, v in rated:
            by[r["department"]].append(v)
        for d, vs in sorted(by.items()):
            if len(vs) < MIN_DEPT_HC:
                continue
            top = sum(1 for v in vs if v >= 4) / len(vs) * 100
            bot = sum(1 for v in vs if v <= 2) / len(vs) * 100
            if top > CAL_TOP:
                add("calibration", d, f"{top:.0f}% rated 4-5 ({sum(1 for v in vs if v >= 4)} of {len(vs)})",
                    f"more than {CAL_TOP:g}% top-tier in one team (calibration guide)",
                    f"Before finalizing {d} ratings, require two behavioral examples per 4-5 rating and re-run calibration.")
            if bot > CAL_BOTTOM:
                add("calibration", d, f"{bot:.0f}% rated 1-2 ({sum(1 for v in vs if v <= 2)} of {len(vs)})",
                    f"more than {CAL_BOTTOM:g}% bottom-tier in one team (calibration guide)",
                    f"Check {d} for role-fit or manager-expectation problems before issuing performance plans.")

    # span
    cnt = defaultdict(int)
    for r in active:
        if r.get("manager_id"):
            cnt[r["manager_id"]] += 1
    spans = {"available": bool(cnt)}
    if cnt:
        vs = list(cnt.values())
        spans.update(managers=len(vs), avg=round(sum(vs) / len(vs), 1), min=min(vs), max=max(vs))
        for m, n in sorted(cnt.items()):
            if n > SPAN_HIGH:
                add("span", m, f"{n} direct reports", f"more than {SPAN_HIGH} (heuristic)",
                    f"Split manager {m}'s team or add a team lead; target 5-8 reports.")

    # comp summary
    sal = sorted(v for v in (num(r.get("salary")) for r in active) if v and v > 0)
    comp = {"available": bool(sal)}
    if sal:
        comp.update(count=len(sal), median=sal[len(sal) // 2] if len(sal) % 2 else (sal[len(sal) // 2 - 1] + sal[len(sal) // 2]) / 2,
                    total=sum(sal))

    # diversity
    div = {}
    for col in ("gender", "ethnicity"):
        if col in header:
            c = defaultdict(int)
            for r in active:
                if r.get(col):
                    c[r[col]] += 1
            n = sum(c.values())
            div[col] = {"reported": n, "share_pct": {k: round(v / n * 100, 1) for k, v in sorted(c.items(), key=lambda x: -x[1])}} if n else None

    order = {"attrition": 0, "calibration": 1, "span": 2, "data": 3}
    findings.sort(key=lambda f: order[f["kind"]])
    actions = []
    for f in findings:
        if f["fix"] not in actions:
            actions.append(f["fix"])
        if len(actions) == 3:
            break
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
        "period": period,
        "as_of": str(as_of),
        "read": {"rows": len(rows), "active": len(active), "exited": len(exited), "other_status": len(odd),
                 "without_hire_date": no_hire},
        "headcount": {"active": len(active), "by_department": dict(sorted(by_dept.items(), key=lambda x: -x[1]))},
        "attrition": attr, "tenure": tenure, "performance": perf, "span_of_control": spans,
        "compensation": comp, "diversity": div,
        "findings": findings, "next_actions": actions,
    }


def md(res):
    L = [f"# Workforce dashboard{' - ' + res['period'] if res['period'] else ''}", "",
         f"Read: {res['read']['rows']} rows ({res['read']['active']} active, {res['read']['exited']} exited, "
         f"{res['read']['other_status']} other status), as of {res['as_of']}", ""]
    L += ["## Headcount", "", "| Department | Active |", "|---|---|"]
    L += [f"| {d} | {n} |" for d, n in res["headcount"]["by_department"].items()]
    a = res["attrition"]
    L += ["", f"## Attrition ({a['window_start']} to {a['window_end']})", ""]
    if a["available"] and "total_pct" in a:
        L += [f"- Exits in window: {a['exits_in_window']} on average headcount {a['average_headcount']:g} "
              f"(start {a['start_headcount']}, end {a['end_headcount']})",
              f"- Total {a['total_pct']}%, voluntary {a['voluntary_pct']}%, involuntary {a['involuntary_pct']}%"]
        L += ["", "| Department | Avg HC | Voluntary exits | Voluntary % |", "|---|---|---|---|"]
        L += [f"| {d['department']} | {d['avg_headcount']:g} | {d['voluntary_exits']} | {d['voluntary_pct']}% |" for d in a["by_department"]]
    else:
        L.append("Not available: needs hire_date and term_date (see findings).")
    t = res["tenure"]
    L += ["", "## Tenure", "", (f"Average {t['avg_months']} months, median {t['median_months']:g} months ({t['active_with_hire_date']} active with hire_date)"
                               if t["available"] else "Not provided: no active employee has a hire_date.")]
    p = res["performance"]
    L += ["", "## Performance", ""]
    if p["available"]:
        L += [f"Rated {p['rated']} (unrated active: {p['unrated_active']}). Ratings 4-5: {p['top_pct']}%, 1-2: {p['bottom_pct']}%.",
              "Distribution: " + ", ".join(f"{k}: {v}" for k, v in p["distribution"].items())]
    else:
        L.append("Not provided: no performance values between 1 and 5.")
    s = res["span_of_control"]
    L += ["", "## Span of control", "", (f"{s['managers']} managers, average {s['avg']}, range {s['min']}-{s['max']}" if s["available"] else "Not provided: no manager_id values.")]
    c = res["compensation"]
    L += ["", "## Compensation", "", (f"{c['count']} salaries, median {c['median']:,.0f}, payroll {c['total']:,.0f}" if c["available"] else "Not provided: no positive salary values.")]
    for col, d in res["diversity"].items():
        L += ["", f"## {col.title()}", "", ("Not provided." if not d else f"{d['reported']} reported: " + ", ".join(f"{k} {v}%" for k, v in d["share_pct"].items()))]
    if res["findings"]:
        L += ["", "## Findings", ""]
        for i, f in enumerate(res["findings"], 1):
            L += [f"{i}. **{f['where']}**: {f['value']}. Rule: {f['rule']}.", f"   Fix: {f['fix']}"]
        L += ["", "## Next actions", ""] + [f"{i}. {x}" for i, x in enumerate(res["next_actions"], 1)]
    L += ["", "Thresholds marked heuristic are internal, not published benchmarks.", "", res["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Build a workforce dashboard and findings from an HRIS export.")
    p.add_argument("input", nargs="?", help="workforce CSV (or use --file)")
    p.add_argument("--file", help="workforce CSV")
    p.add_argument("--period", default=None, help="label for the report, e.g. Q1-2026")
    p.add_argument("--as-of", default=None, help="end of the reporting window, YYYY-MM-DD (default: today)")
    p.add_argument("--months", type=int, default=12, help="attrition window length in months (default: 12)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.file or a.input
    try:
        if not path:
            raise InputError("no input file given (pass a CSV path or --file)")
        if a.months < 1:
            raise InputError("--months must be 1 or more")
        as_of = date.today()
        if a.as_of:
            as_of = parse_date(a.as_of)
            if as_of is None:
                raise InputError(f"--as-of '{a.as_of}' is not a date (use YYYY-MM-DD)")
        rows, header = read_rows(path)
        res = build(rows, header, as_of, a.months, a.period)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2, default=str) if (a.json or a.format == "json") else md(res))
    return 0 if not res["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
