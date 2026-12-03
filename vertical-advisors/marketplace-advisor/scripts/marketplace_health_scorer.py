#!/usr/bin/env python3
"""Marketplace health check: test one market unit's metrics against heuristic floors.

Usage:
    python3 marketplace_health_scorer.py metrics.json
    python3 marketplace_health_scorer.py metrics.json --format json
    python3 marketplace_health_scorer.py --input metrics.json

Input: a JSON object for ONE market unit (a city or category). Every metric is
optional; a missing one is reported as not provided and its check is skipped.
  market_unit (str), active_supply_units, active_demand_units,
  transactions_per_period, period_days, fill_rate_pct, search_to_purchase_pct,
  buyer_repeat_rate_90d_pct, supplier_retention_90d_pct, take_rate_pct,
  blended_supplier_margin_pct, gmv_per_period

Exit codes: 0 no findings, 1 findings, 2 unusable input.
All floors below are internal heuristics, not published benchmarks.
"""

import argparse
import json
import sys
from pathlib import Path

NUMERIC = [
    "active_supply_units", "active_demand_units", "transactions_per_period",
    "period_days", "fill_rate_pct", "search_to_purchase_pct",
    "buyer_repeat_rate_90d_pct", "supplier_retention_90d_pct", "take_rate_pct",
    "blended_supplier_margin_pct", "gmv_per_period",
]
PCT = {k for k in NUMERIC if k.endswith("_pct")}
POSITIVE = {"active_supply_units", "active_demand_units", "period_days"}

# (floor, heuristic) values; each is an internal rule of thumb.
FILL_FLOOR = 75.0
SEARCH_FLOOR = 5.0
REPEAT_FLOOR = 40.0
RETENTION_FLOOR = 60.0
DENSITY_FLOOR = 10.0        # transactions per supplier per 30 days
RATIO_LOW, RATIO_HIGH = 2.0, 100.0   # buyers per supplier
TAKE_MULT = 2.0             # take rate above 2x supplier margin


class InputError(Exception):
    pass


