#!/usr/bin/env python3
"""cx_maturity_scorer.py - score the CX state you supply across six dimensions.

Reads a JSON file (or stdin) describing strategy, segmentation, journey, voice,
operations and talent. Only fields you supply are scored; missing fields are
reported as missing, never counted as zero. Weights and thresholds are internal
heuristics, not an industry benchmark.

Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.

Usage:
    python3 cx_maturity_scorer.py cx_state.json
    python3 cx_maturity_scorer.py --input cx_state.json --format json
    python3 cx_maturity_scorer.py --input - < cx_state.json

Input: an object with any of the keys strategy, segmentation, journey, voice,
operations, talent, each an object of the fields listed in CHECKS below, plus
optional org_name and as_of. See assets/sample_cx_state.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Each check: key, kind, weight, rule text, fix. kinds: bool, pct, num, enum
CHECKS: dict[str, list[tuple]] = {
    "strategy": [
        ("written_cx_strategy", "bool", 25, "must be true", "Write a 2-page CX strategy (segments, primary outcome, scorecard) and publish it to the exec team."),
        ("primary_outcome_defined", "bool", 20, "must be true", "State one measurable customer outcome, e.g. 'time to first value under 14 days for 80% of new accounts'."),
        ("owner_clarity_score", "num", 15, "0-10, ok at 7 or more (heuristic)", "Write down who owns renewals, expansion, support and onboarding; get CEO sign-off."),
        ("renewals_owner_named", "bool", 10, "must be true", "Name one renewals owner (CCO or CRO) in the org chart."),
        ("expansion_owner_named", "bool", 10, "must be true", "Split expansion: CCO owns usage-driven, CRO owns net-new product lines."),
        ("board_review_cadence_months", "cadence", 20, "1-3 months is ok (heuristic)", "Put a customer section (NRR, GRR, churn drivers, asks) on the quarterly board agenda."),
    ],
    "segmentation": [
        ("segment_count", "range35", 25, "3-5 segments is ok (heuristic)", "Collapse or split segments to land at 3-5, each with its own coverage model."),
        ("segment_coverage_models_defined", "bool", 25, "must be true", "Define CSM model, ratio and cadence per segment (see the ratio table in SKILL.md)."),
        ("csm_ratio_in_band", "bool", 25, "must be true", "Compare accounts-per-CSM per segment to your own target band and rebalance books."),
        ("exec_sponsorship_on_top20", "bool", 25, "must be true", "Assign a named executive sponsor to each of the top 20 accounts by ARR."),
    ],
    "journey": [
        ("journey_mapped", "bool", 25, "must be true", "Map 5-7 stages from purchase to renewal on one page."),
        ("stages_count", "range57", 15, "5-7 stages is ok (heuristic)", "Merge or split stages to land at 5-7."),
        ("handoffs_documented", "bool", 20, "must be true", "Document the Sales to CS and CS to Support handoffs with an owner each."),
        ("stage_owners_assigned_pct", "pct", 20, "80% or more is ok (heuristic)", "Assign an owner to every remaining stage."),
        ("instrumentation_per_stage", "enum:none=0,partial=0.5,comprehensive=1", 20, "must be comprehensive", "Give each stage one measurable success criterion and a dashboard tile."),
    ],
    "voice": [
        ("nps_relationship_running", "bool", 15, "must be true", "Start a quarterly relationship NPS survey, reported by segment."),
        ("nps_transactional_running", "bool", 15, "must be true", "Add a transactional survey after onboarding and after support tickets."),
        ("interview_program_running", "bool", 20, "must be true", "Run 5 churn or win/loss interviews a month and tag the drivers."),
        ("behavioral_voc_in_use", "bool", 15, "must be true", "Feed product usage and support-ticket themes into the same VoC review."),
        ("closed_loop_pct", "pct", 20, "80% or more is ok (heuristic)", "Reply to every detractor within 5 business days and log the outcome."),
        ("quarterly_synthesis_published", "bool", 15, "must be true", "Publish a one-page VoC synthesis each quarter to product and GTM leads."),
    ],
    "operations": [
        ("health_score_in_use", "bool", 15, "must be true", "Start with 4-6 health-score components and back-test against last year's churn."),
        ("renewal_motion_documented", "bool", 15, "must be true", "Publish the 90/60/30-day renewal playbook."),
        ("save_room_active", "bool", 15, "must be true", "Hold a weekly 30-minute save room on red accounts (see churn_intervention_planner.py)."),
        ("qbr_standard_in_use", "bool", 10, "must be true", "Define one QBR template for the enterprise segment."),
        ("trailing_nrr_pct", "nrr", 20, "100% or more is ok (heuristic)", "Break NRR into churn, contraction and expansion by segment and attack the largest leak."),
        ("trailing_grr_pct", "grr", 15, "90% or more is ok (heuristic)", "List the top 3 churn drivers from the last 20 lost accounts and assign an owner to each."),
        ("logo_churn_pct", "churn", 10, "10% or less is ok (heuristic)", "Review every churned logo from the last 12 months by segment and driver."),
    ],
    "talent": [
        ("cco_or_head_of_cx_filled", "bool", 25, "must be true", "Appoint an accountable head of CX, even as a dual role."),
        ("csm_count", "csm", 15, "2 or more is ok (heuristic)", "Staff at least 2 CSMs so renewals and handoffs have cover."),
        ("support_lead_in_place", "bool", 15, "must be true", "Name a dedicated support lead."),
        ("renewals_team_in_place", "bool", 15, "must be true", "Name a renewals lead (or merge with the CS lead)."),
        ("csm_ladder_defined", "bool", 15, "must be true", "Publish an IC and manager ladder for CSMs."),
        ("literacy_program", "enum:none=0,partial=0.5,all-tiers=1", 15, "must be all-tiers", "Run a customer-literacy session for sales, product and engineering."),
    ],
}
DIMENSIONS = list(CHECKS)
BANDS = [(0, 24, "Ad hoc"), (25, 49, "Emerging"), (50, 74, "Defined"), (75, 89, "Managed"), (90, 100, "Optimizing")]
MIN_COVERAGE = 0.5


class BadInput(Exception):
    pass


def num(v: Any, path: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise BadInput(f"{path} must be a number, got {v!r}")
    if not lo <= v <= hi:
        raise BadInput(f"{path} must be between {lo} and {hi}, got {v!r}")
    return float(v)


def evaluate(kind: str, v: Any, path: str) -> tuple[float, bool]:
    """Return (fraction earned, ok)."""
    if kind == "bool":
        if not isinstance(v, bool):
            raise BadInput(f"{path} must be true or false, got {v!r}")
        return (1.0, True) if v else (0.0, False)
    if kind.startswith("enum:"):
        m = {k: float(x) for k, x in (p.split("=") for p in kind[5:].split(","))}
        if not isinstance(v, str) or v.lower().strip() not in m:
            raise BadInput(f"{path} must be one of {', '.join(m)}, got {v!r}")
        f = m[v.lower().strip()]
        return f, f == 1.0
    if kind == "pct":
        x = num(v, path, 0, 100)
        return x / 100, x >= 80
    if kind == "num":
        x = num(v, path, 0, 10)
        return x / 10, x >= 7
    if kind == "cadence":
        x = num(v, path, 0, 24)
        return (1.0, True) if 1 <= x <= 3 else ((0.5, False) if x > 0 else (0.0, False))
    if kind in ("range35", "range57"):
        lo, hi = (3, 5) if kind == "range35" else (5, 7)
        x = num(v, path, 0, 50)
        return (1.0, True) if lo <= x <= hi else ((0.5, False) if x > 0 else (0.0, False))
    if kind == "nrr":
        x = num(v, path, 0, 300)
        return (1.0 if x >= 120 else 0.75 if x >= 110 else 0.5 if x >= 100 else 0.2), x >= 100
    if kind == "grr":
        x = num(v, path, 0, 100)
        return (1.0 if x >= 95 else 0.67 if x >= 90 else 0.2), x >= 90
    if kind == "churn":
        x = num(v, path, 0, 100)
        return (1.0 if x <= 10 else 0.5 if x <= 15 else 0.0), x <= 10
    if kind == "csm":
        x = num(v, path, 0, 100000)
        return min(1.0, x / 5), x >= 2
    raise BadInput(f"internal: unknown kind {kind}")


def band_for(score: int) -> str:
    return next(b for lo, hi, b in BANDS if lo <= score <= hi)


def assess(raw: dict[str, Any]) -> dict[str, Any]:
    known = set(DIMENSIONS)
    if not any(k in raw for k in known):
        raise BadInput("no recognised dimension; expected at least one of: " + ", ".join(DIMENSIONS))
    dims, findings = [], []
    total_items = answered = 0
    for dim in DIMENSIONS:
        data = raw.get(dim)
        if data is not None and not isinstance(data, dict):
            raise BadInput(f"{dim} must be an object")
        data = data or {}
        earned = possible = 0.0
        missing, n_ans = [], 0
        for key, kind, w, rule, fix in CHECKS[dim]:
            total_items += 1
            if key not in data or data[key] is None:
                missing.append(key)
                continue
            frac, ok = evaluate(kind, data[key], f"{dim}.{key}")
            answered += 1
            n_ans += 1
            earned += w * frac
            possible += w
            if not ok:
                findings.append({"dimension": dim, "field": key, "value": data[key], "rule": rule,
                                 "fix": fix, "weight": w})
        # a dimension needs at least half its fields before it gets a score
        score = round(100 * earned / possible) if possible and n_ans * 2 >= len(CHECKS[dim]) else None
        dims.append({"name": dim, "score": score, "band": band_for(score) if score is not None else None,
                     "answered": n_ans, "of": len(CHECKS[dim]), "missing": missing})
    coverage = answered / total_items
    if coverage < MIN_COVERAGE:
        raise BadInput(f"too few fields supplied to judge: {answered}/{total_items} (need at least {int(MIN_COVERAGE*100)}%); fill the fields listed in CHECKS")
    scored = [d["score"] for d in dims if d["score"] is not None]
    overall = round(sum(scored) / len(scored)) if coverage >= MIN_COVERAGE and scored else None
    findings.sort(key=lambda f: -f["weight"])
    verdict = "PASS: no CX gaps in the fields supplied" if not findings else f"FIX {len(findings)} gaps"
    if overall is None:
        verdict += f" (INSUFFICIENT DATA: {answered}/{total_items} fields supplied, overall score withheld below {int(MIN_COVERAGE*100)}%)"
    return {"org_name": raw.get("org_name", ""), "as_of": raw.get("as_of", ""), "verdict": verdict,
            "fields_read": answered, "fields_total": total_items,
            "overall": {"score": overall, "band": band_for(overall) if overall is not None else None,
                        "note": "heuristic weights, not a benchmark"},
            "dimensions": dims, "findings": findings, "next_actions": [f["fix"] for f in findings[:3]]}


def render_text(r: dict[str, Any]) -> str:
    L = [f"# CX maturity - {r['org_name'] or '(unnamed)'} {('as of ' + r['as_of']) if r['as_of'] else ''}".rstrip(),
         f"Read {r['fields_read']} of {r['fields_total']} fields.", ""]
    o = r["overall"]
    L.append("Overall: " + (f"{o['score']}/100 ({o['band']}), heuristic" if o["score"] is not None else "withheld (too little data)"))
    L += ["", "| Dimension | Score | Answered | Missing |", "|---|---|---|---|"]
    for d in r["dimensions"]:
        s = f"{d['score']}/100 {d['band']}" if d["score"] is not None else "n/a"
        L.append(f"| {d['name']} | {s} | {d['answered']}/{d['of']} | {', '.join(d['missing']) or '-'} |")
    L += ["", "## Findings"]
    for f in r["findings"]:
        L.append(f"- {f['dimension']}.{f['field']} = {f['value']!r} (rule: {f['rule']}). Fix: {f['fix']}")
    if not r["findings"]:
        L.append("- none")
    L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Score CX maturity from the state you supply.")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file (or - for stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (or - for stdin)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write result to this file")
    a = p.parse_args()
    src = a.input_opt or a.input_pos
    if not src:
        print("error: no input given (pass a JSON file or --input -)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise BadInput("top level must be a JSON object")
        r = assess(raw)
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
    else:
        print(out)
    if r["findings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
