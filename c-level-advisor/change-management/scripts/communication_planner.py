#!/usr/bin/env python3
"""Change Communication Planner - dated, audience-sequenced plan plus a message draft.

Requires a go-live date (--date or "go_live_date" in the input file); nothing is assumed.
Sequencing templates are internal heuristics (see SKILL.md). The message draft is built from
the "message" fields you supply; any field left out is a finding, not filler text.

Exit codes: 0 plan complete, 1 findings (missing message fields, past-due steps, Friday
announcement), 2 unusable input.
"""
import argparse
import json
from datetime import date, datetime, timedelta

from _common import InputError, load_json, run

# (label, offset in days from go-live or None when open-ended, audience, channel, content)
TEMPLATES = {
    "process": [
        ("T-2 weeks", -14, "Leadership team", "In-person meeting", "Full context briefing"),
        ("T-1 week", -7, "Team leads", "Small group meeting", "Heads-up with their role in rollout"),
        ("T-0 (go-live)", 0, "All affected employees", "Email + all-hands", "Announcement with FAQ"),
        ("T+1 week", 7, "All affected employees", "FAQ document + chat channel", "FAQ published, Q&A channel open"),
        ("T+4 weeks", 28, "All affected employees", "Team meeting", "Adoption check + public wins"),
        ("T+8 weeks", 56, "All employees", "Email", "Old system deprecated notice"),
    ],
    "org": [
        ("T-1 week", -7, "Most affected individuals", "1:1 with manager", "Personal impact conversation"),
        ("T-0", 0, "All affected employees", "Synchronous meeting (in-person preferred)", "WHY announcement with Q&A"),
        ("T+1 day", 1, "Directly affected", "Manager 1:1s", "Individual impact and support"),
        ("T+1 week", 7, "All employees", "Written FAQ", "Honest FAQ, including what you cannot share yet"),
        ("T+2 weeks", 14, "New structure", "Team meetings", "New structure operating (first of 2-4 weeks)"),
        ("T+2 months", 60, "All affected", "Retrospective", "First retrospective"),
        ("T+3 months", 90, "All", "HR check-ins", "Regular health check-ins (3-6 months)"),
    ],
    "strategy": [
        ("T-2 weeks", -14, "Leadership team", "Off-site or meeting", "Full alignment, everyone on the same page"),
        ("T-0", 0, "All employees", "All-hands (employees before press)", "Internal announcement"),
        ("T+1 week", 7, "Each team", "Team-level meetings", "'What does this mean for us' conversations"),
        ("T+2 weeks", 14, "All employees", "CEO update", "Resource reallocation announced"),
        ("T+1 month", 30, "All employees", "Company update", "First milestone of the new direction visible"),
        ("T+ongoing", None, "All employees", "Regular updates", "Progress on the new direction"),
    ],
    "culture": [
        ("T-8 weeks", -56, "Representative sample", "Workshops", "Input gathering on culture change"),
        ("T-4 weeks", -28, "Leadership team", "Workshop", "Define observable behaviors"),
        ("T-0", 0, "All employees", "Story-based all-hands", "Story-based announcement"),
        ("T+2 weeks", 14, "All employees", "Written + examples", "Behavioral anchors published"),
        ("T+1 month", 30, "Leadership team", "Visible modeling", "Leaders visibly model the new behavior"),
        ("T+ongoing", None, "All employees", "Recognition", "Public recognition of new behaviors; add to the next performance review"),
    ],
}
MESSAGE_FIELDS = [
    ("what_changing", "WHAT IS CHANGING", "1-2 direct sentences naming the change"),
    ("why_changing", "WHY IT IS CHANGING", "the honest business reason with one number or event"),
    ("impact", "WHAT THIS MEANS FOR YOU", "practical impact on this audience"),
    ("not_changing", "WHAT IS NOT CHANGING", "the stability anchors"),
    ("timeline", "TIMELINE", "specific dates for each milestone, not 'soon'"),
    ("questions_channel", "HOW TO ASK QUESTIONS", "a named person, channel and office-hours time"),
    ("next_step", "WHAT HAPPENS NEXT", "the first concrete step and its date"),
]


def parse_date(s, field):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise InputError(f"{field} must be a date as YYYY-MM-DD, got {s!r}")


