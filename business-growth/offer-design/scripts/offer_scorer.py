#!/usr/bin/env python3
"""
offer_scorer.py — Score an offer before it goes in front of buyers: its
perceived value, whether every buyer obstacle is answered, whether each
component earns its place, whether the guarantee is affordable, and whether the
urgency is real.

The offer is described as the buyer's obstacles on the way to the result they
want, and the components that remove them. Each component has a value to the
buyer and a cost to deliver. The tool reports:

  value score   0-100 from four drivers: size of the outcome, the buyer's
                belief they will get it, time to the result, effort asked
                score = 100 * (outcome/10 * belief/10) * (1 - 0.6 * friction)
                friction = mean(time penalty, effort/10);
                time penalty = log(1 + days) / log(366), capped at 1
  stack ratio   total buyer value of all components / price
  coverage      share of listed obstacles answered by at least one component
  efficiency    buyer value / delivery cost per component
  contribution  price - core cost - component costs - expected guarantee cost

  earned belief  belief is capped at 7 until the offer lists 2+ proof items,
                so an unproven 9 cannot inflate the value score
                (reported as drivers_used.belief and a finding)

Stdlib only. Deterministic. Text (default) or JSON output (--json is an alias).

Usage:
    python3 offer_scorer.py --input offer.json
    python3 offer_scorer.py --input offer.json --format json

Exit codes: 0 no fail finding, 1 at least one fail finding, 2 unusable input
(one-line message on stderr, never a traceback).

Input schema (see assets/sample_offer.json):
{
  "offer_name": str, "currency": str, "price": float, "core_unit_cost": float,
  "drivers": {"outcome": 1-10, "belief": 1-10, "days_to_result": int, "effort": 1-10},
  "proof": [str],
  "obstacles": [{"id": str, "text": str}],
  "components": [{"name": str, "kind": "core"|"bonus", "solves": [obstacle ids],
                  "buyer_value": float, "delivery_cost": float}],
  "guarantee": {"type": "none"|"conditional"|"unconditional"|"outcome",
                "terms": str, "expected_claim_rate": 0-1},
  "urgency": {"type": "none"|"deadline"|"capacity"|"cohort"|"seasonal",
              "reason": str, "verifiable": bool},
  "headline": str
}
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

GUARANTEES = ("none", "conditional", "unconditional", "outcome")
URGENCY = ("none", "deadline", "capacity", "cohort", "seasonal")
STACK_TARGET = 3.0          # buyers should see at least 3x the price in value
EFFICIENCY_TRIM = 3.0       # a component worth under 3x its cost is a trim candidate
COVERAGE_FAIL = 0.6
MARGIN_WARN = 0.20
HEADLINE_MAX_WORDS = 12
UNPROVEN_BELIEF_CAP = 7.0   # heuristic: belief above 7 needs 2+ proof items


class InputError(ValueError):
    """Raised when the offer file is structurally unusable."""


MAX_NUMBER = 1e12
KINDS = ("core", "bonus")


def _num(value: Any, label: str, low: float = 0.0, high: float = MAX_NUMBER) -> float:
    """Validate a finite number in [low, high]; bools, NaN and Infinity are rejected."""
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not low <= value <= high):
        raise InputError(f"{label} must be a finite number from {low:g} to {high:g}")
    return float(value)


def _score(value: Any, name: str) -> float:
    """Validate a 1-10 driver score."""
    return _num(value, f"drivers.{name}", 1, 10)


def _text(value: Any, label: str, required: bool = False) -> str:
    """Validate a string field; null and other types are rejected."""
    if not isinstance(value, str):
        raise InputError(f"{label} must be a string")
    if required and not value.strip():
        raise InputError(f"{label} must not be empty")
    return value


def _reject_constant(name: str) -> Any:
    raise InputError(f"input contains the non-standard JSON number {name}; use a finite number")


def load(offer: Any) -> dict[str, Any]:
    """Validate the offer and return it with normalised fields."""
    if not isinstance(offer, dict):
        raise InputError("offer must be a JSON object")
    for key in ("offer_name", "currency", "headline"):
        if key in offer:
            _text(offer[key], key)
    offer["price"] = _num(offer.get("price"), "price")
    offer["core_unit_cost"] = _num(offer.get("core_unit_cost"), "core_unit_cost")
    if offer["price"] == 0:
        raise InputError("price must be above zero")
    d = offer.get("drivers")
    if not isinstance(d, dict):
        raise InputError("drivers block is required")
    days = _num(d.get("days_to_result"), "drivers.days_to_result")
    offer["drivers"] = {"outcome": _score(d.get("outcome"), "outcome"),
                        "belief": _score(d.get("belief"), "belief"),
                        "effort": _score(d.get("effort"), "effort"), "days_to_result": days}
    obstacles = offer.get("obstacles")
    if not isinstance(obstacles, list) or not all(isinstance(o, dict) and "id" in o for o in obstacles):
        raise InputError("obstacles must be a list of {id, text}")
    seen: set[str] = set()
    for i, ob in enumerate(obstacles):
        oid = _text(ob["id"], f"obstacles[{i}].id", True)
        if oid in seen:
            raise InputError(f"obstacle id {oid!r} is used twice; ids must be unique")
        seen.add(oid)
        if not _text(ob.get("text", ""), f"obstacles[{i}].text").strip():
            raise InputError(f"obstacle {oid} needs text in the buyer's words")
    comps = offer.get("components")
    if not isinstance(comps, list) or not comps:
        raise InputError("components must be a non-empty list")
    for i, c in enumerate(comps):
        if not isinstance(c, dict) or "name" not in c:
            raise InputError(f"components[{i}] needs a name")
        _text(c["name"], f"components[{i}].name", True)
        if c.get("kind", "core") not in KINDS:
            raise InputError(f"components[{i}].kind must be one of {KINDS}")
        for key in ("buyer_value", "delivery_cost"):
            c[key] = _num(c.get(key), f"components[{i}].{key}")
        sol = c.get("solves", [])
        if not isinstance(sol, list) or not all(isinstance(x, str) for x in sol):
            raise InputError(f"components[{i}].solves must be a list of obstacle id strings")
    if "guarantee" not in offer:
        raise InputError('guarantee is required; use {"type": "none"} if there is none')
    g = offer["guarantee"]
    if not isinstance(g, dict):
        raise InputError('guarantee must be an object such as {"type": "none"}')
    if g.get("type") not in GUARANTEES:
        raise InputError(f"guarantee.type must be one of {GUARANTEES}")
    if "terms" in g:
        _text(g["terms"], "guarantee.terms")
    if "expected_claim_rate" in g:
        _num(g["expected_claim_rate"], "guarantee.expected_claim_rate", 0, 1)
    if "urgency" not in offer:
        raise InputError('urgency is required; use {"type": "none"} if there is none')
    u = offer["urgency"]
    if not isinstance(u, dict):
        raise InputError('urgency must be an object such as {"type": "none"}')
    if u.get("type") not in URGENCY:
        raise InputError(f"urgency.type must be one of {URGENCY}")
    if "reason" in u:
        _text(u["reason"], "urgency.reason")
    if "verifiable" in u and not isinstance(u["verifiable"], bool):
        raise InputError("urgency.verifiable must be true or false")
    proof = offer.get("proof", [])
    if not isinstance(proof, list) or not all(isinstance(p, str) for p in proof):
        raise InputError("proof must be a list of strings")
    offer["proof"] = [p for p in proof if p.strip()]
    return offer


def value_score(d: dict[str, float]) -> float:
    """Combine the four drivers into a 0-100 perceived value score."""
    time_penalty = min(1.0, math.log1p(d["days_to_result"]) / math.log(366))
    friction = (time_penalty + d["effort"] / 10) / 2
    return round(100 * (d["outcome"] / 10) * (d["belief"] / 10) * (1 - 0.6 * friction), 1)


def analyse(o: dict[str, Any]) -> dict[str, Any]:
    """Score the offer and collect findings."""
    findings: list[dict[str, str]] = []

    def add(sev: str, msg: str) -> None:
        findings.append({"severity": sev, "message": msg})

    price, comps = float(o["price"]), o["components"]
    ids = {ob["id"] for ob in o["obstacles"]}
    solved = {s for c in comps for s in c.get("solves", []) if s in ids}
    unknown = sorted({s for c in comps for s in c.get("solves", [])} - ids)
    coverage = len(solved) / len(ids) if ids else 0.0
    stack_value = sum(c["buyer_value"] for c in comps)
    ratio = stack_value / price
    rows = []
    for c in comps:
        eff = c["buyer_value"] / c["delivery_cost"] if c["delivery_cost"] else math.inf
        rows.append({"name": c["name"], "kind": c.get("kind", "core"),
                     "solves": c.get("solves", []), "buyer_value": c["buyer_value"],
                     "delivery_cost": c["delivery_cost"],
                     "efficiency": None if math.isinf(eff) else round(eff, 1)})
        if not c.get("solves"):
            add("warn", f"'{c['name']}' answers no listed obstacle; filler lowers perceived value. "
                        f"Fix: tie it to an obstacle id or drop it (saves {c['delivery_cost']:,.2f} per sale)")
        if eff < EFFICIENCY_TRIM:
            need = c["delivery_cost"] * EFFICIENCY_TRIM
            add("warn", f"'{c['name']}' returns {eff:.1f}x its cost in buyer value. "
                        f"Fix: trim it, cut its cost below {c['buyer_value'] / EFFICIENCY_TRIM:,.2f}, "
                        f"or show buyers a value of {need:,.0f}+")
    g, u = o["guarantee"], o["urgency"]
    delivery = float(o["core_unit_cost"]) + sum(c["delivery_cost"] for c in comps)
    claim_cost = price * float(g.get("expected_claim_rate", 0)) if g["type"] != "none" else 0.0
    contribution = price - delivery - claim_cost
    margin = contribution / price

    if g["type"] != "none" and "expected_claim_rate" not in g:
        add("fail", "guarantee has no expected_claim_rate, so its cost cannot be priced. "
                    "Fix: enter refund history or a reasoned estimate (0-1)")
    if not ids:
        add("fail", "no buyer obstacles listed; an offer is built from the obstacles it removes. "
                    "Fix: list what buyers say stops them, in their words")
    elif coverage < COVERAGE_FAIL:
        add("fail", f"only {coverage:.0%} of buyer obstacles are answered "
                    f"({len(solved)} of {len(ids)}). Fix: add a component for each obstacle below")
    for ob in o["obstacles"]:
        if ob["id"] not in solved:
            add("warn", f"obstacle {ob['id']} unanswered: \"{ob.get('text', '')}\". "
                        f"Fix: add a component with solves: [\"{ob['id']}\"]")
    if unknown:
        add("warn", f"components refer to unknown obstacle ids {unknown}")
    if ratio < 1:
        add("fail", f"stack value {stack_value:,.0f} is below the price {price:,.0f}. "
                    f"Fix: add {price - stack_value:,.0f}+ of obstacle-removing value or cut the price")
    elif ratio < STACK_TARGET:
        add("warn", f"stack value is {ratio:.1f}x price. Fix: add {STACK_TARGET * price - stack_value:,.0f} "
                    f"of obstacle-removing value to reach {STACK_TARGET:.0f}x")
    claim_rate = float(g.get("expected_claim_rate", 0)) if g["type"] != "none" else 0.0
    if contribution <= 0:
        be_price = delivery / (1 - claim_rate) if claim_rate < 1 else float("inf")
        fix = (f"raise the price to at least {be_price:,.2f} or cut delivery cost"
               if be_price != float("inf") else "lower the claim rate or drop the guarantee")
        add("fail", f"each sale loses {abs(contribution):,.2f} after delivery and expected guarantee claims. "
                    f"Fix: {fix}")
    elif margin < MARGIN_WARN:
        add("warn", f"contribution after guarantee is {margin:.0%} of price "
                    f"(floor {MARGIN_WARN:.0%}). Fix: reach {price * MARGIN_WARN:,.2f} per sale")
    if g["type"] == "none" and o["drivers"]["belief"] < 7:
        add("warn", f"belief is {o['drivers']['belief']:g} and there is no guarantee. "
                    "Fix: add a conditional guarantee with written terms")
    if g["type"] != "none" and not str(g.get("terms", "")).strip():
        add("fail", f"{g['type']} guarantee has no written terms. Fix: state the window, the condition and how to claim")
    if u["type"] != "none":
        if not str(u.get("reason", "")).strip():
            add("fail", f"{u['type']} urgency has no stated reason. Fix: state the real constraint (date, seat count)")
        if not u.get("verifiable"):
            add("fail", f"{u['type']} urgency \"{str(u.get('reason', ''))[:60]}\" is not verifiable. "
                        "Fix: tie it to a published date or seat cap, or remove it")
    drv = dict(o["drivers"])
    if drv["belief"] > UNPROVEN_BELIEF_CAP and len(o["proof"]) < 2:
        add("warn", f"belief scored {drv['belief']:g} with {len(o['proof'])} proof item(s); counted as "
                    f"{UNPROVEN_BELIEF_CAP:g} in the value score. Fix: add {2 - len(o['proof'])} proof item(s) "
                    "(results, demos, credentials)")
        drv["belief"] = UNPROVEN_BELIEF_CAP
    words = len(str(o.get("headline", "")).split())
    if words == 0:
        add("warn", "no headline; name the offer by the outcome it delivers")
    elif words > HEADLINE_MAX_WORDS:
        head = str(o["headline"]).split()
        add("warn", f"headline is {words} words: \"{' '.join(head[:8])}...\". Fix: cut to "
                    f"{HEADLINE_MAX_WORDS} words or fewer, outcome first")

    weakest = min(("outcome", "belief"), key=lambda k: drv[k])
    if o["drivers"]["effort"] >= 7 or o["drivers"]["days_to_result"] > 90:
        lever = "cut effort or time to first result"
    else:
        lever = f"raise {weakest}"
    return {
        "offer_name": o.get("offer_name", "unnamed"), "currency": o.get("currency", ""),
        "price": price, "value_score": value_score(drv), "drivers_used": drv, "best_lever": lever,
        "stack_value": round(stack_value, 2), "stack_ratio": round(ratio, 2),
        "obstacle_coverage": round(coverage, 3), "components": rows,
        "delivery_cost": round(delivery, 2), "expected_guarantee_cost": round(claim_cost, 2),
        "contribution": round(contribution, 2) + 0.0, "contribution_margin": round(margin, 3),
        "contribution_margin_note": "after delivery cost and expected guarantee claims",
        "findings": findings, "fail_count": sum(1 for f in findings if f["severity"] == "fail"),
    }


def render_text(r: dict[str, Any]) -> str:
    """Render the scorecard for a person."""
    cur = r["currency"]
    lines = [f"Offer scorecard — {r['offer_name']}",
             f"Value score: {r['value_score']}/100   best lever: {r['best_lever']}",
             f"Price {r['price']:,.2f} {cur}   stack value {r['stack_value']:,.0f} "
             f"({r['stack_ratio']:.1f}x)   obstacle coverage {r['obstacle_coverage']:.0%}",
             f"Delivery cost {r['delivery_cost']:,.2f}   expected guarantee cost "
             f"{r['expected_guarantee_cost']:,.2f}   contribution {r['contribution']:,.2f} "
             f"({r['contribution_margin']:.0%})", "",
             f"  {'COMPONENT':<34} {'KIND':<6} {'VALUE':>8} {'COST':>8} {'EFF':>6}  SOLVES"]
    for c in r["components"]:
        eff = "inf" if c["efficiency"] is None else f"{c['efficiency']:.1f}x"
        lines.append(f"  {c['name'][:34]:<34} {c['kind']:<6} {c['buyer_value']:>8,.0f} "
                     f"{c['delivery_cost']:>8,.2f} {eff:>6}  {','.join(c['solves']) or '-'}")
    lines += ["", f"Findings: {r['fail_count']} fail, {len(r['findings']) - r['fail_count']} warn"]
    lines += [f"  [{f['severity'].upper():4}] {f['message']}" for f in r["findings"]]
    return "\n".join(lines)


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Score an offer's value, obstacle coverage, guarantee cost and urgency.",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    parser.add_argument("--input", required=True, help="Offer JSON file")
    parser.add_argument("--json", dest="format", action="store_const", const="json",
                        help="Alias for --format json")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    args = parser.parse_args()
    try:
        offer = json.loads(Path(args.input).read_text(encoding="utf-8"),
                           parse_constant=_reject_constant)
        report = analyse(load(offer))
    except OSError as exc:
        print(f"error: cannot read input: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: input is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as exc:
        print(f"error: input is not UTF-8 text: {exc}", file=sys.stderr)
        return 2
    except (InputError, KeyError, TypeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.format == "json" else render_text(report))
    return 1 if report["fail_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
