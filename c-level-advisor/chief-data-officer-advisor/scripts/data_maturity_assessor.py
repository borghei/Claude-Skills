#!/usr/bin/env python3
"""
data_maturity_assessor.py - score data maturity from a self-reported JSON state.

Scores five dimensions (strategy, governance, quality, platform, people) from the
fields the user supplied. Fields that are absent are reported as "not provided"
and excluded from the score; they are never counted as zero. A dimension with
no fields supplied is not scored. Every gap quotes the supplied value, the
threshold and a concrete fix. Thresholds are internal heuristics (a practitioner
rubric in the spirit of DAMA-DMBOK maturity models), not an external benchmark.

Usage:
    python3 data_maturity_assessor.py company_data_state.json
    python3 data_maturity_assessor.py --input company_data_state.json --format json
    cat state.json | python3 data_maturity_assessor.py -

Input: a JSON object with any of the keys strategy, governance, quality,
platform, people (each an object of fields, see SKILL.md), plus optional
org_name and as_of. Run --list-fields to print every accepted field.

Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DIMENSIONS = ["strategy", "governance", "quality", "platform", "people"]

# (low, high, label) - heuristic bands, applied to the 0-100 score of what was provided
BANDS = [
    (0, 24, "Ad hoc"),
    (25, 49, "Emerging"),
    (50, 74, "Defined"),
    (75, 89, "Managed"),
    (90, 100, "Optimizing"),
]

TRI = {"none": 0.0, "partial": 0.5, "comprehensive": 1.0, "established": 1.0, "all-tiers": 1.0, "strong": 1.0}


class InputError(Exception):
    pass


# Each rule: dim, key, kind, weight, fix text.
#   bool   -> full weight if true
#   tri    -> none/partial/(comprehensive|established|all-tiers) = 0 / 0.5 / 1
#   pct    -> weight * value/100, target = threshold
#   band   -> value must lie in [lo, hi] for full weight (a cadence or a count)
#   atleast-> value >= threshold for full weight, half weight when >=1
#   scale  -> 0-10 score, weight * value/10, target = threshold
#   inverse-> count of open items; full weight at 0, half at <=5, none above
R = []


def rule(dim, key, kind, weight, fix, target=None, lo=None, hi=None):
    R.append(dict(dim=dim, key=key, kind=kind, weight=weight, fix=fix, target=target, lo=lo, hi=hi))


rule("strategy", "written_strategy", "bool", 25, "publish a written, signed data strategy and set 'written_strategy': true")
rule("strategy", "themes_count", "band", 15, "cut or merge themes to 3-5 (a bounded strategy)", lo=3, hi=5)
rule("strategy", "kpis_count", "band", 15, "define 3-5 attributable data KPIs (no vanity metrics)", lo=3, hi=5)
rule("strategy", "ties_to_business_outcomes", "tri", 20, "attach a P&L or risk outcome to each theme until the value is 'strong'")
rule("strategy", "board_review_cadence_months", "band", 15, "put the data strategy on the board agenda every 1-3 months", lo=1, hi=3)
rule("strategy", "monetization_thesis_defined", "bool", 10, "write a one-page monetization thesis (internal value or external product)")

rule("governance", "policy_published", "bool", 15, "publish and sign the data governance policy")
rule("governance", "council_active", "bool", 10, "stand up an executive data council that meets at least quarterly")
rule("governance", "working_group_active", "bool", 10, "stand up a stewards/platform/privacy working group meeting at least monthly")
rule("governance", "data_owners_assigned_pct", "pct", 15, "assign a named owner to every in-scope domain", target=80)
rule("governance", "classification_in_use", "bool", 10, "publish the classification scheme and wire it to access controls")
rule("governance", "catalog_state", "tri", 15, "certify the top 50 datasets in the catalog (owner, classification, lineage)")
rule("governance", "lineage_coverage_pct", "pct", 15, "add dataset-level lineage on the critical datasets", target=80)
rule("governance", "internal_audit_cadence_months", "band", 10, "run an internal governance audit every 1-3 months", lo=1, hi=3)
rule("governance", "open_audit_findings", "inverse", 10, "close open audit findings, oldest first, each with an owner and a date")

rule("quality", "critical_datasets_with_sla_pct", "pct", 25, "publish an SLA (freshness, completeness, owner, on-call) for each remaining critical dataset", target=80)
rule("quality", "sla_hit_rate_pct", "pct", 25, "find the top two causes of SLA misses and fix them", target=95)
rule("quality", "incident_runbook_in_use", "bool", 15, "publish a data incident runbook and run a tabletop")
rule("quality", "automated_quality_tests", "tri", 20, "run automated tests in the orchestrator on every critical dataset, failures fail the run")
rule("quality", "dq_owners_named", "bool", 10, "name one data-quality owner per critical dataset")
rule("quality", "postmortems_completed_pct", "pct", 5, "write a postmortem for every data incident within 5 business days", target=80)

rule("platform", "single_warehouse_or_lakehouse", "bool", 20, "consolidate analytic compute on one primary warehouse or lakehouse")
rule("platform", "orchestration_in_place", "bool", 10, "standardize on one orchestrator")
rule("platform", "transformation_framework", "tri", 15, "move transformations into one tested SQL framework")
rule("platform", "catalog_lineage_tooling", "tri", 15, "adopt catalog and lineage tooling")
rule("platform", "observability", "tri", 15, "monitor freshness, volume and schema drift on pipelines")
rule("platform", "cost_attribution", "tri", 10, "tag spend per data product or owning team")
rule("platform", "vendor_consolidation_score", "scale", 10, "cut overlapping vendors until the self-score reaches 7/10", target=7)
rule("platform", "data_products_count", "atleast", 5, "name and own at least 10 data products (each with an SLA and an owner)", target=10)

rule("people", "cdo_or_head_of_data_filled", "bool", 20, "appoint a head of data with a named mandate")
rule("people", "data_engineers", "atleast", 20, "grow data engineering to at least 5 (2 is the floor for on-call cover)", target=5)
rule("people", "analytics_engineers", "atleast", 15, "hire analytics engineers (target 2)", target=2)
rule("people", "governance_lead", "bool", 15, "assign a governance lead")
rule("people", "stewards_assigned", "bool", 10, "name a steward per critical domain")
rule("people", "literacy_program", "tri", 20, "run a data literacy program across engineering, product and executive tiers")


def as_number(dim: str, key: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{dim}.{key} must be a number, got {json.dumps(v)}")
    return float(v)


def evaluate(r: dict, v: Any) -> tuple[float, str | None, str | None]:
    """Return (fraction earned 0..1, gap text or None, finding text or None)."""
    dim, key, kind = r["dim"], r["key"], r["kind"]
    if kind == "bool":
        if not isinstance(v, bool):
            raise InputError(f"{dim}.{key} must be true or false, got {json.dumps(v)}")
        return (1.0, None, f"{key} = true") if v else (0.0, f"{key} = false: {r['fix']}", None)
    if kind == "tri":
        if not isinstance(v, str) or v.strip().lower() not in TRI:
            raise InputError(f"{dim}.{key} must be one of none|partial|strong|comprehensive|established|all-tiers, got {json.dumps(v)}")
        f = TRI[v.strip().lower()]
        return (f, None, f"{key} = {v}") if f == 1.0 else (f, f"{key} = {v}: {r['fix']}", None)
    n = as_number(dim, key, v)
    if kind == "pct":
        if not 0 <= n <= 100:
            raise InputError(f"{dim}.{key} must be 0-100, got {n:g}")
        f = n / 100.0
        if n >= r["target"]:
            return 1.0, None, f"{key} = {n:g} (target >= {r['target']})"
        return f, f"{key} = {n:g}, target >= {r['target']}: {r['fix']}", None
    if kind == "scale":
        if not 0 <= n <= 10:
            raise InputError(f"{dim}.{key} must be 0-10, got {n:g}")
        if n >= r["target"]:
            return min(1.0, n / 10.0), None, f"{key} = {n:g}/10"
        return n / 10.0, f"{key} = {n:g}/10, target >= {r['target']}: {r['fix']}", None
    if n < 0:
        raise InputError(f"{dim}.{key} must not be negative, got {n:g}")
    if kind == "band":
        if r["lo"] <= n <= r["hi"]:
            return 1.0, None, f"{key} = {n:g} (inside {r['lo']}-{r['hi']})"
        return (0.5 if n > 0 else 0.0), f"{key} = {n:g}, target {r['lo']}-{r['hi']}: {r['fix']}", None
    if kind == "atleast":
        if n >= r["target"]:
            return 1.0, None, f"{key} = {n:g} (target >= {r['target']})"
        return (0.5 if n >= 1 else 0.0), f"{key} = {n:g}, target >= {r['target']}: {r['fix']}", None
    if kind == "inverse":
        if n == 0:
            return 1.0, None, f"{key} = 0"
        return (0.5 if n <= 5 else 0.0), f"{key} = {n:g}, target 0: {r['fix']}", None
    raise AssertionError(kind)


def band_for(score: int) -> str:
    for lo, hi, label in BANDS:
        if lo <= score <= hi:
            return label
    return "Unknown"


def assess(raw: dict) -> dict:
    known = {r["key"] for r in R}
    dims_out = []
    gaps = []
    total_fields = len(R)
    provided_fields = 0
    unknown = []
    for dim in DIMENSIONS:
        sect = raw.get(dim)
        if sect is not None and not isinstance(sect, dict):
            raise InputError(f"'{dim}' must be an object of fields, got {type(sect).__name__}")
        sect = sect or {}
        rules = [r for r in R if r["dim"] == dim]
        for k in sect:
            if k not in {r["key"] for r in rules}:
                unknown.append(f"{dim}.{k}")
        earned = avail = 0.0
        missing, findings = [], []
        for r in rules:
            if r["key"] not in sect or sect[r["key"]] is None:
                missing.append(r["key"])
                continue
            provided_fields += 1
            frac, gap, ok = evaluate(r, sect[r["key"]])
            earned += frac * r["weight"]
            avail += r["weight"]
            if ok:
                findings.append(ok)
            if gap:
                gaps.append({"dimension": dim, "gap": gap, "points_lost": round((1 - frac) * r["weight"], 1)})
        score = round(earned / avail * 100) if avail else None
        dims_out.append({
            "name": dim, "score": score, "band": band_for(score) if score is not None else None,
            "fields_provided": len(rules) - len(missing), "fields_total": len(rules),
            "not_provided": missing, "met": findings,
        })
    if provided_fields == 0:
        raise InputError("no recognized fields: expected objects under strategy/governance/quality/platform/people "
                         "(run with --list-fields)")
    scored = [d for d in dims_out if d["score"] is not None]
    overall = round(sum(d["score"] for d in scored) / len(scored))
    coverage = round(provided_fields / total_fields * 100)
    withheld = coverage < 50
    if withheld:
        miss = [f"{d['name']}.{k}" for d in dims_out for k in d["not_provided"]]
        gaps.append({"dimension": "input", "points_lost": 100.0,
                     "gap": f"only {provided_fields}/{total_fields} fields supplied ({coverage}%), under the 50% needed for an overall score; "
                            f"supply at least {total_fields // 2 + 1 - provided_fields} more, e.g. {', '.join(miss[:3])}"})
    gaps.sort(key=lambda g: -g["points_lost"])
    return {
        "org_name": raw.get("org_name", ""),
        "as_of": raw.get("as_of", ""),
        "read": {"fields_provided": provided_fields, "fields_total": total_fields,
                 "coverage_pct": coverage, "dimensions_scored": [d["name"] for d in scored],
                 "dimensions_not_provided": [d["name"] for d in dims_out if d["score"] is None],
                 "unrecognized_fields": unknown},
        "overall": {"score": None if withheld else overall, "band": None if withheld else band_for(overall),
                    "basis": "withheld: under 50% of fields supplied" if withheld else f"mean of {len(scored)} scored dimension(s), {coverage}% of fields supplied; "
                             "bands are an internal heuristic"},
        "dimensions": dims_out,
        "gaps": gaps,
        "next_actions": [f"[{g['dimension']}] {g['gap']}" for g in gaps[:3]],
        "verdict": f"FIX {len(gaps)} gap(s)" if gaps else "PASS",
    }


def render_text(res: dict) -> str:
    o, rd = res["overall"], res["read"]
    L = [f"# Data maturity - {res['org_name'] or '(unnamed org)'} (as of {res['as_of'] or 'not given'})",
         f"Read: {rd['fields_provided']}/{rd['fields_total']} fields ({rd['coverage_pct']}%); "
         f"scored {', '.join(rd['dimensions_scored'])}."]
    if rd["dimensions_not_provided"]:
        L.append(f"Not provided, not scored: {', '.join(rd['dimensions_not_provided'])}.")
    if rd["unrecognized_fields"]:
        L.append(f"Ignored unrecognized fields: {', '.join(rd['unrecognized_fields'])}.")
    ov = "not shown" if o["score"] is None else f"{o['score']}/100 - {o['band']}"
    L += ["", f"Overall: {ov}  ({o['basis']})", "",
          "| Dimension | Score | Band | Fields read |", "|---|---|---|---|"]
    for d in res["dimensions"]:
        sc = f"{d['score']}/100" if d["score"] is not None else "not scored"
        L.append(f"| {d['name']} | {sc} | {d['band'] or '-'} | {d['fields_provided']}/{d['fields_total']} |")
    if res["gaps"]:
        L += ["", "## Gaps (largest first)"]
        for g in res["gaps"]:
            L.append(f"- [{g['dimension']}] {g['gap']}")
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", res["verdict"]]
    return "\n".join(L)


def list_fields() -> str:
    out = []
    for r in R:
        out.append(f"{r['dim']}.{r['key']}  ({r['kind']}, weight {r['weight']})")
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Score data maturity from a self-reported JSON state (stdlib only).",
                                epilog="Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.")
    p.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report here instead of stdout")
    p.add_argument("--list-fields", action="store_true", help="print every accepted field and exit")
    a = p.parse_args()
    if a.list_fields:
        print(list_fields())
        return 0
    src = a.input_opt or a.input
    if not src:
        print("error: no input file given (pass a path, --input PATH or - for stdin)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise InputError(f"top level must be a JSON object, got {type(raw).__name__}")
        res = assess(raw)
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(res, indent=2) if (a.json or a.format == "json") else render_text(res)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if res["gaps"] else 0


if __name__ == "__main__":
    sys.exit(main())
