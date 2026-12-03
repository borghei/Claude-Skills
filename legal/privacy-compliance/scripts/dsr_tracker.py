#!/usr/bin/env python3
"""
Data Subject Request (DSR) Tracker

Tracks DSR lifecycle across multiple privacy regulations with deadline calculation,
status management, and overdue alerts.

Usage:
    python dsr_tracker.py add --type access --regulation gdpr --subject "Jane Smith" --email "jane@example.com"
    python dsr_tracker.py list
    python dsr_tracker.py list --overdue
    python dsr_tracker.py update --id DSR-0001 --status verified
    python dsr_tracker.py dashboard
    python dsr_tracker.py dashboard --format json

Exit codes: 0 clean, 1 overdue requests found, 2 unusable input (missing/corrupt data
file, unknown id, bad email, extension not allowed).
Deadlines are statutory where the basis says "statutory" and an internal heuristic where
it says "heuristic" (the law only requires a "timely"/"reasonable" reply).
"""

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_DATA_FILE = "dsr_requests.json"

REQUEST_TYPES = [
    "access", "deletion", "correction", "portability",
    "restriction", "objection", "automated_decision", "withdraw_consent",
]

VALID_STATUSES = ["received", "verified", "processing", "completed", "denied", "extended"]

REGULATION_DEADLINES: Dict[str, Dict] = {
    "gdpr": {
        "name": "GDPR",
        "basis": "statutory",
        "source": "GDPR Art. 12(3)",
        "initial_days": 30,
        "calendar_type": "calendar",
        "extension_days": 60,
        "ack_business_days": None,
        "max_total_days": 90,
    },
    "ccpa": {
        "name": "CCPA/CPRA",
        "basis": "statutory",
        "source": "Cal. Civ. Code 1798.130(a)(2); CCPA regs 7021",
        "initial_days": 45,
        "calendar_type": "calendar",
        "extension_days": 45,
        "ack_business_days": 10,
        "max_total_days": 90,
    },
    "lgpd": {
        "name": "LGPD",
        "basis": "statutory",
        "source": "LGPD Art. 19 II (full declaration within 15 days)",
        "initial_days": 15,
        "calendar_type": "calendar",
        "extension_days": 0,
        "ack_business_days": None,
        "max_total_days": 15,
    },
    "popia": {
        "name": "POPIA",
        "basis": "heuristic",
        "source": "POPIA s.23 says \"reasonable time\"; 30 days is a common practice, not statute",
        "initial_days": 30,
        "calendar_type": "calendar",
        "extension_days": 0,
        "ack_business_days": None,
        "max_total_days": 30,
    },
    "pipeda": {
        "name": "PIPEDA",
        "basis": "statutory",
        "source": "PIPEDA s.8(3)",
        "initial_days": 30,
        "calendar_type": "calendar",
        "extension_days": 30,
        "ack_business_days": None,
        "max_total_days": 60,
    },
    "pdpa": {
        "name": "PDPA",
        "basis": "statutory",
        "source": "PDPA (SG) Data Protection Regulations: 30 days",
        "initial_days": 30,
        "calendar_type": "calendar",
        "extension_days": 0,
        "ack_business_days": None,
        "max_total_days": 30,
    },
    "privacy_act_au": {
        "name": "Privacy Act (AU)",
        "basis": "heuristic",
        "source": "APP 12.4 says \"reasonable period\" (30 days is OAIC guidance); the +30d extension is a heuristic",
        "initial_days": 30,
        "calendar_type": "calendar",
        "extension_days": 30,
        "ack_business_days": None,
        "max_total_days": 60,
    },
    "pipl": {
        "name": "PIPL",
        "basis": "heuristic",
        "source": "PIPL Art. 50 says \"timely\"; 15+15 days is a heuristic",
        "initial_days": 15,
        "calendar_type": "calendar",
        "extension_days": 15,
        "ack_business_days": None,
        "max_total_days": 30,
    },
    "uk_gdpr": {
        "name": "UK GDPR",
        "basis": "statutory",
        "source": "UK GDPR Art. 12(3)",
        "initial_days": 30,
        "calendar_type": "calendar",
        "extension_days": 60,
        "ack_business_days": None,
        "max_total_days": 90,
    },
}


class InputError(Exception):
    """Unusable input: reported on one line, exit 2."""


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def parse_day(text: str, label: str) -> date:
    try:
        return date.fromisoformat(text[:10])
    except (ValueError, TypeError):
        raise InputError(f"{label} must be YYYY-MM-DD, got {text!r}")


