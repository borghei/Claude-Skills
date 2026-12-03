#!/usr/bin/env python3
"""budget_realism_checker.py - audit a grant budget for common errors.

Reads a JSON budget (personnel lines and per-year non-personnel arrays) and
checks PI effort, effort bounds, fringe, justification coverage, equipment,
travel, indirect rate and per-year array length. Totals are computed from the
input; thresholds are labelled heuristics unless a source is named.

Usage:
    python3 budget_realism_checker.py budget.json
    python3 budget_realism_checker.py --input budget.json --format json

Exit codes: 0 no fail/warn findings, 1 at least one fail or warn finding,
2 unusable input (missing, unreadable, not JSON, wrong shape).

Required: duration_years, indirect_rate_pct, personnel (non-empty list; each
with name, role, annual_salary_usd, effort_pct_by_year, fringe_pct).
Optional: justification_present per person, salary_cap_usd (the funder's cap,
you supply it), project_title, non_personnel{<category>_usd_by_year: [...]}
with categories equipment, supplies, travel, publications, computing,
subawards, other.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

CATS = ("equipment", "supplies", "travel", "publications", "computing", "subawards", "other")


class InputError(Exception):
    pass


def num(v: Any, label: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{label}: {v!r} is not a number")
    f = float(v)
    if f != f or f in (float("inf"), float("-inf")):
        raise InputError(f"{label}: {v!r} is not a finite number")
    return f


def numlist(v: Any, label: str) -> list[float]:
    if not isinstance(v, list) or not v:
        raise InputError(f"{label} must be a non-empty list of numbers")
    return [num(x, f"{label}[{i}]") for i, x in enumerate(v)]


def validate(b: Any) -> dict[str, Any]:
    if not isinstance(b, dict) or not b:
        raise InputError("input must be a non-empty JSON object")
    for k in ("duration_years", "indirect_rate_pct", "personnel"):
        if b.get(k) in (None, ""):
            raise InputError(f"missing required field: {k}")
    dur = num(b["duration_years"], "duration_years")
    if dur < 1 or dur != int(dur):
        raise InputError("duration_years must be a whole number >= 1")
    rate = num(b["indirect_rate_pct"], "indirect_rate_pct")
    if rate < 0 or rate > 100:
        raise InputError("indirect_rate_pct must be 0-100")
    people = b["personnel"]
    if not isinstance(people, list) or not people or not all(isinstance(p, dict) for p in people):
        raise InputError("personnel must be a non-empty list of objects")
    clean = []
    for i, p in enumerate(people):
        for k in ("name", "role", "annual_salary_usd", "effort_pct_by_year", "fringe_pct"):
            if p.get(k) in (None, ""):
                raise InputError(f"personnel[{i}]: missing {k}")
        clean.append({"name": str(p["name"]), "role": str(p["role"]),
                      "salary": num(p["annual_salary_usd"], f"personnel[{i}].annual_salary_usd"),
                      "fringe": num(p["fringe_pct"], f"personnel[{i}].fringe_pct"),
                      "effort": numlist(p["effort_pct_by_year"], f"personnel[{i}].effort_pct_by_year"),
                      "just": bool(p.get("justification_present"))})
    np = b.get("non_personnel") or {}
    if not isinstance(np, dict):
        raise InputError("non_personnel must be an object")
    nonp = {}
    for c in CATS:
        if c + "_usd_by_year" in np:
            nonp[c] = numlist(np[c + "_usd_by_year"], f"non_personnel.{c}_usd_by_year")
    cap = b.get("salary_cap_usd")
    return {"title": str(b.get("project_title", "")), "dur": int(dur), "rate": rate,
            "people": clean, "np": nonp, "cap": num(cap, "salary_cap_usd") if cap is not None else None}


def audit(b: dict[str, Any]) -> dict[str, Any]:
    F: list[dict[str, str]] = []

    def add(sev, line, quote, rule, fix):
        F.append({"severity": sev, "line": line, "input": quote, "rule": rule, "fix": fix})

    dur = b["dur"]
    pis = [p for p in b["people"] if p["role"].strip().lower() == "pi"]
    if not pis:
        add("fail", "PI", "roles: " + ", ".join(p["role"] for p in b["people"]),
            "a budget needs a PI line", "Add a personnel entry with role \"PI\" and the PI's effort.")
    for p in b["people"]:
        n = p["name"]
        if len(p["effort"]) != dur:
            add("fail", n, f"effort_pct_by_year has {len(p['effort'])} values",
                f"one value per year (duration_years = {dur})",
                f"Give exactly {dur} effort values for {n}.")
        if any(e > 100 or e < 0 for e in p["effort"]):
            add("fail", n, f"effort {p['effort']}", "effort must be 0-100% each year",
                "Correct the out-of-range year; total effort across all sources cannot exceed 100%.")
        if not p["just"]:
            add("warn", n, "justification_present: false", "every personnel line needs a justification",
                f"Write the role, effort and tasks for {n} in the budget justification, then set justification_present to true.")
        if p["fringe"] == 0:
            add("warn", n, "fringe_pct: 0", "fringe must be the institutional rate",
                "Enter your institution's negotiated fringe rate.")
        elif p["fringe"] > 50:
            add("info", n, f"fringe_pct: {p['fringe']:g}", "heuristic: above 50% is unusual",
                "Confirm the rate with your sponsored-programs office.")
        if b["cap"] and p["salary"] > b["cap"]:
            add("warn", n, f"annual_salary_usd: {p['salary']:,.0f} (cap {b['cap']:,.0f})",
                "salary above the cap you supplied",
                f"Budget {n}'s salary at {b['cap']:,.0f}; the institution covers the difference.")
    for pi in pis:
        e = pi["effort"]
        avg = sum(e) / len(e)
        if avg < 10:
            add("fail", pi["name"], f"PI effort averages {avg:.0f}%", "heuristic: under 10% is too thin to lead",
                "Raise PI effort to at least 10-15% or name a co-PI who carries the day-to-day lead.")
        elif avg < 15:
            add("warn", pi["name"], f"PI effort averages {avg:.0f}%", "heuristic: under 15% invites reviewer doubt",
                "Justify the low effort explicitly or raise it.")
        elif avg > 70:
            add("warn", pi["name"], f"PI effort averages {avg:.0f}%", "heuristic: over 70% leaves little for other awards",
                "Confirm total effort across all awards is at most 100%.")
    for c, vals in b["np"].items():
        if len(vals) != dur:
            add("fail", c, f"{c}_usd_by_year has {len(vals)} values", f"one value per year (duration_years = {dur})",
                f"Give exactly {dur} yearly amounts for {c}.")
        if any(v < 0 for v in vals):
            add("fail", c, f"{c}: {vals}", "amounts cannot be negative", "Correct the negative amount.")
    eq = b["np"].get("equipment", [])
    if any(v > 100000 for v in eq):
        add("warn", "equipment", f"equipment {eq}", "heuristic: a year above $100K needs a shared-resource argument",
            "Justify why institutional shared equipment cannot be used, or lease/rent.")
    tr = b["np"].get("travel", [])
    if tr and all(v == 0 for v in tr):
        add("info", "travel", f"travel {tr}", "no travel budgeted", "Add dissemination travel or state why none is needed.")
    if any(v > 30000 for v in tr):
        add("warn", "travel", f"travel {tr}", "heuristic: over $30K/year needs a trip count",
            "List trips, travelers and unit cost in the justification.")
    if "subawards" in b["np"] and any(v > 0 for v in b["np"]["subawards"]):
        add("info", "subawards", f"subawards {b['np']['subawards']}", "subawards need partner approval",
            "Collect each subrecipient's budget, justification and signed commitment.")
    if b["rate"] == 0:
        add("warn", "indirect", "indirect_rate_pct: 0", "0% is only valid if the funder disallows indirects",
            "Enter the negotiated rate or cite the funder's no-indirect policy.")
    elif b["rate"] > 75:
        add("info", "indirect", f"indirect_rate_pct: {b['rate']:g}", "heuristic: above 75% is unusual",
            "Confirm the negotiated rate agreement.")

    direct = 0.0
    for p in b["people"]:
        direct += sum(p["salary"] * e / 100 * (1 + p["fringe"] / 100) for e in p["effort"])
    direct += sum(sum(v) for v in b["np"].values())
    indirect = direct * b["rate"] / 100
    sc = {s: sum(1 for f in F if f["severity"] == s) for s in ("fail", "warn", "info")}
    code = 1 if sc["fail"] or sc["warn"] else 0
    rank = {"fail": 0, "warn": 1, "info": 2}
    F.sort(key=lambda f: rank[f["severity"]])
    actions = [f"{f['line']}: {f['fix']}" for f in F if f["severity"] != "info"][:3]
    return {"project_title": b["title"], "duration_years": dur, "indirect_rate_pct": b["rate"],
            "read": {"personnel_lines": len(b["people"]), "non_personnel_categories": sorted(b["np"])},
            "total_direct_usd": round(direct), "total_indirect_usd": round(indirect),
            "total_usd": round(direct + indirect),
            "totals_note": "computed from input; indirect applied to all direct costs (no base exclusions)",
            "issues": F, "severity_counts": sc, "next_actions": actions, "exit_code": code}


def render_text(r: dict[str, Any]) -> str:
    sc = r["severity_counts"]
    L = [f"# Budget audit: {r['project_title'] or '(untitled)'}",
         f"Read: {r['read']['personnel_lines']} personnel lines, non-personnel: {', '.join(r['read']['non_personnel_categories']) or 'none'}",
         f"Duration {r['duration_years']} yr, indirect {r['indirect_rate_pct']:g}%",
         f"Direct ${r['total_direct_usd']:,}, indirect ${r['total_indirect_usd']:,}, total ${r['total_usd']:,} ({r['totals_note']})", ""]
    for f in r["issues"]:
        L.append(f"- [{f['severity']}] {f['line']}: {f['input']} ({f['rule']}) -> {f['fix']}")
    if r["next_actions"]:
        L.append("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"{i}. {a}")
    L.append(f"\n{'PASS' if r['exit_code'] == 0 else 'FIX'}: fail {sc['fail']}, warn {sc['warn']}, info {sc['info']}")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit a grant budget for realism and common errors", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("path", nargs="?", help="JSON budget file")
    p.add_argument("--input", dest="input_opt", help="same as the positional path")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    path = a.input_opt or a.path
    if not path:
        print("error: no input file given", file=sys.stderr)
        return 2
    try:
        b = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: input is not valid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = audit(b)
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return r["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
