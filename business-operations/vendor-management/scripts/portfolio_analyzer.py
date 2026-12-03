#!/usr/bin/env python3
"""Analyse a vendor portfolio for renewal risk, spend concentration and risk tier.

Computes days to each renewal and notice deadline, flags contracts about to
auto-renew unchallenged, derives risk tiers from data sensitivity and business
criticality, measures concentration with a Herfindahl index, and identifies
consolidation candidates.

Usage:
    python3 portfolio_analyzer.py assets/sample_portfolio.json
    python3 portfolio_analyzer.py --input assets/sample_portfolio.json --format json

Exit codes: 0 clean, 1 findings (urgent renewals, concentration, unowned contracts),
2 unusable input.
"""

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List

# Risk contributions. Data sensitivity and business criticality dominate because
# they determine blast radius, not spend.
DATA_RISK = {"pii": 3, "phi": 4, "financial": 3, "confidential": 2, "internal": 1, "public": 0}
CRITICALITY_RISK = {"critical": 4, "high": 3, "medium": 2, "low": 1}

# Renewal windows in days.
NOTICE_URGENT_DAYS = 30
RENEWAL_HORIZON_DAYS = 120

# Herfindahl-Hirschman index thresholds on category spend share.
HHI_CONCENTRATED = 2500
HHI_MODERATE = 1500

# A category with this many vendors is a consolidation candidate.
CONSOLIDATION_VENDOR_COUNT = 3

# Single-vendor share of total spend that counts as a dependency (internal heuristic).
SINGLE_VENDOR_SHARE = 0.25


def risk_tier(vendor: Dict[str, Any]) -> Dict[str, Any]:
    """Derive a risk tier from data sensitivity, criticality and substitutability."""
    for key in ("data_classification", "business_criticality"):
        if key not in vendor:
            raise ValueError(f"vendor '{vendor.get('name')}' is missing '{key}' (no default is assumed)")
    data_class = str(vendor["data_classification"]).lower()
    criticality = str(vendor["business_criticality"]).lower()
    if data_class not in DATA_RISK:
        raise ValueError(
            f"vendor '{vendor.get('name')}' has data_classification '{data_class}'; "
            f"expected one of {sorted(DATA_RISK)}"
        )
    if criticality not in CRITICALITY_RISK:
        raise ValueError(
            f"vendor '{vendor.get('name')}' has business_criticality '{criticality}'; "
            f"expected one of {sorted(CRITICALITY_RISK)}"
        )

    score = DATA_RISK[data_class] + CRITICALITY_RISK[criticality]
    drivers = [f"data: {data_class}", f"criticality: {criticality}"]
    # Optional modifiers: only counted when the input says so; an absent field adds nothing.
    if vendor.get("has_alternative") is False:
        score += 2
        drivers.append("no ready alternative")
    if vendor.get("network_access") is True:
        score += 2
        drivers.append("network access to our systems")
    if vendor.get("subprocessors") is True:
        score += 1
        drivers.append("uses subprocessors")
    if vendor.get("non_adequate_jurisdiction") is True:
        score += 1
        drivers.append("non-adequate jurisdiction")
    if vendor.get("small_vendor") is True:
        score += 1
        drivers.append("vendor under 20 people")

    tier = (
        "TIER 1 (critical)" if score >= 8
        else "TIER 2 (high)" if score >= 6
        else "TIER 3 (moderate)" if score >= 4
        else "TIER 4 (low)"
    )
    return {"tier": tier, "risk_score": score, "risk_drivers": drivers}


