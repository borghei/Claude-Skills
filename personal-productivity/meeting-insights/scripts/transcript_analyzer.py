#!/usr/bin/env python3
"""
Transcript Analyzer — extract decisions, action items, open questions,
risks, and quotes from a meeting transcript.

Usage:
    python transcript_analyzer.py transcript.txt
    python transcript_analyzer.py transcript.txt --format json

Expected transcript format (one turn per line):
    Speaker: utterance

Exit codes: 0 every action item has a named owner and a due date,
            1 action items need an owner and/or due date,
            2 unusable input (missing, empty, not UTF-8, no "Speaker: text" lines).
The extraction is keyword-based (internal heuristic, not a model): it
misses indirect phrasing and owners/dates are guesses to be verified.
"""

import argparse
import json
import re
import sys
from pathlib import Path


DECISION_MARKERS = [
    r"\bwe (?:decided|agreed|will go with|are going with|chose|are choosing)\b",
    r"\b(?:decision|decided|agreed) (?:is|to)\b",
    r"\b(?:let's|we'll) (?:go with|move forward with|ship)\b",
    r"\bfinal call (?:is|on)\b",
    r"\bsign[- ]?off\b",
]

_NOT_COMMITMENT = r"(?!(?:be|see|have|not|never|say|think|know|agree|wonder|let|get\s+back\s+to\s+you\s+on\s+that)\b)"

ACTION_MARKERS = [
    # first person commitment followed by any verb ("I will do it", "we'll ship it")
    r"\b(?:i|we)(?: will|'ll| need to| should| have to| can| am going to| are going to|'m going to) " + _NOT_COMMITMENT + r"[a-z]+",
    # third person / unowned: "Someone needs to ...", "Bob will ...", "Carol to ..."
    r"\b(?:someone|somebody|everyone|anyone|[a-z]{2,30}) (?:needs to|need to|has to|will) " + _NOT_COMMITMENT + r"[a-z]+",
    r"\bfollow up\b",
    r"\baction item\b",
    r"\bnext step(?:s)?\b",
    r"\b(?:i'll|we'll) get (?:that|this) (?:done|to you|over)\b",
]

RISK_MARKERS = [
    r"\brisk\b",
    r"\bconcern\b",
    r"\bblocker\b",
    r"\bblocked on\b",
    r"\bif (?:.*)(?:slip|miss|fail|break)\b",
    r"\bworried (?:about|that)\b",
]

PAIN_MARKERS = [
    r"\b(?:painful|frustrat\w+|struggle|struggling|hard to|difficult to|takes (?:way )?too long|wastes? (?:my |our )?time)\b",
    r"\bhate (?:that|when|how)\b",
    r"\bwish (?:we|i|it) (?:could|had|would)\b",
    r"\b(?:problem|issue) (?:is|with)\b",
]