def load_data(data_file: str, must_exist: bool = True) -> Dict:
    """Load DSR data from a JSON file; raise InputError when unusable."""
    path = Path(data_file)
    if not path.exists():
        if must_exist:
            raise InputError(f"data file not found: {data_file} (create it with the 'add' command)")
        return {"requests": [], "next_id": 1}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read {data_file} as JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("requests"), list):
        raise InputError(f"{data_file} is not a DSR data file (expected an object with a 'requests' list)")
    for i, r in enumerate(data["requests"]):
        need = ("id", "type", "regulation", "subject", "status", "received_date")
        if not isinstance(r, dict) or any(k not in r for k in need):
            raise InputError(f"{data_file}: request #{i + 1} is missing one of {', '.join(need)}")
        if r["regulation"] not in REGULATION_DEADLINES:
            raise InputError(f"{data_file}: request {r['id']} has unknown regulation {r['regulation']!r}")
        parse_day(str(r["received_date"]), f"{r['id']} received_date")
    data.setdefault("next_id", len(data["requests"]) + 1)
    return data


def save_data(data: Dict, data_file: str) -> None:
    """Save DSR data to JSON file."""
    with open(data_file, "w") as f:
        json.dump(data, f, indent=2, default=str)


def calculate_deadline(received_date: str, regulation: str, today: date,
                       is_extended: bool = False) -> Dict:
    """Calculate deadline based on regulation and extension status (day precision)."""
    reg = REGULATION_DEADLINES[regulation]
    received = parse_day(received_date, "received_date")
    initial_deadline = received + timedelta(days=reg["initial_days"])
    final_deadline = received + timedelta(days=reg["max_total_days"]) \
        if is_extended and reg["extension_days"] > 0 else initial_deadline
    remaining = (final_deadline - today).days

    ack_deadline = None
    ack_remaining = None
    if reg["ack_business_days"]:
        ack_date = received
        added = 0
        while added < reg["ack_business_days"]:  # weekends skipped, public holidays are not
            ack_date += timedelta(days=1)
            if ack_date.weekday() < 5:
                added += 1
        ack_deadline = ack_date.isoformat()
        ack_remaining = (ack_date - today).days

    return {
        "initial_deadline": initial_deadline.isoformat(),
        "final_deadline": final_deadline.isoformat(),
        "days_remaining": remaining,
        "is_overdue": remaining < 0,
        "ack_deadline": ack_deadline,
        "ack_days_remaining": ack_remaining,
        # an extension has to be notified inside the initial period
        "extension_available": (not is_extended and reg["extension_days"] > 0
                                and today <= initial_deadline),
        "extension_days": reg["extension_days"],
    }


def add_request(data: Dict, request_type: str, regulation: str,
                subject: str, email: str, today: date) -> Dict:
    """Add a new DSR to the tracker."""
    if not subject.strip():
        raise InputError("--subject must not be empty")
    if not EMAIL_RE.match(email):
        raise InputError(f"--email {email!r} is not an email address")
    req_id = f"DSR-{data['next_id']:04d}"
    received = today.isoformat()
    info = calculate_deadline(received, regulation, today)
    reg = REGULATION_DEADLINES[regulation]
    request = {
        "id": req_id,
        "type": request_type,
        "regulation": regulation,
        "regulation_name": reg["name"],
        "subject": subject,
        "email": email,
        "status": "received",
        "received_date": received,
        "initial_deadline": info["initial_deadline"],
        "final_deadline": info["final_deadline"],
        "ack_deadline": info["ack_deadline"],
        "deadline_basis": f"{reg['basis']}: {reg['source']}",
        "is_extended": False,
        "status_history": [{"status": "received", "date": received, "note": "Request logged"}],
    }
    data["requests"].append(request)
    data["next_id"] += 1
    return request


def update_status(data: Dict, req_id: str, new_status: str, today: date, note: str = "") -> Dict:
    """Update the status of a DSR."""
    for req in data["requests"]:
        if req["id"] != req_id:
            continue
        reg = REGULATION_DEADLINES[req["regulation"]]
        if new_status == "extended":
            if req.get("is_extended"):
                raise InputError(f"{req_id} is already extended")
            if reg["extension_days"] == 0:
                raise InputError(f"{reg['name']} has no extension: {req_id} must be answered by {calculate_deadline(req['received_date'], req['regulation'], today)['initial_deadline']}")
            initial = calculate_deadline(req["received_date"], req["regulation"], today)["initial_deadline"]
            if today > parse_day(initial, "initial_deadline"):
                raise InputError(f"{req_id}: the extension had to be notified by {initial}; it can no longer be claimed")
        old = req["status"]
        req["status"] = new_status
        if new_status == "extended":
            req["is_extended"] = True
            req["final_deadline"] = calculate_deadline(req["received_date"], req["regulation"], today, True)["final_deadline"]
        req.setdefault("status_history", []).append(
            {"status": new_status, "date": today.isoformat(), "note": note or f"Status changed from {old}"})
        return req
    raise InputError(f"request {req_id} not found")


