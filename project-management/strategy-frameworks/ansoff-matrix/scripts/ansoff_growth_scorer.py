#!/usr/bin/env python3
"""
ansoff_growth_scorer.py — Classify growth initiatives into Ansoff
quadrants, surface investment mix, flag misclassification + concentration.

Stdlib only. Text (markdown) or JSON output.

Usage:
    python3 ansoff_growth_scorer.py initiatives.json
    python3 ansoff_growth_scorer.py --input initiatives.json --format json

Exit codes: 0 clean, 1 findings (fail or warn), 2 unusable input.
company_stage or target_mix is required: no stage is assumed.

Input schema:
{
  "company_stage": "growth",   # early|growth|mature|declining (or give target_mix)
  "target_mix": {"market_penetration": 50, ...},  # optional; overrides the stage default
  "as_of": "2026-05-27",
  "initiatives": [
      {
          "name": "EU expansion",
          "quadrant": "market_development",  # market_penetration|market_development|product_development|diversification
          "investment_usd": 5000000,
          "expected_return_usd": 18000000,
          "risk_score": 4,           # 1-5
          "time_to_revenue_months": 12,
          "owner": "VP International",
          "rationale": "Proven SMB product to EU SMB market; localization + entity"
      }
  ]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


VALID_QUADRANTS = {
    "market_penetration", "market_development",
    "product_development", "diversification",
}

QUADRANTS = ["market_penetration", "market_development", "product_development", "diversification"]
DRIFT_PP = 20  # internal heuristic

QUADRANT_LABELS = {
    "market_penetration": "Q1: Market Penetration",
    "market_development": "Q2: Market Development",
    "product_development": "Q3: Product Development",
    "diversification": "Q4: Diversification",
}

QUADRANT_RISK = {
    "market_penetration": "lowest",
    "market_development": "medium",
    "product_development": "medium",
    "diversification": "highest",
}

# Default target mix by stage: a heuristic starting point, not a published standard.
# Each row sums to 100. Override per company with "target_mix" in the input.
TARGET_MIX = {
    "early": {"market_penetration": 75, "market_development": 10,
              "product_development": 15, "diversification": 0},
    "growth": {"market_penetration": 50, "market_development": 25,
               "product_development": 20, "diversification": 5},
    "mature": {"market_penetration": 35, "market_development": 27,
               "product_development": 28, "diversification": 10},
    "declining": {"market_penetration": 25, "market_development": 25,
                  "product_development": 35, "diversification": 15},
}


@dataclass
class Issue:
    severity: str
    initiative: str
    message: str
    fix: str = ""


class Unusable(Exception):
    pass


def num(init: dict[str, Any], key: str, name: str, issues: list[Issue]) -> float | None:
    """Return a float, or None when missing/invalid (reported, never scored as 0)."""
    v = init.get(key)
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        issues.append(Issue("fail", name, f"{key} is '{v}', not a number",
                            f"set {key} to a number in USD, e.g. 1500000"))
        return None
    return f


def check_initiative(init: dict[str, Any]) -> tuple[list[Issue], dict[str, Any] | None]:
    issues: list[Issue] = []
    name = str(init.get("name") or "(unnamed)")
    if not init.get("name"):
        issues.append(Issue("warn", name, "initiative has no name", "add a short 'name'"))
    q = str(init.get("quadrant") or "").lower()
    if q not in VALID_QUADRANTS:
        issues.append(Issue("fail", name, f"invalid quadrant: '{init.get('quadrant', '')}'",
                            "set quadrant to one of: " + ", ".join(sorted(VALID_QUADRANTS))
                            + " (existing/new product x existing/new market)"))
        return issues, None

    inv = num(init, "investment_usd", name, issues)
    exp = num(init, "expected_return_usd", name, issues)
    risk_raw = init.get("risk_score")
    risk: int | None = None
    if risk_raw not in (None, ""):
        try:
            risk = int(risk_raw)
            if not 1 <= risk <= 5:
                raise ValueError
        except (TypeError, ValueError):
            issues.append(Issue("fail", name, f"risk_score is '{risk_raw}', expected an integer 1-5",
                                "set risk_score to 1 (lowest) through 5 (highest)"))
            risk = None

    if inv is None:
        issues.append(Issue("warn", name, "investment_usd missing; excluded from the mix",
                            "add investment_usd so the bet counts in the allocation"))
    elif inv <= 0:
        issues.append(Issue("warn", name, f"investment_usd is {inv:g}; excluded from the mix",
                            "enter the planned spend as a positive number"))
        inv = None
    if exp is None or exp <= 0:
        issues.append(Issue("warn", name, "expected_return_usd missing or not positive",
                            "add an expected_return_usd estimate"))
    if risk_raw in (None, ""):
        issues.append(Issue("warn", name, "risk_score missing; misclassification checks skipped",
                            "add risk_score (1-5)"))

    if risk is not None:
        if q == "market_penetration" and risk >= 4:
            issues.append(Issue("info", name,
                f"Q1 with risk_score {risk}: may be misclassified",
                "re-test: a new segment or geography is Q2, a new SKU is Q3; else lower the risk score with evidence"))
        if q == "diversification" and risk <= 2:
            issues.append(Issue("warn", name,
                f"Q4 with risk_score {risk}: usually misclassified or under-assessed",
                "re-test the quadrant (if the product or the market is existing, it is Q1-Q3) or raise risk_score to 4-5"))
        if q == "product_development" and risk >= 5:
            issues.append(Issue("info", name,
                "Q3 with maximum risk: likely Q4",
                "check whether the buyer is also new; if so reclassify as diversification"))

    if inv and exp and exp > 0:
        rar = (exp - inv) / inv
        if rar < 0:
            issues.append(Issue("warn", name,
                f"expected return {exp:,.0f} < investment {inv:,.0f} (net {rar:.1%})",
                "raise the return case, cut the investment, or drop the bet"))

    if not init.get("rationale"):
        issues.append(Issue("warn", name, "no rationale provided",
                            "write one sentence of evidence why this quadrant and why now"))
    if not init.get("owner"):
        issues.append(Issue("info", name, "no owner assigned", "name one accountable owner"))
    return issues, {"quadrant": q, "inv": inv or 0.0, "exp": exp if exp and exp > 0 else 0.0}


def analyze(state: dict[str, Any]) -> dict[str, Any]:
    initiatives = state.get("initiatives")
    if not isinstance(initiatives, list) or not initiatives:
        raise Unusable("no initiatives: 'initiatives' must be a non-empty list")
    if not all(isinstance(i, dict) for i in initiatives):
        raise Unusable("every entry in 'initiatives' must be a JSON object")
    stage = str(state.get("company_stage") or "").lower()
    custom = state.get("target_mix")
    if custom is not None and not isinstance(custom, dict):
        raise Unusable("target_mix must be an object of quadrant: percent")
    if custom:
        try:
            target = {q: float(custom.get(q, 0)) for q in QUADRANTS}
        except (TypeError, ValueError):
            raise Unusable("target_mix values must be numbers")
        stage = stage or "custom"
    elif stage in TARGET_MIX:
        target = {q: float(TARGET_MIX[stage][q]) for q in QUADRANTS}
    else:
        raise Unusable("company_stage must be one of early|growth|mature|declining "
                       f"(got '{stage}'), or supply target_mix; no stage is assumed")

    all_issues: list[Issue] = []
    if abs(sum(target.values()) - 100) > 0.5:
        raise Unusable(f"target_mix sums to {sum(target.values()):g}, not 100")

    inv_q = {q: 0.0 for q in QUADRANTS}
    ret_q = {q: 0.0 for q in QUADRANTS}
    cnt_q = {q: 0 for q in QUADRANTS}
    counted = 0
    for init in initiatives:
        iss, rec = check_initiative(init)
        all_issues.extend(iss)
        if rec is None:
            continue
        inv_q[rec["quadrant"]] += rec["inv"]
        ret_q[rec["quadrant"]] += rec["exp"]
        cnt_q[rec["quadrant"]] += 1
        counted += 1
    total = sum(inv_q.values())
    if total <= 0:
        raise Unusable("no initiative has a positive investment_usd and a valid quadrant; cannot compute a mix")

    actual = {q: round(inv_q[q] / total * 100, 1) for q in QUADRANTS}
    delta = {q: round(actual[q] - target[q], 1) for q in QUADRANTS}

    over = max(QUADRANTS, key=lambda q: delta[q])
    under = min(QUADRANTS, key=lambda q: delta[q])
    for q in QUADRANTS:
        if abs(delta[q]) > DRIFT_PP:
            shift = abs(delta[q]) / 100 * total
            verb = "move" if delta[q] > 0 else "add"
            if delta[q] > 0:
                fix = f"move about ${shift:,.0f} out of {QUADRANT_LABELS[q]}" + (
                    f" toward {QUADRANT_LABELS[under]}" if delta[under] < 0 else "")
            else:
                fix = f"add about ${shift:,.0f} to {QUADRANT_LABELS[q]}" + (
                    f" (from {QUADRANT_LABELS[over]})" if delta[over] > 0 else "")
            all_issues.append(Issue("warn", "(mix)",
                f"{QUADRANT_LABELS[q]} at {actual[q]}% vs target {target[q]:g}%: drift {delta[q]:+.1f}pp (limit {DRIFT_PP}pp, heuristic)",
                fix + ", or write down why the drift is intended"))
    if actual["diversification"] > 25:
        all_issues.append(Issue("warn", "(mix)",
            f"Diversification at {actual['diversification']}% (heuristic limit 25%): bet-the-company risk",
            f"cap diversification near ${total*0.25:,.0f} or get an explicit board decision"))
    if actual["market_penetration"] > 85 and stage != "early":
        all_issues.append(Issue("info", "(mix)",
            f"Market Penetration at {actual['market_penetration']}% (heuristic limit 85%): little future-growth investment",
            "fund at least one Q2 or Q3 option bet"))

    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in all_issues:
        sev[i.severity] += 1

    rebalance = [{"quadrant": QUADRANT_LABELS[q], "actual_usd": round(inv_q[q]),
                  "target_usd": round(target[q] / 100 * total),
                  "move_usd": round(target[q] / 100 * total - inv_q[q])} for q in QUADRANTS]
    order = {"fail": 0, "warn": 1, "info": 2}
    ranked = sorted([i for i in all_issues if i.severity != "info"], key=lambda i: order[i.severity])
    actions = [f"{i.initiative}: {i.fix}" for i in ranked[:3]]

    return {
        "company_stage": stage,
        "as_of": state.get("as_of", ""),
        "read": {"initiatives": len(initiatives), "classified": counted,
                 "skipped_invalid_quadrant": len(initiatives) - counted,
                 "total_investment_usd": total},
        "actual_mix_pct": actual,
        "target_mix_pct": target,
        "delta_vs_target_pp": delta,
        "investment_by_quadrant_usd": inv_q,
        "expected_return_by_quadrant_usd": ret_q,
        "initiatives_by_quadrant_count": cnt_q,
        "rebalance": rebalance,
        "severity_counts": sev,
        "issues": [i.__dict__ for i in sorted(all_issues, key=lambda i: order[i.severity])],
        "next_actions": actions,
        "verdict": verdict(sev),
    }


def verdict(sev: dict[str, int]) -> str:
    n = sev["fail"] + sev["warn"]
    return "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def render_text(r: dict[str, Any]) -> str:
    L = [f"# Ansoff Growth Mix: stage {r['company_stage']}", ""]
    if r["as_of"]:
        L += [f"_as of {r['as_of']}_", ""]
    rd = r["read"]
    L += [f"Read {rd['initiatives']} initiatives, classified {rd['classified']}"
          + (f", skipped {rd['skipped_invalid_quadrant']} with an invalid quadrant" if rd["skipped_invalid_quadrant"] else "")
          + f". Total investment counted: ${rd['total_investment_usd']:,.0f}.", ""]
    L += ["## Mix vs target", "| Quadrant | Actual % | Target % | Delta (pp) |", "|---|---|---|---|"]
    for q in QUADRANTS:
        L.append(f"| {QUADRANT_LABELS[q]} | {r['actual_mix_pct'][q]}% | {r['target_mix_pct'][q]:g}% | {r['delta_vs_target_pp'][q]:+.1f} |")
    L += ["", "## Rebalance to target (USD)", "| Quadrant | Actual | Target | Move |", "|---|---|---|---|"]
    for x in r["rebalance"]:
        L.append(f"| {x['quadrant']} | {x['actual_usd']:,} | {x['target_usd']:,} | {x['move_usd']:+,} |")
    sc = r["severity_counts"]
    L += ["", f"## Findings: fail {sc['fail']} | warn {sc['warn']} | info {sc['info']}"]
    if r["issues"]:
        L += ["| Severity | Where | Finding | Fix |", "|---|---|---|---|"]
        for i in r["issues"]:
            L.append(f"| {i['severity']} | {i['initiative']} | {i['message']} | {i['fix']} |")
    else:
        L.append("_No findings._")
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Classify Ansoff quadrants + surface investment mix",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON of initiatives")
    p.add_argument("--input", help="JSON of initiatives (same as INPUT)")
    p.add_argument("--format", default="text",
                   help="text (markdown tables, default) or json; 'markdown' is an alias of text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Write to file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.format not in ("text", "markdown", "json"):
        print(f"error: invalid --format '{args.format}' (use text, markdown or json)", file=sys.stderr)
        return 2
    path = args.input or args.input_pos
    if not path:
        print("error: give an input file (positional or --input)", file=sys.stderr)
        return 2
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(state, dict):
        print("error: top level must be a JSON object (see the schema in --help)", file=sys.stderr)
        return 2
    try:
        report = analyze(state)
    except Unusable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (args.json or args.format == "json") else render_text(report)
    if args.output:
        try:
            Path(args.output).write_text(out, encoding="utf-8")
        except OSError as e:
            print(f"error: cannot write output: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if (report["severity_counts"]["fail"] or report["severity_counts"]["warn"]) else 0


if __name__ == "__main__":
    sys.exit(main())
