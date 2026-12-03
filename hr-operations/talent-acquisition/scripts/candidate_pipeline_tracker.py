#!/usr/bin/env python3
"""Candidate Pipeline Tracker - funnel conversion, source yield and time metrics
from an ATS export (CSV).

Usage:
    python3 candidate_pipeline_tracker.py pipeline.csv
    python3 candidate_pipeline_tracker.py --input pipeline.csv --format json

Input CSV columns: candidate_id, stage, applied_date (required);
role, source, stage_date (optional). One row per candidate per stage event, or
one row per candidate with the current stage. Stages: Applied, Screened,
Interviewed, Offered, Accepted, Rejected, Withdrawn (case-insensitive).
A candidate counts at every stage up to the furthest one reached.

Benchmarks are internal heuristic starting ranges, not published statistics.
Compare against your own history. Rates are judged only when at least
MIN_BASE candidates reached the previous stage.

Exit codes: 0 no findings, 1 findings (a stage below its heuristic range, or
data problems), 2 unusable input.
"""

import argparse
import csv
import io
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime

STAGE_ORDER = ["Applied", "Screened", "Interviewed", "Offered", "Accepted"]
TERMINAL = ["Rejected", "Withdrawn"]
CANON = {s.lower(): s for s in STAGE_ORDER + TERMINAL}
MIN_BASE = 10

# internal heuristic ranges (low, high) - not sourced statistics
BENCHMARKS = {
    "Screened": (0.40, 0.50),
    "Interviewed": (0.30, 0.40),
    "Offered": (0.15, 0.25),
    "Accepted": (0.80, 0.90),
}
FIXES = {
    "Screened": "Tighten the job ad's must-haves or add a knock-out question so fewer unqualified applicants enter; if too few pass, the ad may be too narrow.",
    "Interviewed": "Hold a calibration session with the hiring manager: agree 3-4 non-negotiable screen criteria with example answers, then re-screen the last 10 rejects against them.",
    "Offered": "Review the last 10 interview debriefs for the common reject reason; if it is the same skill each time, move that check into the screen.",
    "Accepted": "Read the decline reasons of every non-accepting offer; if time between final interview and offer exceeds 5 days, make a verbal offer within 48 hours.",
}


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def parse_date(s):
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def read_rows(path):
    if path == "-":
        raw = sys.stdin.read()
    else:
        if not os.path.isfile(path):
            fail(f"file not found: {path}")
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                raw = f.read()
        except (UnicodeDecodeError, OSError):
            fail(f"cannot read {path} as UTF-8 CSV")
    if not raw.strip():
        fail("input is empty")
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        fail("no CSV header found")
    reader.fieldnames = [h.strip().lower() for h in reader.fieldnames]
    missing = {"candidate_id", "stage", "applied_date"} - set(reader.fieldnames)
    if missing:
        fail("missing required column(s): " + ", ".join(sorted(missing)) + "; found: " + ", ".join(reader.fieldnames))
    rows = [{(k or ""): (v or "").strip() for k, v in r.items()} for r in reader]
    rows = [r for r in rows if any(r.values())]
    if not rows:
        fail("CSV has a header but no data rows")
    return rows


