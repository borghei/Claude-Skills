#!/usr/bin/env python3
"""Audit a capture log for staleness, unactionable phrasing, and inbox drift.

Complements triage: instead of sorting items, this scores the health of the
capture habit itself - how fast action items leave the inbox, how many are
phrased in a way that can never be executed, and where the backlog is rotting.
All thresholds are internal heuristics, not external benchmarks.

Usage:
    python3 capture_audit.py --input assets/sample_capture_log.json --today 2026-07-21
    python3 capture_audit.py --input log.md --today 2026-07-21 --format json

Exit codes: 0 healthy with no flagged items, 1 findings, 2 unusable input
(missing, empty or malformed log, bad date).
"""

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_triage import parse_log, PROJECT_VERBS  # noqa: E402

# Heuristics: an action item older than this without processing means the weekly pass is not happening.
STALE_DAYS = 14
ROTTEN_DAYS = 45

# Health thresholds, expressed as a share of the log (heuristics).
MAX_STALE_SHARE = 0.20
MAX_UNACTIONABLE_SHARE = 0.25

CONCRETE_VERBS = {
    "call", "email", "text", "draft", "write", "send", "reply", "book", "buy",
    "order", "pay", "file", "print", "sign", "schedule", "cancel", "confirm",
    "ask", "read", "review", "renew", "upload", "delete", "install", "return",
}

VAGUE_PHRASES = (
    "think about", "look into", "follow up", "followup", "deal with", "sort out",
    "circle back", "touch base", "revisit", "handle", "sometime", "asap", "stuff",
)

SOURCE_FIELD = "source"

# Items that never claimed to be actions are exempt from the phrasing and staleness audit.
NON_ACTION_MARKERS = (
    "http://", "https://", "someday", "maybe", "one day", "nvm", "never mind",
    "no longer", "cancelled", "obsolete",
)


def is_action_intent(text: str) -> bool:
    """True when the item is meant to become an action and so must be executable."""
    lower = text.lower()
    return not any(marker in lower for marker in NON_ACTION_MARKERS)


def item_age(item: Dict[str, Any], today: date) -> Tuple[Optional[int], bool]:
    """Return (age in days or None, whether a timestamp was present but unreadable)."""
    stamp = item.get("captured_at")
    if not stamp:
        return None, False
    try:
        days = (today - datetime.strptime(str(stamp)[:10], "%Y-%m-%d").date()).days
    except ValueError:
        return None, True
    if days < 0:
        return None, True  # future-dated: treated as unreadable
    return days, False


def phrasing_problems(text: str) -> List[str]:
    """Return the phrasing defects that stop an item from being executable."""
    problems: List[str] = []
    lower = text.lower().strip()
    words = re.findall(r"[a-z']+", lower)
    if not words:
        return ["empty"]
    has_verb = any(w in CONCRETE_VERBS for w in words)
    if len(words) <= 2 and not has_verb:
        problems.append("too-terse")
    if not has_verb:
        problems.append("no-concrete-verb")
    for phrase in VAGUE_PHRASES:
        if phrase in lower:
            problems.append(f"vague:{phrase}")
            break
    if lower.endswith("?") and not any(w in CONCRETE_VERBS for w in words):
        problems.append("open-question")
    return problems


def suggest_fix(text: str, problems: List[str], age: Optional[int]) -> str:
    """Concrete rewrite or decision for one flagged item."""
    clean = text.strip().rstrip(".?")
    words = re.findall(r"[a-z']+", clean.lower())
    parts: List[str] = []
    if problems:
        vague = next((p.split(":", 1)[1] for p in problems if p.startswith("vague:")), None)
        if words and words[0] in PROJECT_VERBS:
            parts.append(f'"{clean}" is a project: write its first physical step, e.g. "Draft the outline for {clean[0].lower()}{clean[1:]}"')
        elif vague:
            parts.append(f'replace "{vague}" with a concrete verb, e.g. "Call/Email/Draft ... re: {clean}"')
        else:
            parts.append(f'rewrite as "<verb> <object> <qualifier>", e.g. "Email/Call ... about {clean}"')
    if age is not None and age >= STALE_DAYS:
        parts.append(f"{age} days old: do it, delegate it with a date, or drop it this week")
    return "; ".join(parts)


def source_breakdown(items: List[Dict[str, Any]]) -> Dict[str, int]:
    """Count captures per source so the leakiest inbox is visible."""
    counts: Dict[str, int] = {}
    for item in items:
        key = str(item.get(SOURCE_FIELD, "unspecified"))
        counts[key] = counts.get(key, 0) + 1
    return counts


def grade(stale_share: float, unactionable_share: float) -> Tuple[str, str]:
    """Grade capture-habit health and name the dominant failure."""
    if stale_share <= MAX_STALE_SHARE and unactionable_share <= MAX_UNACTIONABLE_SHARE:
        return "healthy", "The log is being processed and phrased for execution."
    if stale_share > MAX_STALE_SHARE and unactionable_share > MAX_UNACTIONABLE_SHARE:
        return "failing", "Items are neither processed on time nor phrased as actions."
    if stale_share > MAX_STALE_SHARE:
        return "at-risk", "Capture works; the weekly processing pass does not."
    return "at-risk", "Processing happens; items are captured too vaguely to execute."


