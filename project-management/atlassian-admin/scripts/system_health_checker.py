#!/usr/bin/env python3
"""System Health Checker - compare Atlassian instance metrics to thresholds.

Reads a JSON export (see --example). A metric that is absent is listed as
"not assessed"; it is never treated as 0 and never reported healthy. The
thresholds are internal heuristics, not Atlassian limits.

Usage:
    python3 system_health_checker.py health.json
    python3 system_health_checker.py --health health.json --format json
    python3 system_health_checker.py --example
    cat file.json | python3 system_health_checker.py -

Exit codes: 0 all assessed metrics OK, 1 warnings or critical, 2 unusable input.
"""

import argparse
import json
import sys

# (warning, critical) - internal heuristics
THRESHOLDS = {
    "storage": (75, 90, "%", "Archive inactive projects/spaces and purge large attachments (admin.atlassian.com > Products > Storage), or buy more storage."),
    "api_rate": (70, 90, "%", "Find the heaviest API consumers in the integration/app logs; add caching or batching, or raise the limit."),
    "response_time": (2000, 5000, "ms", "Check slow JQL/CQL filters and recently installed apps; disable apps one at a time and re-measure."),
    "error_rate": (1, 5, "%", "Review the error log for the failing endpoint or app and fix or disable it."),
    "automation": (80, 95, "%", "Disable or tighten the noisiest automation rules; Cloud allowances are pooled org-wide, so check other apps drawing on the pool."),
}


class BadInput(Exception):
    pass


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
    prods = data.get("products")
    if not isinstance(prods, list) or not prods:
        raise BadInput("'products' must be a non-empty list (see --example)")
    for i, p in enumerate(prods):
        if not isinstance(p, dict) or not isinstance(p.get("metrics"), dict):
            raise BadInput(f"products[{i}] needs a 'metrics' object (see --example)")
        for k, v in p["metrics"].items():
            if not num(v):
                raise BadInput(f"products[{i}].metrics.{k} must be a number, got {v!r}")
            if v < 0:
                raise BadInput(f"products[{i}].metrics.{k} is negative ({v})")
    return data


def pct(m, used_key, total_key):
    if used_key in m and m.get(total_key):
        return round(m[used_key] / m[total_key] * 100, 1)
    return None


def analyze(data):
    results, findings, na = [], [], []
    for p in data["products"]:
        name = p.get("name", "Unnamed product")
        m = p["metrics"]
        values = {
            "storage": pct(m, "storage_used_gb", "storage_total_gb"),
            "api_rate": pct(m, "api_rate_used", "api_rate_limit"),
            "response_time": m.get("avg_response_ms"),
            "error_rate": m.get("error_rate_pct"),
            "automation": pct(m, "automation_used_monthly", "automation_limit_monthly"),
        }
        raw = {
            "storage": f"{m.get('storage_used_gb')} of {m.get('storage_total_gb')} GB",
            "api_rate": f"{m.get('api_rate_used')} of {m.get('api_rate_limit')} calls",
            "response_time": f"avg_response_ms {m.get('avg_response_ms')}",
            "error_rate": f"error_rate_pct {m.get('error_rate_pct')}",
            "automation": f"{m.get('automation_used_monthly')} of {m.get('automation_limit_monthly')} steps/month",
        }
        checks, status = {}, "HEALTHY"
        for k, v in values.items():
            if v is None:
                checks[k] = {"status": "NOT ASSESSED", "value": None}
                na.append(f"{name}: {k}")
                continue
            w, c, unit, fix = THRESHOLDS[k]
            st = "CRITICAL" if v >= c else "WARNING" if v >= w else "OK"
            checks[k] = {"status": st, "value": v, "unit": unit}
            if st != "OK":
                findings.append({
                    "id": f"HEALTH-{k.upper().replace('_', '-')}",
                    "severity": "High" if st == "CRITICAL" else "Medium",
                    "where": name,
                    "found": f"{raw[k]} = {v}{unit}; {st.lower()} at {c if st == 'CRITICAL' else w}{unit} (internal heuristic)",
                    "fix": fix})
                if st == "CRITICAL" or status == "HEALTHY":
                    status = st
        if all(c["status"] == "NOT ASSESSED" for c in checks.values()):
            status = "NOT ASSESSED"
        results.append({"product": name, "status": status, "checks": checks,
                        "usage": {k: m[k] for k in ("active_users_daily", "active_users_monthly",
                                                    "issues_created_30d", "pages_created_30d") if k in m}})
    if all(c["status"] == "NOT ASSESSED" for r_ in results for c in r_["checks"].values()):
        raise BadInput("no metric could be assessed in any product (see --example for metric names)")
    findings.sort(key=lambda f: 0 if f["severity"] == "High" else 1)
    n = len(findings)
    actions, seen = [], set()
    for f in findings:
        if f["fix"] not in seen and len(actions) < 3:
            seen.add(f["fix"])
            actions.append(f"{f['where']}: {f['fix']}")
    return {"organization": data.get("organization"),
            "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
            "read": {"products": len(results)}, "not_assessed": na,
            "products": results, "findings": findings, "next_actions": actions}


def print_report(r):
    print(f"System Health: {r['organization'] or '(unnamed)'}  ({r['read']['products']} product(s))")
    for p in r["products"]:
        print(f"  [{p['status']}] {p['product']}")
        for k, c in p["checks"].items():
            v = "-" if c["value"] is None else f"{c['value']}{c['unit']}"
            print(f"    {k:14} {v:>10}  {c['status']}")
    if r["not_assessed"]:
        print("Not assessed (metric absent from file): " + "; ".join(r["not_assessed"]))
    for f in r["findings"]:
        print(f"\n[{f['severity']}] {f['id']} ({f['where']})\n  Found: {f['found']}\n  Fix:   {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


EXAMPLE = {"organization": "Acme Corp", "products": [{"name": "Jira", "metrics": {
    "storage_total_gb": 50, "storage_used_gb": 38, "api_rate_limit": 100000, "api_rate_used": 72000,
    "avg_response_ms": 1200, "error_rate_pct": 0.3, "automation_limit_monthly": 48000,
    "automation_used_monthly": 43200, "active_users_daily": 85, "active_users_monthly": 120}}]}


def main():
    ap = argparse.ArgumentParser(description="Compare Atlassian instance health metrics to thresholds.")
    ap.add_argument("input", nargs="?", help="health JSON file")
    ap.add_argument("--health", dest="health", help="health JSON file (same as positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = ap.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.health or a.input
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
