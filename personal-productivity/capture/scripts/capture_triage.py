#!/usr/bin/env python3
"""Triage a raw capture log into actions, projects, reference, someday, or drop.

Reads a capture log (JSON list or newline-delimited markdown bullets) and
assigns each item an outcome bucket plus a suggested next action phrased as a
concrete verb. Deterministic: no clock reads, no network, no randomness.
Bucket rules are keyword heuristics, not a benchmark.

Usage:
    python3 capture_triage.py --input assets/sample_capture_log.json
    python3 capture_triage.py --input log.md --today 2026-07-21 --format json

Exit codes: 0 every item is clear and fresh, 1 findings (low-confidence items to
rewrite, stale or rotten items, bad dates), 2 unusable input (missing, empty or
malformed log).
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Verbs that already name a single physical next action.
ACTION_VERBS = {
    "call", "email", "text", "draft", "write", "send", "reply", "book",
    "buy", "order", "pay", "file", "print", "sign", "schedule", "cancel",
    "reschedule", "confirm", "ask", "read", "review", "renew", "upload",
    "delete", "install", "measure", "photograph", "return",
}

# Verbs that imply several steps and therefore a project, not an action.
PROJECT_VERBS = {
    "launch", "plan", "organise", "organize", "migrate", "redesign", "build",
    "hire", "onboard", "research", "figure", "sort", "improve", "fix",
    "overhaul", "rebuild", "prepare", "set", "move", "refinance",
}

SOMEDAY_MARKERS = ("someday", "maybe", "one day", "would be nice", "eventually")
REFERENCE_MARKERS = ("http://", "https://", "recipe", "quote", "article", "podcast", "isbn")
DROP_MARKERS = ("nvm", "never mind", "no longer", "cancelled", "obsolete", "duplicate")

# Vague nouns that signal the capture was never turned into an outcome.
VAGUE_HEADS = ("stuff", "things", "notes", "thoughts", "misc", "follow up", "followup")

# Internal heuristics (not external benchmarks): a weekly pass should not leave items older than this.
STALE_DAYS = 14
ROTTEN_DAYS = 45


@dataclass
class TriagedItem:
    """One capture-log entry after classification."""

    id: str
    text: str
    bucket: str
    next_action: str
    two_minute: bool
    age_days: Optional[int]
    flags: List[str]
    confidence: str


def check_items(items: List[Any], name: str) -> List[Dict[str, Any]]:
    """Reject empty logs and entries that are not objects with a text field."""
    if not items:
        raise ValueError(f"{name} holds no capture items - nothing to triage")
    for n, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"{name} entry {n} is {json.dumps(item)[:40]}, not an object with a 'text' field")
        if not str(item.get("text", "")).strip():
            raise ValueError(f"{name} entry {n} (id {item.get('id', '?')}) has no 'text'")
    return items


def parse_log(path: Path) -> List[Dict[str, Any]]:
    """Load a capture log from JSON or from markdown bullet lines."""
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name} is not valid JSON ({exc.msg} at line {exc.lineno})")
        if isinstance(data, dict):
            if "items" not in data:
                raise ValueError(
                    f"{path.name} is a JSON object with no 'items' key "
                    f"(found: {', '.join(sorted(data)) or 'nothing'}) - expected a capture log")
            items = data["items"]
        else:
            items = data
        if not isinstance(items, list):
            raise ValueError("JSON log must be a list, or an object with an 'items' list")
        return check_items(items, path.name)
    items = []
    for n, line in enumerate(raw.splitlines(), start=1):
        stripped = line.strip().lstrip("-*").strip()
        if stripped:
            items.append({"id": f"L{n}", "text": stripped})
    return check_items(items, path.name)


def age_in_days(captured_at: Optional[str], today: Optional[date]) -> Optional[int]:
    """Days between a capture timestamp and the reference date, if both exist."""
    if not captured_at or today is None:
        return None
    try:
        captured = datetime.strptime(str(captured_at)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (today - captured).days


def first_verb(text: str) -> Optional[str]:
    """Return the first recognised leading verb in the item text."""
    words = re.findall(r"[a-z']+", text.lower())
    for word in words[:3]:
        if word in ACTION_VERBS or word in PROJECT_VERBS:
            return word
    return None


def suggest_next_action(text: str, bucket: str, verb: Optional[str]) -> str:
    """Phrase a concrete next physical action for the item."""
    clean = text.strip().rstrip(".")
    if bucket == "action" and verb:
        return clean[0].upper() + clean[1:]
    if bucket == "action":
        return f"Do: {clean}"
    if bucket == "project" and verb is None:
        return (f'Rewrite "{clean}" as "<verb> <object> <qualifier>", e.g. "Call/Email/Draft ... re: {clean}"; '
                f"if no physical step exists, file it as 'Decide whether to ... by <date>'")
    if bucket == "project":
        return f'Write the first physical step, e.g. "Draft the outline for: {clean}"'
    if bucket == "reference":
        return f"File in reference under a retrievable topic: {clean}"
    if bucket == "someday":
        return f"Park on the someday list with a review date: {clean}"
    return f"Delete - no outcome attached: {clean}"


def classify(item: Dict[str, Any], today: Optional[date]) -> TriagedItem:
    """Assign a bucket, next action, and quality flags to one capture item."""
    text = str(item.get("text", "")).strip()
    if not text:
        raise ValueError(f"item {item.get('id', '?')} has no 'text' field")
    lower = text.lower()
    flags: List[str] = []
    verb = first_verb(lower)
    words = len(text.split())

    if any(m in lower for m in DROP_MARKERS):
        bucket, confidence = "drop", "high"
    elif any(m in lower for m in SOMEDAY_MARKERS):
        bucket, confidence = "someday", "high"
    elif any(m in lower for m in REFERENCE_MARKERS):
        bucket, confidence = "reference", "high"
    elif verb in PROJECT_VERBS or " and " in lower:
        bucket, confidence = "project", "high" if verb else "medium"
    elif verb in ACTION_VERBS:
        bucket, confidence = "action", "high"
    elif any(lower.startswith(h) or lower == h for h in VAGUE_HEADS):
        bucket, confidence = "project", "low"
        flags.append("unactionable-phrasing")
    else:
        bucket, confidence = "project", "low"
        flags.append("no-verb")

    if words <= 2 and bucket != "reference" and verb is None:
        flags.append("too-terse")
        confidence = "low"

    age = age_in_days(item.get("captured_at"), today)
    if today is not None and item.get("captured_at") and age is None:
        flags.append("bad-date")
    elif age is not None and age < 0:
        flags.append("future-date")
    elif age is not None:
        if age >= ROTTEN_DAYS:
            flags.append("rotten")
        elif age >= STALE_DAYS:
            flags.append("stale")

    two_minute = bucket == "action" and verb in {"reply", "email", "text", "confirm", "sign", "pay"} and words <= 8

    return TriagedItem(
        id=str(item.get("id", "?")),
        text=text,
        bucket=bucket,
        next_action=suggest_next_action(text, bucket, verb),
        two_minute=two_minute,
        age_days=age,
        flags=flags,
        confidence=confidence,
    )


def next_actions(results: List[TriagedItem]) -> List[str]:
    """At most three ranked next steps for the weekly pass."""
    steps: List[str] = []
    quick = [r for r in results if r.two_minute]
    if quick:
        steps.append(f"Do the {len(quick)} two-minute item(s) now: " + ", ".join(r.id for r in quick))
    rewrite = [r for r in results if r.confidence == "low"]
    if rewrite:
        steps.append(f"Rewrite {len(rewrite)} low-confidence item(s): " + ", ".join(r.id for r in rewrite))
    old = [r for r in results if "rotten" in r.flags or "stale" in r.flags]
    if old:
        steps.append(f"Do, delegate with a date, or drop {len(old)} stale item(s): " + ", ".join(r.id for r in old))
    return steps[:3]


def triage(items: List[Dict[str, Any]], today: Optional[date]) -> Dict[str, Any]:
    """Classify every item and summarise the resulting distribution."""
    results = [classify(i, today) for i in items]
    counts: Dict[str, int] = {}
    for r in results:
        counts[r.bucket] = counts.get(r.bucket, 0) + 1
    bad = {"stale", "rotten", "bad-date", "future-date"}
    flagged = [r for r in results if r.confidence == "low" or bad & set(r.flags)]
    return {
        "total": len(results),
        "dated": sum(1 for r in results if r.age_days is not None),
        "ageing": today is not None,
        "findings": len(flagged),
        "counts": counts,
        "two_minute_count": sum(1 for r in results if r.two_minute),
        "needs_rewrite": sum(1 for r in results if r.confidence == "low"),
        "next_actions": next_actions(results),
        "items": [asdict(r) for r in results],
    }


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the triage report as text or JSON."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    ageing = f"{report['dated']} dated" if report["ageing"] else "ageing skipped, no --today"
    print(f"Capture triage - read {report['total']} items ({ageing})")
    print("-" * 46)
    for bucket, n in sorted(report["counts"].items(), key=lambda kv: -kv[1]):
        print(f"  {bucket:<10} {n:>3}")
    print(f"\n  2-minute items: {report['two_minute_count']} (do these before filing anything)")
    print(f"  Needs rewrite:  {report['needs_rewrite']} (low-confidence phrasing)\n")
    for item in report["items"]:
        marks = " ".join(f"[{f}]" for f in item["flags"])
        quick = " (2-min)" if item["two_minute"] else ""
        print(f"[{item['bucket']}] {item['id']}: {item['text']}{quick} {marks}")
        print(f"    -> {item['next_action']}")
    if report["next_actions"]:
        print("\nNext actions:")
        for n, step in enumerate(report["next_actions"], start=1):
            print(f"  {n}. {step}")
    if report["findings"]:
        print(f"\nFIX {report['findings']} issues (low-confidence phrasing or stale items; bucket rules are heuristics)")
    else:
        print("\nPASS")


def main() -> int:
    """Parse arguments, triage the capture log, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Triage a capture log into actions, projects, reference, someday, or drop.",
    )
    parser.add_argument("--input", required=True, help="Path to a .json capture log or a .md bullet list")
    parser.add_argument("--today", help="Reference date YYYY-MM-DD for age calculations (omit to skip ageing)")
    parser.add_argument("--bucket", choices=["action", "project", "reference", "someday", "drop"],
                        help="Show only items landing in this bucket")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    args = parser.parse_args()

    try:
        path = Path(args.input)
        if not path.exists():
            raise FileNotFoundError(f"capture log not found: {path}")
        try:
            today = datetime.strptime(args.today, "%Y-%m-%d").date() if args.today else None
        except ValueError:
            raise ValueError(f"--today must be YYYY-MM-DD, got {args.today!r}")
        report = triage(parse_log(path), today)
        if args.bucket:
            report["items"] = [i for i in report["items"] if i["bucket"] == args.bucket]
        output(report, args.format)
        return 1 if report["findings"] else 0
    except (OSError, ValueError, KeyError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
