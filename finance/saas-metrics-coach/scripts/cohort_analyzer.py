#!/usr/bin/env python3
"""Cohort Retention Analyzer.

Groups users by signup period and reports the share still active 0, 1, 2 ...
periods later, from a CSV of your own users.

Columns (header row required; lines starting with # are ignored):
  user_id, signup_date                                   required
  one activity column, required:
    activity_date | event_date | active_date | activity_month (YYYY-MM)
        one row per activity event; a user is active in each period with an event
    last_active_date
        one date per user; the user is assumed active in EVERY period from signup
        through that date (an assumption: it cannot show a user who left and came back)

Periods are calendar months, ISO weeks (Monday start) or calendar quarters.
The last period present in the file is the data cut-off; offsets beyond it are
left blank (not counted as churn). Averages are weighted by cohort size.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 cohort_analyzer.py users.csv
    python3 cohort_analyzer.py users.csv --cohort-period weekly --max-periods 8
    python3 cohort_analyzer.py users.csv --format json
"""

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional

EVENT_COLS = ["activity_date", "event_date", "active_date", "activity_month"]
SPAN_COL = "last_active_date"
SMALL_COHORT = 20


class InputError(Exception):
    pass


def parse_date(s: Optional[str]) -> Optional[datetime]:
    if not s or not s.strip():
        return None
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def pnum(dt: datetime, kind: str) -> int:
    """Monotonic integer index of the period containing dt."""
    if kind == "weekly":
        return (dt.toordinal() - 1) // 7
    if kind == "quarterly":
        return dt.year * 4 + (dt.month - 1) // 3
    return dt.year * 12 + dt.month - 1


def plabel(num: int, kind: str) -> str:
    if kind == "weekly":
        d = datetime.fromordinal(num * 7 + 1)
        iso = d.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    if kind == "quarterly":
        return f"{num // 4}-Q{num % 4 + 1}"
    return f"{num // 12}-{num % 12 + 1:02d}"


def load(path: str, kind: str):
    try:
        with open(path, "r", newline="", encoding="utf-8") as f:
            lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not lines:
        raise InputError(f"{path} is empty")
    rd = csv.DictReader(lines)
    fields = [(h or "").strip() for h in (rd.fieldnames or [])]
    rd.fieldnames = fields
    if "user_id" not in fields or "signup_date" not in fields:
        raise InputError(f"needs columns user_id and signup_date (header seen: {', '.join(fields)[:80]})")
    ev = next((c for c in EVENT_COLS if c in fields), None)
    span = SPAN_COL in fields and ev is None
    if ev is None and not span:
        raise InputError("needs an activity column: one of " + ", ".join(EVENT_COLS + [SPAN_COL])
                         + ". Without activity data retention cannot be computed.")
    col = ev or SPAN_COL
    signups: Dict[str, datetime] = {}
    acts = defaultdict(list)
    skipped: List[Dict[str, Any]] = []
    total = 0
    for i, row in enumerate(rd, start=2):
        total += 1
        raw = ",".join(str(v) for v in row.values() if v is not None)[:70]
        uid = (row.get("user_id") or "").strip()
        su = parse_date(row.get("signup_date"))
        ad = parse_date(row.get(col))
        if not uid:
            skipped.append({"row": i, "reason": "empty user_id", "text": raw}); continue
        if su is None:
            skipped.append({"row": i, "reason": "unparseable signup_date", "text": raw}); continue
        if (row.get(col) or "").strip() and ad is None:
            skipped.append({"row": i, "reason": f"unparseable {col}", "text": raw}); continue
        signups.setdefault(uid, su)
        if ad is not None:
            acts[uid].append(ad)
    if not signups:
        raise InputError(f"no usable rows: all {total} data rows were rejected")
    return signups, acts, skipped, total, col, span


