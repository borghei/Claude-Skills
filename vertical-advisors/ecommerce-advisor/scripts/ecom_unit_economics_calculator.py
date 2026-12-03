#!/usr/bin/env python3
"""E-commerce unit economics: gross margin, contribution margin, CAC payback,
break-even repeat orders, from a JSON model of ONE channel.

Usage:
    python3 ecom_unit_economics_calculator.py model.json
    python3 ecom_unit_economics_calculator.py model.json --format json
    cat model.json | python3 ecom_unit_economics_calculator.py -

Required numeric keys (missing keys are reported, never defaulted to zero):
  average_order_value, cogs_per_unit, shipping_charged_to_customer,
  shipping_actual_cost, fulfillment_pick_pack_per_order, payment_processing_pct,
  payment_processing_fixed, return_rate_pct, return_cost_per_returned_order,
  marketing_spend_per_acquired_customer, repeat_orders_in_first_year
Optional: channel (text), units_per_order (default 1, stated in output).

Exit codes: 0 economics clear the bars, 1 findings, 2 unusable input.

Modelling assumptions (stated in output): a returned order loses its COGS and
the reverse-logistics cost (goods not resold); payment fee applies to
AOV + shipping charged; repeat orders are evenly spaced over 12 months.
"""
import argparse
import json
import math
import sys

REQUIRED = [
    "average_order_value", "cogs_per_unit", "shipping_charged_to_customer",
    "shipping_actual_cost", "fulfillment_pick_pack_per_order",
    "payment_processing_pct", "payment_processing_fixed", "return_rate_pct",
    "return_cost_per_returned_order", "marketing_spend_per_acquired_customer",
    "repeat_orders_in_first_year",
]
PAYBACK_BAR_MONTHS = 6    # heuristic bar used by this skill, not an external benchmark
PAYBACK_LIMIT_MONTHS = 12  # first-year break-even


class InputError(Exception):
    pass


