#!/usr/bin/env python3
"""Upgrade Funnel Analyzer - step-over-step conversion for an in-product upgrade funnel.

Input: {"steps": [{"name": "...", "users": N}, ...], "avg_revenue_per_upgrade": X (optional),
"period_days": D (optional)}. Computes conversion and drop-off per step, flags the weakest
step, and checks known step transitions against reference ranges.

The reference ranges are rough internal heuristics, NOT published benchmarks; use your own
history where you have it. A step with no reference range is reported without a rating.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 upgrade_funnel_analyzer.py funnel.json
    python3 upgrade_funnel_analyzer.py funnel.json --format json
"""

import argparse
import json
import sys

# Keyed by normalised "<from>_to_<to>" step names. Internal heuristics, not sourced benchmarks.
REFERENCE = {
    "paywall_impression_to_click": {"target": 10.0, "floor": 3.0, "label": "Paywall CTR"},
    "click_to_plan_select": {"target": 80.0, "floor": 50.0, "label": "Plan selection"},
    "plan_select_to_payment_start": {"target": 75.0, "floor": 45.0, "label": "Payment start"},
    "payment_start_to_complete": {"target": 70.0, "floor": 35.0, "label": "Payment complete"},
}
ACTIONS = {
    "paywall_impression_to_click": [
        "Move the trigger to after the activation event (set fires_before_activation false)",
        "Rewrite the headline as 'Unlock <feature> to <outcome>'",
        "Add a blurred preview of the gated result above the button"],
    "click_to_plan_select": [
        "Pre-select the recommended plan and show a 3-row comparison",
        "Keep plan selection inside the same modal"],
    "plan_select_to_payment_start": [
        "Show the final price (tax included) on the plan card before the payment step",
        "Offer a saved payment method or wallet button first"],
    "payment_start_to_complete": [
        "Pre-fill email and name; add wallet payment options",
        "Check payment-error logs for the top decline reason",
        "Keep the flow in-context instead of redirecting"],
}


class InputError(Exception):
    pass


def key(name):
    return "_".join(str(name).lower().split())


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise InputError('expected {"steps": [{"name": "...", "users": N}, ...]}')
    steps = data["steps"]
    if len(steps) < 2:
        raise InputError("at least 2 steps are required")
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or not s.get("name"):
            raise InputError(f"step {i} needs a 'name'")
        u = s.get("users")
        if isinstance(u, bool) or not isinstance(u, (int, float)) or u < 0:
            raise InputError(f"step {i} ({s['name']!r}): 'users' must be a non-negative number, got {u!r}")
    if steps[0]["users"] == 0:
        raise InputError("the first step has 0 users; nothing to analyse")
    for k in ("avg_revenue_per_upgrade", "period_days"):
        v = data.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0):
            raise InputError(f"{k} must be a positive number")
    return data


