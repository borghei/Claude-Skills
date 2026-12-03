#!/usr/bin/env python3
"""Check an opportunity export for coverage, forecast gap, stale close dates and aging deals.

Reads CSV/JSON rows with stage, amount and (optionally) close_date, stage_date, created_date.
Stage probabilities and aging limits are the heuristic defaults documented in SKILL.md, not a
published benchmark. Rows with an unknown stage or no amount are listed and left out of the sums.

Usage:
    python3 pipeline_analyzer.py opportunities.csv --quota 2500000
    python3 pipeline_analyzer.py --data opps.json --quota 900000 --period late --as-of 2026-03-01 --format json

Exit codes: 0 no findings, 1 findings (coverage below the minimum, forecast gap, stale or
missing close dates, aging deals), 2 unusable input.
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime

from deal_io import InputError, first, load_rows, parse_amount, parse_date

STAGES = ["prospect", "discovery", "demo", "evaluation", "proposal", "negotiation", "closed_won", "closed_lost"]
PROB = {"prospect": .10, "discovery": .20, "demo": .40, "evaluation": .40, "proposal": .60,
        "negotiation": .80, "closed_won": 1.0, "closed_lost": 0.0}
AGING_DAYS = {"prospect": 14, "discovery": 21, "demo": 14, "evaluation": 21, "proposal": 14, "negotiation": 21}
MIN_COVERAGE = {"early": 4.0, "mid": 3.0, "late": 1.5}  # heuristic coverage targets from SKILL.md


def normalize_stage(raw):
    if raw is None:
        return None
    s = str(raw).lower().strip().replace(" ", "_").replace("/", "_")
    if "won" in s:
        return "closed_won"
    if "lost" in s:
        return "closed_lost"
    return next((k for k in STAGES if k in s), None)


def analyze(rows, quota, period, as_of):
    r = {"rows_read": len(rows), "open_deals": 0, "pipeline": 0.0, "weighted": 0.0, "quota": quota,
         "stages": {}, "findings": [], "skipped": [], "won": 0, "lost": 0, "cycle_days": []}
    stage_n, stage_v = defaultdict(int), defaultdict(float)
    no_stage_date = 0
    for i, row in enumerate(rows, 1):
        name = str(first(row, "name", "deal_name", "opportunity", "account") or f"row {i}")
        raw_stage = first(row, "stage")
        stage = normalize_stage(raw_stage)
        amount = parse_amount(first(row, "amount", "acv", "value"))
        if stage is None:
            r["skipped"].append({"deal": name, "reason": f"unknown stage \"{raw_stage}\"" if raw_stage else "no stage"})
            continue
        created = parse_date(first(row, "created_date", "create_date"))
        close = parse_date(first(row, "close_date", "expected_close"))
        if stage == "closed_won":
            r["won"] += 1
            if created and close and close > created:
                r["cycle_days"].append((close - created).days)
            continue
        if stage == "closed_lost":
            r["lost"] += 1
            continue
        if amount is None:
            r["skipped"].append({"deal": name, "reason": f"amount missing or invalid (\"{first(row, 'amount', 'acv', 'value')}\")"})
            continue
        r["open_deals"] += 1
        r["pipeline"] += amount
        r["weighted"] += amount * PROB[stage]
        stage_n[stage] += 1
        stage_v[stage] += amount
        if close is None:
            r["findings"].append({"deal": name, "rule": "close date missing",
                                  "fix": f"set a realistic close_date for {name} or move it out of the period"})
        elif close < as_of:
            r["findings"].append({"deal": name, "rule": "close date in the past",
                                  "quote": close.strftime("%Y-%m-%d"),
                                  "fix": f"move {name} to a date you can defend, or close it lost (as of {as_of:%Y-%m-%d})"})
        sd = parse_date(first(row, "stage_date", "last_stage_change"))
        if sd is None:
            no_stage_date += 1
        elif (as_of - sd).days > AGING_DAYS[stage]:
            r["findings"].append({"deal": name, "rule": f"{(as_of - sd).days} days in {stage} (limit {AGING_DAYS[stage]}, heuristic)",
                                  "fix": f"agree a dated next step with the buyer for {name} this week, or drop it a stage"})
    r["no_stage_date"] = no_stage_date
    for s in sorted(stage_n, key=STAGES.index):
        r["stages"][s] = {"count": stage_n[s], "value": round(stage_v[s], 2), "probability": PROB[s],
                          "weighted": round(stage_v[s] * PROB[s], 2)}
    r["coverage"] = round(r["pipeline"] / quota, 2)
    r["weighted_coverage"] = round(r["weighted"] / quota, 2)
    need = MIN_COVERAGE[period]
    r["min_coverage"] = need
    if r["coverage"] < need:
        short = need * quota - r["pipeline"]
        r["findings"].append({"deal": "(pipeline)", "rule": f"coverage {r['coverage']}x is below {need}x for the {period} of the quarter (heuristic)",
                              "fix": f"add ${short:,.0f} of qualified open pipeline"})
    gap = quota - r["weighted"]
    decided = r["won"] + r["lost"]
    r["win_rate"] = round(r["won"] / decided * 100, 1) if decided else None
    r["avg_cycle_days"] = round(sum(r["cycle_days"]) / len(r["cycle_days"]), 1) if r["cycle_days"] else None
    r["gap_to_quota"] = round(max(gap, 0), 2)
    if gap > 0:
        fix = f"close ${gap:,.0f} more weighted value"
        if r["win_rate"]:
            fix += f"; at the observed {r['win_rate']}% win rate that needs about ${gap / (r['win_rate'] / 100):,.0f} of additional open pipeline"
        else:
            fix += "; no won/lost history in the file, so win rate is unknown"
        r["findings"].append({"deal": "(forecast)", "rule": f"weighted forecast ${r['weighted']:,.0f} is below quota ${quota:,.0f}", "fix": fix})
    del r["cycle_days"]
    return r


def main():
    ap = argparse.ArgumentParser(description="Pipeline coverage, forecast gap and hygiene check.")
    ap.add_argument("data_pos", nargs="?", metavar="FILE", help="opportunities .csv or .json")
    ap.add_argument("--data", "--input", dest="data", help="opportunities .csv or .json (same as FILE)")
    ap.add_argument("--quota", type=float, required=True, help="quota for the period, in the same currency as amounts (no default)")
    ap.add_argument("--period", choices=["early", "mid", "late"], default="mid",
                    help="where in the quarter you are; sets the minimum coverage 4x/3x/1.5x (default mid)")
    ap.add_argument("--as-of", help="date for aging and stale close dates, YYYY-MM-DD (default today)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        if args.quota <= 0:
            raise InputError("--quota must be greater than 0")
        as_of = datetime.now()
        if args.as_of:
            as_of = parse_date(args.as_of)
            if as_of is None:
                raise InputError(f"--as-of '{args.as_of}' is not a date (use YYYY-MM-DD)")
        rows = load_rows(args.data or args.data_pos)
        if not any(k in r for r in rows for k in ("stage", "amount", "acv", "value")):
            raise InputError("no stage/amount columns found; columns seen: "
                             + (", ".join(sorted({k for r in rows for k in r})) or "none"))
        res = analyze(rows, args.quota, args.period, as_of)
        if res["open_deals"] == 0 and not res["won"] and not res["lost"]:
            raise InputError("no usable rows: every row had an unknown stage or no amount")
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    fnd = res["findings"]
    actions = [f"{f['deal']}: {f['fix']}" for f in fnd if f["deal"].startswith("(")][:3] or [f"{f['deal']}: {f['fix']}" for f in fnd][:3]
    verdict = f"FIX {len(fnd)} issue(s)" if fnd else "PASS: coverage, forecast and hygiene all clear"
    if fmt == "json":
        print(json.dumps({"verdict": verdict, **res, "next_actions": actions}, indent=2))
        return 1 if fnd else 0
    print(f"Read {res['rows_read']} rows: {res['open_deals']} open, {res['won']} won, {res['lost']} lost, {len(res['skipped'])} skipped. "
          "Stage probabilities and limits are heuristic defaults.")
    for s in res["skipped"]:
        print(f"  skipped {s['deal']}: {s['reason']}")
    if res["no_stage_date"]:
        print(f"  {res['no_stage_date']} open deal(s) have no stage_date, so aging was not checked for them")
    print(f"\nPipeline ${res['pipeline']:,.2f}  weighted ${res['weighted']:,.2f}  quota ${res['quota']:,.2f}")
    print(f"Coverage {res['coverage']}x (minimum {res['min_coverage']}x for {args.period}), weighted {res['weighted_coverage']}x")
    for s, d in res["stages"].items():
        print(f"  {s:<12} {d['count']:>3} deals  ${d['value']:>14,.2f}  p={d['probability']:.0%}  weighted ${d['weighted']:>13,.2f}")
    print(f"Win rate: {res['win_rate'] if res['win_rate'] is not None else 'n/a (no won/lost rows)'}"
          f"  Avg cycle: {res['avg_cycle_days'] if res['avg_cycle_days'] is not None else 'n/a'}")
    if fnd:
        print("\nFindings:")
        for f in fnd:
            q = f" \"{f['quote']}\"" if f.get("quote") else ""
            print(f"  - {f['deal']}: {f['rule']}{q}\n      fix: {f['fix']}")
        print("\nNext actions:")
        for i, a in enumerate(actions, 1):
            print(f"  {i}. {a}")
    print(f"\n{verdict}")
    return 1 if fnd else 0


if __name__ == "__main__":
    sys.exit(main())
