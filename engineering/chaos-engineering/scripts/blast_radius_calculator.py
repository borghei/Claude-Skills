#!/usr/bin/env python3
"""
blast_radius_calculator.py - Size the blast radius of a chaos experiment from your numbers.

Inputs: total users, percent targeted, intended duration, detect and abort time. Optional:
sessions per user per day, fallback success rate, revenue per session, maturity level.
Anything you do not supply is reported as "not provided", never guessed.

With --maturity-level the plan is checked against that level's caps (internal heuristics
from references/chaos-principles-and-maturity.md, not an industry standard).

Exit codes: 0 within caps (or no level given), 1 plan exceeds a cap, 2 unusable input.

Usage:
    python3 scripts/blast_radius_calculator.py --users 100000 --percent-targeted 1 --duration 60
    python3 scripts/blast_radius_calculator.py --users 10000000 --percent-targeted 8 --duration 900 \
        --maturity-level L3 --sessions-per-user-per-day 4 --revenue-per-session 0.50 --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Internal heuristics (not an external benchmark): max % of prod traffic and max duration per level.
CAPS = {
    "L1": {"env": "staging only", "max_pct": None, "max_duration_sec": 1800},
    "L2": {"env": "staging, scheduled", "max_pct": None, "max_duration_sec": 3600},
    "L3": {"env": "production canary, time-boxed", "max_pct": 5.0, "max_duration_sec": 600},
    "L4": {"env": "production continuous", "max_pct": 10.0, "max_duration_sec": 1800},
}

ABORT_THRESHOLDS = {
    "user_visible_error_rate": ">0.5% sustained for 60s (heuristic starting point; tune to your SLO)",
    "p99_latency": ">100% above baseline for 5 min (heuristic; tune to your SLO)",
    "unrelated_service_alert": "any alert on an unrelated service",
    "real_incident": "abort immediately and hand off to on-call",
}


class Bad(Exception):
    pass


def positive(name: str, v: float, allow_zero: bool = False) -> None:
    if v < 0 or (v == 0 and not allow_zero):
        raise Bad(f"{name} must be {'>= 0' if allow_zero else '> 0'}, got {v}")


def compute(a: argparse.Namespace) -> dict:
    positive("--users", a.users)
    if not 0 < a.percent_targeted <= 100:
        raise Bad(f"--percent-targeted must be above 0 and at most 100, got {a.percent_targeted}")
    positive("--duration", a.duration)
    positive("--detect-sec", a.detect_sec, True)
    positive("--abort-sec", a.abort_sec, True)
    if a.sessions_per_user_per_day is not None:
        positive("--sessions-per-user-per-day", a.sessions_per_user_per_day)
    if a.revenue_per_session is not None:
        positive("--revenue-per-session", a.revenue_per_session, True)
    if a.fallback_success_rate is not None and not 0 <= a.fallback_success_rate <= 1:
        raise Bad(f"--fallback-success-rate must be 0-1, got {a.fallback_success_rate}")

    targeted = int(a.users * a.percent_targeted / 100.0)
    window = a.detect_sec + a.abort_sec
    # The run ends by itself at --duration, so exposure never exceeds it.
    exposure = min(window, a.duration)
    est: dict = {
        "users_targeted": targeted,
        "exposure_window_sec": exposure,
        "detect_plus_abort_sec": window,
        "sessions_full_duration": None,
        "sessions_exposed_worst": None,
        "sessions_exposed_best": None,
        "revenue_at_risk_worst": None,
        "revenue_at_risk_best": None,
    }
    if a.sessions_per_user_per_day is not None:
        spd = a.sessions_per_user_per_day
        est["sessions_full_duration"] = int(targeted * spd * a.duration / 86400)
        worst = int(targeted * spd * exposure / 86400)
        est["sessions_exposed_worst"] = worst
        if a.fallback_success_rate is not None:
            est["sessions_exposed_best"] = int(worst * (1 - a.fallback_success_rate))
        if a.revenue_per_session is not None:
            est["revenue_at_risk_worst"] = round(worst * a.revenue_per_session, 2)
            if est["sessions_exposed_best"] is not None:
                est["revenue_at_risk_best"] = round(est["sessions_exposed_best"] * a.revenue_per_session, 2)

    findings = []
    lvl = a.maturity_level
    if lvl:
        cap = CAPS[lvl]
        if cap["max_pct"] is not None and a.percent_targeted > cap["max_pct"]:
            findings.append({
                "rule": f"{lvl} traffic cap (internal heuristic)",
                "found": f"--percent-targeted {a.percent_targeted}",
                "threshold": f"<= {cap['max_pct']}% of production traffic",
                "fix": f"re-run with --percent-targeted {cap['max_pct']:g} or lower, or earn the next level first",
            })
        if a.duration > cap["max_duration_sec"]:
            findings.append({
                "rule": f"{lvl} duration cap (internal heuristic)",
                "found": f"--duration {a.duration}",
                "threshold": f"<= {cap['max_duration_sec']} s",
                "fix": f"re-run with --duration {cap['max_duration_sec']} or shorter",
            })
    if window >= a.duration:
        findings.append({
            "rule": "abort window vs duration",
            "found": f"detect {a.detect_sec}s + abort {a.abort_sec}s = {window}s, duration {a.duration}s",
            "threshold": "duration should exceed detect + abort time, or the run ends before anyone can react",
            "fix": f"set --duration above {window} or shorten detection (alerting) first",
        })
    missing = [n for n, v in (("sessions-per-user-per-day", a.sessions_per_user_per_day),
                              ("fallback-success-rate", a.fallback_success_rate),
                              ("revenue-per-session", a.revenue_per_session)) if v is None]
    return {
        "inputs": {
            "users": a.users, "percent_targeted": a.percent_targeted, "duration_sec": a.duration,
            "detect_sec": a.detect_sec, "abort_sec": a.abort_sec,
            "sessions_per_user_per_day": a.sessions_per_user_per_day,
            "fallback_success_rate": a.fallback_success_rate,
            "revenue_per_session": a.revenue_per_session, "maturity_level": lvl,
        },
        "assumed_defaults": {"detect_sec": a.detect_sec, "abort_sec": a.abort_sec,
                             "note": "detect/abort seconds are your inputs or the CLI defaults (60/30); measure yours"},
        "not_provided": missing,
        "estimate": est,
        "caps_by_maturity": CAPS,
        "abort_thresholds": ABORT_THRESHOLDS,
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "next_actions": next_actions(findings, missing, lvl),
    }


def next_actions(findings: list, missing: list, lvl: str | None) -> list[str]:
    acts = [f["fix"] for f in findings][:3]
    if len(acts) < 3 and lvl is None:
        acts.append("pass --maturity-level L1..L4 to check the plan against that level's caps")
    if len(acts) < 3 and missing:
        acts.append("supply --" + missing[0] + " to turn the session/revenue lines from 'not provided' into numbers")
    return acts[:3]


def fmt(v, money=False):
    if v is None:
        return "not provided"
    return f"${v:,.2f}" if money else f"{v:,}"


def render(r: dict) -> str:
    i, e = r["inputs"], r["estimate"]
    o = ["# Blast radius estimate", ""]
    o.append(f"Read: {i['users']:,} users, {i['percent_targeted']}% targeted, {i['duration_sec']}s run, "
             f"detect {i['detect_sec']}s + abort {i['abort_sec']}s.")
    if r["not_provided"]:
        o.append("Not provided (shown as 'not provided', not scored as zero): " + ", ".join(r["not_provided"]))
    o += ["", "## Impact", "",
          f"- Users targeted: {e['users_targeted']:,}",
          f"- Exposure window: {e['exposure_window_sec']}s (min of duration and detect+abort)",
          f"- Sessions over full duration: {fmt(e['sessions_full_duration'])}",
          f"- Sessions exposed, worst case (no fallback): {fmt(e['sessions_exposed_worst'])}",
          f"- Sessions exposed, best case (fallback works): {fmt(e['sessions_exposed_best'])}",
          f"- Revenue at risk, worst / best: {fmt(e['revenue_at_risk_worst'], True)} / {fmt(e['revenue_at_risk_best'], True)}",
          "", "## Caps by maturity level (internal heuristics)", ""]
    for lvl, c in r["caps_by_maturity"].items():
        pct = f"{c['max_pct']:g}% traffic" if c["max_pct"] else "staging (no prod traffic)"
        o.append(f"- {lvl}: {c['env']}; {pct}; max {c['max_duration_sec']}s")
    o += ["", "## Abort thresholds (starting points)", ""]
    o += [f"- {k}: {v}" for k, v in r["abort_thresholds"].items()]
    if r["findings"]:
        o += ["", "## Findings", ""]
        for f in r["findings"]:
            o.append(f"- {f['rule']}: found `{f['found']}`; threshold {f['threshold']}. Fix: {f['fix']}")
    if r["next_actions"]:
        o += ["", "## Next actions", ""] + [f"{n}. {t}" for n, t in enumerate(r["next_actions"], 1)]
    o += ["", r["verdict"]]
    return "\n".join(o)


def main() -> int:
    p = argparse.ArgumentParser(description="Size the blast radius of a chaos experiment",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--users", type=int, required=True, help="total active users")
    p.add_argument("--percent-targeted", type=float, required=True, help="percent of users targeted (0-100)")
    p.add_argument("--duration", type=int, default=300, help="intended duration in seconds (default 300)")
    p.add_argument("--detect-sec", type=int, default=60, help="seconds to detect a regression (default 60)")
    p.add_argument("--abort-sec", type=int, default=30, help="seconds to execute the abort (default 30)")
    p.add_argument("--sessions-per-user-per-day", type=float, default=None, help="optional; enables session counts")
    p.add_argument("--fallback-success-rate", type=float, default=None, help="optional 0-1; enables best case")
    p.add_argument("--revenue-per-session", type=float, default=None, help="optional; enables revenue at risk")
    p.add_argument("--maturity-level", choices=sorted(CAPS), help="check the plan against this level's caps")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the result to this file")
    try:
        a = p.parse_args()
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    try:
        r = compute(a)
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r)
    if a.output:
        Path(a.output).write_text(out + "\n")
        print(f"wrote {a.output}")
    else:
        print(out)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
