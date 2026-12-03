#!/usr/bin/env python3
"""Find where win rate differs inside your closed deals (size, cycle, competitor, industry, source).

Needs an outcome (or stage/status) column with won/lost values. Rows with any other outcome are
listed and excluded, never counted as losses. Missing amount/cycle/category values are left out of
that dimension and counted. The 15-point spread rule is a heuristic, not a statistical test; groups
smaller than --min-deals are hidden.

Usage:
    python3 win_loss_analyzer.py closed_deals.csv
    python3 win_loss_analyzer.py --data deals.json --min-deals 5 --format json

Exit codes: 0 no large win-rate gaps, 1 at least one gap to act on, 2 unusable input.
"""

import argparse
import json
import sys
from collections import defaultdict

from deal_io import InputError, first, load_rows, parse_amount

WON = {"won", "closed_won", "closed won", "win", "1", "true", "yes"}
LOST = {"lost", "closed_lost", "closed lost", "loss", "0", "false", "no"}
SPREAD_POINTS = 15  # heuristic: gap between best and worst group worth investigating

LOSS_FIXES = [
    (("price", "pricing", "cost", "budget", "expensive"), "present ROI before price, and agree budget in discovery (qualify Budget >= 3/5 before proposal)"),
    (("compet", "incumbent", "chose"), "ask about alternatives in the first call and build a head-to-head on the buyer's criteria"),
    (("no decision", "status quo", "stalled", "ghost"), "quantify the cost of inaction with the buyer and set a dated next step before each stage exit"),
    (("timing", "delay", "postpone"), "tie the deal to a dated trigger event in discovery; disqualify when none exists"),
    (("feature", "product", "gap", "integration"), "log the gap for product and screen for must-have criteria before the demo"),
]


def outcome(row):
    v = str(first(row, "outcome", "status", "stage") or "").lower().strip()
    return True if v in WON else False if v in LOST else None


def size_bucket(a):
    return "SMB (<$25K)" if a < 25000 else "Mid-market ($25K-$100K)" if a < 100000 else \
        "Enterprise ($100K-$500K)" if a < 500000 else "Strategic ($500K+)"  # heuristic bands


def cycle_bucket(d):
    return "0-30d" if d <= 30 else "31-60d" if d <= 60 else "61-90d" if d <= 90 else "90d+"


def num(v):
    try:
        return float(str(v).strip()) if v is not None else None
    except ValueError:
        return None


def by_dim(deals, key, min_deals):
    groups, missing = defaultdict(lambda: [0, 0]), 0
    for d in deals:
        k = key(d)
        if not k:
            missing += 1
            continue
        groups[k][0 if d["won"] else 1] += 1
    shown, hidden = {}, 0
    for k, (w, l) in groups.items():
        if w + l >= min_deals:
            shown[k] = {"won": w, "lost": l, "total": w + l, "win_rate": round(w / (w + l) * 100, 1)}
        else:
            hidden += 1
    return {"groups": dict(sorted(shown.items(), key=lambda kv: -kv[1]["win_rate"])), "missing": missing, "hidden_small_groups": hidden}


