#!/usr/bin/env python3
"""Startup Stage Assessor - map headcount, ARR and stage to the founder growth ceiling.

Input is either command-line flags or a JSON file (--input). Nothing is defaulted: a value you do
not give is reported as "not provided" and the checks that need it are skipped.

The ceilings (about 15 / 50 / 150 / 500 people) and the per-stage ARR and headcount ranges are
internal heuristics of this skill, not published benchmarks. Treat them as prompts for a
conversation, not as measurements.

Usage:
    python3 startup_stage_assessor.py --headcount 35 --arr 1200000 --stage series-a --no-exec-team
    python3 startup_stage_assessor.py --input company.json --format json

JSON keys: headcount, arr, stage, has_exec_team, has_documented_processes, founder_meeting_pct

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

CEILINGS = {
    1: {"max_headcount": 15, "name": "Ceiling 1: Direct Leadership Limit (~15 people)",
        "problem": "Can't be in every meeting and still think strategically",
        "solution": "Delegate operational decisions, hire first manager",
        "skill_to_build": "Letting go of execution details",
        "signals": ["You attend > 80% of meetings in the company",
                    "Every decision waits for your input",
                    "No written processes exist -- everything is in your head"],
        "actions": ["Hire your first manager within 60 days",
                    "Document the 5 processes you repeat most often",
                    "Delegate one customer-facing responsibility to a named team member"]},
    2: {"max_headcount": 50, "name": "Ceiling 2: Management Layer (~50 people)",
        "problem": "Your personal style creates culture problems at scale",
        "solution": "Hire executive team, evolve leadership style",
        "skill_to_build": "Leading through others, not doing yourself",
        "signals": ["New hires don't understand a culture that was never written down",
                    "You micromanage managers because you don't yet trust their judgment",
                    "Hiring is the bottleneck and you are the only interviewer"],
        "actions": ["Hire 2-3 executives who cover your archetype's blind spots",
                    "Write company values down with the leadership team",
                    "Start a weekly leadership-team meeting"]},
    3: {"max_headcount": 150, "name": "Ceiling 3: Institutional Leadership (~150 people)",
        "problem": "Without a real executive team you become the permanent blocker",
        "solution": "Build institutional leadership, not personal leadership",
        "skill_to_build": "System design, not personal contribution",
        "signals": ["The company cannot function for 2 weeks without you",
                    "The executive team defers to you on all cross-functional decisions",
                    "Culture is 'what the founder does', not 'what the company does'"],
        "actions": ["Build a leadership team that can run the company for a quarter without you",
                    "Set a planning cadence and a monthly review rhythm",
                    "Write a succession plan for your own role"]},
    4: {"max_headcount": None, "name": "Ceiling 4: Organizational Architecture (500+ people)",
        "problem": "You are a symbol, not a manager -- and must embrace that",
        "solution": "Focus on vision, board, culture, and external narrative",
        "skill_to_build": "Organizational architecture and external leadership",
        "signals": ["Multiple layers between you and execution teams",
                    "External stakeholders demand significant time",
                    "Internal communication has to be crafted, not casual"],
        "actions": ["Delegate internal operations to a COO or president",
                    "Move most of your time to board, investors, partners and vision",
                    "Plan on a 2-3 year horizon, not quarterly execution"]},
}

STAGES = {
    "pre-seed": {"arr": (0, 100000), "headcount": (1, 5)},
    "seed": {"arr": (0, 500000), "headcount": (2, 15)},
    "series-a": {"arr": (500000, 3000000), "headcount": (10, 50)},
    "series-b": {"arr": (3000000, 15000000), "headcount": (30, 150)},
    "series-c": {"arr": (15000000, 50000000), "headcount": (80, 300)},
    "growth": {"arr": (50000000, 10**10), "headcount": (200, 5000)},
}


class BadInput(Exception):
    pass


def ceiling_for(headcount):
    for num, c in CEILINGS.items():
        if c["max_headcount"] is None or headcount <= c["max_headcount"]:
            return num
    return 4


def closest_stage(headcount, arr):
    fits = [s for s, r in STAGES.items()
            if r["arr"][0] <= arr <= r["arr"][1] and r["headcount"][0] <= headcount <= r["headcount"][1]]
    if fits:
        return fits[-1]
    return None


def clean(raw):
    """Validate the raw inputs; return a dict with None for values not provided."""
    out = {}
    for key in ("headcount", "arr", "stage"):
        if raw.get(key) is None:
            raise BadInput(f"{key} is required (flag --{key} or JSON key \"{key}\")")
    try:
        out["headcount"] = int(raw["headcount"])
        out["arr"] = float(raw["arr"])
    except (TypeError, ValueError):
        raise BadInput(f"headcount and arr must be numbers, got headcount={raw['headcount']!r} arr={raw['arr']!r}")
    if out["headcount"] < 1 or out["headcount"] > 1000000:
        raise BadInput(f"headcount must be between 1 and 1,000,000, got {out['headcount']}")
    if out["arr"] < 0:
        raise BadInput(f"arr must be 0 or more (dollars), got {out['arr']:g}")
    stage = str(raw["stage"]).strip().lower()
    if stage not in STAGES:
        raise BadInput(f"stage must be one of {', '.join(STAGES)}, got {raw['stage']!r}")
    out["stage"] = stage
    for key in ("has_exec_team", "has_documented_processes"):
        v = raw.get(key)
        if v is not None and not isinstance(v, bool):
            raise BadInput(f"{key} must be true or false, got {v!r}")
        out[key] = v
    pct = raw.get("founder_meeting_pct")
    if pct is not None:
        try:
            pct = float(pct)
        except (TypeError, ValueError):
            raise BadInput(f"founder_meeting_pct must be a number 0-100, got {pct!r}")
        if not 0 <= pct <= 100:
            raise BadInput(f"founder_meeting_pct must be between 0 and 100, got {pct:g}")
    out["founder_meeting_pct"] = pct
    return out


def assess(m):
    hc, arr, stage = m["headcount"], m["arr"], m["stage"]
    num = ceiling_for(hc)
    c = CEILINGS[num]
    rng = STAGES[stage]
    findings = []

    def add(rule, quote, threshold, fix):
        findings.append({"rule": rule, "input": quote, "threshold": threshold, "fix": fix})

    pct = m["founder_meeting_pct"]
    if pct is not None and pct > 70 and hc > 15:
        add("founder-in-too-many-meetings", f"founder_meeting_pct={pct:g} at headcount {hc}",
            "> 70% with more than 15 people (internal heuristic)",
            "Pick the 3 recurring meetings where you made no decision in the last month, name one owner "
            "for each, and leave them this week.")
    if m["has_exec_team"] is False and hc > 30:
        add("no-exec-team", f"has_exec_team=false at headcount {hc}",
            "> 30 people without executives (internal heuristic)",
            "Open 2 executive searches now (start with the function you personally run worst) and "
            "name an interim lead for each function this month.")
    if m["has_documented_processes"] is False and hc > 15:
        add("no-documented-processes", f"has_documented_processes=false at headcount {hc}",
            "> 15 people with nothing written down (internal heuristic)",
            "Write down the 5 processes you repeat most (hiring, deal close, release, onboarding, "
            "expense approval) as one page each, then hand each to an owner.")
    if not rng["arr"][0] <= arr <= rng["arr"][1]:
        guess = closest_stage(hc, arr)
        hint = f"; both figures fit '{guess}'" if guess else ""
        add("arr-outside-stage", f"arr={arr:,.0f} for stage {stage}",
            f"{stage} expects ${rng['arr'][0]:,}-${rng['arr'][1]:,} (internal heuristic)",
            f"Re-check the --stage value or the ARR figure{hint}.")
    if not rng["headcount"][0] <= hc <= rng["headcount"][1]:
        guess = closest_stage(hc, arr)
        hint = f"; both figures fit '{guess}'" if guess else ""
        add("headcount-outside-stage", f"headcount={hc} for stage {stage}",
            f"{stage} expects {rng['headcount'][0]}-{rng['headcount'][1]} people (internal heuristic)",
            f"Re-check the --stage value or the headcount{hint}.")

    nearing = None
    if c["max_headcount"] and hc >= 0.8 * c["max_headcount"]:
        nearing = f"{hc} people is within 20% of the ~{c['max_headcount']} limit of Ceiling {num}; " \
                  f"Ceiling {num + 1} problems start next"

    not_provided = [k for k in ("has_exec_team", "has_documented_processes", "founder_meeting_pct")
                    if m[k] is None]
    actions = list(c["actions"])
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "read": {k: v for k, v in m.items() if v is not None},
        "not_provided": not_provided,
        "ceiling": {"number": num, "name": c["name"], "problem": c["problem"],
                    "solution": c["solution"], "skill_to_build": c["skill_to_build"],
                    "signals_to_check": c["signals"], "nearing_next": nearing},
        "findings": findings,
        "next_actions": actions[:3],
        "basis": "Ceilings and stage ranges are internal heuristics of this skill, not published benchmarks.",
    }


def render(r):
    L = [f"Verdict: {r['verdict']}", ""]
    rd = r["read"]
    L.append(f"Read: {rd['headcount']} people, ${rd['arr']:,.0f} ARR, stage {rd['stage']}")
    if r["not_provided"]:
        L.append("Not provided (those checks were skipped): " + ", ".join(r["not_provided"]))
    c = r["ceiling"]
    L += ["", f"## {c['name']}", f"Problem: {c['problem']}", f"Solution: {c['solution']}",
          f"Skill to build: {c['skill_to_build']}"]
    if c["nearing_next"]:
        L.append(f"Heads-up: {c['nearing_next']}")
    L += ["", "Signals to check against your week:"] + [f"- {s}" for s in c["signals_to_check"]]
    if r["findings"]:
        L += ["", "## Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['rule']}] {f['input']} (threshold: {f['threshold']})", f"   Fix: {f['fix']}"]
    L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", f"Basis: {r['basis']}", f"Verdict: {r['verdict']}"]
    return "\n".join(L)


class _OneLine(argparse.ArgumentParser):
    def error(self, message):
        print(f"BLOCKED: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    p = _OneLine(description="Map headcount, ARR and stage to the founder growth ceiling")
    p.add_argument("--input", help="JSON file with the company facts (flags override it)")
    p.add_argument("--headcount", type=int)
    p.add_argument("--arr", type=float, help="Annual recurring revenue in dollars")
    p.add_argument("--stage", help="One of: " + ", ".join(STAGES))
    p.add_argument("--has-exec-team", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--has-documented-processes", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--founder-meeting-pct", type=float, help="Share of company meetings you attend, 0-100")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    try:
        raw = {}
        if a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    raw = json.load(f)
            except (OSError, ValueError) as e:
                raise BadInput(f"cannot read {a.input}: {e}")
            if not isinstance(raw, dict) or not raw:
                raise BadInput(f"{a.input} must be a non-empty JSON object")
        for k, v in (("headcount", a.headcount), ("arr", a.arr), ("stage", a.stage),
                     ("has_exec_team", a.has_exec_team),
                     ("has_documented_processes", a.has_documented_processes),
                     ("founder_meeting_pct", a.founder_meeting_pct)):
            if v is not None:
                raw[k] = v
        result = assess(clean(raw))
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
