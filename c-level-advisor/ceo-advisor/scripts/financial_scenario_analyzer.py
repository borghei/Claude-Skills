#!/usr/bin/env python3
"""
Financial Scenario Analyzer - project a base case under several weighted scenarios and
flag the ones that run out of cash, miss the runway floor, or destroy value.

Reads a JSON file (schema in --help and SKILL.md). For each scenario it projects three
years of revenue, EBITDA, free cash flow and cash balance, finds the month cash runs out,
and computes NPV (and IRR when an initial investment and exit multiple are given).

Usage:
    python3 financial_scenario_analyzer.py scenarios.json
    python3 financial_scenario_analyzer.py scenarios.json --format json
    python3 financial_scenario_analyzer.py --demo

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

YEARS = 3
# Internal heuristics, not external benchmarks. Override the runway floor with policy.min_runway_months.
MIN_RUNWAY_MONTHS = 12      # below this, a company is usually raising or cutting already
TARGET_RUNWAY_MONTHS = 18   # the runway a fix aims for
RAISE_LEAD_MONTHS = 6       # time a funding round typically takes to close
PROB_TOLERANCE = 0.01       # scenario probabilities must sum to 1 within this
OPEX_GROWTH_FLOOR = -0.10   # the deepest yearly opex cut the NPV fix will propose

EPILOG = """\
input schema (JSON object):
  company                 text, optional
  currency                text, optional (label only, e.g. "USD")
  discount_rate           number, required unless every scenario sets its own (0.12 = 12%)
  exit_revenue_multiple   number, optional: year-3 revenue x multiple = terminal value.
                          Without it NPV covers three years of cash flow only and no
                          NPV finding is raised.
  initial_investment      number, optional: outflow at t0, needed for IRR
  policy.min_runway_months number, optional (default 12, heuristic)
  base_case (required):
    revenue               annual revenue, > 0
    cogs                  annual cost of goods sold, >= 0
    operating_expenses    annual opex, >= 0
    cash                  cash on hand today, >= 0
    monthly_burn          optional; if absent it is derived from base EBITDA when negative
  scenarios (required, list of objects, at least one):
    name                  text
    probability           0..1 (all scenarios should sum to 1)
    growth_rate           yearly revenue growth, > -1 (0.3 = 30%)
    opex_growth           yearly opex growth (0.15 = 15%)
    growth_model          optional: "compound" (default) or "linear"
    cogs_ratio            optional: cogs / revenue; absent = base-case ratio
    opex_multiplier       optional: one-time change to base opex (1.3 = +30%)
    capex_ratio           optional: capex / revenue; absent = capex excluded
    working_capital_pct   optional: share of revenue increase tied up; absent = excluded
    discount_rate         optional per-scenario override
    assumptions           optional list of text

thresholds (internal heuristics, not external benchmarks):
  runway below 12 months at current burn       -> finding (fix targets 18 months)
  cash balance below zero within the horizon   -> finding (raise starts 6 months earlier)
  probabilities not summing to 1 (+/- 0.01)    -> finding
  probability-weighted NPV below 0             -> finding (only with exit_revenue_multiple)

