#!/usr/bin/env python3
"""CSV reading for performance_analyzer.py: column matching, parsing, validation and rates.
Not a command; run performance_analyzer.py. Standard library only."""

import csv
import io
import json
import os
import re
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
THRESHOLDS = os.path.join(HERE, "..", "references", "thresholds.json")

ALIASES = {
    "issue": ["issue", "issue_name", "subject", "subject_line", "title", "campaign", "campaign_name", "name", "newsletter"],
    "date": ["send_date", "sent_date", "date", "sent_at", "send_time", "scheduled", "published", "send_datetime"],
    "delivered": ["delivered", "total_delivered", "delivered_total", "deliveries", "delivered_count", "successful_deliveries", "emails_delivered", "recipients_delivered"],
    "opens": ["opens", "opened", "unique_opens", "total_opens", "open_count"],
    "clicks": ["clicks", "clicked", "unique_clicks", "total_clicks", "click_count"],
    "unsubscribes": ["unsubscribes", "unsubscribed", "unsubs", "unsubscribe_count", "unsubscribers"],
    "bounces": ["bounces", "hard_bounces", "bounced", "bounce_count", "total_bounces"],
    "complaints": ["complaints", "complained", "spam_complaints", "spam_reports", "abuse_reports"],
    "list_size": ["list_size", "subscribers", "list_count", "subscriber_count", "audience_size", "total_subscribers"],
}
COUNT_FIELDS = ["delivered", "opens", "clicks", "unsubscribes", "bounces", "complaints", "list_size"]
DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d %b %Y",
                "%b %d, %Y", "%B %d, %Y", "%d %B %Y", "%m/%d/%Y", "%d.%m.%Y"]


class Blocked(Exception):
    pass


def load_limits():
    try:
        with open(THRESHOLDS, encoding="utf-8") as fh:
            return json.load(fh)["performance"]
    except (OSError, ValueError, KeyError):
        raise Blocked("references/thresholds.json is missing or invalid; restore it from the skill folder")


def norm_header(h):
    return re.sub(r"[^a-z0-9]+", "_", h.strip().lower()).strip("_")


def parse_date(s):
    s = s.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parse_count(cell, field, lineno):
    s = cell.strip().replace(",", "").replace(" ", "")
    if s == "" or s.lower() in ("n/a", "na", "-", "null", "none"):
        return None
    try:
        v = float(s)
    except ValueError:
        raise Blocked('row %d: "%s" in column %s is not a number' % (lineno, cell.strip(), field))
    if v < 0 or v != int(v):
        raise Blocked('row %d: "%s" in column %s must be a whole number of zero or more' % (lineno, cell.strip(), field))
    return int(v)


def read_export(path):
    if not os.path.isfile(path):
        raise Blocked("cannot read %s: file not found" % path)
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise Blocked("cannot read %s: %s" % (path, exc.strerror or exc))
    if not data.strip():
        raise Blocked("%s is empty: pass an email-platform CSV export with one row per issue" % path)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Blocked("%s is not UTF-8 text: export the CSV as UTF-8" % path)
    first = text.strip().splitlines()[0]
    delim = max([",", ";", "\t"], key=lambda d: first.count(d))
    if first.count(delim) == 0:
        delim = ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(c.strip() for c in r)]
    header = [norm_header(h) for h in rows[0]]
    col = {}
    for field, names in ALIASES.items():
        for nm in names:
            if nm in header:
                col[field] = header.index(nm)
                break
    missing_req = [f for f in ("issue", "delivered", "clicks") if f not in col]
    if missing_req:
        hint = ""
        if "delivered" in missing_req and "sent" in header:
            hint = " (found 'sent', which includes bounces: add a delivered column)"
        raise Blocked("%s has no column for: %s%s. Found columns: %s" % (
            path, ", ".join(missing_req), hint, ", ".join(h for h in header if h) or "none"))
    data_rows = rows[1:]
    if not data_rows:
        raise Blocked("%s has a header but no issue rows" % path)
    issues, blanks = [], {f: 0 for f in COUNT_FIELDS}
    bad_dates = 0
    for i, r in enumerate(data_rows, start=2):
        def cell(f):
            idx = col.get(f)
            return r[idx] if idx is not None and idx < len(r) else ""
        rec = {"issue": cell("issue").strip() or "row %d" % i, "date_raw": cell("date").strip(), "date": None, "row": i}
        if rec["date_raw"]:
            rec["date"] = parse_date(rec["date_raw"])
            if rec["date"] is None:
                bad_dates += 1
        for f in COUNT_FIELDS:
            if f in col:
                rec[f] = parse_count(cell(f), f, i)
                if rec[f] is None:
                    blanks[f] += 1
            else:
                rec[f] = None
        for f in ("clicks", "opens"):
            if rec[f] is not None and rec["delivered"] is not None and rec[f] > rec["delivered"]:
                raise Blocked('row %d ("%s"): %s (%d) exceed delivered (%d); export unique %s, not total'
                              % (i, rec["issue"], f, rec[f], rec["delivered"], f))
        issues.append(rec)
    return issues, col, blanks, bad_dates


def pct(num, den):
    if num is None or den is None or den <= 0:
        return None
    return 100.0 * num / den


def enrich(issues, min_delivered):
    for r in issues:
        d = r["delivered"]
        ok = d is not None and d >= min_delivered
        r["judgeable"] = ok
        r["click_rate"] = pct(r["clicks"], d) if ok else None
        r["open_rate"] = pct(r["opens"], d) if ok else None
        r["unsub_rate"] = pct(r["unsubscribes"], d) if ok else None
        r["complaint_rate"] = pct(r["complaints"], d) if ok else None
        sent = (d + r["bounces"]) if (d is not None and r["bounces"] is not None) else None
        r["bounce_rate"] = pct(r["bounces"], sent) if ok and sent else None


def fmt(v, nd=2):
    return "n/a" if v is None else ("%." + str(nd) + "f%%") % v


