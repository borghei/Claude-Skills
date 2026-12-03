#!/usr/bin/env python3
"""
retention_cohort_analyzer.py - retention rates, trend and curve shape from a cohort table.

Reads raw counts per cohort per offset, computes retention %, classifies the
latest usable curve, compares cohorts at one anchor offset and flags cohorts
that sit well below the median. Thresholds are internal heuristics (stated in
each finding), not published benchmarks.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 retention_cohort_analyzer.py assets/sample_retention.json
    python3 retention_cohort_analyzer.py --input retention.json --format json --anchor 4

Input schema:
{
  "product_name": "Acme", "as_of": "2026-05-27",
  "cohort_unit": "week",                  # day|week|month
  "anchor_offsets": [0, 1, 2, 4, 8, 12],  # required, ascending, same unit as cohort_unit
  "cohorts": [
    {"cohort_label": "2026-01-01", "size": 1000,
     "counts_by_offset": [1000, 400, 320, 240, 220, 200]}   # may be shorter: unobserved
  ]
}
"""
from __future__ import annotations

import sys
import argparse
from typing import Any

import common
from common import Unusable, finding, is_num

UNITS = {"day": "D", "week": "W", "month": "M"}
DROP = 5.0      # pp below median that flags a cohort (heuristic)
TREND = 3.0     # pp change that counts as a trend (heuristic)


def median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def validate(state: Any) -> tuple[str, list[int], list[dict[str, Any]], list[dict[str, str]]]:
    if not isinstance(state, dict):
        raise Unusable("top level must be a JSON object with 'anchor_offsets' and 'cohorts'")
    unit = state.get("cohort_unit", "week")
    if unit not in UNITS:
        raise Unusable(f"cohort_unit '{unit}' must be one of day, week, month")
    offs = state.get("anchor_offsets")
    if (not isinstance(offs, list) or not offs or not all(isinstance(o, int) and not isinstance(o, bool) and o >= 0 for o in offs)
            or offs != sorted(set(offs))):
        raise Unusable("'anchor_offsets' must be a non-empty ascending list of non-negative integers")
    cohorts = state.get("cohorts")
    if not isinstance(cohorts, list) or not cohorts:
        raise Unusable("'cohorts' must be a non-empty list")
    issues: list[dict[str, str]] = []
    good: list[dict[str, Any]] = []
    for i, c in enumerate(cohorts):
        label = str(c.get("cohort_label", f"#{i + 1}")) if isinstance(c, dict) else f"#{i + 1}"
        if not isinstance(c, dict):
            issues.append(finding("fail", f"cohort {label}", repr(c)[:60], "cohort must be an object",
                                  "supply {cohort_label, size, counts_by_offset}"))
            continue
        size, counts = c.get("size"), c.get("counts_by_offset")
        if not is_num(size) or size <= 0:
            issues.append(finding("fail", f"cohort {label}", f"size={size!r}", "size must be a positive number",
                                  "set size to the number of users who entered the cohort"))
            continue
        if not isinstance(counts, list) or not counts or not all(is_num(x) and x >= 0 for x in counts):
            issues.append(finding("fail", f"cohort {label}", f"counts_by_offset={counts!r}"[:70],
                                  "counts must be a non-empty list of non-negative numbers",
                                  "export retained-user counts per offset; leave unobserved offsets off the end"))
            continue
        if len(counts) > len(offs):
            issues.append(finding("fail", f"cohort {label}", f"{len(counts)} counts for {len(offs)} offsets",
                                  "more counts than anchor_offsets",
                                  "trim counts or add the missing offsets to anchor_offsets"))
            continue
        bad = [(o, n) for o, n in zip(offs, counts) if n > size]
        if bad:
            issues.append(finding("fail", f"cohort {label}", f"offset {bad[0][0]}: {bad[0][1]} retained of size {size}",
                                  "retained users exceed cohort size (retention above 100%)",
                                  "check the cohort definition or dedupe users; counts must be unique users"))
            continue
        if counts[0] != size and offs[0] == 0:
            issues.append(finding("warn", f"cohort {label}", f"offset 0 count {counts[0]} vs size {size}",
                                  "offset 0 should equal cohort size", "set size to the offset-0 count or fix the export"))
        good.append({"label": label, "size": size, "counts": counts})
    return unit, offs, good, issues


