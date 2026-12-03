#!/usr/bin/env python3
"""
Email Classifier — classify a CSV of email rows into action buckets.

Usage:
    python email_classifier.py inbox.csv
    python email_classifier.py inbox.csv --json

Expected CSV columns: subject, sender, snippet, received_at (optional)
"""

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path


# Patterns suggesting promotional / marketing emails
PROMO_SENDER_PATTERNS = [
    r"@.*(newsletter|marketing|promo|news)\.",
    r"^(noreply|no-reply|donotreply)@",
    r"@[\w.-]*\b(notif|notification|notifications|updates?|info|hello)\.",
]
PROMO_SUBJECT_PATTERNS = [
    r"\b(off|sale|deal|discount|free|save|win|earn|exclusive)\b.*[%$]",
    r"^(re:\s*)?(buy|shop|order|now|today|last chance|don't miss)",
    r"\bunsubscribe\b",
    r"\bnewsletter\b",
    r"\b(weekly|daily|monthly) (digest|roundup|update)\b",
    r"^\[.*\]",  # bracketed prefixes commonly used by lists
]
PROMO_SNIPPET_PATTERNS = [
    r"\bunsubscribe\b",
    r"\bview (online|in browser)\b",
    r"\bmanage (preferences|subscription|email)\b",
    r"\bif you'd like to (stop|opt[- ]?out)\b",
]

# Patterns suggesting receipts / confirmations / archive-worthy
ARCHIVE_SUBJECT_PATTERNS = [
    r"\b(receipt|invoice|order (confirmation|confirmed|placed)|payment (received|confirmed))\b",
    r"\b(thank you for your (order|purchase|payment))\b",
    r"\b(your (booking|reservation|ticket|order|trip|flight) (is )?confirmed)\b",
    r"\b(shipped|delivered|tracking)\b",
    r"^(re:\s*)?statement",
]

# Patterns suggesting reply-now (time-sensitive, named-person, direct address)
REPLY_NOW_SUBJECT_PATTERNS = [
    r"\b(urgent|asap|important|action required|time[- ]sensitive)\b",
    r"\b(deadline|due (today|tomorrow|this week))\b",
    r"\?",  # question in subject; ignored when the mail also looks promotional
    r"^re:\s*re:",  # already an active thread
]
REPLY_NOW_SNIPPET_PATTERNS = [
    r"\bcan you (please )?(let me know|confirm|approve|review|sign|share)\b",
    r"\bcould you (please )?",
    r"\b(quick|brief) (question|favor|ask)\b",
    r"\bby (today|tomorrow|EOD|EOW|COB)\b",
]

# Spam / delete patterns
SPAM_PATTERNS = [
    r"\b(viagra|crypto giveaway|prince|inheritance|congratulations you've won)\b",
    r"100% (free|guarantee)",
    r"\bclick here\b.*\bnow\b",
]


def matches(text, patterns):
    if not text:
        return False
    return any(re.search(p, text.lower(), re.IGNORECASE) for p in patterns)


def classify_row(row):
    subject = (row.get("subject") or "").strip()
    sender = (row.get("sender") or "").strip().lower()
    snippet = (row.get("snippet") or "").strip()

    # Spam / delete first
    if matches(subject, SPAM_PATTERNS) or matches(snippet, SPAM_PATTERNS):
        return "delete"

    # Promo / unsubscribe candidates
    is_promo = (
        matches(sender, PROMO_SENDER_PATTERNS)
        or matches(subject, PROMO_SUBJECT_PATTERNS)
        or matches(snippet, PROMO_SNIPPET_PATTERNS)
    )

    # Receipts / archive candidates
    is_archive = matches(subject, ARCHIVE_SUBJECT_PATTERNS)

    # Reply-now signals
    reply_subject = [p for p in REPLY_NOW_SUBJECT_PATTERNS if p != r"\?"]
    is_reply_now = (
        matches(subject, reply_subject)
        or matches(snippet, REPLY_NOW_SNIPPET_PATTERNS)
        or (not is_promo and "?" in subject)
    )

    # Decision tree
    if is_archive and not is_reply_now:
        return "archive"
    if is_promo and not is_reply_now:
        return "unsubscribe"
    if is_reply_now:
        return "reply_now"
    # Default — informational, named sender
    if "@" in sender and not matches(sender, PROMO_SENDER_PATTERNS):
        return "reply_later"
    return "review"


def domain_of(sender):
    if "@" in sender:
        return sender.split("@", 1)[1].split(">")[0].strip().lower()
    return ""


FIXES = {
    "reply_now": "Reply today, or snooze with a dated reminder. Rule: time-sensitive wording, a direct question, or an active thread.",
    "reply_later": "Move to a follow-up label and batch-reply this week. Rule: named sender, no urgency or promo signal.",
    "archive": "Archive it. Gmail filter: subject:(receipt OR invoice OR \"order confirmed\") -> Skip Inbox, label Receipts.",
    "unsubscribe": "Unsubscribe via the mail's link, then filter the sender to Skip Inbox if it keeps coming.",
    "delete": "Delete and report as spam. Matched a spam phrase.",
    "review": "Read it and file it by hand; no rule matched (no @ in sender, or no signal).",
}
ORDER = ["reply_now", "reply_later", "archive", "unsubscribe", "delete", "review"]
ACTION_BUCKETS = {"reply_now", "unsubscribe", "delete", "review"}


