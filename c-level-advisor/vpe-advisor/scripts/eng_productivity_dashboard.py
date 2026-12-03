#!/usr/bin/env python3
"""
eng_productivity_dashboard.py - classify engineering teams by DORA band and flag
reliability, on-call and developer-experience problems, from per-team metrics you supply.

A team needs at least 3 of the 4 DORA metrics (deploys_per_week, lead_time_hours_median,
mttr_hours_median, change_fail_rate_pct) to be rated; otherwise it is reported UNRATED.
Missing metrics are listed as missing, never scored as zero.

DORA cut-offs are approximations of the DORA State of DevOps 2023 performance clusters
(deploy: daily+ / weekly+ / monthly+; lead time: under 1 day / 1 week / 1 month;
recovery: under 1 hour / 1 day / 1 week; change-fail rate: ~5% / 10% / 15%). The
non-DORA thresholds (uptime, pages, CI, PR review, DevEx, flake, adoption) are internal
heuristics and are labelled as such in every finding.

Usage:
    python3 scripts/eng_productivity_dashboard.py assets/sample_team_metrics.json
    python3 scripts/eng_productivity_dashboard.py --input team_metrics.json --format json

Input:
{"org_name": "Acme", "as_of": "2026-05-27",
 "teams": [{"id": "payments", "name": "Payments", "engineers": 8,
            "deploys_per_week": 12, "lead_time_hours_median": 6, "mttr_hours_median": 0.5,
            "change_fail_rate_pct": 4,
            "uptime_pct": 99.95, "sev1_quarter": 0, "on_call_pages_per_week": 3,
            "after_hours_page_pct": 15, "ci_minutes_median": 9, "pr_review_hours_median": 5,
            "devex_score": 75, "test_flake_pct": 0.5, "platform_adoption_pct": 85}]}

Exit codes: 0 every team rated and no findings, 1 findings or an UNRATED team, 2 unusable input.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from vpe_common import InputError, add_common_args, emit, fmt, input_path, load_object, number

POINTS = {"elite": 25, "high": 18, "medium": 10, "low": 3}
SOURCE = "DORA State of DevOps 2023 clusters, approximated"

# key, label, unit, bands (limit, band) best-first, higher_is_better, fix by band
DORA = [
    ("deploys_per_week", "deploy frequency", "/wk", [(7, "elite"), (1, "high"), (0.25, "medium")], True,
     "ship smaller changes behind feature flags and automate the release so it can go out at least weekly"),
    ("lead_time_hours_median", "lead time", "h", [(24, "elite"), (168, "high"), (720, "medium")], False,
     "find the longest wait in commit-to-production (review queue, CI, manual approval) and cut it"),
    ("mttr_hours_median", "time to restore", "h", [(1, "elite"), (24, "high"), (168, "medium")], False,
     "add rollback-first runbooks and alert-to-page automation; practice with a game day"),
    ("change_fail_rate_pct", "change fail rate", "%", [(5, "elite"), (10, "high"), (15, "medium")], False,
     "add canary or progressive rollout and pre-merge checks on the services that cause the failures"),
]

# key, label, unit, flagged?(value), rule text, fix. All internal heuristics.
HEURISTICS = [
    ("uptime_pct", "uptime", "%", lambda v: v < 99.9, "below 99.9%",
     "list the top 3 incident causes last quarter and fund the fix for the largest"),
    ("sev1_quarter", "SEV1 incidents this quarter", "", lambda v: v >= 2, "2 or more",
     "review the SEV1 postmortems for a shared cause and assign one owner to remove it"),
    ("on_call_pages_per_week", "pages per week", "", lambda v: v > 5, "above 5",
     "delete or downgrade the 3 noisiest alerts and require every page to have a runbook"),
    ("after_hours_page_pct", "after-hours pages", "%", lambda v: v > 30, "above 30%",
     "move non-urgent alerts to business hours and rotate on-call so no one carries it two weeks running"),
    ("ci_minutes_median", "median CI time", "min", lambda v: v > 20, "above 20 minutes",
     "parallelise the slowest test stage and cache dependencies; target under 10 minutes"),
    ("pr_review_hours_median", "median PR review time", "h", lambda v: v > 24, "above 24 hours",
     "set a 1-business-day review SLA and use a daily review slot"),
    ("devex_score", "DevEx score", "", lambda v: v < 60, "below 60",
     "interview 5 engineers for their top friction and publish the three fixes you will make this quarter"),
    ("test_flake_pct", "test flake rate", "%", lambda v: v > 2, "above 2%",
     "quarantine the flaky tests and give each an owner and a deadline"),
    ("platform_adoption_pct", "platform adoption", "%", lambda v: v < 60, "below 60%",
     "ask the non-adopting teams what blocks them and fix the top blocker"),
]
PCT_KEYS = {"change_fail_rate_pct", "uptime_pct", "after_hours_page_pct", "test_flake_pct",
            "platform_adoption_pct", "devex_score"}


def band_of(value: float, bands: list[tuple[float, str]], higher: bool) -> str:
    for limit, name in bands:
        if (value >= limit) if higher else (value <= limit):
            return name
    return "low"


def team_band(score: float) -> str:
    return "Elite" if score >= 88 else "High" if score >= 65 else "Medium" if score >= 40 else "Low"


def assess(t: dict[str, Any], i: int) -> dict[str, Any]:
    where = f"teams[{i}]."
    name = t.get("name") or t.get("id") or f"team {i + 1}"
    vals: dict[str, float | None] = {}
    for key in [d[0] for d in DORA] + [h[0] for h in HEURISTICS] + ["engineers"]:
        vals[key] = number(t, key, where, lo=0, hi=100 if key in PCT_KEYS else None)
    bands, points, missing = {}, [], []
    findings: list[dict[str, str]] = []
    for key, label, unit, cuts, higher, fix in DORA:
        v = vals[key]
        if v is None:
            missing.append(key)
            continue
        b = band_of(v, cuts, higher)
        bands[key] = b
        points.append(POINTS[b])
        if b in ("medium", "low"):
            findings.append({"area": "delivery", "severity": b,
                             "evidence": f"{name}: {label} {fmt(v)}{unit} is {b}",
                             "rule": f"{b} band ({SOURCE})", "fix": fix})
    for key, label, unit, flag, rule, fix in HEURISTICS:
        v = vals[key]
        if v is not None and flag(v):
            findings.append({"area": key, "severity": "heuristic",
                             "evidence": f"{name}: {label} {fmt(v)}{unit}",
                             "rule": f"{rule} (internal heuristic)", "fix": fix})
    rated = len(points) >= 3
    score = round(sum(points) / len(points) * 4, 1) if rated else None
    return {"id": t.get("id", ""), "name": name, "engineers": vals["engineers"],
            "rated": rated, "dora_score": score, "band": team_band(score) if rated else "UNRATED",
            "dora_bands": bands, "missing_metrics": missing, "findings": findings}


def build(raw: dict[str, Any]) -> dict[str, Any]:
    teams = raw.get("teams")
    if not isinstance(teams, list) or not teams or any(not isinstance(t, dict) for t in teams):
        raise InputError("teams must be a non-empty list of objects (see assets/sample_team_metrics.json)")
    reports = [assess(t, i) for i, t in enumerate(teams)]
    if not any(any(k in t for k in [d[0] for d in DORA] + [h[0] for h in HEURISTICS]) for t in teams):
        raise InputError("no team has any recognised metric (deploys_per_week, lead_time_hours_median, ...)")
    reports.sort(key=lambda r: (r["dora_score"] is not None, r["dora_score"] or 0))
    rated = [r for r in reports if r["rated"]]
    unrated = [r["name"] for r in reports if not r["rated"]]
    findings = []
    for r in reports:
        if not r["rated"]:
            findings.append({"team": r["name"], "area": "data", "severity": "unrated",
                             "evidence": f"{r['name']}: only {4 - len(r['missing_metrics'])} of 4 DORA metrics given "
                                         f"(missing {', '.join(r['missing_metrics'])})",
                             "rule": "at least 3 of 4 DORA metrics are needed to rate a team",
                             "fix": f"instrument {', '.join(r['missing_metrics'])} for {r['name']} and re-run"})
        findings += [dict(f, team=r["name"]) for f in r["findings"]]
    rank = {"unrated": 0, "low": 1, "medium": 2, "heuristic": 3}
    findings.sort(key=lambda f: rank[f["severity"]])
    return {
        "org_name": raw.get("org_name", ""), "as_of": raw.get("as_of", ""),
        "read": {"teams": len(reports), "rated": len(rated), "unrated": unrated},
        "rollup": {"avg_dora_score": round(sum(r["dora_score"] for r in rated) / len(rated), 1) if rated else None,
                   "band_counts": {b: sum(1 for r in rated if r["band"] == b) for b in
                                   ("Elite", "High", "Medium", "Low") if any(r["band"] == b for r in rated)}},
        "teams": reports, "findings": findings,
        "next_actions": [f"{f['team']}: {f['fix']}" for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
    }


def render(res: dict[str, Any]) -> str:
    r, ro = res["read"], res["rollup"]
    L = [res["verdict"], "",
         f"Read {r['teams']} team(s); {r['rated']} rated" + (f", UNRATED: {', '.join(r['unrated'])}" if r["unrated"] else "") + ".",
         f"Average DORA score: {ro['avg_dora_score']}" if ro["avg_dora_score"] is not None else "No team could be rated.",
         "", "| Team | Eng | Deploy | Lead | MTTR | CFR | DORA score | Band |", "|---|---|---|---|---|---|---|---|"]
    for t in res["teams"]:
        b = t["dora_bands"]
        L.append(f"| {t['name']} | {fmt(t['engineers']) if t['engineers'] is not None else '-'} | "
                 f"{b.get('deploys_per_week', '-')} | {b.get('lead_time_hours_median', '-')} | "
                 f"{b.get('mttr_hours_median', '-')} | {b.get('change_fail_rate_pct', '-')} | "
                 f"{t['dora_score'] if t['rated'] else '-'} | {t['band']} |")
    gaps = [f"{t['name']}: {', '.join(t['missing_metrics'])}" for t in res["teams"]
            if t["missing_metrics"] and t["rated"]]
    if gaps:
        L += ["", "Rated on 3 of 4 DORA metrics (missing): " + "; ".join(gaps)]
    if res["findings"]:
        L += ["", "## Findings"]
        for f in res["findings"]:
            L += [f"- {f['evidence']}", f"  Rule: {f['rule']}", f"  Fix: {f['fix']}"]
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", "DORA scores describe teams and systems, not individuals."]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Classify teams by DORA band and flag friction",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(p, "per-team metrics")
    args = p.parse_args(argv)
    try:
        res = build(load_object(input_path(args)))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    emit(args, render(res), res)
    return 0 if not res["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
