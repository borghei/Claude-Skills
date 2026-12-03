#!/usr/bin/env python3
"""
Settlement Calculator

Computes each side's expected trial outcome, the Zone of Possible Agreement
(ZOPA) and three settlement scenarios from numbers YOU supply. Nothing is
assumed: claimed amount, both litigation costs and the success probability are
required. Discounting applies only if you give both a time to trial and a
discount rate.

Usage:
    python3 settlement_calculator.py params.json
    python3 settlement_calculator.py --input params.json --format json
    python3 settlement_calculator.py --claimed 500000 --litigation-cost-a 80000 \
        --litigation-cost-b 120000 --probability 0.65

Input JSON:
    {"claimed_amount": 500000, "litigation_cost_a": 80000, "litigation_cost_b": 120000,
     "success_probability": 0.65,
     "time_to_trial_months": 18, "discount_rate_annual": 0.05,      (optional, together)
     "counterclaim_amount": 0, "counterclaim_probability": 0,        (optional)
     "non_monetary_factors": ["ongoing relationship"],               (optional)
     "party_a_name": "Claimant", "party_b_name": "Respondent"}       (optional labels)

Exit codes: 0 a ZOPA exists and the inputs are coherent, 1 findings to act on,
2 unusable input (missing/invalid fields, bad JSON, unreadable file).
"""

import argparse
import json
import math
import sys
from typing import Any, Dict, List

REQUIRED = ["claimed_amount", "litigation_cost_a", "litigation_cost_b", "success_probability"]
OPTIONAL_NUM = ["time_to_trial_months", "discount_rate_annual", "counterclaim_amount", "counterclaim_probability"]
KNOWN = set(REQUIRED + OPTIONAL_NUM + ["non_monetary_factors", "party_a_name", "party_b_name"])
PROB_GRID = [0.2, 0.35, 0.5, 0.65, 0.8]


class InputError(Exception):
    pass


def money(x: float) -> str:
    x = round(x, 2) + 0.0
    return f"-{abs(x):,.2f}" if x < 0 else f"{abs(x):,.2f}"


def pv(amount: float, months, rate) -> float:
    if months is None or rate is None or rate <= 0 or months <= 0:
        return amount
    return amount / ((1 + rate) ** (months / 12.0))


