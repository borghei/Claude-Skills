#!/usr/bin/env python3
"""
Customer Health Score Calculator

Scores each customer on usage, engagement, support and relationship from the
metrics the input actually contains. Missing metrics are reported as missing,
never scored as zero: dimension and overall weights are renormalised over what
was read, and a customer with too little data is reported as NOT SCORED.

Targets and weights are internal heuristics (segment-specific), not industry
benchmarks. Tune them to your own base before relying on the colours.

Usage:
    python3 health_score_calculator.py customers.json
    python3 health_score_calculator.py customers.json --format json

Exit codes: 0 all customers healthy, 1 findings (yellow/red or not scored), 2 unusable input.
"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional

from cs_common import Section, add_standard_args, clamp, ident, load_customers, money, parse_args, top_number

DIMENSION_WEIGHTS = {"usage": 0.30, "engagement": 0.25, "support": 0.20, "relationship": 0.25}

# (green_min, yellow_min) per segment -- internal heuristic
SEGMENT_THRESHOLDS = {"enterprise": (75, 50), "mid-market": (70, 45), "smb": (65, 40)}

SEGMENT_BENCHMARKS: Dict[str, Dict[str, float]] = {
    "enterprise": {"login_frequency": 90, "feature_adoption": 80, "dau_mau_ratio": 0.50, "support_ticket_volume": 5,
                   "meeting_attendance": 95, "nps_score": 9, "csat_score": 4.5, "open_tickets": 10,
                   "escalation_rate": 0.25, "avg_resolution_hours": 72, "executive_sponsor_engagement": 90,
                   "multi_threading_depth": 5},
    "mid-market": {"login_frequency": 80, "feature_adoption": 70, "dau_mau_ratio": 0.40, "support_ticket_volume": 8,
                   "meeting_attendance": 85, "nps_score": 8, "csat_score": 4.0, "open_tickets": 15,
                   "escalation_rate": 0.30, "avg_resolution_hours": 96, "executive_sponsor_engagement": 75,
                   "multi_threading_depth": 3},
    "smb": {"login_frequency": 70, "feature_adoption": 60, "dau_mau_ratio": 0.30, "support_ticket_volume": 10,
            "meeting_attendance": 75, "nps_score": 7, "csat_score": 3.8, "open_tickets": 20,
            "escalation_rate": 0.40, "avg_resolution_hours": 120, "executive_sponsor_engagement": 60,
            "multi_threading_depth": 2},
}

SENTIMENT_SCORES = {"positive": 100.0, "neutral": 60.0, "negative": 20.0}

# dimension, key, weight inside dimension, direction, fix text
METRICS = [
    ("usage", "login_frequency", 0.35, "high",
     "Book a 30-minute enablement session with the admin; goal: login_frequency {v:g} -> {t:g} within 60 days."),
    ("usage", "feature_adoption", 0.40, "high",
     "Run a guided walkthrough of the 2-3 unused core features; goal: feature_adoption {v:g} -> {t:g}."),
    ("usage", "dau_mau_ratio", 0.25, "high",
     "Find the daily workflow that is not embedded (ask the admin) and add it to the success plan; goal: dau_mau_ratio {v:g} -> {t:g}."),
    ("engagement", "support_ticket_volume", 0.20, "low",
     "Review the {v:g} tickets for repeat themes and publish one how-to for the top theme; goal: at most {t:g} per period."),
    ("engagement", "meeting_attendance", 0.30, "high",
     "Cut the next meeting to 30 minutes with a written agenda sent 24h ahead; goal: attendance {v:g} -> {t:g}."),
    ("engagement", "nps_score", 0.25, "high",
     "Call the NPS respondent within a week and log the top reason; goal: nps_score {v:g} -> {t:g}."),
    ("engagement", "csat_score", 0.25, "high",
     "Review the lowest-rated tickets with support lead and reply to each; goal: csat_score {v:g} -> {t:g}."),
    ("support", "open_tickets", 0.35, "low",
     "Triage the {v:g} open tickets with support this week; close or give an ETA on each; goal: at most {t:g}."),
    ("support", "escalation_rate", 0.35, "low",
     "Review escalated tickets with the support lead for root cause; goal: escalation_rate {v:g} -> under {t:g}."),
    ("support", "avg_resolution_hours", 0.30, "low",
     "Agree a resolution SLA with support leadership for this account; goal: avg_resolution_hours {v:g} -> under {t:g}."),
    ("relationship", "executive_sponsor_engagement", 0.35, "high",
     "Schedule an executive alignment call this month; goal: sponsor engagement {v:g} -> {t:g}."),
    ("relationship", "multi_threading_depth", 0.30, "high",
     "Ask the champion to introduce 2 contacts in other teams; goal: contacts {v:g} -> {t:g}."),
    ("relationship", "renewal_sentiment", 0.35, "cat",
     "Ask directly what would make renewal an easy yes, and write the answer into the success plan."),
]

LABELS = {"green": "HEALTHY", "yellow": "NEEDS ATTENTION", "red": "AT RISK"}
FINDING_BELOW = 60.0       # higher-is-better metric scoring under this becomes a finding (heuristic)
FINDING_BELOW_LOW = 25.0   # lower-is-better metric: finding once it uses 75% of its ceiling (heuristic)
MIN_METRICS = 6        # fewer metrics than this and the customer is not scored


def classify(score: float, segment: str) -> str:
    green, yellow = SEGMENT_THRESHOLDS[segment]
    return "green" if score >= green else "yellow" if score >= yellow else "red"


def trend(current: Optional[float], previous: Optional[float]) -> str:
    if current is None or previous is None:
        return "no_data"
    diff = current - previous
    return "improving" if diff > 5 else "declining" if diff < -5 else "stable"


def score_customer(customer: Dict[str, Any], index: int) -> Dict[str, Any]:
    cid, name = ident(customer, index)
    invalid: List[str] = []
    seg_raw = customer.get("segment")
    segment = seg_raw.strip().lower() if isinstance(seg_raw, str) else None
    arr = top_number(customer, "arr", invalid)
    base = {"customer_id": cid, "name": name, "segment": segment, "arr": arr, "invalid": invalid}

    if segment not in SEGMENT_BENCHMARKS:
        return {**base, "scored": False, "reason": f"segment={seg_raw!r} is missing or not one of {sorted(SEGMENT_BENCHMARKS)}; "
                "no segment is assumed", "findings": [], "next_actions": [
                    "Add segment: enterprise, mid-market or smb, then re-run."]}

    bench = SEGMENT_BENCHMARKS[segment]
    sections = {d: Section(customer, d, invalid) for d in DIMENSION_WEIGHTS}
    read: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []
    for dim, key, weight, kind, fix in METRICS:
        sec = sections[dim]
        if kind == "cat":
            text = sec.text(key)
            if text is not None and text not in SENTIMENT_SCORES:
                if text != "unknown":
                    invalid.append(f"{dim}.{key}={text!r} (expected positive, neutral or negative)")
                text = None
            if text is None:
                missing.append(f"{dim}.{key}")
                continue
            read[f"{dim}.{key}"] = {"dim": dim, "key": key, "w": weight, "raw": text, "score": SENTIMENT_SCORES[text],
                                    "target": "positive", "fix": fix}
            continue
        value = sec.num(key)
        if value is None:
            missing.append(f"{dim}.{key}")
            continue
        target = bench[key]
        pct = value / target * 100 if kind == "high" else (1 - value / target) * 100
        read[f"{dim}.{key}"] = {"dim": dim, "key": key, "w": weight, "raw": value, "score": clamp(pct),
                                "target": target, "kind": kind, "fix": fix}

    if len(read) < MIN_METRICS:
        return {**base, "scored": False, "metrics_read": len(read), "metrics_total": len(METRICS),
                "reason": f"only {len(read)} of {len(METRICS)} metrics present (need {MIN_METRICS}); missing: "
                          + ", ".join(missing),
                "findings": [], "next_actions": ["Supply the missing metrics (see 'missing') and re-run."]}

    dims: Dict[str, Dict[str, Any]] = {}
    for dim in DIMENSION_WEIGHTS:
        items = [m for m in read.values() if m["dim"] == dim]
        if not items:
            dims[dim] = {"score": None, "classification": None, "note": "no metrics supplied"}
            continue
        total_w = sum(m["w"] for m in items)
        score = round(sum(m["score"] * m["w"] for m in items) / total_w, 1)
        dims[dim] = {"score": score, "classification": classify(score, segment), "metrics_read": len(items)}

    present = [d for d in DIMENSION_WEIGHTS if dims[d]["score"] is not None]
    wsum = sum(DIMENSION_WEIGHTS[d] for d in present)
    overall = round(sum(dims[d]["score"] * DIMENSION_WEIGHTS[d] for d in present) / wsum, 1)
    classification = classify(overall, segment)

    prev = customer.get("previous_period")
    prev = prev if isinstance(prev, dict) else {}
    prev_sec = Section({"previous_period": prev}, "previous_period", invalid)
    trends = {d: trend(dims[d]["score"], prev_sec.num(f"{d}_score")) for d in DIMENSION_WEIGHTS}
    trends["overall"] = trend(overall, prev_sec.num("overall_score"))

    findings = []
    for ref, m in read.items():
        low_dir = m.get("kind") == "low"
        if m["score"] >= (FINDING_BELOW_LOW if low_dir else FINDING_BELOW):
            continue
        impact = DIMENSION_WEIGHTS[m["dim"]] / wsum * m["w"] * (100 - m["score"])
        kind = m.get("kind")
        if kind is None:
            rule = (f"{ref} = {m['raw']!r}; scores {m['score']:.0f}/100, below {FINDING_BELOW:.0f} "
                    "(sentiment scale: positive 100, neutral 60, negative 20 -- internal heuristic)")
        elif kind == "high":
            rule = (f"{ref} = {m['raw']:g} vs {segment} target {m['target']:g} (internal heuristic); "
                    f"scores {m['score']:.0f}/100, below {FINDING_BELOW:.0f}")
        else:
            rule = (f"{ref} = {m['raw']:g} vs {segment} ceiling {m['target']:g} (internal heuristic); "
                    f"scores {m['score']:.0f}/100, at or past 75% of the ceiling")
        v = m["raw"] if isinstance(m["raw"], float) else 0
        t = m["target"] if isinstance(m["target"], (int, float)) else 0
        findings.append({"metric": ref, "value": m["raw"], "target": m["target"], "metric_score": round(m["score"], 1),
                         "rule": rule, "fix": m["fix"].format(v=v, t=t), "impact": round(impact, 2)})
    findings.sort(key=lambda f: f["impact"], reverse=True)

    return {**base, "scored": True, "overall_score": overall, "classification": classification,
            "label": LABELS[classification], "metrics_read": len(read), "metrics_total": len(METRICS),
            "missing": missing, "dimensions": dims, "trends": trends, "findings": findings,
            "next_actions": [f["fix"] for f in findings[:3]]}


def verdict(results: List[Dict[str, Any]]) -> str:
    bad = [r for r in results if not r["scored"] or r["classification"] != "green"]
    if not bad:
        return f"PASS: {len(results)} customers scored, all healthy"
    return f"FIX {len(bad)} of {len(results)} customers need attention"


def format_text(results: List[Dict[str, Any]]) -> str:
    out = [verdict(results), ""]
    scored = [r for r in results if r["scored"]]
    out.append(f"Read {len(results)} customers; scored {len(scored)}, not scored {len(results) - len(scored)}. "
               "Targets are internal heuristics.")
    out.append("")
    for r in results:
        arr = money(r["arr"]) if r["arr"] is not None else "ARR not given"
        out.append("-" * 70)
        out.append(f"{r['name']} ({r['customer_id']})  {r['segment'] or 'segment missing'}  {arr}")
        if not r["scored"]:
            out.append(f"  NOT SCORED: {r['reason']}")
            continue
        out.append(f"  Overall {r['overall_score']}/100 [{r['label']}]  ({r['metrics_read']}/{r['metrics_total']} metrics read)")
        for d, v in r["dimensions"].items():
            if v["score"] is None:
                out.append(f"    {d:13s} n/a (no metrics supplied)")
            else:
                out.append(f"    {d:13s} {v['score']:5.1f}  {LABELS[v['classification']]}   trend: {r['trends'][d]}")
        out.append(f"    overall trend: {r['trends']['overall']}")
        if r["missing"]:
            out.append(f"  Not provided (excluded, not scored as zero): {', '.join(r['missing'])}")
        if r["invalid"]:
            out.append(f"  Ignored invalid values: {'; '.join(r['invalid'])}")
        for f in r["findings"]:
            out.append(f"  - {f['rule']}")
            out.append(f"    Fix: {f['fix']}")
        if r["next_actions"]:
            out.append("  Next actions:")
            for i, a in enumerate(r["next_actions"], 1):
                out.append(f"    {i}. {a}")
    return "\n".join(out)


def main() -> None:
    parser = add_standard_args(argparse.ArgumentParser(description="Score customer health from the metrics actually supplied."))
    args, path = parse_args(parser)
    customers = load_customers(path)
    results = [score_customer(c, i) for i, c in enumerate(customers, 1)]
    if not any(r["scored"] for r in results):
        reasons = "; ".join(f"{r['customer_id']}: {r['reason']}" for r in results[:3])
        print(f"BLOCKED: no customer could be scored ({reasons})", file=sys.stderr)
        sys.exit(2)
    if args.fmt == "json":
        scored = [r for r in results if r["scored"]]
        print(json.dumps({"report": "customer_health_scores", "verdict": verdict(results),
                          "summary": {"customers_read": len(results), "scored": len(scored),
                                      "not_scored": len(results) - len(scored),
                                      "green": sum(r["classification"] == "green" for r in scored),
                                      "yellow": sum(r["classification"] == "yellow" for r in scored),
                                      "red": sum(r["classification"] == "red" for r in scored)},
                          "customers": results}, indent=2))
    else:
        print(format_text(results))
    sys.exit(0 if verdict(results).startswith("PASS") else 1)


if __name__ == "__main__":
    main()
