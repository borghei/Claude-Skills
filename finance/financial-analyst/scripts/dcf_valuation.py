#!/usr/bin/env python3
"""DCF Valuation.

Enterprise and equity value from YOUR assumptions: CAPM-based WACC, projected
free cash flow, perpetuity-growth and/or exit-multiple terminal value, and a
WACC x terminal-growth sensitivity grid. No assumption is defaulted: a missing
one is reported and the dependent step is skipped (exit 2 if nothing is left).

Usage:
    python3 dcf_valuation.py valuation_data.json
    python3 dcf_valuation.py valuation_data.json --format json
    python3 dcf_valuation.py valuation_data.json --projection-years 3

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import sys

from fin_common import InputError, finish, load_json, money, num


def load_model(data, years_override):
    hist = data.get("historical")
    asm = data.get("assumptions")
    if not isinstance(hist, dict) or not isinstance(asm, dict):
        raise InputError("need 'historical' and 'assumptions' objects")
    rev = hist.get("revenue")
    if not isinstance(rev, list) or not rev or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in rev):
        raise InputError("historical.revenue must be a non-empty list of numbers")
    if rev[-1] <= 0:
        raise InputError("last historical revenue must be positive")
    miss = []
    net_debt = num(hist, "net_debt", miss, "historical.net_debt")
    shares = num(hist, "shares_outstanding", miss, "historical.shares_outstanding")
    years = years_override if years_override is not None else asm.get("projection_years")
    if not isinstance(years, int) or isinstance(years, bool) or years < 1:
        miss.append("assumptions.projection_years: missing or not a positive integer")
    w = asm.get("wacc_inputs")
    if not isinstance(w, dict):
        miss.append("assumptions.wacc_inputs: missing")
        w = {}
    rf = num(w, "risk_free_rate", miss, "wacc_inputs.risk_free_rate")
    erp = num(w, "equity_risk_premium", miss, "wacc_inputs.equity_risk_premium")
    beta = num(w, "beta", miss, "wacc_inputs.beta")
    kd = num(w, "cost_of_debt", miss, "wacc_inputs.cost_of_debt")
    tax = num(w, "tax_rate", miss, "wacc_inputs.tax_rate")
    wd = num(w, "debt_weight", miss, "wacc_inputs.debt_weight")
    we = num(w, "equity_weight", miss, "wacc_inputs.equity_weight")
    gr = asm.get("revenue_growth_rates")
    fm = asm.get("fcf_margins")
    if isinstance(years, int) and years >= 1:
        for name, lst in (("revenue_growth_rates", gr), ("fcf_margins", fm)):
            ok = isinstance(lst, list) and len(lst) >= years and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in lst[:years])
            if not ok:
                miss.append(f"assumptions.{name}: need {years} numbers (one per projection year)")
    tg = num(asm, "terminal_growth_rate", [], None)
    em = num(asm, "terminal_ebitda_margin", [], None)
    xm = num(asm, "exit_ev_ebitda_multiple", [], None)
    if miss:
        raise InputError("missing or invalid inputs: " + "; ".join(miss))
    if shares <= 0:
        raise InputError("historical.shares_outstanding must be positive")
    if abs(wd + we - 1) > 1e-6:
        raise InputError(f"debt_weight + equity_weight = {wd + we:g}, must equal 1")
    if tg is None and (em is None or xm is None):
        raise InputError("need terminal_growth_rate and/or both terminal_ebitda_margin and exit_ev_ebitda_multiple")
    return dict(hist=hist, rev=[float(v) for v in rev], net_debt=net_debt, shares=shares, years=years,
                rf=rf, erp=erp, beta=beta, kd=kd, tax=tax, wd=wd, we=we,
                gr=gr[:years], fm=fm[:years], tg=tg, em=em, xm=xm)


def ev_grid(m, fcf, wacc_list, g_list):
    ev, px = [], []
    for w in wacc_list:
        er, pr = [], []
        for g in g_list:
            if w <= g:
                er.append(None)
                pr.append(None)
                continue
            pv = sum(f / (1 + w) ** (i + 1) for i, f in enumerate(fcf))
            tv = fcf[-1] * (1 + g) / (w - g) / (1 + w) ** m["years"]
            er.append(round(pv + tv, 2))
            pr.append(round((pv + tv - m["net_debt"]) / m["shares"], 2))
        ev.append(er)
        px.append(pr)
    return ev, px


def run(m):
    coe = m["rf"] + m["beta"] * m["erp"]
    wacc = m["we"] * coe + m["wd"] * m["kd"] * (1 - m["tax"])
    r, rev_p, fcf = m["rev"][-1], [], []
    for g, mg in zip(m["gr"], m["fm"]):
        r *= 1 + g
        rev_p.append(r)
        fcf.append(r * mg)
    n = m["years"]
    pv_fcf = sum(f / (1 + wacc) ** (i + 1) for i, f in enumerate(fcf))
    disc = (1 + wacc) ** n
    out = {"wacc": wacc, "cost_of_equity": coe, "projected_revenue": rev_p, "projected_fcf": fcf,
           "pv_of_projected_fcf": pv_fcf, "methods": {}}
    notes = []
    if m["tg"] is not None:
        if wacc > m["tg"]:
            tv = fcf[-1] * (1 + m["tg"]) / (wacc - m["tg"])
            out["methods"]["perpetuity_growth"] = _method(tv, pv_fcf, disc, m)
        else:
            notes.append("perpetuity-growth method skipped: WACC <= terminal growth")
    if m["em"] is not None and m["xm"] is not None:
        tv = rev_p[-1] * m["em"] * m["xm"]
        out["methods"]["exit_multiple"] = _method(tv, pv_fcf, disc, m)
    out["notes"] = notes
    base = [wacc + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
    if m["tg"] is not None:
        gl = [m["tg"] + d for d in (-0.01, -0.005, 0, 0.005, 0.01)]
        out["sensitivity"] = {"wacc_values": base, "growth_values": gl}
        out["sensitivity"]["enterprise_value_table"], out["sensitivity"]["share_price_table"] = ev_grid(m, fcf, base, gl)
    return out


def _method(tv, pv_fcf, disc, m):
    pv_tv = tv / disc
    ev = pv_fcf + pv_tv
    eq = ev - m["net_debt"]
    return {"terminal_value": tv, "pv_terminal_value": pv_tv, "enterprise_value": ev,
            "equity_value": eq, "value_per_share": eq / m["shares"], "terminal_share_of_ev": pv_tv / ev if ev else None}


def check(m, res):
    F = []
    wacc, tg = res["wacc"], m["tg"]
    if tg is not None and wacc <= tg:
        F.append({"rule": "wacc-above-growth", "evidence": f"WACC {wacc:.2%} <= terminal growth {tg:.2%}",
                  "threshold": "WACC must exceed terminal growth for a perpetuity value",
                  "fix": f"set terminal_growth_rate below {wacc - 0.01:.2%} (WACC minus 1 point) or raise WACC inputs", "impact": 100})
    if tg is not None and tg > m["rf"]:
        F.append({"rule": "terminal-growth-vs-risk-free",
                  "evidence": f"terminal growth {tg:.2%} > risk-free rate {m['rf']:.2%}",
                  "threshold": "growth above the risk-free rate (a nominal-GDP proxy) implies the firm outgrows the economy forever (heuristic)",
                  "fix": f"set terminal_growth_rate to at most {m['rf']:.2%}", "impact": 60})
    for name, mt in res["methods"].items():
        s = mt["terminal_share_of_ev"]
        if s is not None and s > 0.75:
            alt = ""
            sens = res.get("sensitivity")
            if sens and name == "perpetuity_growth":
                alt = f"; at g {sens['growth_values'][0]:.2%} and WACC {sens['wacc_values'][2]:.2%} per-share value is ${sens['share_price_table'][2][0]:,.2f} vs ${mt['value_per_share']:,.2f}"
            F.append({"rule": "terminal-value-dominates",
                      "evidence": f"{name}: terminal value is {s:.0%} of enterprise value (EV {money(mt['enterprise_value'])}){alt}",
                      "threshold": "terminal share above 75% (internal heuristic)",
                      "fix": "extend projection_years with explicit growth/margin fade, and quote the value as the sensitivity range, not a point",
                      "impact": 40 + s * 10})
    pm = res["methods"]
    if "perpetuity_growth" in pm and "exit_multiple" in pm:
        a, b = pm["perpetuity_growth"]["enterprise_value"], pm["exit_multiple"]["enterprise_value"]
        gap = abs(a - b) / max(a, b) if max(a, b) > 0 else 0
        if gap > 0.25:
            implied = pm["perpetuity_growth"]["terminal_value"] / (res["projected_revenue"][-1] * m["em"])
            F.append({"rule": "methods-disagree",
                      "evidence": f"perpetuity EV {money(a)} vs exit-multiple EV {money(b)} ({gap:.0%} apart)",
                      "threshold": "gap above 25% (internal heuristic)",
                      "fix": f"perpetuity growth implies an exit multiple of {implied:.1f}x EBITDA; set exit_ev_ebitda_multiple near that or revisit terminal_growth_rate",
                      "impact": 50 + gap * 10})
    ni, rv = m["hist"].get("net_income"), m["rev"]
    if isinstance(ni, list) and ni and len(ni) == len(rv) and rv[-1] > 0:
        hist_margin = ni[-1] / rv[-1]
        top = max(m["fm"])
        if top - hist_margin > 0.05:
            F.append({"rule": "fcf-margin-above-history",
                      "evidence": f"projected FCF margin peaks at {top:.0%}; last historical net margin is {hist_margin:.1%}",
                      "threshold": "more than 5 points above last net margin (internal heuristic)",
                      "fix": f"cap fcf_margins near {hist_margin + 0.05:.0%} unless you can name the cost line that falls", "impact": 45})
    if len(rv) >= 2 and rv[0] > 0:
        cagr = (rv[-1] / rv[0]) ** (1 / (len(rv) - 1)) - 1
        if max(m["gr"]) - cagr > 0.05:
            F.append({"rule": "growth-above-history",
                      "evidence": f"year-1..n growth peaks at {max(m['gr']):.0%}; historical revenue CAGR is {cagr:.1%}",
                      "threshold": "more than 5 points above historical CAGR (internal heuristic)",
                      "fix": f"start revenue_growth_rates near {cagr:.1%} and justify any step up", "impact": 45})
    return F


def render(m, res):
    L = ["DCF VALUATION",
         f"Read: {len(m['rev'])} historical revenue points, {m['years']} projection years, methods run: "
         f"{', '.join(res['methods']) or 'none'}",
         f"\nWACC {res['wacc']:.2%} (cost of equity {res['cost_of_equity']:.2%})",
         "\nPROJECTION (revenue / FCF)"]
    for i, (r, f) in enumerate(zip(res["projected_revenue"], res["projected_fcf"]), 1):
        L.append(f"  Year {i}: {money(r):>10s} / {money(f):>10s}")
    for name, mt in res["methods"].items():
        L.append(f"\n{name.upper()}")
        L.append(f"  Terminal value {money(mt['terminal_value'])}  | EV {money(mt['enterprise_value'])}  | "
                 f"Equity {money(mt['equity_value'])}  | Per share ${mt['value_per_share']:,.2f}  | "
                 f"TV share of EV {mt['terminal_share_of_ev']:.0%}")
    for n in res["notes"]:
        L.append("NOTE: " + n)
    s = res.get("sensitivity")
    if s:
        L.append("\nSENSITIVITY: value per share, WACC (rows) vs terminal growth (cols)")
        L.append("  " + "".rjust(8) + "".join(f"{g:>10.2%}" for g in s["growth_values"]))
        for w, row in zip(s["wacc_values"], s["share_price_table"]):
            L.append(f"  {w:>8.2%}" + "".join(f"{'n/a':>10s}" if v is None else f"{v:>10,.2f}" for v in row))
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="DCF valuation from user-supplied assumptions.")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--projection-years", type=int, default=None, help="override assumptions.projection_years")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        m = load_model(load_json(path, "dcf_valuation"), a.projection_years)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    res = run(m)
    findings = check(m, res)
    return finish(res, findings, fmt, render(m, res))


if __name__ == "__main__":
    sys.exit(main())
