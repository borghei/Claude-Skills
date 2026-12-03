#!/usr/bin/env python3
"""Route each pending communication to sync, async or a written decision record.

Reads a JSON list of pending messages. Every message needs five routing facts
(reversibility, stakeholders, needs_decision, urgency_hours, context_shared); a message missing
any of them is reported as UNROUTED instead of being given a default. Optional facts:
emotional_load, personal, timezones_spanned.

Usage:
    python3 channel_router.py assets/sample_messages.json
    python3 channel_router.py --input assets/sample_messages.json --format json
    python3 channel_router.py --input pending.json --core-overlap-hours 2

Exit codes: 0 healthy mix and every message routed, 1 findings (sync-heavy mix or unrouted
messages), 2 unusable input (missing file, invalid JSON, wrong shape, bad field values).
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CHANNELS = {
    "written_decision": "Written decision record (doc + named approver + comment deadline)",
    "async_thread": "Async thread (Slack/Teams channel or issue comment)",
    "sync_meeting": "Live meeting (agenda + pre-read + notes)",
    "sync_1on1": "Live 1:1 or small private call",
    "broadcast": "One-way broadcast (email, all-hands, changelog)",
}
REQUIRED = ["reversibility", "stakeholders", "needs_decision", "urgency_hours", "context_shared"]
ENUMS = {"reversibility": {"one_way", "two_way"}, "context_shared": {"low", "medium", "high"},
         "emotional_load": {"low", "medium", "high"}}
# Heuristics (internal to this skill, not published benchmarks):
ASYNC_ROUND_TRIP_HOURS = 18   # one async question-and-answer across timezones
SYNC_SHARE_LIMIT_PCT = 34.0   # above this the mix is calendar-heavy
MIN_OVERLAP_HOURS = 2.0       # below this, cross-timezone urgent items cannot be settled async


def _die(msg: str) -> None:
    """Unusable input: one line on stderr, exit 2."""
    print(msg, file=sys.stderr)
    sys.exit(2)


def load_messages(path: Path) -> Tuple[List[Dict[str, Any]], Optional[float]]:
    """Read the pending-message list; return (messages, core_overlap_hours from file or None)."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _die(f"error: file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        _die(f"error: cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        _die(f"error: {path} is not valid JSON ({exc.msg}, line {exc.lineno})")
    messages = doc.get("messages") if isinstance(doc, dict) else doc
    if not isinstance(messages, list) or not messages:
        _die("error: expected a non-empty 'messages' list")
    for i, m in enumerate(messages, 1):
        if not isinstance(m, dict):
            _die(f"error: message {i} is not an object")
        label = m.get("id", f"#{i}")
        for key, allowed in ENUMS.items():
            if key in m and m[key] not in allowed:
                _die(f"error: message {label}: {key}={m[key]!r} must be one of {sorted(allowed)}")
        for key in ("stakeholders", "urgency_hours", "timezones_spanned"):
            if key in m and (isinstance(m[key], bool) or not isinstance(m[key], (int, float)) or m[key] < 0):
                _die(f"error: message {label}: {key}={m[key]!r} must be a non-negative number")
        for key in ("needs_decision", "personal"):
            if key in m and not isinstance(m[key], bool):
                _die(f"error: message {label}: {key} must be true or false")
    overlap = doc.get("core_overlap_hours") if isinstance(doc, dict) else None
    if overlap is not None and (isinstance(overlap, bool) or not isinstance(overlap, (int, float))):
        _die("error: core_overlap_hours must be a number")
    return messages, overlap


def route(msg: Dict[str, Any], overlap: Optional[float]) -> Tuple[str, List[str], str]:
    """Pick a channel for one fully specified message: (channel, reasons, urgency band)."""
    reasons: List[str] = []
    one_way = msg["reversibility"] == "one_way"
    stakeholders = int(msg["stakeholders"])
    needs_decision = msg["needs_decision"]
    urgency = float(msg["urgency_hours"])
    context = msg["context_shared"]
    tz = msg.get("timezones_spanned")
    band = "same-day" if urgency <= 8 else "this-week" if urgency <= 72 else "scheduled"

    if msg.get("emotional_load") == "high" or msg.get("personal", False):
        return "sync_1on1", ["high emotional load: tone does not survive text"], band
    if needs_decision and one_way:
        reasons.append("irreversible decision: needs a durable record and a named approver")
        if stakeholders >= 4 and context == "low":
            reasons.append(f"{stakeholders} stakeholders with little shared context")
            return "sync_meeting", reasons, band
        return "written_decision", reasons, band
    if not needs_decision and stakeholders >= 8:
        return "broadcast", [f"informational to {stakeholders} people, no decision to make"], band
    if context == "low" and needs_decision:
        return "sync_meeting", ["low shared context: async will burn several round trips"], band
    if needs_decision and urgency <= 8:
        return "sync_meeting", [f"decision needed within {urgency:g}h: faster than one async round trip"], band
    if (urgency <= ASYNC_ROUND_TRIP_HOURS and tz is not None and tz >= 3
            and overlap is not None and overlap < MIN_OVERLAP_HOURS):
        return "sync_meeting", [f"needed in {urgency:g}h across {tz:g} timezones with only "
                                f"{overlap:g}h overlap: async cannot land in time"], band
    if needs_decision:
        return "async_thread", ["reversible decision: default to async, let disagreement pull it to sync"], band
    return "async_thread", ["no decision required and context is shared"], band


def sla_for(band: str, channel: str) -> str:
    """Response SLA for an urgency band and channel (internal defaults; the charter owns the real ones)."""
    if channel == "broadcast":
        return "no response expected"
    return {"same-day": "acknowledge within 2 working hours; resolve same day",
            "this-week": "first substantive reply within 1 working day",
            "scheduled": "reply within 3 working days; escalate on day 4"}[band]


def analyse(messages: List[Dict[str, Any]], overlap: Optional[float]) -> Dict[str, Any]:
    """Route every message, list unrouted ones, and compute the sync share with fixes."""
    rows: List[Dict[str, Any]] = []
    findings: List[Dict[str, str]] = []
    for i, m in enumerate(messages, 1):
        mid, summary = str(m.get("id", f"#{i}")), str(m.get("summary", ""))
        missing = [k for k in REQUIRED if k not in m]
        if missing:
            rows.append({"id": mid, "summary": summary, "channel": None, "channel_label": "UNROUTED",
                         "urgency_band": None, "sla": None, "reasons": [f"missing: {', '.join(missing)}"]})
            findings.append({"rule": "unrouted message", "quote": f"[{mid}] {summary}",
                             "threshold": "every message needs " + ", ".join(REQUIRED),
                             "fix": f"Add {', '.join(missing)} to message {mid} and re-run."})
            continue
        channel, reasons, band = route(m, overlap)
        rows.append({"id": mid, "summary": summary, "channel": channel, "channel_label": CHANNELS[channel],
                     "urgency_band": band, "sla": sla_for(band, channel), "reasons": reasons})
    routed = [r for r in rows if r["channel"]]
    mix = Counter(r["channel"] for r in routed)
    share = round(mix["sync_meeting"] / len(routed) * 100, 1) if routed else 0.0
    if routed and share > SYNC_SHARE_LIMIT_PCT:
        for r in routed:
            if r["channel"] == "sync_meeting" and any("low shared context" in x or "little shared" in x
                                                      for x in r["reasons"]):
                findings.append({"rule": "sync-heavy mix", "quote": f"[{r['id']}] {r['summary']}",
                                 "threshold": f"sync share {share}% > {SYNC_SHARE_LIMIT_PCT:g}% (heuristic)",
                                 "fix": f"Write a one-page context doc for {r['id']} and set context_shared to "
                                        f"'medium'; re-route to see whether it can go async."})
        if not any(f["rule"] == "sync-heavy mix" for f in findings):
            findings.append({"rule": "sync-heavy mix", "quote": f"{mix['sync_meeting']} of {len(routed)} messages need a meeting",
                             "threshold": f"sync share {share}% > {SYNC_SHARE_LIMIT_PCT:g}% (heuristic)",
                             "fix": "Pre-write the decision context for the meeting items; lengthen urgency where honest."})
    return {"core_overlap_hours": overlap, "read": {"messages": len(messages), "routed": len(routed)},
            "messages": rows, "mix": dict(mix), "sync_share_pct": share, "findings": findings,
            "verdict": "PASS" if not findings else
            f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def render(rep: Dict[str, Any]) -> str:
    """Human-readable report: header with verdict, per-message routing, mix, findings, next actions."""
    ov = rep["core_overlap_hours"]
    out = ["COMMUNICATION CHANNEL ROUTING", rep["verdict"],
           f"Read: {rep['read']['messages']} messages, {rep['read']['routed']} routed; core-hours overlap: "
           f"{'not given' if ov is None else f'{ov:g}h'}; sync share {rep['sync_share_pct']}%", ""]
    for r in rep["messages"]:
        out += [f"[{r['id']}] {r['summary']}", f"     -> {r['channel_label']}"]
        if r["channel"]:
            out.append(f"        urgency: {r['urgency_band']}   SLA: {r['sla']}")
        out += [f"        why: {x}" for x in r["reasons"]]
        out.append("")
    out.append("CHANNEL MIX")
    out += [f"  {c:<18}{n}" for c, n in sorted(rep["mix"].items(), key=lambda kv: -kv[1])]
    if rep["findings"]:
        out += ["", "FINDINGS"]
        for i, f in enumerate(rep["findings"], 1):
            out += [f"{i}. {f['rule']}: {f['quote']}", f"   rule: {f['threshold']}", f"   fix:  {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"  {i}. {f['fix']}" for i, f in enumerate(rep["findings"][:3], 1)]
    out += ["", "ROUTING TABLE (paste-ready)", "", "| id | channel | urgency | SLA |", "|---|---|---|---|"]
    out += [f"| {r['id']} | {r['channel'] or 'UNROUTED'} | {r['urgency_band'] or '-'} | {r['sla'] or '-'} |"
            for r in rep["messages"]]
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Route pending communications to sync, async, or a written decision record.")
    parser.add_argument("path", nargs="?", help="JSON file with a 'messages' list")
    parser.add_argument("--input", help="JSON file with a 'messages' list")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--core-overlap-hours", type=float, default=None,
                        help="shared working hours across the team; overrides the file's core_overlap_hours "
                             "(unset: the timezone rule is skipped and the report says so)")
    args = parser.parse_args(argv)
    src = args.input or args.path
    if not src:
        _die("error: give a messages JSON file (positional or --input)")
    messages, file_overlap = load_messages(Path(src))
    overlap = args.core_overlap_hours if args.core_overlap_hours is not None else file_overlap
    if overlap is not None and overlap < 0:
        _die("error: --core-overlap-hours must be >= 0")
    rep = analyse(messages, overlap)
    print(json.dumps(rep, indent=2) if (args.json or args.format == "json") else render(rep))
    sys.exit(0 if not rep["findings"] else 1)


if __name__ == "__main__":
    main()