def build(signups, acts, kind, max_periods, span):
    cohorts = defaultdict(list)
    for uid, su in signups.items():
        cohorts[pnum(su, kind)].append(uid)
    active: Dict[str, set] = {}
    last_seen = max(pnum(d, kind) for d in list(signups.values()) + [d for v in acts.values() for d in v])
    for uid, su in signups.items():
        s0 = pnum(su, kind)
        ds = [pnum(d, kind) for d in acts.get(uid, []) if pnum(d, kind) >= s0]
        if span:
            active[uid] = set(range(s0, max(ds) + 1)) if ds else set()
        else:
            active[uid] = set(ds)
        active[uid].add(s0)  # signing up is the period-0 activity
    matrix, sizes = {}, {}
    for c in sorted(cohorts):
        users = cohorts[c]
        sizes[plabel(c, kind)] = len(users)
        row = {}
        for off in range(max_periods + 1):
            if c + off > last_seen:
                break
            a = sum(1 for u in users if (c + off) in active[u])
            row[off] = {"active": a, "total": len(users), "rate": round(a / len(users), 4)}
        matrix[plabel(c, kind)] = row
    avg = {}
    for off in range(max_periods + 1):
        a = sum(r[off]["active"] for r in matrix.values() if off in r)
        t = sum(r[off]["total"] for r in matrix.values() if off in r)
        if t:
            avg[off] = round(a / t, 4)
    return {"period_type": kind, "last_period": plabel(last_seen, kind), "total_users": len(signups),
            "total_cohorts": len(matrix), "cohort_sizes": sizes, "retention_matrix": matrix,
            "average_retention": avg}, cohorts, active


def findings(d, cohorts, active, kind, skipped):
    f = []
    avg, mx = d["average_retention"], d["retention_matrix"]
    if len(avg) < 2:
        return f
    small = [c for c, n in d["cohort_sizes"].items() if n < SMALL_COHORT]
    targets = {1: 0.80, 3: 0.60} if kind == "monthly" else {}
    for off, tgt in targets.items():
        if off not in avg or avg[off] >= tgt:
            continue
        have = {c: r[off]["rate"] for c, r in mx.items() if off in r}
        worst = min(have, key=have.get)
        wc = next(c for c in cohorts if plabel(c, kind) == worst)
        best = max(have, key=have.get)
        lapsed = [u for u in cohorts[wc] if (wc + off) not in active[u]][:5]
        f.append({"rule": f"p{off}-retention",
                  "quote": f"P{off} retention {avg[off]*100:.1f}% (size-weighted over {len(have)} cohorts); weakest cohort {worst} at {have[worst]*100:.1f}% (n={d['cohort_sizes'][worst]})",
                  "threshold": f"{tgt*100:.0f}% at month {off} (heuristic target, see references/saas-metrics-guide.md; no external source)",
                  "fix": f"Contact the lapsed users in {worst} first (e.g. {', '.join(lapsed)}) and ask why they stopped."
                         + (f" Compare that cohort's onboarding/product changes against {best} ({have[best]*100:.1f}%)." if best != worst else "")})
    if len(avg) >= 4:
        ks = sorted(avg)[-3:]
        step = (avg[ks[0]] - avg[ks[-1]]) / (len(ks) - 1)
        if step > 0.05:
            f.append({"rule": "no-flattening",
                      "quote": f"average retention still falling {step*100:.1f} points per period over P{ks[0]}-P{ks[-1]} ({avg[ks[0]]*100:.1f}% -> {avg[ks[-1]]*100:.1f}%)",
                      "threshold": "a curve should flatten; more than 5 points per period late in the curve means no stable core (heuristic)",
                      "fix": f"Segment P{ks[0]}-P{ks[-1]} losses by plan or acquisition channel to find the group that keeps leaving; the curve cannot be called healthy until it flattens."})
    if small:
        f.append({"rule": "small-cohorts", "quote": f"{len(small)} of {len(d['cohort_sizes'])} cohorts have fewer than {SMALL_COHORT} users (e.g. {small[0]} n={d['cohort_sizes'][small[0]]})",
                  "threshold": f"{SMALL_COHORT} users per cohort (heuristic; one user moves a rate by 5 points)",
                  "fix": "Use --cohort-period quarterly to pool users, or wait for more signups before acting on these rows."})
    if skipped:
        s = skipped[0]
        f.append({"rule": "rows-skipped", "quote": f"{len(skipped)} row(s) not used, first: line {s['row']} '{s['text']}' ({s['reason']})",
                  "threshold": "0 skipped rows", "fix": "Correct those rows in the source file and re-run."})
    return f


