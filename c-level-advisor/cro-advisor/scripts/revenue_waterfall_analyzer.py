#!/usr/bin/env python3
"""Revenue Waterfall Analyzer: NRR, GRR and net new ARR per period, with findings.

Reads a JSON file of periods (opening, new logo, expansion, contraction, churn ARR).
Exit codes: 0 clean, 1 findings, 2 unusable input.

Thresholds are the internal heuristics in SKILL.md (NRR 100/90, GRR 80/85,
expansion 5% of opening ARR). They are rules of thumb, not a sourced benchmark.
"""

import argparse
import json
import math
import sys

REQUIRED = ["opening_arr", "new_logo_arr", "expansion_arr", "contraction_arr", "churned_arr"]


class InputError(Exception):
    pass


def num(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InputError(f"{where} must be a number, got {json.dumps(value)}")
    if value < 0:
        raise InputError(f"{where} must not be negative, got {value}")
    return float(value)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a 'periods' list")
    periods = data.get("periods")
    if not isinstance(periods, list) or not periods:
        raise InputError("'periods' must be a non-empty list of ARR waterfall periods")
    return data


def analyze_period(raw, idx):
    where = f"periods[{idx}]"
    if not isinstance(raw, dict):
        raise InputError(f"{where} must be an object")
    missing = [k for k in REQUIRED if k not in raw]
    if missing:
        raise InputError(f"{where} is missing {', '.join(missing)} (missing data is not treated as 0)")
    v = {k: num(raw[k], f"{where}.{k}") for k in REQUIRED}
    if v["opening_arr"] <= 0:
        raise InputError(f"{where}.opening_arr must be greater than 0 (NRR is undefined without an opening base)")
    o = v["opening_arr"]
    closing = o + v["new_logo_arr"] + v["expansion_arr"] - v["contraction_arr"] - v["churned_arr"]
    return {
        "period": str(raw.get("period", f"period {idx + 1}")),
        **v,
        "closing_arr": round(closing, 2),
        "net_new_arr": round(closing - o, 2),
        "nrr_pct": round((o + v["expansion_arr"] - v["contraction_arr"] - v["churned_arr"]) / o * 100, 1),
        "grr_pct": round((o - v["contraction_arr"] - v["churned_arr"]) / o * 100, 1),
        "expansion_rate_pct": round(v["expansion_arr"] / o * 100, 1),
        "churn_rate_pct": round(v["churned_arr"] / o * 100, 1),
        "contraction_rate_pct": round(v["contraction_arr"] / o * 100, 1),
    }


def money(x):
    return f"${x:,.0f}"


def find_issues(rows):
    issues = []
    last = rows[-1]
    o = last["opening_arr"]
    lbl = last["period"]

    def add(rule, severity, quote, threshold, fix):
        issues.append({"rule": rule, "severity": severity, "period": lbl, "found": quote,
                       "threshold": threshold, "fix": fix})

    lost = last["churned_arr"] + last["contraction_arr"]
    if last["nrr_pct"] < 100:
        need = o - (o + last["expansion_arr"] - lost)
        sev = "critical" if last["nrr_pct"] < 90 else "warning"
        add("NRR below 100%", sev, f"NRR {last['nrr_pct']}% (opening {money(o)}, expansion "
            f"{money(last['expansion_arr'])}, churn+contraction {money(lost)})",
            "NRR >= 100% (SKILL.md heuristic; below 90% = critical)",
            f"Close the {money(need)} gap: win back or retain {money(need)} of churned/contracted ARR, or add "
            f"{money(need)} expansion, before adding sales capacity.")
    if last["grr_pct"] < 80:
        add("GRR below 80%", "critical", f"GRR {last['grr_pct']}% (churn {money(last['churned_arr'])}, "
            f"contraction {money(last['contraction_arr'])})", "GRR >= 80% (SKILL.md heuristic; target > 85%)",
            f"Run a churn review of the {money(lost)} lost; to reach 85% GRR, lost ARR must be <= {money(o * 0.15)}.")
    elif last["grr_pct"] < 85:
        add("GRR below 85% target", "warning", f"GRR {last['grr_pct']}%", "GRR > 85% (SKILL.md heuristic)",
            f"Cut churn+contraction from {money(lost)} to <= {money(o * 0.15)} next period.")
    if last["expansion_rate_pct"] < 5:
        add("Expansion below 5% of opening ARR", "warning",
            f"expansion {money(last['expansion_arr'])} = {last['expansion_rate_pct']}% of {money(o)}",
            "expansion >= 5% of opening ARR per period (internal heuristic)",
            f"Target {money(o * 0.05)} expansion: set upsell triggers on usage and a cross-sell offer for the top accounts.")
    if last["expansion_arr"] < last["churned_arr"]:
        add("Churn exceeds expansion", "warning",
            f"churn {money(last['churned_arr'])} > expansion {money(last['expansion_arr'])}",
            "expansion >= churn", "Segment churned logos by plan and tenure; fix the largest cause first.")
    if len(rows) >= 2:
        prev = rows[-2]
        if last["churn_rate_pct"] > prev["churn_rate_pct"] * 1.1 and last["churn_rate_pct"] > 0:
            add("Churn rate rising", "warning",
                f"churn {prev['churn_rate_pct']}% ({prev['period']}) -> {last['churn_rate_pct']}% ({lbl})",
                "churn rate not up more than 10% period over period (internal heuristic)",
                "Pull the churned accounts from this period and tag the reason for each.")
        if last["nrr_pct"] < prev["nrr_pct"] - 2:
            add("NRR declining", "warning", f"NRR {prev['nrr_pct']}% ({prev['period']}) -> {last['nrr_pct']}% ({lbl})",
                "NRR drop of more than 2 points (internal heuristic)",
                "Compare cohorts by plan tier to find where the drop sits.")
    for a, b in zip(rows, rows[1:]):
        if abs(a["closing_arr"] - b["opening_arr"]) > 0.5:
            issues.append({"rule": "Periods do not chain", "severity": "warning", "period": b["period"],
                           "found": f"{a['period']} closing {money(a['closing_arr'])} != {b['period']} opening {money(b['opening_arr'])}",
                           "threshold": "closing ARR of one period equals the next opening ARR",
                           "fix": "Reconcile the two periods (reactivations, FX, or a missing component)."})
    return issues


def analyze(data):
    rows = [analyze_period(p, i) for i, p in enumerate(data["periods"])]
    issues = find_issues(rows)
    n = len(rows)
    return {
        "company": str(data.get("company", "unnamed")),
        "read": {"periods": n, "fields_per_period": len(REQUIRED)},
        "periods": rows,
        "summary": {
            "closing_arr": rows[-1]["closing_arr"],
            "arr_change": round(rows[-1]["closing_arr"] - rows[0]["opening_arr"], 2),
            "avg_nrr_pct": round(sum(r["nrr_pct"] for r in rows) / n, 1),
            "avg_grr_pct": round(sum(r["grr_pct"] for r in rows) / n, 1),
        },
        "findings": issues,
        "next_actions": [f"{i['rule']}: {i['fix']}" for i in
                         sorted(issues, key=lambda x: x["severity"] != "critical")][:3],
        "verdict": "PASS" if not issues else f"FIX {len(issues)} issue{'s' if len(issues) != 1 else ''}",
    }


def text(res):
    L = [f"Revenue waterfall: {res['company']}",
         f"Read {res['read']['periods']} period(s), {res['read']['fields_per_period']} fields each."]
    for p in res["periods"]:
        L.append(f"  {p['period']}: {money(p['opening_arr'])} -> {money(p['closing_arr'])} "
                 f"(net new {money(p['net_new_arr'])}) NRR {p['nrr_pct']}% GRR {p['grr_pct']}% "
                 f"expansion {p['expansion_rate_pct']}% churn {p['churn_rate_pct']}%")
    if res["findings"]:
        L.append("Findings:")
        for f in res["findings"]:
            L.append(f"  [{f['severity']}] {f['rule']} ({f['period']}): {f['found']}")
            L.append(f"      threshold: {f['threshold']}")
            L.append(f"      fix: {f['fix']}")
        L.append("Next actions:")
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append(res["verdict"])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="ARR waterfall: NRR, GRR, net new ARR, findings with fixes. "
                                 "Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file with a 'periods' list")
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
