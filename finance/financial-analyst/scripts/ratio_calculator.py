#!/usr/bin/env python3
"""Financial Ratio Calculator.

Computes ratios from the statements you supply and flags the ones that fall
outside rule-of-thumb ranges, each with the dollar change that would fix it.
A ratio whose inputs are missing is reported as missing, never scored as 0.

Usage:
    python3 ratio_calculator.py financial_data.json
    python3 ratio_calculator.py financial_data.json --format json
    python3 ratio_calculator.py financial_data.json --category liquidity

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import sys

from fin_common import InputError, finish, load_json, money, num

# (low, high) rule-of-thumb ranges. INTERNAL HEURISTICS, not sourced industry
# benchmarks: they vary widely by sector. Pass --low/--high style overrides by
# editing this table or compare against your own peer set.
# kind "min": a value below `low` is a finding. kind "max": above `high`.
RULES = {
    "gross_margin": ("min", 0.25), "operating_margin": ("min", 0.05),
    "net_margin": ("min", 0.03), "roe": ("min", 0.08), "roa": ("min", 0.03),
    "current_ratio": ("min", 1.0), "quick_ratio": ("min", 0.8),
    "cash_ratio": ("min", 0.2), "debt_to_equity": ("max", 2.0),
    "interest_coverage": ("min", 2.0), "dscr": ("min", 1.0),
    "dso": ("max", 60.0), "asset_turnover": ("min", 0.5),
}
PCT = {"roe", "roa", "gross_margin", "operating_margin", "net_margin"}
CATEGORIES = ["profitability", "liquidity", "leverage", "efficiency", "valuation"]


def div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def compute(data):
    inc = data.get("income_statement") or {}
    bal = data.get("balance_sheet") or {}
    cfs = data.get("cash_flow") or {}
    mkt = data.get("market_data") or {}
    if not isinstance(inc, dict) or not isinstance(bal, dict):
        raise InputError("income_statement and balance_sheet must be objects")
    if not inc and not bal:
        raise InputError("need income_statement and/or balance_sheet objects")
    problems = []

    def g(obj, key, label):
        return num(obj, key, problems, label)

    rev = g(inc, "revenue", "income_statement.revenue")
    cogs = g(inc, "cost_of_goods_sold", "income_statement.cost_of_goods_sold")
    opinc = g(inc, "operating_income", "income_statement.operating_income")
    ni = g(inc, "net_income", "income_statement.net_income")
    ebitda = g(inc, "ebitda", "income_statement.ebitda")
    intexp = g(inc, "interest_expense", "income_statement.interest_expense")
    days = inc.get("period_days", 365)
    if isinstance(days, bool) or not isinstance(days, (int, float)) or days <= 0:
        raise InputError("income_statement.period_days must be a positive number")
    ta = g(bal, "total_assets", "balance_sheet.total_assets")
    ca = g(bal, "current_assets", "balance_sheet.current_assets")
    cl = g(bal, "current_liabilities", "balance_sheet.current_liabilities")
    cash = g(bal, "cash_and_equivalents", "balance_sheet.cash_and_equivalents")
    ar = g(bal, "accounts_receivable", "balance_sheet.accounts_receivable")
    inv = g(bal, "inventory", "balance_sheet.inventory")
    eq = g(bal, "total_equity", "balance_sheet.total_equity")
    debt = g(bal, "total_debt", "balance_sheet.total_debt")
    ocf = g(cfs, "operating_cash_flow", "cash_flow.operating_cash_flow")
    ds = g(cfs, "total_debt_service", "cash_flow.total_debt_service")
    price = g(mkt, "share_price", "market_data.share_price")
    shares = g(mkt, "shares_outstanding", "market_data.shares_outstanding")
    mcap = g(mkt, "market_cap", "market_data.market_cap")
    growth = g(mkt, "earnings_growth_rate", "market_data.earnings_growth_rate")
    if mcap is None and price is not None and shares is not None:
        mcap = price * shares
    gp = rev - cogs if rev is not None and cogs is not None else None
    ann = 365.0 / days
    turn_ar = div(rev, ar)
    eps = div(ni, shares)
    pe = div(price, eps) if eps and eps > 0 else None
    ev = mcap + debt - cash if None not in (mcap, debt, cash) else None
    bvps = div(eq, shares)

    def T(v):
        return v * ann if v is not None else None

    R = {
        "profitability": {
            "roe": (div(ni, eq), "Net Income / Total Equity"),
            "roa": (div(ni, ta), "Net Income / Total Assets"),
            "gross_margin": (div(gp, rev), "(Revenue - COGS) / Revenue"),
            "operating_margin": (div(opinc, rev), "Operating Income / Revenue"),
            "net_margin": (div(ni, rev), "Net Income / Revenue"),
        },
        "liquidity": {
            "current_ratio": (div(ca, cl), "Current Assets / Current Liabilities"),
            "quick_ratio": (div(ca - inv, cl) if None not in (ca, inv) else None,
                            "(Current Assets - Inventory) / Current Liabilities"),
            "cash_ratio": (div(cash, cl), "Cash / Current Liabilities"),
        },
        "leverage": {
            "debt_to_equity": (div(debt, eq) if eq and eq > 0 else None,
                               "Total Debt / Total Equity (needs positive equity)"),
            "interest_coverage": (div(opinc, intexp), "Operating Income / Interest Expense"),
            "dscr": (div(ocf, ds), "Operating Cash Flow / Total Debt Service"),
        },
        "efficiency": {
            "asset_turnover": (T(div(rev, ta)), "Annualised Revenue / Total Assets"),
            "inventory_turnover": (T(div(cogs, inv)), "Annualised COGS / Inventory"),
            "receivables_turnover": (T(turn_ar), "Annualised Revenue / Receivables"),
            "dso": (div(ar, rev) * days if div(ar, rev) is not None else None,
                    "Receivables / Revenue x period days"),
        },
        "valuation": {
            "pe_ratio": (pe, "Price / EPS (needs positive EPS)"),
            "pb_ratio": (div(price, bvps) if bvps and bvps > 0 else None, "Price / Book value per share"),
            "ps_ratio": (div(mcap, rev), "Market Cap / Revenue"),
            "ev_ebitda": (div(ev, ebitda) if ebitda and ebitda > 0 else None, "(Market Cap + Debt - Cash) / EBITDA"),
            "peg_ratio": (div(pe, growth * 100) if pe is not None and growth and growth > 0 else None,
                          "P/E / earnings growth (%)"),
        },
    }
    vals = dict(rev=rev, cogs=cogs, opinc=opinc, ni=ni, ta=ta, ca=ca, cl=cl, cash=cash,
                ar=ar, inv=inv, eq=eq, debt=debt, ocf=ocf, ds=ds, intexp=intexp, days=days)
    return R, vals, problems


def fix_for(key, v, x):
    """Return (evidence_extra, fix) with a concrete dollar/ratio target."""
    kind, bound = RULES[key]
    rev, cl, ca = x["rev"], x["cl"], x["ca"]
    if key == "gross_margin":
        need = rev * (1 - bound)
        return f"cut COGS by {money(x['cogs'] - need)} or raise price so margin reaches {bound:.0%}"
    if key == "operating_margin":
        return f"cut operating costs by {money(bound * rev - x['opinc'])} (or add that much gross profit) to reach {bound:.0%}"
    if key == "net_margin":
        return f"raise net income by {money(bound * rev - x['ni'])} to reach {bound:.0%}"
    if key == "roe":
        return f"raise net income by {money(bound * x['eq'] - x['ni'])} to reach {bound:.0%} ROE"
    if key == "roa":
        return f"raise net income by {money(bound * x['ta'] - x['ni'])} to reach {bound:.0%} ROA"
    if key == "current_ratio":
        return (f"add {money(bound * cl - ca)} of current assets, or term out "
                f"{money((bound * cl - ca) / bound)} of current liabilities, to reach {bound:.1f}")
    if key == "quick_ratio":
        gap = bound * cl - (ca - x["inv"])
        return f"add {money(gap)} of liquid assets (or cut inventory-funded payables) to reach {bound:.1f}"
    if key == "cash_ratio":
        return f"hold {money(bound * cl - x['cash'])} more cash against current liabilities to reach {bound:.1f}"
    if key == "debt_to_equity":
        return f"repay or convert {money(x['debt'] - bound * x['eq'])} of debt to reach {bound:.1f}x"
    if key == "interest_coverage":
        return (f"raise operating income by {money(bound * x['intexp'] - x['opinc'])} or cut interest expense to "
                f"{money(x['opinc'] / bound)} to reach {bound:.1f}x")
    if key == "dscr":
        return f"raise operating cash flow by {money(bound * x['ds'] - x['ocf'])} or reschedule debt service to reach {bound:.1f}x"
    if key == "dso":
        target_ar = bound * rev / x["days"]
        return f"collect or factor {money(x['ar'] - target_ar)} of receivables to bring DSO to {bound:.0f} days"
    if key == "asset_turnover":
        return f"add {money(bound * x['ta'] * x['days'] / 365 - rev)} of revenue on the same assets, or shed idle assets, to reach {bound:.1f}"
    return "review the inputs"


def sanity(x):
    out = []
    if x["ca"] is not None and x["ta"] is not None and x["ca"] > x["ta"]:
        out.append(("input-check", f"current_assets {money(x['ca'])} exceeds total_assets {money(x['ta'])}",
                    "current_assets <= total_assets",
                    "correct balance_sheet.current_assets or total_assets", 100))
    if x["cash"] is not None and x["ca"] is not None and x["cash"] > x["ca"]:
        out.append(("input-check", f"cash {money(x['cash'])} exceeds current_assets {money(x['ca'])}",
                    "cash <= current_assets", "correct cash_and_equivalents or current_assets", 100))
    if x["ni"] is not None and x["rev"] is not None and x["rev"] > 0 and x["ni"] > x["rev"]:
        out.append(("input-check", f"net_income {money(x['ni'])} exceeds revenue {money(x['rev'])}",
                    "net_income <= revenue", "check units (all values in the same currency unit)", 100))
    return out


def analyse(data, category):
    R, x, problems = compute(data)
    if not any(v is not None for cat in R.values() for v, _ in cat.values()):
        raise InputError("no ratio could be computed; missing: " + "; ".join(problems[:8]))
    cats = [category] if category else CATEGORIES
    findings = []
    for rule, ev, thr, fix, imp in sanity(x):
        findings.append({"rule": rule, "evidence": ev, "threshold": thr, "fix": fix, "impact": imp})
    for cat in cats:
        for key, (v, formula) in R[cat].items():
            if v is None or key not in RULES:
                continue
            kind, bound = RULES[key]
            if (kind == "min" and v < bound) or (kind == "max" and v > bound):
                shown = f"{v:.1%}" if key in PCT else f"{v:.2f}"
                tshow = f"{bound:.0%}" if key in PCT else f"{bound:g}"
                comp = "<" if kind == "min" else ">"
                findings.append({
                    "rule": key, "evidence": f"{key} = {shown} ({formula})",
                    "threshold": f"{'below' if kind == 'min' else 'above'} {tshow} (internal rule of thumb, sector-dependent)",
                    "fix": fix_for(key, v, x), "impact": abs(v - bound) / (abs(bound) or 1),
                })
    return R, cats, problems, findings


def main():
    p = argparse.ArgumentParser(description="Compute and flag financial ratios from statement JSON.")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (alternative to positional)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--category", choices=CATEGORIES)
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        data = load_json(path, "ratio_analysis")
        R, cats, problems, findings = analyse(data, a.category)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    computed = sum(1 for c in cats for v, _ in R[c].values() if v is not None)
    total = sum(len(R[c]) for c in cats)
    lines = ["FINANCIAL RATIOS", f"Read: {computed} of {total} ratios computed from {path}"]
    for c in cats:
        lines.append(f"\n{c.upper()}")
        for k, (v, f) in R[c].items():
            if v is None:
                s = "not computed (inputs missing or not meaningful)"
            else:
                s = f"{v:.1%}" if k in PCT else f"{v:.2f}"
            lines.append(f"  {k:<20s} {s:>10s}   {f}" if v is not None else f"  {k:<20s} {s}")
    if problems:
        lines.append("\nMISSING INPUTS: " + "; ".join(problems))
    result = {
        "read": {"computed": computed, "total": total, "missing_inputs": problems},
        "ratios": {c: {k: {"value": v, "formula": f} for k, (v, f) in R[c].items()} for c in cats},
        "assumption": "Turnover ratios are annualised from income_statement.period_days (default 365).",
    }
    return finish(result, findings, fmt, "\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
