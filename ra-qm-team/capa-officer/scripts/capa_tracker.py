#!/usr/bin/env python3
"""CAPA Tracker - status, aging, overdue and record-quality findings for a CAPA log.

Usage:
    python3 capa_tracker.py capas.json
    python3 capa_tracker.py capas.json --format json
    python3 capa_tracker.py capas.json --today 2026-12-01
    python3 capa_tracker.py --sample > capas.json
    python3 capa_tracker.py --demo
    python3 capa_tracker.py --interactive

Exit codes: 0 clean, 1 findings to act on, 2 unusable input.
Standard library only.
"""
import argparse
import json
import sys
from datetime import date, datetime
from enum import Enum

STATUSES = ["Open", "Investigation", "Action Planning", "Implementation",
            "Verification", "Closed - Effective", "Closed - Ineffective"]
SEVERITIES = ["Critical", "Major", "Minor"]
SOURCES = ["Customer Complaint", "Internal Audit", "External Audit", "Nonconformance",
           "Management Review", "Trend Analysis", "Regulatory Feedback", "Other"]
SOURCE_ALIASES = {"COMPLAINT": "Customer Complaint", "AUDIT": "Internal Audit",
                  "EXTERNAL_AUDIT": "External Audit", "NONCONFORMANCE": "Nonconformance",
                  "MANAGEMENT_REVIEW": "Management Review", "TREND_ANALYSIS": "Trend Analysis",
                  "REGULATORY": "Regulatory Feedback", "OTHER": "Other"}
CLOSED = ("Closed - Effective", "Closed - Ineffective")
# Internal heuristic targets (days from open to close), not a regulatory limit.
CYCLE_TARGET = {"Critical": 30, "Major": 60, "Minor": 90}
STALLED_VERIFICATION_DAYS = 120   # internal heuristic
EFFECTIVENESS_FLOOR = 80.0        # internal heuristic, percent
COMPLAINT_SHARE = 0.4             # internal heuristic
INVESTIGATION_BACKLOG = 5         # internal heuristic
AGING = [("0-30 days", 30), ("31-60 days", 60), ("61-90 days", 90), ("91-120 days", 120)]


class InputError(Exception):
    pass


def norm(value, allowed, aliases=None):
    """Map free text (NAME, 'Closed - Effective', 'closed_effective') to a canonical value."""
    if not isinstance(value, str):
        return None
    def squash(t):
        t = t.strip().upper().replace("-", " ").replace("_", " ")
        return "_".join(t.split())
    key = squash(value)
    if aliases and key in aliases:
        return aliases[key]
    for a in allowed:
        if squash(a) == key:
            return a
    return None


