#!/usr/bin/env python3
"""
sequence_optimizer.py - diagnose a cold email sequence from its own send data and return a revised plan.

Input JSON (one object):
{
  "sequence_name": "Q1 Outbound",
  "emails": [
    {"position": 1, "day": 1, "subject": "Northwind's 4 SDR roles",
     "sent": 500, "delivered": 485, "bounced": 15, "opened": 180, "replied": 12,
     "unsubscribed": 2, "complaints": 0}
  ]
}
Required per email: day, sent. Everything else is optional; a metric whose inputs are missing is
reported as missing, never as zero. If "delivered" is missing it is derived as sent - bounced (and
the output says so).

Rules:
  bounce-rate      a step bounces 3% or more (heuristic: list hygiene; verify before the next send)
  spam-rate        complaints / delivered at or above 0.10% (fix) or 0.30% (hard)
                   (Gmail Email sender guidelines, 2024)
  reply-rate       whole-sequence reply rate below 1% (heuristic)
  weak-step        a step whose reply rate is under half the sequence median (relative to your data)
  unsub-rate       a step loses 1% or more to unsubscribes (heuristic)
  cadence          gaps between steps shrink instead of growing (heuristic)
  length           fewer than 4 or more than 6 steps (heuristic)
  subject          subject-line findings from subject_line_scorer.py
Open rates are shown but never drive a finding on their own: Apple Mail Privacy Protection (iOS 15,
September 2021) pre-loads tracking pixels, so opens over-count.

Usage:
    python3 sequence_optimizer.py sequence.json
    python3 sequence_optimizer.py sequence.json --company "Northwind" --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing file, bad JSON, impossible counts).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from subject_line_scorer import Context, check_subject  # noqa: E402

BOUNCE_MAX = 3.0          # % heuristic
SPAM_TARGET = 0.10        # % Gmail Email sender guidelines, 2024
SPAM_LIMIT = 0.30         # % Gmail Email sender guidelines, 2024
REPLY_MIN = 1.0           # % heuristic, whole sequence
UNSUB_MAX = 1.0           # % heuristic, per step
GAPS = [3, 5, 7, 9, 10]   # the skill's escalating cadence (heuristic)
LENGTH_RANGE = (4, 6)     # heuristic

SRC = {
    "bounce-rate": f"heuristic: keep each step under {BOUNCE_MAX}% bounces",
    "spam-rate": "Gmail Email sender guidelines (2024): below 0.10%, never 0.30% or higher",
    "reply-rate": f"heuristic: a targeted sequence should reach at least {REPLY_MIN}% replies",
    "weak-step": "relative to your own data: under half the median step reply rate",
    "unsub-rate": f"heuristic: a step losing {UNSUB_MAX}% or more to unsubscribes is mis-targeted or too frequent",
    "cadence": "heuristic: escalating gaps (+3, +5, +7, +9, +10 days)",
    "length": f"heuristic: {LENGTH_RANGE[0]}-{LENGTH_RANGE[1]} steps",
}


class InputError(Exception):
    pass


def pct(n: float | None, d: float | None) -> float | None:
    if n is None or d is None or d == 0:
        return None
    return round(n / d * 100, 2)


def load(path: str) -> dict:
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON (line {exc.lineno}: {exc.msg})")
    if not isinstance(data, dict) or not isinstance(data.get("emails"), list) or not data["emails"]:
        raise InputError(f"{path} needs an object with a non-empty \"emails\" list")
    return data


def normalise(data: dict) -> tuple[list[dict], list[str]]:
    notes: list[str] = []
    rows = []
    for i, e in enumerate(data["emails"], 1):
        if not isinstance(e, dict):
            raise InputError(f"email #{i} is not an object")
        row = {"position": e.get("position", i), "subject": e.get("subject"), "day": e.get("day")}
        for k in ("sent", "delivered", "bounced", "opened", "replied", "unsubscribed", "complaints"):
            v = e.get(k)
            if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0):
                raise InputError(f"email #{i}: \"{k}\" must be a non-negative number, got {v!r}")
            row[k] = v
        if row["sent"] is None:
            raise InputError(f"email #{i}: \"sent\" is required")
        if not isinstance(row["day"], (int, float)) or isinstance(row["day"], bool):
            raise InputError(f"email #{i}: \"day\" is required and must be a number")
        if row["delivered"] is None:
            if row["bounced"] is not None:
                row["delivered"] = row["sent"] - row["bounced"]
                notes.append(f"email #{i}: delivered missing, derived as sent - bounced = {row['delivered']}")
            else:
                notes.append(f"email #{i}: delivered and bounced missing; rates use sent as the base")
                row["delivered"] = row["sent"]
        for k in ("delivered", "bounced"):
            if row[k] is not None and row[k] > row["sent"]:
                raise InputError(f"email #{i}: {k} ({row[k]}) exceeds sent ({row['sent']})")
        for k in ("opened", "replied", "unsubscribed", "complaints"):
            if row[k] is not None and row[k] > row["delivered"]:
                raise InputError(f"email #{i}: {k} ({row[k]}) exceeds delivered ({row['delivered']})")
        missing = [k for k in ("subject", "bounced", "opened", "replied", "unsubscribed", "complaints")
                   if row[k] is None]
        if missing:
            notes.append(f"email #{i}: missing {', '.join(missing)} (reported as missing)")
        row["bounce_rate"] = pct(row["bounced"], row["sent"])
        row["open_rate"] = pct(row["opened"], row["delivered"])
        row["reply_rate"] = pct(row["replied"], row["delivered"])
        row["unsub_rate"] = pct(row["unsubscribed"], row["delivered"])
        row["spam_rate"] = pct(row["complaints"], row["delivered"])
        rows.append(row)
    rows.sort(key=lambda r: r["day"])
    return rows, notes


def recommended_days(first_day: float, n: int) -> list[int]:
    days = [int(first_day)]
    for i in range(1, n):
        days.append(days[-1] + GAPS[min(i - 1, len(GAPS) - 1)])
    return days


def analyze(data: dict, ctx: Context) -> dict:
    rows, notes = normalise(data)
    findings: list[dict] = []

    def add(rule: str, quote: str, detail: str, fix: str, severity: str = "fix") -> None:
        findings.append({"rule": rule, "severity": severity, "quote": quote, "detail": detail,
                         "source": SRC.get(rule, ""), "fix": fix})

    def label(r: dict) -> str:
        return f"email {r['position']} (day {r['day']}" + (f", \"{r['subject']}\")" if r["subject"] else ")")

    for r in rows:
        if r["bounce_rate"] is not None and r["bounce_rate"] >= BOUNCE_MAX:
            add("bounce-rate", f"{label(r)}: {r['bounced']} of {r['sent']} bounced = {r['bounce_rate']}%",
                f"at or above {BOUNCE_MAX}%",
                f"verify the remaining list before the next send and drop the {r['bounced']} bounced addresses "
                f"plus any catch-all or role addresses (info@, sales@)", "hard" if r["bounce_rate"] >= 5 else "fix")
        if r["spam_rate"] is not None and r["spam_rate"] >= SPAM_TARGET:
            hard = r["spam_rate"] >= SPAM_LIMIT
            add("spam-rate", f"{label(r)}: {r['complaints']} complaints / {r['delivered']} delivered = {r['spam_rate']}%",
                f"at or above {SPAM_LIMIT if hard else SPAM_TARGET}%",
                "pause this step and every later step; resume only for contacts who match your ICP list"
                if hard else "cut this step from the sequence or narrow its list to your ICP", "hard" if hard else "fix")
        if r["unsub_rate"] is not None and r["unsub_rate"] >= UNSUB_MAX:
            add("unsub-rate", f"{label(r)}: {r['unsubscribed']} of {r['delivered']} unsubscribed = {r['unsub_rate']}%",
                f"at or above {UNSUB_MAX}%", f"lengthen the gap before email {r['position']} or remove it")

    replied = [r["replied"] for r in rows if r["replied"] is not None]
    delivered_with_replies = [r["delivered"] for r in rows if r["replied"] is not None]
    seq_reply = pct(sum(replied), sum(delivered_with_replies)) if replied else None
    first_sent = rows[0]["sent"]
    per_contact = pct(sum(replied), first_sent) if replied else None
    if seq_reply is not None and seq_reply < REPLY_MIN:
        add("reply-rate", f"{sum(replied)} replies / {sum(delivered_with_replies)} delivered = {seq_reply}%",
            f"below {REPLY_MIN}%",
            "rewrite email 1's opener around one trigger per prospect and re-test on 100+ contacts before "
            "sending the rest", "fix")

    rates = [r["reply_rate"] for r in rows if r["reply_rate"] is not None]
    if len(rates) >= 3:
        med = statistics.median(rates)
        for r in rows:
            if r["reply_rate"] is not None and med > 0 and r["reply_rate"] < med / 2:
                add("weak-step", f"{label(r)}: reply rate {r['reply_rate']}% vs sequence median {med}%",
                    "under half the median",
                    f"replace email {r['position']} with a new angle (case study with a number, a different "
                    f"pain, or a referral ask) or delete it")

    days = [r["day"] for r in rows]
    gaps = [days[i + 1] - days[i] for i in range(len(days) - 1)]
    rec = recommended_days(days[0], len(days))
    shrinking = [i for i in range(len(gaps) - 1) if gaps[i + 1] < gaps[i]]
    if shrinking:
        moves = [f"email {rows[i]['position']}: day {days[i]} -> day {rec[i]}"
                 for i in range(len(days)) if days[i] != rec[i]]
        add("cadence", f"days {days} (gaps {gaps})", "gaps shrink between later steps",
            "; ".join(moves) if moves else f"use days {rec}")
    if len(rows) < LENGTH_RANGE[0]:
        add("length", f"{len(rows)} steps", f"fewer than {LENGTH_RANGE[0]}",
            f"add {LENGTH_RANGE[0] - len(rows)} follow-up(s) on day(s) "
            f"{recommended_days(days[0], LENGTH_RANGE[0])[len(rows):]} with a new angle each")
    elif len(rows) > LENGTH_RANGE[1]:
        weakest = sorted((r for r in rows[1:] if r["reply_rate"] is not None), key=lambda r: r["reply_rate"])
        drop = weakest[:len(rows) - LENGTH_RANGE[1]]
        add("length", f"{len(rows)} steps", f"more than {LENGTH_RANGE[1]}",
            "drop " + (", ".join(f"email {r['position']} ({r['reply_rate']}% replies)" for r in drop)
                       if drop else f"the last {len(rows) - LENGTH_RANGE[1]} step(s)"))

    suggestions = {}
    for r in rows:
        if not r["subject"]:
            continue
        res = check_subject(r["subject"], ctx)
        # Exported step subjects are templates: a merge tag here renders at send time, so it is not a finding.
        res["findings"] = [f for f in res["findings"] if f["rule"] != "merge-tag"]
        if any(f["rule"] == "merge-tag" for f in check_subject(r["subject"], ctx)["findings"]):
            notes.append(f"email #{r['position']}: subject merge tag assumed to render at send time; "
                         "check a sent copy with subject_line_scorer.py")
            res["suggested"] = r["subject"] if not res["findings"] else res["suggested"]
        if res["findings"]:
            rules = ", ".join(f["rule"] for f in res["findings"])
            sev = "hard" if any(f["severity"] == "hard" for f in res["findings"]) else "fix"
            fix = (f"use \"{res['suggested']}\"" if res["suggested"] and not res["suggested_still_needs"]
                   else (f"start from \"{res['suggested']}\" and add a prospect fact (--company or --context)"
                         if res["suggested"] else "write a new subject about the prospect's situation"))
            add("subject", f"{label(r)}", rules, fix, sev)
            suggestions[r["position"]] = res["suggested"]

    plan = []
    for i, r in enumerate(rows):
        plan.append({"position": r["position"], "day": r["day"],
                     "new_day": rec[i] if shrinking else r["day"],
                     "subject": r["subject"], "new_subject": suggestions.get(r["position"], r["subject"]),
                     "reply_rate": r["reply_rate"]})

    hard = sum(1 for f in findings if f["severity"] == "hard")
    verdict = "PASS: no findings" if not findings else f"FIX {len(findings)} issue(s) ({hard} hard)"
    order = ["spam-rate", "bounce-rate", "reply-rate", "subject", "weak-step", "unsub-rate", "cadence", "length"]
    ranked = sorted(findings, key=lambda f: (f["severity"] != "hard", order.index(f["rule"])))
    actions = [f"[{f['rule']}] {f['quote']}: {f['fix']}" for f in ranked[:3]]
    return {
        "tool": "sequence_optimizer",
        "verdict": verdict,
        "sequence_name": data.get("sequence_name"),
        "read": {"emails": len(rows), "notes": notes},
        "sequence_metrics": {
            "first_step_sent": first_sent,
            "replies": sum(replied) if replied else None,
            "reply_rate_per_delivered": seq_reply,
            "replies_per_contact": per_contact,
        },
        "steps": rows,
        "findings": findings,
        "next_actions": actions,
        "revised_plan": plan if findings else None,
    }


def fmt(v, suffix="%") -> str:
    return "missing" if v is None else f"{v}{suffix}"


def format_text(r: dict) -> str:
    out = [r["verdict"]]
    out.append(f"Read {r['read']['emails']} email step(s)" +
               (f" from sequence \"{r['sequence_name']}\"." if r["sequence_name"] else "."))
    for n in r["read"]["notes"]:
        out.append(f"  note: {n}")
    m = r["sequence_metrics"]
    out.append(f"Replies: {fmt(m['replies'], '')} | reply rate per delivered: {fmt(m['reply_rate_per_delivered'])} | "
               f"replies per contact: {fmt(m['replies_per_contact'])}")
    out.append("")
    out.append("| # | Day | Sent | Bounce | Open* | Reply | Unsub | Subject |")
    out.append("|---|-----|------|--------|-------|-------|-------|---------|")
    for s in r["steps"]:
        out.append(f"| {s['position']} | {s['day']} | {s['sent']} | {fmt(s['bounce_rate'])} | {fmt(s['open_rate'])} | "
                   f"{fmt(s['reply_rate'])} | {fmt(s['unsub_rate'])} | {s['subject'] or 'missing'} |")
    out.append("*Opens over-count since Apple Mail Privacy Protection (2021); no finding uses them.")
    for i, f in enumerate(r["findings"], 1):
        out.append("")
        out.append(f"{i}. [{f['severity']}] {f['rule']}: {f['quote']}")
        out.append(f"   {f['detail']}. {f['source']}" if f["source"] else f"   {f['detail']}.")
        out.append(f"   Fix: {f['fix']}")
    if r["next_actions"]:
        out.append("")
        out.append("Next actions:")
        out.extend(f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1))
    if r["revised_plan"]:
        out.append("")
        out.append("Revised plan:")
        out.append("| # | Day | Subject |")
        out.append("|---|-----|---------|")
        for p in r["revised_plan"]:
            day = f"{p['day']} -> {p['new_day']}" if p["new_day"] != p["day"] else f"{p['day']}"
            subj = (f"{p['subject']} -> {p['new_subject']}" if p["new_subject"] != p["subject"]
                    else f"{p['subject'] or 'missing'}")
            out.append(f"| {p['position']} | {day} | {subj} |")
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Diagnose a cold email sequence from its send data and print a revised plan.")
    p.add_argument("file", nargs="?", help="Sequence JSON file ('-' for stdin)")
    p.add_argument("--input", dest="input_file", help="Same as the positional file")
    p.add_argument("--company", help="Prospect company, used in subject rewrites")
    p.add_argument("--context", help="Prospect notes, used in subject rewrites")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    args = p.parse_args()
    path = args.input_file or args.file
    if not path:
        print("BLOCKED: no sequence file given (see --help for the JSON shape)", file=sys.stderr)
        return 2
    try:
        data = load(path)
        result = analyze(data, Context(None, args.company, args.context or ""))
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if (args.json or args.format == "json") else format_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