def main():
    ap = argparse.ArgumentParser(description="Win/loss pattern analysis from closed deals.")
    ap.add_argument("data_pos", nargs="?", metavar="FILE", help="closed deals .csv or .json")
    ap.add_argument("--data", "--input", dest="data", help="closed deals .csv or .json (same as FILE)")
    ap.add_argument("--min-deals", type=int, default=3, help="hide groups with fewer deals (default 3)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        if args.min_deals < 1:
            raise InputError("--min-deals must be at least 1")
        rows = load_rows(args.data or args.data_pos)
        if not any(k in r for r in rows for k in ("outcome", "status", "stage")):
            raise InputError("no outcome/status/stage column; columns seen: "
                             + (", ".join(sorted({k for r in rows for k in r})) or "none"))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    deals, skipped = [], []
    for i, r in enumerate(rows, 1):
        o = outcome(r)
        name = str(first(r, "name", "deal_name", "opportunity", "account") or f"row {i}")
        if o is None:
            skipped.append({"deal": name, "outcome": str(first(r, "outcome", "status", "stage") or "")})
            continue
        deals.append({"name": name, "won": o, "amount": parse_amount(first(r, "amount", "acv", "value")),
                      "cycle": num(first(r, "cycle_days", "sales_cycle")),
                      "competitor": first(r, "competitor", "primary_competitor"), "industry": first(r, "industry"),
                      "source": first(r, "lead_source", "source"), "reason": first(r, "loss_reason", "close_reason", "reason")})
    if not deals:
        print(f"ERROR: no row has a won/lost outcome ({len(skipped)} rows had other values, e.g. \"{skipped[0]['outcome']}\")", file=sys.stderr)
        return 2

    won = [d for d in deals if d["won"]]
    lost = [d for d in deals if not d["won"]]
    md = args.min_deals
    dims = {
        "deal_size": by_dim(deals, lambda d: size_bucket(d["amount"]) if d["amount"] is not None else None, md),
        "sales_cycle": by_dim(deals, lambda d: cycle_bucket(d["cycle"]) if d["cycle"] and d["cycle"] > 0 else None, md),
        "competitor": by_dim(deals, lambda d: str(d["competitor"]).strip() if d["competitor"] else None, md),
        "industry": by_dim(deals, lambda d: str(d["industry"]).strip() if d["industry"] else None, md),
        "lead_source": by_dim(deals, lambda d: str(d["source"]).strip() if d["source"] else None, md),
    }
    findings = []
    for name, dd in dims.items():
        g = dd["groups"]
        if len(g) < 2:
            continue
        (bk, b), (wk, w) = next(iter(g.items())), list(g.items())[-1]
        spread = round(b["win_rate"] - w["win_rate"], 1)
        if spread > SPREAD_POINTS:
            findings.append({
                "dimension": name, "spread": spread,
                "finding": f"{bk}: {b['won']}/{b['total']} won ({b['win_rate']}%) vs {wk}: {w['won']}/{w['total']} won ({w['win_rate']}%)",
                "fix": f"pull the {w['lost']} lost {wk} deals, list the shared cause, and either add that check to qualification or stop pursuing {wk} deals that fail it; "
                       f"copy what the {b['won']} {bk} wins had in common"})
    findings.sort(key=lambda f: -f["spread"])
    reasons = defaultdict(lambda: [0, 0.0])
    for d in lost:
        if d["reason"]:
            reasons[str(d["reason"]).strip()][0] += 1
            reasons[str(d["reason"]).strip()][1] += d["amount"] or 0
    loss_reasons = [{"reason": k, "count": c, "value": round(v, 2),
                     "fix": next((f for keys, f in LOSS_FIXES if any(x in k.lower() for x in keys)), "review these deals and add the cause to your stage-exit checks")}
                    for k, (c, v) in sorted(reasons.items(), key=lambda kv: -kv[1][0])]
    summary = {"rows_read": len(rows), "analysed": len(deals), "excluded_unknown_outcome": len(skipped),
               "won": len(won), "lost": len(lost), "win_rate": round(len(won) / len(deals) * 100, 1),
               "won_value": round(sum(d["amount"] or 0 for d in won), 2), "lost_value": round(sum(d["amount"] or 0 for d in lost), 2),
               "deals_without_amount": sum(1 for d in deals if d["amount"] is None),
               "lost_without_reason": sum(1 for d in lost if not d["reason"])}
    actions = [f["fix"] for f in findings[:2]]
    if loss_reasons and len(actions) < 3:
        lr = loss_reasons[0]
        actions.append(f"top loss reason \"{lr['reason']}\" ({lr['count']} of {len(lost)} losses): {lr['fix']}")
    verdict = f"FIX {len(findings)} win-rate gap(s) above {SPREAD_POINTS} points" if findings else "PASS: no group differs by more than 15 win-rate points"
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "summary": summary, "dimensions": dims, "findings": findings,
                          "loss_reasons": loss_reasons, "excluded": skipped, "next_actions": actions[:3]}, indent=2))
        return 1 if findings else 0
    s = summary
    print(f"Read {s['rows_read']} rows: {s['analysed']} analysed ({s['won']} won, {s['lost']} lost), {s['excluded_unknown_outcome']} excluded for an unknown outcome.")
    for k in skipped:
        print(f"  excluded {k['deal']}: outcome \"{k['outcome']}\"")
    print(f"Overall win rate {s['win_rate']}%  won ${s['won_value']:,.0f}  lost ${s['lost_value']:,.0f}  "
          f"({s['deals_without_amount']} deals had no amount; the {SPREAD_POINTS}-point gap rule is a heuristic)")
    for name, dd in dims.items():
        if dd["groups"]:
            print(f"\nBy {name.replace('_', ' ')} (missing {dd['missing']}, hidden small groups {dd['hidden_small_groups']}):")
            for k, v in dd["groups"].items():
                print(f"  {k:<28} {v['won']:>3}W {v['lost']:>3}L  {v['win_rate']:>5.1f}%")
    if loss_reasons:
        print("\nLoss reasons:")
        for lr in loss_reasons:
            print(f"  {lr['reason']:<30} {lr['count']:>3}  ${lr['value']:>12,.0f}")
    if findings:
        print("\nFindings:")
        for f in findings:
            print(f"  - {f['dimension']}: {f['finding']}\n      fix: {f['fix']}")
        print("\nNext actions:")
        for i, a in enumerate(actions[:3], 1):
            print(f"  {i}. {a}")
    print(f"\n{verdict}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
