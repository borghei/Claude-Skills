#!/usr/bin/env python3
"""
lean_canvas_validator.py — Audit a Lean Canvas for completeness,
specificity, and early-adopter discipline.

Stdlib only. Text (markdown) or JSON output.

Usage:
    python3 lean_canvas_validator.py canvas.json
    python3 lean_canvas_validator.py --input canvas.json --format json

Exit codes: 0 no findings, 1 findings (fail or warn), 2 unusable input
(missing file, invalid JSON, wrong shape, or no canvas block present).
Info items are reported but do not change the exit code.

Input schema:
{
  "canvas_name": "Acme — v1",
  "as_of": "2026-05-27",
  "problem": {
      "top_problems": ["...", "...", "..."],
      "existing_alternatives": ["..."]
  },
  "customer_segments": {
      "target": "...",
      "early_adopters_named": ["P1 - workaround X", "P2 - workaround Y"]
  },
  "unique_value_proposition": {
      "statement": "...",
      "names_segment": true,
      "names_outcome": true,
      "names_differentiator": true
  },
  "solution": {
      "features": ["...", "...", "..."]
  },
  "channels": [
      {"name": "...", "test_plan": "...", "cac_estimate_usd": 0}
  ],
  "revenue_streams": {
      "pricing_model": "subscription",
      "price_point": "...",
      "ltv_estimate_usd": 0,
      "first_10k_mrr_plan": "..."
  },
  "cost_structure": {
      "monthly_burn_usd": 0,
      "cac_estimate_usd": 0,
      "fixed_pct": 0,
      "top_lines": ["..."]
  },
  "key_metrics": {
      "north_star": "...",
      "input_metrics": ["...", "..."]
  },
  "unfair_advantage": {
      "current": "...",
      "honest_classification": "real|aspirational|none-yet",
      "plan_to_build": "..."
  },
  "assumptions": [
      {"block": "...", "statement": "...", "risk": "high|medium|low",
       "evidence": "high|medium|low|none", "test_planned": true}
  ]
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


GENERIC_TERMS = {
    "everyone", "all businesses", "all companies", "tbd",
    "world-class", "cutting-edge", "best-in-class",
    "online marketing", "social media", "execution", "first mover",
    "first-mover", "we move faster", "passion", "great team", "hard work",
    "best ai-powered", "ai-powered",
}

# A target that is only one of these words is not a segment.
VAGUE_SEGMENTS = {
    "businesses", "business", "companies", "people", "users", "customers",
    "consumers", "smbs", "smes", "teams", "everyone", "anyone",
}

REQUIRED_BLOCKS = [
    "problem", "customer_segments", "unique_value_proposition", "solution",
    "channels", "revenue_streams", "cost_structure", "key_metrics",
    "unfair_advantage",
]

BLOCK_TYPES = {
    "problem": dict, "customer_segments": dict,
    "unique_value_proposition": dict, "solution": dict, "channels": list,
    "revenue_streams": dict, "cost_structure": dict, "key_metrics": dict,
    "unfair_advantage": dict, "assumptions": list,
}


class InputError(Exception):
    pass


def issue(severity: str, block: str, message: str, quote: str, fix: str) -> dict[str, str]:
    return {"severity": severity, "block": block, "message": message,
            "quote": quote, "fix": fix}


def has_generic(text: str) -> list[str]:
    if not isinstance(text, str) or not text:
        return []
    t = text.lower()
    return sorted(g for g in GENERIC_TERMS
                  if re.search(r"(?<![a-z])" + re.escape(g) + r"(?![a-z])", t))


def check_shape(c: dict[str, Any]) -> None:
    present = [b for b in REQUIRED_BLOCKS if b in c]
    if not present:
        raise InputError("no Lean Canvas blocks found; expected keys such as "
                         "problem, customer_segments, unique_value_proposition (see --help)")
    for k, t in BLOCK_TYPES.items():
        if k in c and c[k] is not None and not isinstance(c[k], t):
            raise InputError(f"'{k}' must be a JSON {'object' if t is dict else 'array'}, "
                             f"got {type(c[k]).__name__}")
    for k in ("top_problems", "existing_alternatives"):
        v = (c.get("problem") or {}).get(k)
        if v is not None and not isinstance(v, list):
            raise InputError(f"problem.{k} must be a list")
    v = (c.get("customer_segments") or {}).get("early_adopters_named")
    if v is not None and not isinstance(v, list):
        raise InputError("customer_segments.early_adopters_named must be a list")
    for k in ("features",):
        v = (c.get("solution") or {}).get(k)
        if v is not None and not isinstance(v, list):
            raise InputError("solution.features must be a list")
    for ch in c.get("channels") or []:
        if not isinstance(ch, dict):
            raise InputError("each channels entry must be an object with name/test_plan")
    for a in c.get("assumptions") or []:
        if not isinstance(a, dict):
            raise InputError("each assumptions entry must be an object")


def check_problem(c: dict[str, Any]) -> list[dict]:
    out = []
    p = c.get("problem") or {}
    probs = p.get("top_problems") or []
    if not probs:
        out.append(issue("fail", "problem", "no problems listed", "top_problems: []",
            "List the top 3 problems for the named segment, each as a sentence they would say."))
    elif len(probs) > 3:
        out.append(issue("warn", "problem", f"{len(probs)} problems listed; limit is 3",
            "; ".join(map(str, probs[3:])),
            "Move these to the backlog; keep the 3 most painful."))
    elif len(probs) == 1:
        out.append(issue("info", "problem", "only 1 problem listed; the canvas asks for up to 3",
            str(probs[0]), "Add the 2 next-most-painful problems, or confirm one is enough."))
    alt = p.get("existing_alternatives") or []
    if not alt:
        out.append(issue("fail", "problem", "no existing alternatives listed",
            "existing_alternatives: []",
            "Write how the segment solves each problem today (spreadsheet, agency, 'live with it')."))
    return out


def check_segments(c: dict[str, Any]) -> list[dict]:
    out = []
    s = c.get("customer_segments") or {}
    target = s.get("target") or ""
    if not target:
        out.append(issue("fail", "customer_segments", "no target segment", "target: \"\"",
            "Name one segment by role, size and context, e.g. 'owners of 1-3 location restaurants'."))
    elif target.strip().lower() in VAGUE_SEGMENTS or has_generic(target):
        out.append(issue("warn", "customer_segments", "target is generic, not a segment",
            target, "Narrow to one role + context + size; name who buys first."))
    ea = s.get("early_adopters_named") or []
    if len(ea) < 5:
        out.append(issue("warn", "customer_segments",
            f"only {len(ea)} early adopters named; threshold is 5 (heuristic from the framework)",
            "; ".join(map(str, ea)) or "early_adopters_named: []",
            f"Add {5 - len(ea)} real people or companies, each with the workaround they use today."))
    return out


def check_uvp(c: dict[str, Any]) -> list[dict]:
    out = []
    u = c.get("unique_value_proposition") or {}
    stmt = u.get("statement") or ""
    if not stmt:
        return [issue("fail", "unique_value_proposition", "no UVP statement", "statement: \"\"",
            "Write one sentence: '[outcome] for [segment] that [differentiator]'.")]
    g = has_generic(stmt)
    if g:
        out.append(issue("warn", "unique_value_proposition",
            f"UVP uses generic terms: {', '.join(g)}", stmt,
            "Replace the buzzwords with the measurable outcome and who gets it."))
    if len(stmt) > 200:
        out.append(issue("warn", "unique_value_proposition",
            f"UVP is {len(stmt)} chars; limit is 200 (one sentence)", stmt[:80] + "...",
            "Cut to one sentence under 200 characters."))
    for flag, what in (("names_segment", "segment"), ("names_outcome", "outcome (measurable change)"),
                       ("names_differentiator", "differentiator from existing alternatives")):
        if not u.get(flag):
            out.append(issue("warn", "unique_value_proposition", f"UVP does not name the {what}",
                stmt, f"Rewrite the sentence to name the {what}, then set {flag} to true."))
    return out


def check_solution(c: dict[str, Any]) -> list[dict]:
    out = []
    feats = (c.get("solution") or {}).get("features") or []
    if not feats:
        out.append(issue("fail", "solution", "no solution features listed", "features: []",
            "List at most 3 features, one per top problem."))
    elif len(feats) > 3:
        out.append(issue("warn", "solution", f"{len(feats)} features; limit is 3",
            "; ".join(map(str, feats)),
            f"Keep the 3 that map to your top problems; move {', '.join(map(str, feats[3:]))} to the backlog."))
    return out


def check_channels(c: dict[str, Any]) -> list[dict]:
    out = []
    chans = c.get("channels") or []
    if not chans:
        return [issue("fail", "channels", "no channels defined", "channels: []",
            "Add 1-3 channels you can test within four weeks, each with a test plan.")]
    if len(chans) > 4:
        out.append(issue("info", "channels", f"{len(chans)} channels; testing all in parallel rarely works",
            ", ".join(str(ch.get("name", "")) for ch in chans), "Pick the 2 cheapest to test first."))
    for ch in chans:
        name = str(ch.get("name") or "")
        if not name or has_generic(name):
            out.append(issue("warn", "channels", "channel name is generic or empty", name or "(blank)",
                "Name the specific place, e.g. 'r/restaurateurs posts', not 'social media'."))
        if not ch.get("test_plan"):
            out.append(issue("warn", "channels", f"channel '{name}' has no test plan", name,
                "Add test_plan: what you will do, for how long, and the pass threshold."))
        if not ch.get("cac_estimate_usd"):
            out.append(issue("info", "channels", f"channel '{name}' has no CAC estimate", name,
                "Add cac_estimate_usd as your best guess and label it a guess."))
    return out


def check_revenue(c: dict[str, Any]) -> list[dict]:
    out = []
    r = c.get("revenue_streams") or {}
    if not r.get("pricing_model"):
        out.append(issue("fail", "revenue_streams", "no pricing model", "pricing_model: missing",
            "Set pricing_model (subscription, usage, one-off, marketplace fee)."))
    if not r.get("price_point"):
        out.append(issue("warn", "revenue_streams", "no price point set", "price_point: missing",
            "Set a concrete price, e.g. '$49/location/month'."))
    if not r.get("ltv_estimate_usd"):
        out.append(issue("warn", "revenue_streams", "no LTV estimate", "ltv_estimate_usd: missing",
            "Estimate price x expected months retained and record it."))
    if not r.get("first_10k_mrr_plan"):
        out.append(issue("info", "revenue_streams", "no plan to first $10K MRR",
            "first_10k_mrr_plan: missing", "Write how many customers at the price reach $10K MRR."))
    return out


def check_costs(c: dict[str, Any]) -> list[dict]:
    out = []
    cs = c.get("cost_structure") or {}
    if not cs.get("monthly_burn_usd"):
        out.append(issue("warn", "cost_structure", "no monthly burn estimate",
            "monthly_burn_usd: missing", "Add monthly_burn_usd (salaries + tools + hosting)."))
    if not cs.get("cac_estimate_usd"):
        out.append(issue("warn", "cost_structure", "no CAC estimate", "cac_estimate_usd: missing",
            "Add cac_estimate_usd, from the channel tests or a labelled guess."))
    top = cs.get("top_lines") or []
    if len(top) < 3:
        out.append(issue("info", "cost_structure", f"{len(top)} cost lines listed; 3 expected",
            "; ".join(map(str, top)) or "top_lines: []", "List the three biggest cost lines."))
    return out


def check_metrics(c: dict[str, Any]) -> list[dict]:
    out = []
    m = c.get("key_metrics") or {}
    if not m.get("north_star"):
        out.append(issue("fail", "key_metrics", "no North Star metric", "north_star: missing",
            "Name one metric that shows customers get value, e.g. 'shifts swapped per week'."))
    inputs = m.get("input_metrics") or []
    if len(inputs) > 5:
        out.append(issue("warn", "key_metrics", f"{len(inputs)} input metrics; typical is 2-4",
            "; ".join(map(str, inputs)), "Keep the 2-4 that move the North Star."))
    return out


def check_unfair_advantage(c: dict[str, Any]) -> list[dict]:
    out = []
    u = c.get("unfair_advantage") or {}
    current = u.get("current") or ""
    cls = (u.get("honest_classification") or "").lower()
    if not current and not cls:
        return [issue("warn", "unfair_advantage", "block empty", "current: missing",
            "Most startups have none yet: set honest_classification 'none-yet' and plan_to_build.")]
    g = has_generic(current)
    if g:
        out.append(issue("warn", "unfair_advantage", f"contains generic non-moat: {', '.join(g)}",
            current, "Replace with insider data, an owned audience or a contract; else mark 'none-yet'."))
        if cls == "real":
            out.append(issue("warn", "unfair_advantage", "classified 'real' but the text is a non-moat",
                current, "Set honest_classification to 'none-yet' and add plan_to_build."))
    if cls == "aspirational":
        out.append(issue("info", "unfair_advantage", "marked aspirational", current,
            "Keep it separate from real advantages; add plan_to_build."))
    if cls == "none-yet" and not u.get("plan_to_build"):
        out.append(issue("warn", "unfair_advantage", "no advantage and no plan to build one",
            "honest_classification: none-yet", "Add plan_to_build: the one asset you will accumulate."))
    return out


def check_assumptions(c: dict[str, Any]) -> list[dict]:
    asums = c.get("assumptions") or []
    if not asums:
        return [issue("warn", "assumptions", "no assumption register", "assumptions: []",
            "List the 3 riskiest hypotheses with risk, evidence and a planned test.")]
    out = []
    for a in asums:
        if str(a.get("risk") or "").lower() == "high" and not a.get("test_planned"):
            out.append(issue("warn", "assumptions", "high-risk assumption without a planned test",
                str(a.get("statement", "")), "Design a test, set test_planned true."))
    return out


CHECKERS = [
    check_problem, check_segments, check_uvp, check_solution, check_channels,
    check_revenue, check_costs, check_metrics, check_unfair_advantage,
    check_assumptions,
]


def validate(canvas: dict[str, Any]) -> dict[str, Any]:
    check_shape(canvas)
    issues: list[dict] = []
    for chk in CHECKERS:
        issues.extend(chk(canvas))
    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in issues:
        sev[i["severity"]] += 1
    rank = {"fail": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: rank[i["severity"]])
    status = {b: ("populated" if canvas.get(b) else "empty") for b in REQUIRED_BLOCKS}
    actionable = [i for i in issues if i["severity"] != "info"]
    next_actions = [f"{i['block']}: {i['fix']}" for i in actionable[:3]]
    verdict = "PASS" if not actionable else f"FIX {len(actionable)} issue(s)"
    return {
        "verdict": verdict,
        "canvas_name": canvas.get("canvas_name", ""),
        "as_of": canvas.get("as_of", ""),
        "read": {"blocks_populated": sum(v == "populated" for v in status.values()),
                 "blocks_total": len(REQUIRED_BLOCKS), "block_status": status,
                 "assumptions": len(canvas.get("assumptions") or [])},
        "severity_counts": sev,
        "issues": issues,
        "next_actions": next_actions,
    }


def render_text(report: dict[str, Any]) -> str:
    r = report["read"]
    lines = [f"# Lean Canvas Validation: {report['canvas_name'] or '(unnamed)'}", ""]
    lines.append(f"Read {r['blocks_populated']}/{r['blocks_total']} blocks populated, "
                 f"{r['assumptions']} assumption(s). Empty: "
                 + (", ".join(b for b, v in r["block_status"].items() if v == "empty") or "none"))
    sc = report["severity_counts"]
    lines.append(f"Findings: fail {sc['fail']} | warn {sc['warn']} | info {sc['info']}\n")
    if report["issues"]:
        lines.append("## Findings")
        for i in report["issues"]:
            lines.append(f"- [{i['severity']}] {i['block']}: {i['message']}")
            lines.append(f"  - input: {i['quote']}")
            lines.append(f"  - fix: {i['fix']}")
        lines.append("")
    if report["next_actions"]:
        lines.append("## Next actions")
        for n, a in enumerate(report["next_actions"], 1):
            lines.append(f"{n}. {a}")
        lines.append("")
    lines.append(report["verdict"])
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Validate a Lean Canvas",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("canvas", nargs="?", help="JSON canvas file (or use --input)")
    p.add_argument("--input", help="JSON canvas file")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Write to file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.input or args.canvas
    if not path:
        print("error: give a canvas JSON file (positional or --input)", file=sys.stderr)
        return 2
    try:
        canvas = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(canvas, dict):
        print("error: top level must be a JSON object (see the schema in --help)", file=sys.stderr)
        return 2
    try:
        report = validate(canvas)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    as_json = args.json or args.format == "json"
    out = json.dumps(report, indent=2) if as_json else render_text(report)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if report["severity_counts"]["fail"] or report["severity_counts"]["warn"] else 0


if __name__ == "__main__":
    sys.exit(main())