def analyze(data):
    steps = data["steps"]
    rows, findings = [], []
    for a, b in zip(steps, steps[1:]):
        k = f"{key(a['name'])}_to_{key(b['name'])}"
        conv = b["users"] / a["users"] * 100 if a["users"] else None
        ref = REFERENCE.get(k)
        row = {"from": a["name"], "to": b["name"], "from_users": a["users"], "to_users": b["users"],
               "conversion_pct": None if conv is None else round(conv, 2),
               "drop_off_pct": None if conv is None else round(100 - conv, 2),
               "users_lost": a["users"] - b["users"], "reference": None, "rating": "no reference range"}
        if conv is None:
            row["rating"] = "n/a (0 users entering step)"
        elif b["users"] > a["users"]:
            findings.append({"severity": "error", "step": f"{a['name']} -> {b['name']}",
                             "quote": f"{a['users']} -> {b['users']} users",
                             "rule": "later step has more users than the step before it (not a funnel)",
                             "fix": "Count the same cohort at every step (users who reached the previous step)"})
            row["rating"] = "invalid"
        elif ref:
            row["reference"] = {"target_pct": ref["target"], "floor_pct": ref["floor"], "source": "internal heuristic"}
            if conv >= ref["target"]:
                row["rating"] = "at or above reference"
            elif conv >= ref["floor"]:
                row["rating"] = "below reference"
            else:
                row["rating"] = "well below reference"
                findings.append({"severity": "error", "step": f"{a['name']} -> {b['name']}",
                                 "quote": f"{conv:.1f}% ({b['users']:,} of {a['users']:,})",
                                 "rule": f"{ref['label']} below {ref['floor']}% floor (internal heuristic)",
                                 "fix": ACTIONS[k][0], "more": ACTIONS[k][1:]})
            if row["rating"] == "below reference":
                findings.append({"severity": "warn", "step": f"{a['name']} -> {b['name']}",
                                 "quote": f"{conv:.1f}% (reference {ref['target']}%)",
                                 "rule": f"{ref['label']} under the {ref['target']}% reference (internal heuristic)",
                                 "fix": ACTIONS[k][0], "more": ACTIONS[k][1:]})
        rows.append(row)

    valid = [r for r in rows if r["conversion_pct"] is not None and r["rating"] != "invalid"]
    worst = min(valid, key=lambda r: r["conversion_pct"]) if valid else None
    if worst and not any(f["step"] == f"{worst['from']} -> {worst['to']}" for f in findings) and worst["reference"] is None \
            and worst["conversion_pct"] < 50:
        findings.append({"severity": "warn", "step": f"{worst['from']} -> {worst['to']}",
                         "quote": f"{worst['conversion_pct']}% ({worst['to_users']:,} of {worst['from_users']:,})",
                         "rule": "weakest step in the funnel and no reference range exists for it",
                         "fix": f"Watch 10 sessions or check logs for why users leave between '{worst['from']}' and '{worst['to']}'"})
    findings.sort(key=lambda f: 0 if f["severity"] == "error" else 1)

    top, bottom = steps[0]["users"], steps[-1]["users"]
    revenue = None
    rev = data.get("avg_revenue_per_upgrade")
    if rev and worst and worst["reference"]:
        gap = worst["reference"]["target_pct"] - worst["conversion_pct"]
        if gap > 0 and worst["to_users"] > 0:
            extra = worst["from_users"] * gap / 100
            downstream = bottom / worst["to_users"]
            ups = extra * downstream
            revenue = {"step": f"{worst['from']} -> {worst['to']}",
                       "extra_users_if_at_reference": round(extra),
                       "extra_upgrades_downstream": round(ups, 1),
                       "extra_revenue_per_funnel_period": round(ups * rev, 2),
                       "basis": "estimate: reaching the heuristic reference at the weakest step, current downstream rates unchanged"}
            if data.get("period_days"):
                revenue["extra_revenue_per_year"] = round(ups * rev * 365 / data["period_days"], 2)
                revenue["annualised_from_period_days"] = data["period_days"]
    n = len(findings)
    return {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "read": {"steps": len(steps), "top_of_funnel": top, "bottom_of_funnel": bottom,
                 "overall_conversion_pct": round(bottom / top * 100, 2)},
        "weakest_step": None if not worst else {"step": f"{worst['from']} -> {worst['to']}", "conversion_pct": worst["conversion_pct"]},
        "step_analysis": rows, "findings": findings,
        "next_actions": [f"{f['step']}: {f['fix']}" for f in findings[:3]],
        "revenue_estimate": revenue,
        "note": "Reference ranges are internal heuristics, not published benchmarks. Prefer your own prior-period data.",
    }


def render(r):
    o = ["Upgrade funnel analysis",
         f"Read: {r['read']['steps']} steps, {r['read']['top_of_funnel']:,} -> {r['read']['bottom_of_funnel']:,} users "
         f"({r['read']['overall_conversion_pct']}% overall)"]
    for s in r["step_analysis"]:
        c = "n/a" if s["conversion_pct"] is None else f"{s['conversion_pct']}%"
        o.append(f"  {s['from']} -> {s['to']}: {s['from_users']:,} -> {s['to_users']:,} ({c}), {s['rating']}")
    if r["weakest_step"]:
        o.append(f"Weakest step: {r['weakest_step']['step']} ({r['weakest_step']['conversion_pct']}%)")
    for f in r["findings"]:
        o += ["", f"[{f['severity'].upper()}] {f['step']}: {f['quote']}", f"  Rule: {f['rule']}", f"  Fix: {f['fix']}"]
        for m in f.get("more", []):
            o.append(f"       also: {m}")
    if r["next_actions"]:
        o += ["", "Next actions (highest impact first):"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    rv = r["revenue_estimate"]
    if rv:
        o += ["", f"Revenue estimate ({rv['step']}): +{rv['extra_users_if_at_reference']:,} users, "
                  f"+{rv['extra_upgrades_downstream']} upgrades, ${rv['extra_revenue_per_funnel_period']:,.2f} per funnel period"]
        if "extra_revenue_per_year" in rv:
            o.append(f"  annualised: ${rv['extra_revenue_per_year']:,.2f} (from period_days={rv['annualised_from_period_days']})")
        o.append(f"  {rv['basis']}")
    o += ["", r["note"], r["verdict"]]
    return "\n".join(o)


def main():
    ap = argparse.ArgumentParser(description="Analyse an upgrade funnel (JSON) step by step.")
    ap.add_argument("input_file", help='JSON file: {"steps": [{"name": "...", "users": N}, ...]} ("-" for stdin)')
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        r = analyze(load(a.input_file))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
