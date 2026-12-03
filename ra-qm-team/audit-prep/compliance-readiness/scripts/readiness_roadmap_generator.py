#!/usr/bin/env python3
"""
readiness_roadmap_generator.py - build a multi-framework readiness roadmap from YOUR current scores.

Each target framework needs a current readiness score (0-100) that you supply, as a JSON
map or a path to a JSON file. The tool sequences the frameworks, scales the planning
duration by how far each is from ready, and lists dated phases. Durations are an internal
planning heuristic (weeks from zero by framework, scaled by remaining gap), not a quote or a
promise. No cost figures are produced: audit fees vary by firm, scope and year, so get quotes.

Stdlib only. Text (markdown) or JSON.

Usage:
    python3 readiness_roadmap_generator.py --target-frameworks SOC2_TYPE_I,ISO27001 \
        --current-scores '{"SOC2_TYPE_I":40,"ISO27001":20}' --start-date 2027-01-11
    python3 readiness_roadmap_generator.py --target-frameworks SOC2_TYPE_I,GDPR \
        --current-scores scores.json --format json

Exit codes: 0 roadmap produced, 2 unusable input (unknown framework, missing or invalid score,
bad JSON or date). A roadmap is a plan, so there is no "findings" exit.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Internal heuristic: weeks to reach audit-ready from a standing start, and the score at which
# the audit can be booked. Not sourced from any standard or audit firm.
FRAMEWORK_TIMING = {
    "SOC2_TYPE_I": {"weeks_from_zero": 16, "min_score_to_audit": 75, "kind": "attestation"},
    "SOC2_TYPE_II": {"weeks_from_zero": 36, "min_score_to_audit": 80, "kind": "attestation (includes an observation window)"},
    "ISO27001": {"weeks_from_zero": 28, "min_score_to_audit": 75, "kind": "certification"},
    "NIST_CSF": {"weeks_from_zero": 12, "min_score_to_audit": 70, "kind": "self-assessment"},
    "GDPR": {"weeks_from_zero": 20, "min_score_to_audit": 70, "kind": "continuing obligation, no certificate"},
    "HIPAA": {"weeks_from_zero": 16, "min_score_to_audit": 75, "kind": "continuing obligation"},
    "PCI_DSS": {"weeks_from_zero": 24, "min_score_to_audit": 80, "kind": "assessment"},
    "NIS2": {"weeks_from_zero": 20, "min_score_to_audit": 75, "kind": "continuing obligation"},
    "DORA": {"weeks_from_zero": 20, "min_score_to_audit": 75, "kind": "continuing obligation"},
    "ISO42001": {"weeks_from_zero": 28, "min_score_to_audit": 75, "kind": "certification"},
}
SEQUENCE = ["SOC2_TYPE_I", "ISO27001", "SOC2_TYPE_II", "GDPR", "HIPAA", "NIST_CSF", "PCI_DSS", "NIS2", "DORA", "ISO42001"]
PARALLEL = ("GDPR", "HIPAA", "NIST_CSF", "NIS2", "DORA")  # ongoing or self-assessed: overlap the previous one by half


class InputError(Exception):
    pass


def load_scores(raw: str) -> dict[str, Any]:
    p = Path(raw)
    try:
        text = p.read_text() if (not raw.lstrip().startswith("{") and p.is_file()) else raw
    except OSError as e:
        raise InputError(f"cannot read {raw}: {e}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"--current-scores is not valid JSON or a readable JSON file: {e}")
    if not isinstance(data, dict):
        raise InputError("--current-scores must be a JSON object of framework -> score")
    return data


def validate(frameworks: list[str], scores: dict[str, Any]) -> None:
    unknown = [f for f in frameworks if f not in FRAMEWORK_TIMING]
    if not frameworks or unknown:
        hint = ""
        if "SOC2" in unknown:
            hint = " (use SOC2_TYPE_I or SOC2_TYPE_II)"
        raise InputError(f"unknown framework {', '.join(unknown) or '(none given)'}{hint}; known: {', '.join(sorted(FRAMEWORK_TIMING))}")
    if len(set(frameworks)) != len(frameworks):
        raise InputError("duplicate framework in --target-frameworks")
    missing = [f for f in frameworks if f not in scores]
    if missing:
        raise InputError(f"no current score for: {', '.join(missing)}. Supply 0-100 for each target; a missing score is not assumed to be 0")
    for f in frameworks:
        v = scores[f]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
            raise InputError(f"score for {f} must be a number from 0 to 100, got {v!r}")
    extra = [k for k in scores if k not in frameworks]
    if extra:
        raise InputError(f"scores given for frameworks not in --target-frameworks: {', '.join(extra)}")


def generate(frameworks: list[str], scores: dict[str, Any], start_date: datetime) -> dict[str, Any]:
    ordered = sorted(frameworks, key=SEQUENCE.index)
    phases: list[dict[str, Any]] = []
    notes: list[str] = []
    offset_weeks = 0
    spans: list[tuple[str, datetime, datetime]] = []
    for fw in ordered:
        t = FRAMEWORK_TIMING[fw]
        score = scores[fw]
        gap_weeks = max(4, round(t["weeks_from_zero"] * (1 - score / 100)))
        start = start_date + timedelta(weeks=offset_weeks)
        end = start + timedelta(weeks=gap_weeks)
        spans.append((fw, start, end))
        ready = score >= t["min_score_to_audit"]
        milestones = ([f"Score {score} is at or above the {t['min_score_to_audit']} audit threshold (heuristic): book the {fw} assessment"]
                      if ready else
                      [f"Close the gap from {score} to {t['min_score_to_audit']} (heuristic audit threshold)",
                       f"Re-score {fw} at week {gap_weeks // 2} and again before booking the assessment"])
        phases.append({"framework": fw, "kind": t["kind"], "current_score": score, "weeks": gap_weeks,
                       "start_date": start.date().isoformat(), "end_date": end.date().isoformat(),
                       "quarter": f"Q{(start.month - 1) // 3 + 1}-{start.year}", "milestones": milestones})
        offset_weeks += gap_weeks // 2 if fw in PARALLEL else gap_weeks
    for ph, (fw, s, e) in zip(phases, spans):
        ph["overlaps_with"] = [o for o, os_, oe in spans if o != fw and os_ < e and s < oe]
    end_all = max(e for _, _, e in spans)
    if "SOC2_TYPE_II" in ordered:
        notes.append("SOC 2 Type II needs an observation window after controls operate; confirm its length with your auditor.")
    if "SOC2_TYPE_I" in ordered and "ISO27001" in ordered:
        notes.append("SOC 2 and ISO 27001 share many controls; run `shared_evidence_finder.py` to see which evidence serves both.")
    if "GDPR" in ordered:
        notes.append("GDPR is a continuing obligation, not a certificate; the phase ends at 'ready to operate', not 'done'.")
    low = [f for f in ordered if scores[f] < 50]
    if low:
        notes.append(f"Baseline under 50 for {', '.join(low)}: consider a phased start instead of running them all at once.")
    notes.append("Durations are a planning heuristic. No audit costs are estimated: request quotes from assessors.")
    next_actions = [f"Start {phases[0]['framework']} on {phases[0]['start_date']} ({phases[0]['weeks']} weeks, current score {phases[0]['current_score']})"]
    weakest = min(ordered, key=lambda f: scores[f])
    if weakest != phases[0]["framework"]:
        next_actions.append(f"Re-score {weakest} (lowest at {scores[weakest]}) with `multi_framework_scorer.py` before committing dates")
    next_actions.append("Get assessor quotes and available audit windows for each certification before fixing end dates")
    return {"target_frameworks": ordered, "current_scores": {f: scores[f] for f in ordered},
            "start_date": start_date.date().isoformat(), "estimated_completion_date": end_all.date().isoformat(),
            "phases": phases, "notes": notes, "next_actions": next_actions[:3]}


def render_text(r: dict[str, Any]) -> str:
    out = [f"ROADMAP: {len(r['phases'])} phases, {r['start_date']} to {r['estimated_completion_date']}", "",
           "# Multi-Framework Readiness Roadmap", "",
           f"- Target frameworks (sequenced): {', '.join(r['target_frameworks'])}",
           f"- Start: {r['start_date']}; planning completion: {r['estimated_completion_date']} (heuristic durations)", "",
           "| Framework | Your score | Weeks | Start | End | Overlaps |", "|---|---|---|---|---|---|"]
    for p in r["phases"]:
        out.append(f"| {p['framework']} | {p['current_score']} | {p['weeks']} | {p['start_date']} | {p['end_date']} | {', '.join(p['overlaps_with']) or '-'} |")
    out += ["", "## Phases", ""]
    for p in r["phases"]:
        out.append(f"### {p['framework']} ({p['quarter']}, {p['start_date']} to {p['end_date']}; {p['kind']})")
        out += [f"- {m}" for m in p["milestones"]] + [""]
    out += ["## Notes", ""] + [f"- {n}" for n in r["notes"]] + ["", "## Next actions", ""]
    out += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate a multi-framework readiness roadmap from your current scores",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--target-frameworks", required=True, help="Comma-separated: " + ", ".join(sorted(FRAMEWORK_TIMING)))
    ap.add_argument("--current-scores", required=True, help="JSON map framework -> 0-100, or a path to a JSON file")
    ap.add_argument("--start-date", help="ISO 8601 date; default today (UTC)")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="Write output to this file")
    args = ap.parse_args()
    frameworks = [f.strip() for f in args.target_frameworks.split(",") if f.strip()]
    try:
        scores = load_scores(args.current_scores)
        validate(frameworks, scores)
        if args.start_date:
            try:
                start = datetime.fromisoformat(args.start_date.replace("Z", "+00:00"))
            except ValueError:
                raise InputError(f"invalid --start-date: {args.start_date}")
        else:
            start = datetime.now(timezone.utc)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = generate(frameworks, scores, start)
    out = json.dumps(r, indent=2) if (args.format == "json" or args.json) else render_text(r)
    if args.output:
        try:
            Path(args.output).write_text(out)
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
