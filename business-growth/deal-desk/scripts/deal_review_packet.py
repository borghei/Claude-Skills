#!/usr/bin/env python3
"""
deal_review_packet.py - build a deal-review packet from a deal YAML.

Every number comes from the deal file. Discount is derived from standard_acv and requested_acv;
required approvers come from the same routing rules as discount_authority_router.py. Fields the
file does not supply are listed under "Missing intake fields", never filled with defaults.
The recommendation is left for the deal desk to complete.

Exit codes: 0 packet complete, 1 packet produced but intake fields are missing or inconsistent,
2 unusable input.

Usage:
    python3 deal_review_packet.py deal.yaml
    python3 deal_review_packet.py --deal deal.yaml --format json --output packet.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from deal_common import InputError, effective_discount, load_deal, route


def sub(deal: dict, key: str) -> dict:
    v = deal.get(key)
    return v if isinstance(v, dict) else {}


def money(v) -> str:
    return f"${v:,.0f}" if v is not None else "not supplied"


def build(deal: dict, data_findings: list) -> dict:
    cust, just, strat, risk = sub(deal, "customer"), sub(deal, "justification"), sub(deal, "strategic"), sub(deal, "risk")
    std, req = deal.get("standard_acv"), deal.get("requested_acv")
    discount, conflict = effective_discount(deal)
    months, terms = deal.get("contract_length_months"), deal.get("payment_terms")
    gm, renew = deal.get("gross_margin_pct"), deal.get("expected_renewal_years")
    findings = list(data_findings) + conflict

    required = [
        ("customer.name", cust.get("name")), ("standard_acv", std), ("requested_acv", req),
        ("contract_length_months", months), ("payment_terms", terms), ("close_by_date", deal.get("close_by_date")),
        ("justification.customer_reason", just.get("customer_reason")),
        ("justification.our_reason", just.get("our_reason")),
        ("gross_margin_pct", gm),
    ]
    missing = [k for k, v in required if v in (None, "", {})]
    for k in missing:
        findings.append({"rule": "missing intake field", "quote": k,
                         "fix": f"add '{k}' to the deal YAML; approvers will ask for it otherwise"})
    if gm is not None and not 0 < gm <= 1:
        findings.append({"rule": "gross_margin_pct out of range", "quote": f"gross_margin_pct: {gm:g}",
                         "fix": "write the margin as a fraction between 0 and 1 (0.78 for 78%)"})
        gm = None
    if discount is not None and discount < 0:
        findings.append({"rule": "requested price above standard (premium, not a discount)",
                         "quote": f"standard_acv {money(std)} -> requested_acv {money(req)} = {discount:g}%",
                         "fix": "confirm the ACVs are not swapped; a premium deal needs no discount approval"})

    r = route(deal)
    fin: dict = {"standard_arr": std, "discounted_arr": req,
                 "absolute_discount": (std - req) if (std is not None and req is not None) else None}
    fin["gross_margin_estimate"] = round(req * gm) if (req is not None and gm) else None
    fin["estimated_ltv_gross_revenue"] = round(req * renew) if (req is not None and renew) else None
    # years of gross margin on the discounted ACV needed to earn back the discount given (heuristic)
    fin["discount_payback_years"] = (round(fin["absolute_discount"] / (req * gm), 2)
                                     if (fin["absolute_discount"] and fin["absolute_discount"] > 0 and req and gm) else None)

    rows = [{"item": "ACV", "standard": money(std), "requested": money(req),
             "delta": f"{-discount:+g}% price" if discount is not None else "n/a"}]
    rows.append({"item": "Contract length", "standard": "12 months (template standard)",
                 "requested": f"{months:g} months" if months is not None else "not supplied",
                 "delta": f"{months - 12:+g} months" if months is not None else "n/a"})
    rows.append({"item": "Payment terms", "standard": "Net 30 (template standard)",
                 "requested": terms or "not supplied", "delta": ""})
    rows.append({"item": "SLA", "standard": "standard", "requested": deal.get("custom_sla") or "standard", "delta": ""})
    rows.append({"item": "Legal", "standard": "standard MSA",
                 "requested": deal.get("custom_legal_terms") or "standard MSA", "delta": ""})

    date = deal.get("close_by_date") or "<close_by_date missing>"
    packet = {
        "deal_id": deal.get("deal_id"), "customer": cust,
        "summary": {"requested_acv": req, "standard_acv": std, "discount_pct": discount,
                    "contract_length_months": months, "payment_terms": terms, "close_by_date": deal.get("close_by_date")},
        "standard_vs_requested": rows, "justification": just, "financial_impact": fin,
        "strategic_value": strat, "risk": risk,
        "approvers_needed": r["approvers_financial"] + r["approvers_legal"] + r["approvers_operational"],
        "routing_rationale": r["rationale"],
        "recommendation": {"decision": "<approve | counter | decline: deal desk to complete>",
                           "rationale": "<deal desk to complete>"},
        "conditions": [f"Discount expires {date}", "Single-instance arrangement, not precedent",
                       f"Signature by {date}"],
        "missing_fields": missing, "findings": findings,
    }
    packet["next_actions"] = ([f"Fill in the missing intake fields: {', '.join(missing)}."] if missing else []) + \
        (["Resolve the data conflicts listed under Findings, then regenerate."] if (conflict or data_findings) else []) + \
        (["Send to approvers in order: " + " > ".join(r["approvers_financial"]) + "."] if r["approvers_financial"] else [])
    packet["next_actions"] = packet["next_actions"][:3]
    packet["verdict"] = f"FIX {len(findings)} issue(s)" if findings else "PASS: packet complete"
    return packet


def render(p: dict) -> str:
    c, s, fin = p["customer"], p["summary"], p["financial_impact"]
    out = [f"# Deal Review: {c.get('name') or 'unnamed customer'}", "", f"_Deal ID: `{p['deal_id'] or 'not supplied'}`_", "",
           "## Summary", ""]
    out.append(f"- Customer: {c.get('name') or 'not supplied'} | {c.get('industry') or 'industry not supplied'} | "
               f"{str(c.get('size_employees')) + ' employees' if c.get('size_employees') else 'size not supplied'} | "
               f"{c.get('region') or 'region not supplied'}")
    dp = s["discount_pct"]
    disc = ("discount not derivable" if dp is None else
            f"{dp:g}% off standard" if dp >= 0 else f"{-dp:g}% above standard")
    out.append(f"- Requested ACV: {money(s['requested_acv'])} (standard {money(s['standard_acv'])}, {disc})")
    out.append(f"- Contract: {(format(s['contract_length_months'], 'g') + ' months') if s['contract_length_months'] is not None else 'length not supplied'}, "
               f"{s['payment_terms'] or 'payment terms not supplied'}")
    out.append(f"- Decision needed by: {s['close_by_date'] or 'not supplied'}")
    out += ["", "## Standard vs Requested", "", "| Item | Standard | Requested | Delta |", "|---|---|---|---|"]
    out += [f"| {r['item']} | {r['standard']} | {r['requested']} | {r['delta']} |" for r in p["standard_vs_requested"]]
    out += ["", "## Justification", ""]
    j = p["justification"]
    out += [f"- Customer reason: {j.get('customer_reason') or 'not supplied'}",
            f"- Our reason: {j.get('our_reason') or 'not supplied'}",
            f"- Customer alternatives: {j.get('alternatives') or 'not supplied'}", "", "## Financial impact", ""]
    out.append(f"- Standard ARR: {money(fin['standard_arr'])} | Discounted ARR: {money(fin['discounted_arr'])} | "
               f"Absolute discount: {money(fin['absolute_discount'])}")
    out.append(f"- Gross margin on requested ACV: {money(fin['gross_margin_estimate'])}"
               + ("" if fin["gross_margin_estimate"] is not None else " (needs gross_margin_pct)"))
    out.append(f"- Gross revenue over expected renewals: {money(fin['estimated_ltv_gross_revenue'])}"
               + ("" if fin["estimated_ltv_gross_revenue"] is not None else " (needs expected_renewal_years)"))
    out.append("- Discount payback: " + (f"{fin['discount_payback_years']} years of gross margin (heuristic)"
               if fin["discount_payback_years"] is not None else "n/a (no discount, or margin not supplied)"))
    out += ["", "## Strategic value and risk", ""]
    for label, d in (("Strategic", p["strategic_value"]), ("Risk", p["risk"])):
        out += [f"- {label} {k}: {v}" for k, v in d.items()] if d else [f"- {label}: not supplied"]
    out += ["", "## Required approvers", ""]
    out += [f"- [ ] {a}" for a in p["approvers_needed"]] or ["- none triggered by the supplied fields"]
    out += ["", "Why: " + "; ".join(p["routing_rationale"]) if p["routing_rationale"] else "", "",
            "## Deal desk recommendation (to complete)", "",
            f"Decision: {p['recommendation']['decision']}", "", "## Conditions if approved", ""]
    out += [f"- {x}" for x in p["conditions"]]
    if p["findings"]:
        out += ["", "## Findings", ""]
        out += [f"- [{f['rule']}] `{f['quote']}` -> fix: {f['fix']}" for f in p["findings"]]
    if p["next_actions"]:
        out += ["", "## Next actions", ""] + [f"{i}. {x}" for i, x in enumerate(p["next_actions"], 1)]
    out += ["", p["verdict"]]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate a deal-review packet from a deal spec YAML",
                                 epilog="Exit: 0 complete, 1 missing/inconsistent intake fields, 2 unusable input.")
    ap.add_argument("deal_file", nargs="?", help="deal YAML (or use --deal)")
    ap.add_argument("--deal", help="deal YAML path")
    ap.add_argument("--format", "--fmt", dest="format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write output to this file")
    args = ap.parse_args()
    path = args.deal or args.deal_file
    if not path:
        print("error: give a deal YAML file", file=sys.stderr)
        return 2
    try:
        deal, dfind = load_deal(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    packet = build(deal, dfind)
    out = json.dumps(packet, indent=2, default=str) if (args.json or args.format == "json") else render(packet)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if packet["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
