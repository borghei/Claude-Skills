#!/usr/bin/env python3
"""
Meeting Prep Briefer: render a one-page briefing from a structured JSON input and
check it for gaps (vague goal, attendees without a position, objections without a
response, missing fallback, over one page).

Usage:
    python3 meeting_prep_briefer.py meeting_input.json
    python3 meeting_prep_briefer.py meeting_input.json --format json

Exit codes: 0 briefing complete, 1 briefing rendered but has gaps, 2 unusable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path


def render_briefing(model):
    title = model.get("meeting_title") or "(no meeting_title given)"
    when = model.get("when", "")
    duration = model.get("duration_minutes", "")
    attendees = model.get("attendees", [])
    your_role = model.get("your_role", "")
    primary_goal = model.get("primary_goal", "")
    decisions_sought = model.get("decisions_sought", [])
    questions_to_ask = model.get("questions_to_ask", [])
    talking_points = model.get("talking_points", [])
    counter_arguments_to_anticipate = model.get("counter_arguments_to_anticipate", [])
    context = model.get("context", "")
    last_meeting_notes = model.get("last_meeting_notes", "")
    metrics_to_reference = model.get("metrics_to_reference", [])
    supporting_links = model.get("supporting_links", [])
    success_definition = model.get("success_definition", "")
    fallback_position = model.get("fallback_position", "")

    lines = []
    lines.append(f"# Briefing: {title}")
    lines.append("")
    if when or duration:
        meta = []
        if when:
            meta.append(f"**When:** {when}")
        if duration:
            meta.append(f"**Duration:** {duration} min")
        lines.append("  ·  ".join(meta))
        lines.append("")

    if your_role:
        lines.append(f"**Your role:** {your_role}")
        lines.append("")

    if primary_goal:
        lines.append("## Primary goal")
        lines.append(f"{primary_goal}")
        lines.append("")

    if attendees:
        lines.append("## Attendees")
        for a in attendees:
            if isinstance(a, dict):
                name = a.get("name", "")
                role = a.get("role", "")
                position = a.get("position_on_topic", "")
                line = f"- **{name}**" + (f" — {role}" if role else "")
                if position:
                    line += f" · _Position: {position}_"
                lines.append(line)
            else:
                lines.append(f"- {a}")
        lines.append("")

    if decisions_sought:
        lines.append("## Decisions needed")
        for d in decisions_sought:
            lines.append(f"- {d}")
        lines.append("")

    if questions_to_ask:
        lines.append("## Questions to ask")
        for q in questions_to_ask:
            lines.append(f"- {q}")
        lines.append("")

    if talking_points:
        lines.append("## Talking points")
        for tp in talking_points:
            lines.append(f"- {tp}")
        lines.append("")

    if counter_arguments_to_anticipate:
        lines.append("## Counter-arguments to anticipate")
        for ca in counter_arguments_to_anticipate:
            if isinstance(ca, dict):
                lines.append(f"- **They might say:** {ca.get('argument', '')}")
                lines.append(f"  - **Response:** {ca.get('response', '')}")
            else:
                lines.append(f"- {ca}")
        lines.append("")

    if metrics_to_reference:
        lines.append("## Metrics to reference")
        for m in metrics_to_reference:
            if isinstance(m, dict):
                lines.append(f"- **{m.get('name', '')}:** {m.get('value', '')}")
            else:
                lines.append(f"- {m}")
        lines.append("")

    if context:
        lines.append("## Context")
        lines.append(context)
        lines.append("")

    if last_meeting_notes:
        lines.append("## From last meeting")
        lines.append(last_meeting_notes)
        lines.append("")

    if supporting_links:
        lines.append("## Supporting links")
        for link in supporting_links:
            if isinstance(link, dict):
                lines.append(f"- [{link.get('title', '')}]({link.get('url', '')})")
            else:
                lines.append(f"- {link}")
        lines.append("")

    if success_definition or fallback_position:
        lines.append("## Outcomes")
        if success_definition:
            lines.append(f"**Success looks like:** {success_definition}")
        if fallback_position:
            lines.append(f"**Fallback position:** {fallback_position}")
        lines.append("")

    return "\n".join(lines).rstrip()

KNOWN_KEYS = {
    "meeting_title", "when", "duration_minutes", "attendees", "your_role", "primary_goal",
    "decisions_sought", "questions_to_ask", "talking_points", "counter_arguments_to_anticipate",
    "context", "last_meeting_notes", "metrics_to_reference", "supporting_links",
    "success_definition", "fallback_position",
}
# Internal heuristics, not external benchmarks.
MAX_LINES = 60        # a briefing longer than ~60 lines stops fitting one page
MIN_GOAL_WORDS = 5
VAGUE_GOAL = re.compile(r"^(discuss|talk about|catch up|sync|review|touch base|update)\b", re.I)


def _s(v):
    return v if isinstance(v, str) else ("" if v is None else str(v))


def check_briefing(model, rendered):
    """Return list of findings: dict(rule, quote, fix)."""
    f = []

    def add(rule, quote, fix):
        f.append({"rule": rule, "quote": quote, "fix": fix})

    goal = _s(model.get("primary_goal")).strip()
    if not goal:
        add("goal-missing", "(primary_goal absent)",
            'Add "primary_goal": one sentence naming the outcome you want, e.g. "Secure verbal commitment to renew by 30 June".')
    elif VAGUE_GOAL.match(goal) or len(goal.split()) < MIN_GOAL_WORDS:
        add("goal-vague", goal,
            f'Rewrite "{goal}" as an outcome you can check at the end ("Approve X", "Get a yes/no on Y by <date>"); '
            f"heuristic: at least {MIN_GOAL_WORDS} words and not starting with discuss/sync/review.")
    if not model.get("decisions_sought"):
        add("decisions-missing", "(decisions_sought empty)",
            'Add "decisions_sought" with at least one decision phrased as a yes/no or choice.')
    atts = model.get("attendees") or []
    if not atts:
        add("attendees-missing", "(attendees empty)", 'Add "attendees" as {"name","role","position_on_topic"} objects.')
    for a in atts:
        if isinstance(a, dict):
            nm = _s(a.get("name")).strip()
            if not nm:
                add("attendee-no-name", json.dumps(a)[:80], 'Give the attendee a "name".')
            elif not _s(a.get("position_on_topic")).strip():
                add("attendee-no-position", nm,
                    f'Add "position_on_topic" for {nm}: for, against or neutral, and why.')
        else:
            add("attendee-plain-string", _s(a),
                f'Replace "{_s(a)}" with {{"name": "{_s(a)}", "role": "...", "position_on_topic": "..."}}.')
    for ca in model.get("counter_arguments_to_anticipate") or []:
        if not isinstance(ca, dict) or not _s(ca.get("response")).strip():
            q = _s(ca.get("argument")) if isinstance(ca, dict) else _s(ca)
            add("objection-no-response", q,
                f'Add a "response" to the objection "{q}" as {{"argument": ..., "response": ...}}.')
    if not model.get("questions_to_ask"):
        add("questions-missing", "(questions_to_ask empty)", 'Add at least one open question you need answered.')
    if not _s(model.get("success_definition")).strip():
        add("success-missing", "(success_definition absent)", 'Add "success_definition": what the best acceptable result looks like.')
    if not _s(model.get("fallback_position")).strip():
        add("fallback-missing", "(fallback_position absent)", 'Add "fallback_position": what you accept if the goal fails.')
    for m in model.get("metrics_to_reference") or []:
        if isinstance(m, dict) and not _s(m.get("value")).strip():
            add("metric-no-value", _s(m.get("name")), f'Add a "value" for metric "{_s(m.get("name"))}" or remove it.')
    for l in model.get("supporting_links") or []:
        url = _s(l.get("url")) if isinstance(l, dict) else _s(l)
        if not re.match(r"https?://", url.strip()):
            add("link-not-url", url or "(empty)", f'Use a full http(s) URL instead of "{url}".')
    n = len(rendered.splitlines())
    if n > MAX_LINES:
        add("over-one-page", f"{n} lines rendered", f"Cut to {MAX_LINES} lines or fewer (heuristic for one page): trim talking_points and context first.")
    return f


def next_actions(findings):
    order = ["goal-missing", "goal-vague", "decisions-missing", "attendees-missing", "attendee-no-position",
             "objection-no-response", "fallback-missing", "success-missing", "questions-missing"]
    ranked = sorted(findings, key=lambda x: order.index(x["rule"]) if x["rule"] in order else len(order))
    out = []
    for x in ranked:
        if x["fix"] not in out:
            out.append(x["fix"])
    return out[:3]


def fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    return 2


def main():
    parser = argparse.ArgumentParser(description="Render a one-page meeting briefing from a JSON input and check it for gaps.")
    parser.add_argument("input", nargs="?", help="Path to meeting input JSON (or use --input)")
    parser.add_argument("--input", dest="input_opt", help="Path to meeting input JSON")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    src = args.input_opt or args.input
    if not src:
        return fail("no input file given")
    path = Path(src)
    if not path.is_file():
        return fail(f"file not found: {path}")
    try:
        model = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        return fail(f"cannot read {path} as JSON: {exc}")
    if not isinstance(model, dict):
        return fail("top level must be a JSON object with meeting fields")
    list_fields = ("attendees", "decisions_sought", "questions_to_ask", "talking_points",
                   "counter_arguments_to_anticipate", "metrics_to_reference", "supporting_links")
    bad = [k for k in list_fields if model.get(k) is not None and not isinstance(model.get(k), list)]
    if bad:
        return fail(f"field(s) must be a JSON list: {', '.join(bad)}")
    str_fields = ("meeting_title", "when", "your_role", "primary_goal", "context", "last_meeting_notes",
                  "success_definition", "fallback_position")
    bad = [k for k in str_fields if model.get(k) is not None and not isinstance(model.get(k), (str, int, float))]
    if bad:
        return fail(f"field(s) must be text: {', '.join(bad)}")
    known = sorted(k for k in model if k in KNOWN_KEYS)
    if not known:
        return fail("no recognised meeting fields (expected e.g. meeting_title, primary_goal, attendees)")
    unknown = sorted(k for k in model if k not in KNOWN_KEYS and not k.startswith("_"))

    briefing = render_briefing(model)
    findings = check_briefing(model, briefing)
    actions = next_actions(findings)
    verdict = "PASS: briefing complete" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"

    if fmt == "json":
        print(json.dumps({
            "verdict": verdict, "read": {"fields_parsed": known, "fields_ignored": unknown},
            "briefing_markdown": briefing, "findings": findings, "next_actions": actions,
        }, indent=2))
    else:
        print(briefing)
        print("\n---")
        print(f"Read {len(known)} fields" + (f"; ignored unknown: {', '.join(unknown)}" if unknown else ""))
        for x in findings:
            print(f"- [{x['rule']}] \"{x['quote']}\" -> {x['fix']}")
        if actions:
            print("Next actions:")
            for i, a in enumerate(actions, 1):
                print(f"  {i}. {a}")
        print(verdict)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
