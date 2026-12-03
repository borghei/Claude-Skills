#!/usr/bin/env python3
"""
policy_compliance_checker.py - audit deals against a commercial policy.

Reads a deals CSV and a policy YAML. Every violation quotes the deal's value, names the
policy limit and gives the fix. A rule whose policy key or CSV column is absent is reported
as "not assessed", never as compliant.

Deals CSV columns: deal_id, acv, discount_pct (required); payment_terms_days,
contract_length_months, liability_cap_multiplier, mfn_requested, custom_legal_terms,
custom_sla, approval_recorded, approver (optional). Blank numeric cell = missing.

Policy YAML keys (each optional; a missing key skips that rule):
    max_discount_pct_no_approval: {lt_25k, lt_100k, lt_500k, lt_2m, ge_2m}
    absolute_max_discount_pct, standard_payment_terms_max_days,
    max_contract_length_months_no_approval, max_liability_cap_multiplier,
    mfn_requires_approval, custom_legal_requires_approval, custom_sla_requires_approval

Usage:
    python3 scripts/policy_compliance_checker.py --deals deals.csv --policy policy.yaml
    python3 scripts/policy_compliance_checker.py --deals deals.csv --starter-policy --format json

Exit codes: 0 every deal compliant, 1 violations or invalid rows found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy_common import InputError, load_yaml_file, read_deals  # noqa: E402

# Starter policy, used only with --starter-policy. These are common planning heuristics,
# not an external benchmark; calibrate them to your own policy.
STARTER_POLICY: dict[str, Any] = {
    "max_discount_pct_no_approval": {"lt_25k": 10, "lt_100k": 15, "lt_500k": 20, "lt_2m": 25, "ge_2m": 30},
    "absolute_max_discount_pct": 50,
    "standard_payment_terms_max_days": 30,
    "mfn_requires_approval": True,
    "custom_legal_requires_approval": True,
    "custom_sla_requires_approval": True,
    "max_liability_cap_multiplier": 1.0,
    "max_contract_length_months_no_approval": 12,
}
POLICY_KEYS = set(STARTER_POLICY)
BRACKETS = [(25_000, "lt_25k"), (100_000, "lt_100k"), (500_000, "lt_500k"), (2_000_000, "lt_2m")]


def bracket_key(acv: float) -> str:
    for limit, key in BRACKETS:
        if acv < limit:
            return key
    return "ge_2m"


def fnum(x: float) -> str:
    return f"{x:g}"


def viol(deal: dict, rule: str, actual: Any, limit: Any, severity: str, fix: str) -> dict[str, Any]:
    return {"deal_id": deal["deal_id"], "line": deal["line"], "rule": rule, "actual": actual,
            "limit": limit, "severity": severity, "fix": fix}


def check_deal(d: dict[str, Any], policy: dict[str, Any], skipped: dict[str, int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    approved = bool(d.get("approval_recorded"))
    who = "record the approver in the CRM" if not approved else ""

    def skip(rule: str) -> None:
        skipped[rule] += 1

    # discount against the ACV bracket
    brackets = policy.get("max_discount_pct_no_approval")
    disc, acv = d.get("discount_pct"), d.get("acv")
    if disc is None:
        skip("discount (discount_pct blank)")
    elif not isinstance(brackets, dict):
        skip("discount bracket (policy key missing)")
    elif acv is None:
        skip("discount bracket (acv blank)")
    else:
        key = bracket_key(acv)
        lim = brackets.get(key)
        if lim is None:
            skip(f"discount bracket (policy lacks {key})")
        elif disc > lim and not approved:
            out.append(viol(d, "discount_over_bracket_no_approval", f"{fnum(disc)}% on ACV {acv:,.0f}", f"{fnum(lim)}% ({key})", "critical",
                            f"cut the discount to {fnum(lim)}% or {who}"))
    cap = policy.get("absolute_max_discount_pct")
    if disc is not None and cap is not None and disc > cap:
        out.append(viol(d, "discount_over_absolute_max", f"{fnum(disc)}%", f"{fnum(cap)}%", "critical",
                        f"cut the discount to {fnum(cap)}% or less; a recorded approval does not waive the absolute max, so anything higher needs a documented exception from the policy owners"))

    def numeric_rule(col: str, label: str, key: str, rule: str, sev: str, unit: str, fix_to: str) -> None:
        lim, val = policy.get(key), d.get(col)
        if lim is None:
            skip(f"{label} (policy key {key} missing)")
        elif val is None:
            skip(f"{label} ({col} blank or column absent)")
        elif val > lim and not approved:
            out.append(viol(d, rule, f"{fnum(val)}{unit}", f"{fnum(lim)}{unit}", sev, f"{fix_to} {fnum(lim)}{unit} or {who}"))

    numeric_rule("payment_terms_days", "payment terms", "standard_payment_terms_max_days", "payment_terms_over_standard_no_approval", "warning", " days", "move payment terms to")
    numeric_rule("contract_length_months", "contract length", "max_contract_length_months_no_approval", "contract_length_over_standard_no_approval", "warning", " months", "shorten the term to")
    numeric_rule("liability_cap_multiplier", "liability cap", "max_liability_cap_multiplier", "liability_cap_over_standard_no_approval", "critical", "x fees", "lower the cap to")

    for col, key, rule, sev, label in (
        ("mfn_requested", "mfn_requires_approval", "mfn_without_approval", "critical", "MFN"),
        ("custom_legal_terms", "custom_legal_requires_approval", "custom_legal_without_approval", "critical", "custom legal terms"),
        ("custom_sla", "custom_sla_requires_approval", "custom_sla_without_approval", "warning", "custom SLA"),
    ):
        needs, val = policy.get(key), d.get(col)
        if needs is None:
            skip(f"{label} (policy key {key} missing)")
        elif val is None:
            skip(f"{label} ({col} column absent)")
        elif val and needs and not approved:
            out.append(viol(d, rule, "yes", "approval required", sev, f"{who} or remove the {label}"))
    return out


def run(deals_path: str, policy: dict[str, Any], policy_label: str) -> dict[str, Any]:
    rows, invalid, header = read_deals(deals_path, ("deal_id", "acv", "discount_pct"))
    if not rows:
        raise InputError(f"no usable deal rows in {deals_path}: all {len(invalid)} rows invalid (first: {invalid[0]['problem']})")
    skipped: dict[str, int] = defaultdict(int)
    violations: list[dict[str, Any]] = []
    per_deal: dict[str, list] = {}
    for d in rows:
        v = check_deal(d, policy, skipped)
        violations += v
        per_deal[d["deal_id"]] = v
    by_rule: dict[str, int] = defaultdict(int)
    by_sev: dict[str, int] = defaultdict(int)
    for v in violations:
        by_rule[v["rule"]] += 1
        by_sev[v["severity"]] += 1
    non_comp = sum(1 for v in per_deal.values() if v)
    return {
        "policy": policy_label,
        "read": {"deals_parsed": len(rows), "rows_invalid": len(invalid), "columns": header},
        "invalid_rows": invalid,
        "not_assessed": dict(skipped),
        "aggregate": {
            "deals": len(rows), "compliant": len(rows) - non_comp, "non_compliant": non_comp,
            "compliance_rate_pct": round(100 * (len(rows) - non_comp) / len(rows), 1),
            "violations_by_rule": dict(by_rule), "violations_by_severity": dict(by_sev),
        },
        "violations": violations,
    }


def verdict(res: dict[str, Any]) -> tuple[str, int]:
    n = len(res["violations"]) + len(res["invalid_rows"])
    if n == 0:
        return f"PASS: {res['aggregate']['deals']} deals compliant", 0
    return f"FIX {n} issue{'s' if n != 1 else ''}: {len(res['violations'])} violations in {res['aggregate']['non_compliant']} deals, {len(res['invalid_rows'])} invalid rows", 1


def render_text(res: dict[str, Any]) -> str:
    line, _ = verdict(res)
    a = res["aggregate"]
    out = [line, "", f"Policy: {res['policy']}",
           f"Read: {res['read']['deals_parsed']} deals parsed, {res['read']['rows_invalid']} rows invalid. "
           f"Compliance rate {a['compliance_rate_pct']}% ({a['compliant']}/{a['deals']})."]
    if res["not_assessed"]:
        out.append("Not assessed (counted as unknown, not compliant): " + "; ".join(f"{k} x{v}" for k, v in res["not_assessed"].items()))
    for r in res["invalid_rows"]:
        out.append(f"INVALID line {r['line']} ({r['deal_id']}): {r['problem']}. Fix the cell and re-run.")
    for v in res["violations"]:
        out.append(f"[{v['severity']}] {v['deal_id']} (line {v['line']}) {v['rule']}: {v['actual']} vs limit {v['limit']}. Fix: {v['fix']}")
    if a["violations_by_rule"]:
        top = sorted(a["violations_by_rule"].items(), key=lambda x: -x[1])[:3]
        out += ["", "Next actions (most frequent first):"]
        for i, (rule, n) in enumerate(top, 1):
            out.append(f"{i}. {rule}: {n} deal(s)")
    out.append("")
    out.append(line)
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit deals against a commercial policy", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--deals", required=True, help="deals CSV")
    p.add_argument("--policy", help="policy YAML")
    p.add_argument("--starter-policy", action="store_true", help="use the built-in starter policy (heuristic values) instead of --policy")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    try:
        if args.policy and args.starter_policy:
            raise InputError("give --policy or --starter-policy, not both")
        if args.policy:
            policy = load_yaml_file(args.policy, "policy")
            if not POLICY_KEYS & set(policy):
                raise InputError(f"policy {args.policy} has none of the known keys: {', '.join(sorted(POLICY_KEYS))}")
            label = args.policy
        elif args.starter_policy:
            policy, label = STARTER_POLICY, "STARTER POLICY (heuristic values, not your policy)"
        else:
            raise InputError("no policy: pass --policy policy.yaml, or --starter-policy to use the built-in heuristic values")
        res = run(args.deals, policy, label)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps({**res, "verdict": verdict(res)[0]}, indent=2, default=str) if fmt == "json" else render_text(res)
    if args.output:
        Path(args.output).write_text(out + "\n")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return verdict(res)[1]


if __name__ == "__main__":
    sys.exit(main())