def renewal_status(vendor: Dict[str, Any], as_of: date) -> Dict[str, Any]:
    """Compute days to renewal and to the notice deadline, with an action flag."""
    raw = vendor.get("renewal_date")
    if not raw:
        raise ValueError(f"vendor '{vendor.get('name')}' is missing 'renewal_date'")
    try:
        renewal = date.fromisoformat(str(raw))
    except ValueError as exc:
        raise ValueError(
            f"vendor '{vendor.get('name')}' has renewal_date '{raw}'; expected YYYY-MM-DD"
        ) from exc

    if "notice_days" not in vendor or "auto_renew" not in vendor:
        raise ValueError(f"vendor '{vendor.get('name')}' needs 'notice_days' and 'auto_renew' (no default is assumed)")
    notice_days = int(vendor["notice_days"])
    if notice_days < 0:
        raise ValueError(f"vendor '{vendor.get('name')}' has negative notice_days")
    days_to_renewal = (renewal - as_of).days
    days_to_notice = days_to_renewal - notice_days
    if not isinstance(vendor["auto_renew"], bool):
        raise ValueError(f"vendor '{vendor.get('name')}' auto_renew must be true or false")
    auto_renew = vendor["auto_renew"]

    action = (
        "LOCKED — notice window missed, auto-renews" if days_to_notice < 0 and auto_renew
        else "EXPIRED NOTICE — renegotiate or expect lapse" if days_to_notice < 0
        else f"ACT NOW — {days_to_notice}d to notice deadline"
        if days_to_notice <= NOTICE_URGENT_DAYS
        else "PREPARE — inside renewal horizon" if days_to_renewal <= RENEWAL_HORIZON_DAYS
        else "monitor"
    )

    return {
        "renewal_date": str(renewal),
        "days_to_renewal": days_to_renewal,
        "notice_days": notice_days,
        "days_to_notice_deadline": days_to_notice,
        "notice_deadline": str(renewal - timedelta(days=notice_days)),
        "auto_renew": auto_renew,
        "action": action,
    }


