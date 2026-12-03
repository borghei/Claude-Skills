#!/usr/bin/env python3
"""Estimate infrastructure sizing from workload facts.

Reads one row per workload (CSV or JSON). Required per row: data_volume_gb
and either concurrent_users or total_users. Rows missing those are reported
and skipped; nothing is sized from a made-up zero. Every default that was
applied (retention, HA, environments, concurrency ratio) is listed under
"assumptions" with the input that would replace it.

The tier capacities and the monthly prices are ILLUSTRATIVE HEURISTICS
(cloud-agnostic round numbers), not vendor quotes. Replace them with a real
price sheet before quoting. The 5% monthly data growth, 1.5x backup, 10%
DB-connection ratio and 100 kbps per user figures are likewise heuristics.

Usage:
    python scripts/sizing_calculator.py workloads.json
    python scripts/sizing_calculator.py --input workloads.csv --growth-factor 1.5 --format json

Exit codes: 0 sized with no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import math
import re
import sys

from common import InputError, load_rows, pick, to_number

COMPUTE = [("Small", 2, 4, 500, 70), ("Medium", 4, 16, 2000, 200), ("Large", 8, 32, 5000, 400),
           ("XLarge", 16, 64, 10000, 800), ("2XLarge", 32, 128, 25000, 1600), ("4XLarge", 64, 256, 50000, 3200)]
STORAGE = [("Standard SSD", 3000, 125, 0.10), ("Performance SSD", 16000, 250, 0.17), ("Premium SSD", 64000, 900, 0.30)]
DB = [("Small DB", 2, 8, 100, 100, 150), ("Medium DB", 4, 16, 500, 500, 400), ("Large DB", 8, 32, 1000, 1000, 800),
      ("XLarge DB", 16, 64, 2000, 2000, 1600), ("2XLarge DB", 32, 128, 5000, 5000, 3200)]
TRUE, FALSE = {"true", "1", "yes", "y"}, {"false", "0", "no", "n"}


def uptime_pct(v):
    m = re.search(r"(\d+(?:\.\d+)?)", str(v))
    return float(m.group(1)) if m else None


def size_row(row, growth):
    name = pick(row, "name", "project", "customer") or "unnamed"
    findings, assumptions = [], []
    total = to_number(pick(row, "total_users", "users"))
    conc = to_number(pick(row, "concurrent_users", "peak_users"))
    data = to_number(pick(row, "data_volume_gb", "data_gb"))
    problems = []
    for label, val, raw in (("concurrent_users", conc, pick(row, "concurrent_users", "peak_users")),
                            ("total_users", total, pick(row, "total_users", "users")),
                            ("data_volume_gb", data, pick(row, "data_volume_gb", "data_gb"))):
        if raw is not None and (val is None or val < 0):
            problems.append({"rule": "value-invalid", "quote": f"{label}={raw}", "threshold": "non-negative number",
                             "fix": f"set {label} to a number"})
    if conc is None and total is None:
        problems.append({"rule": "input-missing", "quote": "no concurrent_users or total_users",
                         "threshold": "one of the two", "fix": "add concurrent_users (peak simultaneous sessions) from analytics"})
    if data is None:
        problems.append({"rule": "input-missing", "quote": "data_volume_gb not provided",
                         "threshold": "required", "fix": "add data_volume_gb (current stored data in GB)"})
    if problems:
        return {"name": name, "sized": False, "assumptions": [], "findings": problems}

    if conc is None:
        conc = max(math.ceil(total * 0.10), 10)
        findings.append({"rule": "concurrency-assumed", "quote": f"total_users={total:g}, concurrent_users missing",
                         "threshold": "measured peak concurrency",
                         "fix": f"replace the assumed 10% ({conc} concurrent, heuristic) with measured peak concurrent_users"})
    conc = int(conc)
    ret = to_number(pick(row, "retention_months"))
    if ret is None:
        ret = 12
        assumptions.append("retention_months=12 (not supplied)")
    envs = to_number(pick(row, "environments"))
    if envs is None:
        envs = 3
        assumptions.append("environments=3 (not supplied)")
    envs = int(envs)
    ha_raw = pick(row, "ha_required", "high_availability")
    ha = True
    if ha_raw is None:
        assumptions.append("ha_required=true (not supplied)")
    elif str(ha_raw).lower().strip() in TRUE:
        ha = True
    elif str(ha_raw).lower().strip() in FALSE:
        ha = False
    else:
        findings.append({"rule": "value-invalid", "quote": f"ha_required={ha_raw}", "threshold": "true or false",
                         "fix": "set ha_required to true or false (assumed true)"})
    up = pick(row, "uptime_target", "sla")
    upn = uptime_pct(up) if up is not None else None
    if upn is not None and upn >= 99.9 and not ha:
        findings.append({"rule": "sla-vs-ha", "quote": f"uptime_target={up}, ha_required=false",
                         "threshold": "HA needed for >= 99.9% (heuristic: single instance cannot meet it)",
                         "fix": "set ha_required=true, or lower the uptime target the customer is promised"})

    target = conc * growth
    tier = next((t for t in COMPUTE if target <= t[3]), COMPUTE[-1])
    n = max(1, math.ceil(target / tier[3]))
    if ha:
        n = max(n, 2) + 1
    compute = {"tier": tier[0], "instances": n, "vcpus_per_instance": tier[1], "ram_gb_per_instance": tier[2],
               "total_vcpus": tier[1] * n, "total_ram_gb": tier[2] * n, "capacity_concurrent": tier[3] * n,
               "monthly_cost": tier[4] * n}
    base = data * growth
    primary = math.ceil(base * (1 + ret * 0.05))
    st = STORAGE[2] if primary > 5000 else STORAGE[1] if primary > 1000 else STORAGE[0]
    backup = math.ceil(primary * 1.5)
    storage = {"primary_gb": primary, "backup_gb": backup, "tier": st[0], "iops": st[1], "throughput_mbps": st[2],
               "monthly_cost": round(primary * st[3] + backup * st[3] * 0.5, 2)}
    conn, dstore = max(target * 0.1, 50), data * growth * 1.5
    dt = next((t for t in DB if conn <= t[3] and dstore <= t[4]), None)
    if dt is None:
        dt = DB[-1]
        findings.append({"rule": "exceeds-largest-db-tier", "quote": f"~{conn:,.0f} connections, ~{dstore:,.0f} GB",
                         "threshold": f"<= {dt[3]} connections and {dt[4]} GB on one node",
                         "fix": "design a partitioned or sharded database tier; one node does not fit"})
    reps = (1 if ha else 0) + (1 if conc > 5000 else 0)
    database = {"tier": dt[0], "vcpus": dt[1], "ram_gb": dt[2], "max_connections": dt[3], "storage_gb": dt[4],
                "read_replicas": reps, "monthly_cost": dt[5] * (1 + reps)}
    bw = max(conc * 0.1, 10)
    network = {"bandwidth_mbps": round(bw, 1), "cdn_recommended": conc > 1000, "load_balancer": conc > 500,
               "monthly_cost": round(bw * 5, 2)}
    prod = compute["monthly_cost"] + storage["monthly_cost"] + database["monthly_cost"] + network["monthly_cost"]
    nonprod = prod * 0.5 * max(envs - 1, 0)
    cost = {"production_monthly": round(prod, 2), "non_production_monthly": round(nonprod, 2),
            "total_monthly": round(prod + nonprod, 2), "total_annual": round((prod + nonprod) * 12, 2),
            "basis": "illustrative heuristic prices, not vendor quotes"}
    return {"name": name, "sized": True,
            "inputs": {"total_users": total, "concurrent_users": conc, "data_volume_gb": data, "retention_months": ret,
                       "ha_required": ha, "growth_factor": growth, "environments": envs,
                       "uptime_target": up, "response_time_target": pick(row, "response_time_ms", "latency_target")},
            "compute": compute, "storage": storage, "database": database, "network": network, "cost_estimate": cost,
            "assumptions": assumptions, "findings": findings}


def next_actions(r):
    acts = []
    for f in r["findings"]:
        if f["fix"] not in acts:
            acts.append(f["fix"])
    return acts[:3]


def render(results):
    out, total = [], sum(len(r["findings"]) for r in results)
    sized = [r for r in results if r["sized"]]
    out.append(f"Read: {len(results)} workload row(s), {len(sized)} sized, {len(results) - len(sized)} skipped")
    for r in results:
        out += ["", f"## {r['name']}"]
        if r["sized"]:
            i, c, s, d, n, k = r["inputs"], r["compute"], r["storage"], r["database"], r["network"], r["cost_estimate"]
            out.append(f"Inputs: {i['concurrent_users']:,} concurrent, {i['data_volume_gb']:,.0f} GB, "
                       f"growth {i['growth_factor']}x, retention {i['retention_months']:g} months, HA {'yes' if i['ha_required'] else 'no'}")
            if r["assumptions"]:
                out.append("Assumptions: " + "; ".join(r["assumptions"]))
            out += ["", "| Component | Sizing | Monthly |", "|---|---|---|",
                    f"| Compute | {c['instances']} x {c['tier']} ({c['total_vcpus']} vCPU, {c['total_ram_gb']} GB, holds {c['capacity_concurrent']:,} concurrent) | ${c['monthly_cost']:,.0f} |",
                    f"| Storage | {s['primary_gb']:,} GB {s['tier']} + {s['backup_gb']:,} GB backup | ${s['monthly_cost']:,.0f} |",
                    f"| Database | {d['tier']} + {d['read_replicas']} replica(s) | ${d['monthly_cost']:,.0f} |",
                    f"| Network | {n['bandwidth_mbps']} Mbps, CDN {'yes' if n['cdn_recommended'] else 'optional'}, LB {'yes' if n['load_balancer'] else 'optional'} | ${n['monthly_cost']:,.0f} |",
                    f"| Total (incl. non-prod) | | ${k['total_monthly']:,.0f}/mo, ${k['total_annual']:,.0f}/yr |",
                    f"Prices: {k['basis']}."]
        else:
            out.append("Skipped: not enough input to size.")
        if r["findings"]:
            out += ["", "Findings:"]
            out += [f"- [{f['rule']}] {f['quote']} (need {f['threshold']}). Fix: {f['fix']}" for f in r["findings"]]
            out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(next_actions(r), 1)]
    out.append("")
    out.append("PASS" if total == 0 else f"FIX {total} issue{'s' if total != 1 else ''}")
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="Estimate infrastructure sizing from workload facts.")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="CSV or JSON file")
    p.add_argument("--input", "--data", dest="input", help="CSV or JSON file")
    p.add_argument("--growth-factor", type=float, default=1.5, help="capacity headroom multiplier (default 1.5, heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given")
        if a.growth_factor < 1:
            raise InputError("--growth-factor must be >= 1")
        rows = load_rows(path)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    results = [size_row(r, a.growth_factor) for r in rows]
    if not any(r["sized"] for r in results):
        print("BLOCKED: no row had the required inputs (data_volume_gb and concurrent_users or total_users)", file=sys.stderr)
        return 2
    total = sum(len(r["findings"]) for r in results)
    if a.json or a.format == "json":
        print(json.dumps({"verdict": "PASS" if total == 0 else f"FIX {total} issues", "results": results}, indent=2))
    else:
        print(render(results))
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
