#!/usr/bin/env python3
"""
commercial_policy_generator.py - generate a draft commercial policy charter from an org spec.

Org spec YAML (required: company_name, stage, icp_segment; region comes from the spec or --region):
    company_name: Acme Cloud
    stage: growth                # seed | growth | scale | mature
    icp_segment: enterprise      # smb | mid-market | enterprise
    region: EU                   # US | EU | UK | APAC (or --region)
    regulated_industry: yes      # optional, default no
    # optional overrides; anything omitted uses a STARTER value, listed under Assumptions
    absolute_max_discount_pct: 45
    payment_terms: Net 45
    contract_length_months: 24
    liability_cap: 1x annual fees
    discount_thresholds: {lt_25k: 8, lt_100k: 12, lt_500k: 18, lt_2m: 22, ge_2m: 28}

Usage:
    python3 scripts/commercial_policy_generator.py --org-spec org.yaml
    python3 scripts/commercial_policy_generator.py --org-spec org.yaml --region EU --format json

Exit codes: 0 draft generated, 2 unusable spec (missing/unknown required field). The output is a
draft for CRO, CFO and General Counsel to approve; starter values are heuristics, not benchmarks.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy_common import InputError, load_yaml_file  # noqa: E402


@dataclass
class PolicyDocument:
    company_name: str
    effective_date: str
    stage: str
    icp: str
    region: str
    discount_thresholds: dict[str, int]
    absolute_max_discount_pct: int
    payment_terms_std: str
    contract_length_std_months: int
    liability_cap_standard: str
    region_overlay: list[str] = field(default_factory=list)
    regulated_overlay: list[str] = field(default_factory=list)
    review_cadence: str = "annual"
    assumptions: list[str] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)


STAGES = ("seed", "growth", "scale", "mature")
ICPS = ("smb", "mid-market", "enterprise")
REGIONS = ("US", "EU", "UK", "APAC")
BRACKET_LABELS = {"lt_25k": "<25k", "lt_100k": "<100k", "lt_500k": "<500k", "lt_2m": "<2M", "ge_2m": ">=2M"}
STARTER_THRESHOLDS = {"lt_25k": 10, "lt_100k": 15, "lt_500k": 20, "lt_2m": 25, "ge_2m": 30}  # heuristic starting points


def design_policy(org: dict[str, Any], region: str | None) -> PolicyDocument:
    missing = [k for k in ("company_name", "stage", "icp_segment") if not org.get(k)]
    if missing:
        raise InputError(f"org spec lacks required field(s): {', '.join(missing)}")
    name = str(org["company_name"])
    stage = str(org["stage"]).lower()
    icp = str(org["icp_segment"]).lower()
    if stage not in STAGES:
        raise InputError(f"stage {org['stage']!r} is not one of {', '.join(STAGES)}")
    if icp not in ICPS:
        raise InputError(f"icp_segment {org['icp_segment']!r} is not one of {', '.join(ICPS)}")
    raw_region = region or org.get("region")
    if not raw_region:
        raise InputError("no region: set region: in the org spec or pass --region (US, EU, UK, APAC)")
    company_region = str(raw_region).upper()
    if company_region not in REGIONS:
        raise InputError(f"region {raw_region!r} is not one of {', '.join(REGIONS)}")
    reg_val = org.get("regulated_industry", False)
    if not isinstance(reg_val, bool):
        raise InputError(f"regulated_industry must be yes or no, got {reg_val!r}")
    regulated = reg_val
    assumptions: list[str] = []

    # Discount thresholds
    thr = org.get("discount_thresholds")
    if isinstance(thr, dict) and set(thr) == set(STARTER_THRESHOLDS) and all(isinstance(v, (int, float)) for v in thr.values()):
        discount_thresholds = {BRACKET_LABELS[k]: thr[k] for k in STARTER_THRESHOLDS}
    elif thr is None:
        discount_thresholds = {BRACKET_LABELS[k]: v for k, v in STARTER_THRESHOLDS.items()}
        assumptions.append("discount thresholds: starter values (10/15/20/25/30%), a heuristic; set discount_thresholds in the spec")
    else:
        raise InputError("discount_thresholds must map exactly: " + ", ".join(STARTER_THRESHOLDS))
    if "absolute_max_discount_pct" in org:
        if not isinstance(org["absolute_max_discount_pct"], (int, float)) or not 0 < org["absolute_max_discount_pct"] <= 100:
            raise InputError("absolute_max_discount_pct must be a number from 1 to 100")
        abs_max = org["absolute_max_discount_pct"]
    else:
        abs_max = 40 if (stage == "seed" or icp == "smb") else 50
        assumptions.append(f"absolute max discount {abs_max}%: starter value for {stage}/{icp} (heuristic); set absolute_max_discount_pct")
    if abs_max < max(discount_thresholds.values()):
        raise InputError(f"absolute_max_discount_pct {abs_max} is below the top bracket threshold {max(discount_thresholds.values())}")

    if org.get("payment_terms"):
        payment_terms = str(org["payment_terms"])
    else:
        payment_terms = {"enterprise": "Net 30 standard; Net 60 needs Director approval",
                         "smb": "Net 30 standard; annual prepay preferred"}.get(icp, "Net 30 standard")
        assumptions.append(f"payment terms: starter value '{payment_terms}'; set payment_terms")
    if "contract_length_months" in org:
        if not isinstance(org["contract_length_months"], int) or org["contract_length_months"] < 1:
            raise InputError("contract_length_months must be a whole number of months")
        contract_length = org["contract_length_months"]
    else:
        contract_length = 12
        assumptions.append("standard term: 12 months (starter value); set contract_length_months")
    if org.get("liability_cap"):
        liability_cap = str(org["liability_cap"])
    elif regulated:
        liability_cap = "2x annual fees (regulated-industry exposure; confirm with General Counsel)"
        assumptions.append("liability cap: 2x for regulated industry is a starter value; set liability_cap")
    else:
        liability_cap = "1x annual fees standard"
        assumptions.append("liability cap: 1x annual fees is a starter value; set liability_cap")
    review = {"seed": "quarterly (policy is still being learned)", "growth": "semi-annual", "scale": "annual", "mature": "annual"}[stage]

    # Region overlay
    region_overlay: list[str] = []
    if company_region == "EU":
        region_overlay.extend([
            "GDPR Data Processing Addendum (DPA) standard for all customers",
            "Data residency in EU upon customer request (per supported regions)",
            "EU customer jurisdiction often required; standard governing law per contract",
            "VAT typically reverse-charged for B2B (verify per country)",
        ])
    elif company_region == "UK":
        region_overlay.extend([
            "UK GDPR / Data Protection Act compliance",
            "England & Wales law and jurisdiction standard",
            "VAT separate from EU post-Brexit",
        ])
    elif company_region == "APAC":
        region_overlay.extend([
            "Singapore or Hong Kong jurisdiction common for regional",
            "Country-specific data-residency laws (review per country)",
            "GST / VAT per country",
        ])
    elif company_region == "US":
        region_overlay.extend([
            "Delaware governing law common for B2B",
            "State sales tax (Wayfair Decision; review per state)",
        ])

    # Regulated overlay
    regulated_overlay: list[str] = []
    if regulated:
        regulated_overlay.extend([
            "Industry-specific regulatory requirements (HIPAA, PCI-DSS, SOC 2, etc.) per customer industry",
            "Customer audit rights commonly required",
            "Custom security questionnaire response (standardize top 100 questions)",
            "Source code escrow may be required for OEM / strategic deals",
        ])

    return PolicyDocument(
        company_name=name,
        effective_date=datetime.now(timezone.utc).date().isoformat(),
        stage=stage,
        icp=icp,
        region=company_region,
        discount_thresholds=discount_thresholds,
        absolute_max_discount_pct=abs_max,
        payment_terms_std=payment_terms,
        contract_length_std_months=contract_length,
        liability_cap_standard=liability_cap,
        region_overlay=region_overlay,
        regulated_overlay=regulated_overlay,
        review_cadence=review,
        assumptions=assumptions,
        metadata={"generated_on": datetime.now(timezone.utc).date().isoformat()},
    )


def render_markdown(p: PolicyDocument) -> str:
    out: list[str] = []
    out.append(f"# Commercial Policy: {p.company_name}")
    out.append("")
    out.append(f"_Effective: {p.effective_date} | Stage: {p.stage} | ICP: {p.icp} | Region: {p.region}_")
    out.append("")
    out.append("## Purpose")
    out.append("")
    out.append(f"This Commercial Policy defines the rules that govern commercial terms offered to customers by {p.company_name}. It is binding on all customer-facing functions and enforced by Deal Desk. Compliance is mandatory; exceptions require named-approver sign-off per the approval matrix.")
    out.append("")
    out.append("## Scope")
    out.append("")
    out.append("Applies to:")
    out.append("- All new customer agreements")
    out.append("- All renewals with material changes")
    out.append("- All partner-mediated deals")
    out.append("- All custom / non-standard terms")
    out.append("")
    out.append("Out of scope:")
    out.append("- Self-serve / PLG transactions per published terms")
    out.append("- Auto-renewals at standard terms")
    out.append("")
    out.append("## Owners")
    out.append("")
    out.append("- Policy owners: CRO + CFO + General Counsel (jointly)")
    out.append("- Operational enforcement: Deal Desk")
    out.append(f"- Review cadence: {p.review_cadence}; material changes communicated to sales")
    out.append("")
    out.append("## Pricing Policy")
    out.append("")
    out.append("### Discount thresholds (max without approval)")
    out.append("")
    out.append("| ACV bracket | Max standard discount |")
    out.append("|-------------|----------------------|")
    for k, v in p.discount_thresholds.items():
        out.append(f"| {k} ACV | {v}% |")
    out.append("")
    out.append(f"Absolute maximum discount: **{p.absolute_max_discount_pct}%** (beyond requires CEO + Board awareness)")
    out.append("")
    out.append("### MFN")
    out.append("")
    out.append("Not granted by default. If granted: strategic-tier customer + CRO + CFO + GC approval; scoped narrowly (same product, same volume, same term, same geo); disclosure-only.")
    out.append("")
    out.append("## Contract Policy")
    out.append("")
    out.append(f"- **Standard term**: {p.contract_length_std_months} months")
    out.append(f"- **Standard payment terms**: {p.payment_terms_std}")
    out.append("- **Auto-renew with 90-day notice**")
    out.append("")
    out.append("## Legal Policy")
    out.append("")
    out.append(f"- **Liability cap**: {p.liability_cap_standard}")
    out.append("- **Indemnification**: standard mutual per template")
    out.append("- **MSA modifications**: per pre-approved-modifications list; custom requires GC approval")
    out.append("")
    if p.region_overlay:
        out.append(f"## Regional Overlay: {p.region}")
        out.append("")
        for item in p.region_overlay:
            out.append(f"- {item}")
        out.append("")
    if p.regulated_overlay:
        out.append("## Regulated-Industry Overlay")
        out.append("")
        for item in p.regulated_overlay:
            out.append(f"- {item}")
        out.append("")
    out.append("## Operational Policy")
    out.append("")
    out.append("- **SLA tiers**: Standard, Enhanced, Custom — Custom requires CS + Engineering approval")
    out.append("- **Security commitments**: standard SOC 2 / ISO 27001 per template; custom requires CISO + GC")
    out.append("- **Dedicated infrastructure**: not standard; CTO + GC approval; premium pricing")
    out.append("")
    out.append("## Approval Matrix")
    out.append("")
    out.append("See Deal Desk approval matrix (mirrors this policy). Deviations route per matrix.")
    out.append("")
    out.append("## Documentation")
    out.append("")
    out.append("Every non-standard deal documented per Deal Desk packet template. Auditable.")
    out.append("")
    out.append("---")
    out.append("")
    out.append("## Assumptions to confirm")
    out.append("")
    if p.assumptions:
        for a in p.assumptions:
            out.append(f"- {a}")
    else:
        out.append("- None: every value came from the org spec.")
    out.append("")
    out.append("_DRAFT for CRO, CFO and General Counsel approval. Not legal advice._")
    out.append("")
    out.append(f"_Generated: {p.metadata['generated_on']}_")
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Generate a draft commercial policy charter from an org spec", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--org-spec", required=True, help="org spec YAML")
    p.add_argument("--region", help="region overlay (US, EU, UK, APAC); overrides the spec")
    p.add_argument("--format", choices=["markdown", "text", "json"], default="markdown")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the policy to this file")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    try:
        doc = design_policy(load_yaml_file(args.org_spec, "org spec"), args.region)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(asdict(doc), indent=2, default=str) if fmt == "json" else render_markdown(doc)
    if args.output:
        Path(args.output).write_text(out + "\n")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
