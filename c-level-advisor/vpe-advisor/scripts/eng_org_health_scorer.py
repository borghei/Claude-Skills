#!/usr/bin/env python3
"""
eng_org_health_scorer.py - score engineering org health (0-100) across up to six
dimensions: structure, delivery, quality, productivity, culture, talent.

Only what you provide is scored. A missing field is listed as missing and left out of the
score (never counted as zero); a missing dimension is left out of the overall. At least three
dimensions with at least one recognised field are required, otherwise the input is unusable
(exit 2). All thresholds are internal heuristics for a team of roughly 30-300 engineers, not
published benchmarks, except where a finding names a source.

Usage:
    python3 scripts/eng_org_health_scorer.py assets/sample_eng_state.json
    python3 scripts/eng_org_health_scorer.py --input eng_state.json --format json

Input: one object per dimension (keys below); every key is optional.
  structure:    avg_squad_size, platform_team_size_pct, em_ic_ratio (ICs per EM),
                missions_published (bool), cross_team_dependency_friction (1-5, 5 = high)
  delivery:     deploy_frequency_band, lead_time_band, mttr_band (elite|high|medium|low),
                change_fail_rate_pct, release_safety_practices (list of feature-flags,
                canaries, auto-rollback)
  quality:      slo_coverage_pct, uptime_pct, sev1_incidents_quarter,
                blameless_postmortems_pct, test_flake_rate_pct
  productivity: ci_pipeline_median_minutes, pr_review_median_hours, devex_survey_score (0-100),
                platform_adoption_pct, meetings_per_week_per_engineer
  culture:      blameless_culture, code_review_norms_published, career_ladder_published,
                ic_track_real, ladders_calibrated (bool), psych_safety_score (0-100)
  talent:       headcount, open_reqs, time_to_hire_days, regrettable_attrition_pct_annual,
                diverse_panel_pct, promotion_cycle_run (bool)

Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

from vpe_common import InputError, add_common_args, boolean, emit, fmt, input_path, load_object, number

DIMENSIONS = ["structure", "delivery", "quality", "productivity", "culture", "talent"]
BAND_FRAC = {"elite": 1.0, "high": 0.75, "medium": 0.4, "low": 0.1}
OK_FRACTION = 0.75  # a check at or above this is not reported as a gap
PRACTICES = ["feature-flags", "canaries", "auto-rollback"]


class Check:
    """One scored field: weight, how to read it, how to grade it, what to do about it."""

    def __init__(self, key: str, label: str, weight: int, kind: str, fix: str, rule: str = "",
                 tiers: list[tuple[float, float]] | None = None, higher: bool = True,
                 rng: tuple[float, float] | None = None, unit: str = "", hi: float | None = None,
                 lo: float = 0, item: str = ""):
        self.__dict__.update(locals())


def C(*a: Any, **k: Any) -> Check:
    return Check(*a, **k)


CHECKS: dict[str, list[Check]] = {
    "structure": [
        C("avg_squad_size", "average squad size", 20, "range", "split squads above 8 engineers; merge or add people to squads below 4",
          rule="4-8 engineers per squad", rng=(4, 8)),
        C("platform_team_size_pct", "platform team share of engineering", 20, "range",
          "grow or shrink the platform team toward 10-15% of engineering", rule="8-20% of engineering", rng=(8, 20), unit="%", hi=100),
        C("em_ic_ratio", "ICs per engineering manager", 20, "range", "rebalance spans: add managers above 8 ICs each, merge teams below 5",
          rule="5-8 ICs per EM", rng=(5, 8)),
        C("missions_published", "squad missions published", 20, "bool", "write a one-page mission per squad and publish it"),
        C("cross_team_dependency_friction", "cross-team dependency friction (1-5)", 20, "num",
          "map the three most blocked handoffs and move the boundary or ownership", rule="2 or lower",
          tiers=[(2, 1.0), (3, 0.5)], higher=False, hi=5),
    ],
    "delivery": [
        C("deploy_frequency_band", "deploy frequency band", 20, "band", "ship smaller changes more often behind feature flags"),
        C("lead_time_band", "lead time band", 20, "band", "cut the longest wait between commit and production"),
        C("mttr_band", "time-to-restore band", 20, "band", "add rollback-first runbooks and practise restores"),
        C("change_fail_rate_pct", "change fail rate", 15, "num", "add canaries and pre-merge checks on the failing services",
          rule="15% or lower (heuristic)", tiers=[(15, 1.0), (30, 0.75), (45, 0.4)], higher=False, unit="%", hi=100),
        C("release_safety_practices", "feature flags in use", 5, "has", "adopt feature flags for risky changes", item="feature-flags"),
        C("release_safety_practices", "canary releases in use", 5, "has", "route 5% of traffic to new builds first", item="canaries"),
        C("release_safety_practices", "auto-rollback in use", 5, "has", "wire the deploy pipeline to roll back on SLO breach", item="auto-rollback"),
    ],
    "quality": [
        C("slo_coverage_pct", "critical services with SLOs", 25, "num", "define SLOs for the uncovered critical services",
          rule="80% or higher", tiers=[(80, 1.0), (60, 0.75), (40, 0.4)], unit="%", hi=100),
        C("uptime_pct", "uptime last quarter", 25, "num", "list the top 3 incident causes and fund the largest fix",
          rule="99.9% or higher", tiers=[(99.95, 1.0), (99.9, 0.75), (99.5, 0.4)], unit="%", hi=100),
        C("sev1_incidents_quarter", "SEV1 incidents this quarter", 15, "num", "review the SEV1 postmortems for a shared cause",
          rule="2 or fewer", tiers=[(0, 1.0), (2, 0.75), (4, 0.4)], higher=False),
        C("blameless_postmortems_pct", "incidents with a blameless postmortem", 20, "num",
          "require a postmortem within 5 working days for every SEV1/SEV2", rule="90% or higher",
          tiers=[(90, 1.0), (70, 0.75), (40, 0.4)], unit="%", hi=100),
        C("test_flake_rate_pct", "test flake rate", 15, "num", "quarantine flaky tests with an owner and a deadline",
          rule="under 3%", tiers=[(1, 1.0), (3, 0.75), (6, 0.3)], higher=False, unit="%", hi=100),
    ],
    "productivity": [
        C("ci_pipeline_median_minutes", "median CI time", 20, "num", "parallelise the slowest stage and cache dependencies",
          rule="20 minutes or less", tiers=[(10, 1.0), (20, 0.75), (30, 0.3)], higher=False, unit=" min"),
        C("pr_review_median_hours", "median PR review time", 20, "num", "set a one-business-day review SLA",
          rule="24 hours or less", tiers=[(8, 1.0), (24, 0.75), (48, 0.4)], higher=False, unit=" h"),
        C("devex_survey_score", "DevEx survey score", 25, "num", "interview 5 engineers and publish three friction fixes",
          rule="70 or higher", tiers=[(70, 1.0), (50, 0.5), (1, 0.2)], hi=100),
        C("platform_adoption_pct", "platform adoption", 20, "num", "ask non-adopters what blocks them and fix the top blocker",
          rule="60% or higher", tiers=[(80, 1.0), (60, 0.75), (30, 0.4)], unit="%", hi=100),
        C("meetings_per_week_per_engineer", "meetings per week per engineer", 15, "num",
          "cancel recurring meetings without a decision owner", rule="12 or fewer",
          tiers=[(8, 1.0), (12, 0.75)], higher=False),
    ],
    "culture": [
        C("blameless_culture", "blameless culture practised", 15, "bool", "publish the blameless postmortem protocol and follow it"),
        C("psych_safety_score", "psychological safety score", 25, "num", "run manager training on leader behaviour and re-survey",
          rule="70 or higher", tiers=[(70, 1.0), (50, 0.6), (25, 0.3)], hi=100),
        C("code_review_norms_published", "code review norms published", 15, "bool", "write down review norms (response time, tone, size)"),
        C("career_ladder_published", "career ladder published", 15, "bool", "publish IC and EM ladders"),
        C("ic_track_real", "IC track real (paid and promoted)", 15, "bool", "promote one IC to staff level this cycle with pay parity"),
        C("ladders_calibrated", "calibration sessions run", 15, "bool", "run a cross-manager calibration every promotion cycle"),
    ],
    "talent": [
        C("open_reqs", "open reqs relative to headcount", 15, "reqs", "close or freeze reqs until recruiting capacity matches",
          rule="open reqs at most 25% of headcount"),
        C("time_to_hire_days", "time to hire", 20, "num", "find the slowest funnel stage and add an SLA",
          rule="75 days or less", tiers=[(45, 1.0), (75, 0.75), (120, 0.3)], higher=False, unit=" days"),
        C("regrettable_attrition_pct_annual", "regrettable attrition (annual)", 25, "num",
          "tag the last 6 months of exits by cause and fix the top two", rule="10% or lower",
          tiers=[(5, 1.0), (10, 0.75), (15, 0.4)], higher=False, unit="%", hi=100),
        C("diverse_panel_pct", "interview panels with diverse membership", 20, "num",
          "require a diverse panel before scheduling the onsite", rule="80% or higher",
          tiers=[(80, 1.0), (50, 0.6), (20, 0.3)], unit="%", hi=100),
        C("promotion_cycle_run", "promotion cycle on a schedule", 20, "bool", "set two fixed promotion windows per year"),
    ],
}
KNOWN_KEYS = {dim: {c.key for c in cs} | ({"headcount", "squad_count"} if dim in ("talent", "structure") else set())
              for dim, cs in CHECKS.items()}


def grade(c: Check, d: dict[str, Any], dim: str, raw: dict[str, Any]) -> tuple[str, float | None, str | None]:
    """Return (status, fraction, shown_value). status: scored | missing | skipped."""
    where = f"{dim}."
    if c.kind == "bool":
        v = boolean(d, c.key, where)
        return ("missing", None, None) if v is None else ("scored", 1.0 if v else 0.0, "no" if not v else "yes")
    if c.kind == "band":
        v = d.get(c.key)
        if v is None:
            return "missing", None, None
        if not isinstance(v, str) or v.lower() not in BAND_FRAC:
            raise InputError(f"{where}{c.key}: expected elite, high, medium or low, got {v!r}")
        return "scored", BAND_FRAC[v.lower()], v.lower()
    if c.kind == "has":
        v = d.get(c.key)
        if v is None:
            return "missing", None, None
        if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
            raise InputError(f"{where}{c.key}: expected a list of strings (from {', '.join(PRACTICES)}), got {v!r}")
        return "scored", 1.0 if c.item in v else 0.0, "in use" if c.item in v else "not in use"
    if c.kind == "reqs":
        reqs = number(d, "open_reqs", where, lo=0)
        hc = number(d, "headcount", where, lo=0)
        if reqs is None or hc is None or hc == 0:
            return "missing", None, None
        return "scored", 1.0 if reqs / hc <= 0.25 else 0.4, f"{fmt(reqs)} open on {fmt(hc)} engineers"
    v = number(d, c.key, where, lo=c.lo, hi=c.hi)
    if v is None:
        return "missing", None, None
    if c.kind == "range":
        if c.key == "platform_team_size_pct" and v == 0:
            hc = (raw.get("talent") or {}).get("headcount") if isinstance(raw.get("talent"), dict) else None
            if isinstance(hc, (int, float)) and not isinstance(hc, bool) and hc < 30:
                return "skipped", None, None  # heuristic: a platform team only pays off from ~30 engineers
        return "scored", 1.0 if c.rng[0] <= v <= c.rng[1] else 0.4, f"{fmt(v)}{c.unit}"
    for limit, frac in c.tiers:
        if (v >= limit) if c.higher else (v <= limit):
            return "scored", frac, f"{fmt(v)}{c.unit}"
    return "scored", 0.0, f"{fmt(v)}{c.unit}"


def score_dimension(dim: str, d: Any, raw: dict[str, Any]) -> dict[str, Any] | None:
    if d is None:
        return None
    if not isinstance(d, dict):
        raise InputError(f"{dim}: expected an object, got {type(d).__name__}")
    earned = avail = 0.0
    gaps, strengths, missing = [], [], []
    for c in CHECKS[dim]:
        status, frac, shown = grade(c, d, dim, raw)
        if status == "missing":
            missing.append(c.item or c.key)
            continue
        if status == "skipped":
            continue
        earned += c.weight * frac
        avail += c.weight
        if frac < OK_FRACTION:
            rule = c.rule or ("must be yes" if c.kind == "bool" else "elite or high band" if c.kind == "band" else "")
            gaps.append({"dimension": dim, "field": c.item or c.key, "evidence": f"{c.label}: {shown}",
                         "rule": f"{rule} (internal heuristic)", "fix": c.fix,
                         "_lost": c.weight * (1 - frac)})
        else:
            strengths.append(f"{c.label}: {shown}")
    if avail == 0:
        return None
    return {"name": dim, "score": round(100 * earned / avail), "checks_scored": len(gaps) + len(strengths),
            "missing": missing, "strengths": strengths, "gaps": gaps,
            "_avail": avail, "ignored_fields": sorted(set(d) - KNOWN_KEYS[dim])}


def build(raw: dict[str, Any]) -> dict[str, Any]:
    dims, absent = [], []
    for name in DIMENSIONS:
        r = score_dimension(name, raw.get(name), raw)
        (dims.append(r) if r else absent.append(name))
    if len(dims) < 3:
        raise InputError(f"need at least 3 of the 6 dimensions with recognised fields, found {len(dims)}; "
                         f"expected keys: {', '.join(DIMENSIONS)} (see assets/sample_eng_state.json)")
    overall = round(sum(d["score"] for d in dims) / len(dims))
    gaps = []
    for d in dims:
        for g in d["gaps"]:
            g["impact"] = round(g.pop("_lost") / d["_avail"] * 100 / len(dims), 1)
            gaps.append(g)
    gaps.sort(key=lambda g: -g["impact"])
    for d in dims:
        d.pop("_avail")
    return {
        "org_name": raw.get("org_name", ""), "as_of": raw.get("as_of", ""),
        "read": {"dimensions_scored": [d["name"] for d in dims], "dimensions_not_provided": absent,
                 "checks_scored": sum(d["checks_scored"] for d in dims),
                 "fields_missing": sum(len(d["missing"]) for d in dims)},
        "overall_score": overall, "dimensions": dims, "gaps": gaps,
        "next_actions": [f"{g['dimension']}: {g['fix']} ({g['evidence']})" for g in gaps[:3]],
        "verdict": "PASS" if not gaps else f"FIX {len(gaps)} gap(s)",
    }


def render(res: dict[str, Any], top: int = 15) -> str:
    r = res["read"]
    L = [res["verdict"], "",
         f"Overall {res['overall_score']}/100 over {len(r['dimensions_scored'])} dimension(s); "
         f"{r['checks_scored']} checks scored, {r['fields_missing']} fields missing (left out, not scored as zero).",
         ("Not provided: " + ", ".join(r["dimensions_not_provided"])) if r["dimensions_not_provided"] else "",
         "", "| Dimension | Score | Missing fields |", "|---|---|---|"]
    for d in res["dimensions"]:
        L.append(f"| {d['name']} | {d['score']}/100 | {', '.join(d['missing']) or '-'} |")
    for d in res["dimensions"]:
        if d["ignored_fields"]:
            L.append(f"Ignored unknown field(s) in {d['name']}: {', '.join(d['ignored_fields'])}")
    if res["gaps"]:
        L += ["", "## Gaps (largest impact on the overall score first)"]
        for g in res["gaps"][:top]:
            L += [f"- [{g['dimension']}] {g['evidence']}", f"  Rule: {g['rule']}", f"  Fix: {g['fix']}"]
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(L).replace("\n\n\n", "\n\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Score engineering org health across six dimensions",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(p, "engineering state")
    p.add_argument("--top-gaps", type=int, default=15, help="gaps to list in text output (default 15)")
    args = p.parse_args(argv)
    try:
        res = build(load_object(input_path(args)))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    emit(args, render(res, args.top_gaps), res)
    return 0 if not res["gaps"] else 1


if __name__ == "__main__":
    sys.exit(main())
