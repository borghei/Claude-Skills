#!/usr/bin/env python3
"""
Engineering Team Scaling Calculator - check a hiring plan against onboarding capacity,
manager span, senior mix, attrition and budget, quarter by quarter.

Reads a JSON file (schema in --help and SKILL.md) with today's roles and the target
headcount and timeline. Produces a quarterly hiring timeline (gross hires including
backfills), the target role mix, the plan's cost when salary bands are given, and
findings with corrected numbers.

Usage:
    python3 team_scaling_calculator.py team.json
    python3 team_scaling_calculator.py team.json --format json
    python3 team_scaling_calculator.py --demo

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

MANAGER_ROLES = {"engineering_manager"}
SENIOR_ROLES = {"tech_lead", "senior_engineer", "staff_engineer", "principal_engineer"}

# Internal heuristics, not external benchmarks. Each can be overridden under "policy".
POLICY = {
    "max_quarterly_growth_pct": 25,   # gross hires per quarter as a share of current headcount
    "max_span": 8,                    # engineers per engineering manager
    "min_span": 4,
    "min_senior_share_pct": 25,       # senior ICs as a share of all ICs
    "max_attrition_pct": 15,          # yearly
}
HIRES_PER_RECRUITER_YEAR = 50         # heuristic, informational only

EPILOG = """\
input schema (JSON object):
  team                       text, optional
  currency                   text, optional (label only)
  current (required):
    roles                    {role: count}, required, at least one person. Role keys are free text;
                             "engineering_manager" counts as a manager, "tech_lead",
                             "senior_engineer", "staff_engineer", "principal_engineer" as senior.
    headcount                optional; checked against the sum of roles
    annual_attrition_pct     optional; absent = no backfill hires planned (reported as missing)
  target (required):
    headcount                required unless roles is given
    timeline_quarters        required, 1-20
    roles                    optional planned mix; absent = today's mix scaled to the target
  policy                     optional overrides: max_quarterly_growth_pct, max_span, min_span,
                             min_senior_share_pct, max_attrition_pct
  budget                     optional:
    salary_bands             {role: annual salary}; roles without a band are left out of the cost
    loaded_cost_multiplier   optional, e.g. 1.3 for benefits and taxes; absent = salary only
    recruiting_fee_pct       optional, % of salary per gross hire; absent = excluded
    annual_limit             optional; the plan's yearly cost is checked against it

thresholds (internal heuristics, not external benchmarks; override under policy):
  gross hires above 25% of headcount per quarter -> target unreachable in the timeline
  engineers per manager above 8 or below 4       -> span finding (today and in the plan)
  senior ICs below 25% of ICs in the plan        -> finding
  yearly attrition above 15%                     -> finding
  plan cost above budget.annual_limit            -> finding
  roles not summing to the stated headcount      -> finding

