#!/usr/bin/env python3
"""Legal meeting briefing generator.

Builds a briefing from a meeting file (JSON) or from flags, fills every section from the
supplied data, and reports each section the user has not filled as a preparation gap with the
exact JSON key to add. Nothing is invented: a missing field shows as MISSING, never as example text.

Exit codes: 0 briefing complete, 1 briefing written but with preparation gaps, 2 unusable input.

Usage:
    meeting_brief_generator.py assets/sound_meeting.json
    meeting_brief_generator.py --input assets/flawed_meeting.json --format json
    meeting_brief_generator.py --type board --title "Q1 Board" --date 2026-04-20 --agenda "Legal update,Risk report"
"""

import argparse
import json
import sys
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

MEETING_TYPES = ["deal-review", "board", "vendor", "team-sync", "client", "regulatory", "litigation", "cross-functional"]

# Common sections: (title, json key, kind). kind: table columns list, or "list"/"text".
# "required" fields must have content; "optional" fields are satisfied by an explicit empty list ([] = none).
TABLES: Dict[str, Tuple[str, List[str], str]] = {
    "documents": ("Key Documents", ["name", "version", "status", "location"], "optional"),
    "open_issues": ("Open Issues", ["issue", "status", "owner", "priority"], "optional"),
    "talking_points": ("Talking Points", ["topic", "context"], "required"),
    "questions": ("Questions to Raise", ["question", "why"], "required"),
    "decisions": ("Decisions Needed", ["decision", "options", "recommendation", "deadline"], "required"),
    "prior_actions": ("Prior Meeting Follow-Up", ["action", "owner", "status", "due"], "optional"),
}
TEXTS: Dict[str, Tuple[str, str]] = {
    "background": ("Background and Context", "required"),
    "legal_considerations": ("Legal Considerations", "required"),
}

# Type-specific sections: title -> required keys inside meeting["sections"][title] (free text or a list of strings).
TYPE_SECTIONS: Dict[str, List[str]] = {
    "deal-review": ["Deal Summary", "Contract Status", "Approval Requirements", "Counterparty Dynamics", "Red Lines"],
    "board": ["Legal Department Update", "Risk Highlights", "Regulatory Update", "Pending Board Approvals", "Litigation Summary"],
    "vendor": ["Vendor Profile", "Contract History", "Open Issues with Vendor", "Negotiation Strategy"],
    "team-sync": ["Workload Overview", "Upcoming Deadlines", "Resource Needs"],
    "client": ["Client Profile", "Open Matters", "Risk Areas"],
    "regulatory": ["Regulatory Body Context", "Enforcement Patterns", "Matter History", "Privilege Considerations", "Compliance Posture"],
    "litigation": ["Case Summary", "Procedural Posture", "Upcoming Deadlines", "Settlement Status", "Exposure Assessment"],
    "cross-functional": ["Stakeholder Map", "Competing Priorities", "Decision Framework"],
}


class Unusable(Exception):
    pass


