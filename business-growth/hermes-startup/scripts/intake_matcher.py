#!/usr/bin/env python3
"""Match a completed ten-question intake to three potential first-dollar directions.

Deterministic and stdlib-only: it scores the ten questions in an intake file
against a local library of ten potential directions (assets/idea_library.json),
applies the stated boundaries as hard filters, and prints three matches with the
reason for each, the first proof to look for and one bounded demand test.

Usage:
    python3 scripts/intake_matcher.py --input assets/sample_intake.json
    python3 scripts/intake_matcher.py --input intake.json --format json
    python3 scripts/intake_matcher.py --input intake.json --library assets/idea_library.json

Exit codes:
    0  Three matches returned
    1  Fewer than three directions survived the boundary filters
    2  Unusable input (unreadable file, invalid JSON, missing answers)

The output is a sample of potential directions, never a ranking and never a
prediction of income. Demand remains unverified until a real buyer responds.
"""

import argparse
import json
import re
import sys
from pathlib import Path

QUESTION_IDS = (
    "outcome_urgency",
    "first_proof",
    "constraints",
    "assets",
    "past_attempts",
    "boundaries",
    "reachable_buyers",
    "work_preferences",
    "market_tolerance",
    "accountability",
)

DEFAULT_LIBRARY = Path(__file__).resolve().parent.parent / "assets" / "idea_library.json"
MIN_MATCH_SCORE = 20  # below this the answers show no real overlap with the direction

NO_CALL_PATTERNS = ("no calls", "no call", "not calls", "no video", "no meetings", "no zoom")
NO_OUTREACH_PATTERNS = ("no cold", "no outreach", "no dms", "do not contact", "no strangers", "no spamming")


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc


def normalise_intake(raw: dict) -> tuple[dict, dict]:
    """Return (answers, signals); accepts answers at top level or under 'answers'."""
    answers = raw.get("answers", raw)
    if not isinstance(answers, dict):
        raise ValueError("intake must contain an 'answers' object")
    missing = [q for q in QUESTION_IDS if not str(answers.get(q, "")).strip()]
    if missing:
        raise ValueError("missing answers: " + ", ".join(missing))
    signals = raw.get("signals", {}) if isinstance(raw.get("signals"), dict) else {}
    return {q: str(answers[q]).strip() for q in QUESTION_IDS}, signals


def detect_signals(answers: dict, signals: dict) -> dict:
    """Derive weekly hours, budget, call and outreach permission from the answers."""
    constraints = answers["constraints"].lower()
    boundaries = answers["boundaries"].lower()
    hours = signals.get("weekly_hours")
    if hours is None:
        match = re.search(r"(\d+)\s*(?:h|hr|hour|hours)", constraints)
        hours = int(match.group(1)) if match else 4
    budget = signals.get("budget_usd")
    if budget is None:
        match = re.search(r"(?:usd|\$|us\$)\s*(\d+)", constraints) or re.search(r"(\d+)\s*(?:usd|dollars)", constraints)
        budget = int(match.group(1)) if match else 0
    calls_ok = signals.get("calls_ok")
    if calls_ok is None:
        calls_ok = not any(p in boundaries for p in NO_CALL_PATTERNS)
    cold_ok = signals.get("cold_outreach_ok")
    if cold_ok is None:
        cold_ok = not any(p in boundaries for p in NO_OUTREACH_PATTERNS)
    return {"weekly_hours": int(hours), "budget_usd": int(budget), "calls_ok": bool(calls_ok), "cold_outreach_ok": bool(cold_ok)}