exit codes: 0 no findings, 1 findings to act on, 2 unusable input
"""

DEMO = {
    "team": "DEMO DATA - Example engineering org",
    "currency": "USD",
    "current": {"roles": {"engineering_manager": 2, "tech_lead": 3, "senior_engineer": 8, "mid_engineer": 10,
                          "junior_engineer": 2}, "annual_attrition_pct": 12},
    "target": {"headcount": 45, "timeline_quarters": 4},
}


class InputError(Exception):
    """The input cannot be analysed; message is one line for the user."""


def load_input(path: str) -> dict:
    if path == "-":
        label, text = "stdin", sys.stdin.read()
    else:
        p, label = Path(path), path
        if not p.is_file():
            raise InputError(f"{path}: file not found")
        try:
            text = p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"{path}: cannot read ({exc.__class__.__name__})")
    if not text.strip():
        raise InputError(f"{label}: input is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{label}: not valid JSON (line {exc.lineno}: {exc.msg})")
    if not isinstance(data, dict):
        raise InputError(f"{label}: top level must be a JSON object")
    return data


def number(obj: dict, key: str, where: str, *, required: bool, lo: float = 0, hi: float | None = None,
           integer: bool = False) -> float | None:
    if obj.get(key) is None:
        if required:
            raise InputError(f"{where}.{key} is required")
        return None
    v = obj[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{where}.{key} must be a number, got {json.dumps(v)}")
    if integer and v != int(v):
        raise InputError(f"{where}.{key} must be a whole number, got {v}")
    if v < lo or (hi is not None and v > hi):
        raise InputError(f"{where}.{key} must be between {lo} and {hi}, got {v}" if hi is not None
                         else f"{where}.{key} must be >= {lo}, got {v}")
    return float(v)


def roles_of(obj, where: str) -> dict:
    if not isinstance(obj, dict) or not obj:
        raise InputError(f"{where} must be a non-empty object of role counts")
    return {str(k): int(number(obj, k, where, required=True, integer=True)) for k in obj}


def parse(data: dict) -> tuple[dict, list[str], list[str]]:
    read, missing = [], []
    cur, tgt = data.get("current"), data.get("target")
    if not isinstance(cur, dict):
        raise InputError("current must be an object with roles")
    if not isinstance(tgt, dict):
        raise InputError("target must be an object with headcount and timeline_quarters")
    roles = roles_of(cur.get("roles"), "current.roles")
    total = sum(roles.values())
    if total < 1:
        raise InputError("current.roles must count at least one person")
    stated = number(cur, "headcount", "current", required=False, integer=True)
    attrition = number(cur, "annual_attrition_pct", "current", required=False, hi=100)
    if attrition is None:
        missing.append("current.annual_attrition_pct: no backfill hires planned")
    read.append(f"current: {total} people in {len(roles)} roles")

    target_roles = roles_of(tgt["roles"], "target.roles") if tgt.get("roles") is not None else None
    target_hc = number(tgt, "headcount", "target", required=target_roles is None, lo=1, integer=True)
    quarters = int(number(tgt, "timeline_quarters", "target", required=True, lo=1, hi=20, integer=True))
    if target_roles is None:
        missing.append("target.roles: today's mix scaled to the target")
    read.append(f"target: {int(target_hc) if target_hc else sum(target_roles.values())} people in {quarters} quarters")

    policy = dict(POLICY)
    raw = data.get("policy")
    if isinstance(raw, dict):
        for k in POLICY:
            v = number(raw, k, "policy", required=False, lo=0)
            if v is not None and v <= 0:
                raise InputError(f"policy.{k} must be greater than 0, got {v:g}")
            if v is not None:
                policy[k] = v
        read.append("policy overrides: " + ", ".join(k for k in POLICY if raw.get(k) is not None))

    budget = None
    raw = data.get("budget")
    if raw is None:
        missing.append("budget: plan cost not computed")
    elif not isinstance(raw, dict):
        raise InputError("budget must be an object")
    else:
        bands = raw.get("salary_bands")
        if not isinstance(bands, dict) or not bands:
            raise InputError("budget.salary_bands must be a non-empty object of role: annual salary")
        budget = {"bands": {k: number(bands, k, "budget.salary_bands", required=True) for k in bands},
                  "loaded": number(raw, "loaded_cost_multiplier", "budget", required=False, lo=1),
                  "fee_pct": number(raw, "recruiting_fee_pct", "budget", required=False, hi=100),
                  "limit": number(raw, "annual_limit", "budget", required=False)}
        if budget["loaded"] is None:
            missing.append("budget.loaded_cost_multiplier: cost is salary only")
        if budget["fee_pct"] is None:
            missing.append("budget.recruiting_fee_pct: recruiting fees excluded")
        if budget["limit"] is None:
            missing.append("budget.annual_limit: cost not checked against a limit")
        read.append(f"salary bands for {len(budget['bands'])} roles")
    return ({"team": str(data.get("team") or "Engineering"), "currency": str(data.get("currency") or ""),
             "roles": roles, "stated": int(stated) if stated is not None else None, "attrition": attrition,
             "target_roles": target_roles, "target_hc": int(target_hc) if target_hc is not None else None,
             "quarters": quarters, "policy": policy, "budget": budget}, read, missing)


def scale_mix(roles: dict, target: int) -> dict:
    """Today's mix scaled to the target, largest-remainder rounding so it sums exactly."""
    total = sum(roles.values())
    raw = {r: c / total * target for r, c in roles.items()}
    out = {r: math.floor(v) for r, v in raw.items()}
    for r in sorted(raw, key=lambda r: -(raw[r] - out[r]))[: target - sum(out.values())]:
        out[r] += 1
    return out