def fix_for(r: Dict) -> str:
    """Concrete next step for an overdue request."""
    rid = r["id"]
    base = (f"Answer {r['subject']} today, then run: dsr_tracker.py update --id {rid} --status completed "
            f"--note \"<what was sent>\"; record why it was late")
    if r.get("extension_available"):
        base = f"Still inside the initial period: notify the subject and run update --id {rid} --status extended"
    return base


def list_requests(data: Dict, today: date, overdue_only: bool = False) -> List[Dict]:
    """List requests with current deadline status."""
    results = []
    for req in data["requests"]:
        if req["status"] in ("completed", "denied"):
            if not overdue_only:
                results.append({**req, "days_remaining": None, "is_overdue": False,
                                "regulation_name": REGULATION_DEADLINES[req["regulation"]]["name"]})
            continue
        info = calculate_deadline(req["received_date"], req["regulation"], today, req.get("is_extended", False))
        if overdue_only and not info["is_overdue"]:
            continue
        enriched = {**req, "final_deadline": info["final_deadline"], "days_remaining": info["days_remaining"], "is_overdue": info["is_overdue"],
                    "ack_days_remaining": info["ack_days_remaining"],
                    "extension_available": info["extension_available"],
                    "regulation_name": REGULATION_DEADLINES[req["regulation"]]["name"]}
        if enriched["is_overdue"]:
            enriched["fix"] = fix_for(enriched)
        results.append(enriched)
    return results


def generate_dashboard(data: Dict, today: date) -> Dict:
    """Generate dashboard summary with alerts."""
    all_requests = list_requests(data, today)
    open_requests = [r for r in all_requests if r["status"] not in ("completed", "denied")]
    overdue = [r for r in open_requests if r["is_overdue"]]
    urgent = [r for r in open_requests if not r["is_overdue"] and r["days_remaining"] <= 7]
    by_regulation: Dict[str, int] = {}
    by_type: Dict[str, int] = {}
    for r in open_requests:
        by_regulation[r["regulation_name"]] = by_regulation.get(r["regulation_name"], 0) + 1
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    ordered = sorted(overdue, key=lambda r: r["days_remaining"])
    actions = [f"{r['id']}: {r['fix']}" for r in ordered[:3]]
    if len(actions) < 3:
        actions += [f"{r['id']}: due in {r['days_remaining']} day(s) ({r['regulation_name']}); finish or request the extension"
                    for r in sorted(urgent, key=lambda r: r["days_remaining"])[: 3 - len(actions)]]
    return {
        "as_of": today.isoformat(),
        "read": {"requests": len(all_requests), "open": len(open_requests)},
        "verdict": "PASS" if not overdue else f"FIX {len(overdue)} overdue",
        "summary": {
            "total_requests": len(all_requests), "open": len(open_requests),
            "overdue": len(overdue), "urgent_within_7_days": len(urgent),
            "completed": sum(1 for r in all_requests if r["status"] == "completed"),
            "denied": sum(1 for r in all_requests if r["status"] == "denied"),
        },
        "by_regulation": by_regulation,
        "by_type": by_type,
        "overdue_requests": [
            {"id": r["id"], "type": r["type"], "regulation": r["regulation_name"], "subject": r["subject"],
             "due": r["final_deadline"][:10], "days_overdue": abs(r["days_remaining"]),
             "status": r["status"], "fix": r["fix"]} for r in ordered],
        "urgent_requests": [
            {"id": r["id"], "type": r["type"], "regulation": r["regulation_name"], "subject": r["subject"],
             "due": r["final_deadline"][:10], "days_remaining": r["days_remaining"], "status": r["status"]}
            for r in urgent],
        "next_actions": actions,
    }


