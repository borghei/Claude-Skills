#!/usr/bin/env python3
"""
insight_quality_scorer.py - grade proposed research insights as keep / refine / demote.

Reads a JSON file of insights with the evidence behind each one. Every score is an
internal heuristic (the weights and the 3 / 5 source cut-offs are rules of thumb, not a
published standard). Every finding quotes the insight and gives a concrete fix.

Usage:
    python3 insight_quality_scorer.py --input insights.json
    python3 insight_quality_scorer.py --input insights.json --format json
    python3 insight_quality_scorer.py --demo

Exit codes: 0 every insight is "keep", 1 at least one needs work, 2 unusable input.

Input schema:
{
  "as_of": "2026-05-27", "study_name": "Onboarding interviews Q2",
  "insights": [{
      "id": "INS-001",
      "statement": "Trial users abandon onboarding when import options are hidden.",
      "actor": "trial users on web", "behavior_or_need": "abandon onboarding",
      "explanation": "import is two clicks deep and not visible on the first step",
      "evidence_source_count": 6, "evidence_segment_count": 2,
      "evidence_recent": true, "disconfirming_evidence_checked": true,
      "second_coder_used": false,
      "decision_change": "move import to step one", "decision_impact_high": true
  }]
}
Missing booleans are reported as "not recorded", never silently treated as a pass.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DEMO = {
    "as_of": "DEMO DATA", "study_name": "DEMO DATA onboarding study",
    "insights": [{
        "id": "DEMO-1", "statement": "Trial users abandon onboarding when import options are hidden.",
        "actor": "trial users", "behavior_or_need": "abandon onboarding",
        "explanation": "import sits two clicks deep and is invisible on step one",
        "evidence_source_count": 6, "evidence_segment_count": 2, "evidence_recent": True,
        "disconfirming_evidence_checked": True, "second_coder_used": True,
        "decision_change": "move import to step one", "decision_impact_high": True}],
}


class InputError(Exception):
    pass


def words(v: Any) -> int:
    return len(str(v).split()) if isinstance(v, str) else 0


def count(ins: dict, key: str) -> int | None:
    v = ins.get(key)
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


def flag(rule: str, ins: dict, fix: str) -> dict:
    return {"rule": rule, "quote": ins.get("statement", ""), "fix": fix}


def assess(ins: dict[str, Any]) -> dict[str, Any]:
    f: list[dict] = []
    src, seg = count(ins, "evidence_source_count"), count(ins, "evidence_segment_count")
    st = ins.get("statement", "")
    # confidence (35): source count, segments, recency
    conf: int | None = None
    if src is None:
        f.append(flag("evidence count missing", ins,
                      "add evidence_source_count (number of distinct participants or tickets backing this)"))
    else:
        conf = 25 if src >= 5 else 15 if src >= 3 else 5 if src >= 1 else 0
        if src < 3:
            f.append(flag("thin evidence (heuristic: fewer than 3 sources)", ins,
                          f"only {src} source(s): run {3 - src} more sessions or move this to open questions"))
        if seg is not None and seg > src:
            f.append(flag("impossible counts", ins,
                          f"{seg} segments from {src} sources: correct one of the two counts"))
        if seg is not None and seg >= 2:
            conf += 5
        if ins.get("evidence_recent") is True:
            conf += 5
        elif ins.get("evidence_recent") is None:
            f.append(flag("recency not recorded", ins, "set evidence_recent true/false"))
        else:
            f.append(flag("evidence not recent", ins, "re-check the claim against the latest sessions"))
    # specificity (25)
    spec = 0
    for key, pts, fix in (("actor", 8, "name who this applies to (segment, plan, role)"),
                          ("behavior_or_need", 8, "state the behavior or need in a verb phrase"),
                          ("explanation", 9, "add the 'because': the mechanism behind the behavior")):
        if words(ins.get(key)) >= 1:
            spec += pts
        else:
            f.append(flag(f"no {key}", ins, fix))
    expl = ins.get("explanation")
    if isinstance(expl, str) and expl.strip().lower() == str(st).strip().lower():
        spec -= 9
        f.append(flag("explanation repeats the statement", ins, "give a cause, not the claim again"))
    # bias-risk reduction (25)
    bias = 0
    for key, pts, rule, fix in (
            ("disconfirming_evidence_checked", 12, "disconfirming evidence not checked",
             "search the data for sessions that contradict this and report the count"),
            ("second_coder_used", 8, "no second coder",
             "have a second person code 2-3 sessions and compare"),):
        if ins.get(key) is True:
            bias += pts
        else:
            f.append(flag(rule if key in ins else rule + " (not recorded)", ins, fix))
    if seg is not None and seg >= 2:
        bias += 5
    elif seg is not None:
        f.append(flag("single segment (selection-bias risk)", ins, "add at least one session from a second segment"))
    # decision impact (15)
    imp = 0
    if ins.get("decision_impact_high") is True:
        imp += 10
    else:
        f.append(flag("decision impact not marked high", ins, "state which decision changes, or demote this"))
    if words(ins.get("decision_change")) >= 1:
        imp += 5
    else:
        f.append(flag("no decision_change", ins, "write the concrete change this insight triggers"))
    spec = max(spec, 0)
    if conf is None:
        verdict, total = "cannot grade", None
    else:
        total = conf + spec + bias + imp
        verdict = "keep" if total >= 75 else "refine" if total >= 50 else "demote to open question"
        if words(st) < 5 and verdict == "keep":
            verdict = "refine"
            f.append(flag("statement too short to act on (under 5 words)", ins,
                          "rewrite as: <actor> <behavior> because <cause>"))
    return {"id": ins.get("id", ""), "statement": st, "confidence_score": conf,
            "specificity_score": spec, "bias_risk_reduction_score": bias,
            "decision_impact_score": imp, "total_score": total, "verdict": verdict, "findings": f}


def load(args: argparse.Namespace) -> dict:
    if args.demo:
        return DEMO
    if not args.input:
        raise InputError("give --input FILE (or --demo)")
    try:
        state = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except OSError as e:
        raise InputError(f"cannot read {args.input}: {e.strerror or e}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError(f"{args.input} is not valid JSON: {e}")
    if not isinstance(state, dict) or not isinstance(state.get("insights"), list) or not state["insights"]:
        raise InputError("expected an object with a non-empty 'insights' list")
    for n, i in enumerate(state["insights"], 1):
        if not isinstance(i, dict) or not isinstance(i.get("statement"), str) or not i["statement"].strip():
            raise InputError(f"insight #{n} has no 'statement' text")
    return state


def render_text(r: dict) -> str:
    out = [f"Insight quality - {r['study_name'] or '(unnamed)'} ({r['as_of'] or 'no date'})",
           f"Read {r['insight_count']} insights. keep {r['verdict_counts'].get('keep', 0)}, "
           f"refine {r['verdict_counts'].get('refine', 0)}, "
           f"demote {r['verdict_counts'].get('demote to open question', 0)}, "
           f"cannot grade {r['verdict_counts'].get('cannot grade', 0)}. Scores are heuristics.", ""]
    for i in r["insights"]:
        tot = "n/a" if i["total_score"] is None else f"{i['total_score']}/100"
        out.append(f"{i['id'] or '(no id)'}  {i['verdict']}  {tot}")
        out.append(f"  \"{i['statement']}\"")
        for x in i["findings"]:
            out.append(f"  - {x['rule']}. Fix: {x['fix']}")
    out.append("")
    out.append(r["verdict_line"])
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Grade research insights as keep / refine / demote.",
                                epilog="Exit codes: 0 all keep, 1 needs work, 2 unusable input.")
    p.add_argument("--input", help="JSON file of insights")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()
    try:
        state = load(args)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    results = sorted((assess(i) for i in state["insights"]),
                     key=lambda r: -1 if r["total_score"] is None else r["total_score"], reverse=True)
    vc: dict[str, int] = {}
    for r in results:
        vc[r["verdict"]] = vc.get(r["verdict"], 0) + 1
    bad = len(results) - vc.get("keep", 0)
    report = {"as_of": state.get("as_of", ""), "study_name": state.get("study_name", ""),
              "insight_count": len(results), "verdict_counts": vc, "insights": results,
              "verdict_line": "PASS: every insight is keep" if not bad else f"FIX {bad} of {len(results)} insights need work"}
    out = json.dumps(report, indent=2) if (args.json or args.format == "json") else render_text(report)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
