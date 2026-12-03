#!/usr/bin/env python3
"""
Data Subject Rights Tracker

Tracks and manages data subject rights requests under GDPR Articles 15-22.
Monitors deadlines, generates response templates, and produces compliance reports.

The ledger is a JSON file (--data-file, default dsr_requests.json in the current
directory). Deadlines follow Art. 12(3): one calendar month from receipt, extendable
once by two further months for complex or numerous requests, and the subject must be
told of the extension (with reasons) within the first month.

Usage:
    python3 data_subject_rights_tracker.py add --type access --subject "Jane Roe" --email jane@example.org
    python3 data_subject_rights_tracker.py list [--overdue]
    python3 data_subject_rights_tracker.py status --id DSR-202612-0001 [--update extended --note "reason"]
    python3 data_subject_rights_tracker.py report [--format json]
    python3 data_subject_rights_tracker.py template --id DSR-202612-0001
    python3 data_subject_rights_tracker.py types

Exit codes: 0 ok / no overdue requests, 1 report found overdue or late requests,
2 unusable input (missing or corrupt ledger, unknown request ID, bad arguments).
"""

import argparse
import calendar
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4


# GDPR Articles for each right
RIGHTS_TYPES = {
    "access": {
        "article": "Art. 15",
        "name": "Right of Access",
        "deadline_months": 1,
        "description": "Data subject has the right to obtain confirmation of processing and access to their data",
        "response_includes": [
            "Purposes of processing",
            "Categories of personal data",
            "Recipients or categories of recipients",
            "Retention period or criteria",
            "Right to lodge complaint",
            "Source of data (if not collected from subject)",
            "Existence of automated decision-making"
        ]
    },
    "rectification": {
        "article": "Art. 16",
        "name": "Right to Rectification",
        "deadline_months": 1,
        "description": "Data subject has the right to have inaccurate personal data corrected",
        "response_includes": [
            "Confirmation of correction",
            "Details of corrected data",
            "Notification to recipients"
        ]
    },
    "erasure": {
        "article": "Art. 17",
        "name": "Right to Erasure (Right to be Forgotten)",
        "deadline_months": 1,
        "description": "Data subject has the right to have their personal data erased",
        "grounds": [
            "Data no longer necessary for original purpose",
            "Consent withdrawn",
            "Objection to processing (no overriding grounds)",
            "Unlawful processing",
            "Legal obligation to erase",
            "Data collected from child"
        ],
        "exceptions": [
            "Freedom of expression",
            "Legal obligation to retain",
            "Public health reasons",
            "Archiving in public interest",
            "Legal claims"
        ]
    },
    "restriction": {
        "article": "Art. 18",
        "name": "Right to Restriction of Processing",
        "deadline_months": 1,
        "description": "Data subject has the right to restrict processing of their data",
        "grounds": [
            "Accuracy contested (during verification)",
            "Processing is unlawful (erasure opposed)",
            "Controller no longer needs data (subject needs for legal claims)",
            "Objection pending verification"
        ]
    },
    "portability": {
        "article": "Art. 20",
        "name": "Right to Data Portability",
        "deadline_months": 1,
        "description": "Data subject has the right to receive their data in a portable format",
        "conditions": [
            "Processing based on consent or contract",
            "Processing carried out by automated means"
        ],
        "format_requirements": [
            "Structured format",
            "Commonly used format",
            "Machine-readable format"
        ]
    },
    "objection": {
        "article": "Art. 21",
        "name": "Right to Object",
        "deadline_months": 1,
        "description": "Data subject has the right to object to processing",
        "applies_to": [
            "Processing based on legitimate interests",
            "Processing for direct marketing",
            "Processing for research/statistics"
        ]
    },
    "automated": {
        "article": "Art. 22",
        "name": "Rights Related to Automated Decision-Making",
        "deadline_months": 1,
        "description": "Data subject has the right not to be subject to solely automated decisions",
        "includes": [
            "Right to human intervention",
            "Right to express point of view",
            "Right to contest decision"
        ]
    }
}

