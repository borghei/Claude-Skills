#!/usr/bin/env python3
"""Convert a team roster into effective delivery hours for a quarter.

Applies booked PTO, on-call load, meeting and overhead load, and new-hire ramp
to produce effective hours per person, per discipline and per team. Every
number comes from the roster file; nothing is filled in for missing fields.

Usage:
    python3 capacity_model.py --input assets/sample_team.json
    python3 capacity_model.py assets/flawed_team.json --format json

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import sys
from typing import Any, Dict, List

from planning_io import InputError, load_json_object, need, need_list, number, run, verdict

# Planning heuristics (not published benchmarks): monthly productivity multipliers
# from the first day. Index = whole months of tenure; past the end of a curve = 1.0.
# Recalibrate against your own onboarding history.
RAMP_CURVES: Dict[str, List[float]] = {
    "junior": [0.10, 0.25, 0.40, 0.55, 0.70, 0.85, 1.00],
    "mid": [0.15, 0.35, 0.55, 0.75, 0.90, 1.00],
    "senior": [0.25, 0.50, 0.75, 0.90, 1.00],
    "staff": [0.30, 0.55, 0.80, 1.00],
    "principal": [0.30, 0.55, 0.80, 1.00],
}

# Heuristic: share of a person's week consumed while carrying the primary pager.
ONCALL_LOSS_PER_WEEK = 0.40
# Heuristic bands (references/capacity-benchmarks.md): below the floor overhead dominates,
# above the ceiling the plan almost certainly omits a deduction layer.
LOW_UTILISATION_FLOOR = 0.45
OPTIMISTIC_CEILING = 0.80
RAMPING_BELOW = 0.95


def ramp_multiplier(seniority: str, tenure_months: float) -> float:
    """Productivity multiplier for a seniority and tenure; negative tenure = not started (0)."""
    curve = RAMP_CURVES[seniority]
    if tenure_months < 0:
        return 0.0
    index = int(tenure_months)
    return 1.0 if index >= len(curve) else curve[index]


def quarter_ramp(seniority: str, tenure_months: float) -> float:
    """Average the ramp multiplier across the three months of the quarter."""
    return sum(ramp_multiplier(seniority, tenure_months + m) for m in range(3)) / 3


def read_member(raw: Dict[str, Any], i: int, working_days: float) -> Dict[str, Any]:
    """Validate one roster entry; missing or out-of-range fields raise InputError."""
    where = f"team[{i}]"
    name = need(raw, "name", where)
    if not isinstance(name, str) or not name.strip():
        raise InputError(f"{where}: 'name' must be a non-empty string")
    where = f"team[{i}] '{name}'"
    seniority = need(raw, "seniority", where)
    if not isinstance(seniority, str) or seniority.lower() not in RAMP_CURVES:
        raise InputError(f"{where}: seniority {json.dumps(seniority)} not one of {', '.join(RAMP_CURVES)}")
    discipline = need(raw, "discipline", where)
    if not isinstance(discipline, str) or not discipline.strip():
        raise InputError(f"{where}: 'discipline' must be a non-empty string")
    return {
        "name": name,
        "discipline": discipline,
        "seniority": seniority.lower(),
        "fte": number(need(raw, "fte", where), f"{where} fte", 0, 1, low_open=True),
        "tenure_months": number(need(raw, "tenure_months", where), f"{where} tenure_months", -24, 600),
        "meeting_load_pct": number(need(raw, "meeting_load_pct", where), f"{where} meeting_load_pct", 0, 100),
        "overhead_pct": number(need(raw, "overhead_pct", where), f"{where} overhead_pct", 0, 100),
        "pto_days": number(raw["pto_days"], f"{where} pto_days", 0, working_days) if "pto_days" in raw else None,
        "oncall_weeks": number(raw["oncall_weeks"], f"{where} oncall_weeks", 0, 14) if "oncall_weeks" in raw else None,
    }


def member_capacity(m: Dict[str, Any], working_days: float, hours_per_day: float) -> Dict[str, Any]:
    """Gross, available and effective hours for one validated member."""
    fte = m["fte"]
    gross = working_days * hours_per_day * fte
    pto = (m["pto_days"] or 0) * hours_per_day * fte
    oncall = (m["oncall_weeks"] or 0) * 5 * hours_per_day * ONCALL_LOSS_PER_WEEK * fte
    after_absence = max(gross - pto - oncall, 0.0)
    drag = min((m["meeting_load_pct"] + m["overhead_pct"]) / 100.0, 0.95)
    available = after_absence * (1 - drag)
    ramp = quarter_ramp(m["seniority"], m["tenure_months"])
    effective = available * ramp
    return {
        "name": m["name"], "discipline": m["discipline"], "seniority": m["seniority"],
        "fte": round(fte, 2), "tenure_months": m["tenure_months"],
        "gross_hours": round(gross, 1), "pto_hours": round(pto, 1), "oncall_hours": round(oncall, 1),
        "meeting_overhead_hours": round(after_absence * drag, 1),
        "available_hours": round(available, 1), "ramp_multiplier": round(ramp, 3),
        "effective_hours": round(effective, 1),
        "pto_given": m["pto_days"] is not None, "oncall_given": m["oncall_weeks"] is not None,
    }


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Model the team and list findings, each with the fix to apply."""
    working_days = number(need(data, "working_days_in_quarter", "input"), "working_days_in_quarter", 1, 100)
    hours_per_day = number(need(data, "hours_per_day", "input"), "hours_per_day", 0, 24, low_open=True)
    roster = need_list(data, "team")
    parsed = [read_member(r, i, working_days) for i, r in enumerate(roster)]
    members = [member_capacity(m, working_days, hours_per_day) for m in parsed]

    by_discipline: Dict[str, Dict[str, float]] = {}
    for m in members:
        b = by_discipline.setdefault(m["discipline"], {"headcount_fte": 0.0, "gross_hours": 0.0, "effective_hours": 0.0})
        b["headcount_fte"] += m["fte"]
        b["gross_hours"] += m["gross_hours"]
        b["effective_hours"] += m["effective_hours"]
    for b in by_discipline.values():
        b["utilisation_ratio"] = round(b["effective_hours"] / b["gross_hours"], 3)
        for k in ("headcount_fte", "gross_hours", "effective_hours"):
            b[k] = round(b[k], 1 if k != "headcount_fte" else 2)

    gross = sum(m["gross_hours"] for m in members)
    effective = sum(m["effective_hours"] for m in members)
    ratio = effective / gross

    findings: List[Dict[str, str]] = []
    if ratio < LOW_UTILISATION_FLOOR:
        findings.append({
            "rule": "effective-ratio-low", "quote": f"effective/gross = {ratio:.0%}",
            "threshold": f"below {LOW_UTILISATION_FLOOR:.0%} (internal heuristic)",
            "fix": "Audit meeting_load_pct and overhead_pct from calendars; shrink the on-call rotation before hiring.",
        })
    if ratio > OPTIMISTIC_CEILING:
        findings.append({
            "rule": "effective-ratio-optimistic", "quote": f"effective/gross = {ratio:.0%}",
            "threshold": f"above {OPTIMISTIC_CEILING:.0%} (internal heuristic)",
            "fix": "Add booked PTO, on-call weeks and a measured meeting load; a plan this high omits a deduction layer.",
        })
    for m in members:
        if m["ramp_multiplier"] < RAMPING_BELOW:
            findings.append({
                "rule": "still-ramping", "quote": f"{m['name']}: tenure {m['tenure_months']:g} months, "
                f"{m['seniority']}, ramp {m['ramp_multiplier']:.2f}",
                "threshold": f"ramp below {RAMPING_BELOW:.2f} (curves are internal heuristics)",
                "fix": f"Plan {m['name']} at {m['effective_hours']:.0f}h, not {m['available_hours']:.0f}h; commit the difference to nobody.",
            })
    for d, b in sorted(by_discipline.items()):
        if b["headcount_fte"] <= 1.0:
            findings.append({
                "rule": "single-point-of-failure", "quote": f"{d}: {b['headcount_fte']:g} FTE",
                "threshold": "discipline at or below 1.0 FTE",
                "fix": f"Name a backup for {d} or cap {d} commitments at {b['effective_hours'] * 0.8:.0f}h (80% of effective).",
            })
    for m in members:
        gaps = [k for k, g in (("pto_days", m["pto_given"]), ("oncall_weeks", m["oncall_given"])) if not g]
        if gaps:
            findings.append({
                "rule": "missing-data", "quote": f"{m['name']}: {', '.join(gaps)} not given (counted as 0 here)",
                "threshold": "booked absence must be stated, even when it is 0",
                "fix": f"Add \"{gaps[0]}\": <value> for {m['name']} (use 0 if none is booked).",
            })

    return {
        "quarter": data.get("quarter", "unspecified"),
        "working_days_in_quarter": working_days, "hours_per_day": hours_per_day,
        "read": {"members": len(members), "disciplines": len(by_discipline)},
        "members": members, "by_discipline": by_discipline,
        "totals": {
            "headcount_fte": round(sum(m["fte"] for m in members), 2),
            "gross_hours": round(gross, 1), "effective_hours": round(effective, 1),
            "effective_fte_equivalent": round(effective / (working_days * hours_per_day), 2),
            "utilisation_ratio": round(ratio, 3),
        },
        "committable_pools": {d: b["effective_hours"] for d, b in sorted(by_discipline.items())},
        "findings": findings,
        "next_actions": next_actions(findings),
    }