def simulate(start: int, target: int, quarters: int, attrition_pct: float, cap_pct: float) -> list[dict]:
    hc, rows, carry = start, [], 0.0
    for q in range(1, quarters + 1):
        carry += hc * attrition_pct / 100 / 4   # fractional leavers carry over so small teams still lose people
        losses = math.floor(carry)
        carry -= losses
        need = max(0, math.ceil((target - hc) / (quarters - q + 1))) + losses
        cap = max(1, math.floor(hc * cap_pct / 100))
        hires = min(need, cap)
        hc = hc + hires - losses
        rows.append({"quarter": f"Q{q}", "gross_hires": hires, "backfills": min(losses, hires), "leavers": losses,
                     "onboarding_cap": cap, "headcount": hc})
    return rows


def quarters_needed(start: int, target: int, attrition_pct: float, cap_pct: float) -> int | None:
    hc, carry = start, 0.0
    for q in range(1, 41):
        carry += hc * attrition_pct / 100 / 4
        losses = math.floor(carry)
        carry -= losses
        hc += min(max(1, math.floor(hc * cap_pct / 100)), max(0, target - hc) + losses) - losses
        if hc >= target:
            return q
    return None


def spans(roles: dict) -> tuple[int, int, int]:
    managers = sum(c for r, c in roles.items() if r in MANAGER_ROLES)
    ics = sum(c for r, c in roles.items() if r not in MANAGER_ROLES)
    seniors = sum(c for r, c in roles.items() if r in SENIOR_ROLES)
    return managers, ics, seniors


def money(v: float, cur: str) -> str:
    return f"{v:,.0f}{(' ' + cur) if cur else ''}"