DUE_DATE_PATTERNS = [
    r"\bby (?:end of )?(?:today|tomorrow)\b",
    r"\b(?:today|tomorrow)\b",
    r"\bby (?:end of )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    r"\b(?:by |on )(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    r"\bby (?:next |this )?(?:week|month|quarter)\b",
    r"\bby \w+ \d{1,2}\b",
    r"\b(?:eod|eow|cob)\b",
    r"\b\d{1,2}/\d{1,2}\b",
]


def parse_transcript(text):
    """Yield (speaker, utterance) pairs."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^([A-Z][\w .'-]{0,40}?):\s*(.+)$", line)
        if m:
            yield m.group(1).strip(), m.group(2).strip()
        else:
            # Continuation or non-speaker line — attach to previous speaker as anonymous
            yield "", line


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def matches_any(sentence, patterns):
    s = sentence.lower()
    for p in patterns:
        if re.search(p, s):
            return True
    return False


def extract_due_date(sentence):
    s = sentence.lower()
    for pattern in DUE_DATE_PATTERNS:
        m = re.search(pattern, s)
        if m:
            return m.group(0).strip()
    return None


def guess_owner(sentence, current_speaker):
    """Heuristic: if speaker says 'I will', they own it.
    If they say 'X will' or 'X is going to', X owns it."""
    s = sentence.strip()
    if re.search(r"\b(?:someone|somebody|everyone|anyone|nobody) (?:needs? to|has to|will|should)\b", s, re.IGNORECASE):
        return "unassigned"
    if re.search(r"\b(?:i'll|i will|i'm going to|i am going to|i can|i need to|i have to|i should)\b", s, re.IGNORECASE):
        return current_speaker or "self"
    m = re.search(r"\b([A-Z][a-zA-Z]{1,30}) (?:will|'ll|is going to|can|needs to|should|to)\b", s)
    if m and m.group(1).lower() not in {"we", "they", "you", "i", "someone", "somebody", "everyone", "anyone", "nobody", "it", "that", "this", "which", "who"}:
        return m.group(1)
    if re.search(r"\bwe (?:will|'ll|are going to|can|need to|should)\b", s, re.IGNORECASE):
        return "team"
    return "unassigned"


def analyze(text):
    decisions = []
    actions = []
    questions = []
    risks = []
    pains = []
    quotes = []

    for speaker, utterance in parse_transcript(text):
        for sentence in split_sentences(utterance):
            if matches_any(sentence, DECISION_MARKERS):
                decisions.append({"speaker": speaker, "text": sentence})
            if matches_any(sentence, ACTION_MARKERS):
                actions.append({
                    "owner": guess_owner(sentence, speaker),
                    "due": extract_due_date(sentence),
                    "text": sentence,
                })
            if sentence.endswith("?"):
                questions.append({"speaker": speaker, "text": sentence})
            if not sentence.endswith("?") and matches_any(sentence, RISK_MARKERS):
                risks.append({"speaker": speaker, "text": sentence})
            if matches_any(sentence, PAIN_MARKERS):
                pains.append({"speaker": speaker, "text": sentence})
            if speaker and len(sentence.split()) > 12:
                quotes.append({"speaker": speaker, "text": sentence})

    # Dedupe items (same-text duplicates)
    def dedupe(items, key="text"):
        seen = set()
        out = []
        for item in items:
            t = item.get(key, "").lower().strip()
            if t and t not in seen:
                seen.add(t)
                out.append(item)
        return out

    return {
        "decisions": dedupe(decisions),
        "action_items": dedupe(actions),
        "open_questions": dedupe(questions),
        "risks": dedupe(risks),
        "pains": dedupe(pains),
        "quotes": dedupe(quotes)[:20],
    }



GENERIC_OWNERS = {"team", "self", "unassigned", ""}


def stats(text):
    turns = list(parse_transcript(text))
    labelled = [t for t in turns if t[0]]
    return {
        "lines": len(turns),
        "speaker_turns": len(labelled),
        "speakers": sorted({t[0] for t in labelled}),
        "words": len(text.split()),
    }


def find_issues(result):
    issues = []
    for a in result["action_items"]:
        owner = a["owner"]
        missing = []
        if owner.lower() in GENERIC_OWNERS:
            missing.append("owner")
        if not a["due"]:
            missing.append("due date")
        if not missing:
            continue
        base = a["text"].rstrip(".")
        named = owner if owner.lower() not in GENERIC_OWNERS else "<NAME>"
        issues.append({
            "rule": "action item needs " + " and ".join(missing)
                    + " (internal rule: owner + date or it does not exist)",
            "quote": a["text"],
            "owner_guess": owner,
            "fix": (f"Rewrite as: \"{named}: {base} by <DATE>.\"" if "owner" in missing and "due date" in missing
                    else (f"Name one owner: \"<NAME>: {base}.\"" if "owner" in missing
                          else f"Add a date: \"{base} by <DATE>.\"")),
        })
    return issues


def build_recap(result):
    lines = ["## Decisions"]
    lines += [f"- {d['text']}" for d in result["decisions"]] or ["- (none detected)"]
    lines += ["", "## Action items", "| Owner | Action | Due |", "|---|---|---|"]
    for a in result["action_items"]:
        lines.append(f"| {a['owner']} | {a['text']} | {a['due'] or 'TBD'} |")
    if not result["action_items"]:
        lines.append("| - | (none detected) | - |")
    lines += ["", "## Open questions"]
    lines += [f"- {q['text']}" for q in result["open_questions"]] or ["- (none detected)"]
    lines += ["", "## Risks"]
    lines += [f"- {r['text']}" for r in result["risks"]] or ["- (none detected)"]
    return "\n".join(lines)


def next_actions(result, issues):
    acts = []
    if issues:
        acts.append(f"Assign an owner and date to the {len(issues)} flagged action item(s) before sending the recap.")
    if result["open_questions"]:
        acts.append(f"Answer or assign the {len(result['open_questions'])} open question(s).")
    if result["risks"]:
        acts.append(f"Name a mitigation owner for the {len(result['risks'])} risk(s).")
    return acts[:3]


def render_human(result, st, issues, recap, acts):
    lines = [f"Read: {st['lines']} lines, {st['speaker_turns']} speaker turns, "
             f"{len(st['speakers'])} speakers ({', '.join(st['speakers'])}), {st['words']} words.",
             f"Found: {len(result['decisions'])} decisions, {len(result['action_items'])} action items, "
             f"{len(result['open_questions'])} questions, {len(result['risks'])} risks, "
             f"{len(result['pains'])} pains, {len(result['quotes'])} quotes (keyword heuristic; verify).", ""]
    if issues:
        lines.append("Findings")
        for i in issues:
            lines.append(f"  - \"{i['quote']}\"")
            lines.append(f"      rule: {i['rule']}")
            lines.append(f"      fix: {i['fix']}")
        lines.append("")
    for title, key in (("Pains", "pains"), ("Notable quotes", "quotes")):
        if result[key]:
            lines.append(f"## {title} ({len(result[key])})")
            lines += [f"  - ({x['speaker']}) {x['text']}" for x in result[key]]
            lines.append("")
    if acts:
        lines.append("Next actions")
        lines += [f"  {n}. {a}" for n, a in enumerate(acts, 1)]
        lines.append("")
    lines += ["Recap (paste-ready)", "", recap, ""]
    if issues:
        lines.append(f"FIX {len(issues)} issue(s)")
    elif result["action_items"]:
        lines.append("PASS: every action item has an owner and a due date")
    else:
        lines.append("NOTE: no action items were found, so nothing was checked (keyword heuristic; "
                     "indirect phrasing is missed). Read the transcript yourself before trusting this.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Extract decisions, actions, questions, risks from a transcript. "
                                     "Exit 0 clean, 1 action items lack owner/date, 2 unusable input.")
    parser.add_argument("transcript", nargs="?", help="Path to transcript text file (or use --input / '-' for stdin)")
    parser.add_argument("--input", help="Path to transcript (alternative to positional)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    path = args.input or args.transcript
    if not path:
        print("BLOCKED: no transcript given (pass a file path or '-' for stdin)")
        return 2
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"BLOCKED: cannot read transcript: {exc}")
        return 2

    st = stats(text)
    if st["speaker_turns"] == 0 or st["words"] < 5:
        print("BLOCKED: no 'Speaker: text' lines found; label each turn like 'Alice: I will send it by Friday.'")
        return 2

    result = analyze(text)
    issues = find_issues(result)
    recap = build_recap(result)
    acts = next_actions(result, issues)
    verdict = "FIX" if issues else ("PASS" if result["action_items"] else "NO_ACTIONS")
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": st, "findings": issues,
                          "extracted": result, "next_actions": acts, "recap_markdown": recap}, indent=2))
    else:
        print(render_human(result, st, issues, recap, acts))
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
