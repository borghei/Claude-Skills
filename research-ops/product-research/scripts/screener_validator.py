#!/usr/bin/env python3
"""
screener_validator.py — Validate a recruiting screener for transparency,
disqualification logic, quota coverage, and professional-respondent exposure.

Reads a JSON screener (criteria, items, quotas, incentive) and reports every
criterion no item tests, every item whose qualifying answer is obvious to a
motivated respondent, and every gap in the quota plan.

Stdlib only. Deterministic. Text (default) or JSON output.

Exit codes: 0 screener ready (warnings allowed unless --strict), 1 findings of severity
fail (or any finding with --strict), 2 unusable input.

Usage:
    python3 screener_validator.py --input screener.json
    python3 screener_validator.py --input screener.json --format json
    python3 screener_validator.py --input screener.json --strict

Input schema:
{
  "study": "Ticket triage discovery",
  "target_sessions": 8,
  "incentive_value": 120,
  "recruiting_source": "existing_customers",
  "criteria": [
      {"id": "C1", "description": "Handles inbound tickets daily",
       "kind": "qualify", "tested_by": ["Q2"]},
      {"id": "C2", "description": "Works at a competitor",
       "kind": "disqualify", "tested_by": ["Q4"]}
  ],
  "items": [
      {"id": "Q2", "text": "In a typical week, which of these tasks do you
                            personally perform?",
       "options": ["Triaging inbound tickets", "Writing documentation",
                   "Managing billing", "None of these"],
       "qualifying_options": ["Triaging inbound tickets"]}
  ],
  "quotas": [{"segment": "high_volume", "target": 4},
             {"segment": "low_volume", "target": 4}]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Above this, an incentive starts attracting people who answer for the money.
# Internal heuristic, not a published benchmark.
HIGH_INCENTIVE = 200
MIN_DISTRACTOR_OPTIONS = 2
TRAP_HINT_WORDS = ("trap", "decoy", "fictional", "does not exist", "invented")


@dataclass
class Finding:
    """A defect in the screener design."""

    severity: str
    ref: str
    message: str
    fix: str = ""
    quote: str = ""


def check_criteria_coverage(criteria: list[dict[str, Any]],
                            item_ids: set[str]) -> list[Finding]:
    """Flag criteria with no testing item, and items referenced but not defined."""
    findings: list[Finding] = []
    if not criteria:
        findings.append(Finding("fail", "screener",
                                "no criteria defined — a screener without explicit "
                                "qualifying criteria cannot be validated or audited",
                                "add a \"criteria\" list: one entry per qualifier or exclusion with kind and tested_by"))
        return findings

    has_disqualifier = any(c.get("kind") == "disqualify" for c in criteria)
    if not has_disqualifier:
        findings.append(Finding("fail", "screener",
                                "no disqualifying criteria — every screener needs explicit "
                                "exclusions (competitors, employees, prior participants), "
                                "not just inclusions",
                                "add a criterion with kind \"disqualify\" (competitor employee, prior participant) and an item that tests it"))

    for crit in criteria:
        cid = str(crit.get("id", "?"))
        tested_by = crit.get("tested_by") or []
        if not tested_by:
            findings.append(Finding("fail", cid,
                                    f"criterion '{crit.get('description', '')}' is not tested "
                                    "by any item — it will not be enforced",
                                    f"write a screener item for {cid} and list its id in tested_by, or delete the criterion"))
            continue
        for ref in tested_by:
            if ref not in item_ids:
                findings.append(Finding("fail", cid,
                                        f"references item '{ref}', which is not defined",
                                        f"add an item with id '{ref}' or correct the id in tested_by"))
    return findings


def check_item(item: dict[str, Any]) -> list[Finding]:
    """Check one screener item for transparency and option-set quality."""
    item_id = str(item.get("id", "?"))
    findings: list[Finding] = []
    options = [str(o) for o in (item.get("options") or [])]
    qualifying = [str(o) for o in (item.get("qualifying_options") or [])]

    if not str(item.get("text", "")).strip():
        findings.append(Finding("fail", item_id, "item has no text", "write the question wording"))

    if not options:
        # Open-numeric items are fine, but they cannot be scored automatically.
        if item.get("type") not in ("numeric", "open"):
            findings.append(Finding("warn", item_id,
                                    "no options and not marked type 'numeric' or 'open' — "
                                    "qualification cannot be applied consistently",
                                    "add \"type\": \"numeric\" (or \"open\"), or list the answer options"))
        return findings

    if qualifying:
        unknown = [q for q in qualifying if q not in options]
        if unknown:
            findings.append(Finding("fail", item_id,
                                    f"qualifying option(s) {unknown} are not in the option list",
                                    "make each qualifying_options entry match an options entry exactly"))
        if len(qualifying) == len(options):
            findings.append(Finding("fail", item_id,
                                    "every option qualifies — this item screens nobody out",
                                    "add at least two plausible options that do not qualify"))
        distractors = len(options) - len(qualifying)
        # Trap items are meant to have a single disqualifying option.
        if 0 < distractors < MIN_DISTRACTOR_OPTIONS and not item.get("is_trap"):
            findings.append(Finding("warn", item_id,
                                    f"only {distractors} non-qualifying option(s) — with so few "
                                    "distractors the qualifying answer is guessable; add more",
                                    f"add {MIN_DISTRACTOR_OPTIONS - distractors} more plausible non-qualifying option(s), or set \"is_trap\": true if this is a trap item"))
        if len(qualifying) == 1 and options and options[0] == qualifying[0]:
            findings.append(Finding("warn", item_id,
                                    "the qualifying option is listed first — move it into the "
                                    "middle of the list so it does not read as the intended answer",
                                    f"reorder options so '{qualifying[0]}' is not first"))
    else:
        findings.append(Finding("warn", item_id,
                                "no qualifying_options declared — reviewers cannot tell what "
                                "this item screens on",
                                "add a qualifying_options list naming the answers that pass"))

    lowered_text = str(item.get("text", "")).lower()
    if any(word in lowered_text for word in TRAP_HINT_WORDS):
        findings.append(Finding("fail", item_id,
                                "item text reveals that it is a trap item — remove the hint",
                                "reword the question so it does not say it is a decoy or invented"))

    seen = {o.strip().lower() for o in options}
    if len(seen) != len(options):
        findings.append(Finding("fail", item_id, "duplicate response options",
                                "remove or reword the repeated options"))

    return findings


def check_recruiting(screener: dict[str, Any], items: list[dict[str, Any]]) -> list[Finding]:
    """Check incentive level, trap coverage, and quota arithmetic."""
    findings: list[Finding] = []
    try:
        incentive = float(screener.get("incentive_value", 0) or 0)
        target = int(screener.get("target_sessions", 0) or 0)
    except (TypeError, ValueError):
        raise ValueError("incentive_value and target_sessions must be numbers")
    source = str(screener.get("recruiting_source", "")).lower()

    has_trap = any(item.get("is_trap") for item in items)
    if source in ("panel", "public_list") and not has_trap:
        findings.append(Finding("fail", "recruiting",
                                "panel recruiting without a trap item — professional "
                                "respondents will qualify themselves in; add an item with "
                                "an invented option that disqualifies on selection",
                                "add an item listing real products plus one invented one; set \"is_trap\": true and exclude the invented option from qualifying_options"))
    elif not has_trap:
        findings.append(Finding("warn", "recruiting",
                                "no trap item — add one if the incentive is meaningful "
                                "relative to the participant's time",
                                "add one item with an invented option and \"is_trap\": true"))

    if incentive >= HIGH_INCENTIVE and not has_trap:
        findings.append(Finding("fail", "recruiting",
                                f"incentive of {incentive:g} is high enough to attract "
                                "answer-for-money respondents and there is no trap item",
                                "add a trap item (invented option, \"is_trap\": true) or lower the incentive"))

    quotas = screener.get("quotas") or []
    if not quotas:
        findings.append(Finding("warn", "recruiting",
                                "no quotas — recruiting without quotas produces a sample of "
                                "convenience skewed toward your most engaged users",
                                "add a quotas list of segment/target pairs, e.g. high-volume and low-volume teams"))
    else:
        if not all(isinstance(q, dict) and "segment" in q for q in quotas):
            raise ValueError("each quota needs a 'segment' and a numeric 'target'")
        quota_total = sum(int(q.get("target", 0)) for q in quotas)
        if target and quota_total != target:
            findings.append(Finding("warn", "recruiting",
                                    f"quota targets sum to {quota_total} but target_sessions "
                                    f"is {target}",
                                    f"change the quota targets to sum to {target}, or set target_sessions to {quota_total}"))
        thin = [q["segment"] for q in quotas if int(q.get("target", 0)) < 3]
        if thin:
            findings.append(Finding("warn", "recruiting",
                                    f"segment(s) {thin} have fewer than 3 sessions — that is "
                                    "anecdote, not a segment finding",
                                    "raise each thin segment to 3+ sessions or merge it into a neighbouring segment"))
    if target and target < 5:
        findings.append(Finding("warn", "recruiting",
                                f"{target} sessions is below the 5-6 needed to see a pattern "
                                "in a single segment",
                                "raise target_sessions to at least 5"))
    return findings


def validate(screener: dict[str, Any]) -> dict[str, Any]:
    """Run every screener check and aggregate the findings."""
    if not isinstance(screener, dict):
        raise ValueError("screener must be a JSON object with items, criteria and quotas")
    items = screener.get("items") or []
    if not items or not all(isinstance(i, dict) for i in items):
        raise ValueError("screener must contain a non-empty 'items' list of objects")
    if not isinstance(screener.get("study"), str) or not screener["study"].strip():
        raise ValueError("screener is missing 'study' (a non-empty study name)")
    try:
        tsess = screener.get("target_sessions")
        if isinstance(tsess, bool) or int(tsess) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("screener is missing 'target_sessions' (a positive whole number)")
    for n, i in enumerate(items, 1):
        for f in ("id", "text"):
            if not isinstance(i.get(f), str) or not i[f].strip():
                raise ValueError(f"item {n} is missing '{f}' (a non-empty string)")
        for f in ("options", "qualifying_options"):
            v = i.get(f)
            if v is not None and (not isinstance(v, list) or not all(isinstance(o, str) for o in v)):
                raise ValueError(f"item '{i['id']}': '{f}' must be a list of strings")
    item_ids = {str(i.get("id", "")) for i in items}

    findings: list[Finding] = []
    criteria = screener.get("criteria") or []
    if not all(isinstance(c, dict) for c in criteria):
        raise ValueError("'criteria' must be a list of objects")
    cdesc = {str(c.get("id", "?")): str(c.get("description", "")) for c in criteria}
    for f in (crit_f := check_criteria_coverage(criteria, item_ids)):
        f.quote = cdesc.get(f.ref, "")
    findings.extend(crit_f)
    for item in items:
        item_f = check_item(item)
        for f in item_f:
            f.quote = str(item.get("text", ""))
        findings.extend(item_f)
    findings.extend(check_recruiting(screener, items))

    counts = {"fail": 0, "warn": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1

    ordered = sorted(findings, key=lambda f: 0 if f.severity == "fail" else 1)
    return {
        "study": screener.get("study", ""),
        "item_count": len(items),
        "criteria_count": len(screener.get("criteria") or []),
        "target_sessions": screener.get("target_sessions", 0),
        "verdict": "not ready to field" if counts["fail"] else "ready to field",
        "severity_counts": counts,
        "findings": [{"severity": f.severity, "ref": f.ref, "quote": f.quote,
                      "message": f.message, "fix": f.fix} for f in ordered],
        "next_actions": [f"{f.ref}: {f.fix}" for f in ordered[:3] if f.fix],
    }


def render_text(report: dict[str, Any]) -> str:
    """Render the validation as human-readable text."""
    lines = [f"Screener validation — {report['study']}",
             f"Criteria: {report['criteria_count']} | Items: {report['item_count']} | "
             f"Target sessions: {report['target_sessions']}",
             f"Verdict: {report['verdict'].upper()}", ""]
    counts = report["severity_counts"]
    lines.append(f"Findings: {counts.get('fail', 0)} fail, {counts.get('warn', 0)} warn")
    if not report["findings"]:
        lines.append("  none — screener is clean")
    order = {"fail": 0, "warn": 1}
    for f in sorted(report["findings"], key=lambda x: order.get(x["severity"], 9)):
        lines.append(f"  [{f['severity'].upper():4}] {f['ref']}: {f['message']}")
        if f["quote"]:
            lines.append(f"         input: \"{f['quote']}\"")
        if f["fix"]:
            lines.append(f"         fix: {f['fix']}")
    if report["next_actions"]:
        lines.append("")
        lines.append("Next actions:")
        for i, act in enumerate(report["next_actions"], 1):
            lines.append(f"  {i}. {act}")
    lines.append("")
    lines.append(f"FIX {counts.get('fail', 0)} fail, {counts.get('warn', 0)} warn"
                 if report["findings"] else "PASS")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Validate a recruiting screener before recruiting opens.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--input", required=True, help="Path to the JSON screener")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format; text is the default")
    parser.add_argument("--json", action="store_true",
                        help="Legacy alias for --format json")
    parser.add_argument("--output", help="Write output to this file instead of stdout")
    parser.add_argument("--strict", action="store_true",
                        help="Also exit 1 on warnings (default: only on 'fail' findings)")
    return parser.parse_args()


def main() -> int:
    """CLI entry point."""
    args = parse_args()
    try:
        screener = json.loads(Path(args.input).read_text(encoding="utf-8"))
        report = validate(screener)
        out = (json.dumps(report, indent=2) if args.format == "json" or args.json
               else render_text(report))
        if args.output:
            Path(args.output).write_text(out, encoding="utf-8")
            print(f"wrote {args.output}", file=sys.stderr)
        else:
            print(out)
    except OSError as exc:
        print(f"error: cannot read or write file: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: --input is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError) as exc:
        print(f"error: invalid screener: {exc}", file=sys.stderr)
        return 2

    counts = report["severity_counts"]
    if counts.get("fail", 0) > 0 or (args.strict and counts.get("warn", 0) > 0):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
