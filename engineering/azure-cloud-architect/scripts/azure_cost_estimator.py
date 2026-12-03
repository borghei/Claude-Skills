#!/usr/bin/env python3
"""
azure_cost_estimator.py — Rough Azure monthly cost estimate from a workload spec YAML.

Exit codes: 0 fully priced, nothing flagged; 1 optimisation found or items unpriced; 2 unusable input.
Missing quantities or unknown SKUs are listed as NOT PRICED, never defaulted.

Stdlib only; uses a built-in pricing table (approximate, list prices as of early 2026,
no commitment discounts). For accurate quotes, always cross-check with Azure Pricing
Calculator. This tool is designed for relative comparison + spotting big-ticket items
and optimization opportunities — not as a substitute for a current price quote.

Output: per-service monthly cost, total, and prioritized optimization suggestions.

Usage:
    python3 azure_cost_estimator.py --workload-config workload.yaml
    python3 azure_cost_estimator.py --workload-config workload.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any


# Approximate monthly USD prices (list, no discounts). Updated rarely.
# Always verify with Azure Pricing Calculator for production budgeting.
PRICING = {
    # Compute - App Service Linux (per instance per month, ~730h)
    "app_service": {
        "B1": 13, "B2": 26, "B3": 52,
        "S1": 73, "S2": 146, "S3": 292,
        "P1v3": 130, "P2v3": 260, "P3v3": 520,
        "I1v2": 295, "I2v2": 590, "I3v2": 1180,
    },
    # Container Apps - approx per vCPU-hour + GiB-hour
    "container_apps_active_vcpu_hour": 0.000024,
    "container_apps_active_gib_hour": 0.000003,
    # Functions Premium plan per instance per month
    "functions_premium": {"EP1": 150, "EP2": 300, "EP3": 600},
    # AKS control plane
    "aks_control_plane_free": 0,
    "aks_control_plane_standard": 73,  # ~$0.10/h
    "aks_control_plane_premium": 439,
    # VMSS / VM - General Purpose Linux per instance/month (approximate)
    "vm": {
        "D2s_v5": 95, "D4s_v5": 190, "D8s_v5": 380, "D16s_v5": 760,
        "E2s_v5": 122, "E4s_v5": 244, "E8s_v5": 488,
        "F2s_v2": 75, "F4s_v2": 150, "F8s_v2": 300,
    },
    # Storage - per GB-month Hot block blob LRS
    "storage_hot_gb": 0.0184,
    "storage_cool_gb": 0.0084,
    "storage_cold_gb": 0.0036,
    "storage_archive_gb": 0.00099,
    # Storage egress per GB (after first 100 GB free)
    "storage_egress_gb": 0.087,
    # SQL DB per vCore (GP Gen5 General Purpose)
    "sqldb_gp_vcore_per_month": 220,
    "sqldb_bc_vcore_per_month": 550,
    "sqldb_hyperscale_vcore_per_month": 250,
    # Cosmos DB - per 100 RU/s (manual) or autoscale (10%-100%)
    "cosmos_ru_per_month_per_100": 5.84,  # $0.008/h × 730h
    # Cosmos storage per GB-month
    "cosmos_storage_gb": 0.25,
    # Log Analytics per GB ingested (PAYG)
    "log_analytics_gb": 2.30,
    # Application Insights ingestion same model
    "app_insights_gb": 2.30,
    # Front Door Premium base + WAF
    "front_door_premium_base": 330,
    "front_door_premium_request_per_million": 1.0,
    # Application Gateway WAF v2 fixed + capacity unit
    "app_gateway_waf_v2_fixed_per_month": 320,
    "app_gateway_waf_v2_capacity_unit_per_month": 26,
    # Azure Cache for Redis
    "redis": {
        "C0": 16, "C1": 80, "C2": 120, "C3": 250, "C4": 500, "C5": 770, "C6": 1500,
        "P1": 600, "P2": 1100, "P3": 2200, "P4": 4400, "P5": 8800,
    },
    # PG Flexible Server
    "pg_burstable_b1ms": 25, "pg_burstable_b2s": 50,
    "pg_general_d2ds_v4": 175, "pg_general_d4ds_v4": 350, "pg_general_d8ds_v4": 700,
    # Public IP standard
    "public_ip_standard_per_month": 3.65,
    # NAT Gateway
    "nat_gateway_per_month": 32,
    "nat_gateway_data_processed_gb": 0.045,
    # Key Vault
    "key_vault_operations_per_10k": 0.03,
}


# Minimal YAML parser (same as validator)
def parse_yaml(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    result, _ = _parse_block(lines, 0, 0)
    return result if isinstance(result, dict) else {}


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    first_indent = lines[idx][0]
    if first_indent < indent:
        return None, idx
    first_line = lines[idx][1]
    if first_line.startswith("- "):
        return _parse_seq(lines, idx, first_indent)
    return _parse_map(lines, idx, first_indent)


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            idx += 1
            continue
        if ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        if rest:
            out[key] = _scalar(rest)
            idx += 1
        else:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out[key] = value if value is not None else {}
            else:
                out[key] = {}
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest:
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _parse_map(synth, 0, indent + 2)
            out.append(value)
            idx = j
        else:
            out.append(_scalar(rest))
            idx += 1
    return out, idx


def _scalar(s: str):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    if s.lower() in ("null", "~", ""):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


@dataclass
class CostLine:
    service: str
    sku: str
    quantity: float
    monthly_usd: float
    optimization: str = ""


# Things the spec names but cannot be priced (missing quantity, unknown SKU). Reported, never guessed.
UNPRICED: list[str] = []


def need(c: dict[str, Any], key: str, label: str, kind=(int, float)):
    """Return c[key] if present and numeric/str as asked, else record it as unpriced and return None."""
    v = c.get(key)
    if v is None or isinstance(v, bool) or not isinstance(v, kind):
        UNPRICED.append(f"{label}: '{key}' missing or invalid (got {v!r})")
        return None
    return v


def rate_for(table: dict, sku: Any, label: str):
    if sku not in table:
        UNPRICED.append(f"{label}: SKU {sku!r} not in the built-in price table ({', '.join(table)})")
        return None
    return table[sku]


def cost_app_service(c: dict[str, Any]) -> CostLine | None:
    sku = need(c, "sku", "App Service", str)
    instances = need(c, "instances", "App Service")
    if sku is None or instances is None:
        return None
    rate = rate_for(PRICING["app_service"], sku, "App Service")
    if rate is None:
        return None
    opt = ""
    if sku.startswith("P") and "v3" not in sku:
        opt = "Consider P*v3 (newer generation, often cheaper for equivalent specs; heuristic)"
    return CostLine("App Service", sku, instances, rate * instances, opt)


def cost_aks(c: dict[str, Any]) -> list[CostLine]:
    lines: list[CostLine] = []
    tier = c.get("sku_tier")
    if tier is None:
        UNPRICED.append("AKS control plane: 'sku_tier' missing (free|standard|premium)")
    else:
        tier = str(tier).lower()
        if tier not in ("free", "standard", "premium"):
            UNPRICED.append(f"AKS control plane: sku_tier {tier!r} is not free|standard|premium")
        else:
            cp_cost = PRICING[f"aks_control_plane_{tier}"]
            lines.append(CostLine("AKS Control Plane", tier, 1, cp_cost))
    node_pool = c.get("node_pool") or {}
    node_sku = need(node_pool, "sku", "AKS nodes", str)
    node_count = need(node_pool, "count", "AKS nodes")
    if node_sku is not None and node_count is not None:
        rate = rate_for(PRICING["vm"], node_sku, "AKS nodes")
        if rate is not None:
            opt = ""
            if not node_pool.get("reserved"):
                opt = ("Consider 1-yr or 3-yr Reserved Instances for steady node pools "
                       "(discount varies by SKU and term; check the Azure Pricing Calculator)")
            lines.append(CostLine("AKS Worker Nodes", f"{node_sku} x {node_count}", node_count, rate * node_count, opt))
    return lines


def cost_sql_db(c: dict[str, Any]) -> CostLine | None:
    tier = need(c, "tier", "Azure SQL DB", str)
    vcores = need(c, "vcores", "Azure SQL DB")
    if tier is None or vcores is None:
        return None
    tier = tier.lower()
    if tier in ("business-critical", "bc"):
        rate = PRICING["sqldb_bc_vcore_per_month"]
    elif tier == "hyperscale":
        rate = PRICING["sqldb_hyperscale_vcore_per_month"]
    elif tier in ("general-purpose", "gp"):
        rate = PRICING["sqldb_gp_vcore_per_month"]
    else:
        UNPRICED.append(f"Azure SQL DB: tier {tier!r} is not general-purpose|business-critical|hyperscale")
        return None
    monthly = rate * vcores
    opt = ""
    if tier in ("business-critical", "bc") and vcores >= 8:
        opt = "Verify Business Critical features (in-memory OLTP, local SSD) are needed; General Purpose costs less"
    if c.get("dtu_model"):
        opt = "Migrate from DTU to vCore model for flexibility and Hybrid Benefit"
    return CostLine("Azure SQL DB", f"{tier} {vcores}vCore", vcores, monthly, opt)


def cost_cosmos(c: dict[str, Any]) -> list[CostLine]:
    lines: list[CostLine] = []
    mode = need(c, "mode", "Cosmos DB", str)
    if mode is None:
        return lines
    if mode == "serverless":
        rus = need(c, "monthly_ru_millions", "Cosmos DB serverless")
        if rus is not None:
            lines.append(CostLine("Cosmos DB", "serverless", rus, rus * 0.30, ""))
    elif mode in ("autoscale", "manual"):
        max_ru = need(c, "max_ru_per_sec", "Cosmos DB")
        util = c.get("avg_utilization")
        if max_ru is not None and mode == "autoscale" and not isinstance(util, (int, float)):
            UNPRICED.append("Cosmos DB autoscale: 'avg_utilization' (0-1) missing")
            max_ru = None
        if max_ru is not None:
            if mode == "autoscale":
                billed_ru = max(max_ru * util, max_ru * 0.1)  # pays max(consumed, 10% of ceiling)
            else:
                billed_ru = max_ru
            monthly = (billed_ru / 100) * PRICING["cosmos_ru_per_month_per_100"]
            opt = ""
            if mode == "manual" and isinstance(util, (int, float)) and util < 0.5:
                opt = (f"avg_utilization={util} on manual throughput: switch to autoscale "
                       "(billed at max(used, 10% of ceiling))")
            lines.append(CostLine("Cosmos DB", f"{mode} {max_ru}RU/s", max_ru, monthly, opt))
    else:
        UNPRICED.append(f"Cosmos DB: mode {mode!r} is not manual|autoscale|serverless")
    storage_gb = need(c, "storage_gb", "Cosmos DB storage")
    if storage_gb is not None:
        lines.append(CostLine("Cosmos DB Storage", "GB", storage_gb, storage_gb * PRICING["cosmos_storage_gb"]))
    return lines


def cost_storage(c: dict[str, Any]) -> CostLine | None:
    tier = need(c, "tier", "Storage", str)
    gb = need(c, "size_gb", "Storage")
    if tier is None or gb is None:
        return None
    rate = PRICING.get(f"storage_{tier}_gb")
    if rate is None:
        UNPRICED.append(f"Storage: tier {tier!r} is not hot|cool|cold|archive")
        return None
    opt = ""
    if tier == "hot" and isinstance(c.get("avg_access_days"), (int, float)) and c["avg_access_days"] > 30:
        opt = f"avg_access_days={c['avg_access_days']} on Hot tier: move to Cool (heuristic cut-over: 30 days)"
    return CostLine("Storage Account", f"{tier} {gb}GB", gb, gb * rate, opt)


def cost_log_analytics(c: dict[str, Any]) -> CostLine | None:
    gb_per_day = need(c, "ingest_gb_per_day", "Log Analytics")
    if gb_per_day is None:
        return None
    monthly_gb = gb_per_day * 30
    opt = ""
    if gb_per_day >= 100:
        opt = "At 100 GB/day or more, compare a commitment tier against pay-as-you-go in the Pricing Calculator"
    return CostLine("Log Analytics", "ingestion", monthly_gb, monthly_gb * PRICING["log_analytics_gb"], opt)


def cost_redis(c: dict[str, Any]) -> CostLine | None:
    sku = need(c, "sku", "Redis", str)
    if sku is None:
        return None
    rate = rate_for(PRICING["redis"], sku, "Redis")
    return None if rate is None else CostLine("Cache for Redis", sku, 1, rate)


def cost_front_door(c: dict[str, Any]) -> CostLine | None:
    request_millions = need(c, "request_millions_per_month", "Front Door")
    if request_millions is None:
        return None
    base = PRICING["front_door_premium_base"]
    req_cost = request_millions * PRICING["front_door_premium_request_per_million"]
    return CostLine("Front Door Premium", "incl WAF", request_millions, base + req_cost)


def cost_app_gateway(c: dict[str, Any]) -> CostLine | None:
    cu = need(c, "capacity_units", "Application Gateway")
    if cu is None:
        return None
    monthly = PRICING["app_gateway_waf_v2_fixed_per_month"] + cu * PRICING["app_gateway_waf_v2_capacity_unit_per_month"]
    return CostLine("Application Gateway WAF v2", f"{cu}CU", cu, monthly)


def cost_pg_flex(c: dict[str, Any]) -> CostLine | None:
    tier = need(c, "tier", "PG Flexible Server", str)
    if tier is None:
        return None
    rate = PRICING.get(f"pg_{tier}")
    if not isinstance(rate, (int, float)):
        UNPRICED.append(f"PG Flexible Server: tier {tier!r} not priced (use burstable_b1ms, burstable_b2s, "
                        "general_d2ds_v4, general_d4ds_v4 or general_d8ds_v4)")
        return None
    return CostLine("PG Flexible Server", tier, 1, rate)


def cost_egress(c: dict[str, Any]) -> CostLine | None:
    gb = need(c, "egress_gb_per_month", "Egress")
    if gb is None:
        return None
    billable = max(0, gb - 100)  # first 100 GB/month free (as in the price table below)
    opt = ""
    if gb > 5000:
        opt = f"egress_gb_per_month={gb}: use Front Door/CDN, private peering or compression (heuristic: above 5 TB/month)"
    return CostLine("Bandwidth Egress", f"{gb}GB", gb, billable * PRICING["storage_egress_gb"], opt)


def estimate(spec: dict[str, Any]) -> tuple[list[CostLine], list[str]]:
    lines: list[CostLine] = []

    def add(x):
        if isinstance(x, list):
            lines.extend(x)
        elif x is not None:
            lines.append(x)

    compute = spec.get("compute") or {}
    compute_type = str(compute.get("type", "")).lower()
    if compute_type == "app-service":
        add(cost_app_service(compute))
    elif compute_type == "aks":
        add(cost_aks(compute))
    elif compute_type == "vmss":
        sku = need(compute, "sku", "VMSS", str)
        count = need(compute, "count", "VMSS")
        if sku is not None and count is not None:
            rate = rate_for(PRICING["vm"], sku, "VMSS")
            if rate is not None:
                lines.append(CostLine("VMSS", f"{sku} x {count}", count, rate * count,
                                      "Consider Reserved Instances or Savings Plans for steady workloads"))
    elif compute_type:
        UNPRICED.append(f"compute.type {compute_type!r} is not priced (app-service|aks|vmss)")

    for ds in spec.get("data") or []:
        if not isinstance(ds, dict):
            continue
        svc = str(ds.get("service", "")).lower()
        if svc == "sql-db":
            add(cost_sql_db(ds))
        elif svc == "cosmos":
            add(cost_cosmos(ds))
        elif svc == "storage":
            add(cost_storage(ds))
        elif svc == "pg-flex":
            add(cost_pg_flex(ds))
        elif svc == "redis":
            add(cost_redis(ds))
        elif svc:
            UNPRICED.append(f"data service {svc!r} is not priced (sql-db|cosmos|storage|pg-flex|redis)")

    obs = spec.get("observability") or {}
    if obs.get("log_analytics"):
        add(cost_log_analytics(obs))

    network = spec.get("network") or {}
    if isinstance(network.get("front_door"), dict):
        add(cost_front_door(network["front_door"]))
    if isinstance(network.get("app_gateway"), dict):
        add(cost_app_gateway(network["app_gateway"]))
    if network.get("egress_gb_per_month"):
        add(cost_egress(network))

    suggestions: list[str] = []
    total = sum(l.monthly_usd for l in lines)
    if total > 10000:
        suggestions.append("Workload is above $10,000/mo (heuristic threshold): investigate Reserved Instances and Savings Plans across services")
    for l in sorted(lines, key=lambda l: -l.monthly_usd):
        if l.optimization:
            suggestions.append(f"{l.service} ({l.sku}, ${l.monthly_usd:,.0f}/mo): {l.optimization}")

    return lines, suggestions


def render_human(lines: list[CostLine], suggestions: list[str]) -> str:
    total = sum(l.monthly_usd for l in lines)
    verdict = ("INCOMPLETE: %d item(s) could not be priced" % len(UNPRICED)) if UNPRICED else \
              ("FIX: %d optimisation(s) found" % len(suggestions) if suggestions else "PASS: priced, no optimisation flagged")
    out = ["=" * 72, "AZURE MONTHLY COST ESTIMATE (approximate, list prices)", "=" * 72, verdict]
    out.append("")
    out.append(f"{'SERVICE':<28} {'SKU':<28} {'MONTHLY USD':>12}")
    out.append("-" * 72)
    for l in lines:
        out.append(f"{l.service:<28} {l.sku[:28]:<28} {'$' + format(l.monthly_usd, ',.0f'):>12}")
    out.append("-" * 72)
    total = sum(l.monthly_usd for l in lines)
    out.append(f"{'TOTAL':<28} {'':<28} {'$' + format(total, ',.0f'):>12}")
    out.append("")
    if UNPRICED:
        out.append(f"NOT PRICED, so the total is incomplete ({len(UNPRICED)}):")
        for u in UNPRICED:
            out.append(f"  - {u}")
        out.append("")
    if suggestions:
        out.append("Next actions (largest line first, max 3):")
        for i, s in enumerate(suggestions[:3], 1):
            out.append(f"  {i}. {s}")
        out.append("")
    out.append("NOTE: Price table = approximate list prices as of early 2026, no discounts (heuristic table, not a quote). For procurement,")
    out.append("always validate with Azure Pricing Calculator and apply reservations/discounts.")
    return "\n".join(out)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Estimate Azure monthly cost from workload spec",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("workload", nargs="?", help="Path to workload YAML spec (same as --workload-config)")
    p.add_argument("--workload-config", help="Path to workload YAML spec")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Output file path")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.workload_config or args.workload
    if not path:
        print("error: give a workload YAML spec (positional or --workload-config)", file=sys.stderr)
        return 2
    try:
        spec = parse_yaml(Path(path).read_text())
    except (OSError, ValueError, IndexError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    if not isinstance(spec, dict) or not spec:
        print(f"error: {path} is not a workload spec (expected a YAML mapping)", file=sys.stderr)
        return 2
    lines, suggestions = estimate(spec)
    if not lines:
        for u in UNPRICED:
            print(f"unpriced: {u}", file=sys.stderr)
        print("error: no priced services found; set compute.type (app-service|aks|vmss) or data[].service "
              "(sql-db|cosmos|storage|pg-flex|redis) as in assets/sample_workload.yaml", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        out = json.dumps(
            {
                "verdict": "INCOMPLETE" if UNPRICED else ("FIX" if suggestions else "PASS"),
                "unpriced": UNPRICED,
                "lines": [asdict(l) for l in lines],
                "total_monthly_usd": sum(l.monthly_usd for l in lines),
                "price_table": "approximate Azure list prices, early 2026, no discounts",
                "suggestions": suggestions,
            },
            indent=2,
        )
    else:
        out = render_human(lines, suggestions)
    if args.output:
        Path(args.output).write_text(out)
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    # 0 fully priced and nothing to optimise; 1 optimisation found or items unpriced
    return 1 if (UNPRICED or suggestions) else 0


if __name__ == "__main__":
    sys.exit(main())