def load(src):
    try:
        text = sys.stdin.read() if src == "-" else open(src, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {src}: {exc}")
    if not text.strip():
        raise InputError("input is empty")
    try:
        model = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON: {exc}")
    if not isinstance(model, dict):
        raise InputError("model must be a JSON object")
    missing, bad, vals = [], [], {}
    for k in REQUIRED:
        if k not in model or model[k] is None:
            missing.append(k)
            continue
        v = model[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            bad.append(f"{k}={v!r}")
        else:
            vals[k] = float(v)
    if missing:
        raise InputError("missing required field(s): " + ", ".join(missing))
    if bad:
        raise InputError("non-numeric or negative value(s): " + ", ".join(bad))
    u = model.get("units_per_order", 1)
    if isinstance(u, bool) or not isinstance(u, (int, float)) or not math.isfinite(u) or u <= 0:
        raise InputError(f"units_per_order must be > 0, got {u!r}")
    vals["units_per_order"] = float(u)
    vals["units_assumed"] = "units_per_order" not in model
    if vals["average_order_value"] <= 0:
        raise InputError("average_order_value must be > 0")
    if vals["payment_processing_pct"] >= 100 or vals["return_rate_pct"] > 100:
        raise InputError("percentages out of range")
    vals["channel"] = str(model.get("channel", "(unspecified)"))
    return vals


def contribution(v, aov):
    rev = aov + v["shipping_charged_to_customer"]
    p = v["payment_processing_pct"] / 100
    cogs = v["cogs_per_unit"] * v["units_per_order"]
    var = cogs + v["shipping_actual_cost"] + v["fulfillment_pick_pack_per_order"] + p * rev + v["payment_processing_fixed"]
    ret = v["return_rate_pct"] / 100 * (cogs + v["return_cost_per_returned_order"])
    return rev, cogs, var, ret, rev - var - ret


def calculate(v):
    rev, cogs, var, ret, contrib = contribution(v, v["average_order_value"])
    p = v["payment_processing_pct"] / 100
    fees = p * rev + v["payment_processing_fixed"]
    gm = rev - cogs - fees
    cac = v["marketing_spend_per_acquired_customer"]
    orders = 1 + v["repeat_orders_in_first_year"]
    payback_orders = cac / contrib if contrib > 0 else None
    payback_months = payback_orders / orders * 12 if payback_orders is not None else None
    be_extra = max(0.0, (cac - contrib) / contrib) if contrib > 0 else None
    r = lambda x, n=2: None if x is None else round(x, n)
    return {
        "channel": v["channel"],
        "units_per_order": v["units_per_order"],
        "units_per_order_assumed": v["units_assumed"],
        "revenue_per_order": r(rev), "variable_costs_per_order": r(var),
        "expected_return_cost_per_order": r(ret),
        "gross_margin_per_order": r(gm), "gross_margin_pct": r(gm / rev * 100, 1),
        "contribution_per_order_pre_cac": r(contrib),
        "contribution_margin_pct": r(contrib / rev * 100, 1),
        "cac": r(cac), "orders_per_customer_year_one": r(orders),
        "contribution_per_customer_year_one": r(contrib * orders),
        "profit_per_customer_year_one": r(contrib * orders - cac),
        "cac_payback_orders": r(payback_orders), "cac_payback_months": r(payback_months, 1),
        "break_even_extra_repeat_orders_required": r(be_extra),
    }


def findings(v, res):
    out = []
    contrib = res["contribution_per_order_pre_cac"]
    cac = v["marketing_spend_per_acquired_customer"]
    orders = 1 + v["repeat_orders_in_first_year"]
    aov = v["average_order_value"]
    fixed_costs = lambda: contribution(v, 0)[4]  # contribution at AOV 0 (linear in aov)
    slope = 1 - v["payment_processing_pct"] / 100

    def aov_for(target):
        return (target - fixed_costs()) / slope

    if contrib <= 0:
        need = aov_for(0.01)
        out.append({
            "rule": "contribution margin must be positive (before CAC)",
            "input": f"average_order_value={aov}, contribution per order={'-' if contrib<0 else ''}${abs(contrib):.2f}",
            "threshold": "> $0 per order",
            "fix": f"Raise average_order_value to at least ${need:.2f} (all other inputs unchanged), or cut variable costs by ${-contrib:.2f} per order; otherwise stop selling at this price.",
        })
    else:
        months = res["cac_payback_months"]
        if months > PAYBACK_LIMIT_MONTHS:
            out.append({
                "rule": "CAC must be recovered within year one",
                "input": f"marketing_spend_per_acquired_customer={cac}, payback {months} months at {orders:.1f} orders/year",
                "threshold": f"<= {PAYBACK_LIMIT_MONTHS} months (year-one break-even)",
                "fix": f"Cut CAC to ${int(contrib * orders * 100) / 100:.2f} or less, or lift repeat orders to {cac / contrib - 1:.2f} or more in year one.",
            })
        elif months > PAYBACK_BAR_MONTHS:
            out.append({
                "rule": "CAC payback bar (heuristic used by this skill, not an external benchmark)",
                "input": f"marketing_spend_per_acquired_customer={cac}, payback {months} months",
                "threshold": f"<= {PAYBACK_BAR_MONTHS} months",
                "fix": f"Cut CAC to ${contrib * orders * PAYBACK_BAR_MONTHS / 12:.2f} or less, or raise contribution per order to ${cac / orders / (PAYBACK_BAR_MONTHS / 12):.2f}.",
            })
    return out[:3]


def render(res, fnd, v):
    L = [f"Unit economics: {res['channel']}"]
    L.append(f"Read 11 required fields; units_per_order = {res['units_per_order']:g}" +
             (" (not supplied, assumed 1)" if res["units_per_order_assumed"] else ""))
    L.append("Assumptions: returned goods are written off (COGS + reverse logistics); repeat orders evenly spaced over 12 months.")
    L.append("")
    for k in ("revenue_per_order", "variable_costs_per_order", "expected_return_cost_per_order",
              "gross_margin_per_order", "gross_margin_pct", "contribution_per_order_pre_cac",
              "contribution_margin_pct", "cac", "orders_per_customer_year_one",
              "contribution_per_customer_year_one", "profit_per_customer_year_one",
              "cac_payback_orders", "cac_payback_months", "break_even_extra_repeat_orders_required"):
        L.append(f"  {k:<42} {res[k] if res[k] is not None else 'n/a (never recovered)'}")
    L.append("")
    if fnd:
        for i, f in enumerate(fnd, 1):
            L += [f"{i}. {f['rule']}", f"   input: {f['input']}", f"   threshold: {f['threshold']}", f"   fix: {f['fix']}"]
        L.append(f"FIX {len(fnd)} issue(s)")
    else:
        L.append("PASS: contribution positive and CAC recovered within the payback bar")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Calculate ecommerce unit economics for one channel from a JSON model.")
    ap.add_argument("input", nargs="?", help="model JSON file, or - for stdin")
    ap.add_argument("--input", dest="input_opt", help="model JSON file (alternative to positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    src = a.input_opt or a.input
    if not src:
        print("BLOCKED: no input given (pass a model JSON file)", file=sys.stderr)
        return 2
    try:
        v = load(src)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    res = calculate(v)
    fnd = findings(v, res)
    if a.json or a.format == "json":
        print(json.dumps({"verdict": "FIX" if fnd else "PASS", "result": res, "findings": fnd}, indent=2))
    else:
        print(render(res, fnd, v))
    return 1 if fnd else 0


if __name__ == "__main__":
    sys.exit(main())
