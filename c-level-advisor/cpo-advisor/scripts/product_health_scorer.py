#!/usr/bin/env python3
"""Product Health Scorer - score product metrics against benchmarks and assess PMF.

Reads {"product_name", "business_model": "b2b_saas"|"consumer", "metrics": {...},
"previous_period_metrics": {...}}. Only metrics that are present are scored; absent
metrics are listed as not assessed (never counted as zero). Benchmark thresholds are
internal heuristics, except the Sean Ellis 40% "very disappointed" line.

Usage:
    python3 product_health_scorer.py product.json
    python3 product_health_scorer.py --input product.json --format json

Exit codes: 0 no weak metrics, 1 findings, 2 unusable input (including fewer than
3 metrics or fewer than 2 dimensions covered).
"""

import argparse

from cpo_common import InputError, add_common_args, number, run

DIMENSIONS = {
    "retention": (0.30, ["d30_retention_pct", "d90_retention_pct"]),
    "engagement": (0.25, ["dau_mau_ratio_pct"]),
    "satisfaction": (0.25, ["nps_score", "sean_ellis_pct"]),
    "growth": (0.10, ["organic_growth_pct"]),
    "activation": (0.10, ["activation_rate_pct", "time_to_value_days"]),
}
MIN_METRICS, MIN_DIMS = 3, 2  # below this a headline score is not defensible
LOWER_IS_BETTER = {"time_to_value_days"}
RANGES = {"nps_score": (-100, 100), "time_to_value_days": (0, None)}  # others 0-100

# weak / emerging / strong cut-offs. Internal heuristics (2026); not industry statistics.
BENCH = {
    "b2b_saas": {
        "d30_retention_pct": (40, 60, 75), "d90_retention_pct": (25, 45, 60),
        "dau_mau_ratio_pct": (15, 25, 35), "nps_score": (10, 30, 50),
        "sean_ellis_pct": (25, 35, 45), "organic_growth_pct": (10, 30, 50),
        "activation_rate_pct": (20, 40, 60), "time_to_value_days": (14, 7, 2),
    },
    "consumer": {
        "d30_retention_pct": (15, 25, 35), "d90_retention_pct": (8, 15, 25),
        "dau_mau_ratio_pct": (15, 25, 40), "nps_score": (10, 30, 50),
        "sean_ellis_pct": (25, 35, 45), "organic_growth_pct": (20, 40, 60),
        "activation_rate_pct": (15, 30, 50), "time_to_value_days": (3, 1, 0.1),
    },
}
FIXES = {
    "retention": "cut the retention curve by signup cohort and by segment; find the segment where it flattens and point onboarding and acquisition at it",
    "engagement": "list the core loop's actions; instrument the one that active users do and churned users do not, and make it the first-session goal",
    "satisfaction": "run the Sean Ellis survey (\"how would you feel if you could no longer use it?\") on users active in the last 30 days and read every detractor comment",
    "growth": "measure the share of signups from referral, search and direct; if under the weak line, add one in-product sharing or invite step before more paid spend",
    "activation": "define the activation event, then remove onboarding steps before it until time to value is under the emerging line",
}


def score_metric(v, b, lower):
    weak, emerging, strong = b
    if lower:
        return 10 if v <= strong else 7 if v <= emerging else 4 if v <= weak else 2
    return 10 if v >= strong else 7 if v >= emerging else 4 if v >= weak else 2


def read_metrics(block, label):
    out = {}
    if block is None:
        return out
    if not isinstance(block, dict):
        raise InputError(f'"{label}" must be an object')
    known = {m for _, ms in DIMENSIONS.values() for m in ms}
    for k, v in block.items():
        if k not in known:
            continue
        lo, hi = RANGES.get(k, (0, 100))
        out[k] = number(v, f"{label}.{k}", lo, hi)
    return out


def assess_pmf(m, dims):
    need = [k for k in ("d30_retention_pct", "sean_ellis_pct", "organic_growth_pct") if k not in m]
    if need:
        return {"level": "Cannot assess", "missing": need,
                "action": "supply " + ", ".join(need) + " to get a PMF verdict"}
    ret = dims["retention"]["score"]
    se, org = m["sean_ellis_pct"], m["organic_growth_pct"]
    if ret >= 7 and se >= 40 and org >= 30:
        return {"level": "Strong PMF", "action": "scale acquisition and expansion"}
    if ret >= 5 and se >= 25:
        if org >= 30:
            return {"level": "Moderate PMF", "action": "double down on the power-user segment where retention is strongest"}
        return {"level": "PMF with weak distribution", "action": "fix distribution before adding features"}
    if ret >= 4:
        return {"level": "Emerging PMF", "action": "find the segment where the retention curve flattens; do not scale spend yet"}
    return {"level": "No PMF", "action": "stop feature work and interview churned users"}


