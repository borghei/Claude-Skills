#!/usr/bin/env python3
"""License Analyzer - find Atlassian seats that can be recovered.

Reads a JSON export (see --example), lists inactive and never-active users per
product with a concrete action each, and prices the recoverable seats when
`cost_per_user_month` is given. Nothing is assumed: a missing cost, seat count
or date is reported as missing, never scored as zero.

Usage:
    python3 license_analyzer.py usage.json
    python3 license_analyzer.py --usage usage.json --format json
    python3 license_analyzer.py --example
    cat file.json | python3 license_analyzer.py -

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

INACTIVE_DAYS = 90        # internal heuristic, not an Atlassian rule
LOW_UTILISATION_PCT = 70  # internal heuristic


class BadInput(Exception):
    pass


def parse_date(s):
    if not isinstance(s, str):
        raise ValueError("not a string")
    return datetime.strptime(s.strip()[:10], "%Y-%m-%d")


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(path):
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except OSError as exc:
        raise BadInput(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise BadInput(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise BadInput("top level must be a JSON object (see --example)")
    products = data.get("products")
    if not isinstance(products, list) or not products:
        raise BadInput("'products' must be a non-empty list (see --example)")
    for i, p in enumerate(products):
        if not isinstance(p, dict) or not isinstance(p.get("users"), list):
            raise BadInput(f"products[{i}] needs a 'users' list (see --example)")
        if any(not isinstance(u, dict) for u in p["users"]):
            raise BadInput(f"products[{i}].users must be objects")
        if "total_licenses" in p and not num(p["total_licenses"]):
            raise BadInput(f"products[{i}].total_licenses must be a number")
    if not any(p["users"] for p in products):
        raise BadInput("no users listed under any product; nothing to analyse (see --example)")
    if data.get("as_of") is not None:
        try:
            parse_date(data["as_of"])
        except ValueError:
            raise BadInput(f"'as_of' must be YYYY-MM-DD, got {data['as_of']!r}")
    return data


def who(u):
    return u.get("email") or u.get("name") or "unknown user"


def analyze(data):
    dated = []
    for p in data["products"]:
        for u in p["users"]:
            try:
                dated.append(parse_date(u.get("last_active")))
            except ValueError:
                pass
    if data.get("as_of"):
        today, basis = parse_date(data["as_of"]), "as_of"
    elif dated:
        today, basis = max(dated), "latest last_active in the file"
    else:
        today, basis = None, "none (no dates in file)"

    findings, products, total_cost, total_save = [], [], 0.0, 0.0
    cost_known_all = True
    for p in data["products"]:
        name = p.get("name", "Unnamed product")
        cost = p.get("cost_per_user_month")
        cost = cost if num(cost) else None
        total = p.get("total_licenses") if num(p.get("total_licenses")) else None
        users = p["users"]
        inactive, never, unparsed, active = [], [], [], 0
        for u in users:
            la = u.get("last_active")
            if la in (None, ""):
                never.append(u)
                continue
            try:
                d = parse_date(la)
            except ValueError:
                unparsed.append(u)
                continue
            if today is not None and (today - d).days > INACTIVE_DAYS:
                u["_days"] = (today - d).days
                inactive.append(u)
            else:
                active += 1
        in_use = p.get("licenses_in_use")
        in_use = in_use if num(in_use) else None
        partial = in_use is None and total and len(users) < 0.5 * total
        used = in_use if in_use is not None else len(users)
        util = round(used / total * 100, 1) if total else None
        recoverable = len(inactive) + len(never)
        loc = f"products[{name}]"

        for u in sorted(inactive, key=lambda x: -x["_days"]):
            findings.append({
                "id": "LIC-INACTIVE", "severity": "Medium", "where": loc,
                "found": f"{who(u)} last active {u.get('last_active')} ({u['_days']} days before {today:%Y-%m-%d}; threshold >{INACTIVE_DAYS} days, internal heuristic)",
                "fix": f"Confirm with their manager, then remove {who(u)} from {name} (admin.atlassian.com > Products > {name} > Users)."})
        for u in never:
            findings.append({
                "id": "LIC-NEVER-ACTIVE", "severity": "Medium", "where": loc,
                "found": f"{who(u)} has no last_active value (never signed in, or the export omits it)",
                "fix": f"Check the invite date for {who(u)}; if older than {INACTIVE_DAYS} days, remove the seat."})
        for u in unparsed:
            findings.append({
                "id": "LIC-BAD-DATE", "severity": "Low", "where": loc,
                "found": f"{who(u)} has unparseable last_active {u.get('last_active')!r}; not counted as active or inactive",
                "fix": "Re-export with dates formatted YYYY-MM-DD."})
        if partial:
            findings.append({
                "id": "LIC-PARTIAL-EXPORT", "severity": "Medium", "where": loc,
                "found": f"{len(users)} users listed for {total} licences (<50%): export looks partial",
                "fix": f"Add \"licenses_in_use\" for {name} from the admin console before resizing."})
        elif util is not None and util < LOW_UTILISATION_PCT:
            findings.append({
                "id": "LIC-LOW-UTILISATION", "severity": "Medium", "where": loc,
                "found": f"{used} of {total} licences in use ({util}%; threshold <{LOW_UTILISATION_PCT}%, internal heuristic)",
                "fix": f"Reduce {name} from {total} to about {used} licences at next renewal."})
        if cost is None:
            cost_known_all = False
        annual = cost * used * 12 if cost is not None else None
        save = cost * recoverable * 12 if cost is not None else None
        if annual is not None:
            total_cost += annual
            total_save += save
        products.append({
            "product": name, "tier": p.get("tier"), "licenses_total": total,
            "licenses_used": used, "utilisation_pct": util,
            "users_listed": len(users), "active": active,
            "inactive_90d": len(inactive), "never_active": len(never),
            "unparseable_dates": len(unparsed), "recoverable_seats": recoverable,
            "annual_cost": round(annual, 2) if annual is not None else None,
            "potential_annual_savings": round(save, 2) if save is not None else None,
            "cost_missing": cost is None, "partial_export": bool(partial)})
        if cost is None and recoverable:
            findings.append({
                "id": "LIC-NO-COST", "severity": "Low", "where": loc,
                "found": f"{recoverable} recoverable seats but no cost_per_user_month; savings not computed",
                "fix": f"Add \"cost_per_user_month\" for {name}."})

    order = {"High": 0, "Medium": 1, "Low": 2}
    findings.sort(key=lambda f: order[f["severity"]])
    n = len(findings)
    actions = []
    if any(f["id"] in ("LIC-INACTIVE", "LIC-NEVER-ACTIVE") for f in findings):
        actions.append("Remove or confirm the inactive and never-active seats listed.")
    if any(f["id"] == "LIC-PARTIAL-EXPORT" for f in findings):
        actions.append("Re-export with licenses_in_use before any downsize decision.")
    if any(f["id"] == "LIC-LOW-UTILISATION" for f in findings):
        actions.append("Right-size licence counts at the next renewal.")
    return {
        "organization": data.get("organization"), "as_of": today.strftime("%Y-%m-%d") if today else None,
        "as_of_basis": basis,
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "read": {"products": len(products), "users": sum(p["users_listed"] for p in products)},
        "total_annual_cost": round(total_cost, 2) if cost_known_all else None,
        "total_potential_savings": round(total_save, 2) if cost_known_all else None,
        "cost_note": None if cost_known_all else "some products lack cost_per_user_month; totals omitted",
        "products": products, "findings": findings, "next_actions": actions[:3]}


def print_report(r):
    print(f"License Analysis: {r['organization'] or '(unnamed)'}")
    asof = r["as_of"] or "unknown date"
    print(f"As of {asof} (basis: {r['as_of_basis']}); read {r['read']['products']} product(s), {r['read']['users']} user(s)")
    if r["total_annual_cost"] is not None:
        print(f"Annual cost ${r['total_annual_cost']:,.0f}; recoverable ${r['total_potential_savings']:,.0f}/yr")
    elif r["cost_note"]:
        print(r["cost_note"])
    for p in r["products"]:
        u = f"{p['utilisation_pct']}%" if p["utilisation_pct"] is not None else "n/a"
        tot = p["licenses_total"] if p["licenses_total"] is not None else "n/a"
        print(f"  {p['product']}: {p['licenses_used']}/{tot} licences ({u}); active {p['active']}, inactive {p['inactive_90d']}, never {p['never_active']}")
    for f in r["findings"]:
        print(f"\n[{f['severity']}] {f['id']} {f['where']}\n  Found: {f['found']}\n  Fix:   {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


EXAMPLE = {
    "organization": "Acme Corp", "as_of": "2026-03-21",
    "products": [{"name": "Jira", "tier": "Premium", "cost_per_user_month": 14,
                  "total_licenses": 100, "licenses_in_use": 62,
                  "users": [{"name": "Alice", "email": "alice@acme.com", "last_active": "2026-03-20"},
                            {"name": "Carol", "email": "carol@acme.com", "last_active": "2025-11-01"},
                            {"name": "Dave", "email": "dave@acme.com", "last_active": None}]}]}


def main():
    ap = argparse.ArgumentParser(description="Find recoverable Atlassian licence seats from a JSON usage export.")
    ap.add_argument("input", nargs="?", help="usage JSON file")
    ap.add_argument("--usage", dest="usage", help="usage JSON file (same as positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = ap.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.usage or a.input
    if not path:
        raise BadInput("no input file given (use --example to see the format)")
    r = analyze(load(path))
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BadInput as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