def analyse(m: dict) -> dict:
    pol, cur = m["policy"], m["currency"]
    total = sum(m["roles"].values())
    target_roles = m["target_roles"] or scale_mix(m["roles"], m["target_hc"])
    target_total = sum(target_roles.values())
    target_hc = m["target_hc"] if m["target_hc"] is not None else target_total
    attr = m["attrition"] or 0.0
    timeline = simulate(total, target_hc, m["quarters"], attr, pol["max_quarterly_growth_pct"])
    findings = []

    if m["stated"] is not None and m["stated"] != total:
        findings.append({"rule": "headcount-mismatch", "severity": 1,
                         "value": f"current.headcount = {m['stated']}, but roles sum to {total}",
                         "threshold": "roles must sum to the stated headcount",
                         "fix": f"Set current.headcount to {total} or add the {abs(m['stated'] - total)} missing people to roles."})
    if m["target_roles"] is not None and m["target_hc"] is not None and target_total != m["target_hc"]:
        findings.append({"rule": "headcount-mismatch", "severity": 1,
                         "value": f"target.headcount = {m['target_hc']}, but target.roles sum to {target_total}",
                         "threshold": "planned roles must sum to the target headcount",
                         "fix": f"Set target.headcount to {target_total} or adjust target.roles by {m['target_hc'] - target_total:+d}."})

    reached = timeline[-1]["headcount"]
    if reached < target_hc:
        need = quarters_needed(total, target_hc, attr, pol["max_quarterly_growth_pct"])
        longer = f"Extend the timeline to {need} quarters" if need else "No timeline under 10 years reaches it"
        findings.append({"rule": "onboarding-capacity", "severity": 3,
                         "value": f"{total} -> {target_hc} in {m['quarters']} quarters; capped at "
                                  f"{pol['max_quarterly_growth_pct']:g}% gross hires per quarter you reach {reached}",
                         "threshold": f"gross hires above {pol['max_quarterly_growth_pct']:g}% of headcount per quarter (heuristic)",
                         "fix": f"{longer}, or set target.headcount to {reached} for Q{m['quarters']}."})

    for label, mix, source in (("today", m["roles"], "current.roles"),
                               ("plan", target_roles, "target.roles" if m["target_roles"] else "scaled plan")):
        managers, ics, seniors = spans(mix)
        span = ics / managers if managers else None
        if (span is None and ics > pol["max_span"]) or (span is not None and span > pol["max_span"]):
            add = math.ceil(ics / pol["max_span"]) - managers
            findings.append({"rule": f"span-{label}", "severity": 2,
                             "value": f"{source}: {ics} engineers, {managers} engineering_manager"
                                      + (f" (span {span:.1f})" if span else ""),
                             "threshold": f"more than {pol['max_span']:g} engineers per manager (heuristic)",
                             "fix": f"Hire or promote {add} engineering manager(s) {'now' if label == 'today' else 'in the plan'} "
                                    f"to reach {managers + add} for {ics} engineers."})
        elif span is not None and span < pol["min_span"]:
            keep = max(1, math.ceil(ics / pol["max_span"]))
            findings.append({"rule": f"span-{label}", "severity": 1,
                             "value": f"{source}: {ics} engineers, {managers} engineering_manager (span {span:.1f})",
                             "threshold": f"fewer than {pol['min_span']:g} engineers per manager (heuristic)",
                             "fix": f"Merge teams to {keep} manager(s); move {managers - keep} manager(s) to IC or tech-lead roles."})
    managers, ics, seniors = spans(target_roles)
    if ics and seniors / ics * 100 < pol["min_senior_share_pct"]:
        need = math.ceil(ics * pol["min_senior_share_pct"] / 100) - seniors
        findings.append({"rule": "senior-share", "severity": 2,
                         "value": f"plan: {seniors} senior of {ics} engineers ({seniors / ics:.0%})",
                         "threshold": f"senior ICs below {pol['min_senior_share_pct']:g}% (heuristic)",
                         "fix": f"Make {need} of the planned hires senior_engineer or tech_lead instead of mid or junior, "
                                f"front-loaded in Q1 so they can mentor later cohorts."})
    leavers = sum(r["leavers"] for r in timeline)
    gross = sum(r["gross_hires"] for r in timeline)
    if m["attrition"] is not None and m["attrition"] > pol["max_attrition_pct"]:
        findings.append({"rule": "attrition", "severity": 2,
                         "value": f"current.annual_attrition_pct = {m['attrition']:g}: about {leavers} leavers over "
                                  f"{m['quarters']} quarters, so {gross} gross hires for {reached - total:+d} net",
                         "threshold": f"yearly attrition above {pol['max_attrition_pct']:g}% (heuristic)",
                         "fix": f"Budget {gross} gross hires, not {max(0, reached - total)}, and hold stay interviews with the "
                                f"{min(total, 10)} people the plan depends on most before the Q2 cohort starts."})

    budget = None
    b = m["budget"]
    if b:
        adds = {r: max(0, target_roles.get(r, 0) - m["roles"].get(r, 0)) for r in target_roles}
        priced = {r: n for r, n in adds.items() if n and r in b["bands"]}
        unpriced = {r: n for r, n in adds.items() if n and r not in b["bands"]}
        loaded = b["loaded"] or 1.0
        run_rate = sum(n * b["bands"][r] * loaded for r, n in priced.items())
        avg_band = sum(b["bands"][r] * n for r, n in priced.items()) / max(1, sum(priced.values()))
        fees = (sum(priced.values()) + leavers) * avg_band * (b["fee_pct"] or 0) / 100 if priced else 0.0
        budget = {"net_new_by_role": adds, "unpriced_roles": unpriced, "added_annual_run_rate": round(run_rate),
                  "recruiting_fees": round(fees), "first_year_total": round(run_rate + fees), "annual_limit": b["limit"]}
        if b["limit"] is not None and run_rate + fees > b["limit"]:
            over = run_rate + fees - b["limit"]
            n_priced = sum(priced.values())
            per_hire = (run_rate + fees) / n_priced
            affordable = max(0, math.floor(b["limit"] / per_hire))
            findings.append({"rule": "budget", "severity": 2,
                             "value": f"{n_priced} priced net-new hires cost {money(run_rate + fees, cur)} (yearly run-rate at "
                                      f"target plus recruiting) against budget.annual_limit {money(b['limit'], cur)}",
                             "threshold": "plan cost above the annual limit",
                             "fix": f"The limit funds about {affordable} of the {n_priced} hires at {money(per_hire, cur)} each: "
                                    f"set target.headcount to {total + affordable}, or raise the limit by {money(over, cur)}."})
    findings.sort(key=lambda f: -f["severity"])
    target_ics = spans(target_roles)[1]
    return {
        "current_headcount": total, "target_headcount": target_hc, "reached_headcount": reached,
        "target_mix": target_roles, "target_mix_source": "input" if m["target_roles"] else "today's mix scaled",
        "timeline": timeline, "gross_hires": gross, "leavers": leavers,
        "structure": {"teams_at_max_span": math.ceil(target_ics / pol["max_span"]) if target_ics else 0,
                      "management_layers": max(1, math.ceil(math.log(max(target_hc, 2), pol["max_span"]))),
                      "communication_paths": target_hc * (target_hc - 1) // 2,
                      "recruiters_needed": math.ceil(gross * 4 / m["quarters"] / HIRES_PER_RECRUITER_YEAR)},
        "budget": budget, "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
    }