def plan(data, today):
    ctype = data.get("change_type", "process")
    if ctype not in TEMPLATES:
        raise InputError(f"change_type must be one of {', '.join(TEMPLATES)}, got {ctype!r}")
    if not data.get("go_live_date"):
        raise InputError("go_live_date is required (YYYY-MM-DD); it is never guessed")
    go = parse_date(data["go_live_date"], "go_live_date")
    msg = data.get("message", {})
    if not isinstance(msg, dict):
        raise InputError("message must be an object")
    phases, findings = [], []
    for label, off, aud, ch, content in TEMPLATES[ctype]:
        d = go + timedelta(days=off) if off is not None else None
        past = d is not None and d < today
        phases.append({"timing": label, "date": d.isoformat() if d else None, "audience": aud, "channel": ch,
                       "content": content, "past_due": past})
        if past:
            findings.append({"rule": "step-past-due", "quote": f"{label} ({d.isoformat()}): {aud} via {ch}",
                             "threshold": f"date is before {today.isoformat()}",
                             "fix": f"Do this step now, or move go_live_date to {(today + timedelta(days=abs(off) + 1)).isoformat()} or later so the lead time holds"})
    if go.weekday() == 4:
        findings.append({"rule": "friday-announcement", "quote": f"go-live {go.isoformat()} is a Friday",
                         "threshold": "announcement on Friday leaves two days without a manager (heuristic)",
                         "fix": f"Move go-live to {(go + timedelta(days=3)).isoformat()} (Monday) or announce Tuesday-Thursday"})
    lines = [f"COMMUNICATION: {data.get('change_name', 'unnamed change')}"]
    for i, (key, head, hint) in enumerate(MESSAGE_FIELDS, 1):
        val = str(msg.get(key, "")).strip()
        if not val:
            findings.append({"rule": "message-field-missing", "quote": f"message.{key} is empty", "threshold": "all 7 sections required",
                             "fix": f"Add message.{key}: {hint}"})
            val = f"[MISSING: {hint}]"
        lines += ["", f"{i}. {head}", f"   {val}"]
    t = str(msg.get("timeline", ""))
    if t.strip() and not any(ch.isdigit() for ch in t):
        findings.append({"rule": "timeline-vague", "quote": f"message.timeline = {t!r}", "threshold": "must contain a date",
                         "fix": f"Rewrite with dates, e.g. 'Go-live {go.isoformat()}; FAQ published {(go + timedelta(days=7)).isoformat()}'"})
    return {"change_name": data.get("change_name", ""), "change_type": ctype, "go_live_date": go.isoformat(),
            "as_of": today.isoformat(), "read": {"phases": len(phases), "message_fields_given": sum(1 for k, _, _ in MESSAGE_FIELDS if str(msg.get(k, "")).strip())},
            "phases": phases, "message_draft": "\n".join(lines), "findings": findings,
            "next_actions": [f["fix"] for f in findings[:3]],
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def to_text(r):
    L = [f"COMMUNICATION PLAN: {r['change_name'] or 'unnamed'} ({r['change_type']}, go-live {r['go_live_date']}, as of {r['as_of']})",
         f"Read: {r['read']['phases']} sequence steps, {r['read']['message_fields_given']}/7 message fields given", ""]
    for p in r["phases"]:
        L.append(f"{p['timing']:<14}{p['date'] or 'ongoing':<12}{p['audience']} | {p['channel']}" + ("  [PAST DUE]" if p["past_due"] else ""))
        L.append(f"{'':<26}{p['content']}")
    L += ["", "MESSAGE DRAFT:", "-" * 40, r["message_draft"], "-" * 40]
    if r["findings"]:
        L += ["", "FINDINGS:"] + [f"  - [{f['rule']}] {f['quote']} ({f['threshold']})\n      fix: {f['fix']}" for f in r["findings"]]
        L += ["", "NEXT ACTIONS:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Generate a dated change communication plan")
    ap.add_argument("--input", "-i", help="JSON file with change_name, change_type, go_live_date, message{} ('-' for stdin)")
    ap.add_argument("--type", choices=list(TEMPLATES), help="change type (overrides file)")
    ap.add_argument("--name", help="change name (overrides file)")
    ap.add_argument("--date", help="go-live date YYYY-MM-DD (overrides file)")
    ap.add_argument("--today", help="reference date YYYY-MM-DD for past-due checks (default: today)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    if a.input:
        data = load_json(a.input)
    elif a.date:
        data = {}
    else:
        raise InputError("no input: pass --input FILE.json or --date YYYY-MM-DD")
    for k, v in (("change_type", a.type), ("change_name", a.name), ("go_live_date", a.date)):
        if v:
            data[k] = v
    today = parse_date(a.today, "--today") if a.today else date.today()
    r = plan(data, today)
    print(json.dumps(r, indent=2) if a.json or a.format == "json" else to_text(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    run(main)