def analyze(data, args):
    model = data.get("business_model")
    if model not in BENCH:
        raise InputError('"business_model" must be "b2b_saas" or "consumer"')
    m = read_metrics(data.get("metrics"), "metrics")
    if not m:
        raise InputError('"metrics" has none of the known metrics: ' + ", ".join(sorted({x for _, ms in DIMENSIONS.values() for x in ms})))
    if len(m) < MIN_METRICS:
        raise InputError(f"only {len(m)} metric supplied ({', '.join(m)}); a health score needs at least {MIN_METRICS} metrics across {MIN_DIMS} dimensions (retention, engagement, satisfaction, growth, activation)")
    covered = [d for d, (_, ns) in DIMENSIONS.items() if any(n in m for n in ns)]
    if len(covered) < MIN_DIMS:
        raise InputError(f"metrics cover only {len(covered)} dimension ({', '.join(covered)}); a health score needs at least {MIN_DIMS} of retention, engagement, satisfaction, growth, activation")
    prev = read_metrics(data.get("previous_period_metrics"), "previous_period_metrics")
    bench = BENCH[model]

    details, findings, dims, not_assessed = [], [], {}, []
    total_w = total = 0.0
    for dim, (w, names) in DIMENSIONS.items():
        scores = []
        for name in names:
            if name not in m:
                not_assessed.append(name)
                continue
            v, lower = m[name], name in LOWER_IS_BETTER
            s = score_metric(v, bench[name], lower)
            trend = "no_data"
            if name in prev:
                pv = prev[name]
                better = v < pv if lower else v > pv
                trend = "stable" if v == pv else ("improving" if better else "declining")
            weak, emerging, strong = bench[name]
            details.append({"dimension": dim, "metric": name, "value": v, "score": s,
                            "weak": weak, "emerging": emerging, "strong": strong, "trend": trend})
            scores.append(s)
            cmp_ = ">" if lower else "<"
            if s <= 4:
                findings.append({
                    "metric": name, "rule": "below_emerging",
                    "quote": f"{name} = {v}",
                    "threshold": f"{'above' if lower else 'below'} the emerging line {emerging} for {model} (internal heuristic)",
                    "fix": FIXES[dim],
                })
            if trend == "declining":
                findings.append({
                    "metric": name, "rule": "declining",
                    "quote": f"{name}: {prev[name]} -> {v}",
                    "threshold": "worse than previous period",
                    "fix": f"find what changed between the two periods for {name} (release, channel mix, pricing) and revert or test the suspect change",
                })
        if scores:
            avg = round(sum(scores) / len(scores), 1)
            dims[dim] = {"score": avg, "weight": w,
                         "label": "Strong" if avg >= 7 else "Emerging" if avg >= 4 else "Weak"}
            total += avg * w
            total_w += w
        else:
            dims[dim] = {"score": None, "weight": w, "label": "Not assessed"}
    overall = round(total / total_w, 1)
    pmf = assess_pmf(m, dims)
    if pmf["level"] in ("No PMF", "Emerging PMF"):
        findings.append({"metric": "pmf", "rule": "pmf_not_established",
                         "quote": pmf["level"], "threshold": "retention score >= 5 and Sean Ellis >= 25%",
                         "fix": pmf["action"]})
    actions = []
    for f in findings:
        if f["fix"] not in actions:
            actions.append(f["fix"])
    return {
        "product": data.get("product_name"), "business_model": model,
        "read": {"metrics_scored": len(details), "not_assessed": not_assessed,
                 "dimensions_assessed": [d for d, v in dims.items() if v["score"] is not None],
                 "weight_covered": round(total_w, 2)},
        "overall_health_score": overall,
        "overall_note": f"weighted over the dimensions present ({round(total_w * 100)}% of total weight); heuristic",
        "dimension_scores": dims, "metric_details": details, "pmf_assessment": pmf,
        "findings": findings, "next_actions": actions[:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render(r):
    L = [f"{r['verdict']}  product={r['product'] or 'not given'}  model={r['business_model']}",
         f"Read: {r['read']['metrics_scored']} metrics scored; not assessed (missing): "
         f"{', '.join(r['read']['not_assessed']) or 'none'}",
         f"Health {r['overall_health_score']}/10 ({r['overall_note']})",
         f"PMF: {r['pmf_assessment']['level']} - {r['pmf_assessment']['action']}", "",
         "| Dimension | Score | Label |", "|---|---|---|"]
    for d, v in r["dimension_scores"].items():
        L.append(f"| {d} | {v['score'] if v['score'] is not None else '-'} | {v['label']} |")
    L += ["", "| Metric | Value | Score | Weak/Strong | Trend |", "|---|---|---|---|---|"]
    for d in r["metric_details"]:
        L.append(f"| {d['metric']} | {d['value']} | {d['score']} | {d['weak']}/{d['strong']} | {d['trend']} |")
    if r["findings"]:
        L += ["", "## Findings"]
        for f in r["findings"]:
            L += [f"- [{f['rule']}] {f['quote']} ({f['threshold']})", f"  Fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Score product health and assess PMF. Exit 0 clean, 1 findings, 2 bad input.")
    add_common_args(p, "a product metrics file")
    run(p, analyze, render)


if __name__ == "__main__":
    main()
