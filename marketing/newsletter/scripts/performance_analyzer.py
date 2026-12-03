#!/usr/bin/env python3
"""
Newsletter performance analyzer.
Reads an email-platform CSV export (one row per issue) and judges the latest issues against your own
trailing median, plus list growth and churn, complaint and bounce thresholds (sources named in
../references/thresholds.json). Opens are shown but never judged: Apple Mail Privacy Protection
inflates them, so clicks are the primary signal.

Usage:
    python3 performance_analyzer.py export.csv
    python3 performance_analyzer.py export.csv --format json --recent 6 --window 8

CSV columns (header names are matched loosely, case and spaces ignored):
    issue (or subject, title, campaign)   required
    delivered                              required
    clicks (unique clicks preferred)       required
    send date, opens, unsubscribes, bounces, complaints, list size   optional
A blank cell is missing data, never zero. Clicks or opens above delivered are rejected (use unique
counts). "sent" is not accepted in place of delivered because it includes bounces.

Exit codes: 0 no findings, 1 findings, 2 unusable input (one-line BLOCKED message on stderr).
Standard library only, no network.
"""

import argparse
import json
import os
import statistics
import sys

from perf_reader import Blocked, load_limits, read_export, enrich, fmt, ALIASES, COUNT_FIELDS


def analyze(issues, col, lim, o):
    findings = []
    n = len(issues)
    recent_idx = list(range(max(0, n - o["recent"]), n))
    for i in recent_idx:
        r = issues[i]
        label = '"%s"%s' % (r["issue"], " (%s)" % r["date_raw"] if r["date_raw"] else "")
        if not r["judgeable"]:
            continue
        d = r["delivered"]
        # complaints
        cr = r["complaint_rate"]
        if cr is not None:
            low_vol = " Only %s delivered, so a handful of complaints moves this rate a lot." % format(d, ",") if d < 2000 else ""
            if cr >= o["complaint_max"]:
                allowed = int(d * o["complaint_warn"] / 100)
                findings.append(_f("complaints-at-ceiling", "hard", label,
                                   "%d complaints on %s delivered = %s" % (r["complaints"], format(d, ","), fmt(cr)),
                                   "complaint rate must stay below %.2f%% and never reach %.2f%%" % (o["complaint_warn"], o["complaint_max"]),
                                   lim["complaint_max_pct"]["source"],
                                   "Pause sends to subscribers with no click in 90 days (internal heuristic), put the unsubscribe link at the top as well as "
                                   "the footer, and confirm one-click List-Unsubscribe (RFC 8058). On %s delivered, %d complaints or fewer keeps you under %.2f%%.%s"
                                   % (format(d, ","), allowed, o["complaint_warn"], low_vol)))
            elif cr >= o["complaint_warn"]:
                allowed = int(d * o["complaint_warn"] / 100)
                findings.append(_f("complaints-above-target", "fix", label,
                                   "%d complaints on %s delivered = %s" % (r["complaints"], format(d, ","), fmt(cr)),
                                   "complaint rate below %.2f%%" % o["complaint_warn"], lim["complaint_warn_pct"]["source"],
                                   "Cut to %d complaints or fewer on this volume: trim unengaged subscribers (no click in 90 days) and make the "
                                   "unsubscribe link easy to find, since a missing exit turns into a spam report.%s" % (allowed, low_vol)))
        br = r["bounce_rate"]
        if br is not None and br >= o["bounce_max"]:
            findings.append(_f("bounce-rate-high", "fix", label,
                               "%d bounces vs %s delivered = %s of sent" % (r["bounces"], format(d, ","), fmt(br)),
                               "bounce rate below %.1f%% of sent" % o["bounce_max"], lim["bounce_warn_pct"]["source"],
                               "Remove hard-bounced addresses, suppress addresses that bounced twice, and re-verify any recently imported list; "
                               "then check your ESP's own bounce limit and pass it as --bounce-max."))
        # unsubscribes
        ur = r["unsub_rate"]
        prior = _prior(issues, i, "unsub_rate", o)
        if ur is not None:
            med = statistics.median(prior) if len(prior) >= o["min_prior"] else None
            over_abs = ur > o["unsub_warn"]
            over_rel = med is not None and ur >= o["unsub_ratio"] * med and ur >= 0.2
            if over_abs or over_rel:
                ctx = " (your median of the %d prior issues: %s)" % (len(prior), fmt(med)) if med is not None else ""
                findings.append(_f("unsubscribes-high", "fix", label,
                                   "%d unsubscribes on %s delivered = %s%s" % (r["unsubscribes"], format(d, ","), fmt(ur), ctx),
                                   "unsubscribe rate at most %.2f%%, or under %.1fx your own trailing median" % (o["unsub_warn"], o["unsub_ratio"]),
                                   lim["unsubscribe_warn_pct"]["source"],
                                   "Compare this issue's topic and frequency with your lowest-unsubscribe issue; if it was an extra or off-topic send, "
                                   "move it to a segment instead of the full list."))
        # clicks vs own median
        cl = r["click_rate"]
        prior = _prior(issues, i, "click_rate", o)
        if cl is not None and len(prior) >= o["min_prior"]:
            med = statistics.median(prior)
            if med > 0 and cl < med * (1 - o["drop"]):
                best = max((x for x in issues[:i] if x["click_rate"] is not None), key=lambda x: x["click_rate"])
                findings.append(_f("clicks-below-own-median", "fix", label,
                                   "click rate %s vs your median %s over the %d prior issues (%+.0f%%)"
                                   % (fmt(cl), fmt(med), len(prior), 100 * (cl - med) / med),
                                   "click rate no more than %d%% below your own trailing median" % round(o["drop"] * 100),
                                   lim["click_drop_ratio"]["source"],
                                   'Open your best earlier issue "%s" (%s clicks) next to this one: reuse its call-to-action position and link count. '
                                   "Run scripts/issue_checker.py on this issue's file to check CTA and links." % (best["issue"], fmt(best["click_rate"]))))
        elif cl is None and r["clicks"] is None:
            pass
    # list growth
    notes_list = None
    if "list_size" in col:
        pairs = [(issues[i - 1], issues[i], i) for i in range(1, n) if issues[i]["list_size"] is not None and issues[i - 1]["list_size"] is not None]
        for a, b, _i in pairs:
            b["net_change"] = b["list_size"] - a["list_size"]
            rem = (b["unsubscribes"] or 0) + (b["complaints"] or 0) if b["unsubscribes"] is not None else None
            b["implied_adds"] = (b["net_change"] + rem) if rem is not None else None
        span = [p for p in pairs if p[2] >= recent_idx[0]] if recent_idx else []
        if len(span) >= 2:
            first, last = span[0][0], span[-1][1]
            net = last["list_size"] - first["list_size"]
            if net < 0:
                churn = sum(b["unsubscribes"] or 0 for _, b, _i in span)
                adds = sum(b["implied_adds"] for _, b, _i in span if b.get("implied_adds") is not None)
                findings.append(_f("list-shrinking", "fix", 'issues "%s" to "%s"' % (first["issue"], last["issue"]),
                                   "list size %s -> %s (%+d) across %d sends; %d unsubscribes%s"
                                   % (format(first["list_size"], ","), format(last["list_size"], ","), net, len(span), churn,
                                      "; implied new subscribers about %d (estimate: net change + unsubscribes + complaints)" % adds if adds else ""),
                                   "list should not shrink over the judged span", "internal heuristic",
                                   "Add a signup point in the places readers already visit (post footers, a welcome page) and send a welcome email "
                                   "to every new subscriber; check whether the shrink is a deliberate clean-up of unengaged addresses."))
    return findings