class InputError(Exception):
    pass


def read_rows(csv_path):
    path = Path(csv_path)
    if not path.is_file():
        raise InputError(f"file not found: {csv_path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError) as exc:
        raise InputError(f"cannot read {csv_path} as UTF-8 text: {exc.__class__.__name__}")
    if not text.strip():
        raise InputError(f"{csv_path} is empty")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    fields = [(f or "").lower().strip() for f in (reader.fieldnames or [])]
    if "subject" not in fields and "sender" not in fields:
        raise InputError("CSV needs a header row with at least a 'subject' or 'sender' column "
                         f"(found: {', '.join(fields) or 'none'})")
    rows = []
    try:
        for raw in reader:
            rows.append({(k or "").lower().strip(): (v if isinstance(v, str) else "") for k, v in raw.items()})
    except csv.Error as exc:
        raise InputError(f"malformed CSV near line {reader.line_num}: {exc} (unterminated quote?)")
    if not rows:
        raise InputError("CSV has a header but no email rows")
    if not any(any(v.strip() for v in r.values()) for r in rows):
        raise InputError(f"CSV has {len(rows)} rows but every one is blank")
    return rows, fields


def process(csv_path):
    rows, fields = read_rows(csv_path)
    buckets = {}
    sender_counts = Counter()
    blank = 0
    for row in rows:
        if not any(v.strip() for v in row.values()):
            blank += 1
            continue
        row["bucket"] = classify_row(row)
        buckets.setdefault(row["bucket"], []).append(row)
        sender_counts[domain_of(row.get("sender", "").lower())] += 1
    total = sum(len(v) for v in buckets.values())
    missing = [c for c in ("subject", "sender", "snippet") if c not in fields]

    findings = []
    for b in ORDER:
        if b not in ACTION_BUCKETS:
            continue
        for r in buckets.get(b, []):
            findings.append({
                "bucket": b,
                "subject": r.get("subject", "").strip(),
                "sender": r.get("sender", "").strip(),
                "fix": FIXES[b],
            })
    recurring = [{"domain": d, "count": c} for d, c in sender_counts.most_common(15) if d and c > 1]
    return {
        "read": {"rows": total, "blank_rows_skipped": blank, "columns": fields,
                 "missing_columns": missing},
        "buckets": {b: len(buckets[b]) for b in ORDER if b in buckets},
        "findings": findings,
        "recurring_senders": recurring,
        "next_actions": next_actions(buckets, recurring),
        "verdict": "PASS" if not findings else f"FIX {len(findings)} emails need action",
        "_buckets": buckets,
    }


def next_actions(buckets, recurring):
    acts = []
    n = len(buckets.get("reply_now", []))
    if n:
        acts.append(f"Reply to the {n} reply_now email(s) first.")
    n = len(buckets.get("review", []))
    if n:
        acts.append(f"File the {n} review email(s) by hand; no rule matched.")
    n = len(buckets.get("unsubscribe", [])) + len(buckets.get("delete", []))
    if n:
        acts.append(f"Unsubscribe or delete the {n} marketing/spam email(s).")
    return acts[:3]


def render_human(result):
    r = result["read"]
    lines = [f"Email Triage: read {r['rows']} emails"
             + (f" ({r['blank_rows_skipped']} blank skipped)" if r["blank_rows_skipped"] else "")]
    if r["missing_columns"]:
        lines.append(f"Missing columns (not scored, accuracy lower): {', '.join(r['missing_columns'])}")
    lines.append("Buckets: " + ", ".join(f"{b} {n}" for b, n in result["buckets"].items()))
    for b in ORDER:
        for f in [x for x in result["findings"] if x["bucket"] == b]:
            lines.append(f"[{b}] \"{f['subject']}\" from {f['sender'] or '(no sender)'}")
            lines.append(f"    fix: {f['fix']}")
    if result["recurring_senders"]:
        lines.append("")
        lines.append("Recurring sender domains (2+ mails; unsubscribe if marketing):")
        for s in result["recurring_senders"]:
            lines.append(f"  {s['domain']:<35} {s['count']}")
    if result["next_actions"]:
        lines.append("")
        lines.append("Next actions:")
        for i, a in enumerate(result["next_actions"], 1):
            lines.append(f"  {i}. {a}")
    lines.append(result["verdict"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Classify a CSV of emails into action buckets. "
                                     "Exit 0 nothing urgent, 1 emails need action, 2 unusable input.")
    parser.add_argument("csv_path", nargs="?", help="Path to inbox CSV (subject, sender, snippet)")
    parser.add_argument("--input", dest="input_opt", help="Same as the positional path")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    path = args.input_opt or args.csv_path
    if not path:
        print("BLOCKED: no input CSV given", file=sys.stderr)
        return 2
    try:
        result = process(path)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    buckets = result.pop("_buckets")
    if args.json or args.format == "json":
        result["sample_per_bucket"] = {
            b: [{"subject": r.get("subject", ""), "sender": r.get("sender", "")} for r in rows[:3]]
            for b, rows in buckets.items()
        }
        print(json.dumps(result, indent=2))
    else:
        print(render_human(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
