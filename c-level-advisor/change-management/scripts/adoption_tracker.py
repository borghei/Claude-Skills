#!/usr/bin/env python3
"""Adoption Tracker - separate real adoption from compliance using weekly metrics.

Reads a JSON file with weekly_data (usage, reversion, satisfaction, support tickets), optional
targets and optional group_data. Default targets (80% usage by week 8, <10% reversion, 60%
satisfaction) are heuristics from SKILL.md and are labelled as defaults in the output.

Exit codes: 0 true adoption on track, 1 findings, 2 unusable input.
"""
import argparse
import json

from _common import InputError, load_json, number, run

DEFAULTS = {"usage_rate_pct": 80, "reversion_rate_pct": 10, "satisfaction_pct": 60, "target_week": 8}
METRICS = ("usage_rate_pct", "reversion_rate_pct", "satisfaction_pct", "support_requests")


def track(data):
    weeks = data.get("weekly_data")
    if not isinstance(weeks, list) or not weeks:
        raise InputError("weekly_data is required: a non-empty list of weekly objects")
    supplied = data.get("targets", {})
    if not isinstance(supplied, dict):
        raise InputError("targets must be an object")
    targets = {k: supplied.get(k, v) for k, v in DEFAULTS.items()}
    defaulted = [k for k in DEFAULTS if k not in supplied]
    for k, v in targets.items():
        number(v, f"targets.{k}", 1 if k == "target_week" else 0, 1000 if k == "target_week" else 100)
    trend = []
    for i, w in enumerate(weeks, 1):
        if not isinstance(w, dict):
            raise InputError(f"weekly_data[{i}] must be an object")
        row = {"week": i}
        for m in METRICS:
            row[m] = number(w[m], f"weekly_data[{i}].{m}", 0, 1e9 if m == "support_requests" else 100) if m in w else None
        trend.append(row)
    cur, prev = trend[-1], trend[-2] if len(trend) > 1 else None
    n, tw = len(trend), targets["target_week"]
    expected = round(targets["usage_rate_pct"] * min(1, n / tw), 1)  # linear ramp: heuristic
    missing = [m for m in ("usage_rate_pct", "satisfaction_pct", "reversion_rate_pct") if cur[m] is None]
    findings = []
    adoption = "Undetermined"
    if not missing:
        hu, hs = cur["usage_rate_pct"] >= expected, cur["satisfaction_pct"] >= targets["satisfaction_pct"]
        lr = cur["reversion_rate_pct"] <= targets["reversion_rate_pct"]
        if hu and hs and lr:
            adoption = "True Adoption"
        elif hu and not hs:
            adoption = "Compliance Only"
        elif hs and not hu:
            adoption = "Partial Adoption"
        else:
            adoption = "Failed Adoption" if not hu and not hs else "Reverting"
        if not hu:
            findings.append({"rule": "usage-behind-ramp", "quote": f"week {n} usage {cur['usage_rate_pct']}%",
                             "threshold": f"expected >= {expected}% (linear ramp to {targets['usage_rate_pct']}% by week {tw}, heuristic)",
                             "fix": "Segment non-users and run a 1:1 ADKAR diagnosis with each group; add practice time before more training"})
        if not lr:
            findings.append({"rule": "reversion-high", "quote": f"week {n} reversion {cur['reversion_rate_pct']}%",
                             "threshold": f"<= {targets['reversion_rate_pct']}%", "fix": "Remove old-system access for the users who reverted, after asking each why they went back"})
        if not hs:
            findings.append({"rule": "satisfaction-low", "quote": f"week {n} satisfaction {cur['satisfaction_pct']}%",
                             "threshold": f">= {targets['satisfaction_pct']}%", "fix": "Ask 'is the new way better?' with a free-text reason; fix the top two reasons before enforcing further"})
    else:
        findings.append({"rule": "metrics-missing", "quote": f"week {n} lacks {', '.join(missing)}", "threshold": "usage, reversion and satisfaction are needed to classify",
                         "fix": "Add the missing fields to the latest weekly_data entry"})
    support_trend = None
    if prev and cur["support_requests"] is not None and prev["support_requests"] is not None:
        support_trend = "Declining" if cur["support_requests"] < prev["support_requests"] else "Increasing" if cur["support_requests"] > prev["support_requests"] else "Flat"
        if support_trend == "Increasing":
            findings.append({"rule": "support-rising", "quote": f"support tickets {prev['support_requests']} -> {cur['support_requests']}",
                             "threshold": "week-over-week increase", "fix": "Read the last week's tickets, rank by count, and publish a fix or guide for the top three"})
    at_risk = []
    for g in data.get("group_data", []):
        if not isinstance(g, dict) or "usage_rate_pct" not in g:
            raise InputError("each group_data entry needs name and usage_rate_pct")
        u = number(g["usage_rate_pct"], "group_data.usage_rate_pct")
        if u < 50:
            at_risk.append({"group": g.get("name", "unnamed"), "usage_rate_pct": u, "concern": g.get("primary_concern")})
            findings.append({"rule": "group-at-risk", "quote": f"{g.get('name', 'unnamed')} usage {u}%" + (f", concern '{g['primary_concern']}'" if g.get("primary_concern") else ""),
                             "threshold": "group usage < 50% (heuristic)", "fix": f"Hold a 1:1 with the {g.get('name', 'group')} lead this week to find which ADKAR phase is broken"})
    if n >= tw and cur["usage_rate_pct"] is not None and cur["usage_rate_pct"] >= targets["usage_rate_pct"] and not findings:
        decision = "Target met: set a date to retire the old system"
    else:
        decision = None
    return {"change_name": data.get("change_name", ""), "go_live_date": data.get("go_live_date", ""),
            "read": {"weeks": n, "groups": len(data.get("group_data", [])), "missing_in_latest_week": missing},
            "targets": targets, "targets_defaulted": defaulted, "expected_usage_pct": expected,
            "current": cur, "support_trend": support_trend, "adoption_type": adoption, "trend": trend,
            "at_risk_groups": at_risk, "decision": decision, "findings": findings,
            "next_actions": [f["fix"] for f in findings[:3]],
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def to_text(r):
    c = r["current"]
    f = lambda v: "n/a" if v is None else f"{v:g}"
    L = [f"ADOPTION: {r['change_name'] or 'unnamed change'} (go-live {r['go_live_date'] or 'not given'})",
         f"Read: {r['read']['weeks']} weeks, {r['read']['groups']} groups"
         + (f"; latest week missing {', '.join(r['read']['missing_in_latest_week'])}" if r["read"]["missing_in_latest_week"] else ""),
         "Targets: " + ", ".join(f"{k}={v}" for k, v in r["targets"].items()) + (f" (defaults used for: {', '.join(r['targets_defaulted'])})" if r["targets_defaulted"] else ""),
         f"Latest week {c['week']}: usage {f(c['usage_rate_pct'])}% (ramp expects {r['expected_usage_pct']}%), reversion {f(c['reversion_rate_pct'])}%, "
         f"satisfaction {f(c['satisfaction_pct'])}%, tickets {f(c['support_requests'])} ({r['support_trend'] or 'no trend'})",
         f"Adoption type: {r['adoption_type']}", "", "Week  usage  revert  satis  tickets"]
    for t in r["trend"]:
        L.append(f"W{t['week']:<4}{f(t['usage_rate_pct']):>6}{f(t['reversion_rate_pct']):>8}{f(t['satisfaction_pct']):>7}{f(t['support_requests']):>9}")
    if r["findings"]:
        L += ["", "FINDINGS:"] + [f"  - [{x['rule']}] {x['quote']} ({x['threshold']})\n      fix: {x['fix']}" for x in r["findings"]]
        L += ["", "NEXT ACTIONS:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    if r["decision"]:
        L += ["", r["decision"]]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Track change adoption from weekly metrics in a JSON file")
    ap.add_argument("--input", "-i", help="JSON file ('-' for stdin)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    r = track(load_json(a.input))
    print(json.dumps(r, indent=2) if a.json or a.format == "json" else to_text(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    run(main)