def _prior(issues, i, key, o):
    out = []
    for x in issues[max(0, i - o["window"]):i]:
        if x[key] is not None:
            out.append(x[key])
    return out


def _f(fid, sev, where, quote, rule, basis, fix):
    return {"id": fid, "severity": sev, "where": where, "quote": quote, "rule": rule, "basis": basis.split(":")[0].strip(), "fix": fix}


def build(path, issues, col, blanks, bad_dates, findings, lim, o, ordered_by_date):
    n = len(findings)
    verdict = "PASS" if n == 0 else "FIX %d issue%s" % (n, "" if n == 1 else "s")
    order = {"hard": 0, "fix": 1}
    ranked = sorted(findings, key=lambda f: order[f["severity"]])
    actions, seen = [], set()
    for f in ranked:
        if f["id"] not in seen and len(actions) < 3:
            seen.add(f["id"])
            actions.append("%s (%s): %s" % (f["id"], f["where"], f["fix"]))
    absent = [f for f in ("date", "opens", "unsubscribes", "bounces", "complaints", "list_size") if f not in col]
    names = {"date": "send date", "list_size": "list size"}
    missing = []
    for f in absent:
        what = {"date": "issues are taken in file order, not date order", "opens": "open rates not shown",
                "unsubscribes": "unsubscribe checks skipped", "bounces": "bounce check skipped",
                "complaints": "complaint check skipped", "list_size": "list growth and churn not computed"}[f]
        missing.append("column %s not in export: %s" % (names.get(f, f), what))
    for f, c in blanks.items():
        if c and f in col:
            missing.append("%d blank %s cell(s): treated as missing, not zero" % (c, names.get(f, f)))
    if bad_dates:
        missing.append("%d send date(s) could not be parsed: file order used" % bad_dates)
    small = [r["issue"] for r in issues if r["delivered"] is not None and r["delivered"] < o["min_delivered"]]
    if small:
        missing.append("%d issue(s) with fewer than %d delivered not judged on rates: %s" % (len(small), o["min_delivered"], ", ".join('"%s"' % s for s in small[:3])))
    table = []
    for r in issues:
        table.append({"issue": r["issue"], "date": r["date_raw"] or None, "delivered": r["delivered"],
                      "click_rate_pct": _r(r["click_rate"]), "unsubscribe_rate_pct": _r(r["unsub_rate"]),
                      "complaint_rate_pct": _r(r["complaint_rate"]), "bounce_rate_pct": _r(r["bounce_rate"]),
                      "open_rate_pct_directional": _r(r["open_rate"]), "list_size": r["list_size"],
                      "net_list_change": r.get("net_change"), "implied_new_subscribers_estimate": r.get("implied_adds")})
    return {"verdict": verdict, "exit": 0 if n == 0 else 1,
            "read": {"file": path, "issues": len(issues), "judged_latest": min(o["recent"], len(issues)),
                     "columns": sorted(col), "ordered_by": "send date" if ordered_by_date else "file order",
                     "window": o["window"]},
            "findings": ranked, "not_provided": missing, "next_actions": actions, "table": table,
            "opens_note": lim["opens_note"]}


