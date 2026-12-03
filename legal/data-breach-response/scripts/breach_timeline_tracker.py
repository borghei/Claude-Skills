#!/usr/bin/env python3
"""
Breach Timeline Tracker

Keeps a JSON record of a breach response from T0 (moment of awareness): events, the
notifications actually sent, and which regulatory deadlines are met, open or missed.

Commands: init, event, notify, status, deadlines.
Exit codes: 0 = every tracked deadline met in time or still comfortably open,
            1 = a tracked deadline is expired, met late, or within its urgent window,
            2 = unusable input (missing/corrupt timeline, bad date, unknown id).

Usage:
    python3 breach_timeline_tracker.py init --breach-id BR-2026-001 --t0 2026-04-10T08:00:00 \
        --description "Unauthorized database access" --applies gdpr_72h_sa,pci_24h --output breach.json
    python3 breach_timeline_tracker.py event --timeline breach.json --action "Access revoked" --category containment --item C3
    python3 breach_timeline_tracker.py notify --timeline breach.json --deadline gdpr_72h_sa --at 2026-04-11T16:00:00
    python3 breach_timeline_tracker.py status --timeline breach.json --format json
"""

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

# hours: GDPR Art. 33(1); NIS2 Directive (EU) 2022/2555 Art. 23(4). pci_24h and the dpa_* rows are contract terms
# (heuristic defaults, replace with the figure in your agreement).
DEADLINES: Dict[str, Dict[str, Any]] = {
    "gdpr_72h_sa": {"label": "GDPR Art. 33 SA notification", "hours": 72, "urgent": 12},
    "nis2_24h_ew": {"label": "NIS2 Art. 23 early warning", "hours": 24, "urgent": 6},
    "nis2_72h": {"label": "NIS2 Art. 23 incident notification", "hours": 72, "urgent": 12},
    "pci_24h": {"label": "PCI card-brand notice (contract term)", "hours": 24, "urgent": 6},
    "dpa_24h": {"label": "Processor-to-controller notice, 24h DPA term", "hours": 24, "urgent": 6},
    "dpa_48h": {"label": "Processor-to-controller notice, 48h DPA term", "hours": 48, "urgent": 12},
}
CATEGORIES = ["detection", "containment", "assessment", "notification", "remediation", "communication", "documentation", "other"]
CHECKLIST = [("C1", "Breach detected and confirmed"), ("C2", "Incident response team activated"),
             ("C3", "Containment measures applied"), ("C4", "Scope and impact assessed"),
             ("C5", "Severity score calculated"), ("C6", "Notification obligations determined"),
             ("C7", "Legal counsel engaged"), ("C8", "SA notified (if required)"),
             ("C9", "Data subjects notified (if required)"), ("C10", "Root cause analysis completed"),
             ("C11", "Remediation implemented"), ("C12", "Breach register updated"),
             ("C13", "Post-incident review conducted"), ("C14", "Lessons learned documented")]
CHECK_IDS = [c[0] for c in CHECKLIST]


class InputError(Exception):
    pass


def parse_dt(text: Any, what: str = "date") -> datetime:
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        raise InputError(f"invalid {what} '{text}': use ISO 8601, e.g. 2026-04-10T08:00:00")


def load(path: str) -> Dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"timeline file not found: {path}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict) or "t0" not in data or not isinstance(data.get("events"), list):
        raise InputError(f"{path} is not a breach timeline (needs 't0' and an 'events' list; create one with init)")
    parse_dt(data["t0"], "t0")
    data.setdefault("notifications_sent", [])
    data.setdefault("completed_actions", [])
    data.setdefault("applies", ["gdpr_72h_sa"])
    for key in ("events", "notifications_sent", "completed_actions", "applies"):
        if not isinstance(data[key], list):
            raise InputError(f"{path}: '{key}' must be a list")
    for key in ("events", "notifications_sent"):
        if not all(isinstance(x, dict) for x in data[key]):
            raise InputError(f"{path}: every entry in '{key}' must be an object")
    if not all(isinstance(x, str) for x in data["completed_actions"] + data["applies"]):
        raise InputError(f"{path}: 'completed_actions' and 'applies' must hold strings")
    for n in data["notifications_sent"]:
        parse_dt(n.get("sent_at"), "sent_at")
    return data


def save(path: str, tl: Dict[str, Any]) -> None:
    tl["last_updated"] = datetime.now().isoformat(timespec="seconds")
    Path(path).write_text(json.dumps(tl, indent=2), encoding="utf-8")