def classify_shape(values: list[float]) -> tuple[str, str]:
    first, last = values[0], values[-1]
    mid = values[len(values) // 2]
    drop_first_half = (first - mid) / max(first, 1) * 100
    if last > mid + 5 and last > first * 0.5:
        return "rising", "retention rises late; check for reactivation or network effects"
    if drop_first_half > 50 and last >= mid * 0.85:
        return "smile", "steep early drop then flat; the retained core is stable"
    if last < first * 0.05:
        return "steep_to_zero", "almost everyone leaves; no durable value found"
    if last < first * 0.2 and all(values[i] > values[i + 1] for i in range(len(values) - 1)):
        return "leaky_bucket", "keeps falling with no flattening"
    if last > first * 0.2 and drop_first_half < 50:
        return "slow_decay_flat", "gradual decay that levels off"
    return "ambiguous", "no clear shape; segment the cohort before reading it"


def analyze(state: Any, anchor_arg: int | None) -> dict[str, Any]:
    unit, offs, cohorts, findings = validate(state)
    if not cohorts:
        raise Unusable("no usable cohorts: " + "; ".join(f"{f['where']} {f['quote']}" for f in findings[:3]))
    p = UNITS[unit]
    rows = []
    for c in cohorts:
        rates = {o: round(n / c["size"] * 100, 1) for o, n in zip(offs, c["counts"])}
        rows.append({"label": c["label"], "size": c["size"], "rates": rates})
    if anchor_arg is not None:
        if anchor_arg not in offs:
            raise Unusable(f"--anchor {anchor_arg} is not in anchor_offsets {offs}")
        anchor = anchor_arg
    else:
        cand = [o for o in offs if o > 0 and sum(o in r["rates"] for r in rows) >= 3]
        anchor = max(cand) if cand else None
    # curve shape from the latest cohort with at least 3 observed points
    shape = {"cohort": "", "shape": "insufficient_data", "diagnosis": "no cohort has 3 observed points"}
    for r in reversed(rows):
        if len(r["rates"]) >= 3:
            s, d = classify_shape(list(r["rates"].values()))
            shape = {"cohort": r["label"], "shape": s, "diagnosis": d}
            break
    trend, alerts = "insufficient_data", []
    if anchor is not None:
        obs = [(r["label"], r["rates"][anchor]) for r in rows if anchor in r["rates"]]
        if len(obs) >= 3:
            k = max(1, len(obs) // 3)
            a = sum(v for _, v in obs[:k]) / k
            b = sum(v for _, v in obs[-k:]) / k
            trend = "improving" if b - a > TREND else "deteriorating" if b - a < -TREND else "stable"
            if trend == "deteriorating":
                findings.append(finding(
                    "warn", f"trend at {p}{anchor}",
                    f"oldest cohorts avg {a:.1f}%, newest avg {b:.1f}%", "newer cohorts retain worse",
                    f"compare acquisition channel and onboarding changes between {obs[0][0]} and {obs[-1][0]}",
                    f"drop of more than {TREND}pp (internal heuristic)"))
        if len(obs) >= 3:
            med = median([v for _, v in obs])
            for lab, v in obs:
                if v < med - DROP:
                    findings.append(finding(
                        "warn", f"cohort {lab}", f"{v}% at {p}{anchor} vs median {med:g}%",
                        "cohort retains well below the median",
                        f"check what changed for cohort {lab} (channel mix, release, pricing) and segment it",
                        f"more than {DROP:g}pp below median (internal heuristic)"))
    if shape["shape"] in ("leaky_bucket", "steep_to_zero"):
        findings.append(finding(
            "warn", f"curve shape (cohort {shape['cohort']})", shape["shape"] + ": " + shape["diagnosis"],
            "curve does not flatten",
            "find the activation behaviour shared by retained users and push new users to it; re-check after two cohorts",
            "internal heuristic on first/last retention ratio"))
    return {"unit": unit, "offsets": offs, "rows": rows, "anchor": anchor, "trend": trend,
            "shape": shape, "findings": findings, "skipped": len(state["cohorts"]) - len(cohorts),
            "product": str(state.get("product_name", "")), "as_of": str(state.get("as_of", ""))}


def table(res: dict[str, Any]) -> list[str]:
    p, offs = UNITS[res["unit"]], res["offsets"]
    out = ["| Cohort | Size | " + " | ".join(f"{p}{o}" for o in offs) + " |",
           "|---|---|" + "|".join("---" for _ in offs) + "|"]
    for r in res["rows"]:
        out.append(f"| {r['label']} | {r['size']:g} | " + " | ".join(
            f"{r['rates'][o]}%" if o in r["rates"] else "-" for o in offs) + " |")
    return out


def main() -> int:
    ap = common.build_parser("Retention rates, trend and curve shape from a cohort table", __doc__)
    ap.add_argument("--anchor", type=int, help="offset used for trend and below-median checks (default: latest offset seen in 3+ cohorts)")
    args: argparse.Namespace = ap.parse_args()
    res = analyze(common.load_json(args), args.anchor)
    f = res["findings"]
    verdict, code = common.verdict_line(f)
    p = UNITS[res["unit"]]
    actions = []
    for x in sorted(f, key=lambda x: {"fail": 0, "warn": 1}.get(x["severity"], 2))[:3]:
        actions.append(x["fix"])
    sh = res["shape"]
    report = {"verdict": verdict, "read": {"cohorts_used": len(res["rows"]), "cohorts_skipped": res["skipped"],
                                         "offsets": res["offsets"], "anchor_offset": res["anchor"]},
              "trend": res["trend"], "curve_shape": sh, "table": {r["label"]: r["rates"] for r in res["rows"]},
              "findings": f, "next_actions": actions, "artifact_markdown": "\n".join(table(res))}
    lines = [f"Retention cohort analysis: {res['product'] or '(unnamed)'} {res['as_of']}".rstrip(),
             f"Read: {len(res['rows'])} cohorts ({res['skipped']} skipped as invalid), unit {res['unit']}, anchor {p}{res['anchor']}"
             if res["anchor"] is not None else f"Read: {len(res['rows'])} cohorts ({res['skipped']} skipped), no anchor offset seen in 3+ cohorts",
             f"Curve shape: {sh['shape']} (cohort {sh['cohort'] or 'n/a'}): {sh['diagnosis']}",
             f"Trend: {res['trend']}", ""] + table(res) + [""]
    lines += common.findings_text(f)
    if actions:
        lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
    lines += ["", verdict]
    common.emit(args, report, "\n".join(lines))
    return code


if __name__ == "__main__":
    common.run(main)
