#!/usr/bin/env python3
"""MRR Calculator.

Reads a subscription CSV and reports MRR, ARR, new / expansion / contraction /
churned MRR, churn, net revenue retention and the SaaS quick ratio for one
month, with findings that quote the numbers and say what to do.

Columns (header row required; lines starting with # are ignored):
  customer_id, plan, start_date                      required
  mrr  (or amount_cents, or amount)                  required, one of the three
  end_date, status                                   optional
A customer may have several rows (plan changes). Where rows overlap in time,
the row with the latest start_date is the customer's current plan. A row is
active from start_date up to, but not including, end_date.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 mrr_calculator.py subscriptions.csv
    python3 mrr_calculator.py subscriptions.csv --period 2025-06 --breakdown
    python3 mrr_calculator.py subscriptions.csv --all-periods --format json
"""

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

ENDED = {"churned", "cancelled", "canceled", "ended", "expired"}


class InputError(Exception):
    pass


def parse_date(s: Optional[str]) -> Optional[datetime]:
    if not s or not s.strip():
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


def load_subscriptions(path: str):
    """Return (rows, skipped, total_data_rows). Raises InputError."""
    try:
        with open(path, "r", newline="", encoding="utf-8") as f:
            lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not lines:
        raise InputError(f"{path} is empty")
    reader = csv.DictReader(lines)
    fields = [(h or "").strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = fields
    need = {"customer_id", "plan", "start_date"}
    if not need.issubset(fields) or not ({"mrr", "amount_cents", "amount"} & set(fields)):
        miss = sorted(need - set(fields))
        if not ({"mrr", "amount_cents", "amount"} & set(fields)):
            miss.append("mrr|amount_cents|amount")
        raise InputError(f"missing required column(s): {', '.join(miss)} (header seen: {', '.join(fields)[:80]})")
    rows, skipped, total = [], [], 0
    for i, row in enumerate(reader, start=2):
        total += 1
        raw = ",".join(str(v) for v in row.values() if v is not None)[:70]
        cid = (row.get("customer_id") or "").strip()
        if not cid:
            skipped.append({"row": i, "reason": "empty customer_id", "text": raw})
            continue
        try:
            if row.get("mrr") not in (None, ""):
                mrr = float(row["mrr"])
            elif row.get("amount_cents") not in (None, ""):
                mrr = float(row["amount_cents"]) / 100.0
            else:
                mrr = float(row.get("amount") or "")
        except ValueError:
            skipped.append({"row": i, "reason": "non-numeric amount", "text": raw})
            continue
        if mrr < 0:
            skipped.append({"row": i, "reason": "negative amount", "text": raw})
            continue
        start = parse_date(row.get("start_date"))
        if start is None:
            skipped.append({"row": i, "reason": "unparseable start_date", "text": raw})
            continue
        end_raw = (row.get("end_date") or "").strip()
        end = parse_date(end_raw)
        if end_raw and end is None:
            skipped.append({"row": i, "reason": "unparseable end_date", "text": raw})
            continue
        status = (row.get("status") or "active").strip().lower()
        if status in ENDED and end is None:
            skipped.append({"row": i, "reason": f"status '{status}' but no end_date, cannot place the churn month", "text": raw})
            continue
        if end is not None and end < start:
            skipped.append({"row": i, "reason": "end_date before start_date", "text": raw})
            continue
        rows.append({"customer_id": cid, "plan": (row.get("plan") or "unknown").strip() or "unknown",
                     "mrr": mrr, "start": start, "end": end})
    return rows, skipped, total


def state_at(subs: List[Dict], target: datetime) -> Dict[str, Dict]:
    """Current subscription row per customer at target (latest start wins)."""
    cur: Dict[str, Dict] = {}
    for s in subs:
        if s["start"] <= target and (s["end"] is None or s["end"] > target):
            c = cur.get(s["customer_id"])
            if c is None or s["start"] > c["start"]:
                cur[s["customer_id"]] = s
    return cur


def month_bounds(period: str):
    y, m = int(period[:4]), int(period[5:7])
    start = datetime(y, m, 1)
    end = (datetime(y + 1, 1, 1) if m == 12 else datetime(y, m + 1, 1)) - timedelta(days=1)
    return start, end


def components(subs: List[Dict], period: str) -> Dict[str, Any]:
    pstart, pend = month_bounds(period)
    beg = state_at(subs, pstart - timedelta(days=1))
    end = state_at(subs, pend)
    bm = sum(s["mrr"] for s in beg.values())
    em = sum(s["mrr"] for s in end.values())
    new = {c: s for c, s in end.items() if c not in beg}
    lost = {c: s for c, s in beg.items() if c not in end}
    exp = con = 0.0
    for c in beg:
        if c in end:
            d = end[c]["mrr"] - beg[c]["mrr"]
            exp += max(d, 0)
            con += max(-d, 0)
    new_m = sum(s["mrr"] for s in new.values())
    lost_m = sum(s["mrr"] for s in lost.values())
    out = lost_m + con
    have_base = bm > 0
    return {
        "period": period,
        "beginning_mrr": round(bm, 2), "ending_mrr": round(em, 2), "arr": round(em * 12, 2),
        "new_mrr": round(new_m, 2), "expansion_mrr": round(exp, 2),
        "contraction_mrr": round(con, 2), "churned_mrr": round(lost_m, 2),
        "net_new_mrr": round(new_m + exp - out, 2),
        "beginning_customers": len(beg), "ending_customers": len(end),
        "new_customers": len(new), "churned_customers": len(lost),
        "gross_churn_rate": round(out / bm, 4) if have_base else None,
        "net_revenue_retention": round((bm + exp - out) / bm, 4) if have_base else None,
        "mom_growth_rate": round((em - bm) / bm, 4) if have_base else None,
        "saas_quick_ratio": round((new_m + exp) / out, 2) if out > 0 else None,
        "arpu": round(em / len(end), 2) if end else None,
        "_lost": sorted(((c, s["plan"], s["mrr"]) for c, s in lost.items()), key=lambda t: -t[2]),
    }


def breakdown(subs: List[Dict], period: str) -> Dict[str, Dict]:
    _, pend = month_bounds(period)
    data = defaultdict(lambda: {"mrr": 0.0, "customers": 0})
    for s in state_at(subs, pend).values():
        data[s["plan"]]["mrr"] += s["mrr"]
        data[s["plan"]]["customers"] += 1
    total = sum(d["mrr"] for d in data.values())
    return {p: {"mrr": round(d["mrr"], 2), "customers": d["customers"],
                "arpu": round(d["mrr"] / d["customers"], 2),
                "mix_pct": round(d["mrr"] / total * 100, 1) if total else None}
            for p, d in sorted(data.items())}


def findings_for(m: Dict[str, Any], skipped: List[Dict]) -> List[Dict[str, str]]:
    f = []
    lost = m["_lost"]
    if m["gross_churn_rate"] is None:
        f.append({"rule": "no-baseline", "quote": f"beginning MRR for {m['period']} is 0",
                  "threshold": "needs MRR at the end of the previous month",
                  "fix": "Pick a later --period, or confirm the file includes subscriptions that started before this month."})
    else:
        if m["gross_churn_rate"] > 0.05:
            top = ", ".join(f"{c} ({p}, {v:,.2f})" for c, p, v in lost[:3]) or "contraction only"
            f.append({"rule": "gross-churn",
                      "quote": f"gross churn {m['gross_churn_rate']*100:.1f}% = ({m['churned_mrr']:,.2f} churned + {m['contraction_mrr']:,.2f} contraction) / {m['beginning_mrr']:,.2f} beginning MRR",
                      "threshold": "5% a month (heuristic, not a sourced benchmark)",
                      "fix": f"Interview the largest losses first: {top}. Run again with --breakdown to see which plan leaks."})
        nrr = m["net_revenue_retention"]
        if nrr < 1.0:
            gap = m["beginning_mrr"] * (1 - nrr)
            f.append({"rule": "nrr-below-100",
                      "quote": f"NRR {nrr*100:.1f}% (expansion {m['expansion_mrr']:,.2f} vs losses {m['churned_mrr']+m['contraction_mrr']:,.2f})",
                      "threshold": "100% (existing customers should not shrink revenue; general rule)",
                      "fix": f"Existing customers need {gap:,.2f} more expansion MRR a month, or {gap:,.2f} less churn, to reach 100%."})
    qr = m["saas_quick_ratio"]
    if qr is not None and qr < 2:
        f.append({"rule": "quick-ratio", "quote": f"quick ratio {qr} = (new {m['new_mrr']:,.2f} + expansion {m['expansion_mrr']:,.2f}) / losses {m['churned_mrr']+m['contraction_mrr']:,.2f}",
                  "threshold": "2 (heuristic; growth stalls below 1)",
                  "fix": f"To reach 2, inflows must be {2*(m['churned_mrr']+m['contraction_mrr']):,.2f} (now {m['new_mrr']+m['expansion_mrr']:,.2f}) at current losses, or losses at most {(m['new_mrr']+m['expansion_mrr'])/2:,.2f} at current inflows."})
    if skipped:
        s = skipped[0]
        f.append({"rule": "rows-skipped", "quote": f"{len(skipped)} row(s) not used, first: line {s['row']} '{s['text']}' ({s['reason']})",
                  "threshold": "0 skipped rows (skipped MRR is missing from every total)",
                  "fix": "Correct those rows in the source file (see the list under 'not read') and re-run."})
    return f


def next_actions(f: List[Dict[str, str]]) -> List[str]:
    order = ["rows-skipped", "no-baseline", "gross-churn", "nrr-below-100", "quick-ratio"]
    return [x["fix"] for r in order for x in f if x["rule"] == r][:3]


def n(v, pct=False):
    if v is None:
        return "n/a"
    return f"{v*100:.1f}%" if pct else f"{v:,.2f}"


def render_text(res: Dict[str, Any]) -> str:
    m = res["metrics"]
    L = [f"SaaS MRR report {m['period']} (amounts in the currency of the input file)",
         f"Read: {res['read']['rows_used']} of {res['read']['rows_total']} rows; "
         f"{len(res['read']['skipped'])} not read"]
    for s in res["read"]["skipped"][:5]:
        L.append(f"  not read: line {s['row']}: {s['reason']} -> {s['text']}")
    L += ["", f"MRR            {n(m['ending_mrr'])}", f"ARR            {n(m['arr'])}",
          f"Beginning MRR  {n(m['beginning_mrr'])}", f"Net new MRR    {n(m['net_new_mrr'])}",
          f"  new          {n(m['new_mrr'])} ({m['new_customers']} customers)",
          f"  expansion    {n(m['expansion_mrr'])}",
          f"  contraction  -{n(m['contraction_mrr'])}",
          f"  churned      -{n(m['churned_mrr'])} ({m['churned_customers']} customers)",
          f"Gross churn    {n(m['gross_churn_rate'], True)}", f"NRR            {n(m['net_revenue_retention'], True)}",
          f"MoM growth     {n(m['mom_growth_rate'], True)}",
          f"Quick ratio    {m['saas_quick_ratio'] if m['saas_quick_ratio'] is not None else 'n/a (no losses)'}",
          f"Customers      {m['ending_customers']}  ARPU {n(m['arpu'])}"]
    if res.get("breakdown"):
        L.append("\nBy plan:")
        for p, d in res["breakdown"].items():
            L.append(f"  {p:<14}{d['mrr']:>12,.2f}{d['customers']:>6} customers{n(d['mix_pct']) if d['mix_pct'] is None else format(d['mix_pct'], '.1f')+'%':>8}")
    if res.get("history"):
        L.append("\nHistory (period, MRR, net new, gross churn):")
        for h in res["history"]:
            L.append(f"  {h['period']}  {h['ending_mrr']:>12,.2f}  {h['net_new_mrr']:>10,.2f}  {n(h['gross_churn_rate'], True):>7}")
    L.append("")
    for i, x in enumerate(res["findings"], 1):
        L.append(f"{i}. [{x['rule']}] {x['quote']}\n   threshold: {x['threshold']}\n   fix: {x['fix']}")
    if res["next_actions"]:
        L.append("\nNext actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L.append(res["verdict"])
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="MRR, ARR, churn, NRR and quick ratio from a subscription CSV. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("file", help="subscription CSV (customer_id, plan, mrr|amount_cents, start_date, end_date, status)")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--period", help="month to analyze, YYYY-MM (default: latest month with activity in the file)")
    ap.add_argument("--breakdown", action="store_true", help="add MRR by plan")
    ap.add_argument("--all-periods", action="store_true", help="add a month-by-month history (findings still judge the latest month)")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        subs, skipped, total = load_subscriptions(args.file)
        if not subs:
            raise InputError(f"no usable rows: all {total} data rows were rejected (first: {skipped[0]['reason'] if skipped else 'none present'})")
        months = sorted({d.strftime("%Y-%m") for s in subs for d in (s["start"], s["end"]) if d})
        period = args.period or months[-1]
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
            raise InputError(f"--period must be YYYY-MM, got '{period}'")
        m = components(subs, period)
        if m["beginning_customers"] == 0 and m["ending_customers"] == 0:
            raise InputError(f"no subscriptions are active in {period}; file covers {months[0]} to {months[-1]}")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    res: Dict[str, Any] = {"read": {"file": args.file, "rows_total": total, "rows_used": len(subs), "skipped": skipped}}
    f = findings_for(m, skipped)
    res["metrics"] = {k: v for k, v in m.items() if not k.startswith("_")}
    if args.breakdown:
        res["breakdown"] = breakdown(subs, period)
    if args.all_periods:
        res["history"] = [{k: v for k, v in components(subs, p).items() if not k.startswith("_")} for p in months]
    res["findings"] = f
    res["next_actions"] = next_actions(f)
    res["verdict"] = f"FIX {len(f)} issue{'s' if len(f) != 1 else ''}" if f else "PASS"
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 1 if f else 0


if __name__ == "__main__":
    sys.exit(main())
