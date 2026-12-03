#!/usr/bin/env python3
"""Document Validator - quality documentation compliance checker.

Checks one controlled document's metadata (JSON) against numbering, lifecycle,
date, approval, change-history and 21 CFR Part 11 rules. Every finding quotes
the offending value and gives a concrete fix. All thresholds are internal
heuristics unless a rule names a regulation.

Usage:
    python3 document_validator.py document.json
    python3 document_validator.py --doc document.json --format json
    python3 document_validator.py --sample > template.json
    python3 document_validator.py --interactive

Exit codes: 0 no actionable findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from enum import Enum

KNOWN_FIELDS = {
    "number", "title", "doc_type", "revision", "status", "effective_date",
    "review_date", "author", "approver", "approval_date", "change_history",
    "has_audit_trail", "has_electronic_signature", "signature_components",
}
STR_FIELDS = ["number", "title", "doc_type", "revision", "status", "effective_date",
              "review_date", "author", "approver", "approval_date"]

DOC_NUMBER_PATTERN = r'^([A-Z]{2,4})-(\d{2,3})-(\d{3,4})(?:-([A-Z]|\d{2}))?$'
VALID_PREFIXES = ['QM', 'SOP', 'WI', 'TF', 'POL', 'SPEC', 'PLN', 'RPT']
VALID_CATEGORIES = ['01', '02', '03', '04', '05', '06', '07', '08', '09', '10']
STATUSES = ["Draft", "Under Review", "Approved", "Effective", "Superseded", "Obsolete"]
LIVE = ("Approved", "Effective")
REVIEW_WARN_DAYS = 30  # internal heuristic


class Severity(Enum):
    CRITICAL = "Critical"
    MAJOR = "Major"
    MINOR = "Minor"
    INFO = "Info"


class InputError(Exception):
    pass


def load_document(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON ({e})")
    return check_shape(data, path)


def check_shape(data, label="input"):
    if not isinstance(data, dict):
        raise InputError(f"{label}: expected a JSON object of document metadata")
    if not (set(data) & KNOWN_FIELDS):
        raise InputError(f"{label}: no recognised document fields "
                         f"(expected e.g. number, title, status; see --sample)")
    for k in STR_FIELDS:
        v = data.get(k)
        if v is not None and not isinstance(v, str):
            raise InputError(f"{label}: field '{k}' must be a string, got {type(v).__name__}")
    ch = data.get("change_history")
    if ch is not None and (not isinstance(ch, list) or not all(isinstance(e, dict) for e in ch)):
        raise InputError(f"{label}: 'change_history' must be a list of objects")
    sc = data.get("signature_components")
    if sc is not None and (isinstance(sc, bool) or not isinstance(sc, int)):
        raise InputError(f"{label}: 'signature_components' must be an integer")
    for k in ("has_audit_trail", "has_electronic_signature"):
        if k in data and not isinstance(data[k], bool):
            raise InputError(f"{label}: '{k}' must be true or false")
    return data


def parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d")
    except (ValueError, TypeError):
        return None


class Validator:
    def __init__(self, data, today=None):
        self.d = data
        self.today = today or datetime.now()
        self.findings = []

    def add(self, rule, sev, field, value, message, fix):
        self.findings.append({
            "rule": rule, "severity": sev.value, "field": field,
            "value": value, "message": message, "fix": fix,
        })

    def s(self, k):
        return (self.d.get(k) or "").strip()

    def run(self):
        for fn in (self.number, self.title, self.status, self.dates,
                   self.approvals, self.history, self.electronic):
            fn()
        order = {"Critical": 0, "Major": 1, "Minor": 2, "Info": 3}
        self.findings.sort(key=lambda f: order[f["severity"]])
        return self.findings

    def number(self):
        n = self.s("number")
        if not n:
            self.add("DOC-NUM-001", Severity.CRITICAL, "number", None,
                     "Document number is missing",
                     "Assign the next free number, e.g. SOP-02-001, and record it in the Master List")
            return
        m = re.match(DOC_NUMBER_PATTERN, n)
        if not m:
            self.add("DOC-NUM-002", Severity.MAJOR, "number", n,
                     f"'{n}' does not match PREFIX-CC-SSS[-REV]",
                     "Renumber as PREFIX-CATEGORY-SEQUENCE, e.g. SOP-02-001-A")
            return
        prefix, cat, _seq, _rev = m.groups()
        if prefix not in VALID_PREFIXES:
            self.add("DOC-NUM-003", Severity.MAJOR, "number", n,
                     f"Unknown type prefix '{prefix}'",
                     f"Replace the prefix with one of: {', '.join(VALID_PREFIXES)}")
        elif self.s("doc_type") and self.s("doc_type").upper() != prefix:
            self.add("DOC-NUM-005", Severity.MAJOR, "doc_type", self.s("doc_type"),
                     f"doc_type '{self.s('doc_type')}' disagrees with number prefix '{prefix}'",
                     f"Set doc_type to '{prefix}' or renumber as {self.s('doc_type').upper()}-{cat}-...")
        if cat not in VALID_CATEGORIES:
            self.add("DOC-NUM-004", Severity.MINOR, "number", n,
                     f"Category code '{cat}' is outside 01-10",
                     f"Use a category from 01-10, e.g. {prefix}-02-... for Document Control")

    def title(self):
        t = self.s("title")
        if not t:
            self.add("DOC-TTL-001", Severity.MAJOR, "title", None, "Title is missing",
                     "Add a descriptive title, e.g. 'Document Control Procedure'")
        elif len(t) < 10:
            self.add("DOC-TTL-002", Severity.MINOR, "title", t,
                     f"Title '{t}' is {len(t)} characters (min 10, heuristic)",
                     "Expand it so it identifies the process, e.g. 'Document Control Procedure'")
        elif len(t) > 100:
            self.add("DOC-TTL-003", Severity.MINOR, "title", t[:40] + "...",
                     f"Title is {len(t)} characters (max 100, heuristic)",
                     "Shorten the title to 100 characters or fewer")

    def status(self):
        st = self.s("status")
        if not st:
            self.add("DOC-STS-001", Severity.MAJOR, "status", None, "Status is missing",
                     f"Set status to one of: {', '.join(STATUSES)}")
            return
        if st not in STATUSES:
            self.add("DOC-STS-002", Severity.MAJOR, "status", st, f"Invalid status '{st}'",
                     f"Use one of: {', '.join(STATUSES)}")
        if st == "Effective" and not self.s("effective_date"):
            self.add("DOC-STS-003", Severity.MAJOR, "effective_date", None,
                     "Status is Effective but effective_date is missing",
                     "Add effective_date (YYYY-MM-DD) from the release record")
        if st == "Approved" and not self.s("approval_date"):
            self.add("DOC-STS-004", Severity.MAJOR, "approval_date", None,
                     "Status is Approved but approval_date is missing",
                     "Add approval_date (YYYY-MM-DD) from the signature page")

    def dates(self):
        eff_s, rev_s, app_s = self.s("effective_date"), self.s("review_date"), self.s("approval_date")
        eff = parse_date(eff_s) if eff_s else None
        app = parse_date(app_s) if app_s else None
        for field, raw, parsed, rule in (("effective_date", eff_s, eff, "DOC-DTE-002"),
                                         ("approval_date", app_s, app, "DOC-DTE-007")):
            if raw and not parsed:
                self.add(rule, Severity.MINOR, field, raw, f"{field} '{raw}' is not YYYY-MM-DD",
                         "Rewrite as YYYY-MM-DD, e.g. 2025-01-15")
        if eff and eff > self.today and self.s("status") == "Effective":
            self.add("DOC-DTE-001", Severity.MAJOR, "effective_date", eff_s,
                     f"Status is Effective but effective_date {eff_s} is in the future",
                     "Set status to Approved until the effective date, or correct the date")
        if eff and app and app > eff:
            self.add("DOC-DTE-008", Severity.MAJOR, "approval_date", app_s,
                     f"approval_date {app_s} is after effective_date {eff_s}",
                     "A document cannot be effective before approval; correct one of the dates")
        if rev_s:
            rev = parse_date(rev_s)
            if not rev:
                self.add("DOC-DTE-005", Severity.MINOR, "review_date", rev_s,
                         f"review_date '{rev_s}' is not YYYY-MM-DD", "Rewrite as YYYY-MM-DD")
            elif self.s("status") in ("Superseded", "Obsolete"):
                pass
            elif rev < self.today:
                days = (self.today - rev).days
                self.add("DOC-DTE-003", Severity.MAJOR, "review_date", rev_s,
                         f"Review was due {rev_s}, {days} days ago",
                         f"Run the periodic review now and set review_date to a future date "
                         f"(e.g. {(self.today + timedelta(days=730)).strftime('%Y-%m-%d')} for a 2-year cycle)")
            elif rev < self.today + timedelta(days=REVIEW_WARN_DAYS):
                self.add("DOC-DTE-004", Severity.MINOR, "review_date", rev_s,
                         f"Review due {rev_s}, within {REVIEW_WARN_DAYS} days (heuristic window)",
                         "Schedule the periodic review before that date")
        elif self.s("status") == "Effective":
            self.add("DOC-DTE-006", Severity.MINOR, "review_date", None,
                     "Effective document has no review_date",
                     "Add review_date, typically 1-3 years after effective_date (internal practice)")

    def approvals(self):
        if self.s("status") in LIVE:
            if not self.s("author"):
                self.add("DOC-APR-001", Severity.MAJOR, "author", None,
                         f"{self.s('status')} document has no author",
                         "Record the author as shown on the signature page")
            if not self.s("approver"):
                self.add("DOC-APR-002", Severity.CRITICAL, "approver", None,
                         f"{self.s('status')} document has no approver",
                         "Obtain the approval signature and record the approver's name")
            elif self.s("approver") == self.s("author"):
                self.add("DOC-APR-003", Severity.MAJOR, "approver", self.s("approver"),
                         f"Author and approver are the same person ('{self.s('approver')}')",
                         "Have a second authorised person approve (independent review, internal rule)")

    def history(self):
        h = self.d.get("change_history") or []
        if not h:
            self.add("DOC-CHG-001", Severity.MAJOR, "change_history", None,
                     "Change history is missing",
                     "Add entries {revision, date, description}, starting with 'Initial release'")
            return
        for i, e in enumerate(h, 1):
            for key, rule in (("revision", "DOC-CHG-002"), ("description", "DOC-CHG-003"),
                              ("date", "DOC-CHG-004")):
                if not str(e.get(key) or "").strip():
                    self.add(rule, Severity.MINOR, f"change_history[{i}].{key}", None,
                             f"Change history entry {i} has no {key}",
                             f"Fill in {key} for entry {i} from the change record")
            if e.get("date") and not parse_date(str(e["date"])):
                self.add("DOC-CHG-005", Severity.MINOR, f"change_history[{i}].date", e["date"],
                         f"Entry {i} date '{e['date']}' is not YYYY-MM-DD", "Rewrite as YYYY-MM-DD")
        rev = self.s("revision")
        last = str(h[-1].get("revision") or "").strip()
        if rev and last and rev != last:
            self.add("DOC-CHG-006", Severity.MAJOR, "revision", rev,
                     f"Document revision '{rev}' differs from last history entry '{last}'",
                     f"Add a history entry for revision {rev} or correct 'revision' to {last}")

    def electronic(self):
        d = self.d
        if "has_audit_trail" not in d:
            self.add("P11-AUD-002", Severity.MINOR, "has_audit_trail", None,
                     "has_audit_trail not stated; Part 11 status cannot be judged",
                     "Add has_audit_trail: true or false for this electronic record")
        elif not d["has_audit_trail"]:
            self.add("P11-AUD-001", Severity.MAJOR, "has_audit_trail", False,
                     "Electronic document has no audit trail (21 CFR 11.10(e))",
                     "Enable a secure, time-stamped, computer-generated audit trail in the DMS")
        if d.get("has_electronic_signature"):
            n = d.get("signature_components") or 0
            if n < 2:
                self.add("P11-SIG-001", Severity.CRITICAL, "signature_components", n,
                         f"Electronic signature uses {n} identification component(s); "
                         "21 CFR 11.200(a) requires at least 2 for non-biometric signatures",
                         "Require user ID plus password for every signing event and set signature_components: 2")
        elif self.s("status") in LIVE:
            self.add("P11-SIG-002", Severity.INFO, "has_electronic_signature", False,
                     "Document uses handwritten signatures (informational)",
                     "No action required; if the record is electronic, adopt Part 11 e-signatures")


def build_result(data, today=None):
    f = Validator(data, today).run()
    counts = {k: sum(1 for x in f if x["severity"] == k) for k in ("Critical", "Major", "Minor", "Info")}
    actionable = counts["Critical"] + counts["Major"] + counts["Minor"]
    verdict = "PASS" if actionable == 0 else f"FIX {actionable} issue{'s' if actionable != 1 else ''}"
    nxt = []
    for x in f:
        if x["severity"] != "Info" and len(nxt) < 3:
            nxt.append(f"{x['rule']}: {x['fix']}")
    return {
        "document_number": (data.get("number") or "").strip() or None,
        "validation_date": (today or datetime.now()).strftime("%Y-%m-%d"),
        "fields_read": sorted(set(data) & KNOWN_FIELDS),
        "fields_ignored": sorted(set(data) - KNOWN_FIELDS),
        "verdict": verdict,
        "counts": counts,
        "findings": f,
        "next_actions": nxt,
    }


def format_text(r):
    L = [f"Document: {r['document_number'] or '(no number)'}   validated {r['validation_date']}",
         f"Read {len(r['fields_read'])} fields"
         + (f"; ignored unknown: {', '.join(r['fields_ignored'])}" if r["fields_ignored"] else ""),
         f"Critical {r['counts']['Critical']}  Major {r['counts']['Major']}  "
         f"Minor {r['counts']['Minor']}  Info {r['counts']['Info']}", ""]
    for x in r["findings"]:
        val = f" [{x['field']}={x['value']!r}]" if x["value"] is not None else f" [{x['field']}]"
        L += [f"[{x['severity']}] {x['rule']}{val}", f"  Issue: {x['message']}", f"  Fix:   {x['fix']}"]
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def interactive_data():
    def ask(p):
        return input(p).strip()
    d = {"number": ask("Document Number (e.g., SOP-02-001): "), "title": ask("Title: "),
         "doc_type": ask("Type (QM/SOP/WI/TF/POL/SPEC/PLN/RPT): ").upper(),
         "revision": ask("Revision: "), "status": ask("Status: ")}
    for k, p in (("effective_date", "Effective date YYYY-MM-DD (Enter to skip): "),
                 ("review_date", "Review date YYYY-MM-DD (Enter to skip): "),
                 ("author", "Author (Enter to skip): "), ("approver", "Approver (Enter to skip): ")):
        v = ask(p)
        if v:
            d[k] = v
    d["has_audit_trail"] = ask("Audit trail? (y/n): ").lower() == "y"
    d["has_electronic_signature"] = ask("Electronic signatures? (y/n): ").lower() == "y"
    if d["has_electronic_signature"]:
        n = ask("Signature components: ")
        d["signature_components"] = int(n) if n.isdigit() else 0
    return d


SAMPLE_TEMPLATE = {
    "number": "SOP-02-001", "title": "Document Control Procedure", "doc_type": "SOP",
    "revision": "03", "status": "Effective", "effective_date": "2024-01-15",
    "review_date": "2030-01-15", "author": "J. Smith", "approver": "M. Jones",
    "approval_date": "2024-01-10",
    "change_history": [
        {"revision": "01", "date": "2022-01-01", "description": "Initial release"},
        {"revision": "02", "date": "2023-01-15", "description": "Updated approval workflow"},
        {"revision": "03", "date": "2024-01-15", "description": "Added e-signature requirements"}],
    "has_audit_trail": True, "has_electronic_signature": True, "signature_components": 2,
}


def main(argv=None):
    p = argparse.ArgumentParser(description="Validate one controlled document's metadata (JSON).",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="document metadata JSON file")
    p.add_argument("--doc", "--input", dest="doc", help="document metadata JSON file (same as positional)")
    p.add_argument("--format", choices=["text", "json"], default=None, help="output format (default text)")
    p.add_argument("--output", choices=["text", "json"], default=None, help="legacy alias of --format")
    p.add_argument("--json", action="store_true", help="legacy alias of --format json")
    p.add_argument("--interactive", action="store_true", help="prompt for the fields")
    p.add_argument("--sample", action="store_true", help="print a blank-able JSON template and exit")
    a = p.parse_args(argv)
    fmt = "json" if a.json else (a.format or a.output or "text")

    if a.sample:
        print(json.dumps(SAMPLE_TEMPLATE, indent=2))
        return 0
    try:
        if a.interactive:
            try:
                data = check_shape(interactive_data(), "interactive input")
            except EOFError:
                raise InputError("interactive input ended before all answers were given")
        else:
            path = a.doc or a.input
            if not path:
                raise InputError("no input: pass a document JSON file (see --help, --sample)")
            data = load_document(path)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    r = build_result(data)
    print(json.dumps(r, indent=2) if fmt == "json" else format_text(r))
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