def concentration(vendors: List[Dict[str, Any]], total: float) -> Dict[str, Any]:
    """Compute spend shares and a Herfindahl-Hirschman index by category."""
    by_category: Dict[str, Dict[str, Any]] = {}
    for v in vendors:
        cat = v.get("category", "uncategorised")
        bucket = by_category.setdefault(cat, {"spend": 0.0, "vendors": []})
        bucket["spend"] += v["annual_spend"]
        bucket["vendors"].append(v["name"])

    hhi = 0.0
    for bucket in by_category.values():
        share = bucket["spend"] / total if total else 0.0
        bucket["share"] = round(share, 3)
        bucket["spend"] = round(bucket["spend"], 0)
        bucket["vendor_count"] = len(bucket["vendors"])
        hhi += (share * 100) ** 2

    band = (
        "CONCENTRATED" if hhi >= HHI_CONCENTRATED
        else "MODERATE" if hhi >= HHI_MODERATE
        else "DIVERSE"
    )
    return {"by_category": by_category, "hhi": round(hhi, 0), "band": band}


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Produce the full portfolio analysis as of the supplied date."""
    raw_vendors = data.get("vendors", [])
    if not raw_vendors:
        raise ValueError("input JSON needs a non-empty 'vendors' array")
    as_of_raw = data.get("as_of")
    if not as_of_raw:
        raise ValueError("input JSON needs an 'as_of' date (YYYY-MM-DD) so results are reproducible")
    try:
        as_of = date.fromisoformat(str(as_of_raw))
    except ValueError as exc:
        raise ValueError(f"'as_of' is '{as_of_raw}'; expected YYYY-MM-DD") from exc

    vendors: List[Dict[str, Any]] = []
    for v in raw_vendors:
        if not isinstance(v, dict) or not v.get("name"):
            raise ValueError("every vendor needs a 'name'")
        if "annual_spend" not in v:
            raise ValueError(f"vendor '{v['name']}' is missing 'annual_spend'")
        spend = float(v["annual_spend"])
        if spend < 0:
            raise ValueError(f"vendor '{v.get('name')}' has negative annual_spend")
        record = {"name": v.get("name", "unnamed"), "annual_spend": spend,
                  "category": v.get("category") or "uncategorised",
                  "owner": v.get("owner") or "unassigned"}
        record.update(risk_tier(v))
        record.update(renewal_status(v, as_of))
        vendors.append(record)

    total = sum(v["annual_spend"] for v in vendors)
    for v in vendors:
        v["spend_share"] = round(v["annual_spend"] / total, 3) if total else 0.0

    conc = concentration(vendors, total)

    consolidation = [
        {
            "category": cat,
            "vendor_count": b["vendor_count"],
            "combined_spend": b["spend"],
            "vendors": b["vendors"],
        }
        for cat, b in conc["by_category"].items()
        if b["vendor_count"] >= CONSOLIDATION_VENDOR_COUNT
    ]
    consolidation.sort(key=lambda c: -c["combined_spend"])

    urgent = [v for v in vendors if v["action"].startswith(("ACT NOW", "LOCKED", "EXPIRED"))]
    upcoming = sorted(
        [v for v in vendors if 0 <= v["days_to_renewal"] <= RENEWAL_HORIZON_DAYS],
        key=lambda v: v["days_to_renewal"],
    )

    findings: List[Dict[str, str]] = []
    for v in urgent:
        deadline = v["notice_deadline"]
        if v["action"].startswith("LOCKED"):
            fix = (f"Notice date {deadline} has passed. Ask the vendor in writing for a short extension or "
                   "a renegotiation before renewal, and check the signed contract for a termination-for-convenience clause.")
        elif v["action"].startswith("EXPIRED"):
            fix = f"Notice date {deadline} has passed and it does not auto-renew: open the renewal talk now or plan the lapse."
        else:
            fix = f"Decide renew / renegotiate / exit and serve notice by {deadline} if there is any doubt."
        findings.append(finding(
            v["name"],
            f"{v['name']}: {v['action']} ({v['annual_spend']:,.0f}/year, renews {v['renewal_date']}, {v['notice_days']}d notice).",
            f"notice deadline within {NOTICE_URGENT_DAYS} days or already passed (internal heuristic)",
            fix))
    top = max(vendors, key=lambda v: v["annual_spend"])
    if top["spend_share"] > SINGLE_VENDOR_SHARE:
        findings.append(finding(
            top["name"],
            f"{top['name']} is {top['spend_share']:.0%} of total vendor spend ({top['annual_spend']:,.0f} of {total:,.0f}).",
            f"single-vendor share above {SINGLE_VENDOR_SHARE:.0%} (internal heuristic)",
            f"Qualify a second source for '{top['category']}' or trade volume for a price cap at the next renewal ({top['renewal_date']})."))
    if conc["band"] == "CONCENTRATED":
        findings.append(finding(
            "portfolio",
            f"Category spend is concentrated (HHI {conc['hhi']:.0f}).",
            f"HHI at or above {HHI_CONCENTRATED} (bands borrowed from the 2010 US merger-guideline HHI scale; used here as a heuristic)",
            "Review the largest category for a second source; keep an exit plan for each vendor in it."))
    for c in consolidation:
        findings.append(finding(
            c["category"],
            f"{c['vendor_count']} vendors in '{c['category']}' totalling {c['combined_spend']:,.0f}/year: {', '.join(c['vendors'])}.",
            f"{CONSOLIDATION_VENDOR_COUNT}+ vendors in one category (internal heuristic)",
            f"Pick one primary vendor for '{c['category']}' and let the others lapse at their next notice deadlines."))
    unowned = [v["name"] for v in vendors if v["owner"] == "unassigned"]
    if unowned:
        findings.append(finding(
            ", ".join(unowned),
            f"No internal owner assigned: {', '.join(unowned)}.",
            "every contract needs a named owner (unowned contracts auto-renew by default)",
            "Set the 'owner' field for each, naming the person who will serve notice."))
    tier1 = [v["name"] for v in vendors if v["tier"].startswith("TIER 1")]
    notes = []
    if tier1:
        notes.append(f"{len(tier1)} Tier 1 vendor(s) need an annual security review and a tested exit plan: {', '.join(tier1)}.")


    tier_counts: Dict[str, int] = {}
    for v in vendors:
        tier_counts[v["tier"]] = tier_counts.get(v["tier"], 0) + 1

    return {
        "as_of": str(as_of),
        "vendor_count": len(vendors),
        "total_annual_spend": round(total, 0),
        "vendors": sorted(vendors, key=lambda v: -v["annual_spend"]),
        "tier_counts": tier_counts,
        "concentration": conc,
        "consolidation_candidates": consolidation,
        "renewals_in_horizon": [
            {"name": v["name"], "days_to_renewal": v["days_to_renewal"], "action": v["action"]}
            for v in upcoming
        ],
        "findings": findings,
        "notes": notes,
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the portfolio analysis as JSON or a human-readable report."""
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    print(f"VENDOR PORTFOLIO — as of {result['as_of']}")
    print("=" * 84)
    print(
        f"{result['vendor_count']} vendors | {result['total_annual_spend']:,.0f} annual spend | "
        f"concentration {result['concentration']['band']} (HHI {result['concentration']['hhi']:.0f})"
    )
    print()
    print(f"{'Vendor':<24}{'Category':<14}{'Annual':>12}{'Share':>7}  {'Tier':<18}Renewal")
    print("-" * 84)
    for v in result["vendors"]:
        print(
            f"{v['name'][:23]:<24}{v['category'][:13]:<14}{v['annual_spend']:>12,.0f}"
            f"{v['spend_share']:>7.0%}  {v['tier']:<18}{v['days_to_renewal']:>4}d"
        )
    print("-" * 84)
    print()
    print("RISK TIERS: " + " | ".join(f"{t} {c}" for t, c in sorted(result["tier_counts"].items())))
    print()
    print("RENEWALS IN HORIZON")
    for r in result["renewals_in_horizon"] or []:
        print(f"  {r['name'][:26]:<28}{r['days_to_renewal']:>4}d   {r['action']}")
    if not result["renewals_in_horizon"]:
        print("  none within the horizon")
    print_findings(result)


