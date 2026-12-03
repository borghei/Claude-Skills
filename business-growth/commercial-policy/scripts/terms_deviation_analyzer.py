#!/usr/bin/env python3
"""
terms_deviation_analyzer.py - find which commercial terms deviate from standard, and by how much.

Reads a deals CSV. "Standard" is what you pass on the command line (defaults: 0% discount,
Net 30, 12 months, 1.0x liability cap), and the report prints the standard it used. A term whose
column is absent is reported as not analysed. Blank cells are missing, not zero.

Deals CSV columns (all optional except deal_id): deal_id, discount_pct, payment_terms_days,
contract_length_months, liability_cap_multiplier, mfn_requested, custom_legal_terms,
custom_sla, segment.

Usage:
    python3 scripts/terms_deviation_analyzer.py --deals deals.csv
    python3 scripts/terms_deviation_analyzer.py --deals deals.csv --standard-payment-days 45 --format json

Exit codes: 0 no pattern crosses a review threshold, 1 at least one does, 2 unusable input.
Review thresholds are internal heuristics (rates of deals), not external benchmarks.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy_common import InputError, read_deals  # noqa: E402

# Heuristic review thresholds (share of deals). Internal rules of thumb, not benchmarks.
T_DISCOUNT_ALL, T_DISCOUNT_MED = 0.70, 25.0
T_PAYMENT, T_TERM, T_LIAB, T_MFN, T_LEGAL, T_SLA = 0.30, 0.40, 0.20, 0.10, 0.20, 0.20
SMALL_SAMPLE = 10


def pct(a: int, b: int) -> float:
    return round(100 * a / b, 1)


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * (p / 100)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def g(x: float) -> str:
    return f"{x:g}"


def numeric_pattern(term: str, col: str, rows: list[dict], std: float, unit: str, threshold: float, fix: str, step: float = 1) -> dict[str, Any] | None:
    vals = [r[col] for r in rows if r.get(col) is not None]
    if not vals:
        return None
    devs = [v - std for v in vals if v > std]
    rate = len(devs) / len(vals)
    pat: dict[str, Any] = {
        "term": term, "standard": f"{g(std)}{unit}", "deals_with_value": len(vals), "deviations": len(devs),
        "rate_pct": pct(len(devs), len(vals)), "action": False,
        "median_over_standard": round(statistics.median(devs), 1) if devs else 0,
        "p90_over_standard": round(percentile(devs, 90), 1) if devs else 0,
        "max_over_standard": round(max(devs), 1) if devs else 0,
        "worst_deals": [(r["deal_id"], r[col]) for r in sorted((r for r in rows if r.get(col) is not None and r[col] > std), key=lambda r: -r[col])[:3]],
        "finding": "", "fix": "",
    }
    if devs and rate > threshold:
        pat["action"] = True
        pat["finding"] = f"{pat['rate_pct']}% of deals exceed the standard {g(std)}{unit} (review threshold {int(threshold*100)}%, heuristic); median overshoot {g(pat['median_over_standard'])}{unit}, worst {pat['worst_deals'][0][0]} at {g(pat['worst_deals'][0][1])}{unit}"
        pat["fix"] = fix.format(p90=g(math.ceil((std + pat["p90_over_standard"]) / step) * step), std=g(std))
    return pat


def flag_pattern(term: str, col: str, rows: list[dict], threshold: float, fix: str) -> dict[str, Any] | None:
    vals = [r for r in rows if r.get(col) is not None]
    if not vals:
        return None
    hits = [r for r in vals if r[col]]
    rate = len(hits) / len(vals)
    pat = {"term": term, "standard": "no", "deals_with_value": len(vals), "deviations": len(hits), "rate_pct": pct(len(hits), len(vals)),
           "action": False, "median_over_standard": 0, "p90_over_standard": 0, "max_over_standard": 0,
           "worst_deals": [(r["deal_id"], "yes") for r in hits[:3]], "finding": "", "fix": ""}
    if hits and rate > threshold:
        pat["action"] = True
        pat["finding"] = f"{len(hits)} of {len(vals)} deals ({pat['rate_pct']}%) carry {term} (review threshold {int(threshold*100)}%, heuristic), e.g. {hits[0]['deal_id']}"
        pat["fix"] = fix
    return pat


def analyze(rows: list[dict], header: list[str], std: dict[str, float]) -> dict[str, Any]:
    total = len(rows)
    pats = []
    # discount: standard is the stated list price; flag when most deals are discounted or the median is deep
    disc = [r["discount_pct"] for r in rows if r.get("discount_pct") is not None]
    if "discount_pct" in header and disc:
        devs = [d for d in disc if d > std["discount"]]
        rate = len(devs) / len(disc)
        med = statistics.median(devs) if devs else 0
        pat = {"term": "discount_pct", "standard": f"{g(std['discount'])}%", "deals_with_value": len(disc), "deviations": len(devs),
               "rate_pct": pct(len(devs), len(disc)), "action": False, "median_over_standard": round(med - std["discount"], 1) if devs else 0,
               "p90_over_standard": round(percentile([d - std["discount"] for d in devs], 90), 1) if devs else 0,
               "max_over_standard": round(max(devs) - std["discount"], 1) if devs else 0,
               "worst_deals": [(r["deal_id"], r["discount_pct"]) for r in sorted((r for r in rows if r.get("discount_pct") is not None), key=lambda r: -r["discount_pct"])[:3]],
               "finding": "", "fix": ""}
        if devs and rate > T_DISCOUNT_ALL:
            pat["action"] = True
            pat["finding"] = f"{pat['rate_pct']}% of deals are discounted (median {g(med)}%; review threshold {int(T_DISCOUNT_ALL*100)}%, heuristic)"
            pat["fix"] = f"test a list-price change: discounting is the norm, so set list near the median realised price ({g(round(100 - med, 1))}% of list) instead of discounting 'by default'"
        elif devs and rate > 0.3 and med > T_DISCOUNT_MED:
            pat["action"] = True
            pat["finding"] = f"median discount {g(med)}% on {pat['rate_pct']}% of deals exceeds {g(T_DISCOUNT_MED)}% (heuristic)"
            pat["fix"] = f"tighten the approval matrix: require the next approver for any discount above {g(round(percentile(devs, 75), 1))}% (the 75th percentile today)"
        pats.append(pat)
    for p in (
        numeric_pattern("payment_terms_days", "payment_terms_days", rows, std["payment_days"], " days", T_PAYMENT,
                        "set a {p90}-day tier (the p90, rounded up to 15) only if finance accepts the cash impact; otherwise hold Net {std} and require CFO sign-off beyond it", 15),
        numeric_pattern("contract_length_months", "contract_length_months", rows, std["term_months"], " months", T_TERM,
                        "multi-year is common: publish a multi-year price tier up to {p90} months instead of approving each deal", 12),
        numeric_pattern("liability_cap_multiplier", "liability_cap_multiplier", rows, std["liability"], "x", T_LIAB,
                        "add a pre-approved {p90}x liability cap for the affected segment so legal stops reviewing each one", 1),
    ):
        if p:
            pats.append(p)
    for p in (
        flag_pattern("mfn_requested", "mfn_requested", rows, T_MFN, "write an MFN rule (scope, approvers, expiry) and decline the rest by default"),
        flag_pattern("custom_legal_terms", "custom_legal_terms", rows, T_LEGAL, "list the three most requested clauses and pre-approve a fallback wording for each"),
        flag_pattern("custom_sla", "custom_sla", rows, T_SLA, "publish an enhanced-SLA tier with a price so custom SLAs become a catalogue item"),
    ):
        if p:
            pats.append(p)
    analysed = {p["term"] for p in pats}
    all_terms = ["discount_pct", "payment_terms_days", "contract_length_months", "liability_cap_multiplier", "mfn_requested", "custom_legal_terms", "custom_sla"]
    not_analysed = [t for t in all_terms if t not in analysed]

    segments: dict[str, Any] = {}
    if any(r.get("segment") for r in rows):
        by: dict[str, list[float]] = {}
        for r in rows:
            if r.get("segment") and r.get("discount_pct") is not None:
                by.setdefault(r["segment"], []).append(r["discount_pct"])
        segments = {s: {"deals": len(v), "median_discount_pct": round(statistics.median(v), 1)} for s, v in sorted(by.items())}
    return {"deals_parsed": total, "standard_used": std, "patterns": pats, "not_analysed": not_analysed,
            "discount_by_segment": segments, "small_sample": total < SMALL_SAMPLE}


def verdict(res: dict[str, Any]) -> tuple[str, int]:
    n = sum(1 for p in res["patterns"] if p["action"])
    if n:
        return f"FIX {n} pattern{'s' if n != 1 else ''}: terms deviating beyond the review thresholds", 1
    return "PASS: no term crosses a review threshold", 0


def render_text(res: dict[str, Any]) -> str:
    line, _ = verdict(res)
    s = res["standard_used"]
    out = [line, "", f"Read: {res['deals_parsed']} deals. Standard used: discount {g(s['discount'])}%, Net {g(s['payment_days'])}, "
           f"{g(s['term_months'])} months, {g(s['liability'])}x liability (override with --standard-* flags)."]
    if res["small_sample"]:
        out.append(f"Note: only {res['deals_parsed']} deals; rates are noisy below {SMALL_SAMPLE}.")
    if res["not_analysed"]:
        out.append("Not analysed (column absent or all blank): " + ", ".join(res["not_analysed"]))
    out += ["", "| Term | Deviating | Rate | Median over std | p90 over std | Max over std |", "|---|---|---|---|---|---|"]
    for p in res["patterns"]:
        out.append(f"| {p['term']} | {p['deviations']}/{p['deals_with_value']} | {p['rate_pct']}% | {g(p['median_over_standard'])} | {g(p['p90_over_standard'])} | {g(p['max_over_standard'])} |")
    acts = [p for p in res["patterns"] if p["action"]]
    for p in acts:
        out.append(f"\n[action] {p['term']}: {p['finding']}\n  Fix: {p['fix']}")
    if res["discount_by_segment"]:
        out.append("\nMedian discount by segment: " + "; ".join(f"{k} {v['median_discount_pct']}% (n={v['deals']})" for k, v in res["discount_by_segment"].items()))
    if acts:
        out.append("\nNext actions:")
        for i, p in enumerate(sorted(acts, key=lambda p: -p["rate_pct"])[:3], 1):
            out.append(f"{i}. {p['term']}: {p['fix']}")
    out += ["", line]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Analyze terms-deviation patterns in deal data", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--deals", required=True, help="deals CSV")
    p.add_argument("--standard-discount-pct", type=float, default=0.0, help="standard discount, default 0 (list price)")
    p.add_argument("--standard-payment-days", type=float, default=30, help="standard payment terms in days, default 30")
    p.add_argument("--standard-term-months", type=float, default=12, help="standard contract length, default 12")
    p.add_argument("--standard-liability-x", type=float, default=1.0, help="standard liability cap as a multiple of annual fees, default 1.0")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    try:
        rows, invalid, header = read_deals(args.deals, ("deal_id",))
        if not rows:
            raise InputError(f"no usable deal rows in {args.deals}: all {len(invalid)} rows invalid (first: {invalid[0]['problem']})")
        if not ({"discount_pct", "payment_terms_days", "contract_length_months", "liability_cap_multiplier", "mfn_requested", "custom_legal_terms", "custom_sla"} & set(header)):
            raise InputError(f"{args.deals} has none of the term columns to analyse (discount_pct, payment_terms_days, contract_length_months, ...); found: {', '.join(header)}")
        std = {"discount": args.standard_discount_pct, "payment_days": args.standard_payment_days,
               "term_months": args.standard_term_months, "liability": args.standard_liability_x}
        res = analyze(rows, header, std)
        res["invalid_rows"] = invalid
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    line, code = verdict(res)
    if fmt == "json":
        out = json.dumps({**res, "verdict": line}, indent=2, default=str)
    else:
        out = render_text(res)
        for r in invalid:
            out += f"\nSkipped line {r['line']} ({r['deal_id']}): {r['problem']}"
    if args.output:
        Path(args.output).write_text(out + "\n")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