def present(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return len(v) > 0
    return True


def esc(v: Any) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ").strip()


def load_meeting(args: argparse.Namespace) -> Dict[str, Any]:
    if args.input_path:
        try:
            with open(args.input_path, "r", encoding="utf-8") as f:
                raw = f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise Unusable(f"cannot read {args.input_path}: {e}")
        if not raw.strip():
            raise Unusable(f"{args.input_path} is empty; expected a JSON object (see assets/sound_meeting.json)")
        try:
            m = json.loads(raw)
        except json.JSONDecodeError as e:
            raise Unusable(f"{args.input_path} is not valid JSON ({e.msg} at line {e.lineno})")
        if not isinstance(m, dict):
            raise Unusable(f"{args.input_path} must hold a JSON object, found {type(m).__name__}")
    else:
        m = {}
    # Flags fill or override file values.
    for k in ("type", "title", "date"):
        v = getattr(args, k)
        if v:
            m[k] = v
    if args.participants:
        try:
            parts = json.loads(args.participants)
        except json.JSONDecodeError:
            parts = [{"name": p.strip()} for p in args.participants.split(",") if p.strip()]
        m["participants"] = parts
    if args.agenda:
        m["agenda"] = [a.strip() for a in args.agenda.split(",") if a.strip()]
    if not m:
        raise Unusable("meeting input is empty: the file (if any) held no fields and no --type/--title/--date was given")
    return m


def validate(m: Dict[str, Any]) -> None:
    if m.get("type") not in MEETING_TYPES:
        raise Unusable(f"type {m.get('type')!r} is not one of {', '.join(MEETING_TYPES)}")
    if not present(m.get("title")):
        raise Unusable("title is missing")
    try:
        datetime.strptime(str(m.get("date")), "%Y-%m-%d")
    except ValueError:
        raise Unusable(f"date {m.get('date')!r} is not a valid YYYY-MM-DD date")
    for key, (_, cols, _) in TABLES.items():
        v = m.get(key)
        if v is not None and (not isinstance(v, list) or any(not isinstance(r, dict) for r in v)):
            raise Unusable(f"{key} must be a list of objects with keys {cols}")
    for key in ("participants",):
        v = m.get(key)
        if v is not None and (not isinstance(v, list) or any(not isinstance(r, dict) for r in v)):
            raise Unusable("participants must be a list of objects with keys name, org, role, interests")
    if m.get("agenda") is not None and not isinstance(m["agenda"], list):
        raise Unusable("agenda must be a list of strings")
    if m.get("sections") is not None and not isinstance(m["sections"], dict):
        raise Unusable("sections must be an object mapping section title to text or a list of strings")


def md_table(cols: List[str], rows: List[Dict[str, Any]]) -> str:
    out = ["| " + " | ".join(c.title() for c in cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(esc(r.get(c, "")) or "MISSING" for c in cols) + " |")
    return "\n".join(out)


def missing(section: str, key: str, example: str, why: str, level: str = "required") -> Dict[str, str]:
    return {"section": section, "rule": f"{level} field absent", "quote": f"no content for \"{key}\"" if level == "required" else f"\"{key}\" not given",
            "fix": f"add {example}", "why": why}


def build(m: Dict[str, Any], today: date) -> Dict[str, Any]:
    gaps: List[Dict[str, str]] = []
    sections: List[Tuple[str, str]] = []
    mtype = m["type"]

    def gap_block(title: str, hint: str) -> str:
        return f"MISSING: {hint}"

    # Meeting details
    detail_rows = [("Title", m["title"]), ("Type", mtype.replace("-", " ").title()), ("Date", m["date"])]
    for key, label, ex in (("time", "Time", '"time": "14:00 CET"'), ("location", "Location", '"location": "Room 4 / video link"')):
        if present(m.get(key)):
            detail_rows.append((label, m[key]))
        else:
            detail_rows.append((label, "MISSING"))
            gaps.append(missing("Meeting Details", key, ex, "attendees cannot confirm logistics", "recommended"))
    detail = "| Field | Detail |\n|---|---|\n" + "\n".join(f"| {k} | {esc(v)} |" for k, v in detail_rows)
    sections.append(("Meeting Details", detail))

    # Participants
    parts = m.get("participants") or []
    if parts:
        rows = []
        for p in parts:
            if not present(p.get("name")):
                raise Unusable("every participant needs a name")
            rows.append(p)
            for k in ("org", "role"):
                if not present(p.get(k)):
                    gaps.append(missing("Participants", f"{p['name']}.{k}", f'"{k}" for {p["name"]}', "counterparty dynamics need org and role", "recommended"))
        sections.append(("Participants", md_table(["name", "org", "role", "interests"], rows)))
    else:
        sections.append(("Participants", gap_block("Participants", "no participants given")))
        gaps.append(missing("Participants", "participants", '"participants": [{"name": "Jane Smith", "org": "Legal", "role": "Lead Counsel", "interests": "..."}]',
                            "who attends and what each wants drives every talking point"))

    # Agenda
    ag = m.get("agenda") or []
    if ag:
        sections.append(("Agenda / Expected Topics", "\n".join(f"{i}. {esc(a)}" for i, a in enumerate(ag, 1))))
    else:
        sections.append(("Agenda / Expected Topics", gap_block("", "no agenda given")))
        gaps.append(missing("Agenda / Expected Topics", "agenda", '"agenda": ["Item one", "Item two"]', "an agenda sets the depth of preparation"))

    for key, (title, level) in TEXTS.items():
        v = m.get(key)
        if isinstance(v, list):
            v = "\n".join(f"- {esc(x)}" for x in v)
        if present(v):
            sections.append((title, str(v).strip()))
        else:
            sections.append((title, gap_block(title, f"no {key}")))
            gaps.append(missing(title, key, f'"{key}": "..." (text or list of strings)', "the briefing cannot be used without it"))

    for key, (title, cols, level) in TABLES.items():
        v = m.get(key)
        if present(v):
            sections.append((title, md_table(cols, v)))
        elif v == [] and level == "optional":
            sections.append((title, "None (confirmed by preparer)."))
        else:
            sections.append((title, gap_block(title, f"no {key}")))
            ex = {c: "..." for c in cols}
            gaps.append(missing(title, key, f'"{key}": [{json.dumps(ex)}]' + (' or [] if there are none' if level == "optional" else ""),
                                "an unfilled section is a preparation gap", level))

    # Type-specific sections, inserted after Legal Considerations
    supplied = m.get("sections") or {}
    type_blocks: List[Tuple[str, str]] = []
    for title in TYPE_SECTIONS[mtype]:
        v = supplied.get(title)
        if isinstance(v, list):
            v = "\n".join(f"- {esc(x)}" for x in v)
        if present(v):
            type_blocks.append((title, str(v).strip()))
        else:
            type_blocks.append((title, gap_block(title, f"no content for '{title}'")))
            why = ("privileged material may be shared by mistake without it" if title == "Privilege Considerations"
                   else f"required for a {mtype} meeting")
            gaps.append(missing(title, f"sections.{title}", f'"sections": {{"{title}": "..."}}', why))
    idx = next(i for i, (t, _) in enumerate(sections) if t == "Legal Considerations") + 1
    sections[idx:idx] = type_blocks

    # Preparation gaps section (generated from what is actually missing)
    if gaps:
        sections.append(("Preparation Gaps", md_table(["section", "quote", "fix"], gaps)))
    else:
        sections.append(("Preparation Gaps", "None: every section is filled from the supplied data."))

    md = [f"# Meeting Briefing: {m['title']}", "",
          f"**Type:** {mtype.replace('-', ' ').title()}  |  **Date:** {m['date']}  |  **Prepared:** {today:%Y-%m-%d}", ""]
    for i, (t, c) in enumerate(sections, 1):
        md += [f"## {i}. {t}", "", c, ""]
    required_gaps = [g for g in gaps if g["rule"].startswith("required")]
    verdict = f"FIX {len(gaps)} preparation gap(s)" if gaps else "PASS: briefing complete"
    nxt = [f"{g['section']}: {g['fix']}" for g in sorted(gaps, key=lambda g: g["rule"] != "required field absent")[:3]]
    return {
        "verdict": verdict,
        "read": {"type": mtype, "participants": len(parts), "agenda_items": len(ag),
                 "sections_total": len(sections), "sections_filled": sum(1 for t, c in sections if not c.startswith("MISSING") and t != "Preparation Gaps")
        },
        "findings": gaps,
        "next_actions": nxt,
        "section_titles": [t for t, _ in sections],
        "briefing_markdown": "\n".join(md).rstrip() + "\n",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate a legal meeting briefing from a meeting JSON file or flags; "
                                 "reports unfilled sections as preparation gaps. Exit 0 complete, 1 gaps, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="meeting JSON file (see assets/sound_meeting.json)")
    ap.add_argument("--input", dest="input_path_opt", default=None, help="meeting JSON file (same as positional)")
    ap.add_argument("--type", choices=MEETING_TYPES, default=None, help="meeting type (overrides the file)")
    ap.add_argument("--title", default=None); ap.add_argument("--date", default=None, help="YYYY-MM-DD")
    ap.add_argument("--participants", default=None, help='JSON array [{"name","org","role","interests"}] or comma-separated names')
    ap.add_argument("--agenda", default=None, help="comma-separated agenda items")
    ap.add_argument("--output", default=None, help="write the briefing markdown to this file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--today", default=None, help="YYYY-MM-DD used as the prepared-on date (default: system date)")
    args = ap.parse_args()
    args.input_path = args.input_path_opt or args.input
    try:
        today = datetime.strptime(args.today, "%Y-%m-%d").date() if args.today else date.today()
    except ValueError:
        print(f"Error: --today {args.today!r} is not YYYY-MM-DD", file=sys.stderr)
        return 2
    try:
        m = load_meeting(args)
        validate(m)
        res = build(m, today)
    except Unusable as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(res["briefing_markdown"])
        except OSError as e:
            print(f"Error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
    if args.format == "json" or args.json:
        print(json.dumps(res, indent=2))
    else:
        out = res["briefing_markdown"]
        out += f"\n---\nRead: {res['read']['participants']} participant(s), {res['read']['agenda_items']} agenda item(s), {res['read']['sections_total']} sections.\n"
        if res["findings"]:
            out += "\nFindings:\n"
            for g in res["findings"]:
                out += f"  [{g['rule']}] {g['section']}: {g['quote']}\n    why: {g['why']}\n    fix: {g['fix']}\n"
            out += "\nNext actions:\n" + "".join(f"  {i}. {n}\n" for i, n in enumerate(res["next_actions"], 1))
        out += f"\n{res['verdict']}"
        print(out)
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
