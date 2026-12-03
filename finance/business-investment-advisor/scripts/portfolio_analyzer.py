#!/usr/bin/env python3
"""Portfolio Analyzer.

Reads a holdings file and reports performance, allocation, concentration and
liquidity against a risk profile. Weights use current value. Holdings with no
usable current_value or invested amount are reported, never filled in.

Input: {"portfolio": {"holdings": [{"name", "invested", "current_value", "sector",
        "liquidity", "date_invested", "type", "stage"}], "total_invested": N}}
(total_invested is optional; if given it is checked against the holdings.)

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 portfolio_analyzer.py portfolio.json --profile moderate
    python3 portfolio_analyzer.py portfolio.json --format json --as-of 2026-12-01
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, date
from typing import Any, Dict, List, Optional

# Internal heuristic profile limits (not an external standard).
PROFILES = {
    "conservative": {"max_single": 0.15, "min_sectors": 4, "max_sector": 0.40, "min_liquid": 0.20},
    "moderate": {"max_single": 0.20, "min_sectors": 3, "max_sector": 0.50, "min_liquid": 0.15},
    "aggressive": {"max_single": 0.30, "min_sectors": 2, "max_sector": 0.60, "min_liquid": 0.10},
}
LIQUID = ("liquid", "semi-liquid", "semi_liquid")


class InputError(Exception):
    pass


def num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def parse_date(s: Any) -> Optional[date]:
    if not isinstance(s, str):
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    return None


def money(a: float) -> str:
    s = "-" if a < 0 else ""
    a = abs(a)
    return f"{s}${a/1e6:.2f}M" if a >= 1e6 else f"{s}${a/1e3:.1f}K" if a >= 1e3 else f"{s}${a:,.0f}"


def load(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    pf = data.get("portfolio", data) if isinstance(data, dict) else None
    holdings = pf.get("holdings") if isinstance(pf, dict) else None
    if not isinstance(holdings, list) or not holdings:
        raise InputError(f'{path} has no non-empty "holdings" list')
    if not all(isinstance(h, dict) for h in holdings):
        raise InputError('every entry in "holdings" must be an object')
    for i, h in enumerate(holdings, 1):
        inv = num(h.get("invested"))
        if inv is None or inv < 0:
            raise InputError(f"holding #{i} ({h.get('name', 'unnamed')}): 'invested' must be a number >= 0, got {h.get('invested')!r}")
        cv = h.get("current_value")
        if cv is not None and (num(cv) is None or num(cv) < 0):
            raise InputError(f"holding #{i} ({h.get('name', 'unnamed')}): 'current_value' must be a number >= 0, got {cv!r}")
    if sum(num(h["invested"]) for h in holdings) <= 0:
        raise InputError("total invested across holdings is 0")
    return pf


def analyze(pf: Dict[str, Any], profile_name: str, as_of: date) -> Dict[str, Any]:
    prof = PROFILES[profile_name]
    holdings = pf["holdings"]
    findings: List[Dict[str, str]] = []
    rows = []
    for i, h in enumerate(holdings, 1):
        name = h.get("name") if isinstance(h.get("name"), str) and h["name"].strip() else f"holding #{i}"
        inv = num(h["invested"])
        cv = num(h.get("current_value"))
        d = parse_date(h.get("date_invested"))
        months = (as_of.year - d.year) * 12 + (as_of.month - d.month) if d else None
        ann = None
        if cv is not None and months and months >= 12 and inv > 0 and cv > 0:
            ann = ((cv / inv) ** (12 / months) - 1) * 100
        rows.append({
            "name": name, "type": h.get("type"), "stage": h.get("stage"),
            "sector": h.get("sector") if isinstance(h.get("sector"), str) and h["sector"].strip() else None,
            "liquidity": h.get("liquidity") if isinstance(h.get("liquidity"), str) and h["liquidity"].strip() else None,
            "invested": inv, "current_value": cv,
            "gain_loss": round(cv - inv, 2) if cv is not None else None,
            "gain_loss_pct": round((cv - inv) / inv * 100, 1) if cv is not None and inv > 0 else None,
            "annualized_return_pct": round(ann, 1) if ann is not None else None,
            "holding_months": months,
        })
        if cv is None:
            findings.append({"rule": "current_value required", "quote": f"{name}: current_value missing",
                             "fix": f"Add current_value to '{name}'; it is excluded from weights and performance until then."})
        if rows[-1]["sector"] is None:
            findings.append({"rule": "sector required", "quote": f"{name}: sector missing",
                             "fix": f"Add a sector to '{name}' so sector concentration can be checked."})
        if rows[-1]["liquidity"] is None:
            findings.append({"rule": "liquidity required", "quote": f"{name}: liquidity missing (counted as illiquid)",
                             "fix": f"Set liquidity on '{name}' to liquid, semi-liquid or illiquid."})

    valued = [r for r in rows if r["current_value"] is not None]
    total_cv = sum(r["current_value"] for r in valued)
    total_inv_valued = sum(r["invested"] for r in valued)
    total_inv_all = sum(r["invested"] for r in rows)

    declared = num(pf.get("total_invested"))
    if declared is not None and abs(declared - total_inv_all) > 0.005 * max(total_inv_all, 1):
        findings.append({"rule": "total_invested must equal the sum of holdings",
                         "quote": f"total_invested={declared:g}, sum of invested={total_inv_all:g}",
                         "fix": f"Set total_invested to {total_inv_all:g} or correct the holdings."})

    perf: Dict[str, Any] = {"total_invested_valued": round(total_inv_valued, 2), "total_current_value": round(total_cv, 2)}
    if valued and total_inv_valued > 0:
        perf["total_gain_loss"] = round(total_cv - total_inv_valued, 2)
        perf["total_return_pct"] = round((total_cv - total_inv_valued) / total_inv_valued * 100, 1)
        perf["best"] = max(valued, key=lambda r: r["gain_loss_pct"])["name"]
        perf["worst"] = min(valued, key=lambda r: r["gain_loss_pct"])["name"]
        perf["winners"] = sum(1 for r in valued if r["gain_loss"] > 0)
        perf["losers"] = sum(1 for r in valued if r["gain_loss"] < 0)

    alloc: Dict[str, Any] = {}
    if total_cv > 0:
        for r in valued:
            r["weight_pct"] = round(r["current_value"] / total_cv * 100, 1)
        w = [r["current_value"] / total_cv for r in valued]
        hhi = sum(x * x for x in w)
        sectors: Dict[str, float] = defaultdict(float)
        for r in valued:
            if r["sector"]:
                sectors[r["sector"]] += r["current_value"]
        liquid = sum(r["current_value"] for r in valued if r["liquidity"] and r["liquidity"].lower() in LIQUID)
        alloc = {
            "sector_pct": {s: round(v / total_cv * 100, 1) for s, v in sorted(sectors.items())},
            "hhi": round(hhi, 4), "effective_holdings": round(1 / hhi, 1),
            "max_single_pct": round(max(w) * 100, 1), "top3_pct": round(sum(sorted(w, reverse=True)[:3]) * 100, 1),
            "liquid_pct": round(liquid / total_cv * 100, 1),
        }
        big = max(valued, key=lambda r: r["current_value"])
        if max(w) > prof["max_single"]:
            excess = (big["current_value"] - prof["max_single"] * total_cv)
            findings.append({"rule": f"single holding > {prof['max_single']*100:.0f}% ({profile_name} profile, internal heuristic)",
                             "quote": f"{big['name']} = {max(w)*100:.1f}% ({money(big['current_value'])})",
                             "fix": f"Trim about {money(excess)} from {big['name']} and reinvest it elsewhere (portfolio total unchanged)."})
        if sectors:
            ts = max(sectors, key=sectors.get)
            if sectors[ts] / total_cv > prof["max_sector"]:
                excess = (sectors[ts] - prof["max_sector"] * total_cv)
                findings.append({"rule": f"sector > {prof['max_sector']*100:.0f}% ({profile_name} profile, internal heuristic)",
                                 "quote": f"{ts} = {sectors[ts]/total_cv*100:.1f}%",
                                 "fix": f"Move about {money(excess)} out of {ts} or direct new capital elsewhere."})
        if len(sectors) < prof["min_sectors"]:
            findings.append({"rule": f"at least {prof['min_sectors']} sectors ({profile_name} profile, internal heuristic)",
                             "quote": f"{len(sectors)} sector(s): {', '.join(sorted(sectors)) or 'none classified'}",
                             "fix": f"Add holdings in {prof['min_sectors'] - len(sectors)} more sector(s)."})
        if liquid / total_cv < prof["min_liquid"]:
            need = prof["min_liquid"] * total_cv - liquid
            findings.append({"rule": f"liquid >= {prof['min_liquid']*100:.0f}% ({profile_name} profile, internal heuristic)",
                             "quote": f"liquid/semi-liquid = {liquid/total_cv*100:.1f}%",
                             "fix": f"Shift about {money(need)} into liquid or semi-liquid holdings."})
    return {"profile": profile_name, "as_of": as_of.isoformat(), "holdings": rows, "performance": perf,
            "allocation": alloc, "findings": findings}


def render_text(res: Dict[str, Any]) -> str:
    L = [f"Read {len(res['holdings'])} holdings (profile {res['profile']}, as of {res['as_of']}); "
         f"{sum(1 for r in res['holdings'] if r['current_value'] is not None)} valued."]
    p = res["performance"]
    if "total_return_pct" in p:
        L += ["", f"Invested (valued holdings): {money(p['total_invested_valued'])} | Current: {money(p['total_current_value'])} | "
              f"Gain/loss: {money(p['total_gain_loss'])} ({p['total_return_pct']:+.1f}%)",
              f"Winners/losers: {p['winners']}/{p['losers']} | Best: {p['best']} | Worst: {p['worst']}"]
    L += ["", "| Holding | Invested | Current | Return | Weight | Sector | Liquidity |", "|---|---|---|---|---|---|---|"]
    for r in sorted(res["holdings"], key=lambda r: -(r.get("weight_pct") or 0)):
        cur = money(r["current_value"]) if r["current_value"] is not None else "missing"
        ret = f"{r['gain_loss_pct']:+.1f}%" if r["gain_loss_pct"] is not None else "n/a"
        wt = f"{r['weight_pct']:.1f}%" if "weight_pct" in r else "n/a"
        L.append(f"| {r['name']} | {money(r['invested'])} | {cur} | {ret} | {wt} | {r['sector'] or 'missing'} | {r['liquidity'] or 'missing'} |")
    a = res["allocation"]
    if a:
        L += ["", f"Concentration: HHI {a['hhi']} (effective holdings {a['effective_holdings']}), largest {a['max_single_pct']}%, top 3 {a['top3_pct']}%, liquid {a['liquid_pct']}%",
              "Sectors: " + ", ".join(f"{s} {v}%" for s, v in sorted(a["sector_pct"].items(), key=lambda x: -x[1]))]
    if res["findings"]:
        L += ["", "Findings:"]
        for f in res["findings"]:
            L += [f"  - {f['rule']}: {f['quote']}", f"    fix: {f['fix']}"]
    if res["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {x}" for i, x in enumerate(res["next_actions"], 1)]
    L += ["", res["verdict"]]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze portfolio concentration, liquidity and performance.")
    ap.add_argument("file", help="JSON file with portfolio holdings")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    ap.add_argument("--profile", choices=list(PROFILES), default="moderate", help="Risk profile limits (default moderate)")
    ap.add_argument("--as-of", help="Date for holding periods, YYYY-MM-DD (default today)")
    args = ap.parse_args()
    fmt = "json" if args.json else ("text" if args.format == "human" else args.format)
    try:
        as_of = date.today()
        if args.as_of:
            as_of = datetime.strptime(args.as_of, "%Y-%m-%d").date()
    except ValueError:
        print(f"ERROR: --as-of must be YYYY-MM-DD, got {args.as_of!r}", file=sys.stderr)
        return 2
    try:
        pf = load(args.file)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    res = analyze(pf, args.profile, as_of)
    f = res["findings"]
    actions: List[str] = []
    for kw in ("single holding", "sector >", "liquid >=", "current_value", "total_invested"):
        m = next((x for x in f if kw in x["rule"]), None)
        if m:
            actions.append(m["fix"])
    res["next_actions"] = actions[:3]
    res["verdict"] = "PASS: no findings" if not f else f"FIX {len(f)} issue{'s' if len(f) != 1 else ''}"
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main())