def num(raw: Dict[str, Any], key: str) -> float:
    v = raw[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{key} must be a number, got {v!r}")
    return float(v)


def validate(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise InputError("input must be a JSON object")
    missing = [k for k in REQUIRED if k not in raw]
    if missing:
        raise InputError("missing required field(s): " + ", ".join(missing)
                         + " (no defaults are assumed; supply your own estimates)")
    p: Dict[str, Any] = {k: num(raw, k) for k in REQUIRED}
    for k in OPTIONAL_NUM:
        p[k] = num(raw, k) if raw.get(k) is not None else None
    if p["claimed_amount"] <= 0:
        raise InputError("claimed_amount must be greater than 0")
    for k in ("litigation_cost_a", "litigation_cost_b"):
        if p[k] < 0:
            raise InputError(f"{k} cannot be negative")
    if not 0 <= p["success_probability"] <= 1:
        raise InputError("success_probability must be between 0 and 1")
    if (p["time_to_trial_months"] is None) != (p["discount_rate_annual"] is None):
        raise InputError("time_to_trial_months and discount_rate_annual must be given together or not at all")
    if p["time_to_trial_months"] is not None and p["time_to_trial_months"] < 0:
        raise InputError("time_to_trial_months cannot be negative")
    if p["discount_rate_annual"] is not None and not 0 <= p["discount_rate_annual"] < 1:
        raise InputError("discount_rate_annual must be a fraction in [0, 1), e.g. 0.05")
    ca, cp = p["counterclaim_amount"], p["counterclaim_probability"]
    if (ca is None) != (cp is None):
        raise InputError("counterclaim_amount and counterclaim_probability must be given together")
    if ca is not None and (ca < 0 or not 0 <= cp <= 1):
        raise InputError("counterclaim_amount must be >= 0 and counterclaim_probability in [0, 1]")
    nm = raw.get("non_monetary_factors", [])
    if not isinstance(nm, list) or not all(isinstance(x, str) for x in nm):
        raise InputError("non_monetary_factors must be a list of strings")
    p["non_monetary_factors"] = nm
    p["party_a_name"] = str(raw.get("party_a_name") or "Claimant")
    p["party_b_name"] = str(raw.get("party_b_name") or "Respondent")
    p["_ignored"] = sorted(set(raw) - KNOWN)
    return p


def positions(p: Dict[str, Any], prob: float) -> Dict[str, float]:
    claimed, ca, cb = p["claimed_amount"], p["litigation_cost_a"], p["litigation_cost_b"]
    m, r = p["time_to_trial_months"], p["discount_rate_annual"]
    cc = (p["counterclaim_amount"] or 0.0) * (p["counterclaim_probability"] or 0.0)
    trial = pv(prob * claimed, m, r)
    cc_pv = pv(cc, m, r)
    ev_a = trial - cc_pv - ca
    a_min = max(0.0, ev_a)
    b_max = trial - cc_pv + cb
    return {"trial_value": trial, "counterclaim_expected": cc_pv, "ev_a": ev_a,
            "a_min": a_min, "b_max": b_max, "ev_b": -(trial - cc_pv) - cb}


def calculate(p: Dict[str, Any]) -> Dict[str, Any]:
    claimed, ca, cb = p["claimed_amount"], p["litigation_cost_a"], p["litigation_cost_b"]
    cca = p["counterclaim_amount"] or 0.0
    pos = positions(p, p["success_probability"])
    batna = {
        "party_a": {"name": p["party_a_name"],
                    "best_case_trial": claimed - ca,
                    "worst_case_trial": -ca - cca,
                    "expected_value": pos["ev_a"]},
        "party_b": {"name": p["party_b_name"],
                    "best_case_trial": -cb + cca,
                    "worst_case_trial": -(claimed + cb),
                    "expected_value": pos["ev_b"]},
    }
    exists = pos["a_min"] < pos["b_max"]
    rng = pos["b_max"] - pos["a_min"] if exists else 0.0
    zopa = {"exists": exists, "party_a_minimum": pos["a_min"], "party_b_maximum": pos["b_max"],
            "range": rng, "midpoint": (pos["a_min"] + pos["b_max"]) / 2 if exists else None,
            "gap": 0.0 if exists else pos["a_min"] - pos["b_max"]}
    scenarios: List[Dict[str, Any]] = []
    nm = p["non_monetary_factors"]
    if exists:
        lo = pos["a_min"]
        spec = [
            ("Straightforward Compromise", lo + rng / 2, "midpoint of the ZOPA",
             "Simple monetary dispute, no ongoing relationship",
             ["Lump sum on signing", "Full and final settlement", "Mutual release of all claims", "Each side bears its own costs"]),
            ("Interest-Based Solution", lo + rng / 3, "one third into the ZOPA (lower cash, offset by non-monetary terms)",
             "Ongoing relationship or non-monetary interests matter",
             ["Monetary component on signing", "Mutual release with non-disparagement", "Confidentiality of terms"]
             + ([f"Non-monetary elements: {', '.join(nm)}"] if nm else ["Non-monetary elements: none supplied; add from the interest map"])),
            ("Package Deal", lo + 2 * rng / 3, "two thirds into the ZOPA (higher total value, paid in tranches)",
             "Paying side has cash-flow limits or several issues can be traded",
             ["Tranche 1: 50% on signing (proposed split, adjust)", "Tranche 2: 50% on a schedule the parties agree",
              "Security or guarantee for the deferred tranche", "Mutual release once the final tranche clears"]
             + ([f"Non-monetary elements: {', '.join(nm)}"] if nm else [])),
        ]
        for name, amt, anchor, when, terms in spec:
            scenarios.append({"name": name, "settlement_amount": amt,
                              "percentage_of_claim": amt / claimed * 100,
                              "anchor": anchor + " (internal heuristic)",
                              "suitable_when": when, "terms": terms})
    sens = []
    for pr in PROB_GRID:
        q = positions(p, pr)
        sens.append({"probability": pr, "party_a_minimum": q["a_min"], "party_b_maximum": q["b_max"],
                     "zopa_exists": q["a_min"] < q["b_max"]})
    return {"batna_watna": batna, "zopa": zopa, "scenarios": scenarios, "sensitivity": sens}


def findings_for(p: Dict[str, Any], res: Dict[str, Any]) -> List[Dict[str, str]]:
    f: List[Dict[str, str]] = []
    z = res["zopa"]
    ca, cb, claimed = p["litigation_cost_a"], p["litigation_cost_b"], p["claimed_amount"]
    prob = p["success_probability"]
    cc = (p["counterclaim_amount"] or 0) * (p["counterclaim_probability"] or 0)
    if not z["exists"]:
        f.append({"rule": "ZOPA exists",
                  "quote": f"A minimum {money(z['party_a_minimum'])} >= B maximum {money(z['party_b_maximum'])}",
                  "fix": ("Litigation costs are the only reason to settle: enter realistic fee, expert and management-time estimates "
                          "for both sides (both are 0 now)." if ca == 0 and cb == 0 else
                          f"No overlap (gap {money(z['gap'])}). Re-test the probability and counterclaim inputs, or plan for "
                          "non-monetary trades since price alone will not close it.")})
    ev_a = res["batna_watna"]["party_a"]["expected_value"]
    if ev_a < 0:
        be = (ca + cc) / claimed
        f.append({"rule": "claim worth pursuing",
                  "quote": f"success_probability {prob:.0%}, litigation_cost_a {money(ca)}, expected value {money(ev_a)}",
                  "fix": f"At these inputs the claimant loses money by litigating; the break-even probability is {be:.1%} "
                         "(undiscounted). Either the probability or the cost estimate needs another look before any offer."})
    if prob in (0.0, 1.0):
        f.append({"rule": "probability is a real estimate",
                  "quote": f"success_probability {prob}",
                  "fix": "0 and 1 mean certainty. Use a range such as 0.15-0.85 and read the sensitivity table."})
    return f


def build(raw: Any) -> Dict[str, Any]:
    p = validate(raw)
    res = calculate(p)
    ignored = p.pop("_ignored")
    res["parameters"] = p
    res["notes"] = []
    if p["discount_rate_annual"] is None:
        res["notes"].append("No time_to_trial_months / discount_rate_annual supplied: values are NOT discounted.")
    if res["batna_watna"]["party_a"]["expected_value"] < 0:
        res["notes"].append("Claimant's expected value is negative, so A's minimum is floored at 0 (walk-away).")
    if ignored:
        res["notes"].append("Ignored unknown fields: " + ", ".join(ignored))
    res["read"] = {"fields_used": sorted(k for k, v in p.items() if v is not None and k != "non_monetary_factors") }
    res["findings"] = findings_for(p, res)
    n = len(res["findings"])
    z = res["zopa"]
    res["verdict"] = (f"PASS: ZOPA {money(z['party_a_minimum'])} to {money(z['party_b_maximum'])}" if n == 0
                      else f"FIX {n} issue{'s' if n != 1 else ''}")
    nxt = [x["fix"] for x in res["findings"]][:3]
    if not nxt:
        nxt = [f"Open near the top of the ZOPA if you pay, or near {money(z['party_b_maximum'])} if you receive; keep {money(z['midpoint'])} as the settlement anchor.",
               "Check the sensitivity table: settle only if the ZOPA survives at your pessimistic probability.",
               "Run scripts/dispute_analyzer.py on the dispute text to map interests for the non-monetary terms."]
    res["next_actions"] = nxt[:3]
    return res


def render_text(r: Dict[str, Any]) -> str:
    p, b, z = r["parameters"], r["batna_watna"], r["zopa"]
    L = [r["verdict"], "", "Inputs read"]
    L.append(f"  claimed {money(p['claimed_amount'])}; probability {p['success_probability']:.0%}; "
             f"costs A {money(p['litigation_cost_a'])} / B {money(p['litigation_cost_b'])}")
    if p["discount_rate_annual"] is not None:
        L.append(f"  discounted {p['discount_rate_annual']:.1%} a year over {p['time_to_trial_months']:g} months")
    if p["counterclaim_amount"] is not None:
        L.append(f"  counterclaim {money(p['counterclaim_amount'])} at {p['counterclaim_probability']:.0%}")
    for n in r["notes"]:
        L.append(f"  note: {n}")
    for k in ("party_a", "party_b"):
        x = b[k]
        L.append(f"\n{x['name']}: best at trial {money(x['best_case_trial'])}, worst {money(x['worst_case_trial'])}, "
                 f"expected {money(x['expected_value'])}")
    L.append("\nZOPA")
    if z["exists"]:
        L.append(f"  {money(z['party_a_minimum'])} to {money(z['party_b_maximum'])} (width {money(z['range'])}, "
                 f"midpoint {money(z['midpoint'])} = {z['midpoint'] / p['claimed_amount']:.1%} of claim)")
    else:
        L.append(f"  none: A needs at least {money(z['party_a_minimum'])}, B will pay at most {money(z['party_b_maximum'])}")
    if r["scenarios"]:
        L.append("\nScenarios (anchors are internal heuristics, not market data)")
        for i, s in enumerate(r["scenarios"], 1):
            L.append(f"  {i}. {s['name']}: {money(s['settlement_amount'])} ({s['percentage_of_claim']:.1f}% of claim); {s['anchor']}")
            L.append(f"     Suitable when: {s['suitable_when']}")
            for t in s["terms"]:
                L.append(f"       - {t}")
    L.append("\nSensitivity to success probability")
    L.append(f"  {'prob':>5} {'A min':>14} {'B max':>14}  ZOPA")
    for s in r["sensitivity"]:
        L.append(f"  {s['probability']:>5.0%} {money(s['party_a_minimum']):>14} {money(s['party_b_maximum']):>14}  {'yes' if s['zopa_exists'] else 'no'}")
    if r["findings"]:
        L.append("\nFindings")
        for i, f in enumerate(r["findings"], 1):
            L.append(f"  {i}. {f['rule']} -- {f['quote']}\n     Fix: {f['fix']}")
    L.append("\nNext actions")
    for i, n in enumerate(r["next_actions"], 1):
        L.append(f"  {i}. {n}")
    L.append("\n" + r["verdict"])
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute BATNA/WATNA, ZOPA and settlement scenarios from supplied numbers.")
    ap.add_argument("file", nargs="?", help="parameters JSON file, or - for stdin")
    ap.add_argument("--input", "-i", help="parameters JSON file (same as the positional argument)")
    ap.add_argument("--claimed", type=float, help="claimed amount")
    ap.add_argument("--litigation-cost-a", type=float, help="claimant's cost to take the case to trial")
    ap.add_argument("--litigation-cost-b", type=float, help="respondent's cost to take the case to trial")
    ap.add_argument("--probability", type=float, help="claimant's probability of winning, 0-1")
    ap.add_argument("--time-to-trial", type=float, help="months to trial (use with --discount-rate)")
    ap.add_argument("--discount-rate", type=float, help="annual discount rate as a fraction, e.g. 0.05")
    ap.add_argument("--counterclaim", type=float, help="counterclaim amount (use with --counterclaim-probability)")
    ap.add_argument("--counterclaim-probability", type=float)
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", help="also write the report to this file")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        src = args.input or args.file
        if src:
            try:
                fh = sys.stdin if src == "-" else open(src, "r", encoding="utf-8")
                with fh:
                    raw = json.load(fh)
            except FileNotFoundError:
                raise InputError(f"file not found: {src}")
            except json.JSONDecodeError as e:
                raise InputError(f"invalid JSON in {src}: {e.msg} (line {e.lineno})")
            except (UnicodeDecodeError, IsADirectoryError, PermissionError) as e:
                raise InputError(f"cannot read {src}: {e.__class__.__name__}")
        else:
            flags = {"claimed_amount": args.claimed, "litigation_cost_a": args.litigation_cost_a,
                     "litigation_cost_b": args.litigation_cost_b, "success_probability": args.probability,
                     "time_to_trial_months": args.time_to_trial, "discount_rate_annual": args.discount_rate,
                     "counterclaim_amount": args.counterclaim, "counterclaim_probability": args.counterclaim_probability}
            raw = {k: v for k, v in flags.items() if v is not None}
            if not raw:
                raise InputError("no input: give a parameters file or --claimed/--litigation-cost-a/--litigation-cost-b/--probability")
        res = build(raw)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    out = json.dumps(res, indent=2, ensure_ascii=False) if fmt == "json" else render_text(res)
    print(out)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as fh:
                fh.write(out + "\n")
        except OSError as e:
            print(f"BLOCKED: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