def build_candidates(rows):
    cands = {}
    problems = {"unknown_stage": [], "bad_date": [], "dates_out_of_order": [], "blank_id": 0}
    for n, r in enumerate(rows, 2):
        cid = r["candidate_id"]
        if not cid:
            problems["blank_id"] += 1
            continue
        c = cands.setdefault(cid, {"idx": 0, "stage": "Applied", "source": "", "role": "",
                                   "applied": None, "stage_date": None, "terminal": None})
        raw_stage = r["stage"]
        stage = CANON.get(raw_stage.lower())
        if stage is None:
            problems["unknown_stage"].append(f"row {n}: '{raw_stage}'")
            continue
        for col in ("source", "role"):
            if r.get(col):
                c[col] = r[col]
        ad = parse_date(r["applied_date"])
        if r["applied_date"] and ad is None:
            problems["bad_date"].append(f"row {n}: applied_date '{r['applied_date']}'")
        if ad:
            c["applied"] = ad
        sd = parse_date(r.get("stage_date", ""))
        if r.get("stage_date") and sd is None:
            problems["bad_date"].append(f"row {n}: stage_date '{r['stage_date']}'")
        if stage in TERMINAL:
            c["terminal"] = stage
            continue
        i = STAGE_ORDER.index(stage)
        if i >= c["idx"]:
            c["idx"], c["stage"] = i, stage
            if sd:
                c["stage_date"] = sd
        if sd and ad and sd < ad:
            problems["dates_out_of_order"].append(f"row {n}: stage_date {r['stage_date']} before applied_date {r['applied_date']}")
    if not cands:
        fail("no usable candidate rows (every row had a blank candidate_id)")
    return cands, problems


def funnel(cands):
    counts = [sum(1 for c in cands.values() if c["idx"] >= i) for i in range(len(STAGE_ORDER))]
    out = []
    for i, stage in enumerate(STAGE_ORDER):
        e = {"stage": stage, "count": counts[i]}
        if i:
            base = counts[i - 1]
            e["base"] = base
            if base:
                e["conversion_rate"] = round(counts[i] / base, 3)
            lo, hi = BENCHMARKS[stage]
            e["heuristic_range"] = f"{lo*100:.0f}-{hi*100:.0f}%"
            if base < MIN_BASE:
                e["status"] = f"NOT_JUDGED (only {base} reached the previous stage; need {MIN_BASE})"
            elif e["conversion_rate"] < lo:
                e["status"] = "BELOW_RANGE"
            elif e["conversion_rate"] > hi:
                e["status"] = "ABOVE_RANGE"
            else:
                e["status"] = "IN_RANGE"
        out.append(e)
    return out


def group(cands, key):
    g = defaultdict(lambda: [0] * len(STAGE_ORDER))
    for c in cands.values():
        k = c[key] or "(blank)"
        for i in range(c["idx"] + 1):
            g[k][i] += 1
    res = []
    for k, v in g.items():
        res.append({key: k, "applied": v[0], "screened": v[1], "interviewed": v[2], "offered": v[3],
                    "accepted": v[4], "overall_conversion": round(v[4] / v[0], 3) if v[0] else None})
    res.sort(key=lambda x: (-(x["overall_conversion"] or 0), -x["applied"], x[key]))
    return res


def time_metrics(cands):
    def stats(v):
        if not v:
            return None
        return {"count": len(v), "mean": round(sum(v) / len(v), 1), "median": statistics.median(v),
                "min": min(v), "max": max(v)}
    cur, acc = [], []
    for c in cands.values():
        if c["applied"] and c["stage_date"]:
            d = (c["stage_date"] - c["applied"]).days
            if d >= 0:
                cur.append(d)
                if c["stage"] == "Accepted":
                    acc.append(d)
    return {"days_applied_to_latest_stage": stats(cur), "days_applied_to_accept": stats(acc)}


