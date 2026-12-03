#!/usr/bin/env python3
"""Budget Variance Analyzer.

Actual vs budget (and prior year) per line, with materiality filtering and a
favourable/unfavourable call. Every unfavourable material variance becomes a
finding with the amount to recover. Rows that cannot be parsed are listed, not
counted as zero.

Usage:
    python3 budget_variance_analyzer.py budget_data.json
    python3 budget_variance_analyzer.py budget_data.json --format json
    python3 budget_variance_analyzer.py budget_data.json --threshold-pct 5 --threshold-amt 25000

Exit codes: 0 no unfavourable material variance, 1 findings, 2 unusable input.
"""

import argparse
import math
import sys

from fin_common import InputError, finish, load_json, money

REVENUE = {"revenue", "income", "sales"}
EXPENSE = {"expense", "cost", "cogs", "opex"}


def num_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def parse_rows(data):
    items = data.get("line_items")
    if not isinstance(items, list) or not items:
        raise InputError("'line_items' must be a non-empty list")
    rows, skipped = [], []
    for i, it in enumerate(items, 1):
        label = it.get("name", f"row {i}") if isinstance(it, dict) else f"row {i}"
        if not isinstance(it, dict):
            skipped.append(f"{label}: not an object")
            continue
        t = str(it.get("type", "")).lower()
        if t not in REVENUE | EXPENSE:
            skipped.append(f"{label}: type {it.get('type')!r} must be revenue or expense")
            continue
        if not num_ok(it.get("actual")) or not num_ok(it.get("budget")):
            skipped.append(f"{label}: actual and budget must both be numbers")
            continue
        py = it.get("prior_year")
        rows.append({
            "name": label, "type": "revenue" if t in REVENUE else "expense",
            "department": it.get("department") or "(unassigned)",
            "category": it.get("category") or "(uncategorised)",
            "actual": float(it["actual"]), "budget": float(it["budget"]),
            "prior_year": float(py) if num_ok(py) else None,
        })
    if not rows:
        raise InputError("no usable line items: " + "; ".join(skipped[:5]))
    return rows, skipped


def analyse(rows, thr_pct, thr_amt):
    for r in rows:
        var = r["actual"] - r["budget"]
        r["variance"] = var
        r["variance_pct"] = var / r["budget"] * 100 if r["budget"] else None
        r["py_variance_pct"] = ((r["actual"] - r["prior_year"]) / r["prior_year"] * 100
                                if r["prior_year"] else None)
        if var == 0:
            r["favorability"] = "On budget"
        elif r["type"] == "revenue":
            r["favorability"] = "Favorable" if var > 0 else "Unfavorable"
        else:
            r["favorability"] = "Favorable" if var < 0 else "Unfavorable"
        pct_hit = r["variance_pct"] is None and var != 0 or (
            r["variance_pct"] is not None and abs(r["variance_pct"]) >= thr_pct)
        r["material"] = pct_hit or abs(var) >= thr_amt
    findings = []
    for r in rows:
        if r["material"] and r["favorability"] == "Unfavorable":
            pct = "budget is 0" if r["variance_pct"] is None else f"{r['variance_pct']:+.1f}%"
            if r["type"] == "expense":
                fix = (f"cut {money(abs(r['variance']))} from {r['name']} in the remaining periods, or "
                       f"get a budget amendment approved for {money(r['actual'])}")
            else:
                fix = (f"close the {money(abs(r['variance']))} revenue gap on {r['name']}, or offset it with "
                       f"{money(abs(r['variance']))} of cost cuts to hold net impact")
            findings.append({
                "rule": "unfavorable-material-variance",
                "evidence": f"{r['name']} ({r['department']}): actual {money(r['actual'])} vs budget "
                            f"{money(r['budget'])}, {money(r['variance'])} ({pct}), {r['type']}",
                "threshold": f"|variance| >= {thr_pct:g}% or >= {money(thr_amt)} (your thresholds; defaults are heuristics)",
                "fix": fix, "impact": abs(r["variance"]),
            })
    return findings


def group(rows, key):
    g = {}
    for r in rows:
        d = g.setdefault(r[key], {"actual": 0.0, "budget": 0.0, "variance": 0.0, "lines": 0})
        d["actual"] += r["actual"]
        d["budget"] += r["budget"]
        d["variance"] += r["variance"] if r["type"] == "revenue" else -r["variance"]  # profit impact
        d["lines"] += 1
    return g


def main():
    p = argparse.ArgumentParser(description="Budget variance analysis with materiality filtering.")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--threshold-pct", type=float, default=10.0, help="materiality %% (heuristic default 10)")
    p.add_argument("--threshold-amt", type=float, default=50000.0, help="materiality amount (heuristic default 50000)")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        data = load_json(path, "budget_variance")
        rows, skipped = parse_rows(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    findings = analyse(rows, a.threshold_pct, a.threshold_amt)
    rev = [r for r in rows if r["type"] == "revenue"]
    exp = [r for r in rows if r["type"] == "expense"]
    rv = sum(r["variance"] for r in rev)
    ev = sum(r["variance"] for r in exp)
    summ = {"company": data.get("company"), "period": data.get("period"),
            "revenue_variance": rv, "expense_variance": ev, "net_impact": rv - ev,
            "material_count": sum(r["material"] for r in rows)}
    L = ["BUDGET VARIANCE", f"Read: {len(rows)} of {len(rows) + len(skipped)} line items"
         f" ({len(rev)} revenue, {len(exp)} expense); company {data.get('company') or 'not given'}, "
         f"period {data.get('period') or 'not given'}"]
    for s in skipped:
        L.append("SKIPPED: " + s)
    L.append(f"\nRevenue variance {money(rv)} | Expense variance {money(ev)} | Net impact {money(rv - ev)}")
    L.append("\nMATERIAL LINES")
    for r in rows:
        if r["material"]:
            pct = "n/a" if r["variance_pct"] is None else f"{r['variance_pct']:+.1f}%"
            L.append(f"  {r['name']:<26s} {money(r['variance']):>10s} {pct:>8s}  {r['favorability']}")
    L.append("\nBY DEPARTMENT")
    for k, d in group(rows, "department").items():
        L.append(f"  {k:<22s} profit impact {money(d['variance'])} on budget {money(d['budget'])}")
    result = {"read": {"parsed": len(rows), "skipped": skipped}, "summary": summ,
              "lines": rows, "by_department": group(rows, "department"), "by_category": group(rows, "category"),
              "thresholds": {"pct": a.threshold_pct, "amount": a.threshold_amt}}
    return finish(result, findings, fmt, "\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