def parse_date(text, field):
    try:
        return datetime.strptime(str(text), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ValueError(f"{field} {text!r} is not a YYYY-MM-DD date")


def load_record(raw):
    """Validate one record; raise ValueError with a one-line reason."""
    if not isinstance(raw, dict):
        raise ValueError("record is not an object")
    for req in ("capa_number", "open_date", "target_date", "status", "severity"):
        if raw.get(req) in (None, ""):
            raise ValueError(f"missing required field '{req}'")
    status = norm(raw["status"], STATUSES)
    if not status:
        raise ValueError(f"status {raw['status']!r} not one of {STATUSES}")
    severity = norm(raw["severity"], SEVERITIES)
    if not severity:
        raise ValueError(f"severity {raw['severity']!r} not one of {SEVERITIES}")
    source = norm(raw.get("source", "OTHER"), SOURCES, SOURCE_ALIASES)
    if not source:
        raise ValueError(f"source {raw.get('source')!r} not one of {SOURCES}")
    rec = {
        "capa_number": str(raw["capa_number"]), "title": str(raw.get("title") or ""),
        "source": source, "severity": severity, "status": status,
        "owner": str(raw.get("owner") or ""),
        "root_cause": str(raw.get("root_cause") or "").strip(),
        "corrective_action": str(raw.get("corrective_action") or "").strip(),
        "open": parse_date(raw["open_date"], "open_date"),
        "target": parse_date(raw["target_date"], "target_date"),
        "verification": parse_date(raw["verification_date"], "verification_date")
        if raw.get("verification_date") else None,
        "close": parse_date(raw["close_date"], "close_date") if raw.get("close_date") else None,
    }
    return rec


def load_file(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    rows = data.get("capas") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise InputError('expected {"capas": [ ... ]} or a JSON list of CAPA records')
    if not rows:
        raise InputError("the capas list is empty; nothing to analyse")
    return rows


def analyse(rows, today):
    capas, rejected = [], []
    for i, raw in enumerate(rows, 1):
        try:
            capas.append(load_record(raw))
        except ValueError as exc:
            label = raw.get("capa_number", f"record #{i}") if isinstance(raw, dict) else f"record #{i}"
            rejected.append({"record": str(label), "reason": str(exc)})
    if not capas:
        raise InputError("no usable CAPA records: " + "; ".join(
            f"{r['record']}: {r['reason']}" for r in rejected[:3]))

    findings = []

    def add(c, rule, quote, threshold, fix, weight):
        findings.append({"capa": c["capa_number"], "severity": c["severity"], "rule": rule,
                         "quote": quote, "threshold": threshold, "fix": fix, "weight": weight})

    for c in capas:
        is_closed = c["status"] in CLOSED
        end = c["close"] if (is_closed and c["close"]) else today
        c["days_open"] = (end - c["open"]).days
        c["days_overdue"] = (today - c["target"]).days if not is_closed and today > c["target"] else 0
        n = c["capa_number"]
        if c["target"] < c["open"]:
            add(c, "target-before-open", f"open_date {c['open']}, target_date {c['target']}",
                "target_date >= open_date",
                f"Correct target_date for {n} to a date on or after {c['open']}.", 2)
        if c["days_overdue"]:
            add(c, "overdue", f"{n} status '{c['status']}', target_date {c['target']}, {c['days_overdue']} days past",
                "open CAPA past target_date",
                f"Escalate to the process owner; either close by a new justified target date or record the extension "
                f"reason in the CAPA record for {n}." + (" Critical: notify management now." if c["severity"] == "Critical" else ""),
                0 if c["severity"] == "Critical" else 1)
        if not is_closed and c["days_open"] > CYCLE_TARGET[c["severity"]] * 2 and not c["days_overdue"]:
            add(c, "age-over-twice-severity-target", f"{n} open {c['days_open']} days ({c['severity']})",
                f"internal heuristic: {CYCLE_TARGET[c['severity']]} days target for {c['severity']}",
                f"Review {n} at the next CAPA board and confirm the target_date is realistic.", 3)
        if c["status"] in ("Action Planning", "Implementation", "Verification") + CLOSED and not c["root_cause"]:
            add(c, "no-root-cause", f"{n} is '{c['status']}' with an empty root_cause",
                "root cause documented before action planning (ISO 13485:2016 8.5.2)",
                f"Record the validated root cause for {n} (see references/rca-methodologies.md).", 1)
        if c["status"] in ("Implementation", "Verification") + CLOSED and not c["corrective_action"]:
            add(c, "no-corrective-action", f"{n} is '{c['status']}' with an empty corrective_action",
                "action defined before implementation/verification",
                f"Record the corrective action taken for {n}.", 1)
        if is_closed and not c["close"]:
            add(c, "closed-without-close-date", f"{n} status '{c['status']}', no close_date",
                "closed CAPA needs close_date",
                f"Add close_date to {n}; cycle time cannot be computed without it.", 1)
        if is_closed and c["close"] and c["close"] < c["open"]:
            add(c, "close-before-open", f"open_date {c['open']}, close_date {c['close']}",
                "close_date >= open_date", f"Correct the dates on {n}.", 1)
        if c["status"] == "Closed - Effective" and not c["verification"]:
            add(c, "effective-without-verification-date", f"{n} closed effective, no verification_date",
                "effectiveness check must be dated and evidenced (ISO 13485:2016 8.5.2)",
                f"Add verification_date and attach the evidence for {n}.", 1)
        if c["status"] == "Verification" and c["days_open"] > STALLED_VERIFICATION_DAYS:
            add(c, "stalled-verification", f"{n} in Verification, open {c['days_open']} days",
                f"internal heuristic: >{STALLED_VERIFICATION_DAYS} days",
                f"Complete the effectiveness check for {n} or document why the window is extended.", 2)
        if c["status"] == "Closed - Ineffective":
            add(c, "closed-ineffective", f"{n} closed as ineffective",
                "ineffective CAPA requires re-investigation",
                f"Open a follow-up CAPA referencing {n} and re-run root cause analysis.", 2)

    total = len(capas)
    closed = [c for c in capas if c["status"] in CLOSED]
    open_ = [c for c in capas if c["status"] not in CLOSED]
    overdue = sorted([c for c in capas if c["days_overdue"]], key=lambda c: -c["days_overdue"])
    cycle_rows = [c for c in closed if c["close"] and c["close"] >= c["open"]]
    avg_cycle = round(sum(c["days_open"] for c in cycle_rows) / len(cycle_rows), 1) if cycle_rows else None
    eff = sum(1 for c in closed if c["status"] == "Closed - Effective")
    effectiveness = round(eff / len(closed) * 100, 1) if closed else None
    if effectiveness is not None and effectiveness < EFFECTIVENESS_FLOOR:
        findings.append({"capa": "(program)", "severity": "Program", "rule": "low-effectiveness-rate",
                         "quote": f"{eff} of {len(closed)} closed CAPAs effective = {effectiveness}%",
                         "threshold": f"internal heuristic: >= {EFFECTIVENESS_FLOOR:.0f}%",
                         "fix": "Sample the ineffective CAPAs and check whether root causes were validated before actions were set.",
                         "weight": 2})
    complaints = [c for c in capas if c["source"] == "Customer Complaint"]
    if total >= 5 and len(complaints) > total * COMPLAINT_SHARE:
        findings.append({"capa": "(program)", "severity": "Program", "rule": "complaint-heavy-source-mix",
                         "quote": f"{len(complaints)} of {total} CAPAs from complaints",
                         "threshold": f"internal heuristic: > {int(COMPLAINT_SHARE*100)}% of CAPAs (min 5 records)",
                         "fix": "Review whether internal audit and trend analysis are catching issues before customers do.",
                         "weight": 3})
    inv = [c for c in open_ if c["status"] == "Investigation"]
    if len(inv) > INVESTIGATION_BACKLOG:
        findings.append({"capa": "(program)", "severity": "Program", "rule": "investigation-backlog",
                         "quote": f"{len(inv)} CAPAs in Investigation",
                         "threshold": f"internal heuristic: > {INVESTIGATION_BACKLOG}",
                         "fix": "Assign additional investigators or prioritise Critical and Major CAPAs first.",
                         "weight": 3})
    for r in rejected:
        findings.append({"capa": r["record"], "severity": "Data", "rule": "record-not-parsed",
                         "quote": r["reason"], "threshold": "record must have capa_number, status, severity, open_date, target_date",
                         "fix": f"Fix record {r['record']} in the source file and rerun; it was excluded from every metric.",
                         "weight": 1})
    findings.sort(key=lambda f: (f["weight"], f["capa"]))

    def count(key, order):
        return {k: sum(1 for c in capas if c[key] == k) for k in order if any(c[key] == k for c in capas)}

    aging = {name: [] for name, _ in AGING}
    aging[">120 days"] = []
    for c in open_:
        for name, hi in AGING:
            if c["days_open"] <= hi:
                aging[name].append(c["capa_number"])
                break
        else:
            aging[">120 days"].append(c["capa_number"])

    actions = []
    for f in findings:
        if f["fix"] not in actions:
            actions.append(f["fix"])
        if len(actions) == 3:
            break
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {
        "verdict": verdict, "as_of": today.isoformat(),
        "read": {"records_parsed": total, "records_rejected": len(rejected)},
        "metrics": {"total": total, "open": len(open_), "closed": len(closed), "overdue": len(overdue),
                    "avg_cycle_days": avg_cycle, "effectiveness_pct": effectiveness,
                    "cycle_basis": f"{len(cycle_rows)} closed CAPAs with valid close_date",
                    "effectiveness_basis": f"{len(closed)} closed CAPAs"},
        "by_status": count("status", STATUSES), "by_severity": count("severity", SEVERITIES),
        "by_source": count("source", SOURCES), "aging_open": aging,
        "overdue": [{"capa": c["capa_number"], "title": c["title"], "severity": c["severity"],
                     "status": c["status"], "days_overdue": c["days_overdue"], "owner": c["owner"]}
                    for c in overdue],
        "findings": findings, "next_actions": actions,
    }


def render_text(r, label=""):
    m = r["metrics"]
    na = lambda v, u="": "n/a (no data)" if v is None else f"{v}{u}"
    L = [f"CAPA STATUS REPORT as of {r['as_of']}{label}",
         f"Read: {r['read']['records_parsed']} records parsed, {r['read']['records_rejected']} rejected", "",
         f"Total {m['total']} | open {m['open']} | closed {m['closed']} | overdue {m['overdue']}",
         f"Avg cycle time: {na(m['avg_cycle_days'], ' days')} ({m['cycle_basis']})",
         f"Effectiveness: {na(m['effectiveness_pct'], '%')} ({m['effectiveness_basis']})", ""]
    for title, d in (("By status", r["by_status"]), ("By severity", r["by_severity"]), ("By source", r["by_source"])):
        L.append(title + ": " + ", ".join(f"{k} {v}" for k, v in d.items()))
    L.append("Open aging: " + ", ".join(f"{k} {len(v)}" for k, v in r["aging_open"].items()))
    if r["overdue"]:
        L += ["", "OVERDUE"]
        L += [f"  {o['capa']:<16} {o['severity']:<8} {o['days_overdue']:>4}d  {o['owner'] or '(no owner)'}  {o['title'][:40]}"
              for o in r["overdue"]]
    if r["findings"]:
        L += ["", "FINDINGS"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['rule']}] {f['capa']}", f"   Input: {f['quote']}",
                  f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "NEXT ACTIONS"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


SAMPLE = {"capas": [
    {"capa_number": "CAPA-2026-001", "title": "Calibration overdue for pH meter",
     "description": "pH meter EQ-042 found 2 months overdue", "source": "AUDIT", "severity": "MAJOR",
     "status": "VERIFICATION", "open_date": "2026-09-15", "target_date": "2026-12-15", "owner": "J. Smith",
     "root_cause": "No trigger for schedule update at equipment purchase",
     "corrective_action": "Updated SOP-EQ-001 to require schedule update"},
    {"capa_number": "CAPA-2026-002", "title": "Labeling error complaint", "source": "COMPLAINT",
     "severity": "CRITICAL", "status": "INVESTIGATION", "open_date": "2026-11-10",
     "target_date": "2026-12-20", "owner": "M. Jones"},
    {"capa_number": "CAPA-2026-003", "title": "Training records incomplete", "source": "AUDIT",
     "severity": "MINOR", "status": "CLOSED_EFFECTIVE", "open_date": "2026-03-10",
     "target_date": "2026-06-10", "close_date": "2026-05-20", "verification_date": "2026-05-18",
     "owner": "A. Brown", "root_cause": "Training matrix not linked to onboarding",
     "corrective_action": "Linked matrix to onboarding checklist"}]}


def interactive_rows():
    rows = []
    print("Enter CAPAs (blank CAPA number to finish).", file=sys.stderr)
    while True:
        try:
            num = input("CAPA Number: ").strip()
        except EOFError:
            break
        if not num:
            break
        rec = {"capa_number": num}
        for key in ("title", "source", "severity", "status", "open_date", "target_date", "owner",
                    "root_cause", "corrective_action", "close_date", "verification_date"):
            try:
                rec[key] = input(f"{key}: ").strip()
            except EOFError:
                break
        rows.append(rec)
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description="CAPA log analysis: metrics, aging, overdue items and record-quality findings. Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="CAPA JSON file ({\"capas\": [...]})")
    p.add_argument("--capas", help="alias for the positional input file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--output", choices=["text", "json"], help="legacy alias for --format")
    p.add_argument("--json", action="store_true", help="legacy alias for --format json")
    p.add_argument("--today", help="as-of date YYYY-MM-DD (default: system date)")
    p.add_argument("--sample", action="store_true", help="print a template CAPA JSON file and exit")
    p.add_argument("--demo", action="store_true", help="analyse the built-in sample; output is labelled DEMO DATA")
    p.add_argument("--interactive", action="store_true", help="enter CAPAs at the prompt")
    a = p.parse_args(argv)
    fmt = "json" if a.json else (a.output or a.format)
    try:
        if a.sample:
            print(json.dumps(SAMPLE, indent=2))
            return 0
        today = parse_date(a.today, "--today") if a.today else date.today()
        path = a.input or a.capas
        label = ""
        if a.demo:
            rows, label = SAMPLE["capas"], "  ** DEMO DATA **"
        elif a.interactive:
            rows = interactive_rows()
            if not rows:
                raise InputError("no CAPAs entered")
        elif path:
            rows = load_file(path)
        else:
            raise InputError("no input: pass a CAPA JSON file, or use --demo / --sample / --interactive")
        result = analyse(rows, today)
    except (InputError, ValueError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if label:
        result["demo"] = True
    print(json.dumps(result, indent=2) if fmt == "json" else render_text(result, label))
    return 0 if not result["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