def render(res):
    d = res["cohorts"]
    rd = res["read"]
    L = [f"Cohort retention ({d['period_type']}), data through {d['last_period']}",
         f"Read: {rd['rows_used']} of {rd['rows_total']} rows, {d['total_users']} users in {d['total_cohorts']} cohorts; activity from '{rd['activity_column']}'"
         + (" (span assumption: active continuously from signup to that date)" if rd["span_assumption"] else ""),
         f"Not read: {len(rd['skipped'])} row(s)"]
    for s in rd["skipped"][:5]:
        L.append(f"  line {s['row']}: {s['reason']} -> {s['text']}")
    mx = d["retention_matrix"]
    cols = min(max(len(r) for r in mx.values()), 13)
    L.append(f"\n{'Cohort':<10}{'Size':>6}" + "".join(f"{'P'+str(i):>7}" for i in range(cols)))
    for c, r in mx.items():
        L.append(f"{c:<10}{d['cohort_sizes'][c]:>6}" + "".join(f"{r[i]['rate']*100:>6.1f}%" if i in r else f"{'':>7}" for i in range(cols)))
    a = d["average_retention"]
    L.append(f"{'Average':<10}{'':>6}" + "".join(f"{a[i]*100:>6.1f}%" if i in a else f"{'':>7}" for i in range(cols)))
    L.append("")
    for i, x in enumerate(res["findings"], 1):
        L.append(f"{i}. [{x['rule']}] {x['quote']}\n   threshold: {x['threshold']}\n   fix: {x['fix']}")
    if res["next_actions"]:
        L.append("\nNext actions:")
        L += [f"  {i}. {x}" for i, x in enumerate(res["next_actions"], 1)]
    L.append(res["verdict"])
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Cohort retention from a user CSV. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("file", help="CSV: user_id, signup_date, and an activity column")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--cohort-period", choices=["weekly", "monthly", "quarterly"], default="monthly")
    ap.add_argument("--max-periods", type=int, default=12)
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    try:
        if a.max_periods < 1:
            raise InputError("--max-periods must be at least 1")
        signups, acts, skipped, total, col, span = load(a.file, a.cohort_period)
        d, cohorts, active = build(signups, acts, a.cohort_period, a.max_periods, span)
        if len(d["average_retention"]) < 2:
            raise InputError(f"no cohort has a full {a.cohort_period} period after signup yet (data ends {d['last_period']}); nothing to measure")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    fnd = findings(d, cohorts, active, a.cohort_period, skipped)
    order = ["rows-skipped", "p1-retention", "p3-retention", "no-flattening", "small-cohorts"]
    res = {"read": {"file": a.file, "rows_total": total, "rows_used": total - len(skipped), "activity_column": col,
                    "span_assumption": span, "skipped": skipped},
           "cohorts": {**d, "retention_matrix": {c: {str(k): v for k, v in r.items()} for c, r in d["retention_matrix"].items()},
                       "average_retention": {str(k): v for k, v in d["average_retention"].items()}},
           "findings": fnd, "next_actions": list(dict.fromkeys(x["fix"] for r in order for x in fnd if x["rule"] == r))[:3],
           "verdict": f"FIX {len(fnd)} issue{'s' if len(fnd) != 1 else ''}" if fnd else "PASS"}
    if fmt == "json":
        print(json.dumps(res, indent=2))
    else:
        res_t = json.loads(json.dumps(res))
        res_t["cohorts"]["retention_matrix"] = {c: {int(k): v for k, v in r.items()} for c, r in res_t["cohorts"]["retention_matrix"].items()}
        res_t["cohorts"]["average_retention"] = {int(k): v for k, v in res_t["cohorts"]["average_retention"].items()}
        print(render(res_t))
    return 1 if fnd else 0


if __name__ == "__main__":
    sys.exit(main())