def next_actions(findings: List[Dict[str, str]]) -> List[str]:
    """At most three actions, ranked: ratio problems, then ramping, then coverage and data."""
    order = ["effective-ratio-low", "effective-ratio-optimistic", "still-ramping", "single-point-of-failure", "missing-data"]
    seen, out = set(), []
    for rule in order:
        for f in findings:
            if f["rule"] == rule and rule not in seen:
                seen.add(rule)
                out.append(f["fix"])
    return out[:3]


def render_text(r: Dict[str, Any]) -> str:
    """Human-readable report ending in the verdict line."""
    t = r["totals"]
    out = [f"CAPACITY MODEL: {r['quarter']}", "=" * 68,
           f"Read {r['read']['members']} members in {r['read']['disciplines']} disciplines | "
           f"{r['working_days_in_quarter']:g} working days x {r['hours_per_day']:g}h | {t['headcount_fte']} FTE", "",
           f"{'Name':<20}{'Sen.':<11}{'Gross':>8}{'Avail':>8}{'Ramp':>7}{'Effective':>11}", "-" * 68]
    for m in r["members"]:
        out.append(f"{m['name'][:19]:<20}{m['seniority'][:10]:<11}{m['gross_hours']:>8.0f}"
                   f"{m['available_hours']:>8.0f}{m['ramp_multiplier']:>7.2f}{m['effective_hours']:>11.0f}")
    out += ["-" * 68, "", "BY DISCIPLINE (these are the 'capacity' pools for commitment_gap.py)"]
    for d, b in sorted(r["by_discipline"].items()):
        out.append(f"  {d:<18} {b['effective_hours']:>8.0f}h effective ({b['utilisation_ratio']:.0%} of gross, {b['headcount_fte']} FTE)")
    out.append(f"\nTOTAL: {t['effective_hours']:.0f} effective hours = {t['effective_fte_equivalent']} delivery-FTE "
               f"({t['utilisation_ratio']:.0%} of {t['gross_hours']:.0f} gross)")
    if r["findings"]:
        out += ["", "FINDINGS"]
        for f in r["findings"]:
            out += [f"  [{f['rule']}] {f['quote']}", f"      rule: {f['threshold']}", f"      fix: {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", verdict(len(r["findings"]))]
    return "\n".join(out)


def main() -> int:
    """Parse arguments, run the model, print the report, return the exit code."""
    p = argparse.ArgumentParser(description="Convert a team roster into effective delivery hours for a quarter.")
    p.add_argument("path", nargs="?", help="team JSON file (positional form of --input)")
    p.add_argument("--input", help="team JSON file (see assets/sample_team.json)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.path
    if not path:
        raise InputError("no input file; pass a team JSON path or --input")
    result = analyse(load_json_object(path))
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    run(main)