def _r(v):
    return None if v is None else round(v, 3)


def render_text(res):
    r = res["read"]
    out = [res["verdict"]]
    out.append("Read %s: %d issues (%s), columns: %s. Judged the latest %d against your trailing median of up to %d prior issues."
               % (r["file"], r["issues"], r["ordered_by"], ", ".join(r["columns"]), r["judged_latest"], r["window"]))
    out.append("")
    out.append("| Issue | Date | Delivered | Clicks | Unsub | Complaints | Bounce | Opens (directional) | List |")
    out.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for t in res["table"][-12:]:
        def p(v, nd=2):
            return "n/a" if v is None else ("%." + str(nd) + "f%%") % v
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            t["issue"][:34], t["date"] or "n/a", "n/a" if t["delivered"] is None else format(t["delivered"], ","),
            p(t["click_rate_pct"]), p(t["unsubscribe_rate_pct"]), p(t["complaint_rate_pct"], 3), p(t["bounce_rate_pct"]),
            p(t["open_rate_pct_directional"], 1), "n/a" if t["list_size"] is None else format(t["list_size"], ",")))
    if res["findings"]:
        out.append("")
        out.append("Findings:")
        for i, f in enumerate(res["findings"], 1):
            out.append("  %d. [%s] %s, %s: %s" % (i, f["severity"], f["id"], f["where"], f["quote"]))
            out.append("     rule: %s (%s)" % (f["rule"], f["basis"]))
            out.append("     fix:  %s" % f["fix"])
    if res["not_provided"]:
        out.append("")
        out.append("Missing data (never scored as zero):")
        for m in res["not_provided"]:
            out.append("  - " + m)
    out.append("")
    out.append("Note: " + res["opens_note"])
    if res["next_actions"]:
        out.append("")
        out.append("Next actions:")
        for i, a in enumerate(res["next_actions"], 1):
            out.append("  %d. %s" % (i, a))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Analyze newsletter performance from an email-platform CSV export.")
    ap.add_argument("export", nargs="?", help="path to the CSV export (one row per issue)")
    ap.add_argument("--input", dest="input_flag", help="same as the positional path")
    ap.add_argument("--recent", type=int, help="how many of the latest issues get findings (default 4)")
    ap.add_argument("--window", type=int, help="prior issues used for the trailing median (default 6)")
    ap.add_argument("--complaint-warn", type=float, help="complaint rate target in percent (default 0.10)")
    ap.add_argument("--complaint-max", type=float, help="complaint rate ceiling in percent (default 0.30)")
    ap.add_argument("--bounce-max", type=float, help="bounce rate limit in percent of sent (default 2.0; confirm with your ESP)")
    ap.add_argument("--unsub-max", type=float, help="unsubscribe rate limit in percent (default 0.5)")
    ap.add_argument("--drop", type=float, help="click-rate drop vs median that counts as a finding, 0-1 (default 0.30)")
    ap.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args(argv)
    fmt_ = "json" if args.json else args.format
    path = args.export or args.input_flag
    try:
        if not path:
            raise Blocked("no input: pass the path to a CSV export")
        lim = load_limits()

        def pick(v, key):
            return v if v is not None else lim[key]["value"]
        o = {"recent": pick(args.recent, "recent_issues"), "window": pick(args.window, "window_issues"),
             "complaint_warn": pick(args.complaint_warn, "complaint_warn_pct"),
             "complaint_max": pick(args.complaint_max, "complaint_max_pct"),
             "bounce_max": pick(args.bounce_max, "bounce_warn_pct"), "unsub_warn": pick(args.unsub_max, "unsubscribe_warn_pct"),
             "drop": pick(args.drop, "click_drop_ratio"), "unsub_ratio": lim["unsubscribe_vs_median_ratio"]["value"],
             "min_prior": lim["min_prior_issues"]["value"], "min_delivered": lim["min_delivered"]["value"]}
        if o["recent"] < 1 or o["window"] < 1 or not 0 < o["drop"] < 1:
            raise Blocked("--recent and --window must be 1 or more and --drop between 0 and 1")
        issues, col, blanks, bad_dates = read_export(path)
        by_date = "date" in col and all(r["date"] is not None for r in issues)
        if by_date:
            issues.sort(key=lambda r: (r["date"], r["row"]))
        enrich(issues, o["min_delivered"])
        findings = analyze(issues, col, lim, o)
        res = build(path, issues, col, blanks, bad_dates, findings, lim, o, by_date)
    except Blocked as exc:
        sys.stderr.write("BLOCKED: %s\n" % exc)
        return 2
    if fmt_ == "json":
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(render_text(res))
    return res["exit"]


if __name__ == "__main__":
    sys.exit(main())
