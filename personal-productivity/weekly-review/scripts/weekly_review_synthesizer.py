#!/usr/bin/env python3
"""Weekly Review Synthesizer: check a hand-filled weekly input and render the review.

Reads a JSON file (or stdin with "-"), reports what it parsed, flags gaps that make
the review unusable next Monday (no priorities, blockers without a mitigation,
at-risk OKRs with no matching priority, ...), and renders a paste-ready markdown
review.

Usage:
    python3 weekly_review_synthesizer.py input.json
    python3 weekly_review_synthesizer.py input.json --format json

Exit codes: 0 review is complete, 1 review rendered but has findings,
2 unusable input (missing, empty, not JSON, wrong shape).
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

KNOWN = ["week_of", "energy_level_1_to_10", "wins", "learnings", "blockers_or_risks",
         "okr_progress", "next_week_priorities", "open_loops_to_close",
         "things_to_decline", "journal_note"]
RISK_WORDS = ("risk", "off track", "off-track", "behind", "slip", "stall", "blocked", "miss")
STOP = {"with", "that", "this", "from", "have", "will", "into", "next", "week", "than",
        "more", "over", "your", "their", "about", "reach", "lift", "improve", "end"}
MAX_PRIORITIES = 3  # heuristic from references/weekly_review_methodology.md


class Unusable(Exception):
    pass


def words(text):
    return {w for w in re.findall(r"[a-z0-9]{4,}", str(text).lower()) if w not in STOP}


def as_list(model, key):
    v = model.get(key)
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def analyse(model):
    f = []  # (rule, quote, fix)

    def add(rule, quote, fix):
        f.append({"rule": rule, "quote": quote, "fix": fix})

    wk = model.get("week_of")
    if wk is None or wk == "":
        add("week_of missing", "(absent)", 'Add "week_of": "YYYY-MM-DD" with the Monday of the review week.')
    else:
        try:
            date.fromisoformat(str(wk))
        except ValueError:
            add("week_of not a date", str(wk), f'Replace "{wk}" with an ISO date such as "2026-05-04".')

    if "energy_level_1_to_10" in model:
        e = model["energy_level_1_to_10"]
        if isinstance(e, bool) or not isinstance(e, (int, float)) or not 1 <= e <= 10:
            add("energy outside 1-10", str(e), 'Set "energy_level_1_to_10" to a whole number from 1 to 10.')

    wins, learnings = as_list(model, "wins"), as_list(model, "learnings")
    if not wins:
        add("no wins", "wins: []", "Add 3-5 concrete wins, each with a number or a named outcome.")
    if not learnings:
        add("no learnings", "learnings: []", "Add 1-3 learnings: what surprised you or what you got wrong.")

    prios = as_list(model, "next_week_priorities")
    if not prios:
        add("no next-week priorities", "next_week_priorities: []",
            "Add the top 1-3 commitments the week must end on, each starting with a verb.")
    if len(prios) > MAX_PRIORITIES:
        add(f"more than {MAX_PRIORITIES} priorities (heuristic)", f"{len(prios)} priorities listed",
            f"Keep the top {MAX_PRIORITIES}; move the rest to open_loops_to_close: {json.dumps(str(prios[MAX_PRIORITIES])[:60])} and later.")
    for p in prios:
        if len(str(p).split()) < 3:
            add("priority too vague (under 3 words)", str(p),
                f'Rewrite "{p}" as a verb + object + done-condition, e.g. "Send the Q3 budget draft to finance by Wed".')

    for b in as_list(model, "blockers_or_risks"):
        if isinstance(b, dict):
            name = str(b.get("item", "")) or "(blocker without item)"
            if not str(b.get("mitigation", "")).strip():
                add("blocker has no mitigation", name, f'Add "mitigation" for "{name}": one action and a date.')
            if not str(b.get("owner", "")).strip():
                add("blocker has no owner", name, f'Add "owner" for "{name}" (a person, or "self").')
        else:
            add("blocker is a bare string (no owner or mitigation)", str(b),
                f'Make it {{"item": {json.dumps(str(b))}, "owner": "...", "mitigation": "..."}}.')

    covered = set()
    for p in prios:
        covered |= words(p)
    for b in as_list(model, "blockers_or_risks"):
        covered |= words(b.get("mitigation", "") if isinstance(b, dict) else "")
    for o in as_list(model, "okr_progress"):
        if not isinstance(o, dict):
            add("OKR entry is a bare string", str(o),
                'Make it {"objective": "...", "key_result": "...", "progress": "x of y", "status": "on track|at risk"}.')
            continue
        name = str(o.get("key_result") or o.get("objective") or "(unnamed OKR)")
        if not str(o.get("progress", "")).strip():
            add("OKR has no progress figure", name, f'Add "progress" as current vs target for "{name}".')
        status = str(o.get("status", "")).strip()
        if not status:
            add("OKR has no status", name, f'Add "status" ("on track" or "at risk") for "{name}".')
        if any(w in status.lower() for w in RISK_WORDS):
            toks = words(o.get("key_result", "")) | words(o.get("objective", ""))
            if toks and not (toks & covered):
                add("at-risk OKR has no matching priority or mitigation", f"{name} ({status})",
                    f'Add a next_week_priorities item that moves "{name}", or accept the miss and say so in journal_note.')
    return f


def render(model):
    lines = [f"# Weekly Review - week of {model.get('week_of', '[YYYY-MM-DD]')}"]
    if model.get("energy_level_1_to_10") not in (None, ""):
        lines.append(f"_Energy this week (1-10): {model['energy_level_1_to_10']}_")
    lines.append("")

    def bullets(title, key, numbered=False):
        items = as_list(model, key)
        if not items:
            return
        lines.append(f"## {title} ({len(items)})")
        for i, x in enumerate(items, 1):
            lines.append(f"{i}. {x}" if numbered else f"- {x}")
        lines.append("")

    bullets("Wins", "wins")
    bullets("Learnings", "learnings")
    bl = as_list(model, "blockers_or_risks")
    if bl:
        lines.append(f"## Blockers / risks for next week ({len(bl)})")
        for b in bl:
            if isinstance(b, dict):
                lines.append(f"- **{b.get('item', '')}**; owner: {b.get('owner') or 'MISSING'}; mitigation: {b.get('mitigation') or 'MISSING'}")
            else:
                lines.append(f"- {b}")
        lines.append("")
    ok = as_list(model, "okr_progress")
    if ok:
        lines.append("## OKR / goal progress")
        for o in ok:
            if isinstance(o, dict):
                st = f" ({o['status']})" if o.get("status") else ""
                lines.append(f"- **{o.get('objective', '')}**; KR: {o.get('key_result', '')}; progress: {o.get('progress') or 'MISSING'}{st}")
            else:
                lines.append(f"- {o}")
        lines.append("")
    bullets("Next-week priorities", "next_week_priorities", numbered=True)
    bullets("Open loops to close", "open_loops_to_close")
    bullets("Things to actively decline", "things_to_decline")
    if str(model.get("journal_note", "")).strip():
        lines += ["## Journal note", str(model["journal_note"]), ""]
    lines += ["## Self-coach prompts (answer briefly)",
              "- What did I avoid this week that I shouldn't have?",
              "- What am I telling myself I'm too busy for that I'm actually just avoiding?",
              "- What would I do differently if I started this week over?",
              "- What is the single most important thing for next week?"]
    return "\n".join(lines)


def load(src):
    try:
        raw = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"cannot read {src}: {exc}")
    if not raw.strip():
        raise Unusable(f"{src} is empty")
    try:
        model = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise Unusable(f"{src} is not valid JSON: {exc}")
    if not isinstance(model, dict):
        raise Unusable("top level must be a JSON object with keys like wins, next_week_priorities")
    if not any(k in model for k in KNOWN) or not any(model.get(k) not in (None, "", [], {}) for k in KNOWN):
        raise Unusable("no weekly-review fields found (expected: " + ", ".join(KNOWN[:5]) + ", ...)")
    return model


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a weekly-review input and render the review.")
    ap.add_argument("input", help='path to the input JSON, or "-" for stdin')
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args(argv)
    fmt = "json" if args.json else args.format
    try:
        model = load(args.input)
    except Unusable as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    findings = analyse(model)
    read = {k: (len(v) if isinstance(v, list) else 1) for k, v in model.items() if k in KNOWN and v not in (None, "", [])}
    ignored = sorted(k for k in model if k not in KNOWN and not k.startswith("_"))
    # ranked: missing priorities and at-risk OKRs first, then the rest in order found
    rank = lambda x: (0 if "priorit" in x["rule"] or "at-risk" in x["rule"] else 1)
    ranked = sorted(findings, key=rank)
    actions = [x["fix"] for x in ranked[:3]]
    verdict = "PASS: review is complete" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    review = render(model)

    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": read, "ignored_keys": ignored,
                          "findings": findings, "next_actions": actions, "review_markdown": review}, indent=2))
    else:
        print(f"Read: " + ", ".join(f"{k}={v}" for k, v in read.items()))
        if ignored:
            print("Ignored unknown keys: " + ", ".join(ignored))
        print(f"\n{verdict}")
        for i, x in enumerate(findings, 1):
            print(f"{i}. [{x['rule']}] {x['quote']}\n   fix: {x['fix']}")
        if actions:
            print("\nNext actions:")
            for i, a in enumerate(actions, 1):
                print(f"{i}. {a}")
        print("\n---\n" + review)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
