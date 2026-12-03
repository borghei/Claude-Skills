#!/usr/bin/env python3
"""Engagement Tracker - trends in eNPS, engagement score, participation and attrition over periods.

Periods are read in the order given (oldest first). Missing numbers are reported as missing, never
treated as zero. A trend needs at least 2 values; the engagement-attrition correlation needs at least
4 periods that have both numbers. Thresholds are internal heuristics (see SKILL.md).

Usage:
    python3 engagement_tracker.py engagement.json [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import sys
from statistics import mean

from culture_common import Unusable, add_format_args, is_num, resolve_input, run

FIELDS = {"enps_score": (-100, 100), "overall_engagement_score": (0, 100),
          "participation_rate_pct": (0, 100), "attrition_rate_pct": (0, 100)}
TREND_POINTS = 5  # heuristic: latest vs mean of earlier periods, +/-5 points


LOWER_IS_BETTER = {"attrition_rate_pct"}


def trend(vals, lower_is_better=False):
    if len(vals) < 2:
        return "insufficient data"
    d = vals[-1] - mean(vals[:-1])
    if lower_is_better:
        d = -d
    return "improving" if d >= TREND_POINTS else "declining" if d <= -TREND_POINTS else "stable"


def pearson(xs, ys):
    mx, my = mean(xs), mean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def enps_label(s):
    return "Exceptional" if s > 50 else "Good" if s > 30 else "Acceptable" if s > 10 else "Concerning" if s > 0 else "Crisis"


def analyze(data):
    periods = data.get("periods")
    if not isinstance(periods, list) or not periods:
        raise Unusable("'periods' must be a non-empty list of objects, oldest first")
    rows, skipped = [], []
    series = {k: [] for k in FIELDS}
    for i, p in enumerate(periods):
        if not isinstance(p, dict) or not p.get("period"):
            raise Unusable(f"periods[{i}] needs a 'period' label such as '2025-Q1'")
        row = {"period": str(p["period"])}
        for k, (lo, hi) in FIELDS.items():
            v = p.get(k)
            if v is None:
                row[k] = None
            elif is_num(v) and lo <= v <= hi:
                row[k] = v
            else:
                row[k] = None
                skipped.append({"where": f"periods[{i}].{k}={v!r}", "reason": f"not a number in {lo}..{hi}"})
        dims = {}
        for d, v in (p.get("dimension_scores") or {}).items():
            if is_num(v) and 0 <= v <= 100:
                dims[d] = v
            else:
                skipped.append({"where": f"periods[{i}].dimension_scores.{d}={v!r}", "reason": "not a number in 0..100"})
        row["dimension_scores"] = dims
        rows.append(row)
        for k in FIELDS:
            if row[k] is not None:
                series[k].append(row[k])
    if not any(series.values()):
        raise Unusable("no usable numbers in any period (need enps_score, overall_engagement_score, participation_rate_pct or attrition_rate_pct)")

    latest = rows[-1]
    trends = {k: trend(v, k in LOWER_IS_BETTER) for k, v in series.items()}
    dim_names = sorted({d for r in rows for d in r["dimension_scores"]})
    dim_trends = {}
    for d in dim_names:
        vals = [r["dimension_scores"][d] for r in rows if d in r["dimension_scores"]]
        dim_trends[d] = {"latest": vals[-1], "trend": trend(vals), "periods": len(vals)}

    pairs = [(r["overall_engagement_score"], r["attrition_rate_pct"]) for r in rows
             if r["overall_engagement_score"] is not None and r["attrition_rate_pct"] is not None]
    corr = None
    if len(pairs) >= 4:
        r_ = pearson([a for a, _ in pairs], [b for _, b in pairs])
        if r_ is not None:
            corr = {"pearson_r": round(r_, 2), "periods": len(pairs),
                    "note": "same-period correlation on few points; treat as a prompt to look, not proof"}

    findings = []
    if latest["enps_score"] is not None and latest["enps_score"] <= 10:
        findings.append({"rule": "eNPS at or below 10 (internal heuristic)", "quote": f"{latest['period']}: eNPS = {latest['enps_score']}",
                         "fix": "Interview five detractors (score 0-6) within 14 days and publish the top two themes with an owner each."})
    if latest["participation_rate_pct"] is not None and latest["participation_rate_pct"] < 50:
        findings.append({"rule": "participation below 50% (internal heuristic)", "quote": f"{latest['period']}: participation = {latest['participation_rate_pct']}%",
                         "fix": "Tell staff in writing who sees raw answers and that groups under 5 are never reported, then re-open the survey for a week."})
    for k, label in (("enps_score", "eNPS"), ("overall_engagement_score", "overall engagement")):
        if trends[k] == "declining":
            vals = series[k]
            findings.append({"rule": f"latest is {TREND_POINTS}+ points below the mean of earlier periods (heuristic)",
                             "quote": f"{label}: {', '.join(str(v) for v in vals)}",
                             "fix": f"Run three listening sessions on what changed since {rows[0]['period']} and name one fix per theme before the next survey."})
    if trends["attrition_rate_pct"] == "declining":
        vals = series["attrition_rate_pct"]
        findings.append({"rule": f"attrition rose {TREND_POINTS}+ points above the mean of earlier periods (heuristic)",
                         "quote": f"attrition: {', '.join(str(v) for v in vals)}",
                         "fix": f"Hold exit and stay interviews for leavers and at-risk people since {rows[0]['period']} and name one retention fix per theme."})
    for d, t in dim_trends.items():
        if t["trend"] == "declining":
            findings.append({"rule": f"dimension fell {TREND_POINTS}+ points vs earlier mean (heuristic)",
                             "quote": f"{d}: latest {t['latest']}/100 over {t['periods']} periods",
                             "fix": f"Make '{d.replace('_', ' ')}' the one dimension with a named owner and a 30-day action in the next plan."})
    return {"organization": data.get("organization"),
            "read": {"periods": len(rows), "skipped": skipped,
                     "missing": {k: sum(1 for r in rows if r[k] is None) for k in FIELDS}},
            "current": {k: latest[k] for k in FIELDS} | {"period": latest["period"],
                        "enps_label": enps_label(latest["enps_score"]) if latest["enps_score"] is not None else None},
            "trends": trends, "dimension_trends": dim_trends, "attrition_correlation": corr,
            "periods": rows, "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def render(r):
    c = r["current"]
    L = [f"ENGAGEMENT TRACKER: {r['organization'] or 'organization not named'}",
         f"Read: {r['read']['periods']} periods, {len(r['read']['skipped'])} values skipped; missing per field: "
         + ", ".join(f"{k}={n}" for k, n in r["read"]["missing"].items()),
         f"Latest ({c['period']}): " + ", ".join(f"{k}={c[k] if c[k] is not None else 'MISSING'}" for k in FIELDS)
         + (f" ({c['enps_label']})" if c["enps_label"] else ""), "", "Trends (latest vs mean of earlier periods):"]
    L += [f"  {k}: {t}" for k, t in r["trends"].items()]
    if r["dimension_trends"]:
        L.append("Dimensions:")
        L += [f"  {d}: {t['latest']}/100 ({t['trend']})" for d, t in r["dimension_trends"].items()]
    L.append("\nHistory:")
    for p in r["periods"]:
        L.append(f"  {p['period']}: " + ", ".join(f"{k.split('_')[0]}={p[k] if p[k] is not None else 'n/a'}" for k in FIELDS))
    if r["attrition_correlation"]:
        a = r["attrition_correlation"]
        L.append(f"\nEngagement vs attrition: r = {a['pearson_r']} over {a['periods']} periods ({a['note']})")
    else:
        L.append("\nEngagement vs attrition: not computed (needs 4+ periods with both numbers)")
    if r["read"]["skipped"]:
        L += [f"  skipped {s['where']}: {s['reason']}" for s in r["read"]["skipped"][:10]]
    if r["findings"]:
        L.append("\nFindings:")
        for f in r["findings"]:
            L.append(f"  {f['quote']}  -- rule: {f['rule']}\n      Fix: {f['fix']}")
        L.append("\nNext actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append(f"\n{r['verdict']}")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Track engagement metrics over periods. Exit 0 clean, 1 findings, 2 unusable input. Reads a JSON file path; stdin (-) is not supported. For attrition, a rise is reported as declining.")
    add_format_args(p, "JSON file: {\"periods\":[{\"period\":\"2025-Q1\",\"enps_score\":22,\"overall_engagement_score\":71,\"participation_rate_pct\":80,\"attrition_rate_pct\":9}]}")
    a = p.parse_args()
    sys.exit(run(a, resolve_input(p, a), analyze, render))


if __name__ == "__main__":
    main()
