#!/usr/bin/env python3
"""
Email Sequence Mapper

Reads a sequence definition (before launch) and checks it: timing gaps,
branches that point at emails that do not exist, missing exit conditions,
and each subject line. Prints the flow map and a paste-ready markdown table.

Input JSON:
{
  "name": "Acme welcome", "type": "welcome",            # welcome|nurture|re_engagement|trial_expiration|post_purchase
  "trigger": "New signup", "goal": "Connect a data source",
  "emails": [{"position": 1, "day": 0, "subject": "...", "purpose": "..."}],
  "branches": [{"after_email": 2, "condition": "...", "action": "skip to email 4"}],
  "exit_conditions": ["Converts to paid", "Unsubscribes"]
}
Merge tags such as {{first_name}} are allowed here (they render at send time);
template placeholders such as [Product] are not.

Usage:
    python3 sequence_mapper.py sequence.json
    python3 sequence_mapper.py sequence.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # keep the skill folder free of __pycache__
sys.path.insert(0, str(Path(__file__).resolve().parent))
from subject_line_scorer import check_subject  # noqa: E402

HEURISTIC = "internal heuristic"
# Heuristic spacing and length per type (days between consecutive emails; email count range).
TYPE_RULES = {
    "welcome":          {"max_gap": 4,  "count": (4, 7)},
    "nurture":          {"max_gap": 10, "count": (4, 8)},
    "re_engagement":    {"max_gap": 7,  "count": (2, 4)},
    "trial_expiration": {"max_gap": 4,  "count": (3, 5)},
    "post_purchase":    {"max_gap": 10, "count": (3, 6)},
}
CONVERT_RE = re.compile(r"convert|purchas|paid|upgrad|buy|bought|book|activat|reach(?:es)? goal|trial start|demo", re.IGNORECASE)
UNSUB_RE = re.compile(r"unsubscrib|opt.?out|removal|remove", re.IGNORECASE)
EMAIL_REF_RE = re.compile(r"email\s*#?\s*(\d+)", re.IGNORECASE)


class InputError(Exception):
    pass


def load(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON (line {e.lineno})")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e.__class__.__name__}")
    if not isinstance(data, dict) or not isinstance(data.get("emails"), list) or not data["emails"]:
        raise InputError(f"{path} needs an object with a non-empty \"emails\" list")
    for i, e in enumerate(data["emails"], 1):
        if not isinstance(e, dict):
            raise InputError(f"emails[{i}] is not an object")
        if e.get("day") is not None and (isinstance(e["day"], bool) or not isinstance(e["day"], (int, float))):
            raise InputError(f"emails[{i}].day must be a number, got {e['day']!r}")
    for k in ("branches", "exit_conditions"):
        if data.get(k) is not None and not isinstance(data[k], list):
            raise InputError(f"\"{k}\" must be a list")
    return data


def analyze(data: dict) -> dict:
    emails = data["emails"]
    seq_type = data.get("type") or data.get("sequence_type")
    rules = TYPE_RULES.get(seq_type)
    branches = data.get("branches") or []
    exits = [str(x) for x in (data.get("exit_conditions") or [])]
    positions = [e.get("position", i) for i, e in enumerate(emails, 1)]
    findings = []

    def add(rule, where, quote, threshold, source, fix):
        findings.append({"rule": rule, "where": where, "quote": quote, "threshold": threshold,
                         "source": source, "fix": fix})

    # header fields
    for field, example in (("trigger", "New signup (account created)"), ("goal", "Connects a data source within 7 days")):
        if not str(data.get(field) or "").strip():
            add(f"missing-{field}", "sequence", f"{field}: missing", f"a {field} is required", "design rule",
                f"Add \"{field}\": \"{example}\" (your own wording).")
    if not seq_type:
        add("missing-type", "sequence", "type: missing", "one of " + ", ".join(TYPE_RULES), "design rule",
            "Add \"type\" so spacing and length can be checked, e.g. \"type\": \"welcome\".")
    elif not rules:
        add("unknown-type", "sequence", f"type: {seq_type}", "one of " + ", ".join(TYPE_RULES), "design rule",
            "Use one of the listed types; spacing and length were not checked.")

    # duplicate positions
    dupes = sorted({p for p in positions if positions.count(p) > 1})
    if dupes:
        add("duplicate-position", "emails", f"positions used twice: {dupes}", "unique positions", "design rule",
            f"Renumber the emails 1..{len(emails)} in send order.")

    # timing
    days = [(p, e.get("day")) for p, e in zip(positions, emails)]
    for p, d in days:
        if d is None:
            add("missing-day", f"email {p}", f"Email {p}: day missing", "every email needs a send day",
                "design rule", f"Add \"day\" to Email {p} (days after the trigger).")
    timed = [(p, d) for p, d in days if d is not None]
    for (p1, d1), (p2, d2) in zip(timed, timed[1:]):
        gap = d2 - d1
        if gap < 0:
            add("out-of-order", f"email {p2}", f"Email {p2} on Day {d2} comes after Email {p1} on Day {d1}",
                "days rise with position", "design rule",
                f"Swap the positions of Email {p1} and Email {p2}, or move Email {p2} to Day {d1 + 1}.")
        elif gap == 0:
            add("same-day", f"email {p2}", f"Emails {p1} and {p2} both on Day {d1}",
                "at least one day apart", HEURISTIC, f"Move Email {p2} to Day {d1 + 1}.")
        elif rules and gap > rules["max_gap"]:
            add("long-gap", f"email {p2}", f"{gap}-day gap between Email {p1} (Day {d1}) and Email {p2} (Day {d2})",
                f"<= {rules['max_gap']} days for {seq_type}", HEURISTIC,
                f"Move Email {p2} to Day {d1 + rules['max_gap']}, or add an email in between.")

    if rules:
        lo, hi = rules["count"]
        if not lo <= len(emails) <= hi:
            add("length", "sequence", f"{len(emails)} emails", f"{lo}-{hi} emails for {seq_type}", HEURISTIC,
                (f"Cut to {hi}: merge the two emails with the closest purpose." if len(emails) > hi else
                 f"Add {lo - len(emails)} email(s); most conversions in a {seq_type} sequence come after the first send."))

    # branches
    for i, b in enumerate(branches, 1):
        if not isinstance(b, dict):
            add("bad-branch", f"branch {i}", repr(b), "an object with after_email, condition, action",
                "design rule", "Rewrite as {\"after_email\": 2, \"condition\": \"...\", \"action\": \"...\"}.")
            continue
        after = b.get("after_email")
        if after not in positions:
            add("dangling-branch", f"branch {i}", f"after_email: {after!r}", f"one of {positions}", "design rule",
                f"Point the branch at an existing email (1..{max(positions) if positions else 1}) or delete it.")
        for ref in EMAIL_REF_RE.findall(str(b.get("action", ""))):
            if int(ref) not in positions:
                add("dangling-branch", f"branch {i}", f"action: \"{b.get('action')}\"",
                    f"referenced emails must exist ({positions})", "design rule",
                    f"Change \"email {ref}\" to an existing email or add Email {ref}.")
        for k in ("condition", "action"):
            if not str(b.get(k) or "").strip():
                add("incomplete-branch", f"branch {i}", f"{k}: missing", "condition and action required",
                    "design rule", f"Add \"{k}\" to branch {i} (e.g. condition \"completed setup\", "
                    "action \"skip to email 4\").")

    # exits
    goal = str(data.get("goal") or "the goal")
    if not any(CONVERT_RE.search(x) for x in exits):
        add("no-conversion-exit", "exit_conditions", f"exit_conditions: {exits or 'none'}",
            "people who reach the goal must leave", "design rule",
            f"Add \"Reaches goal: {goal}\" so converted users stop getting sales emails.")
    if not any(UNSUB_RE.search(x) for x in exits):
        add("no-unsubscribe-exit", "exit_conditions", f"exit_conditions: {exits or 'none'}",
            "unsubscribes must exit", "CAN-SPAM Act, 15 U.S.C. 7704(a)(4), 2003",
            "Add \"Unsubscribes\" as an exit and honour it across every sequence.")

    # subjects
    for p, e in zip(positions, emails):
        subj = str(e.get("subject") or "").strip()
        if not subj:
            add("missing-subject", f"email {p}", f"Email {p}: subject missing", "every email needs a subject",
                "design rule", f"Write Email {p}'s subject; run subject_line_scorer.py on it.")
            continue
        res = check_subject(subj, allow_send_time_tags=True)
        for f in res["findings"]:
            fix = f["fix"] + (f" Suggested: \"{res['suggested_subject']}\"" if res["suggested_subject"] else "")
            add(f"subject-{f['rule']}", f"email {p}", f"Email {p} subject \"{subj}\": {f['quote']}",
                f["threshold"], f["source"], fix)

    rank = {"dangling-branch": 0, "no-unsubscribe-exit": 1, "no-conversion-exit": 2, "out-of-order": 3}
    findings.sort(key=lambda f: (rank.get(f["rule"], 5 if f["rule"].startswith("subject-") else 4)))

    flow = []
    for p, e in zip(positions, emails):
        flow.append(f"[Email {p}] Day {e.get('day', '?')}: {e.get('subject', '(no subject)')}")
        for b in branches:
            if isinstance(b, dict) and b.get("after_email") == p:
                flow.append(f"    IF {b.get('condition', '?')} -> {b.get('action', '?')}")
    for x in exits:
        flow.append(f"EXIT: {x}")

    return {
        "verdict": "PASS" if not findings else "FIX",
        "name": data.get("name", "(unnamed)"),
        "type": seq_type or "missing",
        "trigger": data.get("trigger"),
        "goal": data.get("goal"),
        "read": {"emails": len(emails), "branches": len(branches), "exit_conditions": len(exits),
                 "span_days": (max(d for _, d in timed) - min(d for _, d in timed)) if timed else None},
        "flow_map": flow,
        "table": [{"position": p, "day": e.get("day"), "subject": e.get("subject"), "purpose": e.get("purpose")}
                  for p, e in zip(positions, emails)],
        "findings": findings,
        "next_actions": [f"{f['where']}: {f['fix']}" for f in findings[:3]],
    }


def render_text(res: dict, path: str) -> str:
    n = len(res["findings"])
    r = res["read"]
    out = ["PASS" if not n else f"FIX {n} issue{'s' if n != 1 else ''}"]
    out.append(f"Read {path}: {r['emails']} emails, {r['branches']} branches, {r['exit_conditions']} exit "
               f"conditions, span {r['span_days'] if r['span_days'] is not None else 'unknown'} days")
    out.append(f"Sequence: {res['name']} | type: {res['type']} | trigger: {res['trigger'] or 'missing'} "
               f"| goal: {res['goal'] or 'missing'}")
    out.append("")
    out.append("Flow:")
    out.extend(f"  {line}" for line in res["flow_map"])
    out.append("")
    out.append("| # | Day | Subject | Purpose |")
    out.append("|---|-----|---------|---------|")
    for t in res["table"]:
        out.append(f"| {t['position']} | {t['day'] if t['day'] is not None else 'missing'} | "
                   f"{t['subject'] or 'missing'} | {t['purpose'] or ''} |")
    if n:
        out.append("")
        out.append("Findings:")
        for i, f in enumerate(res["findings"], 1):
            out.append(f"  {i}. [{f['rule']}] {f['quote']} (rule: {f['threshold']}; {f['source']})")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
        out.append("Next actions:")
        out.extend(f"  - {a}" for a in res["next_actions"])
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="Map and check an email sequence definition before launch.")
    parser.add_argument("file", help="sequence definition JSON (see module docstring for the shape)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    try:
        res = analyze(load(args.file))
    except InputError as e:
        print(json.dumps({"verdict": "BLOCKED", "error": str(e)}) if fmt == "json" else f"BLOCKED: {e}")
        return 2
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res, args.file))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