def analyze(rows):
    cands, problems = build_candidates(rows)
    fn = funnel(cands)
    findings = []
    for e in fn:
        if e.get("status") == "BELOW_RANGE":
            prev = STAGE_ORDER[STAGE_ORDER.index(e["stage"]) - 1]
            findings.append({
                "rule": "stage-below-heuristic-range",
                "quote": f"{prev} -> {e['stage']}: {e['count']} of {e['base']} = {e['conversion_rate']*100:.1f}%",
                "threshold": f"heuristic range {e['heuristic_range']} (internal starting range, not a published benchmark)",
                "fix": FIXES[e["stage"]]})
    if problems["unknown_stage"]:
        findings.append({"rule": "unknown-stage", "quote": "; ".join(problems["unknown_stage"][:3]),
                         "threshold": "stage must be one of " + ", ".join(STAGE_ORDER + TERMINAL),
                         "fix": "Map each ATS stage name to one of the listed stages and re-export; these rows were ignored."})
    if problems["bad_date"]:
        findings.append({"rule": "unparseable-date", "quote": "; ".join(problems["bad_date"][:3]),
                         "threshold": "dates must be YYYY-MM-DD, MM/DD/YYYY or DD/MM/YYYY",
                         "fix": "Re-export dates as YYYY-MM-DD; these values were excluded from time metrics."})
    if problems["dates_out_of_order"]:
        findings.append({"rule": "dates-out-of-order", "quote": "; ".join(problems["dates_out_of_order"][:3]),
                         "threshold": "stage_date must not precede applied_date",
                         "fix": "Correct the dates in the ATS; these rows were excluded from time metrics."})
    stats = {"rows": len(rows), "candidates": len(cands),
             "rejected_or_withdrawn": sum(1 for c in cands.values() if c["terminal"]),
             "rows_ignored_unknown_stage": len(problems["unknown_stage"]),
             "rows_blank_candidate_id": problems["blank_id"]}
    return {"read": stats, "funnel": fn, "by_source": group(cands, "source"), "by_role": group(cands, "role"),
            "time": time_metrics(cands), "findings": findings}


def next_actions(res):
    acts = []
    for f in res["findings"]:
        acts.append(f"{f['rule']}: {f['fix']}")
        if len(acts) == 3:
            break
    return acts


def render(path, r):
    s = r["read"]
    L = [f"Pipeline report: {path}",
         f"Read: {s['rows']} rows, {s['candidates']} candidates ({s['rejected_or_withdrawn']} rejected/withdrawn), "
         f"{s['rows_ignored_unknown_stage']} rows ignored for unknown stage", ""]
    L.append(f"{'Stage':<12}{'Count':>7}{'Rate':>8}  {'Heuristic':<10} Status")
    for e in r["funnel"]:
        rate = f"{e['conversion_rate']*100:.1f}%" if "conversion_rate" in e else "--"
        L.append(f"{e['stage']:<12}{e['count']:>7}{rate:>8}  {e.get('heuristic_range', '--'):<10} {e.get('status', '')}")
    L += ["", "By source (applied / accepted / conversion):"]
    for x in r["by_source"]:
        conv = f"{x['overall_conversion']*100:.1f}%" if x["overall_conversion"] is not None else "--"
        L.append(f"  {x['source']:<22}{x['applied']:>5}{x['accepted']:>5}  {conv}")
    t = r["time"]
    L.append("")
    for k, label in (("days_applied_to_latest_stage", "Days applied -> latest stage"), ("days_applied_to_accept", "Days applied -> accept")):
        v = t[k]
        L.append(f"{label}: " + (f"n={v['count']} median {v['median']} mean {v['mean']} range {v['min']}-{v['max']}" if v
                                 else "no dated rows (missing, not zero)"))
    L.append("")
    if not r["findings"]:
        L.append("PASS: no findings")
        return "\n".join(L)
    L.append(f"FIX {len(r['findings'])} issues")
    for n, f in enumerate(r["findings"], 1):
        L += [f"{n}. [{f['rule']}] {f['quote']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    L += ["", "Next actions:"] + [f"  - {a}" for a in next_actions(r)]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Funnel, source and time metrics from an ATS pipeline CSV.")
    p.add_argument("input", nargs="?", help="pipeline CSV, or - for stdin")
    p.add_argument("--input", "--file", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        p.error("an input CSV is required")
    res = analyze(read_rows(path))
    if a.json or a.format == "json":
        print(json.dumps({"input": path, "verdict": "FIX" if res["findings"] else "PASS", **res,
                          "next_actions": next_actions(res)}, indent=2, default=str))
    else:
        print(render(path, res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
