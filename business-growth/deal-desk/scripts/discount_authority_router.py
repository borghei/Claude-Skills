#!/usr/bin/env python3
"""
discount_authority_router.py - required approvers and routing for one deal.

Reads a deal YAML (and an optional approval-matrix YAML) and lists who must approve, in what
order, and why. Every approver is traced to a field in the deal. Discount is derived from
standard_acv and requested_acv when both are present; discount_pct is used only when they are not.

Exit codes: 0 routed cleanly, 1 routed but the deal data has problems (missing fields, conflicting
discount, unparseable numbers), 2 unusable input.

Usage:
    python3 discount_authority_router.py deal.yaml
    python3 discount_authority_router.py --deal deal.yaml --matrix matrix.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from deal_common import InputError, effective_discount, load_deal, matrix_from_yaml, parse_yaml, route


def build(deal: dict, data_findings: list, matrix: dict | None) -> dict:
    r = route(deal, matrix)
    _, conflict = effective_discount(deal)
    findings = list(data_findings) + conflict
    for m in r["missing_fields"]:
        findings.append({"rule": "missing field (not routed on)", "quote": m,
                         "fix": f"add {m.split(' ')[0]} to the deal YAML so it can be routed"})
    r["findings"] = findings
    r["deal_id"] = deal.get("deal_id")
    cust = deal.get("customer")
    r["customer"] = cust.get("name") if isinstance(cust, dict) else None
    r["verdict"] = (f"FIX {len(findings)} data issue(s)" if findings else
                    ("ROUTED" if (r["approvers_financial"] or r["approvers_legal"] or r["approvers_operational"])
                     else "PASS: within rep authority"))
    steps = []
    if r["approvers_legal"] or r["approvers_operational"]:
        steps.append("Send the packet to legal and operational approvers in parallel; concurrence required.")
    if r["approvers_financial"]:
        steps.append("Then route financial approvers lowest to highest: " + " > ".join(r["approvers_financial"]) + ".")
    r["next_actions"] = steps[:3]
    return r


def render(r: dict) -> str:
    out = ["# Approval Routing", "",
           f"Deal: {r['deal_id'] or 'unnamed'} | Customer: {r['customer'] or 'unnamed'}", ""]
    if r["discount_pct_used"] is not None:
        out.append(f"Discount used for routing: {r['discount_pct_used']:g}%")
    out += ["", "## Required approvers", ""]
    if r["approvers_financial"]:
        out.append("Financial (sequential, lowest to highest):")
        out += [f"  {i}. {a}" for i, a in enumerate(r["approvers_financial"], 1)]
    if r["approvers_legal"]:
        out.append("Legal (parallel): " + ", ".join(r["approvers_legal"]))
    if r["approvers_operational"]:
        out.append("Operational concurrence (parallel): " + ", ".join(r["approvers_operational"]))
    if not (r["approvers_financial"] or r["approvers_legal"] or r["approvers_operational"]):
        out.append("None triggered by the supplied fields.")
    out += ["", f"Routing mode: {r['routing_mode']}",
            f"Target SLA: {r['sla_business_days']:g} business days (heuristic from the highest approver)", "",
            "## Why (each line traces to a deal field)", ""]
    out += [f"- {x}" for x in r["rationale"]]
    if r["findings"]:
        out += ["", "## Data findings", ""]
        for f in r["findings"]:
            out.append(f"- [{f['rule']}] `{f['quote']}` -> fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "## Next actions", ""]
        out += [f"{i}. {s}" for i, s in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Determine required approvers for a deal",
                                epilog="Exit: 0 clean, 1 data findings, 2 unusable input.")
    p.add_argument("deal_file", nargs="?", help="deal YAML (or use --deal)")
    p.add_argument("--deal", help="deal YAML path")
    p.add_argument("--matrix", help="approval matrix YAML (default: built-in heuristic template)")
    p.add_argument("--format", "--fmt", dest="format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write output to this file")
    args = p.parse_args()
    path = args.deal or args.deal_file
    if not path:
        print("error: give a deal YAML file", file=sys.stderr)
        return 2
    try:
        deal, dfind = load_deal(Path(path).read_text(encoding="utf-8"))
        matrix = matrix_from_yaml(parse_yaml(Path(args.matrix).read_text(encoding="utf-8"))) if args.matrix else None
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = build(deal, dfind, matrix)
    out = json.dumps(r, indent=2) if (args.json or args.format == "json") else render(r)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