def format_dashboard_text(d: Dict) -> str:
    s = d["summary"]
    lines = [f"DSR DASHBOARD as of {d['as_of']}: read {d['read']['requests']} request(s), {d['read']['open']} open",
             f"  Overdue: {s['overdue']}   Urgent (<=7d): {s['urgent_within_7_days']}   "
             f"Completed: {s['completed']}   Denied: {s['denied']}"]
    for name, count in d["by_regulation"].items():
        lines.append(f"  open under {name}: {count}")
    for r in d["overdue_requests"]:
        lines.append(f"\nOVERDUE {r['id']} {r['type']} ({r['regulation']}) for {r['subject']}: "
                     f"due {r['due']}, {r['days_overdue']} day(s) late, status {r['status']}")
        lines.append(f"  Fix: {r['fix']}")
    for r in d["urgent_requests"]:
        lines.append(f"\nURGENT {r['id']} {r['type']} ({r['regulation']}) for {r['subject']}: "
                     f"due {r['due']}, {r['days_remaining']} day(s) left")
    if d["next_actions"]:
        lines.append("\nNext actions:")
        lines += [f"  {i}. {a}" for i, a in enumerate(d["next_actions"], 1)]
    lines.append(f"\n{d['verdict']}")
    return "\n".join(lines)


def format_list_text(requests: List[Dict]) -> str:
    if not requests:
        return "No requests found.\n\nPASS"
    lines = [f"{'ID':<10} {'Type':<18} {'Regulation':<18} {'Subject':<20} {'Status':<11} Days left"]
    for r in requests:
        days = r.get("days_remaining")
        days_str = "-" if days is None else (f"OVERDUE {abs(days)}d" if r["is_overdue"] else str(days))
        lines.append(f"{r['id']:<10} {r['type']:<18} {r['regulation_name']:<18} {r['subject'][:20]:<20} {r['status']:<11} {days_str}")
        if r.get("fix"):
            lines.append(f"           Fix: {r['fix']}")
    n = sum(1 for r in requests if r["is_overdue"])
    lines.append(f"\n{'FIX ' + str(n) + ' overdue' if n else 'PASS'}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Data Subject Request lifecycle tracker. Exit 0 clean, 1 overdue requests, 2 unusable input.")
    sub = parser.add_subparsers(dest="command", help="Command to execute")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    common.add_argument("--json", action="store_true", help="Alias for --format json")
    common.add_argument("--data-file", default=DEFAULT_DATA_FILE, help=f"Path to data file (default {DEFAULT_DATA_FILE})")
    common.add_argument("--today", default=None, help="Treat this YYYY-MM-DD as today (default: system date)")

    p = sub.add_parser("add", help="Add a new DSR (creates the data file if missing)", parents=[common])
    p.add_argument("--type", required=True, choices=REQUEST_TYPES, help="Request type")
    p.add_argument("--regulation", required=True, choices=list(REGULATION_DEADLINES), help="Applicable regulation")
    p.add_argument("--subject", required=True, help="Data subject name")
    p.add_argument("--email", required=True, help="Data subject email")
    p = sub.add_parser("list", help="List DSRs", parents=[common])
    p.add_argument("--overdue", action="store_true", help="Show overdue only")
    p = sub.add_parser("update", help="Update DSR status", parents=[common])
    p.add_argument("--id", required=True, help="Request ID (e.g., DSR-0001)")
    p.add_argument("--status", required=True, choices=VALID_STATUSES, help="New status")
    p.add_argument("--note", default="", help="Optional note")
    sub.add_parser("dashboard", help="Show dashboard summary", parents=[common])

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(2)
    as_json = args.json or args.format == "json"

    try:
        today = parse_day(args.today, "--today") if args.today else date.today()
        data = load_data(args.data_file, must_exist=args.command != "add")
        code = 0
        if args.command == "add":
            r = add_request(data, args.type, args.regulation, args.subject, args.email, today)
            save_data(data, args.data_file)
            if as_json:
                print(json.dumps(r, indent=2))
            else:
                print(f"Created {r['id']}: {r['type']} ({r['regulation_name']}) for {r['subject']} <{r['email']}>")
                print(f"  Respond by: {r['initial_deadline'][:10]}  [{r['deadline_basis']}]")
                if r["ack_deadline"]:
                    print(f"  Acknowledge by: {r['ack_deadline'][:10]} (business days, weekends skipped, holidays not)")
                print("\nPASS")
        elif args.command == "list":
            rows = list_requests(data, today, args.overdue)
            code = 1 if any(r["is_overdue"] for r in rows) else 0
            print(json.dumps(rows, indent=2) if as_json else format_list_text(rows))
        elif args.command == "update":
            r = update_status(data, args.id, args.status, today, args.note)
            save_data(data, args.data_file)
            if as_json:
                print(json.dumps(r, indent=2))
            else:
                print(f"Updated {r['id']}: status -> {r['status']}")
                if args.status == "extended":
                    print(f"  Extended deadline: {r['final_deadline'][:10]}")
                print("\nPASS")
        else:
            d = generate_dashboard(data, today)
            code = 1 if d["summary"]["overdue"] else 0
            print(json.dumps(d, indent=2) if as_json else format_dashboard_text(d))
        sys.exit(code)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