def score_idea(idea: dict, answers: dict, signals: dict) -> dict:
    """Score one direction against the answers; returns score, reasons and blockers."""
    assets_text = (answers["assets"] + " " + answers["work_preferences"]).lower()
    buyers_text = answers["reachable_buyers"].lower()
    past_text = answers["past_attempts"].lower()
    matched_terms, buyer_terms, past_terms = [], [], []
    for tag in idea.get("tags", []):
        if tag.lower() in assets_text:
            matched_terms.append(tag)
        if tag.lower() in buyers_text:
            buyer_terms.append(tag)
        if tag.lower() in past_text:
            past_terms.append(tag)

    blockers = []
    if "no_calls" in idea.get("boundary_flags", []) and not signals["calls_ok"]:
        blockers.append("boundary rules out calls or meetings")
    if "no_outreach" in idea.get("boundary_flags", []) and not signals["cold_outreach_ok"]:
        blockers.append("boundary rules out contacting strangers")
    if idea.get("needs") == ["hours_medium"] and signals["weekly_hours"] < 3:
        blockers.append("needs at least 3 hours a week; stated availability is lower")

    score = 12
    score += min(36, 9 * len(matched_terms))
    score += min(18, 6 * len(buyer_terms))
    score += min(9, 3 * len(past_terms))
    if signals["weekly_hours"] >= 6:
        score += 8
    if signals["budget_usd"] >= 20:
        score += 4
    if "market" in answers["market_tolerance"].lower() and re.search(r"\b(yes|willing|ok|okay|ready)\b", answers["market_tolerance"].lower()):
        score += 6
    score = max(0, min(100, score))

    reasons = []
    if matched_terms:
        reasons.append("assets and preferences mention: " + ", ".join(sorted(set(matched_terms))))
    if buyer_terms:
        reasons.append("reachable buyers mention: " + ", ".join(sorted(set(buyer_terms))))
    if past_terms:
        reasons.append("past attempts mention: " + ", ".join(sorted(set(past_terms))))
    if not reasons:
        reasons.append("weak keyword overlap: treat as a prompt for one more question, not a fit")
    return {
        "id": idea["id"],
        "score": score,
        "blockers": blockers,
        "reasons": reasons,
    }


def match(answers: dict, signals: dict, library: dict, limit: int = 3) -> dict:
    scored, skipped = [], []
    for idea in library.get("ideas", []):
        result = score_idea(idea, answers, signals)
        entry = {**idea, **result}
        if result["blockers"]:
            skipped.append(entry)
        elif result["score"] < MIN_MATCH_SCORE:
            entry["blockers"] = [f"no real overlap with the answers (score {result['score']} under {MIN_MATCH_SCORE})"]
            skipped.append(entry)
        else:
            scored.append(entry)
    scored.sort(key=lambda item: (-item["score"], item["id"]))
    return {
        "signals": signals,
        "matched": scored[:limit],
        "skipped": [{k: item[k] for k in ("id", "title", "blockers")} for item in skipped],
        "library_size": len(library.get("ideas", [])),
        "remaining_pool": max(0, len(library.get("ideas", [])) - limit),
        "note": "Sample of potential directions, not a ranking. Demand is unverified until a real buyer responds. No income is promised.",
    }


def print_human(result: dict) -> None:
    signals = result["signals"]
    matched = result["matched"]
    print(
        f"Intake match — {len(matched)} of {result['library_size']} potential directions "
        "(sample, not a ranking). Demand is unverified."
    )
    print(
        f"Signals: {signals['weekly_hours']} h/week, budget ${signals['budget_usd']}, "
        f"calls ok: {signals['calls_ok']}, cold outreach ok: {signals['cold_outreach_ok']}"
    )
    for number, idea in enumerate(result["matched"], start=1):
        print(f"\n{number}. {idea['title']} — match {idea['score']}/100")
        print(f"   What: {idea['what']}")
        print(f"   Buyer: {idea['buyer']}")
        print(f"   Why this person: {'; '.join(idea['reasons'])}")
        print(f"   First proof: {idea['first_proof']}")
        print(f"   Demand test: {idea['demand_test']}")
        print(f"   Time to first result: {idea['time_to_first_result']}")
    if result["skipped"]:
        print("\nFiltered out by stated boundaries:")
        for item in result["skipped"]:
            print(f"  - {item['title']}: {'; '.join(item['blockers'])}")
    print(f"\nNote: {result['note']}")
    if len(matched) < 3:
        print(
            "\nFewer than three directions had enough overlap. Ask one more question about assets, "
            "reachable buyers or work preferences before matching again."
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Match a ten-question intake to three potential first-dollar directions. "
        "Deterministic, stdlib-only, no network calls."
    )
    parser.add_argument("--input", required=True, help="Path to the intake JSON file.")
    parser.add_argument("--library", default=str(DEFAULT_LIBRARY), help="Path to the idea library JSON.")
    parser.add_argument("--format", choices=("human", "json"), default="human", help="Output format.")
    parser.add_argument("--json", action="store_true", help="Alias for --format json.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        answers, signals = normalise_intake(load_json(Path(args.input)))
        library = load_json(Path(args.library))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result = match(answers, detect_signals(answers, signals), library)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_human(result)
    return 0 if len(result["matched"]) == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