def verdict(findings: list) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_text(m: dict, res: dict, read: list, missing: list, demo: bool) -> str:
    cur = m["currency"]
    out = [f"{verdict(res['findings'])}: {m['team']} scaling plan"]
    if demo:
        out.append("DEMO DATA - built-in example, not your team")
    out.append("Read: " + "; ".join(read))
    if missing:
        out.append("Missing:")
        out += [f"  - {x}" for x in missing]
    out += ["", f"Headcount {res['current_headcount']} -> target {res['target_headcount']}, reachable {res['reached_headcount']} "
                f"({res['gross_hires']} gross hires, {res['leavers']} expected leavers)",
            "| Quarter | Gross hires | Leavers | Onboarding cap | Headcount |", "|---|---|---|---|---|"]
    out += [f"| {r['quarter']} | {r['gross_hires']} | {r['leavers']} | {r['onboarding_cap']} | {r['headcount']} |"
            for r in res["timeline"]]
    out += ["", f"Target mix ({res['target_mix_source']}): "
            + ", ".join(f"{r} {n} ({n - m['roles'].get(r, 0):+d})" for r, n in res["target_mix"].items())]
    s = res["structure"]
    out.append(f"Structure: {s['teams_at_max_span']} teams at max span, {s['management_layers']} management layer(s), "
               f"{s['communication_paths']:,} communication paths, {s['recruiters_needed']} recruiter(s) at "
               f"{HIRES_PER_RECRUITER_YEAR} hires/year (heuristic)")
    if res["budget"]:
        b = res["budget"]
        out.append(f"Cost: {money(b['added_annual_run_rate'], cur)} added yearly run-rate + {money(b['recruiting_fees'], cur)} "
                   f"recruiting = {money(b['first_year_total'], cur)}"
                   + (f"; excludes roles with no salary band: {', '.join(f'{r} x{n}' for r, n in b['unpriced_roles'].items())}"
                      if b["unpriced_roles"] else ""))
    out += ["", "Findings" if res["findings"] else "Findings: none"]
    for i, f in enumerate(res["findings"], 1):
        out += [f"{i}. [{f['rule']}] {f['value']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if res["next_actions"]:
        out += ["", "Next actions (ranked)"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Check an engineering hiring plan against onboarding capacity, manager span, senior mix, attrition and budget.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="JSON input file ('-' for stdin)")
    ap.add_argument("--input", dest="input_flag", metavar="FILE", help="same as the positional input")
    ap.add_argument("--demo", action="store_true", help="run on built-in example data (labelled DEMO DATA)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="legacy alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    src = args.input or args.input_flag
    try:
        if args.demo and src:
            raise InputError("give an input file or --demo, not both")
        if not args.demo and not src:
            raise InputError("no input: pass a JSON file (see --help for the schema) or --demo")
        model, read, missing = parse(DEMO if args.demo else load_input(src))
        res = analyse(model)
    except InputError as exc:
        if fmt == "json":
            print(json.dumps({"verdict": "BLOCKED", "error": str(exc)}))
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    if fmt == "json":
        print(json.dumps({"verdict": verdict(res["findings"]), "exit_code": code, "demo": args.demo, "team": model["team"],
                          "read": read, "missing": missing, **res}, indent=2))
    else:
        print(render_text(model, res, read, missing, args.demo))
    return code


if __name__ == "__main__":
    sys.exit(main())
