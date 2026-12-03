#!/usr/bin/env python3
"""Score migration complexity from seven project facts and suggest a strategy.

Reads one row per project (CSV or JSON). Dimensions: application_count,
infrastructure_type, database_count, architecture_style,
compliance_requirements, downtime_tolerance, data_volume_gb. A missing or
unrecognised dimension is reported and excluded (weights are renormalised
over the dimensions that were read); it is never scored as a default.
Weights, bands, durations and team sizes are internal heuristics, not
benchmarks: calibrate them against your own delivered migrations.

Usage:
    python scripts/migration_assessor.py migration.json
    python scripts/migration_assessor.py --input migration.csv --format json

Exit codes: 0 no findings, 1 findings (high complexity, missing or
unrecognised facts), 2 unusable input.
"""
import argparse
import json
import sys

from common import InputError, load_rows, pick, to_number

DIMS = {
    "application_count": (0.20, "ranges", [(1, 5, 10), (6, 15, 30), (16, 50, 60), (51, 200, 80), (201, 10**9, 100)]),
    "infrastructure_type": (0.15, "values", {"cloud_native": 5, "cloud": 10, "containerized": 15, "virtual": 30, "vm": 30,
                                             "hybrid": 50, "bare_metal": 70, "mainframe": 90}),
    "database_count": (0.15, "ranges", [(0, 2, 10), (3, 10, 30), (11, 30, 55), (31, 100, 80), (101, 10**9, 100)]),
    "architecture_style": (0.15, "values", {"serverless": 10, "microservices": 15, "event_driven": 25, "distributed": 30,
                                            "soa": 40, "service_oriented": 40, "monolith": 70, "monolithic": 70,
                                            "legacy": 85, "mainframe": 95}),
    "compliance_requirements": (0.10, "values", {"none": 5, "basic": 15, "soc2": 35, "gdpr": 40, "pci": 50, "pci_dss": 50,
                                                 "hipaa": 55, "financial": 60, "healthcare": 65, "government": 70,
                                                 "fedramp": 75, "multi_framework": 85}),
    "downtime_tolerance": (0.10, "values", {"high": 10, "flexible": 15, "moderate": 35, "standard": 35, "low": 65,
                                            "minimal": 75, "zero": 95, "none": 95}),
    "data_volume_gb": (0.15, "ranges", [(0, 100, 10), (101, 1000, 25), (1001, 10000, 50), (10001, 100000, 75),
                                        (100001, 10**12, 95)]),
}
ALLOWED = {
    "infrastructure_type": "cloud_native, cloud, containerized, virtual, vm, hybrid, bare_metal, mainframe",
    "architecture_style": "serverless, microservices, event_driven, distributed, soa, monolith, legacy, mainframe",
    "compliance_requirements": "none, basic, soc2, gdpr, pci_dss, hipaa, financial, healthcare, government, fedramp, multi_framework",
    "downtime_tolerance": "high, flexible, moderate, low, minimal, zero",
}
MITIGATION = {
    "application_count": "group applications by business impact and migrate in waves of 5-10",
    "infrastructure_type": "assess each system individually and add an interim virtualisation layer before the move",
    "database_count": "map data dependencies first and migrate databases in dependency order",
    "architecture_style": "use the strangler-fig pattern: decouple one capability at a time instead of a big-bang cutover",
    "compliance_requirements": "involve the compliance owner now and run parallel control validation in the target",
    "downtime_tolerance": "plan blue-green cutover with continuous replication and rehearse the failback",
    "data_volume_gb": "pre-stage data with incremental sync so the cutover window only moves the delta",
}
# (upper bound, tier, strategy, weeks, engineers, architects, pm) - heuristic bands.
TIERS = [(25, "Low", "Lift and shift", "4-8", 2, 1, 1), (45, "Moderate", "Replatform", "8-16", 4, 1, 1),
         (65, "High", "Refactor / rearchitect", "16-32", 6, 2, 1),
         (85, "Very high", "Strangler-fig, parallel run", "32-52", 10, 2, 2),
         (101, "Extreme", "Phased rearchitecture programme", "52+", 15, 3, 2)]
PHASES = {
    "Low": [("Assessment and planning", "1-2 weeks"), ("Environment setup", "1 week"), ("Migration", "1-2 weeks"),
            ("Testing and validation", "1 week"), ("Cutover", "1 day")],
    "Moderate": [("Discovery", "2 weeks"), ("Architecture and plan", "2 weeks"), ("Environment build", "2 weeks"),
                 ("Wave 1 pilot", "2 weeks"), ("Wave 2+", "4 weeks"), ("Test and optimise", "2 weeks"),
                 ("Cutover and decommission", "1 week")],
    "High": [("Detailed discovery", "3 weeks"), ("Architecture design", "3 weeks"), ("Proof of concept", "2 weeks"),
             ("Environment and security", "3 weeks"), ("Wave 1 foundation", "4 weeks"), ("Wave 2 core", "6 weeks"),
             ("Wave 3 remainder", "4 weeks"), ("Integration testing", "3 weeks"), ("Cutover and hypercare", "2 weeks")],
}
PHASES["Very high"] = PHASES["High"] + [("Parallel-run reconciliation", "4 weeks")]
PHASES["Extreme"] = PHASES["Very high"] + [("Legacy decoupling wave", "8 weeks"), ("Chaos and performance testing", "3 weeks")]


def norm(v):
    return str(v).lower().strip().replace(" ", "_").replace("-", "_")


def score_value(raw, table):
    v = norm(raw)
    if v in table:
        return table[v]
    hits = [k for k in table if k in v]
    return table[max(hits, key=len)] if hits else None