def run(parser_desc: str, sample: str, analyse_fn, output_fn) -> None:
    """Shared command line: positional or --input, --format/--json, exit 0/1/2."""
    parser = argparse.ArgumentParser(
        description=parser_desc,
        epilog="Exit codes: 0 clean, 1 findings to act on, 2 unusable input.",
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help=f"JSON file (see assets/{sample})")
    parser.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    path = args.input_opt or args.input_pos
    if not path:
        print("Error: no input file given (pass a JSON file path)", file=sys.stderr)
        sys.exit(2)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level of the JSON must be an object")
        result = analyse_fn(data)
    except FileNotFoundError:
        print(f"Error: input file not found: {path}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as exc:
        print(f"Error: {path} is not valid JSON ({exc})", file=sys.stderr)
        sys.exit(2)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        print(f"Error: unusable input in {path}: {exc}", file=sys.stderr)
        sys.exit(2)
    fmt = "json" if args.json else args.format
    output_fn(result, fmt)
    sys.exit(1 if result["findings"] else 0)


def finding(subject: str, issue: str, rule: str, fix: str) -> Dict[str, str]:
    """One grounded finding: what was read, which rule it broke, and the fix."""
    return {"subject": subject, "issue": issue, "rule": rule, "fix": fix}


def print_findings(result: Dict[str, Any]) -> None:
    """Print findings with their fixes and one verdict line."""
    findings = result["findings"]
    if findings:
        print()
        print("FINDINGS")
        for i, f in enumerate(findings, 1):
            print(f"  {i}. {f['issue']}")
            print(f"     Rule: {f['rule']}")
            print(f"     Fix:  {f['fix']}")
    for n in result.get("notes", []):
        print(f"  note: {n}")
    print()
    print(f"FIX {len(findings)} issue(s)" if findings else "PASS: no findings")


def main() -> None:
    run("Analyse a vendor portfolio for renewal risk, concentration and risk tier.",
        "sample_portfolio.json", analyse, output)


if __name__ == "__main__":
    main()