# Request statuses
STATUSES = {
    "received": "Request received, pending identity verification",
    "verified": "Identity verified, processing request",
    "in_progress": "Gathering data / processing request",
    "pending_info": "Awaiting additional information from subject",
    "extended": "Deadline extended (complex request)",
    "completed": "Request completed and response sent",
    "refused": "Request refused (with justification)",
    "escalated": "Escalated to DPO/legal"
}


class LedgerError(Exception):
    """Unusable ledger or arguments (exit 2)."""


def add_months(d: datetime, months: int) -> datetime:
    """Same day N calendar months later, clamped to month end (Art. 12(3) 'one month')."""
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def parse_dt(value, field: str, req_id: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise LedgerError(f"request {req_id}: cannot read date {field}={value!r}")


CLOSED = ("completed", "refused")


class RightsTracker:
    """Manages data subject rights requests stored in a JSON ledger."""

    def __init__(self, data_file: str, must_exist: bool = True):
        self.data_file = Path(data_file)
        self.requests = self._load_requests(must_exist)

    def _load_requests(self, must_exist: bool) -> Dict:
        if not self.data_file.exists():
            if must_exist:
                raise LedgerError(f"ledger not found: {self.data_file} (create it with the add command)")
            return {"requests": [], "metadata": {"created": datetime.now().isoformat()}}
        try:
            data = json.loads(self.data_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise LedgerError(f"cannot read ledger {self.data_file}: {e}")
        if not isinstance(data, dict) or not isinstance(data.get("requests"), list):
            raise LedgerError(f"{self.data_file} is not a ledger: expected an object with a 'requests' list")
        data.setdefault("metadata", {})
        for i, r in enumerate(data["requests"]):
            if not isinstance(r, dict) or not {"id", "type", "status", "dates", "subject"} <= set(r) \
                    or not isinstance(r["dates"], dict) or "deadline" not in r["dates"] or "received" not in r["dates"]:
                raise LedgerError(f"{self.data_file}: request #{i + 1} is missing id/type/status/subject/dates(received, deadline)")
            if r["status"] not in STATUSES:
                raise LedgerError(f"request {r['id']}: unknown status {r['status']!r}")
        return data

    def _save_requests(self):
        self.requests["metadata"]["updated"] = datetime.now().isoformat()
        self.data_file.write_text(json.dumps(self.requests, indent=2), encoding="utf-8")

    def _generate_id(self) -> str:
        prefix = f"DSR-{datetime.now().strftime('%Y%m')}-"
        used = [int(m.group(1)) for r in self.requests["requests"]
                if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", r["id"]))]
        return f"{prefix}{(max(used) if used else 0) + 1:04d}"

    def add_request(self, right_type, subject_name, subject_email, details="") -> Dict:
        if right_type not in RIGHTS_TYPES:
            raise LedgerError(f"invalid right type; use one of: {', '.join(RIGHTS_TYPES)}")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", subject_email):
            raise LedgerError(f"invalid email address: {subject_email!r}")
        if not subject_name.strip():
            raise LedgerError("subject name is empty")
        info = RIGHTS_TYPES[right_type]
        now = datetime.now()
        request = {
            "id": self._generate_id(), "type": right_type, "article": info["article"],
            "right_name": info["name"],
            "subject": {"name": subject_name, "email": subject_email, "verified": False},
            "details": details, "status": "received", "status_description": STATUSES["received"],
            "dates": {"received": now.isoformat(),
                      "deadline": add_months(now, info["deadline_months"]).isoformat(),
                      "verified": None, "completed": None},
            "notes": [], "response": None,
        }
        self.requests["requests"].append(request)
        self._save_requests()
        return request

    def update_status(self, request_id, new_status, note="") -> Dict:
        req = self.get_request(request_id)
        if req is None:
            raise LedgerError(f"request not found: {request_id}")
        if new_status not in STATUSES:
            raise LedgerError(f"invalid status; use one of: {', '.join(STATUSES)}")
        now = datetime.now().isoformat()
        if new_status == "extended":
            if req["status"] in CLOSED:
                raise LedgerError(f"{request_id} is already closed; it cannot be extended")
            if req["dates"].get("extended"):
                raise LedgerError(f"{request_id} was already extended once; Art. 12(3) allows one extension of two further months")
            if not note.strip():
                raise LedgerError("--note is required when extending: record the complexity/number-of-requests reason that you must give the subject (Art. 12(3))")
            req["dates"]["deadline"] = add_months(parse_dt(req["dates"]["deadline"], "deadline", request_id), 2).isoformat()
            req["dates"]["extended"] = now
        if new_status == "verified":
            req["subject"]["verified"] = True
            req["dates"]["verified"] = now
        if new_status in CLOSED:
            req["dates"]["completed"] = now
        req["status"] = new_status
        req["status_description"] = STATUSES[new_status]
        if note:
            req["notes"].append({"timestamp": now, "note": note})
        self._save_requests()
        return req

    def get_request(self, request_id) -> Optional[Dict]:
        return next((r for r in self.requests["requests"] if r["id"] == request_id), None)

    def list_requests(self, status_filter=None, overdue_only=False) -> List[Dict]:
        results, now = [], datetime.now()
        for req in self.requests["requests"]:
            if status_filter and req["status"] != status_filter:
                continue
            deadline = parse_dt(req["dates"]["deadline"], "deadline", req["id"])
            is_overdue = deadline < now and req["status"] not in CLOSED
            if overdue_only and not is_overdue:
                continue
            results.append({**req, "is_overdue": is_overdue,
                            "days_remaining": 0 if is_overdue or req["status"] in CLOSED else (deadline - now).days})
        return results

    def generate_report(self) -> Dict:
        now = datetime.now()
        reqs = self.requests["requests"]
        overdue, due_soon, late, on_time, issues = [], [], [], 0, []
        response_days = []
        for r in reqs:
            deadline = parse_dt(r["dates"]["deadline"], "deadline", r["id"])
            if r["status"] in CLOSED:
                done = r["dates"].get("completed")
                if not done:
                    issues.append({"id": r["id"], "issue": f"status {r['status']} but no completion date recorded",
                                   "fix": f"python3 data_subject_rights_tracker.py status --id {r['id']} --update {r['status']} --note \"date of reply\""})
                    continue
                cd = parse_dt(done, "completed", r["id"])
                if cd <= deadline:
                    on_time += 1
                else:
                    late.append({"id": r["id"], "type": r["type"], "days_late": (cd - deadline).days})
                response_days.append((cd - parse_dt(r["dates"]["received"], "received", r["id"])).days)
            elif deadline < now:
                overdue.append({"id": r["id"], "type": r["type"], "article": r.get("article"),
                                "subject": r["subject"]["name"], "deadline": deadline.date().isoformat(),
                                "days_overdue": (now - deadline).days,
                                "fix": f"Reply now and record it: status --id {r['id']} --update completed. Overdue replies breach Art. 12(3)."})
            elif (deadline - now).days <= 7:
                due_soon.append({"id": r["id"], "type": r["type"], "subject": r["subject"]["name"],
                                 "deadline": deadline.date().isoformat(), "days_left": (deadline - now).days})
            if r["status"] == "extended" and not r.get("notes"):
                issues.append({"id": r["id"], "issue": "extended with no recorded reason (Art. 12(3) requires telling the subject why within one month)",
                               "fix": f"Add a note: status --id {r['id']} --note \"reason given to subject\""})
        closed = on_time + len(late)
        by_status = {k: sum(1 for r in reqs if r["status"] == k) for k in STATUSES}
        by_type = {k: sum(1 for r in reqs if r["type"] == k) for k in RIGHTS_TYPES}
        findings = len(overdue) + len(late) + len(issues)
        actions = [f"{o['id']}: {o['fix']}" for o in overdue][:3]
        actions += [f"{i['id']}: {i['fix']}" for i in issues][:max(0, 3 - len(actions))]
        verdict = (f"FIX {findings} issues: {len(overdue)} overdue, {len(late)} answered late, {len(issues)} ledger gaps"
                   if findings else f"PASS: {len(reqs)} requests, none overdue")
        return {
            "report_date": now.isoformat(),
            "verdict": verdict,
            "requests_read": len(reqs),
            "summary": {"total_requests": len(reqs), "open_requests": sum(1 for r in reqs if r["status"] not in CLOSED),
                        "overdue_requests": len(overdue),
                        "on_time_rate_percent": round(on_time / closed * 100, 1) if closed else None},
            "by_status": by_status, "by_type": by_type,
            "overdue": overdue, "due_within_7_days": due_soon, "answered_late": late, "ledger_issues": issues,
            "performance": {"completed_on_time": on_time, "completed_late": len(late),
                            "average_response_days": round(sum(response_days) / len(response_days), 1) if response_days else None},
            "next_actions": actions,
        }

    def generate_response_template(self, request_id) -> str:
        req = self.get_request(request_id)
        if not req:
            raise LedgerError(f"request not found: {request_id}")
        info = RIGHTS_TYPES.get(req["type"], {})
        t = f"""Subject: Response to your {info.get('name', 'data subject')} request ({req['id']})

Dear {req['subject']['name']},

Thank you for your request of {str(req['dates']['received'])[:10]} under {info.get('article', 'the GDPR')}. We respond as follows.

[RESPONSE DETAILS]
"""
        if req["type"] == "access":
            t += "\nInformation required by Art. 15(1)-(2):\n" + "".join(
                f"{i}. {x}: [fill in]\n" for i, x in enumerate(info["response_includes"], 1))
            t += "\nEnclosed: a copy of your personal data (Art. 15(3)).\n"
        elif req["type"] == "erasure":
            t += "\nWe have erased your personal data except where an Art. 17(3) exception applies:\n" + "".join(
                f"- {x}\n" for x in info["exceptions"]) + "[delete the exceptions that do not apply]\nRecipients informed of the erasure (Art. 19): [list]\n"
        elif req["type"] == "portability":
            t += "\nEnclosed is your data in a structured, commonly used, machine-readable format ([JSON/CSV]). You may transmit it to another controller (Art. 20).\n"
        else:
            t += "\n" + info.get("description", "") + "\n"
        t += f"""
If you are not satisfied you may lodge a complaint with a supervisory authority: [authority name and address].
Questions: [DPO or contact e-mail].

Yours sincerely,
[CONTROLLER NAME]
Reference: {req['id']}
"""
        return t


def print_table(rows):
    if not rows:
        print("No requests found.")
        return
    print(f"{'ID':<20} {'Type':<15} {'Subject':<20} {'Status':<12} {'Deadline':<11} Overdue")
    for r in rows:
        print(f"{r['id']:<20} {r['type']:<15} {r['subject']['name'][:20]:<20} {r['status']:<12} {str(r['dates']['deadline'])[:10]:<11} {'YES' if r['is_overdue'] else ''}")


def print_report(rep):
    s = rep["summary"]
    print(f"DSR LEDGER REPORT  (read {rep['requests_read']} requests)")
    rate = "n/a (no closed requests)" if s["on_time_rate_percent"] is None else f"{s['on_time_rate_percent']}%"
    print(f"Open: {s['open_requests']}   Overdue: {s['overdue_requests']}   Answered on time: {rate}")
    for o in rep["overdue"]:
        print(f"\nOVERDUE {o['id']} {o['type']} ({o['article']}) for {o['subject']}: due {o['deadline']}, {o['days_overdue']} days late\n  fix: {o['fix']}")
    for d in rep["due_within_7_days"]:
        print(f"\nDUE SOON {d['id']} {d['type']} for {d['subject']}: due {d['deadline']} ({d['days_left']} days left)")
    for l in rep["answered_late"]:
        print(f"\nLATE {l['id']} {l['type']}: answered {l['days_late']} days after the deadline")
    for i in rep["ledger_issues"]:
        print(f"\nGAP {i['id']}: {i['issue']}\n  fix: {i['fix']}")
    if rep["next_actions"]:
        print("\nNext actions:")
        for n, a in enumerate(rep["next_actions"], 1):
            print(f"  {n}. {a}")
    print("\n" + rep["verdict"])


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-file", default=argparse.SUPPRESS, help="ledger path (default dsr_requests.json)")
    common.add_argument("--format", choices=["text", "json"], default=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="alias for --format json")
    parser = argparse.ArgumentParser(description="Track data subject rights requests (GDPR Arts. 15-22)", parents=[common])
    sub = parser.add_subparsers(dest="command")
    a = sub.add_parser("add", help="add a request", parents=[common])
    a.add_argument("--type", "-t", required=True, choices=RIGHTS_TYPES.keys())
    a.add_argument("--subject", "-s", required=True)
    a.add_argument("--email", "-e", required=True)
    a.add_argument("--details", "-d", default="")
    l = sub.add_parser("list", help="list requests", parents=[common])
    l.add_argument("--status", choices=STATUSES.keys())
    l.add_argument("--overdue", action="store_true")
    st = sub.add_parser("status", help="show or update one request", parents=[common])
    st.add_argument("--id", required=True)
    st.add_argument("--update", choices=STATUSES.keys())
    st.add_argument("--note", default="")
    r = sub.add_parser("report", help="deadline report; exit 1 if overdue or late", parents=[common])
    r.add_argument("--output", "-o")
    t = sub.add_parser("template", help="response letter for a request", parents=[common])
    t.add_argument("--id", required=True)
    sub.add_parser("types", help="list request types", parents=[common])
    return parser


def run(args) -> int:
    fmt = "json" if getattr(args, "json", False) else getattr(args, "format", "text")
    data_file = getattr(args, "data_file", "dsr_requests.json")
    cmd = args.command
    if cmd == "types":
        if fmt == "json":
            print(json.dumps(RIGHTS_TYPES, indent=2))
        else:
            for k, i in RIGHTS_TYPES.items():
                print(f"{k:<14} {i['article']:<8} {i['name']}  (one month, Art. 12(3))")
        return 0
    tracker = RightsTracker(data_file, must_exist=(cmd != "add"))
    if cmd == "add":
        req = tracker.add_request(args.type, args.subject, args.email, args.details)
        if fmt == "json":
            print(json.dumps(req, indent=2))
        else:
            print(f"Request created: {req['id']}\nType: {req['right_name']} ({req['article']})\nDeadline: {req['dates']['deadline'][:10]}\nPASS")
        return 0
    if cmd == "list":
        rows = tracker.list_requests(args.status, args.overdue)
        print(json.dumps(rows, indent=2)) if fmt == "json" else print_table(rows)
        return 0
    if cmd == "status":
        req = tracker.update_status(args.id, args.update, args.note) if args.update else tracker.get_request(args.id)
        if req is None:
            raise LedgerError(f"request not found: {args.id}")
        print(json.dumps(req, indent=2))
        return 0
    if cmd == "report":
        if not tracker.requests["requests"]:
            raise LedgerError(f"ledger {data_file} has no requests; nothing to report")
        rep = tracker.generate_report()
        text = json.dumps(rep, indent=2)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
            print(f"Report written to {args.output}\n{rep['verdict']}")
        elif fmt == "json":
            print(text)
        else:
            print_report(rep)
        return 1 if (rep["overdue"] or rep["answered_late"] or rep["ledger_issues"]) else 0
    if cmd == "template":
        print(tracker.generate_response_template(args.id))
        return 0
    return 2


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        return run(args)
    except LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