def load(path_arg):
    path = Path(path_arg)
    if not path.is_file():
        raise InputError(f"file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {path}: {exc}")
    if not isinstance(data, dict):
        raise InputError("expected a JSON object of marketplace metrics")
    vals, bad = {}, []
    for k in NUMERIC:
        if k not in data or data[k] is None:
            continue
        v = data[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            bad.append(f"{k}={v!r} is not a number")
            continue
        if k in PCT and not 0 <= v <= 100:
            bad.append(f"{k}={v} is outside 0-100")
        elif k in POSITIVE and v <= 0:
            bad.append(f"{k}={v} must be greater than 0")
        elif v < 0 and k != "blended_supplier_margin_pct":
            bad.append(f"{k}={v} must not be negative")
        else:
            vals[k] = float(v)
    if bad:
        raise InputError("; ".join(bad))
    if not vals:
        raise InputError("no recognised metrics found; expected keys such as "
                         "fill_rate_pct, take_rate_pct, active_supply_units")
    return str(data.get("market_unit") or "(unspecified)"), vals


def check(v):
    """Return (findings, skipped). Each finding: dimension, severity, value, rule, fix."""
    f, skipped = [], []

    def add(dim, sev, quote, rule, fix):
        f.append({"dimension": dim, "severity": sev, "value": quote,
                  "rule": rule, "fix": fix})

    if "fill_rate_pct" in v:
        x = v["fill_rate_pct"]
        if x < FILL_FLOOR:
            add("liquidity", 3 - (x >= 60), f"fill_rate_pct={x:g}",
                f"fill rate below {FILL_FLOOR:g}% (heuristic floor)",
                f"Find the unfilled requests in this unit and recruit supply for them; "
                f"target {FILL_FLOOR:g}%+ (needs {FILL_FLOOR - x:.1f} more points).")
    else:
        skipped.append("fill_rate_pct")
    if "search_to_purchase_pct" in v:
        x = v["search_to_purchase_pct"]
        if x < SEARCH_FLOOR:
            add("liquidity", 3 - (x >= 2), f"search_to_purchase_pct={x:g}",
                f"search-to-purchase below {SEARCH_FLOOR:g}% (heuristic floor)",
                "Check search results for no-result and mismatched queries; add "
                "supply for the top unmet queries before buying more demand.")
    else:
        skipped.append("search_to_purchase_pct")

    s, d = v.get("active_supply_units"), v.get("active_demand_units")
    if s and d:
        r = d / s
        if r < RATIO_LOW:
            add("balance", 2, f"demand/supply={r:.2f} ({d:g}/{s:g})",
                f"fewer than {RATIO_LOW:g} buyers per supplier suggests oversupply (heuristic)",
                "Pause supply recruitment in this unit and spend on demand until "
                f"buyers per supplier reaches {RATIO_LOW:g}+.")
        elif r > RATIO_HIGH:
            add("balance", 3, f"demand/supply={r:.1f} ({d:g}/{s:g})",
                f"more than {RATIO_HIGH:g} buyers per supplier suggests undersupply (heuristic)",
                "Recruit supply: at the current ratio, "
                f"{d / RATIO_HIGH - s:.0f}+ more suppliers brings it to {RATIO_HIGH:g}.")
    else:
        skipped.append("demand_per_supply (needs active_supply_units and active_demand_units)")

    if "buyer_repeat_rate_90d_pct" in v:
        x = v["buyer_repeat_rate_90d_pct"]
        if x < REPEAT_FLOOR:
            add("repeat", 2, f"buyer_repeat_rate_90d_pct={x:g}",
                f"buyer repeat below {REPEAT_FLOOR:g}% (heuristic floor)",
                "Interview ten lapsed buyers to separate unmet need from off-platform "
                "leakage; add a rebook prompt after each completed transaction.")
    else:
        skipped.append("buyer_repeat_rate_90d_pct")
    if "supplier_retention_90d_pct" in v:
        x = v["supplier_retention_90d_pct"]
        if x < RETENTION_FLOOR:
            add("repeat", 2, f"supplier_retention_90d_pct={x:g}",
                f"supplier retention below {RETENTION_FLOOR:g}% (heuristic floor)",
                "Call suppliers who left in the last 90 days; the usual causes are "
                "too few orders and a take rate that leaves no margin.")
    else:
        skipped.append("supplier_retention_90d_pct")

    t, p = v.get("transactions_per_period"), v.get("period_days")
    if t is not None and s and p:
        m = t / s * 30.0 / p
        if m < DENSITY_FLOOR:
            add("density", 2, f"{m:.1f} transactions per supplier per 30 days",
                f"below {DENSITY_FLOOR:g} per supplier per 30 days (heuristic floor)",
                "Concentrate demand on fewer suppliers (cap onboarding in this unit) "
                f"until each averages {DENSITY_FLOOR:g}+ transactions a month.")
    else:
        skipped.append("supply_density (needs transactions_per_period, active_supply_units, period_days)")

    if "take_rate_pct" in v and "blended_supplier_margin_pct" in v:
        tk, mg = v["take_rate_pct"], v["blended_supplier_margin_pct"]
        if mg <= 0:
            add("take_rate", 3, f"blended_supplier_margin_pct={mg:g}, take_rate_pct={tk:g}",
                "suppliers earn no margin after the platform's cut",
                "Cut the take rate or add fee-free value (payments, demand) before "
                "recruiting more supply; suppliers at zero margin will leave.")
        elif tk > mg * TAKE_MULT:
            add("take_rate", 2, f"take_rate_pct={tk:g} vs supplier margin {mg:g}%",
                f"take rate above {TAKE_MULT:g}x supplier margin (heuristic)",
                f"Test a take rate at or under {mg * TAKE_MULT:g}% for new suppliers, or "
                "tie the higher rate to a service suppliers will pay for.")
    else:
        skipped.append("take_rate_sustainability (needs take_rate_pct and blended_supplier_margin_pct)")
    return f, skipped


def build(market, v):
    findings, skipped = check(v)
    findings.sort(key=lambda x: -x["severity"])
    for x in findings:
        x["severity"] = {3: "high", 2: "medium", 1: "low"}[x["severity"]]
    out = {
        "market_unit": market,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue" + ("s" if len(findings) != 1 else ""),
        "read": {k: v[k] for k in NUMERIC if k in v},
        "not_provided_or_skipped": skipped,
        "findings": findings,
        "next_actions": [x["fix"] for x in findings[:3]],
        "note": "Floors are internal heuristics for one market unit, not published benchmarks.",
    }
    if "gmv_per_period" in v and v.get("transactions_per_period"):
        out["average_order_value"] = round(v["gmv_per_period"] / v["transactions_per_period"], 2)
    return out


def render(r):
    L = [f"Marketplace health: {r['market_unit']}",
         f"Read {len(r['read'])} of {len(NUMERIC)} metrics."]
    if r["not_provided_or_skipped"]:
        L.append("Not assessed: " + "; ".join(r["not_provided_or_skipped"]))
    L.append("")
    for i, x in enumerate(r["findings"], 1):
        L += [f"{i}. [{x['severity']}] {x['dimension']}: {x['value']}",
              f"   Rule: {x['rule']}", f"   Fix: {x['fix']}"]
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["note"], r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Check marketplace health metrics for one market unit.")
    ap.add_argument("metrics", nargs="?", help="Path to metrics.json")
    ap.add_argument("--input", dest="input", help="Path to metrics.json (alternative to positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    src = a.input or a.metrics
    if not src:
        print("BLOCKED: no metrics file given", file=sys.stderr)
        return 2
    try:
        market, vals = load(src)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    r = build(market, vals)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
