#!/usr/bin/env python3
"""Score each deal against MEDDPICC or BANT from the 0-5 ratings in your CSV/JSON.

Every dimension is a column holding your rating (0-5). A missing or invalid rating is reported as
missing and the deal is marked INCOMPLETE; it is never scored as zero. The 0-100 score and the
rating bands are heuristics (not a published benchmark) and only appear for complete deals.

Usage:
    python3 deal_scorer.py deals.csv
    python3 deal_scorer.py --data deals.json --mode bant --threshold 65 --format json

Exit codes: 0 every deal complete and at/above threshold, 1 deals below threshold or incomplete,
2 unusable input.
"""

import argparse
import json
import sys

from deal_io import InputError, first, load_rows

MEDDPICC = ["metrics", "economic_buyer", "decision_criteria", "decision_process",
            "paper_process", "identify_pain", "champion", "competition"]
BANT = ["budget", "authority", "need", "timeline"]

# Concrete next step per weak dimension.
FIXES = {
    "metrics": "write the customer's target metric and its baseline into the opportunity, and confirm both with the champion",
    "economic_buyer": "name the person who signs, then ask the champion for a meeting with them this week",
    "decision_criteria": "get the must-have list in writing from the buyer and map each item to a feature or proof point",
    "decision_process": "ask for the step-by-step approval path with dates and owners, then add them to the mutual plan",
    "paper_process": "ask legal/procurement for their redline and security-review steps and start them in parallel",
    "identify_pain": "quantify the cost of the problem with the buyer (hours, dollars or risk per month)",
    "champion": "test the champion: ask them to arrange one meeting with the economic buyer; if they will not, treat the deal as unchampioned",
    "competition": "ask who else is being evaluated and why; prepare a head-to-head on the buyer's criteria",
    "budget": "confirm an approved budget line or the date the budget is decided; get the figure",
    "authority": "identify who signs and whether they have been met; ask for an introduction",
    "need": "restate the need in the buyer's words and get agreement it is a priority this period",
    "timeline": "agree a dated trigger event (contract end, launch date) and work backwards to a close date",
}

# Heuristic bands, not an external benchmark.
BANDS = [(30, "Critical"), (50, "Weak"), (70, "Developing"), (85, "Strong"), (101, "Exceptional")]


def band(score):
    return next(label for hi, label in BANDS if score < hi)


def score_deal(deal, dims):
    ratings, missing, invalid = {}, [], []
    for d in dims:
        raw = first(deal, d)
        if raw is None:
            missing.append(d)
            continue
        try:
            v = float(str(raw).strip())
        except ValueError:
            v = None
        if v is None or not 0 <= v <= 5:
            invalid.append({"dimension": d, "value": str(raw)})
        else:
            ratings[d] = v
    name = first(deal, "deal_name", "name", "opportunity", "account") or "(unnamed deal)"
    out = {"deal_name": str(name), "stage": str(first(deal, "stage") or "not given"),
           "amount": str(first(deal, "amount", "acv") or "not given"),
           "ratings": ratings, "missing": missing, "invalid": invalid, "complete": not (missing or invalid)}
    if out["complete"]:
        total = sum(ratings.values())
        out["score"] = round(total / (5 * len(dims)) * 100, 1)
        out["rating"] = band(out["score"])
        out["weak"] = sorted([d for d, v in ratings.items() if v < 3], key=lambda d: ratings[d])
    return out


def main():
    ap = argparse.ArgumentParser(description="Score deals against MEDDPICC or BANT from 0-5 ratings.")
    ap.add_argument("data_pos", nargs="?", metavar="FILE", help="deals .csv or .json")
    ap.add_argument("--data", "--input", dest="data", help="deals .csv or .json (same as FILE)")
    ap.add_argument("--mode", choices=["meddpicc", "bant"], default="meddpicc")
    ap.add_argument("--threshold", type=float, default=60.0,
                    help="minimum 0-100 score (default 60, a heuristic you should tune)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        rows = load_rows(args.data or args.data_pos)
        dims = MEDDPICC if args.mode == "meddpicc" else BANT
        if not any(d in r for r in rows for d in dims):
            raise InputError(f"none of the {args.mode.upper()} columns found ({', '.join(dims)}); "
                             f"columns seen: {', '.join(sorted({k for r in rows for k in r})) or 'none'}")
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    results = [score_deal(r, dims) for r in rows]
    complete = [r for r in results if r["complete"]]
    below = [r for r in complete if r["score"] < args.threshold]
    incomplete = [r for r in results if not r["complete"]]

    actions = []
    for r in sorted(below, key=lambda r: r["score"]):
        for d in r["weak"][:1]:
            actions.append(f"{r['deal_name']}: {d} is {r['ratings'][d]:g}/5 - {FIXES[d]}")
    for r in incomplete:
        if r["missing"]:
            actions.append(f"{r['deal_name']}: rate {', '.join(r['missing'])} (0-5) so the deal can be scored")
    actions = actions[:3]
    failed = bool(below or incomplete)
    verdict = (f"FIX: {len(below)} below {args.threshold:g}, {len(incomplete)} incomplete of {len(results)} deals"
               if failed else f"PASS: all {len(results)} deals at or above {args.threshold:g}")

    if fmt == "json":
        print(json.dumps({"verdict": verdict, "mode": args.mode, "threshold": args.threshold,
                          "rows_read": len(rows), "deals": results, "next_actions": actions}, indent=2))
        return 1 if failed else 0

    print(f"{args.mode.upper()} scorecard: {len(rows)} rows read, {len(complete)} scored, "
          f"{len(incomplete)} incomplete. Bands and threshold are heuristics.")
    for r in sorted(results, key=lambda r: -r.get("score", -1)):
        print(f"\n{r['deal_name']}  (stage {r['stage']}, amount {r['amount']})")
        if r["complete"]:
            print(f"  score {r['score']}/100 {r['rating']}" + ("  BELOW threshold" if r["score"] < args.threshold else ""))
            for d, v in r["ratings"].items():
                print(f"    {d:<18} {v:g}/5" + ("  WEAK" if v < 3 else ""))
            for d in r["weak"]:
                print(f"  fix {d}: {FIXES[d]}")
        else:
            print("  INCOMPLETE - not scored")
            if r["missing"]:
                print(f"    missing: {', '.join(r['missing'])}")
            for i in r["invalid"]:
                print(f"    invalid {i['dimension']}: \"{i['value']}\" (need a number 0-5)")
    if actions:
        print("\nNext actions:")
        for i, a in enumerate(actions, 1):
            print(f"  {i}. {a}")
    print(f"\n{verdict}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