def evaluate(tl: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    t0 = parse_dt(tl["t0"], "t0")
    rows = []
    for dl_id in tl["applies"]:
        d = DEADLINES.get(dl_id)
        if not d:
            raise InputError(f"timeline tracks unknown deadline '{dl_id}'; valid: {', '.join(DEADLINES)}")
        due = t0 + timedelta(hours=d["hours"])
        sent = [parse_dt(n["sent_at"], "sent_at") for n in tl["notifications_sent"] if n.get("deadline") == dl_id]
        rem = round((due - now).total_seconds() / 3600, 1)
        if sent:
            first = min(sent)
            status = "MET" if first <= due else "MET LATE"
            rem = round((due - first).total_seconds() / 3600, 1)
        elif rem <= 0:
            status = "EXPIRED"
        elif rem <= d["urgent"]:
            status = "URGENT"
        else:
            status = "OPEN"
        rows.append({"id": dl_id, "label": d["label"], "due": due.isoformat(timespec="seconds"),
                     "hours_margin": rem, "status": status, "urgent_window_hours": d["urgent"]})
    return rows


def findings_for(rows: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    out = []
    for r in rows:
        if r["status"] == "EXPIRED":
            fix = (f"File now with what is known and give the reason for delay; then record it: notify --deadline {r['id']} --at <time>")
        elif r["status"] == "MET LATE":
            fix = "Document the reason for the delay in the breach register (GDPR Art. 33(1), last sentence)"
        elif r["status"] == "URGENT":
            fix = f"File an initial notice before {r['due']} (phased filing, Art. 33(4)), then record it with notify --deadline {r['id']}"
        else:
            continue
        out.append({"rule": f"deadline-{r['status'].lower().replace(' ', '-')}", "quote": f"{r['label']} due {r['due']}: {r['status']}",
                    "threshold": f"urgent window {r['urgent_window_hours']}h before due (heuristic)", "fix": fix})
    return out


def emit(args, payload: Dict[str, Any], text: str, code: int) -> int:
    if args.format == "json" or getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
    else:
        print(text)
    return code


def cmd_init(a) -> int:
    t0 = parse_dt(a.t0, "t0")
    applies = [x.strip() for x in a.applies.split(",") if x.strip()]
    bad = [x for x in applies if x not in DEADLINES]
    if bad or not applies:
        raise InputError(f"unknown deadline id {bad or a.applies!r}; valid: {', '.join(DEADLINES)}")
    out = a.output or f"breach_{a.breach_id.lower().replace('-', '_')}.json"
    if Path(out).exists() and not a.force:
        raise InputError(f"{out} already exists; pass --force to overwrite")
    now = datetime.now()
    tl = {"breach_id": a.breach_id, "description": a.description, "t0": t0.isoformat(timespec="seconds"),
          "applies": applies, "created": now.isoformat(timespec="seconds"),
          "events": [{"timestamp": now.isoformat(timespec="seconds"), "action": "Breach timeline initialized",
                      "category": "detection", "hours_from_t0": round((now - t0).total_seconds() / 3600, 1)}],
          "completed_actions": [], "notifications_sent": []}
    save(out, tl)
    rows = evaluate(tl, now)
    text = [f"Timeline written: {out}", f"Breach {a.breach_id}, T0 {tl['t0']}, tracking: {', '.join(applies)}"]
    text += [f"  [{r['status']}] {r['label']}: due {r['due']}" for r in rows]
    f = findings_for(rows)
    text.append(f"FIX {len(f)} deadline(s) need attention" if f else "PASS: timeline created, no deadline at risk")
    return emit(a, {"file": out, "deadlines": rows, "findings": f}, "\n".join(text), 1 if f else 0)


def cmd_event(a) -> int:
    if a.category not in CATEGORIES:
        raise InputError(f"invalid category '{a.category}'; valid: {', '.join(CATEGORIES)}")
    if a.item and a.item not in CHECK_IDS:
        raise InputError(f"invalid checklist item '{a.item}'; valid: {', '.join(CHECK_IDS)}")
    tl = load(a.timeline)
    at = parse_dt(a.at, "--at") if a.at else datetime.now()
    h = round((at - parse_dt(tl["t0"])).total_seconds() / 3600, 1)
    ev = {"timestamp": at.isoformat(timespec="seconds"), "action": a.action, "category": a.category, "hours_from_t0": h}
    if a.item:
        ev["checklist_item"] = a.item
        if a.item not in tl["completed_actions"]:
            tl["completed_actions"].append(a.item)
    tl["events"].append(ev)
    save(a.timeline, tl)
    return emit(a, ev, f"Event recorded at T0+{h}h [{a.category}]: {a.action}" + (f" (checklist {a.item} done)" if a.item else ""), 0)


def cmd_notify(a) -> int:
    tl = load(a.timeline)
    if a.deadline not in tl["applies"]:
        raise InputError(f"'{a.deadline}' is not tracked in this timeline (tracked: {', '.join(tl['applies'])})")
    at = parse_dt(a.at, "--at") if a.at else datetime.now()
    tl["notifications_sent"].append({"deadline": a.deadline, "sent_at": at.isoformat(timespec="seconds"), "note": a.note or ""})
    tl["events"].append({"timestamp": at.isoformat(timespec="seconds"), "action": f"Notification sent for {a.deadline}",
                         "category": "notification", "hours_from_t0": round((at - parse_dt(tl["t0"])).total_seconds() / 3600, 1)})
    save(a.timeline, tl)
    row = [r for r in evaluate(tl, datetime.now()) if r["id"] == a.deadline][0]
    return emit(a, row, f"Notification recorded: {row['label']} is {row['status']} (margin {row['hours_margin']}h)",
                1 if row["status"] == "MET LATE" else 0)


def _now(a) -> datetime:
    return parse_dt(a.now, "--now") if a.now else datetime.now()


def cmd_deadlines(a) -> int:
    tl = load(a.timeline)
    now = _now(a)
    rows = evaluate(tl, now)
    f = findings_for(rows)
    text = [f"Breach {tl.get('breach_id', '?')}, T0 {tl['t0']}, now {now.isoformat(timespec='seconds')}"]
    text += [f"  [{r['status']}] {r['label']}: due {r['due']} (margin {r['hours_margin']}h)" for r in rows]
    for i, x in enumerate(f, 1):
        text.append(f"  {i}. {x['quote']}\n     Fix: {x['fix']}")
    text.append(f"FIX {len(f)} deadline(s) need attention" if f else "PASS: all tracked deadlines met or comfortably open")
    return emit(a, {"breach_id": tl.get("breach_id"), "t0": tl["t0"], "deadlines": rows, "findings": f}, "\n".join(text), 1 if f else 0)


def cmd_status(a) -> int:
    tl = load(a.timeline)
    now = _now(a)
    rows = evaluate(tl, now)
    f = findings_for(rows)
    done = set(tl["completed_actions"])
    pending = [c for c in CHECK_IDS if c not in done]
    events = tl["events"]
    md = ["| T0+h | Category | Action |", "|---|---|---|"]
    md += [f"| {e.get('hours_from_t0', '?')} | {e.get('category', 'other')} | {e.get('action', '')} |" for e in events]
    payload = {"breach_id": tl.get("breach_id"), "t0": tl["t0"], "elapsed_hours": round((now - parse_dt(tl["t0"])).total_seconds() / 3600, 1),
               "events_read": len(events), "deadlines": rows, "completed_checklist": sorted(done, key=CHECK_IDS.index),
               "pending_checklist": pending, "findings": f, "artifact": "\n".join(md)}
    text = [f"Read: {len(events)} events, {len(tl['notifications_sent'])} notifications, tracking {', '.join(tl['applies'])}",
            f"Breach {tl.get('breach_id', '?')}, T0 {tl['t0']}, elapsed {payload['elapsed_hours']}h", "Deadlines:"]
    text += [f"  [{r['status']}] {r['label']}: due {r['due']} (margin {r['hours_margin']}h)" for r in rows]
    text.append(f"Checklist: {len(done)}/{len(CHECKLIST)} done (mark items with: event --item C#)")
    text += [f"  [ ] {c}: {dict(CHECKLIST)[c]}" for c in pending[:3]] + ([f"  ... {len(pending) - 3} more pending"] if len(pending) > 3 else [])
    for i, x in enumerate(f, 1):
        text.append(f"Finding {i}: {x['quote']}\n   Fix: {x['fix']}")
    text += ["", "Timeline:", *md, "", f"FIX {len(f)} deadline(s) need attention" if f else "PASS: all tracked deadlines met or comfortably open"]
    return emit(a, payload, "\n".join(text), 1 if f else 0)


def build() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Breach timeline tracker (exit 0 ok, 1 deadline at risk, 2 bad input)")
    sub = ap.add_subparsers(dest="command")

    def common(p, timeline=True):
        if timeline:
            p.add_argument("--timeline", required=True, help="timeline JSON file")
        p.add_argument("--format", choices=["text", "json"], default="text")
        p.add_argument("--json", action="store_true", help="alias for --format json")

    p = sub.add_parser("init", help="create a timeline")
    p.add_argument("--breach-id", required=True)
    p.add_argument("--t0", required=True, help="moment of awareness, ISO 8601")
    p.add_argument("--description", required=True)
    p.add_argument("--applies", default="gdpr_72h_sa", help=f"comma list of deadline ids to track (default gdpr_72h_sa): {', '.join(DEADLINES)}")
    p.add_argument("--output")
    p.add_argument("--force", action="store_true")
    common(p, False)
    p = sub.add_parser("event", help="record an event")
    p.add_argument("--action", required=True)
    p.add_argument("--category", required=True, help=", ".join(CATEGORIES))
    p.add_argument("--item", help="checklist item this event completes (C1-C14)")
    p.add_argument("--at", help="event time, ISO 8601 (default now)")
    common(p)
    p = sub.add_parser("notify", help="record a notification actually sent")
    p.add_argument("--deadline", required=True)
    p.add_argument("--at", help="sent time, ISO 8601 (default now)")
    p.add_argument("--note")
    common(p)
    for n in ("status", "deadlines"):
        p = sub.add_parser(n)
        p.add_argument("--now", help="override current time (ISO 8601) for reproducible runs")
        common(p)
    return ap


def main() -> int:
    ap = build()
    a = ap.parse_args()
    if not a.command:
        ap.print_help()
        return 2
    try:
        return {"init": cmd_init, "event": cmd_event, "notify": cmd_notify, "status": cmd_status, "deadlines": cmd_deadlines}[a.command](a)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