def assess(row):
    name = pick(row, "name", "project", "customer") or "unnamed"
    findings, dims = [], {}
    num = den = 0.0
    for dim, (weight, kind, table) in DIMS.items():
        raw = pick(row, dim, dim.replace("_", " "))
        if raw is None:
            findings.append({"rule": "fact-missing", "quote": f"{dim} not provided",
                             "threshold": "all seven dimensions supplied",
                             "fix": f"add {dim}" + (f" (one of: {ALLOWED[dim]})" if dim in ALLOWED else " as a number")})
            dims[dim] = {"raw": None, "score": None, "weight": weight}
            continue
        if kind == "ranges":
            n = to_number(raw)
            sc = None
            if n is not None and n >= 0:
                n = int(n)
                sc = next((s for lo, hi, s in table if lo <= n <= hi), None)
        else:
            sc = score_value(raw, table)
        if sc is None:
            findings.append({"rule": "fact-unrecognised", "quote": f"{dim}={raw}",
                             "threshold": "recognised value",
                             "fix": f"replace with " + (f"one of: {ALLOWED[dim]}" if dim in ALLOWED else "a non-negative number")})
            dims[dim] = {"raw": str(raw), "score": None, "weight": weight}
            continue
        dims[dim] = {"raw": str(raw), "score": sc, "weight": weight}
        num += sc * weight
        den += weight
    overall = round(num / den, 1) if den else None
    coverage = round(den, 2)
    res = {"name": name, "source_platform": pick(row, "source_platform", "from") or "not stated",
           "target_platform": pick(row, "target_platform", "to") or "not stated",
           "complexity_score": overall, "weight_coverage": coverage, "dimensions": dims}
    if overall is not None:
        t = next(t for t in TIERS if overall < t[0])
        res.update(tier=t[1], strategy=t[2], estimated_weeks=t[3],
                   team={"engineers": t[4], "architects": t[5], "pm": t[6], "total": t[4] + t[5] + t[6]},
                   phases=[{"phase": p, "duration": d} for p, d in PHASES[t[1]]],
                   estimate_basis="internal heuristic band, not a quote")
        for dim, d in sorted(dims.items(), key=lambda kv: -(kv[1]["score"] or 0)):
            if d["score"] is not None and d["score"] >= 70:
                findings.append({"rule": "high-complexity-driver", "quote": f"{dim}={d['raw']} (score {d['score']})",
                                 "threshold": "driver score >= 70 (heuristic)", "fix": MITIGATION[dim]})
        if overall >= 65:
            findings.append({"rule": "overall-high", "quote": f"complexity_score={overall}",
                             "threshold": "< 65 (heuristic)",
                             "fix": f"scope a paid discovery and a proof of concept before committing to {t[3]} weeks"})
    res["findings"] = findings
    return res


def next_actions(r):
    order = {"overall-high": 0, "high-complexity-driver": 1, "fact-unrecognised": 2, "fact-missing": 3}
    acts = []
    for f in sorted(r["findings"], key=lambda f: order.get(f["rule"], 4)):
        if f["fix"] not in acts:
            acts.append(f["fix"])
    return acts[:3]


def render(results):
    out, total = [], sum(len(r["findings"]) for r in results)
    for r in results:
        out.append(f"## {r['name']}: {r['source_platform']} -> {r['target_platform']}")
        read = sum(1 for d in r["dimensions"].values() if d["score"] is not None)
        out.append(f"Read: {read}/{len(DIMS)} dimensions ({r['weight_coverage']:.0%} of weight)")
        if r["complexity_score"] is None:
            out.append("Complexity: not computed (no readable dimensions)")
        else:
            out.append(f"Complexity: {r['complexity_score']}/100 ({r['tier']}); strategy: {r['strategy']}; "
                       f"{r['estimated_weeks']} weeks, team of {r['team']['total']} "
                       f"({r['team']['engineers']} eng, {r['team']['architects']} arch, {r['team']['pm']} PM) "
                       f"[{r['estimate_basis']}]")
        out += ["", "| Dimension | Value | Score | Weight |", "|---|---|---|---|"]
        for k, d in r["dimensions"].items():
            out.append(f"| {k} | {d['raw'] or 'missing'} | {d['score'] if d['score'] is not None else '-'} | {d['weight']:.0%} |")
        if r.get("phases"):
            out += ["", "| Phase | Duration |", "|---|---|"] + [f"| {p['phase']} | {p['duration']} |" for p in r["phases"]]
        if r["findings"]:
            out += ["", "Findings:"]
            out += [f"- [{f['rule']}] {f['quote']} (need {f['threshold']}). Fix: {f['fix']}" for f in r["findings"]]
            out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(next_actions(r), 1)]
        out.append("")
    out.append("PASS" if total == 0 else f"FIX {total} issue{'s' if total != 1 else ''}")
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="Score migration complexity and recommend a strategy.")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="CSV or JSON file")
    p.add_argument("--input", "--data", dest="input", help="CSV or JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given")
        rows = load_rows(path)
        known = list(DIMS) + [d.replace("_", " ") for d in DIMS]
        if not any(pick(r, *known) is not None for r in rows):
            raise InputError("no recognised migration columns (expected e.g. application_count, database_count)")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    results = [assess(r) for r in rows]
    total = sum(len(r["findings"]) for r in results)
    if a.json or a.format == "json":
        print(json.dumps({"verdict": "PASS" if total == 0 else f"FIX {total} issues", "results": results}, indent=2))
    else:
        print(render(results))
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
