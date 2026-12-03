#!/usr/bin/env python3
"""
channel_mix_optimizer.py - find over- and under-invested channels from revenue and cost data.

Input CSV (header required): channel,period,revenue,partner_margin,sales_cost,marketing_cost,other_cost
Every numeric cell must parse; a bad cell is an error (exit 2), never silently skipped.
Thresholds are internal heuristics: a channel's revenue share exceeding its contribution share by
more than 10 points, or contribution below the channel's own running cost (ROI < 1).

Usage:
    python3 channel_mix_optimizer.py --revenue assets/sample_revenue.csv
    python3 channel_mix_optimizer.py --revenue assets/flawed_revenue.csv --format json

Exit codes: 0 no rebalancing needed, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from typing import Any

from channel_margin_calculator import CHANNEL_DEFAULTS
from channel_common import InputError, add_common_args, emit, fmt_of, read_text

NUM_COLS = ["revenue", "partner_margin", "sales_cost", "marketing_cost", "other_cost"]
def money(v: float) -> str:
    return f"-${-v:,.0f}" if v < 0 else f"${v:,.0f}"


GAP = 10.0  # heuristic, percentage points


def load(path: str) -> tuple[dict[str, dict[str, float]], int, set[str]]:
    text = read_text(path, "revenue")
    reader = csv.DictReader(text.splitlines())
    cols = [c.strip() for c in (reader.fieldnames or [])]
    missing = [c for c in ["channel"] + NUM_COLS if c not in cols]
    if missing:
        raise InputError(f"CSV header missing column(s): {', '.join(missing)} (found: {', '.join(cols) or 'none'})")
    agg: dict[str, dict[str, float]] = defaultdict(lambda: {k: 0.0 for k in NUM_COLS})
    n, periods = 0, set()
    for ln, raw in enumerate(reader, 2):
        r = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        if not any(r.values()):
            continue
        ch = r["channel"]
        if not ch:
            raise InputError(f"line {ln}: empty channel")
        if ch not in CHANNEL_DEFAULTS:
            raise InputError(f"line {ln}: unknown channel {ch!r}; known: {', '.join(CHANNEL_DEFAULTS)}")
        for k in NUM_COLS:
            try:
                v = float(r[k].replace(",", "").lstrip("$"))
            except ValueError:
                raise InputError(f"line {ln}: {k} = {r[k]!r} is not a number (channel {ch})")
            if not math.isfinite(v):
                raise InputError(f"line {ln}: {k} = {r[k]!r} is not a finite number (channel {ch})")
            if v < 0:
                raise InputError(f"line {ln}: {k} = {r[k]!r} is negative (channel {ch})")
            agg[ch][k] += v
        if r.get("period"):
            periods.add(r["period"])
        n += 1
    if n == 0:
        raise InputError("CSV has a header but no data rows")
    if sum(v["revenue"] for v in agg.values()) <= 0:
        raise InputError("total revenue is 0: no real data to analyze")
    return agg, n, periods


def snapshots(agg) -> list[dict[str, Any]]:
    out = []
    for ch, v in agg.items():
        inv = v["sales_cost"] + v["marketing_cost"] + v["other_cost"]
        contrib = v["revenue"] - v["partner_margin"] - inv
        out.append({"channel": ch, **{k: round(v[k], 2) for k in NUM_COLS}, "investment": round(inv, 2),
                    "contribution": round(contrib, 2),
                    "contribution_pct": round(100 * contrib / v["revenue"], 1) if v["revenue"] else None,
                    "roi": round(contrib / inv, 2) if inv > 0 else None})
    return out


def analyze(snaps) -> tuple[list[dict], list[str]]:
    tr = sum(s["revenue"] for s in snaps)
    tc = sum(s["contribution"] for s in snaps)
    findings, notes = [], []
    for s in snaps:
        rs = 100 * s["revenue"] / tr if tr else 0
        cs = 100 * s["contribution"] / tc if tc > 0 else None
        s["revenue_share_pct"] = round(rs, 1)
        s["contribution_share_pct"] = None if cs is None else round(cs, 1)
        q = (f"{s['channel']}: revenue ${s['revenue']:,.0f}, partner ${s['partner_margin']:,.0f}, "
             f"cost ${s['investment']:,.0f}, contribution {money(s['contribution'])}")
        if s["contribution"] < 0:
            findings.append({"channel": s["channel"], "rule": "negative-contribution", "quote": q,
                             "threshold": "contribution >= 0",
                             "fix": f"cut ${-s['contribution']:,.0f} of partner margin or cost (that is "
                                    f"{100 * -s['contribution'] / s['revenue']:.1f}% of its revenue) or stop funding it" if s["revenue"]
                             else "no revenue against spend: stop funding it or book the revenue"})
            continue
        if s["roi"] is not None and s["roi"] < 1:
            findings.append({"channel": s["channel"], "rule": "low-roi", "quote": q + f", ROI {s['roi']}x",
                             "threshold": "contribution >= its own running cost (ROI >= 1; internal heuristic)",
                             "fix": f"cut running cost by ${s['investment'] - s['contribution']:,.0f} or raise contribution by the same to reach ROI 1"})
        if cs is not None and rs - cs > GAP:
            gap = rs / 100 * tc - s["contribution"]
            findings.append({"channel": s["channel"], "rule": "revenue-share-exceeds-contribution", "quote": q + f"; {rs:.1f}% of revenue, {cs:.1f}% of contribution",
                             "threshold": f"revenue share minus contribution share <= {GAP:.0f} points (internal heuristic)",
                             "fix": f"close a ~${gap:,.0f} contribution gap: lower partner margin by about {100 * gap / s['revenue']:.1f} points of its revenue"})
        elif cs is not None and cs - rs > GAP:
            notes.append(f"{s['channel']} earns {cs:.1f}% of contribution on {rs:.1f}% of revenue: candidate for more investment.")
    return findings, notes


def render(snaps, findings, notes, n, periods) -> str:
    tr = sum(s["revenue"] for s in snaps)
    tc = sum(s["contribution"] for s in snaps)
    out = ["# Channel Mix Analysis", "",
           f"Read: {n} rows, {len(snaps)} channels, {len(periods) or 'no'} period(s). Total revenue ${tr:,.0f}, contribution ${tc:,.0f}.", "",
           "| Channel | Revenue | Rev share | Contribution | Contrib share | Contrib % | Cost | ROI |", "|---|---|---|---|---|---|---|---|"]
    for s in sorted(snaps, key=lambda x: -x["revenue"]):
        cs = "n/a" if s["contribution_share_pct"] is None else f"{s['contribution_share_pct']}%"
        cp = "n/a" if s["contribution_pct"] is None else f"{s['contribution_pct']}%"
        roi = "n/a" if s["roi"] is None else f"{s['roi']}x"
        out.append(f"| {s['channel']} | ${s['revenue']:,.0f} | {s['revenue_share_pct']}% | ${s['contribution']:,.0f} | {cs} | {cp} | ${s['investment']:,.0f} | {roi} |")
    out.append("")
    for f in findings:
        out.append(f"- FINDING [{f['rule']}] {f['quote']} (threshold: {f['threshold']}). Fix: {f['fix']}")
    for t in notes:
        out.append(f"- Note: {t}")
    out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(actions(findings, notes), 1)]
    out += ["", f"FIX {len(findings)} issue(s)" if findings else "PASS: no channel breaches the rebalancing thresholds"]
    return "\n".join(out)


def actions(findings, notes) -> list[str]:
    acts = [f"{f['channel']}: {f['fix']}" for f in findings[:3]]
    if not acts:
        acts = notes[:3] or ["Re-run each quarter with fresh data."]
    return acts


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze channel mix", epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--revenue", required=True, help="CSV of channel revenue + costs")
    add_common_args(ap)
    args = ap.parse_args()
    try:
        agg, n, periods = load(args.revenue)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    snaps = snapshots(agg)
    findings, notes = analyze(snaps)
    text = render(snaps, findings, notes, n, periods)
    result = {"verdict": "FIX" if findings else "PASS", "read": {"rows": n, "channels": len(snaps), "periods": sorted(periods)},
              "channels": snaps, "findings": findings, "notes": notes,
              "next_actions": actions(findings, notes), "markdown": text}
    return emit(result, text, fmt_of(args), args.output)


if __name__ == "__main__":
    sys.exit(main())