exit codes: 0 no findings, 1 findings to act on, 2 unusable input
"""

DEMO = {
    "company": "DEMO DATA - Example Co",
    "currency": "USD",
    "discount_rate": 0.12,
    "exit_revenue_multiple": 4,
    "base_case": {"revenue": 5000000, "cogs": 1500000, "operating_expenses": 4300000, "cash": 2000000},
    "scenarios": [
        {"name": "Aggressive growth", "probability": 0.3, "growth_rate": 0.5, "opex_growth": 0.3,
         "opex_multiplier": 1.2, "cogs_ratio": 0.25, "capex_ratio": 0.05},
        {"name": "Plan", "probability": 0.5, "growth_rate": 0.3, "opex_growth": 0.15, "capex_ratio": 0.05},
        {"name": "Downside", "probability": 0.2, "growth_rate": 0.1, "growth_model": "linear",
         "opex_growth": 0.05, "capex_ratio": 0.03},
    ],
}


class InputError(Exception):
    """The input cannot be analysed; message is one line for the user."""


# --------------------------------------------------------------------------- input

def load_input(path: str) -> dict:
    if path == "-":
        label, text = "stdin", sys.stdin.read()
    else:
        p = Path(path)
        label = path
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


def number(obj: dict, key: str, where: str, *, required: bool, lo: float | None = None,
           hi: float | None = None, above: float | None = None) -> float | None:
    if obj.get(key) is None:
        if required:
            raise InputError(f"{where}.{key} is required")
        return None
    v = obj[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{where}.{key} must be a number, got {json.dumps(v)}")
    if lo is not None and v < lo:
        raise InputError(f"{where}.{key} must be >= {lo}, got {v}")
    if hi is not None and v > hi:
        raise InputError(f"{where}.{key} must be <= {hi}, got {v}")
    if above is not None and v <= above:
        raise InputError(f"{where}.{key} must be > {above}, got {v}")
    return float(v)


def parse(data: dict) -> tuple[dict, list[str], list[str]]:
    """Validated model, list of what was read, list of what was missing (with consequence)."""
    read, missing = [], []
    base = data.get("base_case")
    if not isinstance(base, dict):
        raise InputError("base_case must be an object with revenue, cogs, operating_expenses and cash")
    b = {
        "revenue": number(base, "revenue", "base_case", required=True, above=0),
        "cogs": number(base, "cogs", "base_case", required=True, lo=0),
        "opex": number(base, "operating_expenses", "base_case", required=True, lo=0),
        "cash": number(base, "cash", "base_case", required=True, lo=0),
        "monthly_burn": number(base, "monthly_burn", "base_case", required=False, lo=0),
    }
    read.append("base_case: revenue, cogs, operating_expenses, cash"
                + (", monthly_burn" if b["monthly_burn"] is not None else ""))
    if b["monthly_burn"] is None:
        missing.append("base_case.monthly_burn: derived from base EBITDA instead")
    top_rate = number(data, "discount_rate", "top level", required=False, above=-1)
    multiple = number(data, "exit_revenue_multiple", "top level", required=False, lo=0)
    invest = number(data, "initial_investment", "top level", required=False, lo=0)
    policy = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    min_runway = number(policy, "min_runway_months", "policy", required=False, above=0) or MIN_RUNWAY_MONTHS
    if multiple is None:
        missing.append("exit_revenue_multiple: NPV covers 3 years of cash flow only, no terminal value, NPV not judged")
    if invest is None:
        missing.append("initial_investment: IRR not computed")

    raw = data.get("scenarios")
    if not isinstance(raw, list) or not raw:
        raise InputError("scenarios must be a non-empty list of objects")
    scenarios = []
    cogs_base_ratio = b["cogs"] / b["revenue"]
    for i, s in enumerate(raw, 1):
        where = f"scenarios[{i}]"
        if not isinstance(s, dict):
            raise InputError(f"{where} must be an object")
        name = s.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InputError(f"{where}.name is required (text)")
        model = s.get("growth_model", "compound")
        model = "compound" if model == "exponential" else model
        if model not in ("compound", "linear"):
            raise InputError(f"{where}.growth_model must be \"compound\" or \"linear\", got {json.dumps(model)}")
        rate = number(s, "discount_rate", where, required=False, above=-1)
        if rate is None and top_rate is None:
            raise InputError(f"{where}.discount_rate is required (or set a top-level discount_rate)")
        sc = {
            "name": name.strip(),
            "probability": number(s, "probability", where, required=True, lo=0, hi=1),
            "growth_rate": number(s, "growth_rate", where, required=True, above=-1),
            "opex_growth": number(s, "opex_growth", where, required=True, above=-1),
            "growth_model": model,
            "cogs_ratio": number(s, "cogs_ratio", where, required=False, lo=0, hi=1),
            "opex_multiplier": number(s, "opex_multiplier", where, required=False, lo=0),
            "capex_ratio": number(s, "capex_ratio", where, required=False, lo=0, hi=1),
            "wc_pct": number(s, "working_capital_pct", where, required=False, lo=0, hi=1),
            "discount_rate": rate if rate is not None else top_rate,
            "assumptions": [a for a in s.get("assumptions", []) if isinstance(a, str)]
            if isinstance(s.get("assumptions"), list) else [],
        }
        if sc["cogs_ratio"] is None:
            sc["cogs_ratio"] = cogs_base_ratio
            missing.append(f"{where} '{sc['name']}'.cogs_ratio: base-case ratio {cogs_base_ratio:.2f} used")
        if sc["capex_ratio"] is None:
            missing.append(f"{where} '{sc['name']}'.capex_ratio: capex excluded from cash flow")
        if sc["wc_pct"] is None:
            missing.append(f"{where} '{sc['name']}'.working_capital_pct: working capital excluded")
        scenarios.append(sc)
    read.append(f"{len(scenarios)} scenario(s): " + ", ".join(s["name"] for s in scenarios))
    model = {"company": str(data.get("company") or "Company"), "currency": str(data.get("currency") or ""),
             "base": b, "scenarios": scenarios, "multiple": multiple, "investment": invest,
             "min_runway": min_runway}
    return model, read, missing


# --------------------------------------------------------------------------- model

def project(base: dict, sc: dict, multiple: float | None, invest: float | None,
            opex_scale: float = 1.0, growth_scale: float = 1.0, cogs_scale: float = 1.0,
            opex_growth_delta: float = 0.0) -> dict:
    """Three-year projection. Each year is computed from the base year, never compounded twice."""
    g = sc["growth_rate"] * growth_scale
    og = sc["opex_growth"] + opex_growth_delta
    cr = min(1.0, sc["cogs_ratio"] * cogs_scale)
    opex0 = base["opex"] * (sc["opex_multiplier"] or 1.0) * opex_scale
    years, balance, prev_rev = [], base["cash"], base["revenue"]
    lowest, cash_out_month = balance, None
    for y in range(1, YEARS + 1):
        rev = base["revenue"] * ((1 + g) ** y if sc["growth_model"] == "compound" else max(0.0, 1 + g * y))
        opex = opex0 * (1 + og) ** y
        ebitda = rev - rev * cr - opex
        capex = rev * sc["capex_ratio"] if sc["capex_ratio"] is not None else 0.0
        wc = max(0.0, rev - prev_rev) * sc["wc_pct"] if sc["wc_pct"] is not None else 0.0
        fcf = ebitda - capex - wc
        start = balance
        balance += fcf
        if cash_out_month is None and balance < 0 and fcf < 0:
            cash_out_month = 12 * (y - 1) + max(1, math.ceil(start / (-fcf / 12))) if start > 0 else 12 * (y - 1)
        lowest = min(lowest, balance)
        years.append({"year": y, "revenue": rev, "ebitda": ebitda, "ebitda_margin_pct": ebitda / rev * 100 if rev else None,
                      "free_cash_flow": fcf, "cash_balance": balance})
        prev_rev = rev
    r = sc["discount_rate"]
    flows = [yr["free_cash_flow"] for yr in years]
    terminal = years[-1]["revenue"] * multiple if multiple is not None else 0.0
    npv = sum(cf / (1 + r) ** (i + 1) for i, cf in enumerate(flows)) + terminal / (1 + r) ** YEARS - (invest or 0.0)
    irr = None
    if invest and multiple is not None:
        irr = solve_irr([-invest, *flows[:-1], flows[-1] + terminal])
    return {"name": sc["name"], "probability": sc["probability"], "years": years, "npv": npv, "irr": irr,
            "lowest_cash": lowest, "cash_out_month": cash_out_month, "assumptions": sc["assumptions"]}


def solve_irr(flows: list[float]) -> float | None:
    def npv(rate: float) -> float:
        return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))
    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def expected_npv(m: dict, **kw) -> float:
    total = sum(s["probability"] for s in m["scenarios"]) or 1.0
    return sum(s["probability"] / total * project(m["base"], s, m["multiple"], m["investment"], **kw)["npv"]
               for s in m["scenarios"])


def bisect(fn, lo: float, hi: float) -> float | None:
    """Smallest x in [lo, hi] with fn(x) True, assuming fn is monotone; None if fn(hi) is False."""
    if not fn(hi):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if fn(mid):
            hi = mid
        else:
            lo = mid
    return hi


# --------------------------------------------------------------------------- analysis

def money(v: float | None, cur: str) -> str:
    if v is None:
        return "n/a"
    return f"{'-' if v < 0 else ''}{abs(v):,.0f}{(' ' + cur) if cur else ''}"


def analyse(m: dict) -> dict:
    b, cur = m["base"], m["currency"]
    ebitda = b["revenue"] - b["cogs"] - b["opex"]
    if b["monthly_burn"] is not None:
        burn, burn_source = b["monthly_burn"], "input"
    elif ebitda < 0:
        burn, burn_source = -ebitda / 12, "derived from base EBITDA"
    else:
        burn, burn_source = 0.0, "derived: base EBITDA is positive, not burning"
    runway = b["cash"] / burn if burn > 0 else None
    results = [project(b, s, m["multiple"], m["investment"]) for s in m["scenarios"]]
    psum = sum(s["probability"] for s in m["scenarios"])
    ev = expected_npv(m)
    findings = []

    # cash-out inside the horizon: one finding, fixed against the most likely scenario that runs out
    outs = sorted(((r, s) for r, s in zip(results, m["scenarios"]) if r["cash_out_month"] is not None),
                  key=lambda t: (-t[0]["probability"], t[0]["cash_out_month"]))
    if outs:
        res, sc = outs[0]
        start = res["cash_out_month"] - RAISE_LEAD_MONTHS
        when = f"by month {start}" if start > 0 else "now"
        keep = bisect(lambda k: project(b, sc, m["multiple"], m["investment"], opex_scale=1 - k)["lowest_cash"] >= 0, 0.0, 1.0)
        cut = (f", or cut base opex by {money(keep * b['opex'] * (sc['opex_multiplier'] or 1.0), cur)} a year ({keep:.0%})"
               if keep else "")
        others = [f"'{r['name']}' needs {money(-r['lowest_cash'], cur)}" for r, _ in outs[1:]]
        findings.append({
            "rule": "cash-out", "severity": 3, "scenarios": [r["name"] for r, _ in outs],
            "value": "; ".join(f"'{r['name']}' (p={r['probability']:.2f}) runs out in month {r['cash_out_month']}, "
                               f"lowest balance {money(r['lowest_cash'], cur)}" for r, _ in outs),
            "threshold": f"cash balance below 0 within {YEARS * 12} months (heuristic)",
            "fix": f"Raise at least {money(-res['lowest_cash'], cur)} to fund '{res['name']}', the most likely scenario that "
                   f"runs out, and start {when} (a round takes about {RAISE_LEAD_MONTHS} months, heuristic){cut}."
                   + (f" Downside cover: {'; '.join(others)}." if others else ""),
        })
    if runway is not None and runway < m["min_runway"]:
        target_burn = b["cash"] / TARGET_RUNWAY_MONTHS
        raise_amt = TARGET_RUNWAY_MONTHS * burn - b["cash"]
        findings.append({
            "rule": "runway", "severity": 3,
            "value": f"cash {money(b['cash'], cur)} / monthly burn {money(burn, cur)} ({burn_source}) = {runway:.1f} months",
            "threshold": f"runway below {m['min_runway']:g} months (heuristic)",
            "fix": f"Cut monthly burn to {money(target_burn, cur)} (-{money(burn - target_burn, cur)}) for "
                   f"{TARGET_RUNWAY_MONTHS} months of runway, or raise {money(raise_amt, cur)} at today's burn.",
        })
    if m["multiple"] is not None and ev < 0:
        d = bisect(lambda x: expected_npv(m, opex_growth_delta=-x) >= 0, 0.0,
                   max(0.0, max(s["opex_growth"] for s in m["scenarios"]) - OPEX_GROWTH_FLOOR))
        if d is not None:
            new = ", ".join(f"{s['name']} {s['opex_growth']:.2f}->{s['opex_growth'] - d:.2f}" for s in m["scenarios"])
            fix = f"Lower opex_growth by {d:.3f} in every scenario ({new}) to bring expected NPV to 0."
        else:
            fix = (f"No opex-growth cut down to {OPEX_GROWTH_FLOOR:.0%} a year breaks even: lower the plan's cost base "
                   f"or re-test growth_rate and exit_revenue_multiple ({m['multiple']:g}x) against comparable deals.")
        findings.append({
            "rule": "negative-npv", "severity": 2,
            "value": f"probability-weighted NPV {money(ev, cur)} at exit multiple {m['multiple']:g}x",
            "threshold": "expected NPV below 0", "fix": fix,
        })
    if abs(psum - 1) > PROB_TOLERANCE:
        fixed = ", ".join(f"{s['name']} {s['probability'] / psum:.2f}" for s in m["scenarios"]) if psum else "assign probabilities"
        findings.append({
            "rule": "probabilities", "severity": 1,
            "value": f"scenario probabilities sum to {psum:.2f}",
            "threshold": f"must sum to 1 (+/- {PROB_TOLERANCE})",
            "fix": f"Set probabilities to {fixed} (normalised; expected values above already use these).",
        })
    findings.sort(key=lambda f: -f["severity"])

    sens = {}
    for label, kw in (("growth_rate -20%", {"growth_scale": 0.8}), ("growth_rate +20%", {"growth_scale": 1.2}),
                      ("cogs_ratio +20%", {"cogs_scale": 1.2}), ("opex_growth +5pp", {"opex_growth_delta": 0.05})):
        runs = [project(b, s, m["multiple"], m["investment"], **kw) for s in m["scenarios"]]
        outs = [r["cash_out_month"] for r in runs if r["cash_out_month"] is not None]
        sens[label] = {"expected_npv": expected_npv(m, **kw), "earliest_cash_out_month": min(outs) if outs else None}

    return {
        "base_case": {"revenue": b["revenue"], "gross_margin_pct": (b["revenue"] - b["cogs"]) / b["revenue"] * 100,
                      "ebitda": ebitda, "cash": b["cash"], "monthly_burn": burn, "burn_source": burn_source,
                      "runway_months": round(runway, 1) if runway is not None else None},
        "scenarios": results, "probability_sum": psum, "expected_npv": ev,
        "npv_includes_terminal_value": m["multiple"] is not None,
        "sensitivity": sens, "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


# --------------------------------------------------------------------------- output

def verdict(findings: list) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_text(m: dict, res: dict, read: list, missing: list, demo: bool) -> str:
    cur = m["currency"]
    b = res["base_case"]
    out = [f"{verdict(res['findings'])}: {m['company']} financial scenarios"]
    if demo:
        out.append("DEMO DATA - built-in example, not your numbers")
    out.append("Read: " + "; ".join(read))
    if missing:
        out.append("Missing:")
        out += [f"  - {x}" for x in missing]
    runway = f"{b['runway_months']} months" if b["runway_months"] is not None else "not burning"
    out += ["", "Base case",
            f"  Revenue {money(b['revenue'], cur)} | gross margin {b['gross_margin_pct']:.1f}% | EBITDA {money(b['ebitda'], cur)}",
            f"  Cash {money(b['cash'], cur)} | monthly burn {money(b['monthly_burn'], cur)} ({b['burn_source']}) | runway {runway}",
            "", f"Scenarios ({YEARS}-year projection; NPV {'includes' if res['npv_includes_terminal_value'] else 'excludes'} terminal value)",
            "| Scenario | p | Y3 revenue | Y3 EBITDA margin | Lowest cash | Cash-out month | NPV | IRR |",
            "|---|---|---|---|---|---|---|---|"]
    for s in res["scenarios"]:
        y3 = s["years"][-1]
        irr = f"{s['irr']:.1%}" if s["irr"] is not None else "n/a"
        margin = f"{y3['ebitda_margin_pct']:.1f}%" if y3["ebitda_margin_pct"] is not None else "n/a"
        cash_out = s["cash_out_month"] if s["cash_out_month"] is not None else "none"
        out.append(f"| {s['name']} | {s['probability']:.2f} | {money(y3['revenue'], cur)} | {margin} | "
                   f"{money(s['lowest_cash'], cur)} | {cash_out} | {money(s['npv'], cur)} | {irr} |")
    out.append(f"Probability-weighted NPV: {money(res['expected_npv'], cur)} (probabilities sum to {res['probability_sum']:.2f})")
    out += ["", "Sensitivity (expected NPV / earliest cash-out month)"]
    for label, v in res["sensitivity"].items():
        co = v["earliest_cash_out_month"]
        out.append(f"  {label:<18} {money(v['expected_npv'], cur):>18} / {('month ' + str(co)) if co else 'none'}")
    out += ["", "Findings" if res["findings"] else "Findings: none"]
    for i, f in enumerate(res["findings"], 1):
        out += [f"{i}. [{f['rule']}] {f['value']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if res["next_actions"]:
        out += ["", "Next actions (ranked)"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Project a base case under weighted scenarios; flag cash-outs, short runway and negative NPV.",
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
        data = DEMO if args.demo else load_input(src)
        model, read, missing = parse(data)
        res = analyse(model)
    except InputError as exc:
        if fmt == "json":
            print(json.dumps({"verdict": "BLOCKED", "error": str(exc)}))
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    except (ArithmeticError, OverflowError) as exc:
        print(f"BLOCKED: input values cannot be projected ({exc})", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    if fmt == "json":
        print(json.dumps({"verdict": verdict(res["findings"]), "exit_code": code, "demo": args.demo,
                          "company": model["company"], "currency": model["currency"],
                          "read": read, "missing": missing, **res}, indent=2))
    else:
        print(render_text(model, res, read, missing, args.demo))
    return code


if __name__ == "__main__":
    sys.exit(main())
