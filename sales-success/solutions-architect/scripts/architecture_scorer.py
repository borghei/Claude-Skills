#!/usr/bin/env python3
"""Score a proposed solution architecture from per-control ratings (0-10).

Reads one row per architecture (CSV or JSON). Each control (for example
encryption, auto_scaling) is a 0-10 rating supplied by the architect.
Missing controls are reported as missing and excluded from the score;
they are never counted as zero. The weights and the 5/7/8 cut-offs are
internal heuristics, not an external benchmark.

Usage:
    python scripts/architecture_scorer.py architecture.json
    python scripts/architecture_scorer.py --input architecture.csv --format json --threshold 70

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import sys

from common import InputError, load_rows, pick, to_number

DIMENSIONS = {
    "scalability": (0.20, ["horizontal_scaling", "auto_scaling", "load_balancing", "data_partitioning"]),
    "security": (0.20, ["authentication", "authorization", "encryption", "audit_logging"]),
    "integration": (0.15, ["api_design", "event_driven", "data_consistency", "error_handling"]),
    "reliability": (0.15, ["high_availability", "disaster_recovery", "monitoring", "failover"]),
    "performance": (0.15, ["response_time", "throughput", "caching", "optimization"]),
    "maintainability": (0.15, ["modularity", "documentation", "deployment", "testing"]),
}
ALL_FIELDS = [f for _, fs in DIMENSIONS.values() for f in fs]

FIXES = {
    "horizontal_scaling": "make the stateless tier horizontally scalable (no local session or file state) and load-test two instances",
    "auto_scaling": "add an autoscaling policy on CPU or queue depth with min/max instance counts",
    "load_balancing": "put a load balancer with health checks in front of every tier that has 2+ instances",
    "data_partitioning": "define a partition/shard key and a tenant or region data-isolation boundary",
    "authentication": "enable SSO (SAML 2.0 or OIDC) with MFA for all admin and user logins",
    "authorization": "implement role-based access control with resource-level permissions and a deny-by-default rule",
    "encryption": "enable AES-256 at rest and TLS 1.2+ in transit, with managed key rotation",
    "audit_logging": "log every authentication, permission and data-export event to an append-only store with a retention period",
    "api_design": "publish a versioned OpenAPI spec with pagination, idempotency keys and rate limits",
    "event_driven": "add an event bus or webhooks for state changes so integrations do not poll",
    "data_consistency": "document the consistency model per integration and add idempotent retries or reconciliation jobs",
    "error_handling": "define error codes, retry with backoff and a dead-letter queue for failed messages",
    "high_availability": "deploy across 2+ availability zones with no single-instance component",
    "disaster_recovery": "write a DR plan with stated RPO/RTO and run one restore test",
    "monitoring": "add metrics, logs and alerting on latency, error rate and saturation with an on-call route",
    "failover": "automate failover for the database and stateless tier and rehearse it once",
    "response_time": "set a P95 latency target per endpoint and measure it in the POC",
    "throughput": "load-test to 3x the stated peak and record the saturation point",
    "caching": "add a cache for read-heavy lookups with explicit TTLs and invalidation rules",
    "optimization": "profile the top 5 slowest queries or endpoints and fix them before the POC review",
    "modularity": "split components along stable interfaces so each can be deployed and replaced independently",
    "documentation": "write architecture, runbook and API documentation and attach it to the proposal",
    "deployment": "automate deployment through CI/CD with a one-step rollback",
    "testing": "add automated unit, integration and load tests and report coverage",
}

# Compliance mappings are an internal checklist of the controls each framework
# commonly requires. They are a screening aid, not an audit.
COMPLIANCE = {
    "soc2": ["encryption", "audit_logging", "authentication", "authorization", "monitoring"],
    "hipaa": ["encryption", "audit_logging", "authentication", "authorization", "data_partitioning"],
    "gdpr": ["encryption", "data_partitioning", "audit_logging", "documentation"],
    "pci_dss": ["encryption", "authentication", "audit_logging", "monitoring", "failover"],
    "fedramp": ["encryption", "authentication", "authorization", "audit_logging", "monitoring", "disaster_recovery"],
}

LABELS = [(40, "Inadequate"), (55, "Below standard"), (70, "Acceptable"), (85, "Strong"), (101, "Excellent")]


def score_row(row, threshold):
    name = pick(row, "name", "project", "customer") or "unnamed"
    findings = []
    scores = {}
    unreadable = 0
    for f in ALL_FIELDS:
        raw = pick(row, f)
        if raw is None:
            continue
        n = to_number(raw)
        if n is None or not 0 <= n <= 10:
            unreadable += 1
            findings.append({"rule": "rating-invalid", "quote": f"{f}={raw}",
                             "threshold": "number 0-10",
                             "fix": f"set {f} to a 0-10 rating (0 = absent, 10 = best practice)"})
            continue
        scores[f] = n

    dims = {}
    num = den = 0.0
    for dim, (weight, fields) in DIMENSIONS.items():
        have = [scores[f] for f in fields if f in scores]
        if have:
            avg = sum(have) / len(have)
            dims[dim] = {"score": round(avg, 2), "fields_rated": len(have), "fields_total": len(fields)}
            num += avg * weight
            den += weight
        else:
            dims[dim] = {"score": None, "fields_rated": 0, "fields_total": len(fields)}
    for f in ALL_FIELDS:
        if f not in scores and pick(row, f) is None:
            findings.append({"rule": "rating-missing", "quote": f"{f} not provided",
                             "threshold": "every control rated 0-10",
                             "fix": f"rate {f}: {FIXES[f]}"})
    overall = round(num / den * 10, 1) if den else None

    for f, s in scores.items():
        if s < 5:
            findings.append({"rule": "control-weak", "quote": f"{f}={s:g}",
                             "threshold": "< 5 of 10 (internal heuristic)", "fix": FIXES[f]})

    comp_key = str(pick(row, "compliance", "compliance_framework") or "").lower().strip().replace("-", "_").replace(" ", "_")
    compliance = None
    if comp_key:
        if comp_key in COMPLIANCE:
            gaps = []
            for f in COMPLIANCE[comp_key]:
                if scores.get(f, -1) < 7:
                    gaps.append(f)
                    cur = f"{f}={scores[f]:g}" if f in scores else f"{f} not rated"
                    findings.append({"rule": f"compliance-{comp_key}", "quote": cur,
                                     "threshold": ">= 7 of 10 for " + comp_key.upper() + " screening",
                                     "fix": FIXES[f]})
            compliance = {"framework": comp_key.upper(), "required": len(COMPLIANCE[comp_key]),
                          "gaps": gaps}
        else:
            findings.append({"rule": "compliance-unknown", "quote": f"compliance={comp_key}",
                             "threshold": "one of " + ", ".join(COMPLIANCE),
                             "fix": "use a supported framework name or assess that framework manually"})

    label = None
    if overall is not None:
        label = next(l for hi, l in LABELS if overall < hi)
        if overall < threshold:
            findings.append({"rule": "below-threshold", "quote": f"overall={overall}",
                             "threshold": f">= {threshold:g}",
                             "fix": "raise the lowest-rated controls listed above, then re-score"})
    return {"name": name, "overall_score": overall, "label": label,
            "controls_rated": len(scores), "controls_total": len(ALL_FIELDS),
            "dimensions": dims, "compliance": compliance, "findings": findings}


def render_text(results, threshold):
    out = []
    total = sum(len(r["findings"]) for r in results)
    for r in results:
        out.append(f"## {r['name']}")
        out.append(f"Read: {r['controls_rated']}/{r['controls_total']} controls rated")
        if r["overall_score"] is None:
            out.append("Score: not computed (no valid ratings)")
        else:
            out.append(f"Score: {r['overall_score']}/100 ({r['label']}); threshold {threshold:g}")
        out.append("")
        out.append("| Dimension | Score /10 | Rated |")
        out.append("|---|---|---|")
        for d, v in r["dimensions"].items():
            s = "not assessed" if v["score"] is None else f"{v['score']:.1f}"
            out.append(f"| {d} | {s} | {v['fields_rated']}/{v['fields_total']} |")
        if r["findings"]:
            out.append("")
            out.append("Findings:")
            for f in r["findings"]:
                out.append(f"- [{f['rule']}] {f['quote']} (need {f['threshold']}). Fix: {f['fix']}")
            out.append("")
            out.append("Next actions:")
            for i, a in enumerate(next_actions(r), 1):
                out.append(f"{i}. {a}")
        out.append("")
    out.append("PASS" if total == 0 else f"FIX {total} issue{'s' if total != 1 else ''}")
    return "\n".join(out)


def next_actions(r):
    order = {"compliance": 0, "control-weak": 1, "below-threshold": 2, "rating-missing": 3}
    fs = sorted(r["findings"], key=lambda f: order.get(f["rule"].split("-")[0] if f["rule"].startswith("compliance") else f["rule"], 4))
    seen, acts = set(), []
    for f in fs:
        if f["fix"] not in seen:
            seen.add(f["fix"])
            acts.append(f["fix"])
        if len(acts) == 3:
            break
    return acts


def main(argv=None):
    p = argparse.ArgumentParser(description="Score solution architecture control ratings (0-10) with gap findings.")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="CSV or JSON file")
    p.add_argument("--input", "--data", dest="input", help="CSV or JSON file")
    p.add_argument("--threshold", type=float, default=70, help="minimum overall score (default 70, internal heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given")
        rows = load_rows(path)
        if not any(pick(r, *ALL_FIELDS) is not None for r in rows):
            raise InputError("no recognised control columns (expected e.g. encryption, auto_scaling)")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    results = [score_row(r, a.threshold) for r in rows]
    total = sum(len(r["findings"]) for r in results)
    if a.json or a.format == "json":
        print(json.dumps({"verdict": "PASS" if total == 0 else f"FIX {total} issues",
                          "threshold": a.threshold, "results": results}, indent=2))
    else:
        print(render_text(results, a.threshold))
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
