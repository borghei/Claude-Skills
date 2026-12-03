#!/usr/bin/env python3
"""Measure sales forecast accuracy and bias per quarter, category and rep.

Reads a forecast-history file (one row per quarter/rep/category) and compares
forecast to actual. Flags quarters whose error exceeds a threshold, consistent
over- or under-forecasting, and reps who are biased, each with a concrete fix.

Usage:
    python3 forecast_analyzer.py forecast_history.csv
    python3 forecast_analyzer.py --data forecast.json --format json --quarters 4

Input columns (CSV header or JSON keys): quarter (or period), forecast
(or forecast_amount), actual (or actual_amount). Optional: category, rep, quota.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import re
import sys
from collections import defaultdict

from common import InputError, blocked, has_column, load_rows, money, num, pick

QUARTER_COLS = ["quarter", "period"]
FORECAST_COLS = ["forecast", "forecast_amount"]
ACTUAL_COLS = ["actual", "actual_amount"]
CATEGORY_COLS = ["category", "forecast_category"]
REP_COLS = ["rep", "rep_name", "owner"]
REP_BIAS_LIMIT = 20.0  # heuristic: a rep off by more than 20% in one direction


def quarter_key(label):
    """Sort Q1-2026 / 2026-Q1 / FY26 Q3 chronologically; unknown labels sort by text."""
    s = str(label)
    q = re.search(r"q\s*([1-4])", s, re.I)
    y = re.search(r"(20\d\d)", s) or re.search(r"(?:fy|-|\s)(\d\d)\b", s, re.I)
    year = int(y.group(1)) if y else 0
    if y and year < 100:
        year += 2000
    return (year, int(q.group(1)) if q else 0, s)


def pct_err(forecast, actual):
    """Signed error vs actual in percent (positive = over-forecast); None if actual is 0."""
    if actual == 0:
        return None
    return (forecast - actual) / actual * 100.0


def analyze(rows, max_quarters, threshold):
    for col, names in (("quarter", QUARTER_COLS), ("forecast", FORECAST_COLS), ("actual", ACTUAL_COLS)):
        if not has_column(rows, names):
            raise InputError(f"missing required column '{col}' (accepted: {', '.join(names)})")

    skipped = []
    q = defaultdict(lambda: {"forecast": 0.0, "actual": 0.0, "rows": 0,
                             "cat": defaultdict(lambda: [0.0, 0.0]),
                             "rep": defaultdict(lambda: [0.0, 0.0])})
    for i, r in enumerate(rows, start=2):
        label = pick(r, QUARTER_COLS)
        fc, ac = num(pick(r, FORECAST_COLS)), num(pick(r, ACTUAL_COLS))
        if label is None or fc is None or ac is None:
            skipped.append({"row": i, "reason": "missing or non-numeric quarter/forecast/actual",
                            "values": {k: v for k, v in r.items() if k is not None}})
            continue
        label = str(label).strip()
        d = q[label]
        d["forecast"] += fc
        d["actual"] += ac
        d["rows"] += 1
        cat = pick(r, CATEGORY_COLS)
        if cat:
            c = d["cat"][str(cat).lower().strip().replace(" ", "_")]
            c[0] += fc
            c[1] += ac
        rep = pick(r, REP_COLS)
        if rep:
            c = d["rep"][str(rep).strip()]
            c[0] += fc
            c[1] += ac
    if not q:
        raise InputError("no row had a numeric forecast and actual for a named quarter")

    labels = sorted(q, key=quarter_key)
    if max_quarters:
        labels = labels[-max_quarters:]
    quarters, findings = [], []
    for lab in labels:
        d = q[lab]
        err = pct_err(d["forecast"], d["actual"])
        rec = {"quarter": lab, "rows": d["rows"], "forecast": round(d["forecast"], 2),
               "actual": round(d["actual"], 2),
               "bias_pct": None if err is None else round(err, 1),
               "abs_error_pct": None if err is None else round(abs(err), 1),
               "categories": {k: {"forecast": round(v[0], 2), "actual": round(v[1], 2),
                                  "bias_pct": None if pct_err(*v) is None else round(pct_err(*v), 1)}
                              for k, v in sorted(d["cat"].items())},
               "reps": {}}
        for rep, (f, a) in sorted(d["rep"].items()):
            e = pct_err(f, a)
            rec["reps"][rep] = {"forecast": round(f, 2), "actual": round(a, 2),
                                "bias_pct": None if e is None else round(e, 1)}
            if e is not None and abs(e) > REP_BIAS_LIMIT:
                word = "over" if e > 0 else "under"
                findings.append({
                    "rule": "rep-bias", "where": f"{lab} / {rep}",
                    "quote": f"forecast {money(f)} vs actual {money(a)} ({e:+.1f}%)",
                    "threshold": f"|bias| > {REP_BIAS_LIMIT:.0f}% (heuristic)",
                    "fix": f"{rep} {word}-forecasts; have the manager review {rep}'s commit deals "
                           f"each week and submit {money(a)} next time at this rate "
                           f"(forecast x {a / f:.2f})." if f else f"{rep} forecast was 0 against {money(a)} actual."})
        if err is None:
            findings.append({
                "rule": "no-actual", "where": lab,
                "quote": f"forecast {money(d['forecast'])}, actual {money(d['actual'])}",
                "threshold": "accuracy is undefined when actual is 0",
                "fix": f"Fill in the actual for {lab} once the quarter closes, or drop the row."})
        elif abs(err) > threshold:
            findings.append({
                "rule": "quarter-error", "where": lab,
                "quote": f"forecast {money(d['forecast'])} vs actual {money(d['actual'])} ({err:+.1f}%)",
                "threshold": f"|error| > {threshold:g}% (set with --threshold; 15 is a heuristic)",
                "fix": f"Forecast should have been {money(d['actual'])}; apply x{d['actual'] / d['forecast']:.2f} "
                       f"to this quarter's method and re-check stage exit criteria for the "
                       f"{'over' if err > 0 else 'under'}-called deals." if d["forecast"] else
                       f"Forecast was 0 against {money(d['actual'])} actual; no forecast was submitted."})
        quarters.append(rec)

    usable = [x for x in quarters if x["bias_pct"] is not None]
    summary = {"quarters_analyzed": len(quarters), "rows_read": len(rows),
               "rows_skipped": len(skipped), "threshold_pct": threshold,
               "mean_abs_error_pct": None, "mean_bias_pct": None, "calibration_factor": None,
               "bias_direction": None, "trend": None}
    if usable:
        summary["mean_abs_error_pct"] = round(sum(x["abs_error_pct"] for x in usable) / len(usable), 1)
        summary["mean_bias_pct"] = round(sum(x["bias_pct"] for x in usable) / len(usable), 1)
        tf = sum(x["forecast"] for x in usable)
        ta = sum(x["actual"] for x in usable)
        if len(usable) >= 2 and tf > 0:
            summary["calibration_factor"] = round(ta / tf, 3)
        summary["bias_direction"] = ("over-forecasting" if all(x["bias_pct"] > 0 for x in usable)
                                     else "under-forecasting" if all(x["bias_pct"] < 0 for x in usable)
                                     else "mixed")
        if len(usable) >= 3 and summary["bias_direction"] != "mixed":
            findings.append({
                "rule": "consistent-bias", "where": f"{usable[0]['quarter']}..{usable[-1]['quarter']}",
                "quote": f"{len(usable)} of {len(usable)} quarters {summary['bias_direction']}, "
                         f"mean bias {summary['mean_bias_pct']:+.1f}%",
                "threshold": "same direction in every analysed quarter (3+ quarters)",
                "fix": f"Multiply the raw forecast by {summary['calibration_factor']} "
                       f"(total actual / total forecast across these quarters) until the stage weights are re-tuned."})
        if len(usable) >= 2:
            summary["trend"] = ("improving" if usable[-1]["abs_error_pct"] < usable[0]["abs_error_pct"]
                                else "worsening" if usable[-1]["abs_error_pct"] > usable[0]["abs_error_pct"]
                                else "flat")
    if skipped:
        findings.append({
            "rule": "unreadable-rows", "where": f"rows {', '.join(str(s['row']) for s in skipped[:5])}",
            "quote": json.dumps(skipped[0]["values"])[:120],
            "threshold": "each row needs quarter, numeric forecast, numeric actual",
            "fix": "Correct or delete these rows; they were left out of every figure above."})
    return {"summary": summary, "quarters": quarters, "skipped_rows": skipped, "findings": findings}


def next_actions(res):
    acts, rules = [], {f["rule"] for f in res["findings"]}
    s = res["summary"]
    if "consistent-bias" in rules:
        acts.append(f"Apply calibration factor {s['calibration_factor']} to next quarter's raw forecast.")
    if "quarter-error" in rules:
        worst = max((q for q in res["quarters"] if q["abs_error_pct"] is not None), key=lambda q: q["abs_error_pct"])
        acts.append(f"Review how {worst['quarter']} was called ({worst['bias_pct']:+.1f}%): the largest miss.")
    if "rep-bias" in rules:
        acts.append("Run a deal-by-deal commit review with the biased reps listed under findings.")
    if "unreadable-rows" in rules:
        acts.append("Fix the unreadable rows and re-run.")
    return acts[:3]


def render_text(res):
    s, out = res["summary"], []
    out.append(f"Read {s['rows_read']} rows, {s['rows_skipped']} skipped; {s['quarters_analyzed']} quarter(s).")
    out.append("")
    out.append("| Quarter | Forecast | Actual | Bias % | Abs error % |")
    out.append("|---|---:|---:|---:|---:|")
    for q in res["quarters"]:
        b = "n/a" if q["bias_pct"] is None else f"{q['bias_pct']:+.1f}"
        a = "n/a" if q["abs_error_pct"] is None else f"{q['abs_error_pct']:.1f}"
        out.append(f"| {q['quarter']} | {money(q['forecast'])} | {money(q['actual'])} | {b} | {a} |")
    if s["mean_abs_error_pct"] is not None:
        out.append("")
        out.append(f"Mean absolute error {s['mean_abs_error_pct']}%, mean bias {s['mean_bias_pct']:+}% "
                   f"({s['bias_direction']}); trend {s['trend'] or 'n/a (need 2+ quarters)'}; "
                   f"calibration factor {s['calibration_factor'] if s['calibration_factor'] else 'n/a (need 2+ quarters)'}.")
    for q in res["quarters"]:
        if q["categories"]:
            out.append("")
            out.append(f"{q['quarter']} by category:")
            for c, v in q["categories"].items():
                b = "n/a" if v["bias_pct"] is None else f"{v['bias_pct']:+.1f}%"
                out.append(f"  - {c}: forecast {money(v['forecast'])}, actual {money(v['actual'])}, bias {b}")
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
    p = argparse.ArgumentParser(description="Measure forecast accuracy and bias from a forecast-history CSV/JSON.")
    p.add_argument("input", nargs="?", help="forecast history .csv or .json")
    p.add_argument("--data", dest="data", help="same as the positional input")
    p.add_argument("--quarters", type=int, default=None, help="only the most recent N quarters")
    p.add_argument("--threshold", type=float, default=15.0,
                   help="max acceptable absolute error in percent per quarter (default 15, a heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.data or a.input
    if not path:
        return blocked("no input file given (pass a .csv or .json path)")
    if a.quarters is not None and a.quarters < 1:
        return blocked("--quarters must be 1 or more")
    try:
        res = analyze(load_rows(path), a.quarters, a.threshold)
    except InputError as exc:
        return blocked(str(exc))
    res["next_actions"] = next_actions(res)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issue(s)"
    if a.json or a.format == "json":
        print(json.dumps(res, indent=2))
    else:
        print(render_text(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
