#!/usr/bin/env python3
"""
Exit Survey Analyzer

Reads cancel-flow exit survey responses and reports reason concentration,
save rate (overall and per reason), survey completion, competitors named and
features requested. Every finding quotes the numbers it came from and gives a
concrete fix.

Usage:
    python3 exit_survey_analyzer.py survey_data.json
    python3 exit_survey_analyzer.py survey_data.json --format json --period "Q1 2026"

Input JSON:
    {"total_cancel_attempts": 120,            # optional; needed for completion rate
     "responses": [{"reason": "PRICE", "mrr": 99, "saved": false,
                    "competitor_name": "...", "feature_name": "..."}]}

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import sys
from collections import defaultdict

EXIT_REASONS = ["PRICE", "LOW_USAGE", "MISSING_FEATURE", "COMPETITOR",
                "PROJECT_END", "COMPLEXITY", "TESTING", "OTHER"]

# Internal heuristics (not published benchmarks); tune to your own history.
THRESHOLDS = {
    "completion_min_pct": 70.0,
    "save_rate_floor_pct": 5.0,
    "save_rate_target_pct": 15.0,
    "concentration_warn_pct": 30.0,
    "concentration_critical_pct": 40.0,
    "min_reason_count": 5,
}

OFFER_FOR_REASON = {
    "PRICE": "offer 30-50% off for 3 months or a cheaper plan",
    "LOW_USAGE": "offer a 1-3 month pause plus a re-onboarding email",
    "MISSING_FEATURE": "show the roadmap item or a workaround, and log the feature name",
    "COMPETITOR": "offer a price match or a migration-help call, and log the competitor",
    "PROJECT_END": "offer a pause or a downgrade to the lowest plan",
    "COMPLEXITY": "offer free onboarding or a setup call",
    "TESTING": "no offer; confirm the account, then cancel without friction",
    "OTHER": "add a free-text follow-up and re-categorise weekly",
}


class InputError(Exception):
    pass


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if v >= 0 else None


def analyze_surveys(data, period):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a 'responses' list")
    responses = data.get("responses")
    if not isinstance(responses, list) or not responses:
        raise InputError("'responses' must be a non-empty list")

    attempts = data.get("total_cancel_attempts")
    if attempts is not None:
        if isinstance(attempts, bool) or not isinstance(attempts, (int, float)) or attempts <= 0:
            raise InputError("'total_cancel_attempts' must be a positive number")
        if attempts < len(responses):
            raise InputError(f"'total_cancel_attempts' ({attempts}) is smaller than the number of responses ({len(responses)})")

    by_reason = defaultdict(lambda: {"count": 0, "saved": 0, "mrr_at_risk": 0.0, "mrr_saved": 0.0, "mrr_rows": 0,
                                     "competitors": defaultdict(int), "features": defaultdict(int)})
    valid = 0
    skipped = []
    unknown_reasons = defaultdict(int)
    missing_mrr = 0
    missing_saved = 0

    for i, r in enumerate(responses):
        if not isinstance(r, dict) or not isinstance(r.get("reason"), str) or not r["reason"].strip():
            skipped.append(f"response #{i + 1}: {json.dumps(r)[:80]} (no 'reason' string)")
            continue
        valid += 1
        raw = r["reason"].strip()
        reason = raw.upper().replace(" ", "_")
        if reason not in EXIT_REASONS:
            unknown_reasons[raw] += 1
            reason = "OTHER"
        s = by_reason[reason]
        s["count"] += 1
        mrr = _num(r.get("mrr"))
        if mrr is None:
            missing_mrr += 1
        else:
            s["mrr_rows"] += 1
            s["mrr_at_risk"] += mrr
        if "saved" not in r:
            missing_saved += 1
        saved = r.get("saved") is True
        if saved:
            s["saved"] += 1
            if mrr is not None:
                s["mrr_saved"] += mrr
        if reason == "COMPETITOR" and isinstance(r.get("competitor_name"), str) and r["competitor_name"].strip():
            s["competitors"][r["competitor_name"].strip()] += 1
        if reason == "MISSING_FEATURE" and isinstance(r.get("feature_name"), str) and r["feature_name"].strip():
            s["features"][r["feature_name"].strip()] += 1

    if valid == 0:
        raise InputError("no response had a usable 'reason' string")

    breakdown = []
    for reason in EXIT_REASONS:
        s = by_reason.get(reason)
        if not s or s["count"] == 0:
            continue
        breakdown.append({
            "reason": reason, "count": s["count"],
            "percentage": round(s["count"] / valid * 100, 1),
            "saved": s["saved"], "save_rate_pct": round(s["saved"] / s["count"] * 100, 1),
            "mrr_at_risk": round(s["mrr_at_risk"], 2), "mrr_saved": round(s["mrr_saved"], 2),
        })
    breakdown.sort(key=lambda x: x["count"], reverse=True)

    comps, feats = defaultdict(int), defaultdict(int)
    for s in by_reason.values():
        for k, v in s["competitors"].items():
            comps[k] += v
        for k, v in s["features"].items():
            feats[k] += v

    total_saved = sum(s["saved"] for s in by_reason.values())
    save_rate = total_saved / valid * 100
    completion = (valid / attempts * 100) if attempts else None

    summary = {
        "total_cancel_attempts": attempts,
        "survey_responses": valid,
        "survey_completion_rate_pct": round(completion, 1) if completion is not None else None,
        "total_saved": total_saved,
        "overall_save_rate_pct": round(save_rate, 1),
        "total_mrr_at_risk": round(sum(s["mrr_at_risk"] for s in by_reason.values()), 2),
        "total_mrr_saved": round(sum(s["mrr_saved"] for s in by_reason.values()), 2),
    }
    notes = []
    if attempts is None:
        notes.append("'total_cancel_attempts' missing: completion rate not computed")
    if missing_mrr:
        notes.append(f"{missing_mrr} response(s) had no usable 'mrr'; MRR totals exclude them")
    if missing_saved:
        notes.append(f"{missing_saved} response(s) had no 'saved' field and were counted as not saved")
    if skipped:
        notes.append(f"{len(skipped)} response(s) skipped: " + "; ".join(skipped[:3]))

    findings = _findings(breakdown, save_rate, completion, valid, attempts, unknown_reasons)
    artifact = _offer_table(breakdown)
    return {
        "period": period,
        "read": {"responses_in_file": len(responses), "responses_used": valid, "responses_skipped": len(skipped)},
        "summary": summary,
        "reason_breakdown": breakdown,
        "top_competitors": [{"name": k, "mentions": v} for k, v in sorted(comps.items(), key=lambda x: -x[1])[:5]],
        "top_requested_features": [{"feature": k, "mentions": v} for k, v in sorted(feats.items(), key=lambda x: -x[1])[:5]],
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "artifact": {"reason_to_offer_table_markdown": artifact},
        "notes": notes,
        "thresholds": {"source": "internal heuristics, not published benchmarks", **THRESHOLDS},
    }


def _findings(breakdown, save_rate, completion, valid, attempts, unknown):
    t = THRESHOLDS
    out = []
    if completion is not None and completion < t["completion_min_pct"]:
        out.append({"severity": "HIGH", "rule": "survey_completion",
                    "evidence": f"{valid} responses / {attempts:g} cancel attempts = {completion:.1f}% (minimum {t['completion_min_pct']:.0f}%)",
                    "fix": "Make the one-question survey a required step before the save offer is shown."})
    if save_rate < t["save_rate_floor_pct"]:
        out.append({"severity": "CRITICAL", "rule": "save_rate_floor",
                    "evidence": f"overall save rate {save_rate:.1f}% (floor {t['save_rate_floor_pct']:.0f}%)",
                    "fix": "Rebuild the reason-to-offer mapping; see the paste-ready table in the artifact section."})
    elif save_rate < t["save_rate_target_pct"]:
        out.append({"severity": "HIGH", "rule": "save_rate_target",
                    "evidence": f"overall save rate {save_rate:.1f}% (target {t['save_rate_target_pct']:.0f}%)",
                    "fix": "A/B test a stronger offer for the largest reason first: " + _top_offer(breakdown)})
    for r in breakdown:
        if r["percentage"] > t["concentration_critical_pct"]:
            sev, lim = "CRITICAL", t["concentration_critical_pct"]
        elif r["percentage"] > t["concentration_warn_pct"]:
            sev, lim = "HIGH", t["concentration_warn_pct"]
        else:
            sev = None
        if sev:
            out.append({"severity": sev, "rule": "reason_concentration",
                        "evidence": f"{r['reason']} = {r['count']} of {valid} responses ({r['percentage']}%, limit {lim:.0f}%)",
                        "fix": f"Treat {r['reason']} as a product/pricing issue, not a cancel-flow issue: " + OFFER_FOR_REASON[r["reason"]] + "; escalate the count to the owner of that area."})
        if r["reason"] != "TESTING" and r["count"] >= t["min_reason_count"] and r["save_rate_pct"] < t["save_rate_floor_pct"]:
            out.append({"severity": "HIGH", "rule": "ineffective_offer",
                        "evidence": f"{r['reason']}: {r['saved']} saved of {r['count']} ({r['save_rate_pct']}%, floor {t['save_rate_floor_pct']:.0f}%)",
                        "fix": f"Replace the current {r['reason']} offer: {OFFER_FOR_REASON[r['reason']]}."})
    for raw, n in unknown.items():
        out.append({"severity": "MEDIUM", "rule": "unknown_reason",
                    "evidence": f"reason \"{raw}\" ({n}x) is not one of {', '.join(EXIT_REASONS)}; counted as OTHER",
                    "fix": f"Map \"{raw}\" to one of the standard reasons in your survey export."})
    order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    out.sort(key=lambda f: order[f["severity"]])
    return out


def _top_offer(breakdown):
    return OFFER_FOR_REASON[breakdown[0]["reason"]] if breakdown else ""


def _offer_table(breakdown):
    rows = ["| Reason | Share | Save rate | Offer to show |", "|---|---|---|---|"]
    for r in breakdown:
        rows.append(f"| {r['reason']} | {r['percentage']}% | {r['save_rate_pct']}% | {OFFER_FOR_REASON[r['reason']]} |")
    return "\n".join(rows)


def format_text(res):
    n = len(res["findings"])
    L = ["PASS: no findings" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"]
    L.append(f"Exit survey analysis, period: {res['period']}")
    rd = res["read"]
    L.append(f"Read {rd['responses_used']} of {rd['responses_in_file']} responses")
    s = res["summary"]
    comp = "n/a" if s["survey_completion_rate_pct"] is None else f"{s['survey_completion_rate_pct']}%"
    L.append(f"Completion {comp} | save rate {s['overall_save_rate_pct']}% ({s['total_saved']} saved) | "
             f"MRR at risk {s['total_mrr_at_risk']:,.2f}, saved {s['total_mrr_saved']:,.2f}")
    L.append("\nReasons")
    L.append(f"{'Reason':<16}{'Count':>6}{'%':>7}{'Saved':>6}{'Save%':>7}{'MRR risk':>11}")
    for r in res["reason_breakdown"]:
        L.append(f"{r['reason']:<16}{r['count']:>6}{r['percentage']:>7}{r['saved']:>6}{r['save_rate_pct']:>7}{r['mrr_at_risk']:>11,.0f}")
    if res["top_competitors"]:
        L.append("\nCompetitors named: " + ", ".join(f"{c['name']} ({c['mentions']})" for c in res["top_competitors"]))
    if res["top_requested_features"]:
        L.append("Features requested: " + ", ".join(f"{c['feature']} ({c['mentions']})" for c in res["top_requested_features"]))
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
    L.append("\nReason-to-offer table (paste-ready)")
    L.append(res["artifact"]["reason_to_offer_table_markdown"])
    L.append("\nThresholds are internal heuristics, not published benchmarks.")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Analyze exit survey responses: reason concentration, save rate, completion. Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input_file", help="JSON file with exit survey response data")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--period", default="unspecified", help="analysis period label (default: unspecified)")
    a = p.parse_args()
    try:
        with open(a.input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        res = analyze_surveys(data, a.period)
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
