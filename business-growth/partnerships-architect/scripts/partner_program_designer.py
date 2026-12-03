#!/usr/bin/env python3
"""
partner_program_designer.py - Generate a baseline partner program from your org spec.

Reads an org spec (YAML subset or JSON) with required fields:
  name, stage (seed|growth|scale|mature), icp_segment (smb|mid-market|enterprise),
  target_active_partners (integer >= 1)
Optional: year1_budget (number) - checked against the year-1 estimate;
  cost_assumptions: channel_manager_cost, portal_build, enablement_content, legal,
  travel_events, pilot_mdf (override the generic placeholders below).

Tier thresholds, discounts, rebates, MDF percentages and the 1-channel-manager-per-12-partners
ratio are the skill's internal heuristics (references/partner-program-design.md), not an external
benchmark. Year-1 cost lines are generic placeholders unless you supply cost_assumptions.

Usage:
    python3 partner_program_designer.py org.yaml
    python3 partner_program_designer.py org.yaml --format json

Exit codes: 0 design produced and consistent with your inputs; 1 design produced but your inputs
conflict (budget below estimate, partner target too high for the stage); 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Minimal YAML subset parser (maps, lists, scalars). A JSON object is also accepted.
def parse_yaml(text: str) -> dict[str, Any]:
    if text.lstrip().startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError as e:
            raise InputError(f"invalid JSON: {e}")
        return obj if isinstance(obj, dict) else {}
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


class InputError(Exception):
    """Unusable input; main() prints one line and exits 2."""


def load_spec(path: str) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    spec = parse_yaml(text)
    if not spec:
        raise InputError(f"{path} has no key: value pairs to read")
    return spec


def get_bool(d: dict[str, Any], key: str, where: str = "") -> Any:
    """Return True/False, or None when the key is absent. Raises on a non-boolean."""
    if key not in d or d[key] is None:
        return None
    v = d[key]
    if not isinstance(v, bool):
        raise InputError(f"{where}{key} must be yes/no or true/false, got {v!r}")
    return v


def get_num(d: dict[str, Any], key: str, where: str = "") -> Any:
    """Return a non-negative number, or None when absent. Raises on text or negatives."""
    if key not in d or d[key] is None:
        return None
    v = d[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{where}{key} must be a plain number (no $ or commas), got {v!r}")
    if v < 0:
        raise InputError(f"{where}{key} must not be negative, got {v!r}")
    return v


def common_args(description: str, flag: str, helptext: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("input", nargs="?", help=helptext)
    p.add_argument(flag, dest="legacy_input", help=argparse.SUPPRESS)
    p.add_argument("--input", dest="opt_input", help=helptext)
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")
    return p


def emit(args: argparse.Namespace, text: str, payload: dict[str, Any]) -> None:
    out = json.dumps(payload, indent=2) if (args.json or args.format == "json") else text
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)


def resolve_input(args: argparse.Namespace) -> str:
    path = args.input or args.opt_input or args.legacy_input
    if not path:
        raise InputError("no input file given (pass it as the first argument or with --input)")
    return path


STAGES = ("seed", "growth", "scale", "mature")
ICPS = ("smb", "mid-market", "enterprise")

PLACEHOLDER_COSTS = {"channel_manager_cost": 200_000, "portal_build": 100_000, "enablement_content": 50_000,
                     "legal": 30_000, "travel_events": 50_000, "pilot_mdf": 25_000}

# (all partner types for the ICP in priority order, how many to start with at seed/growth)
ICP_TYPES = {
    "smb": (["Affiliate", "Marketplace", "Reseller"], 2),
    "mid-market": (["Tech / Integration", "Marketplace", "Reseller", "VAR"], 2),
    "enterprise": (["Tech / Integration", "Strategic Alliance", "VAR / SI", "Co-sell with cloud providers"], 2),
}


def tier(name, thr, disc, reb, certs, cust, mdf, cm, benefits):
    return {"name": name, "revenue_threshold": thr, "discount_pct": disc, "rebate_pct": reb,
            "certifications_required": certs, "customers_required": cust, "mdf_pct_of_revenue": mdf,
            "cm_engagement": cm, "benefits": benefits}


def design(org: dict[str, Any]) -> dict[str, Any]:
    name = org.get("name")
    if not isinstance(name, str) or not name.strip():
        raise InputError("name is required (the org's name)")
    stage = str(org.get("stage", "")).lower()
    if stage not in STAGES:
        raise InputError(f"stage must be one of {', '.join(STAGES)}, got {org.get('stage')!r}")
    icp = str(org.get("icp_segment", "")).lower()
    if icp not in ICPS:
        raise InputError(f"icp_segment must be one of {', '.join(ICPS)}, got {org.get('icp_segment')!r}")
    tp = org.get("target_active_partners")
    if isinstance(tp, bool) or not isinstance(tp, int) or tp < 1:
        raise InputError(f"target_active_partners must be a whole number >= 1, got {tp!r}")
    budget = get_num(org, "year1_budget")
    ca = org.get("cost_assumptions") or {}
    if not isinstance(ca, dict):
        raise InputError("cost_assumptions must be a block of key: value lines")
    costs: dict[str, float] = {}
    overridden: list[str] = []
    for k, default in PLACEHOLDER_COSTS.items():
        v = get_num(ca, k, "cost_assumptions.")
        costs[k] = float(default if v is None else v)
        if v is not None:
            overridden.append(k)

    rationale: list[str] = []
    all_types, start_n = ICP_TYPES[icp]
    if stage in ("seed", "growth"):
        types = all_types[:start_n]
        later = all_types[start_n:]
        rationale.append(f"{stage} stage, {icp} ICP: start with {' + '.join(types)} (lowest-investment channels for this ICP); add {', '.join(later)} in year 2+")
    else:
        types = all_types
        rationale.append(f"{stage} stage, {icp} ICP: full mix of {', '.join(types)}")

    if tp < 15:
        tiers = [tier("Authorized", 0, 0.10, 0, 1, 0, 0, "Shared pool", ["Standard partner portal access", "Standard support", "Self-paced training"]),
                 tier("Preferred", 100_000, 0.15, 0, 3, 2, 0.01, "Shared pool with quarterly QBR", ["MDF eligible", "Co-marketing", "Deal registration priority"])]
        rationale.append(f"{tp} target partners (<15): 2 tiers; expand later")
    elif tp < 50:
        tiers = [tier("Authorized", 0, 0.10, 0, 1, 0, 0, "Shared pool", ["Portal access", "Standard support"]),
                 tier("Silver", 100_000, 0.15, 0, 3, 2, 0.01, "Shared pool + QBR", ["MDF eligible", "Co-marketing"]),
                 tier("Gold", 500_000, 0.20, 0.05, 5, 5, 0.02, "Dedicated CM", ["Priority deal-reg", "Lead sharing", "QBR cadence", "Joint roadmap input"])]
        rationale.append(f"{tp} target partners (15-49): 3 tiers")
    else:
        tiers = [tier("Authorized", 0, 0.10, 0, 1, 0, 0, "Shared pool", ["Portal access", "Standard support"]),
                 tier("Silver", 100_000, 0.15, 0, 3, 2, 0.01, "Shared pool + QBR", ["MDF eligible", "Co-marketing"]),
                 tier("Gold", 500_000, 0.20, 0.05, 5, 5, 0.02, "Dedicated CM", ["Priority deal-reg", "Lead sharing", "Active co-sell"]),
                 tier("Platinum", 2_000_000, 0.25, 0.07, 10, 10, 0.03, "Dedicated Sr. Strategic CM", ["Joint roadmap (quarterly)", "Advisory board seat", "Featured at events", "Press release rights"])]
        rationale.append(f"{tp} target partners (50+): 4 tiers with a strategic segment")

    cm = max(1, tp // 12)
    rationale.append(f"Channel managers: {cm} (1 per ~12 active partners, internal heuristic; skill text says 10-15)")

    y1 = {
        "foundation": ["Partner agreement (legal-reviewed)", "Minimum partner portal (deal-reg + standard docs)",
                       f"Recruit {min(5, tp)} pilot partners (high-touch)", "1 self-paced training course", "Hire 1 channel manager", "Standard MDF process"],
        "scale": ["Certification program", "Quarterly business reviews for top-tier partners", f"Grow to {tp} active partners",
                  f"Channel managers to {cm}", "Lead-sharing process", "First small partner conference"],
        "mature": ["Advisory board with top partners", "Specialization programs (vertical, technology)",
                   "Partner portal with LMS and MDF self-service"],
    }
    investment = costs["channel_manager_cost"]  # year 1 funds the first channel manager only
    investment += costs["portal_build"] + costs["enablement_content"] + costs["legal"] + costs["travel_events"] + costs["pilot_mdf"]

    findings: list[dict[str, str]] = []
    if budget is not None and budget < investment:
        findings.append({"rule": "year1_budget below the year-1 estimate",
                         "input": f"year1_budget: {budget:,.0f} vs estimate {investment:,.0f}",
                         "fix": f"Raise the budget by {investment - budget:,.0f}, or cut scope: drop portal_build ({costs['portal_build']:,.0f}) and run deal registration in a shared sheet for the pilot."})
    if stage == "seed" and tp >= 50:
        findings.append({"rule": "50+ partners at seed stage (internal heuristic: tiers and channel managers do not exist yet)",
                         "input": f"stage: seed, target_active_partners: {tp}",
                         "fix": "Set target_active_partners to 5-10 for the pilot year and re-run at growth stage."})
    paste = ["| Tier | Revenue threshold | Discount | Rebate | MDF |", "|---|---|---|---|---|"] + [
        f"| {t['name']} | {t['revenue_threshold']:,.0f} | {t['discount_pct']*100:.0f}% | {t['rebate_pct']*100:.0f}% | {t['mdf_pct_of_revenue']*100:.0f}% |" for t in tiers]
    return {"org_name": name, "stage": stage, "icp_segment": icp, "recommended_partner_types": types,
            "target_active_partners": tp, "tiers": tiers, "channel_manager_count": cm,
            "year1_investment_estimate": investment, "year1_cost_lines": costs,
            "cost_lines_from_your_file": overridden,
            "maturity_model": {"year1": y1["foundation"], "year2": y1["scale"], "year3": y1["mature"]},
            "rationale": rationale, "findings": findings,
            "next_actions": [f["fix"] for f in findings][:3] or ["Recruit the pilot cohort first; do not publish the tier table until 3 partners have used it."],
            "tier_table_markdown": paste,
            "read": {"fields": ["name", "stage", "icp_segment", "target_active_partners"] + (["year1_budget"] if budget is not None else [])}}


def render_text(d: dict[str, Any]) -> str:
    out = [f"# Partner Program Design: {d['org_name']}", "",
           f"Read: {', '.join(d['read']['fields'])}. Stage {d['stage']}, ICP {d['icp_segment']}, target {d['target_active_partners']} partners.", "",
           "## Recommended partner types", ""] + [f"- {t}" for t in d["recommended_partner_types"]]
    out += ["", "## Tier structure (thresholds are internal heuristics)", ""] + d["tier_table_markdown"]
    out += ["", "| Tier | Certs | Customers | CM engagement |", "|---|---|---|---|"]
    out += [f"| {t['name']} | {t['certifications_required']} | {t['customers_required']} | {t['cm_engagement']} |" for t in d["tiers"]]
    for t in d["tiers"]:
        out += ["", f"### {t['name']} benefits"] + [f"- {b}" for b in t["benefits"]]
    out += ["", "## Resourcing", "", f"- Channel managers at target scale: {d['channel_manager_count']}",
            f"- Year-1 investment estimate: {d['year1_investment_estimate']:,.0f} (1 channel manager + portal + enablement + legal + travel + pilot MDF)"]
    src = d["cost_lines_from_your_file"]
    out.append("- Cost lines from your file: " + (", ".join(src) if src else "none; all lines are generic placeholders, supply cost_assumptions to replace them"))
    for k, title in (("year1", "Year 1 - Foundation"), ("year2", "Year 2 - Scale"), ("year3", "Year 3 - Mature")):
        out += ["", f"## {title}"] + [f"- {x}" for x in d["maturity_model"][k]]
    out += ["", "## Design rationale"] + [f"- {r}" for r in d["rationale"]]
    if d["findings"]:
        out += ["", "## Findings"]
        for i, f in enumerate(d["findings"], 1):
            out.append(f"{i}. `{f['input']}`. Rule: {f['rule']}. Fix: {f['fix']}")
    out += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(d["next_actions"], 1)]
    n = len(d["findings"])
    out += ["", "PASS: program design produced" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}: design produced, inputs conflict"]
    return "\n".join(out)


def main() -> int:
    p = common_args("Generate a partner program design from an org spec", "--org-spec", "org spec file (YAML subset or JSON)")
    args = p.parse_args()
    try:
        d = design(load_spec(resolve_input(args)))
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    emit(args, render_text(d), d)
    return 1 if d["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
