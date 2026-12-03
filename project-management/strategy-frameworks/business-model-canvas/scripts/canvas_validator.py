#!/usr/bin/env python3
"""
canvas_validator.py — Audit a Business Model Canvas for completeness,
coherence, and common anti-patterns.

Reads a JSON BMC; checks each of the 9 blocks for emptiness, generic content,
length, and cross-block coherence (segments x channels, segments x VPs,
revenue x cost orientation, etc.).

Stdlib only. JSON or markdown output.

Usage:
    python3 canvas_validator.py --input canvas.json
    python3 canvas_validator.py --input canvas.json --format json

Input schema:
{
  "canvas_name": "Acme HR Analytics — v3",
  "as_of": "2026-05-27",
  "orientation": "value-driven",       # value-driven|cost-driven
  "customer_segments": [
      {"name": "Mid-market HR teams (200-2000 employees)",
       "primary": true, "segment_archetype": "niche"}
  ],
  "value_propositions": [
      {"target_segment": "Mid-market HR teams",
       "statement": "Cut HR reporting time 60%; reduce error rate 80%",
       "value_types": ["performance","cost reduction"]}
  ],
  "channels": [
      {"target_segment": "Mid-market HR teams",
       "channel": "Web direct",
       "phases_covered": ["awareness","evaluation","purchase","delivery"]}
  ],
  "customer_relationships": [
      {"target_segment": "Mid-market HR teams",
       "type": "self-service + CSM at $20K ARR+"}
  ],
  "revenue_streams": [
      {"target_segment": "Mid-market HR teams",
       "type": "subscription", "mechanism": "tiered fixed list",
       "per_unit": "per-employee/month"}
  ],
  "key_resources": ["Engineering team","Customer dataset","HRIS integrations"],
  "key_activities": ["Product dev","Integration maintenance","Customer success"],
  "key_partnerships": [
      {"partner": "HRIS vendors",
       "role": "data integration + co-marketing"}
  ],
  "cost_structure": {
      "fixed_pct_estimate": 70,
      "top_lines": ["People (eng/sales/CS)","Cloud infra","Integration maintenance"]
  },
  "assumptions": [
      {"block": "value_propositions",
       "statement": "HR teams will pay for time savings",
       "evidence": "low", "risk": "high", "testability": "high"}
  ]
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


GENERIC_TERMS = {
    "everyone", "all businesses", "all companies", "tbd", "to be determined",
    "great customer service", "excellent service", "amazing", "world-class",
    "cutting-edge", "best-in-class", "online", "internet",
}

REQUIRED_BLOCKS = [
    "customer_segments", "value_propositions", "channels",
    "customer_relationships", "revenue_streams", "key_resources",
    "key_activities", "key_partnerships", "cost_structure",
]


# (regex on message, fix text). First match wins. Heuristic rules, see SKILL.md.
FIX_RULES = [
    (r"no segments defined", 'add "customer_segments": [{"name": "<who, size, sector, use case>", "primary": true}]'),
    (r"uses generic term", "replace the generic word with a named group: size band, sector and the job they hire you for"),
    (r"may be too vague", "name the size, sector or use case, e.g. 'Mid-market HR teams (200-2,000 employees)'"),
    (r"consider whether all are real", "keep the 1-3 segments you can reach this year; move the rest to a backlog list"),
    (r"none marked primary", 'set "primary": true on the one beachhead segment'),
    (r"no value propositions", 'add "value_propositions": [{"target_segment": "<segment name>", "statement": "<measurable change>"}]'),
    (r"VP contains generic", "state the measurable change, e.g. 'Cut monthly reporting from 3 days to 4 hours'"),
    (r"VP statement short", "add the metric, the before/after and who gets it"),
    (r"lacks outcome-language", "add a number or a before/after, e.g. 'from X to Y' or 'reduce Z by N%'"),
    (r"doesn't match a defined segment", "set target_segment to the exact name of a segment in customer_segments"),
    (r"has no matching VP", "add a value proposition whose target_segment is that segment's name, or drop the segment"),
    (r"no channels defined", 'add "channels": [{"target_segment": "<segment name>", "channel": "<how you reach them>", "phases_covered": ["awareness", "purchase"]}]'),
    (r"channel .* uses generic", "name the concrete channel, e.g. 'Outbound SDR to HR directors' or 'Partner marketplace listing'"),
    (r"no phases declared", 'add "phases_covered" with the phases (awareness, evaluation, purchase, delivery, after-sales) this channel really serves'),
    (r"claims all 5 phases", "keep only the phases this channel demonstrably covers"),
    (r"has no channel mapped", "add a channel whose target_segment is that segment's name"),
    (r"no customer relationships", 'add "customer_relationships": [{"target_segment": "<segment name>", "type": "<e.g. self-service, named CSM above $20K ARR>"}]'),
    (r"too generic", "describe the actual relationship model: who talks to the customer, when, and at what account size"),
    (r"no revenue streams", 'add "revenue_streams": [{"target_segment": "...", "type": "subscription", "mechanism": "tiered fixed list price", "per_unit": "per seat per month"}]'),
    (r"missing pricing mechanism", 'add "mechanism" (fixed list price, negotiation, auction, yield management)'),
    (r"missing per-unit", 'add "per_unit" (per seat, per transaction, per workspace)'),
    (r"no key resources", 'add "key_resources": ["<the 3-6 assets the model cannot run without>"]'),
    (r"contains generic terms", "replace the generic words with a concrete outcome: who gets what result, measured how (e.g. 'cuts invoice chasing from 6 hours to 30 minutes a week for freelancers')"),
    (r"is generic", "name the specific asset (a dataset, a certification, a team of N engineers)"),
    (r"resources .*trimming", "keep the 3-6 the model cannot run without"),
    (r"no key activities", 'add "key_activities": ["<the 3-5 things you must do every week>"]'),
    (r"activities .*pick the top", "cut to the 3-5 activities the value proposition depends on"),
    (r"no partnerships defined", 'if you have none, ignore; otherwise add {"partner": "...", "role": "what they give and what they get"}'),
    (r"missing role", 'add "role": what the partner provides and what they get back'),
    (r"no cost structure", 'add "cost_structure": {"fixed_pct_estimate": 70, "top_lines": ["<3 largest cost lines>"]}'),
    (r"no top cost lines", 'add "top_lines" with the 3 largest cost lines'),
    (r"fewer than 3 cost lines", "add the next largest cost lines until three are listed"),
    (r"orientation not declared", 'set "orientation": "value-driven" or "cost-driven" at the top level'),
    (r"no assumptions identified", 'add "assumptions" with your 3 riskiest beliefs, each rated evidence/risk/testability'),
    (r"high-risk \+ low-evidence", "design one cheap experiment per assumption and run it before building further"),
]


def fix_for(message: str) -> str:
    for pat, fix in FIX_RULES:
        if re.search(pat, message):
            return fix
    return "revise the block named in this finding"


@dataclass
class Issue:
    severity: str  # fail|warn|info
    block: str
    message: str
    fix: str = ""


def is_generic(text: str) -> list[str]:
    """Return list of generic terms found in text."""
    if not text:
        return []
    text_lower = str(text).lower()
    return sorted(g for g in GENERIC_TERMS
                  if re.search(r"(?<![a-z])" + re.escape(g) + r"(?![a-z])", text_lower))


def check_segments(c: dict[str, Any]) -> list[Issue]:
    issues = []
    segs = c.get("customer_segments") or []
    if not segs:
        issues.append(Issue("fail", "customer_segments", "no segments defined"))
        return issues
    for s in segs:
        gen = is_generic(s.get("name", ""))
        if gen:
            issues.append(Issue("warn", "customer_segments",
                f"segment '{s.get('name')}' uses generic term(s): {', '.join(gen)}"))
        name = s.get("name", "")
        if len(name) < 15:
            issues.append(Issue("warn", "customer_segments",
                f"segment '{name}' may be too vague ({len(name)} chars); add size/sector/use-case"))
    if len(segs) > 5:
        issues.append(Issue("info", "customer_segments",
            f"{len(segs)} segments — consider whether all are real beachheads or aspirational"))
    primary_count = sum(1 for s in segs if s.get("primary"))
    if len(segs) > 1 and primary_count == 0:
        issues.append(Issue("warn", "customer_segments",
            "multiple segments but none marked primary — pick a beachhead"))
    return issues


def check_value_props(c: dict[str, Any]) -> list[Issue]:
    issues = []
    vps = c.get("value_propositions") or []
    segs = c.get("customer_segments") or []
    seg_names = {s.get("name", "") for s in segs}
    if not vps:
        issues.append(Issue("fail", "value_propositions", "no value propositions defined"))
        return issues
    for vp in vps:
        stmt = vp.get("statement", "")
        gen = is_generic(stmt)
        if gen:
            issues.append(Issue("warn", "value_propositions",
                f"VP \"{stmt}\" contains generic terms: {', '.join(gen)}"))
        if len(stmt) < 30:
            issues.append(Issue("warn", "value_propositions",
                f"VP \"{stmt}\" is short ({len(stmt)} chars, heuristic minimum 30)"))
        # Outcome language check
        has_outcome = bool(re.search(
            r"\b(cut|reduce|save|increase|boost|fewer|more|faster|instead of)\b|%|\d", stmt.lower()))
        if not has_outcome:
            issues.append(Issue("info", "value_propositions",
                f"VP \"{stmt}\" lacks outcome-language (no number or before/after)"))
        target = vp.get("target_segment", "")
        if seg_names and target and not any(target in s or s in target for s in seg_names):
            issues.append(Issue("warn", "value_propositions",
                f"VP target_segment '{target}' which doesn't match a defined segment"))
    # Segments without VP
    for s in segs:
        sname = s.get("name", "")
        # An empty target_segment must not match every segment.
        matched = any(vp.get("target_segment") and (sname in vp["target_segment"] or
                     vp["target_segment"] in sname) for vp in vps)
        if not matched:
            issues.append(Issue("fail", "value_propositions",
                f"segment '{sname}' has no matching VP"))
    return issues


def check_channels(c: dict[str, Any]) -> list[Issue]:
    issues = []
    chans = c.get("channels") or []
    segs = c.get("customer_segments") or []
    if not chans:
        issues.append(Issue("fail", "channels", "no channels defined"))
        return issues
    for ch in chans:
        gen = is_generic(ch.get("channel", ""))
        if gen:
            issues.append(Issue("warn", "channels",
                f"channel '{ch.get('channel')}' uses generic term"))
        phases = ch.get("phases_covered") or []
        if not phases:
            issues.append(Issue("info", "channels",
                f"channel '{ch.get('channel')}' has no phases declared"))
        elif len(phases) == 5:
            issues.append(Issue("info", "channels",
                f"channel '{ch.get('channel')}' claims all 5 phases — verify (rare)"))
    # Segments without channel
    seg_names = {s.get("name", "") for s in segs}
    covered = set()
    for ch in chans:
        target = ch.get("target_segment", "")
        for sn in seg_names:
            if target and (sn in target or target in sn):
                covered.add(sn)
    missing = seg_names - covered
    for sn in missing:
        if sn:
            issues.append(Issue("warn", "channels",
                f"segment '{sn}' has no channel mapped"))
    return issues


def check_relationships(c: dict[str, Any]) -> list[Issue]:
    issues = []
    rels = c.get("customer_relationships") or []
    if not rels:
        issues.append(Issue("fail", "customer_relationships",
                          "no customer relationships defined"))
        return issues
    for r in rels:
        gen = is_generic(r.get("type", ""))
        if gen:
            issues.append(Issue("warn", "customer_relationships",
                f"relationship '{r.get('type')}' too generic"))
    return issues


def check_revenue(c: dict[str, Any]) -> list[Issue]:
    issues = []
    revs = c.get("revenue_streams") or []
    if not revs:
        issues.append(Issue("fail", "revenue_streams", "no revenue streams defined"))
        return issues
    for r in revs:
        if not r.get("mechanism"):
            issues.append(Issue("warn", "revenue_streams",
                f"stream '{r.get('type')}' missing pricing mechanism (list / negotiation / etc.)"))
        if not r.get("per_unit"):
            issues.append(Issue("info", "revenue_streams",
                f"stream '{r.get('type')}' missing per-unit dimension (per-seat/per-tx/etc)"))
    return issues


def check_resources(c: dict[str, Any]) -> list[Issue]:
    issues = []
    res = c.get("key_resources") or []
    if not res:
        issues.append(Issue("fail", "key_resources", "no key resources defined"))
        return issues
    for r in res:
        if is_generic(r):
            issues.append(Issue("warn", "key_resources", f"resource '{r}' is generic"))
    if len(res) > 8:
        issues.append(Issue("info", "key_resources",
            f"{len(res)} resources — usually 3-6 truly key; consider trimming"))
    return issues


def check_activities(c: dict[str, Any]) -> list[Issue]:
    issues = []
    acts = c.get("key_activities") or []
    if not acts:
        issues.append(Issue("fail", "key_activities", "no key activities defined"))
        return issues
    if len(acts) > 6:
        issues.append(Issue("warn", "key_activities",
            f"{len(acts)} activities — usually 3-5; pick the top"))
    return issues


def check_partnerships(c: dict[str, Any]) -> list[Issue]:
    issues = []
    parts = c.get("key_partnerships") or []
    if not parts:
        issues.append(Issue("info", "key_partnerships",
            "no partnerships defined — confirm this is accurate"))
        return issues
    for p in parts:
        if not p.get("role"):
            issues.append(Issue("warn", "key_partnerships",
                f"partnership with '{p.get('partner', '?')}' missing role (give + get)"))
    return issues


def check_costs(c: dict[str, Any]) -> list[Issue]:
    issues = []
    costs = c.get("cost_structure") or {}
    if not costs:
        issues.append(Issue("fail", "cost_structure", "no cost structure defined"))
        return issues
    top = costs.get("top_lines") or []
    if not top:
        issues.append(Issue("warn", "cost_structure",
            "no top cost lines listed"))
    elif len(top) < 3:
        issues.append(Issue("info", "cost_structure",
            "fewer than 3 cost lines listed — usually missing something"))
    orient = (c.get("orientation") or "").lower()
    if orient not in ("value-driven", "cost-driven"):
        issues.append(Issue("info", "cost_structure",
            "orientation not declared (value-driven vs cost-driven) — picking matters"))
    return issues


def check_assumptions(c: dict[str, Any]) -> list[Issue]:
    issues = []
    asums = c.get("assumptions") or []
    if not asums:
        issues.append(Issue("info", "assumptions",
            "no assumptions identified — every canvas has riskiest 3; surface them"))
        return issues
    high_risk_low_evidence = [
        a for a in asums
        if (a.get("risk") or "").lower() == "high"
        and (a.get("evidence") or "").lower() == "low"
    ]
    if high_risk_low_evidence:
        issues.append(Issue("warn", "assumptions",
            f"{len(high_risk_low_evidence)} assumption(s) are high-risk + low-evidence — test these first"))
    return issues


CHECKERS = [
    check_segments, check_value_props, check_channels,
    check_relationships, check_revenue, check_resources,
    check_activities, check_partnerships, check_costs,
    check_assumptions,
]


LIST_OF_DICTS = ["customer_segments", "value_propositions", "channels",
                 "customer_relationships", "revenue_streams", "key_partnerships",
                 "assumptions"]
LIST_OF_STR = ["key_resources", "key_activities"]


def shape_errors(c: dict[str, Any]) -> list[str]:
    """Return one-line problems when the input is not a canvas at all."""
    errs = []
    if not any(c.get(b) for b in REQUIRED_BLOCKS):
        errs.append("no canvas blocks found (expected keys such as customer_segments, "
                    "value_propositions, ...; see --help for the schema)")
    for b in LIST_OF_DICTS:
        v = c.get(b)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, dict) for x in v)):
            errs.append(f"'{b}' must be a list of objects")
    for b in LIST_OF_STR:
        v = c.get(b)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            errs.append(f"'{b}' must be a list of strings")
    v = c.get("cost_structure")
    if v is not None and not isinstance(v, dict):
        errs.append("'cost_structure' must be an object")
    return errs


def validate(canvas: dict[str, Any]) -> dict[str, Any]:
    all_issues: list[Issue] = []
    for chk in CHECKERS:
        all_issues.extend(chk(canvas))
    for i in all_issues:
        i.fix = fix_for(i.message)

    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in all_issues:
        sev[i.severity] += 1

    completeness = {b: ("populated" if canvas.get(b) else "empty") for b in REQUIRED_BLOCKS}
    populated_count = sum(1 for s in completeness.values() if s == "populated")
    completeness_pct = round((populated_count / len(REQUIRED_BLOCKS)) * 100)
    actionable = sev["fail"] + sev["warn"]
    # Ranked next actions: fails first, then warns; at most three.
    rank = {"fail": 0, "warn": 1}
    ranked = [i for i in sorted(all_issues, key=lambda i: rank.get(i.severity, 9))
              if i.severity in rank][:3]
    return {
        "verdict": "PASS" if actionable == 0 else f"FIX {actionable} issue{'s' if actionable != 1 else ''}",
        "canvas_name": canvas.get("canvas_name", ""),
        "as_of": canvas.get("as_of", ""),
        "read": {"blocks_populated": populated_count, "blocks_total": len(REQUIRED_BLOCKS),
                 "assumptions": len(canvas.get("assumptions") or [])},
        "completeness_pct": completeness_pct,
        "block_completeness": completeness,
        "severity_counts": sev,
        "issues": [{"severity": i.severity, "block": i.block, "message": i.message, "fix": i.fix}
                   for i in all_issues],
        "next_actions": [f"[{i.block}] {i.fix}" for i in ranked],
    }


def render_text(report: dict[str, Any]) -> str:
    sc = report["severity_counts"]
    r = report["read"]
    lines = [f"# BMC validation: {report.get('canvas_name') or '(unnamed)'}"]
    if report["as_of"]:
        lines.append(f"as of {report['as_of']}")
    lines.append(f"Read: {r['blocks_populated']}/{r['blocks_total']} blocks populated "
                 f"({report['completeness_pct']}%), {r['assumptions']} assumption(s)")
    lines.append(f"Findings: fail {sc['fail']} | warn {sc['warn']} | info {sc['info']} "
                 "(fail and warn need action; info is advice)")
    empty = [b for b, st in report["block_completeness"].items() if st == "empty"]
    if empty:
        lines.append("Empty blocks: " + ", ".join(empty))
    order = {"fail": 0, "warn": 1, "info": 2}
    lines.append("")
    for i in sorted(report["issues"], key=lambda i: order.get(i["severity"], 9)):
        lines.append(f"- {i['severity'].upper()} [{i['block']}] {i['message']}")
        lines.append(f"    fix: {i['fix']}")
    if report["next_actions"]:
        lines.append("")
        lines.append("Next actions:")
        for n, a in enumerate(report["next_actions"], 1):
            lines.append(f"{n}. {a}")
    lines.append("")
    lines.append(report["verdict"])
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Validate a Business Model Canvas. Exit 0 = no fail/warn findings, "
                    "1 = findings to fix, 2 = unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--input", required=True, help="JSON canvas file, or - for stdin")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default) or json; 'markdown' is a legacy alias for text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Write to file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    try:
        raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        if not raw.strip():
            print("error: empty input (expected a JSON canvas object)", file=sys.stderr)
            return 2
        canvas = json.loads(raw)
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2

    if not isinstance(canvas, dict):
        print("error: top level must be a JSON object (see the schema in --help)", file=sys.stderr)
        return 2
    errs = shape_errors(canvas)
    if errs:
        print("error: not a usable canvas: " + "; ".join(errs), file=sys.stderr)
        return 2
    try:
        report = validate(canvas)
    except (AttributeError, TypeError, KeyError, ValueError) as e:
        print(f"error: unexpected input shape ({type(e).__name__}: {e})", file=sys.stderr)
        return 2
    as_json = args.json or args.format == "json"
    out = json.dumps(report, indent=2) if as_json else render_text(report)

    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            print(f"error: cannot write output: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    sc = report["severity_counts"]
    return 1 if sc["fail"] or sc["warn"] else 0


if __name__ == "__main__":
    sys.exit(main())