def audit(items: List[Dict[str, Any]], today: date) -> Dict[str, Any]:
    """Score staleness, phrasing quality, and source distribution for the log."""
    findings: List[Dict[str, Any]] = []
    stale = rotten = unactionable = undated = bad_dates = exempt = 0
    ages: List[int] = []

    for item in items:
        text = str(item.get("text", "")).strip()
        age, bad = item_age(item, today)
        action = is_action_intent(text)
        problems = phrasing_problems(text) if action else []
        if not action:
            exempt += 1
        if bad:
            bad_dates += 1
        if age is None:
            undated += 1
        else:
            ages.append(age)
            if action and age >= ROTTEN_DAYS:
                rotten += 1
            elif action and age >= STALE_DAYS:
                stale += 1
        if problems:
            unactionable += 1
        old = action and age is not None and age >= STALE_DAYS
        if problems or old or bad:
            probs = list(problems) + (["unreadable-or-future-date"] if bad else [])
            fix = suggest_fix(text, problems, age if action else None)
            if bad:
                fix = (fix + "; " if fix else "") + f'fix captured_at "{item.get("captured_at")}": it must be a past date in YYYY-MM-DD'
            findings.append({
                "id": str(item.get("id", "?")),
                "text": text,
                "age_days": age,
                "problems": probs,
                "fix": fix,
            })

    total = len(items)
    action_intent = total - exempt
    stale_share = (stale + rotten) / action_intent if action_intent else 0.0
    unactionable_share = unactionable / action_intent if action_intent else 0.0
    status, verdict = grade(stale_share, unactionable_share)

    actions: List[str] = []
    if stale_share > MAX_STALE_SHARE:
        actions.append(f"Run the weekly pass now: {stale + rotten} action item(s) are {STALE_DAYS}+ days old")
    if unactionable_share > MAX_UNACTIONABLE_SHARE:
        actions.append(f"Rewrite the {unactionable} unexecutable item(s) using the fixes below")
    if undated:
        actions.append(f"Add captured_at to {undated} undated item(s) so staleness can be measured")

    return {
        "total": total,
        "status": status,
        "verdict": verdict,
        "oldest_days": max(ages) if ages else None,
        "median_age_days": sorted(ages)[len(ages) // 2] if ages else None,
        "stale": stale,
        "rotten": rotten,
        "undated": undated,
        "unreadable_dates": bad_dates,
        "action_intent": action_intent,
        "exempt_non_action": exempt,
        "unactionable": unactionable,
        "stale_share": round(stale_share, 3),
        "unactionable_share": round(unactionable_share, 3),
        "thresholds": {"stale_days": STALE_DAYS, "rotten_days": ROTTEN_DAYS,
                       "max_stale_share": MAX_STALE_SHARE, "max_unactionable_share": MAX_UNACTIONABLE_SHARE,
                       "basis": "internal heuristics"},
        "sources": source_breakdown(items),
        "findings": findings,
        "next_actions": actions[:3],
    }


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the audit as text or JSON."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    print(f"Capture-log audit - read {report['total']} items - {report['status'].upper()}")
    print(report["verdict"])
    print("-" * 52)
    oldest, median = report['oldest_days'], report['median_age_days']
    print(f"  oldest item      {f'{oldest} days' if oldest is not None else 'n/a (no dated items)'}")
    print(f"  median age       {f'{median} days' if median is not None else 'n/a (no dated items)'}")
    print(f"  stale (>={report['thresholds']['stale_days']}d)   {report['stale']}  (action items only)")
    print(f"  rotten (>={ROTTEN_DAYS}d)  {report['rotten']}")
    print(f"  undated          {report['undated']} ({report['unreadable_dates']} unreadable)")
    print(f"  unactionable     {report['unactionable']} of {report['action_intent']} action-intent ({report['unactionable_share']:.0%})")
    print("  limits           stale share <= 20%, unactionable share <= 25% (internal heuristics)")
    print("\n  Captures by source:")
    for src, n in sorted(report["sources"].items(), key=lambda kv: -kv[1]):
        print(f"    {src:<18} {n}")
    if report["findings"]:
        print("\n  Items needing attention:")
        for f in report["findings"]:
            age = f"{f['age_days']}d" if f["age_days"] is not None else "undated"
            print(f"    {f['id']} ({age}): \"{f['text']}\"  [{', '.join(f['problems']) or 'stale only'}]")
            print(f"        fix: {f['fix']}")
    if report["next_actions"]:
        print("\n  Next actions:")
        for n, step in enumerate(report["next_actions"], start=1):
            print(f"    {n}. {step}")
    if report["findings"] or report["status"] != "healthy":
        print(f"\nFIX {len(report['findings'])} issues ({report['status']})")
    else:
        print("\nPASS")


def main() -> int:
    """Parse arguments, audit the capture log, and emit the report."""
    global STALE_DAYS
    parser = argparse.ArgumentParser(
        description="Audit a capture log for staleness and unactionable phrasing.",
    )
    parser.add_argument("--input", required=True, help="Path to a .json capture log or a .md bullet list")
    parser.add_argument("--today", required=True, help="Reference date YYYY-MM-DD for all age calculations")
    parser.add_argument("--stale-days", type=int, default=STALE_DAYS, help=f"Days before an action item counts as stale (default: {STALE_DAYS})")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    args = parser.parse_args()

    try:
        path = Path(args.input)
        if not path.exists():
            raise FileNotFoundError(f"capture log not found: {path}")
        try:
            today = datetime.strptime(args.today, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError(f"--today must be YYYY-MM-DD, got {args.today!r}")
        if args.stale_days < 1 or args.stale_days >= ROTTEN_DAYS:
            raise ValueError(f"--stale-days must be between 1 and {ROTTEN_DAYS - 1}")
        STALE_DAYS = args.stale_days
        report = audit(parse_log(path), today)
        output(report, args.format)
        return 1 if (report["findings"] or report["status"] != "healthy") else 0
    except (OSError, ValueError, KeyError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
