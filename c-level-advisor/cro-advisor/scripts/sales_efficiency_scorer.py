#!/usr/bin/env python3
"""Sales Efficiency Scorer: Magic Number, CAC payback, LTV:CAC, win rate, quota attainment.

Reads a JSON file. Every metric needs its own inputs; a metric whose inputs are
absent is reported as "not computed", never scored as 0 and never given a default
(no assumed gross margin or customer lifetime). No composite score is produced.
Exit codes: 0 clean, 1 findings, 2 unusable input.

Thresholds are the internal heuristics in SKILL.md (Magic Number 0.75, CAC payback
18 months, win rate 25%, LTV:CAC 3x, 50-80% of reps at quota). They are rules of
thumb, not a sourced benchmark.
"""

import argparse
import json
import math
import sys
from statistics import median


class InputError(Exception):
    pass


def num(v, where, positive=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{where} must be a number, got {json.dumps(v)}")
    if v < 0 or (positive and v == 0):
        raise InputError(f"{where} must be {'greater than 0' if positive else 'not negative'}, got {v}")
    return float(v)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(d, dict):
        raise InputError("top level must be a JSON object (revenue, costs, pipeline, rep_attainments)")
    return d


def section(d, name):
    s = d.get(name, {})
    if not isinstance(s, dict):
        raise InputError(f"'{name}' must be an object")
    return s


def money(x):
    return f"${x:,.0f}"


def analyze(d):
    rev, costs, pipe = section(d, "revenue"), section(d, "costs"), section(d, "pipeline")
    reps = d.get("rep_attainments")
    metrics, skipped, findings = {}, [], []

    def add(rule, severity, found, threshold, fix):
        findings.append({"rule": rule, "severity": severity, "found": found, "threshold": threshold, "fix": fix})

    def get(sec, key, label, positive=False):
        if key not in sec:
            return None
        return num(sec[key], f"{label}.{key}", positive)

    # Magic number
    nn = get(rev, "net_new_arr_quarter", "revenue")
    pq = get(costs, "prior_q_sm_spend", "costs", positive=True)
    if nn is not None and pq is not None:
        m = nn * 4 / pq
        metrics["magic_number"] = round(m, 2)
        if m < 0.75:
            add("Magic Number below 0.75", "critical" if m < 0.5 else "warning",
                f"{m:.2f} = {money(nn)} net new ARR x 4 / {money(pq)} prior-quarter S&M",
                "> 0.75 (SKILL.md heuristic; < 0.5 is a red flag)",
                f"At this net new ARR, prior-quarter S&M would need to be <= {money(nn * 4 / 0.75)} "
                f"(now {money(pq)}); cut the lowest-ROI channel before hiring.")
    else:
        skipped.append("magic_number: needs revenue.net_new_arr_quarter and costs.prior_q_sm_spend (> 0)")

    # CAC payback and LTV:CAC
    sm = get(costs, "total_sm_spend_period", "costs")
    nc = get(rev, "new_customers", "revenue", positive=True)
    arr = get(rev, "avg_arr_per_customer", "revenue", positive=True)
    gm = get(rev, "gross_margin_pct", "revenue", positive=True)
    if None not in (sm, nc, arr, gm):
        if gm > 100:
            raise InputError("revenue.gross_margin_pct must be a percentage up to 100")
        cac = sm / nc
        months = cac / (arr * gm / 100) * 12
        metrics["cac"] = round(cac, 0)
        metrics["cac_payback_months"] = round(months, 1)
        if months > 18:
            add("CAC payback above 18 months", "critical" if months > 24 else "warning",
                f"{months:.1f} months = CAC {money(cac)} / ({money(arr)} ARR x {gm:g}% margin)",
                "< 18 months (SKILL.md heuristic; > 24 is a red flag)",
                f"For 18 months, CAC must be <= {money(arr * gm / 100 * 1.5)} (now {money(cac)}) or ARR per "
                f"customer >= {money(cac / (gm / 100) / 1.5)}.")
        life = get(rev, "avg_customer_lifetime_months", "revenue", positive=True)
        if life is not None:
            ltv = arr * gm / 100 * life / 12
            ratio = ltv / cac if cac > 0 else None
            metrics["ltv_cac"] = None if ratio is None else round(ratio, 1)
            if ratio is not None and ratio < 3:
                add("LTV:CAC below 3x", "warning", f"{ratio:.1f}x = LTV {money(ltv)} / CAC {money(cac)}",
                    ">= 3x (SKILL.md heuristic)",
                    f"Raise lifetime or margin, or cut CAC to <= {money(ltv / 3)}.")
        else:
            skipped.append("ltv_cac: needs revenue.avg_customer_lifetime_months (no default is assumed)")
    else:
        skipped.append("cac_payback: needs costs.total_sm_spend_period, revenue.new_customers, "
                       "revenue.avg_arr_per_customer, revenue.gross_margin_pct (no defaults are assumed)")

    # Win rate
    w, l = get(pipe, "closed_won", "pipeline"), get(pipe, "closed_lost", "pipeline")
    if w is not None and l is not None and w + l > 0:
        wr = w / (w + l) * 100
        metrics["win_rate_pct"] = round(wr, 1)
        if wr < 25:
            need = math.ceil(l / 3 - w)
            add("Win rate below 25%", "critical" if wr < 15 else "warning",
                f"{wr:.1f}% = {w:g} won / {w + l:g} closed", "> 25% (SKILL.md heuristic; < 15% is a red flag)",
                f"At {l:g} losses you need {w + need:g} wins (+{need}) for 25%; apply MEDDPICC "
                f"(Economic Buyer, Champion) as a stage-2 exit gate to stop unqualified deals entering.")
    else:
        skipped.append("win_rate: needs pipeline.closed_won and pipeline.closed_lost (at least one deal closed)")

    # Sales cycle
    cyc = get(pipe, "avg_sales_cycle_days", "pipeline", positive=True)
    trend = pipe.get("cycle_trend")
    if cyc is not None:
        metrics["avg_sales_cycle_days"] = cyc
    if trend is not None:
        if trend not in ("increasing", "stable", "decreasing"):
            raise InputError("pipeline.cycle_trend must be increasing, stable or decreasing")
        metrics["cycle_trend"] = trend
        if trend == "increasing":
            add("Sales cycle lengthening", "warning", f"cycle trend '{trend}'" + (f", average {cyc:g} days" if cyc else ""),
                "stable or decreasing", "Compare stage durations of the last two quarters' closed deals and fix the stage that grew.")

    # Quota attainment
    if reps is not None:
        if not isinstance(reps, list) or not reps:
            raise InputError("'rep_attainments' must be a non-empty list of percentages")
        vals = [num(x, f"rep_attainments[{i}]") for i, x in enumerate(reps)]
        hit = sum(1 for x in vals if x >= 100) / len(vals) * 100
        low = sum(1 for x in vals if x < 50) / len(vals) * 100
        med = median(vals)
        metrics["quota_attainment"] = {"reps": len(vals), "hitting_quota_pct": round(hit, 1),
                                        "below_50_pct": round(low, 1), "median_attainment_pct": round(med, 1)}
        if hit < 50:
            add("Under half of reps at quota", "warning", f"{hit:.0f}% of {len(vals)} reps at 100%+ (median {med:.0f}%)",
                "60-70% of reps at quota; < 50% suggests quota too high (SKILL.md heuristic)",
                f"Recalibrate toward the median rep: quota x {med / 100:.2f} would put the median rep at 100%; "
                f"check ramp and territory balance first.")
        elif hit > 80:
            add("Over 80% of reps at quota", "warning", f"{hit:.0f}% of {len(vals)} reps at 100%+",
                "60-70% of reps at quota; > 80% suggests quota too low (SKILL.md heuristic)",
                "Raise quota for next period; review whether territories are over-weighted.")
        if low > 25:
            add("More than 25% of reps below 50% attainment", "warning", f"{low:.0f}% of reps below 50%",
                "<= 25% of reps below 50% (internal heuristic)", "Review ramp status and pipeline per rep for the bottom group.")
    else:
        skipped.append("quota_attainment: needs rep_attainments (list of percentages)")

    if not metrics:
        raise InputError("no metric could be computed; provide at least one complete input group "
                         "(" + "; ".join(skipped) + ")")
    order = {"critical": 0, "warning": 1}
    return {"company": str(d.get("company", "unnamed")), "read": {"metrics_computed": len(metrics),
            "metrics_not_computed": len(skipped)}, "metrics": metrics, "not_computed": skipped,
            "findings": findings,
            "next_actions": [f"{f['rule']}: {f['fix']}" for f in sorted(findings, key=lambda f: order[f["severity"]])][:3],
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def text(r):
    L = [f"Sales efficiency: {r['company']}",
         f"Computed {r['read']['metrics_computed']} metric group(s); not computed: {r['read']['metrics_not_computed']}."]
    for k, v in r["metrics"].items():
        L.append(f"  {k}: {v}")
    for s in r["not_computed"]:
        L.append(f"  NOT COMPUTED {s}")
    if r["findings"]:
        L.append("Findings:")
        for f in r["findings"]:
            L.append(f"  [{f['severity']}] {f['rule']}: {f['found']}")
            L.append(f"      threshold: {f['threshold']}")
            L.append(f"      fix: {f['fix']}")
        L.append("Next actions:")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append(r["verdict"])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Magic Number, CAC payback, LTV:CAC, win rate, quota attainment. "
                                 "Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file with revenue, costs, pipeline, rep_attainments")
    ap.add_argument("--input", help="JSON file (same as the positional argument)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given (pass a path or --input)")
        res = analyze(load(path))
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else text(res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
