#!/usr/bin/env python3
"""
partner_evaluation_scorer.py - Score a potential partner on 6 dimensions (1-5 each).

Reads a partner spec (YAML subset or JSON). Every field the scorer uses must be
present: a missing field leaves its dimension "not assessed" and the verdict
INCOMPLETE, it is never scored as zero or filled with a default.

Score bands (internal heuristic from the skill, not an external benchmark):
  25-30 GREEN-LIGHT, 18-24 YELLOW (pilot first), below 18 RED.
A dimension scoring 2 or less is reported as a finding on its own.

Usage:
    python3 partner_evaluation_scorer.py partner.yaml
    python3 partner_evaluation_scorer.py partner.yaml --format json

Exit codes: 0 green-light with no weak dimension; 1 findings (yellow, red, weak
dimension or incomplete data); 2 unusable input.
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


DIMENSIONS = ["Strategic fit", "Economic potential", "Partner credibility",
              "Mutual commitment", "Operational fit", "Exit-ability"]

# (dimension, key path, kind) fields each dimension needs
REQUIRED = {
    "Strategic fit": [("ideal_customer_overlap", "bool"), ("vertical_alignment", "bool"),
                      ("geographic_alignment", "bool"), ("technology_alignment", "bool")],
    "Economic potential": [("realistic_pipeline_24mo", "num")],
    "Partner credibility": [("partner_age_years", "num"), ("partner_revenue_annual", "num"),
                            ("named_customers_count", "num"), ("technical_capability", "bool"),
                            ("brand_recognition", "bool")],
    "Mutual commitment": [("partner_commitment.dedicated_fte_count", "num"),
                          ("partner_commitment.executive_sponsor_named", "bool"),
                          ("partner_commitment.budget_committed", "num"),
                          ("partner_commitment.specific_targets_agreed", "bool")],
    "Operational fit": [("operational_fit.crm_integration_feasible", "bool"),
                        ("operational_fit.cultural_match", "bool"),
                        ("operational_fit.process_compatibility", "bool"),
                        ("operational_fit.timezone_overlap_acceptable", "bool"),
                        ("operational_fit.language_compatible", "bool")],
    "Exit-ability": [("creates_customer_lock_in", "bool"), ("requires_irreversible_engineering", "bool"),
                     ("exclusive_arrangement", "bool"), ("clear_exit_terms_in_term_sheet", "bool")],
}

# What to do when an attribute is the weak point. Keyed by field name.
FIX = {
    "ideal_customer_overlap": "Ask the partner for 5 named accounts that are in your ICP and theirs; no named accounts means referral-only pilot.",
    "vertical_alignment": "Narrow the scope to the one vertical both sides sell into and write it into the term sheet.",
    "geographic_alignment": "Limit the territory to regions where both sides have sales coverage.",
    "technology_alignment": "Run a 2-week integration spike before signing; scope the deal to what the spike proves.",
    "partner_age_years": "Ask for audited or bank-verified financials; cap committed spend until the partner has 24 months of references.",
    "partner_revenue_annual": "Request last two years of revenue; require a parent guarantee or prepayment if revenue is under 1,000,000.",
    "named_customers_count": "Require 3 customer references you can call before signing.",
    "technical_capability": "Ask for a technical demo or certified engineer names; make certification a milestone.",
    "brand_recognition": "Do not lead with their brand in co-marketing; test with a joint webinar before paying for events.",
    "dedicated_fte_count": "Make the term sheet name at least 1 dedicated FTE on their side, with a start date.",
    "executive_sponsor_named": "Require a named executive sponsor and a quarterly sponsor meeting in the term sheet.",
    "budget_committed": "Ask for a committed co-marketing or enablement budget; match, do not exceed, their amount.",
    "specific_targets_agreed": "Agree 12-month targets (pipeline, deals, integrations live) and sign them off in writing.",
    "crm_integration_feasible": "Scope the CRM or deal-registration integration before launch, or run deal registration manually in the pilot.",
    "cultural_match": "Name one day-to-day owner on each side and a weekly sync for the first 90 days.",
    "process_compatibility": "Map the hand-offs (lead, quote, support) on one page and agree who owns each.",
    "timezone_overlap_acceptable": "Set a fixed overlap window for the weekly sync and escalation path.",
    "language_compatible": "Agree the working language and who translates collateral and contracts.",
    "creates_customer_lock_in": "Add data export and transition-assistance clauses so customers can leave.",
    "requires_irreversible_engineering": "Put the work behind an adapter layer and gate the build on a signed pilot milestone.",
    "exclusive_arrangement": "Replace open-ended exclusivity with a performance gate: exclusivity lapses if the partner misses target for 2 consecutive quarters.",
    "clear_exit_terms_in_term_sheet": "Add a termination-for-convenience clause (the skill's reseller template uses 90-day notice) and a wind-down clause to the term sheet.",
}
# attributes where True is the bad value
BAD_WHEN_TRUE = {"creates_customer_lock_in", "requires_irreversible_engineering", "exclusive_arrangement"}


def lookup(spec: dict[str, Any], path: str):
    cur: Any = spec
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur or cur[part] is None:
            return None
        cur = cur[part]
    return cur


def read_field(spec: dict[str, Any], path: str, kind: str):
    v = lookup(spec, path)
    if v is None:
        return None
    if kind == "bool":
        if not isinstance(v, bool):
            raise InputError(f"{path} must be yes/no or true/false, got {v!r}")
    else:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise InputError(f"{path} must be a plain number (no $ or commas), got {v!r}")
        if v < 0:
            raise InputError(f"{path} must not be negative, got {v!r}")
    return v


def short(path: str) -> str:
    return path.split(".")[-1]


def score_dimension(name: str, vals: dict[str, Any]) -> tuple[int, str, list[tuple[str, Any]]]:
    """Return (score, rationale, weak_attributes[(field, value)])."""
    g = lambda k: vals[k]
    weak: list[tuple[str, Any]] = []
    if name == "Strategic fit":
        keys = ["ideal_customer_overlap", "vertical_alignment", "geographic_alignment", "technology_alignment"]
        n = sum(1 for k in keys if g(k))
        weak = [(k, g(k)) for k in keys if not g(k)]
        return min(5, n + 1), f"{n}/4 fit attributes true", weak
    if name == "Economic potential":
        p = g("realistic_pipeline_24mo")
        s = 5 if p >= 5_000_000 else 4 if p >= 1_000_000 else 3 if p >= 250_000 else 2 if p >= 50_000 else 1
        return s, f"24-month pipeline {p:,.0f}", ([("realistic_pipeline_24mo", p)] if s <= 2 else [])
    if name == "Partner credibility":
        checks = [("partner_age_years", g("partner_age_years") > 5), ("partner_revenue_annual", g("partner_revenue_annual") > 1_000_000),
                  ("named_customers_count", g("named_customers_count") > 5), ("technical_capability", g("technical_capability")),
                  ("brand_recognition", g("brand_recognition"))]
        n = sum(1 for _, ok in checks if ok)
        weak = [(k, g(k)) for k, ok in checks if not ok]
        return max(1, n), f"{n}/5 credibility checks (age>5y, revenue>1M, >5 customers, tech, brand)", weak
    if name == "Mutual commitment":
        checks = [("dedicated_fte_count", g("dedicated_fte_count") >= 1), ("executive_sponsor_named", g("executive_sponsor_named")),
                  ("budget_committed", g("budget_committed") > 0), ("specific_targets_agreed", g("specific_targets_agreed"))]
        n = sum(1 for _, ok in checks if ok)
        weak = [(k, g(k)) for k, ok in checks if not ok]
        return min(5, n + 1), f"{n}/4 commitments (FTE>=1, sponsor, budget>0, targets)", weak
    if name == "Operational fit":
        keys = ["crm_integration_feasible", "cultural_match", "process_compatibility", "timezone_overlap_acceptable", "language_compatible"]
        n = sum(1 for k in keys if g(k))
        weak = [(k, g(k)) for k in keys if not g(k)]
        return max(1, n), f"{n}/5 operational attributes true", weak
    # Exit-ability: higher = easier exit
    checks = [("creates_customer_lock_in", not g("creates_customer_lock_in")),
              ("requires_irreversible_engineering", not g("requires_irreversible_engineering")),
              ("exclusive_arrangement", not g("exclusive_arrangement")),
              ("clear_exit_terms_in_term_sheet", g("clear_exit_terms_in_term_sheet"))]
    n = sum(1 for _, ok in checks if ok)
    weak = [(k, g(k)) for k, ok in checks if not ok]
    return min(5, n + 1), f"{n}/4 exit protections in place", weak


def evaluate(spec: dict[str, Any]) -> dict[str, Any]:
    dims: list[dict[str, Any]] = []
    missing_total: list[str] = []
    for name in DIMENSIONS:
        vals: dict[str, Any] = {}
        missing: list[str] = []
        for path, kind in REQUIRED[name]:
            v = read_field(spec, path, kind)
            if v is None:
                missing.append(path)
            else:
                vals[short(path)] = v
        if missing:
            missing_total += missing
            dims.append({"dimension": name, "score": None, "rationale": "not assessed: missing " + ", ".join(missing), "weak": []})
            continue
        score, why, weak = score_dimension(name, vals)
        dims.append({"dimension": name, "score": score, "rationale": why, "weak": weak})

    assessed = [d for d in dims if d["score"] is not None]
    if not assessed:
        raise InputError("none of the 6 dimensions could be assessed; the file has none of the fields listed in SKILL.md")
    total = sum(d["score"] for d in assessed)

    findings: list[dict[str, Any]] = []
    for d in dims:
        if d["score"] is None:
            findings.append({"dimension": d["dimension"], "input": "(absent)", "rule": "all fields for this dimension are required",
                             "fix": "Add " + ", ".join(d["rationale"].split("missing ")[1].split(", ")) + " to the partner file; ask the partner if you do not know."})
        elif d["score"] <= 2:
            quoted = "; ".join(f"{k}: {json.dumps(v)}" for k, v in d["weak"]) or d["rationale"]
            fixes = " ".join(FIX[k] for k, _ in d["weak"] if k in FIX) or "Ask the partner to name accounts behind the pipeline estimate; if under 250,000 run a 90-day pilot with no dedicated headcount."
            findings.append({"dimension": d["dimension"], "input": quoted, "rule": f"score {d['score']}/5 (weak is 2 or less; internal heuristic)", "fix": fixes})

    complete = len(assessed) == len(dims)
    if complete:
        rec = "GREEN-LIGHT" if total >= 25 else "YELLOW" if total >= 18 else "RED"
        reason = {"GREEN-LIGHT": "25 or more of 30: invest at standard terms.",
                  "YELLOW": "18-24 of 30: structure a 3-6 month pilot with limited investment first.",
                  "RED": "Below 18 of 30: decline or restructure before proceeding."}[rec]
        if rec != "GREEN-LIGHT":
            findings.append({"dimension": "Total", "input": f"{total}/30", "rule": "bands 25 / 18 (internal heuristic in SKILL.md)",
                             "fix": reason})
    else:
        rec = "INCOMPLETE"
        reason = f"{len(assessed)}/6 dimensions assessed; no recommendation until the rest are filled in."

    # Paste-ready artifact: term-sheet conditions from every weak attribute across all dimensions
    conditions = []
    for d in dims:
        for k, v in d["weak"]:
            if k in FIX and FIX[k] not in conditions:
                conditions.append(FIX[k])
    ranked = sorted([f for f in findings if f["dimension"] != "Total"], key=lambda f: next((d["score"] if d["score"] is not None else 0 for d in dims if d["dimension"] == f["dimension"]), 0))
    actions = [f"{f['dimension']}: {f['fix']}" for f in ranked][:3]
    if not actions and findings:
        actions = [findings[0]["fix"]]
    return {"partner_name": spec.get("name"), "read": {"dimensions_assessed": len(assessed), "dimensions_total": 6,
            "missing_fields": missing_total},
            "dimension_scores": [{"dimension": d["dimension"], "score": d["score"], "rationale": d["rationale"]} for d in dims],
            "total": total if complete else None, "recommendation": rec, "recommendation_reasoning": reason,
            "findings": findings, "next_actions": actions, "term_sheet_conditions": conditions}


def render_text(r: dict[str, Any]) -> str:
    out = [f"# Partner Evaluation: {r['partner_name'] or '(unnamed)'}", ""]
    rd = r["read"]
    out.append(f"Read: {rd['dimensions_assessed']}/{rd['dimensions_total']} dimensions assessed"
               + (f"; missing fields: {', '.join(rd['missing_fields'])}" if rd["missing_fields"] else ""))
    out += ["", "| Dimension | Score | Basis |", "|---|---|---|"]
    for d in r["dimension_scores"]:
        out.append(f"| {d['dimension']} | {'n/a' if d['score'] is None else str(d['score']) + '/5'} | {d['rationale']} |")
    out.append("")
    if r["total"] is not None:
        out.append(f"Total: {r['total']}/30 (bands are an internal heuristic)")
    if r["findings"]:
        out += ["", "## Findings"]
        for i, f in enumerate(r["findings"], 1):
            out.append(f"{i}. **{f['dimension']}**: `{f['input']}`. Rule: {f['rule']}. Fix: {f['fix']}")
    if r["term_sheet_conditions"]:
        out += ["", "## Term-sheet conditions (paste-ready)"]
        out += [f"- {c}" for c in r["term_sheet_conditions"]]
    if r["next_actions"]:
        out += ["", "## Next actions"]
        out += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append("")
    n = len(r["findings"])
    out.append(f"{'PASS' if n == 0 else f'FIX {n} issue' + ('s' if n != 1 else '')}: {r['recommendation']}"
               + (f" ({r['total']}/30)" if r["total"] is not None else ""))
    return "\n".join(out)


def main() -> int:
    p = common_args("Score a potential partner on 6 evaluation dimensions", "--partner", "partner spec file (YAML subset or JSON)")
    args = p.parse_args()
    try:
        spec = load_spec(resolve_input(args))
        result = evaluate(spec)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    emit(args, render_text(result), result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
