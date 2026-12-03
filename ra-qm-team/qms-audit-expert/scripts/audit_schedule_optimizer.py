#!/usr/bin/env python3
"""Audit Schedule Optimizer - risk-based internal audit planning (ISO 13485).

Reads a JSON list of QMS processes, reports audit-program findings (overdue,
never audited, repeat findings, uncovered required clauses) and builds a
schedule for the planning horizon.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    audit_schedule_optimizer.py processes.json
    audit_schedule_optimizer.py --processes processes.json --format json
    cat processes.json | audit_schedule_optimizer.py -
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta

# Internal heuristic (not a regulatory requirement): ISO 13485 clause 8.2.4 only
# asks for planned intervals based on process importance and prior results.
INTERVAL_DAYS = {"HIGH": 90, "MEDIUM": 180, "LOW": 365}
RISK_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}

# Processes the SKILL.md audit scope table lists (ISO 13485:2016 clause numbers).
REQUIRED_CLAUSES = [
    ("4.2", "Document Control"), ("5.6", "Management Review"),
    ("6.2", "Training and Competency"), ("7.3", "Design Control"),
    ("7.4", "Purchasing"), ("7.5", "Production Control"),
    ("7.6", "Equipment Calibration"), ("8.2.1", "Customer Feedback"),
    ("8.2.2", "Internal Audit"), ("8.3", "Nonconforming Product"),
    ("8.5", "CAPA"),
]
REPEAT_FINDINGS = 3  # internal heuristic: 3+ prior findings = recurring problem


class InputError(Exception):
    pass


def load(path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError("cannot read %s: %s" % (path, e))
    if not text.strip():
        raise InputError("%s is empty" % path)
    try:
        data = json.loads(text)
    except ValueError as e:
        raise InputError("%s is not valid JSON: %s" % (path, e))
    rows = data.get("processes") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        raise InputError('expected a non-empty "processes" list')
    procs = []
    for i, p in enumerate(rows, 1):
        if not isinstance(p, dict) or not str(p.get("name", "")).strip():
            raise InputError("process #%d needs a non-empty \"name\"" % i)
        risk = str(p.get("risk_level", "")).upper()
        if risk not in INTERVAL_DAYS:
            raise InputError("process %r: risk_level must be HIGH, MEDIUM or LOW (got %r)"
                             % (p["name"], p.get("risk_level")))
        last = p.get("last_audit_date")
        if last in ("", None):
            last = None
        else:
            try:
                last = datetime.strptime(str(last), "%Y-%m-%d").date()
            except ValueError:
                raise InputError("process %r: last_audit_date %r is not YYYY-MM-DD"
                                 % (p["name"], p["last_audit_date"]))
        pf = p.get("previous_findings", 0)
        if isinstance(pf, bool) or not isinstance(pf, int) or pf < 0:
            raise InputError("process %r: previous_findings must be a non-negative integer" % p["name"])
        procs.append({"name": str(p["name"]).strip(), "clause": str(p.get("iso_clause", "")).strip(),
                      "risk": risk, "last": last, "findings": pf})
    return procs


def analyse(procs, today, months, per_month):
    findings, rows = [], []
    for p in procs:
        interval = INTERVAL_DAYS[p["risk"]]
        if p["last"] and p["last"] > today:
            raise InputError("process %r: last_audit_date %s is in the future (today %s)"
                             % (p["name"], p["last"], today))
        if p["last"] is None:
            due, overdue = today, None
            findings.append({
                "rule": "never-audited", "process": p["name"],
                "quote": "last_audit_date missing",
                "detail": "No audit date recorded for %s." % p["name"],
                "fix": "Schedule %s in the first slot below and record the date in the input."
                       % p["name"]})
        else:
            due = p["last"] + timedelta(days=interval)
            overdue = max(0, (today - due).days)
            if overdue:
                findings.append({
                    "rule": "overdue", "process": p["name"],
                    "quote": "last_audit_date %s, %s risk" % (p["last"], p["risk"]),
                    "detail": "%d days past due; %s-risk interval is %d days (internal heuristic), due %s."
                              % (overdue, p["risk"], interval, due),
                    "fix": "Audit %s now (first slots in the schedule), before any routine audit." % p["name"]})
        if p["findings"] >= REPEAT_FINDINGS:
            findings.append({
                "rule": "repeat-findings", "process": p["name"],
                "quote": "previous_findings: %d" % p["findings"],
                "detail": "%d or more prior findings (internal heuristic) suggests a systemic cause." % REPEAT_FINDINGS,
                "fix": "Make the next %s audit a focused audit of the closed CAPAs' effectiveness." % p["name"]})
        p["due"], p["overdue"], p["interval"] = max(due, today), overdue, interval

    covered = {p["clause"] for p in procs}
    missing = [(c, n) for c, n in REQUIRED_CLAUSES if c not in covered]
    for c, n in missing:
        findings.append({
            "rule": "uncovered-clause", "process": n, "quote": "no process with iso_clause %s" % c,
            "detail": "Clause %s (%s) has no process in the input, so it is not in the audit cycle." % (c, n),
            "fix": 'Add {"name": "%s", "iso_clause": "%s", "risk_level": "MEDIUM"} to the input.' % (n, c)})

    # Occurrences inside the horizon, most urgent first, capped per calendar month.
    horizon = today + timedelta(days=months * 30)
    occ = []
    for p in procs:
        d = p["due"]
        while d <= horizon:
            occ.append((d, p))
            d += timedelta(days=p["interval"])
    occ.sort(key=lambda o: (-(o[1]["overdue"] or 0) if o[0] == today else 0,
                            o[0], RISK_RANK[o[1]["risk"]], -o[1]["findings"], o[1]["name"]))
    load_by_month, schedule = {}, []
    for d, p in occ:
        while load_by_month.get((d.year, d.month), 0) >= per_month:
            d += timedelta(days=1)
        load_by_month[(d.year, d.month)] = load_by_month.get((d.year, d.month), 0) + 1
        why = []
        if p["last"] is None:
            why.append("never audited")
        elif p["overdue"] and d <= today + timedelta(days=62):
            why.append("%d days overdue" % p["overdue"])
        if p["findings"]:
            why.append("%d previous finding%s" % (p["findings"], "" if p["findings"] == 1 else "s"))
        why.append("%s risk, %d-day interval" % (p["risk"], p["interval"]))
        schedule.append({"date": d.isoformat(), "process": p["name"], "iso_clause": p["clause"],
                         "risk_level": p["risk"], "rationale": "; ".join(why)})
    schedule.sort(key=lambda s: (s["date"], RISK_RANK[s["risk_level"]], s["process"]))
    by_month = {}
    for s in schedule:
        by_month[s["date"][:7]] = by_month.get(s["date"][:7], 0) + 1
    return findings, schedule, by_month, len(missing)


def actions(findings):
    order = ["overdue", "never-audited", "repeat-findings", "uncovered-clause"]
    out, seen = [], set()
    for rule in order:
        for f in findings:
            if f["rule"] == rule and rule not in seen:
                seen.add(rule)
                out.append(f["fix"])
    return out[:3]


def render(res):
    L = ["Read %d processes (as of %s, horizon %d months, max %d audits/month)"
         % (res["processes_read"], res["today"], res["months"], res["audits_per_month"]), ""]
    for f in res["findings"]:
        L.append("- [%s] %s: %s -- %s" % (f["rule"], f["process"], f["quote"], f["detail"]))
        L.append("  Fix: " + f["fix"])
    if res["findings"]:
        L.append("")
    L += ["## Audit schedule", "", "| Date | Process | Clause | Risk | Why |", "|---|---|---|---|---|"]
    for s in res["schedule"]:
        L.append("| %s | %s | %s | %s | %s |" % (s["date"], s["process"], s["iso_clause"] or "-",
                                                 s["risk_level"], s["rationale"]))
    L += ["", "Audits per month: " + ", ".join("%s=%d" % kv for kv in res["audits_by_month"].items()), ""]
    if res["next_actions"]:
        L.append("Next actions:")
        L += ["%d. %s" % (i, a) for i, a in enumerate(res["next_actions"], 1)]
        L.append("")
    L.append("FIX %d issues" % len(res["findings"]) if res["findings"] else "PASS: no audit-program findings")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Risk-based internal audit schedule and audit-program findings.")
    ap.add_argument("input", nargs="?", help="processes JSON file, or - for stdin")
    ap.add_argument("--processes", help="same as the positional input")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--output", choices=["text", "json"], help="legacy alias for --format")
    ap.add_argument("--json", action="store_true", help="legacy alias for --format json")
    ap.add_argument("--months", type=int, default=12, help="planning horizon in months (default 12)")
    ap.add_argument("--audits-per-month", type=int, default=4,
                    help="max audits started per calendar month (default 4, the audit-days-per-month "
                         "target in SKILL.md)")
    ap.add_argument("--today", help="override today's date, YYYY-MM-DD (for reproducible plans)")
    a = ap.parse_args(argv)
    fmt = "json" if a.json else (a.output or a.format)
    path = a.processes or a.input
    try:
        if not path:
            raise InputError("no input: pass a processes JSON file (see assets/sample_processes.json)")
        if a.months < 1 or a.audits_per_month < 1:
            raise InputError("--months and --audits-per-month must be at least 1")
        try:
            today = datetime.strptime(a.today, "%Y-%m-%d").date() if a.today else date.today()
        except ValueError:
            raise InputError("--today must be YYYY-MM-DD")
        procs = load(path)
        findings, schedule, by_month, _ = analyse(procs, today, a.months, a.audits_per_month)
    except InputError as e:
        print("BLOCKED: %s" % e, file=sys.stderr)
        return 2
    res = {"processes_read": len(procs), "today": today.isoformat(), "months": a.months,
           "audits_per_month": a.audits_per_month, "verdict": "FIX" if findings else "PASS",
           "findings": findings, "schedule": schedule, "audits_by_month": by_month,
           "next_actions": actions(findings)}
    print(json.dumps(res, indent=2) if fmt == "json" else render(res))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
