#!/usr/bin/env python3
"""
contract_portfolio_analyzer.py - analyze a contract portfolio for concentration,
liability exposure, deviations and renewals.

Reads a JSON of contracts. Missing fields are reported, not defaulted. Exposure is
the stated liability cap (fixed_amount), 12 or 24 months of ACV for capped-by-fees
contracts, and UNBOUNDED for uncapped ones (never summed into a dollar figure).

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/contract_portfolio_analyzer.py assets/sample_contracts.json
    python3 scripts/contract_portfolio_analyzer.py --input contracts.json --renewal-window-days 90 --format json

Input: {"as_of": "YYYY-MM-DD", "contracts": [{"id", "counterparty", "counterparty_type",
  "type", "tier" 1-4, "tcv_usd", "acv_usd", "expiration_date", "auto_renew",
  "liability_cap_label" (12mo_fees|24mo_fees|fixed_amount|uncapped), "liability_cap_usd",
  "uncapped_exclusions": [...], "deviations_from_standard": [...],
  "renewal_status" (active|in_negotiation|expiring|expired)}]}
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from typing import Any

from gc_common import (InputError, add_common_args, as_int, finding, finish, load_object,
                       next_actions, parse_date, render_findings, resolve_args, resolve_as_of)

CAP_LABELS = {"12mo_fees", "24mo_fees", "fixed_amount", "uncapped"}
CONCENTRATION_PCT = 25.0      # internal heuristic: one counterparty above this share of ACV
AUTO_RENEW_DAYS = 60          # internal heuristic: review auto-renewals this far ahead


def num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def analyze(data: dict[str, Any], window: int, exposure_threshold: float) -> dict[str, Any]:
    notes: list[str] = []
    today = resolve_as_of(data, notes)
    findings: list[dict[str, str]] = []
    unparsed: list[dict[str, str]] = []
    rows: list[dict[str, Any]] = []
    for i, c in enumerate(data["contracts"], 1):
        cid = str(c.get("id") or f"row {i}")
        cp = str(c.get("counterparty") or "").strip()
        acv = num(c.get("acv_usd"))
        if not cp or acv is None or acv < 0:
            why = f"counterparty={c.get('counterparty')!r}, acv_usd={c.get('acv_usd')!r}"
            unparsed.append({"id": cid, "reason": why})
            findings.append(finding("contract cannot be analyzed", f"{cid}: {why}",
                                    "counterparty and a non-negative acv_usd are required",
                                    f"fill counterparty and acv_usd on {cid}", "high", cid))
            continue
        label = str(c.get("liability_cap_label") or "").lower()
        cap = num(c.get("liability_cap_usd"))
        exp = parse_date(c.get("expiration_date"))
        days = (exp - today).days if exp else None
        tier = as_int(c.get("tier"), 1, 4)
        if label not in CAP_LABELS:
            findings.append(finding("liability cap not recorded",
                                    f"{cid} {cp}: liability_cap_label={c.get('liability_cap_label')!r}",
                                    "one of " + "|".join(sorted(CAP_LABELS)),
                                    f"read the limitation-of-liability clause of {cid} and record the cap",
                                    "medium", cid))
        if exp is None:
            findings.append(finding("expiration date missing or not YYYY-MM-DD",
                                    f"{cid} {cp}: expiration_date={c.get('expiration_date')!r}",
                                    "renewals cannot be tracked without a date",
                                    f"enter expiration_date for {cid} (YYYY-MM-DD)", "medium", cid))
        exposure: float | None
        if label == "uncapped":
            exposure = None
        elif label == "fixed_amount":
            exposure = cap
            if cap is None:
                findings.append(finding("fixed cap without an amount", f"{cid} {cp}: fixed_amount, liability_cap_usd missing",
                                        "fixed_amount needs liability_cap_usd", f"enter the cap amount for {cid}", "medium", cid))
        elif label == "24mo_fees":
            exposure = acv * 2
        elif label == "12mo_fees":
            exposure = acv
        else:
            exposure = None
        excl = [str(x) for x in (c.get("uncapped_exclusions") or [])]
        devs = [str(x) for x in (c.get("deviations_from_standard") or [])]
        status = str(c.get("renewal_status") or "").lower()
        auto = c.get("auto_renew") is True
        if label == "uncapped":
            findings.append(finding("uncapped liability",
                                    f"{cid} {cp}: liability_cap_label=uncapped, acv ${acv:,.0f}",
                                    "uncapped liability is unbounded exposure",
                                    f"renegotiate {cid} to a cap of 12-24 months of fees at renewal, or get CFO sign-off "
                                    f"and insurance cover", "critical", cid))
        elif exposure is not None and exposure > exposure_threshold:
            findings.append(finding("high liability exposure",
                                    f"{cid} {cp}: exposure ${exposure:,.0f}",
                                    f"> ${exposure_threshold:,.0f} (--exposure-threshold; internal heuristic)",
                                    f"confirm insurance covers ${exposure:,.0f} or negotiate the cap down", "high", cid))
        if days is not None and days < 0 and status in ("active", "in_negotiation", "expiring", ""):
            findings.append(finding("expired but still marked as live",
                                    f"{cid} {cp}: expired {exp.isoformat()} ({-days}d ago), renewal_status={status or 'missing'}",
                                    "expiration_date before as_of must have renewal_status=expired",
                                    f"renew {cid} or set renewal_status to expired and stop work under it", "high", cid))
        elif days is not None and 0 <= days <= window and status == "active":
            sev = "high" if (tier or 4) <= 2 else "medium"
            findings.append(finding("renewal inside window with no renewal action",
                                    f"{cid} {cp}: expires {exp.isoformat()} in {days}d, renewal_status=active",
                                    f"expiry within {window} days (--renewal-window-days) must be in_negotiation or expiring",
                                    f"open the renewal for {cid} now and set renewal_status to in_negotiation", sev, cid))
        if auto and days is not None and 0 <= days <= AUTO_RENEW_DAYS and status == "active":
            findings.append(finding("auto-renews without a review",
                                    f"{cid} {cp}: auto_renew=true, {days}d left, ACV ${acv:,.0f}",
                                    f"auto-renewal within {AUTO_RENEW_DAYS} days (internal heuristic)",
                                    f"check the non-renewal notice deadline in {cid} and decide renew or serve notice",
                                    "high", cid))
        rows.append({"id": cid, "counterparty": cp, "type": str(c.get("type") or ""),
                     "counterparty_type": str(c.get("counterparty_type") or ""), "tier": tier,
                     "tcv_usd": num(c.get("tcv_usd")), "acv_usd": acv, "cap_label": label or None,
                     "exposure_usd": exposure, "unbounded": label == "uncapped",
                     "uncapped_exclusions": excl, "deviations": devs,
                     "expiration_date": exp.isoformat() if exp else None, "days_to_expiry": days,
                     "renewal_status": status or None, "auto_renew": auto})
    total_acv = sum(r["acv_usd"] for r in rows)
    by_cp: dict[str, float] = defaultdict(float)
    for r in rows:
        by_cp[r["counterparty"]] += r["acv_usd"]
    conc = sorted(({"counterparty": k, "acv_usd": v,
                    "acv_pct": round(v / total_acv * 100, 1) if total_acv else None}
                   for k, v in by_cp.items()), key=lambda x: x["acv_usd"], reverse=True)
    for cc in conc:
        if cc["acv_pct"] is not None and cc["acv_pct"] > CONCENTRATION_PCT:
            findings.append(finding("counterparty concentration",
                                    f"{cc['counterparty']}: {cc['acv_pct']}% of ACV (${cc['acv_usd']:,.0f})",
                                    f"> {CONCENTRATION_PCT:g}% of portfolio ACV (internal heuristic)",
                                    f"review termination, step-in and change-of-control terms with {cc['counterparty']} "
                                    f"and plan to diversify", "high", cc["counterparty"]))
    with_dev = [r for r in rows if r["deviations"]]
    dev_by_tier: dict[str, int] = defaultdict(int)
    for r in with_dev:
        dev_by_tier[str(r["tier"] or "unknown")] += 1
    expiring = sorted((r for r in rows if r["days_to_expiry"] is not None and 0 <= r["days_to_expiry"] <= window),
                      key=lambda r: r["days_to_expiry"])
    return {"as_of": today.isoformat(), "notes": notes,
            "read": {"contracts_in_file": len(data["contracts"]), "analyzed": len(rows), "unparsed": unparsed},
            "total": {"acv_usd": total_acv,
                      "bounded_exposure_usd": sum(r["exposure_usd"] or 0 for r in rows),
                      "unbounded_contracts": sum(1 for r in rows if r["unbounded"])},
            "deviations": {"count": len(with_dev),
                           "rate_pct": round(len(with_dev) / len(rows) * 100, 1) if rows else None,
                           "by_tier": dict(dev_by_tier)},
            "concentration_top10": conc[:10],
            "expiring_within_window": {"window_days": window, "contracts": expiring},
            "findings": findings, "next_actions": next_actions(findings), "contracts": rows}


def render_text(rep: dict[str, Any]) -> str:
    f = rep["findings"]
    t, d = rep["total"], rep["deviations"]
    L = [f"Contract portfolio (as of {rep['as_of']})", *[f"Note: {n}" for n in rep["notes"]],
         f"Read: {rep['read']['analyzed']} of {rep['read']['contracts_in_file']} contracts analyzed; "
         f"{len(rep['read']['unparsed'])} could not be parsed",
         f"ACV ${t['acv_usd']:,.0f} | bounded exposure ${t['bounded_exposure_usd']:,.0f} | "
         f"uncapped (unbounded) contracts: {t['unbounded_contracts']}",
         f"Deviations: {d['count']} contract(s)" + (f" ({d['rate_pct']}%)" if d['rate_pct'] is not None else ""),
         f"VERDICT: {'FIX ' + str(len(f)) + ' issue(s)' if f else 'PASS: no findings'}", ""]
    if f:
        L += ["Findings", *render_findings(f), ""]
        L += ["Next actions"] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)] + [""]
    L += ["Counterparty concentration (top 10 by ACV)", "", "| Counterparty | ACV | % |", "|---|---|---|"]
    L += [f"| {c['counterparty']} | ${c['acv_usd']:,.0f} | {c['acv_pct']}% |" for c in rep["concentration_top10"]]
    ex = rep["expiring_within_window"]
    L += ["", f"Expiring within {ex['window_days']} days", "", "| ID | Counterparty | Days | ACV | Auto | Status |", "|---|---|---|---|---|---|"]
    L += [f"| {c['id']} | {c['counterparty']} | {c['days_to_expiry']} | ${c['acv_usd']:,.0f} | "
          f"{'yes' if c['auto_renew'] else 'no'} | {c['renewal_status']} |" for c in ex["contracts"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(p, "JSON file with a 'contracts' array")
    p.add_argument("--renewal-window-days", type=int, default=120, help="flag expiries within N days (default 120)")
    p.add_argument("--exposure-threshold", type=float, default=1_000_000,
                   help="flag capped exposure above this USD amount (default 1,000,000; heuristic)")
    args = p.parse_args()
    path, fmt = resolve_args(args)
    try:
        if not path:
            raise InputError("no input given (pass a JSON file or --input FILE)")
        rep = analyze(load_object(path, "contracts"), args.renewal_window_days, args.exposure_threshold)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if rep["read"]["analyzed"] == 0:
        print("error: no contract could be analyzed (counterparty and acv_usd required)", file=sys.stderr)
        return 2
    return finish(fmt, rep, render_text(rep), args.output)


if __name__ == "__main__":
    sys.exit(main())
