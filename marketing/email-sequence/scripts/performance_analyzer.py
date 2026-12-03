#!/usr/bin/env python3
"""
Email Sequence Performance Analyzer

Reads per-email metrics for one lifecycle sequence and reports what needs
fixing: spam complaints, bounces, unsubscribes, weak clicks, click cliffs and
low sequence conversion. Every finding quotes your numbers and states the
change to make. Opens are shown but never judged (Apple Mail Privacy
Protection, 2021, preloads tracking pixels, so opens are inflated).

Input JSON:
{
  "sequence_name": "Welcome Onboarding",
  "sequence_type": "welcome",            # welcome|nurture|re_engagement|trial_expiration|post_purchase
  "targets": {"click_rate": 8, "unsubscribe_rate": 0.4, "conversion_rate": 4},   # optional, percent
  "emails": [
    {"position": 1, "subject": "Welcome", "day": 0, "sent": 1000, "delivered": 980,
     "opened": 620, "clicked": 180, "converted": 45, "unsubscribed": 3, "complaints": 0}
  ]
}
Only "emails" with "sent" or "delivered" is required. Missing metrics are
reported as missing, never scored as zero.

Usage:
    python3 performance_analyzer.py metrics.json
    python3 performance_analyzer.py metrics.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HEURISTIC = "internal heuristic"
GOOGLE_2024 = "Google Email sender guidelines (bulk senders), Feb 2024"

# Spam-complaint ceilings published by Google for bulk senders (2024): stay below 0.10%, never reach 0.30%.
COMPLAINT_TARGET = 0.10
COMPLAINT_CEILING = 0.30
BOUNCE_MAX = 2.0           # heuristic
MIN_DELIVERED = 100        # heuristic: below this, rates are too noisy to judge
CLIFF_RATIO = 0.5          # heuristic: click rate halves from one email to the next

# Heuristic defaults per sequence type (lower bounds of commonly quoted ranges; no single
# published source). Override with "targets" in the input.
DEFAULT_TARGETS = {
    "welcome":          {"click_rate": 10, "unsubscribe_rate": 0.5, "conversion_rate": 5},
    "nurture":          {"click_rate": 3,  "unsubscribe_rate": 0.3, "conversion_rate": 1},
    "re_engagement":    {"click_rate": 2,  "unsubscribe_rate": 3.0, "conversion_rate": 3},
    "trial_expiration": {"click_rate": 8,  "unsubscribe_rate": 0.5, "conversion_rate": 10},
    "post_purchase":    {"click_rate": 5,  "unsubscribe_rate": 0.3, "conversion_rate": 2},
}
COUNT_FIELDS = ("sent", "delivered", "bounced", "opened", "clicked", "converted", "unsubscribed", "complaints")
SEVERITY_ORDER = {"complaints": 0, "bounces": 1, "unsubscribes": 2, "clicks": 3, "click-cliff": 4, "conversion": 5}


class InputError(Exception):
    pass


def pct(num, den):
    if num is None or not den:
        return None
    return round(num / den * 100, 2)


def fmt(v, suffix="%"):
    return "missing" if v is None else f"{v}{suffix}"


# --------------------------------------------------------------------------- load

def load(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON (line {e.lineno})")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e.__class__.__name__}")
    if not isinstance(data, dict) or not isinstance(data.get("emails"), list) or not data["emails"]:
        raise InputError(f"{path} needs an object with a non-empty \"emails\" list")
    for i, e in enumerate(data["emails"], 1):
        if not isinstance(e, dict):
            raise InputError(f"emails[{i}] is not an object")
        for k in COUNT_FIELDS:
            v = e.get(k)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                raise InputError(f"emails[{i}].{k} must be a non-negative number, got {v!r}")
        if e.get("sent") is None and e.get("delivered") is None:
            raise InputError(f"emails[{i}] has neither \"sent\" nor \"delivered\"")
        sent, dlv = e.get("sent"), e.get("delivered")
        if sent is not None and dlv is not None and dlv > sent:
            raise InputError(f"emails[{i}] delivered ({dlv}) is more than sent ({sent})")
        base = dlv if dlv is not None else sent
        for k in ("opened", "clicked", "unsubscribed", "complaints"):
            if e.get(k) is not None and e[k] > base:
                raise InputError(f"emails[{i}] {k} ({e[k]}) is more than delivered ({base})")
    targets = data.get("targets")
    if targets is not None and not isinstance(targets, dict):
        raise InputError("\"targets\" must be an object of percentages")
    return data


# --------------------------------------------------------------------------- analysis

def analyze(data: dict) -> dict:
    seq_type = data.get("sequence_type")
    user_targets = data.get("targets") or {}
    defaults = DEFAULT_TARGETS.get(seq_type, {})
    targets, target_src = {}, {}
    for k in ("click_rate", "unsubscribe_rate", "conversion_rate"):
        if isinstance(user_targets.get(k), (int, float)):
            targets[k], target_src[k] = user_targets[k], "your target"
        elif k in defaults:
            targets[k], target_src[k] = defaults[k], f"{HEURISTIC} default for {seq_type}"

    missing, notes, rows = set(), [], []
    for i, e in enumerate(data["emails"], 1):
        sent, dlv, bounced = e.get("sent"), e.get("delivered"), e.get("bounced")
        if dlv is None and sent is not None and bounced is not None:
            dlv = sent - bounced
            notes.append(f"Email {e.get('position', i)}: delivered derived as sent - bounced = {dlv}")
        base = dlv if dlv is not None else sent
        if dlv is None:
            notes.append(f"Email {e.get('position', i)}: delivered missing, rates use sent ({sent})")
        if bounced is None and sent is not None and e.get("delivered") is not None:
            bounced = sent - e["delivered"]
        for k in ("clicked", "converted", "unsubscribed", "complaints", "opened"):
            if e.get(k) is None:
                missing.add(k)
        rows.append({
            "position": e.get("position", i),
            "subject": e.get("subject", ""),
            "day": e.get("day"),
            "sent": sent, "delivered": base, "bounced": bounced,
            "clicked": e.get("clicked"), "converted": e.get("converted"),
            "unsubscribed": e.get("unsubscribed"), "complaints": e.get("complaints"),
            "open_rate": pct(e.get("opened"), base),
            "click_rate": pct(e.get("clicked"), base),
            "click_to_open": pct(e.get("clicked"), e.get("opened")),
            "conversion_rate": pct(e.get("converted"), base),
            "unsubscribe_rate": pct(e.get("unsubscribed"), base),
            "complaint_rate": pct(e.get("complaints"), base),
            "bounce_rate": pct(bounced, sent),
        })

    findings = []

    def add(kind, email, quote, threshold, source, fix):
        findings.append({"rule": kind, "email": email, "quote": quote, "threshold": threshold,
                         "source": source, "fix": fix})

    def label(r):
        return f"Email {r['position']}" + (f" (\"{r['subject']}\")" if r["subject"] else "")

    prev = None
    for r in rows:
        d = r["delivered"]
        small = d is not None and d < MIN_DELIVERED
        # complaints: sourced, judged even on small sends
        if r["complaint_rate"] is not None and r["complaint_rate"] >= COMPLAINT_TARGET:
            allowed = int(d * COMPLAINT_TARGET / 100)
            add("complaints", r["position"],
                f"{label(r)}: {r['complaints']} complaints / {d} delivered = {r['complaint_rate']}%",
                f"< {COMPLAINT_TARGET}% (never {COMPLAINT_CEILING}%)", GOOGLE_2024,
                f"At {d} delivered you can afford at most {allowed} complaint(s). Stop sending this email to "
                f"contacts with no click in the last 90 days, put the unsubscribe link in the first two lines, "
                f"and confirm the one-click List-Unsubscribe header (RFC 8058) is set.")
        if small:
            notes.append(f"{label(r)}: {d} delivered is under {MIN_DELIVERED}; click and unsubscribe "
                         "rates not judged (too noisy).")
            prev = r
            continue
        # unsubscribes
        t = targets.get("unsubscribe_rate")
        if t is not None and r["unsubscribe_rate"] is not None and r["unsubscribe_rate"] > t:
            allowed = int(d * t / 100)
            if prev is not None and prev.get("day") is not None and r["day"] is not None:
                gap = r["day"] - prev["day"]
                move = (f"It goes out {gap} day(s) after Email {prev['position']}; move it to Day "
                        f"{r['day'] + max(gap, 1)} (double the gap) or cut it.")
            else:
                move = "Say in the first line why they get this email and what the next one brings."
            add("unsubscribes", r["position"],
                f"{label(r)}: {r['unsubscribed']} unsubscribes / {d} delivered = {r['unsubscribe_rate']}%",
                f"<= {t}% (at most {allowed} at this volume)", target_src["unsubscribe_rate"], move)
        # clicks
        t = targets.get("click_rate")
        if t is not None and r["click_rate"] is not None and r["click_rate"] < t:
            need = int(-(-d * t // 100)) - r["clicked"]
            cto = r["click_to_open"]
            if cto is not None and r["open_rate"] is not None and r["open_rate"] >= 30:
                where = (f"Opens look fine ({r['open_rate']}%, directional) but click-to-open is {cto}%: "
                         "rewrite the body, not the subject. Keep one link, place it in the first three lines, "
                         "and make the button say the outcome (e.g. 'See your first report').")
            else:
                where = (f"Check the subject first: python3 scripts/subject_line_scorer.py \"{r['subject']}\". "
                         "Then cut the body to one link in the first three lines.")
            add("clicks", r["position"],
                f"{label(r)}: {r['clicked']} clicks / {d} delivered = {r['click_rate']}%",
                f">= {t}% ({need} more clicks at this volume)", target_src["click_rate"], where)
        # click cliff
        if prev is not None and prev.get("click_rate") and r["click_rate"] is not None \
                and prev["delivered"] and prev["delivered"] >= MIN_DELIVERED \
                and r["click_rate"] <= prev["click_rate"] * CLIFF_RATIO:
            nxt = rows[rows.index(r) + 1] if rows.index(r) + 1 < len(rows) else None
            fix = (f"Hold out half the audience from Email {r['position']} and send Email {nxt['position']} on "
                   f"Day {r['day']} instead; keep the email only if the full path converts better."
                   if nxt and r["day"] is not None else
                   f"Rewrite Email {r['position']} around the one action Email {prev['position']} drove, "
                   "or cut it.")
            add("click-cliff", r["position"],
                f"click rate fell from {prev['click_rate']}% (Email {prev['position']}) to {r['click_rate']}% "
                f"({label(r)})", f"drop smaller than {int(CLIFF_RATIO * 100)}%", HEURISTIC, fix)
        prev = r

    # bounces (sequence level)
    sent_total = sum(r["sent"] for r in rows if r["sent"] is not None and r["bounced"] is not None)
    bounced_total = sum(r["bounced"] for r in rows if r["sent"] is not None and r["bounced"] is not None)
    bounce_rate = pct(bounced_total, sent_total) if sent_total else None
    if bounce_rate is not None and bounce_rate > BOUNCE_MAX:
        worst = max((r for r in rows if r["bounce_rate"] is not None), key=lambda r: r["bounce_rate"])
        add("bounces", None, f"{bounced_total} bounced / {sent_total} sent = {bounce_rate}% "
            f"(worst: {label(worst)} at {worst['bounce_rate']}%)", f"<= {BOUNCE_MAX}%", HEURISTIC,
            f"Suppress the {bounced_total} bounced addresses now and validate addresses at signup "
            "(double opt-in or real-time verification) before they enter this sequence.")

    # sequence conversion
    conv_rows = [r for r in rows if r["converted"] is not None]
    first = rows[0]["delivered"]
    seq_conv = pct(sum(r["converted"] for r in conv_rows), first) if conv_rows and first else None
    t = targets.get("conversion_rate")
    if t is not None and seq_conv is not None and first >= MIN_DELIVERED and seq_conv < t:
        best = max(conv_rows, key=lambda r: r["converted"])
        worst = min((r for r in conv_rows if r is not best), key=lambda r: r["converted"], default=None)
        need = int(-(-first * t // 100)) - sum(r["converted"] for r in conv_rows)
        if worst is not None:
            fix = (f"{label(best)} converts most ({best['converted']}); {label(worst)} converts least "
                   f"({worst['converted']}). Replace {label(worst)}'s CTA with {label(best)}'s offer and CTA "
                   "for half the audience and compare conversions.")
        else:
            fix = "Add a second email with a direct offer (trial extension, setup call) two days after the first."
        add("conversion", None,
            f"{sum(r['converted'] for r in conv_rows)} conversions / {first} entered = {seq_conv}%",
            f">= {t}% ({need} more conversions)", target_src["conversion_rate"], fix)

    if not targets:
        notes.append("No sequence_type or targets given: click, unsubscribe and conversion targets not applied. "
                     "Add \"sequence_type\" or \"targets\" to judge them.")
    if "opened" not in missing:
        notes.append("Open rates are shown for reference only: Apple Mail Privacy Protection (2021) preloads "
                     "tracking pixels, so opens are inflated and are never judged here.")

    findings.sort(key=lambda f: SEVERITY_ORDER[f["rule"]])
    return {
        "verdict": "PASS" if not findings else "FIX",
        "sequence_name": data.get("sequence_name", "(unnamed)"),
        "sequence_type": seq_type or "missing",
        "read": {"emails": len(rows), "missing_metrics": sorted(missing)},
        "targets": {k: {"value": v, "source": target_src[k]} for k, v in targets.items()},
        "aggregate": {
            "entered": first,
            "sequence_conversion_rate": seq_conv,
            "bounce_rate": bounce_rate,
            "total_complaints": sum(r["complaints"] for r in rows if r["complaints"] is not None)
            if "complaints" not in missing else None,
        },
        "emails": rows,
        "findings": findings,
        "notes": notes,
        "next_actions": [(f"Email {f['email']}: " if f["email"] is not None else "") + f["fix"]
                         for f in findings[:3]],
    }


# --------------------------------------------------------------------------- output

def render_text(res: dict, path: str) -> str:
    n = len(res["findings"])
    out = ["PASS" if not n else f"FIX {n} issue{'s' if n != 1 else ''}"]
    out.append(f"Read {res['read']['emails']} emails from {path} | sequence: {res['sequence_name']} "
               f"| type: {res['sequence_type']}")
    if res["read"]["missing_metrics"]:
        out.append(f"Missing in one or more emails (those cells not judged): {', '.join(res['read']['missing_metrics'])}")
    if res["targets"]:
        out.append("Targets: " + "; ".join(f"{k} {v['value']}% ({v['source']})" for k, v in res["targets"].items()))
    out.append("")
    out.append("| # | Day | Delivered | Click% | Conv% | Unsub% | Complaint% | Open% (directional) | Subject |")
    out.append("|---|-----|-----------|--------|-------|--------|------------|---------------------|---------|")
    for r in res["emails"]:
        out.append(f"| {r['position']} | {fmt(r['day'], '')} | {fmt(r['delivered'], '')} | {fmt(r['click_rate'])} | "
                   f"{fmt(r['conversion_rate'])} | {fmt(r['unsubscribe_rate'])} | {fmt(r['complaint_rate'])} | "
                   f"{fmt(r['open_rate'])} | {r['subject'][:40]} |")
    agg = res["aggregate"]
    out.append("")
    out.append(f"Sequence conversion: {fmt(agg['sequence_conversion_rate'])} of {agg['entered']} entered | "
               f"Bounce rate: {fmt(agg['bounce_rate'])}")
    if res["findings"]:
        out.append("")
        out.append("Findings:")
        for i, f in enumerate(res["findings"], 1):
            out.append(f"  {i}. [{f['rule']}] {f['quote']} (rule: {f['threshold']}; {f['source']})")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
        out.append("Next actions:")
        for a in res["next_actions"]:
            out.append(f"  - {a}")
    if res["notes"]:
        out.append("")
        out.append("Notes:")
        for note in res["notes"]:
            out.append(f"  - {note}")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze lifecycle email sequence metrics and say what to fix.")
    parser.add_argument("file", help="metrics JSON (see module docstring for the shape)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt_ = "json" if args.json else args.format
    try:
        res = analyze(load(args.file))
    except InputError as e:
        print(json.dumps({"verdict": "BLOCKED", "error": str(e)}) if fmt_ == "json" else f"BLOCKED: {e}")
        return 2
    print(json.dumps(res, indent=2) if fmt_ == "json" else render_text(res, args.file))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
