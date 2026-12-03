#!/usr/bin/env python3
"""
Dunning Sequence Analyzer

Reads failed-payment records with their retry attempts and reports recovery
rate overall, by failure reason and by retry attempt, plus the retry days you
actually used. Findings quote payment ids and numbers and give the setting to
change.

Usage:
    python3 dunning_sequence_analyzer.py dunning_data.json
    python3 dunning_sequence_analyzer.py dunning_data.json --format json

Input JSON:
    {"failed_payments": [{"payment_id": "PAY-1", "amount": 99.0,
        "failure_reason": "expired_card",
        "retry_attempts": [{"day": 3, "recovered": false}, {"day": 7, "recovered": true}]}]}

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import sys
from collections import defaultdict

# Internal heuristics. They are NOT published benchmarks; replace them with your
# own processor history once you have a few hundred failures per reason.
FAILURE_REASONS = {
    "expired_card": {"recoverable": True, "heuristic_rate": 0.60},
    "insufficient_funds": {"recoverable": True, "heuristic_rate": 0.50},
    "bank_decline": {"recoverable": True, "heuristic_rate": 0.30},
    "account_closed": {"recoverable": False, "heuristic_rate": 0.05},
    "network_error": {"recoverable": True, "heuristic_rate": 0.85},
    "fraud_flag": {"recoverable": True, "heuristic_rate": 0.20},
    "unknown": {"recoverable": True, "heuristic_rate": 0.35},
}
OVERALL_MIN_PCT = 35.0
OVERALL_CRITICAL_PCT = 20.0
MIN_N = 5
MIN_RETRIES = 4
# Heuristic schedule (internal), used only as the paste-ready artifact.
RETRY_SCHEDULE = [
    {"retry": 1, "day": 3, "rationale": "many card issues clear within a few days"},
    {"retry": 2, "day": 7, "rationale": "next likely paycheck window"},
    {"retry": 3, "day": 12, "rationale": "second paycheck window"},
    {"retry": 4, "day": 18, "rationale": "last attempt before service action"},
]


class InputError(Exception):
    pass


def _amt(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        return None
    return float(v)


def analyze_dunning(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a 'failed_payments' list")
    payments = data.get("failed_payments")
    if not isinstance(payments, list) or not payments:
        raise InputError("'failed_payments' must be a non-empty list")

    by_reason = defaultdict(lambda: {"total": 0, "recovered": 0, "amount": 0.0, "recovered_amount": 0.0})
    by_retry = defaultdict(lambda: {"attempts": 0, "recovered": 0})
    recovery_days, retry_days = [], defaultdict(list)
    skipped, no_amount, unknown_reasons = [], 0, defaultdict(int)
    never_retried, wasted = [], []
    used = recovered_count = 0
    total_amount = recovered_amount = 0.0
    max_retries = 0

    for i, p in enumerate(payments):
        pid = p.get("payment_id", f"#{i + 1}") if isinstance(p, dict) else f"#{i + 1}"
        if not isinstance(p, dict) or not isinstance(p.get("retry_attempts"), list):
            skipped.append(f"{pid}: no 'retry_attempts' list")
            continue
        used += 1
        raw = p.get("failure_reason")
        reason = raw if isinstance(raw, str) and raw else "unknown"
        if reason not in FAILURE_REASONS:
            unknown_reasons[reason] += 1
        amount = _amt(p.get("amount"))
        if amount is None:
            no_amount += 1
            amount = 0.0
        retries = [r for r in p["retry_attempts"] if isinstance(r, dict)]
        max_retries = max(max_retries, len(retries))
        s = by_reason[reason]
        s["total"] += 1
        s["amount"] += amount
        total_amount += amount
        if not retries:
            never_retried.append(str(pid))
        if reason == "account_closed" and len(retries) > 1:
            wasted.append(f"{pid} ({len(retries)} retries)")
        for idx, r in enumerate(retries):
            by_retry[idx]["attempts"] += 1
            if isinstance(r.get("day"), (int, float)) and not isinstance(r.get("day"), bool):
                retry_days[idx].append(r["day"])
            if r.get("recovered") is True:
                recovered_count += 1
                recovered_amount += amount
                s["recovered"] += 1
                s["recovered_amount"] += amount
                by_retry[idx]["recovered"] += 1
                if isinstance(r.get("day"), (int, float)) and not isinstance(r.get("day"), bool):
                    recovery_days.append(r["day"])
                break  # later attempts on a recovered payment are not attempts

    if used == 0:
        raise InputError("no failed payment had a 'retry_attempts' list")

    reasons = []
    for reason, s in sorted(by_reason.items(), key=lambda x: -x[1]["total"]):
        rate = s["recovered"] / s["total"] * 100
        meta = FAILURE_REASONS.get(reason)
        h = meta["heuristic_rate"] * 100 if meta else None
        reasons.append({
            "reason": reason, "total_failures": s["total"], "recovered": s["recovered"],
            "recovery_rate_pct": round(rate, 1), "amount_at_risk": round(s["amount"], 2),
            "amount_recovered": round(s["recovered_amount"], 2),
            "heuristic_rate_pct": h,
            "vs_heuristic": None if h is None else ("above" if rate > h else "below" if rate < h else "at"),
            "recoverable": meta["recoverable"] if meta else None,
        })
    retries_out = []
    for idx in sorted(by_retry):
        s = by_retry[idx]
        days = retry_days.get(idx, [])
        retries_out.append({
            "attempt": idx + 1, "total_attempts": s["attempts"], "recovered": s["recovered"],
            "recovery_rate_pct": round(s["recovered"] / s["attempts"] * 100, 1),
            "median_day": sorted(days)[len(days) // 2] if days else None,
        })
    overall = recovered_count / used * 100
    summary = {
        "total_failed_payments": used, "total_amount_at_risk": round(total_amount, 2),
        "recovered_count": recovered_count, "recovered_amount": round(recovered_amount, 2),
        "overall_recovery_rate_pct": round(overall, 1),
        "average_recovery_day": round(sum(recovery_days) / len(recovery_days), 1) if recovery_days else None,
        "unrecovered_count": used - recovered_count,
        "unrecovered_amount": round(total_amount - recovered_amount, 2),
    }
    notes = []
    if skipped:
        notes.append(f"{len(skipped)} payment(s) skipped: " + "; ".join(skipped[:3]))
    if no_amount:
        notes.append(f"{no_amount} payment(s) had no usable 'amount'; money totals exclude them")

    findings = []
    if overall < OVERALL_CRITICAL_PCT:
        findings.append({"severity": "CRITICAL", "rule": "overall_recovery",
                         "evidence": f"{recovered_count} of {used} recovered = {overall:.1f}% (critical below {OVERALL_CRITICAL_PCT:.0f}%, internal heuristic)",
                         "fix": "Check that dunning emails send and link straight to the payment-update page, then add retries on days 3, 7, 12 and 18."})
    elif overall < OVERALL_MIN_PCT:
        findings.append({"severity": "HIGH", "rule": "overall_recovery",
                         "evidence": f"{recovered_count} of {used} recovered = {overall:.1f}% (minimum {OVERALL_MIN_PCT:.0f}%, internal heuristic)",
                         "fix": "Review retry days against the schedule below and add an in-app payment-update banner."})
    for r in reasons:
        if r["recoverable"] and r["total_failures"] >= MIN_N and r["vs_heuristic"] == "below":
            fix = {"expired_card": "Turn on the automatic card updater at your payment processor (Stripe: card account updater).",
                   "insufficient_funds": "Move retries to the 1st and 15th of the month and add a day-12 retry."}.get(
                r["reason"], f"Add a payment-update email for {r['reason']} failures and a retry on day 7.")
            findings.append({"severity": "HIGH" if r["reason"] == "expired_card" else "MEDIUM", "rule": "reason_below_heuristic",
                             "evidence": f"{r['reason']}: {r['recovered']} of {r['total_failures']} recovered = {r['recovery_rate_pct']}% (heuristic {r['heuristic_rate_pct']:.0f}%)",
                             "fix": fix})
    if wasted:
        findings.append({"severity": "MEDIUM", "rule": "retrying_unrecoverable",
                         "evidence": "account_closed payments retried more than once: " + ", ".join(wasted[:5]),
                         "fix": "Stop retrying account_closed failures; send one payment-method request and move to service action."})
    if never_retried:
        findings.append({"severity": "HIGH", "rule": "never_retried",
                         "evidence": f"{len(never_retried)} payment(s) have no retry attempts: " + ", ".join(never_retried[:5]),
                         "fix": "Enable automatic retries in billing settings so every failure gets the day 3/7/12/18 schedule."})
    if max_retries < MIN_RETRIES:
        findings.append({"severity": "MEDIUM", "rule": "retry_count",
                         "evidence": f"most retries on any payment = {max_retries} (heuristic minimum {MIN_RETRIES})",
                         "fix": f"Configure {MIN_RETRIES} retries on days 3, 7, 12 and 18 before service action."})
    for raw, n in unknown_reasons.items():
        findings.append({"severity": "MEDIUM", "rule": "unknown_failure_reason",
                         "evidence": f"failure_reason \"{raw}\" ({n}x) is not one of {', '.join(FAILURE_REASONS)}; no heuristic applied",
                         "fix": f"Map \"{raw}\" to a standard reason in your export."})
    order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    findings.sort(key=lambda f: order[f["severity"]])
    sched = ["| Retry | Day | Why |", "|---|---|---|"] + [f"| {r['retry']} | {r['day']} | {r['rationale']} |" for r in RETRY_SCHEDULE]
    return {
        "read": {"payments_in_file": len(payments), "payments_used": used, "payments_skipped": len(skipped)},
        "summary": summary, "by_failure_reason": reasons, "by_retry_attempt": retries_out,
        "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
        "artifact": {"retry_schedule_markdown": "\n".join(sched)},
        "notes": notes,
        "thresholds": {"source": "internal heuristics, not published benchmarks",
                       "overall_min_pct": OVERALL_MIN_PCT, "overall_critical_pct": OVERALL_CRITICAL_PCT,
                       "per_reason_min_n": MIN_N, "min_retries": MIN_RETRIES},
    }


def format_text(res):
    n = len(res["findings"])
    L = ["PASS: no findings" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"]
    rd, s = res["read"], res["summary"]
    L.append(f"Read {rd['payments_used']} of {rd['payments_in_file']} failed payments")
    avg = "n/a" if s["average_recovery_day"] is None else s["average_recovery_day"]
    L.append(f"Recovered {s['recovered_count']} ({s['overall_recovery_rate_pct']}%), {s['recovered_amount']:,.2f} of {s['total_amount_at_risk']:,.2f} at risk; "
             f"unrecovered {s['unrecovered_count']} ({s['unrecovered_amount']:,.2f}); average recovery day {avg}")
    L.append("\nBy failure reason (heuristic = internal, not a published benchmark)")
    L.append(f"{'Reason':<20}{'Total':>6}{'Recov':>6}{'Rate%':>7}{'Heur%':>7}")
    for r in res["by_failure_reason"]:
        h = "n/a" if r["heuristic_rate_pct"] is None else f"{r['heuristic_rate_pct']:.0f}"
        L.append(f"{r['reason']:<20}{r['total_failures']:>6}{r['recovered']:>6}{r['recovery_rate_pct']:>7}{h:>7}")
    L.append("\nBy retry attempt")
    L.append(f"{'Attempt':>8}{'Tried':>7}{'Recov':>7}{'Rate%':>7}{'Median day':>12}")
    for r in res["by_retry_attempt"]:
        md = "n/a" if r["median_day"] is None else r["median_day"]
        L.append(f"{r['attempt']:>8}{r['total_attempts']:>7}{r['recovered']:>7}{r['recovery_rate_pct']:>7}{md:>12}")
    if res["notes"]:
        L.append("\nNotes")
        L += [f"  - {x}" for x in res["notes"]]
    if res["findings"]:
        L.append("\nFindings")
        for f in res["findings"]:
            L.append(f"[{f['severity']}] {f['rule']}: {f['evidence']}\n    Fix: {f['fix']}")
        L.append("\nNext actions")
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append("\nRetry schedule (paste-ready, internal heuristic)")
    L.append(res["artifact"]["retry_schedule_markdown"])
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Analyze failed-payment recovery by reason and retry attempt. Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input_file", help="JSON file with failed payment and retry data")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        with open(a.input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        res = analyze_dunning(data)
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {a.input_file}: {e}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"error: {a.input_file} is not valid JSON: {e}", file=sys.stderr)
        sys.exit(2)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else format_text(res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
