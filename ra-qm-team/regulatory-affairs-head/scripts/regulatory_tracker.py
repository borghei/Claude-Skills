#!/usr/bin/env python3
"""Regulatory submission tracker audit.

Reads a submissions JSON file, summarises status, and flags overdue targets,
missing dates and inconsistent records. Read-only: never writes the data file.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import datetime
import json
import sys

TYPES = {"FDA_510K", "FDA_PMA", "FDA_DE_NOVO", "EU_MDR_CE", "ISO_CERTIFICATION", "GLOBAL_REGULATORY"}
STATUSES = ["PLANNING", "IN_PREPARATION", "SUBMITTED", "UNDER_REVIEW",
            "ADDITIONAL_INFO_REQUESTED", "APPROVED", "REJECTED", "WITHDRAWN"]
CLOSED = {"APPROVED", "REJECTED", "WITHDRAWN"}
SENT = {"SUBMITTED", "UNDER_REVIEW", "ADDITIONAL_INFO_REQUESTED", "APPROVED", "REJECTED"}
ACTIVE = {"SUBMITTED", "UNDER_REVIEW", "ADDITIONAL_INFO_REQUESTED"}
DATE_FIELDS = ["submission_date", "target_approval_date", "actual_approval_date", "last_updated"]
STALE_DAYS = 30  # internal heuristic, not a regulatory deadline


class Unusable(Exception):
    pass


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise Unusable(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as e:
        raise Unusable(f"cannot read {path}: {e}")
    except json.JSONDecodeError as e:
        raise Unusable(f"{path} is not valid JSON: {e}")
    if isinstance(data, dict) and isinstance(data.get("submissions"), list):
        data = data["submissions"]
    if isinstance(data, dict):  # legacy: {id: record}
        recs = []
        for k, v in data.items():
            if not isinstance(v, dict):
                raise Unusable(f"record {k!r} is not an object")
            v = dict(v)
            v.setdefault("submission_id", k)
            recs.append(v)
        data = recs
    if not isinstance(data, list) or not data:
        raise Unusable("no submissions found (expected a non-empty object keyed by id, a list, or {\"submissions\": [...]})")
    if not all(isinstance(r, dict) for r in data):
        raise Unusable("every submission must be a JSON object")
    return data


def pdate(rec, field, findings, sid):
    v = rec.get(field)
    if v in (None, ""):
        return None
    try:
        return datetime.datetime.strptime(str(v), "%Y-%m-%d").date()
    except ValueError:
        findings.append(dict(id=sid, rule="bad-date", quote=f'{field}: "{v}"',
                             fix=f"write {field} as YYYY-MM-DD"))
        return None


def audit(recs, today):
    findings, rows, seen = [], [], set()
    for i, r in enumerate(recs, 1):
        sid = str(r.get("submission_id") or f"#{i}")
        if not r.get("submission_id"):
            findings.append(dict(id=sid, rule="missing-id", quote=f"record {i} has no submission_id",
                                 fix='add "submission_id": "SUB-YYYY-NNN"'))
        if sid in seen:
            findings.append(dict(id=sid, rule="duplicate-id", quote=f'submission_id "{sid}" appears twice',
                                 fix="give each submission a unique id"))
        seen.add(sid)
        st = r.get("submission_status")
        if st not in STATUSES:
            findings.append(dict(id=sid, rule="bad-status", quote=f"submission_status: {st!r}",
                                 fix="use one of " + ", ".join(STATUSES)))
            continue
        if r.get("submission_type") not in TYPES:
            findings.append(dict(id=sid, rule="bad-type", quote=f"submission_type: {r.get('submission_type')!r}",
                                 fix="use one of " + ", ".join(sorted(TYPES))))
        d = {f: pdate(r, f, findings, sid) for f in DATE_FIELDS}
        rows.append((sid, r, st, d))
        tgt, sub, act, upd = d["target_approval_date"], d["submission_date"], d["actual_approval_date"], d["last_updated"]
        if st not in CLOSED and tgt and tgt < today:
            n = (today - tgt).days
            findings.append(dict(id=sid, rule="overdue", quote=f"target_approval_date {tgt}, status {st}, {n} days past",
                                 fix="re-baseline target_approval_date with the authority's current goal date, or close the record"))
        if st in SENT and not sub:
            findings.append(dict(id=sid, rule="missing-submission-date", quote=f"status {st} but no submission_date",
                                 fix='add "submission_date": "YYYY-MM-DD" (date of filing)'))
        if st == "APPROVED" and not act:
            findings.append(dict(id=sid, rule="missing-approval-date", quote="status APPROVED but no actual_approval_date",
                                 fix='add "actual_approval_date": "YYYY-MM-DD" from the approval letter / certificate'))
        if st != "APPROVED" and act:
            findings.append(dict(id=sid, rule="approval-date-without-approval", quote=f"actual_approval_date {act} but status {st}",
                                 fix="set submission_status to APPROVED or remove actual_approval_date"))
        if sub and tgt and tgt < sub:
            findings.append(dict(id=sid, rule="target-before-submission", quote=f"target {tgt} is before submission {sub}",
                                 fix="correct one of the two dates"))
        if st not in CLOSED and not tgt:
            findings.append(dict(id=sid, rule="no-target-date", quote=f"status {st}, target_approval_date empty",
                                 fix='add "target_approval_date": "YYYY-MM-DD" so overdue checks can run'))
        if st in ACTIVE and upd and (today - upd).days > STALE_DAYS:
            findings.append(dict(id=sid, rule="stale-record", quote=f"last_updated {upd}, {(today - upd).days} days ago while {st} (heuristic: >{STALE_DAYS} days)",
                                 fix="confirm status with the authority / Notified Body and refresh last_updated"))
        if st == "ADDITIONAL_INFO_REQUESTED" and not r.get("notes"):
            findings.append(dict(id=sid, rule="no-response-plan", quote="ADDITIONAL_INFO_REQUESTED with empty notes",
                                 fix="record the request, the response deadline and the owner in notes"))
    return findings, rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit a regulatory submissions JSON file (read-only).")
    ap.add_argument("input", nargs="?", help="submissions JSON file (or use --input)")
    ap.add_argument("--input", dest="input_opt")
    ap.add_argument("--status", default="all", help="filter the listing: all, active, or a status name (case-insensitive)")
    ap.add_argument("--overdue", action="store_true", help="report only overdue findings")
    ap.add_argument("--today", help="override today's date, YYYY-MM-DD (reproducible runs)")
    ap.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args(argv)
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise Unusable("no input file given (pass a submissions JSON file)")
        today = datetime.date.today()
        if a.today:
            try:
                today = datetime.datetime.strptime(a.today, "%Y-%m-%d").date()
            except ValueError:
                raise Unusable(f"--today must be YYYY-MM-DD, got {a.today!r}")
        want = a.status.upper()
        if want not in ("ALL", "ACTIVE") and want not in STATUSES:
            raise Unusable(f"--status must be all, active or one of {', '.join(STATUSES)}")
        recs = load(path)
        findings, rows = audit(recs, today)
    except Unusable as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.overdue:
        findings = [f for f in findings if f["rule"] == "overdue"]
    counts = {s: sum(1 for _, _, st, _ in rows if st == s) for s in STATUSES}
    counts = {k: v for k, v in counts.items() if v}
    shown = [(sid, r, st, d) for sid, r, st, d in rows
             if want == "ALL" or (want == "ACTIVE" and st in ACTIVE) or st == want]
    top = []
    for rule in ("overdue", "bad-status", "bad-date", "missing-submission-date", "missing-approval-date"):
        top += [f for f in findings if f["rule"] == rule]
    actions = []
    for f in top:
        if f["fix"] not in actions:
            actions.append(f["fix"])
    actions = actions[:3]
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    if fmt == "json":
        print(json.dumps(dict(verdict=verdict, today=str(today), records_read=len(recs),
                              status_counts=counts,
                              listing=[dict(id=sid, product=r.get("product_name"), status=st,
                                            target=str(d["target_approval_date"]) if d["target_approval_date"] else None)
                                       for sid, r, st, d in shown],
                              findings=findings, next_actions=actions), indent=2))
    else:
        print(f"Read {len(recs)} submission record(s); as of {today}.")
        print("Status: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "none parseable"))
        print(f"\n| ID | Product | Status | Target |\n|----|---------|--------|--------|")
        for sid, r, st, d in shown:
            print(f"| {sid} | {r.get('product_name', '-')} | {st} | {d['target_approval_date'] or '-'} |")
        if findings:
            print("\nFindings:")
            for f in findings:
                print(f"- [{f['rule']}] {f['id']}: {f['quote']}\n  fix: {f['fix']}")
            print("\nNext actions:")
            for n, x in enumerate(actions, 1):
                print(f"{n}. {x}")
        print(f"\n{verdict}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
