#!/usr/bin/env python3
"""Forecast Accuracy Tracker - measures forecast error (MAPE), bias and trend from
period-by-period forecast vs actual figures, and gives a calibration factor.

Periods or categories with an actual of 0 cannot be scored as a percentage; they
are listed as skipped, never counted as perfect.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 forecast_accuracy_tracker.py forecast.json
    python3 forecast_accuracy_tracker.py forecast.json --format json
"""

import argparse
import json
import sys

# Internal heuristics (rules of thumb, not measured benchmarks).
MAPE_LIMIT = 15.0        # % mean absolute error
BIAS_LIMIT = 10.0        # % net over/under
ENTRY_LIMIT = 25.0       # % error on one category entry
MIN_PERIODS_TREND = 4    # need two halves of >= 2 periods


class InputError(Exception):
    pass


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def money(v):
    v = float(v)
    if abs(v) >= 1_000_000:
        return f"${v / 1_000_000:,.2f}M"
    if abs(v) >= 1_000:
        return f"${v / 1_000:,.1f}K"
    return f"${v:,.0f}"


def clean(rows, kind, name_key):
    """Return (usable rows, skipped notes). Raise nothing; caller decides."""
    ok, skipped = [], []
    for i, r in enumerate(rows, 1):
        label = f"{kind} #{i}"
        if not isinstance(r, dict):
            skipped.append(f"{label}: not an object")
            continue
        label = f"{kind} {r.get(name_key, i)!r}"
        f, a = r.get("forecast"), r.get("actual")
        if not is_num(f) or not is_num(a):
            skipped.append(f"{label}: forecast={f!r} actual={a!r} must both be numbers")
        elif a == 0:
            skipped.append(f"{label}: actual is 0, percentage error undefined")
        elif a < 0 or f < 0:
            skipped.append(f"{label}: negative value")
        else:
            ok.append({"name": str(r.get(name_key, i)), "forecast": f, "actual": a})
    return ok, skipped


def mape(rows):
    return sum(abs(r["actual"] - r["forecast"]) / r["actual"] for r in rows) / len(rows) * 100


def bias_pct(rows):
    return sum(r["forecast"] - r["actual"] for r in rows) / sum(r["actual"] for r in rows) * 100


def analyze(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with forecast_periods")
    if "forecast_periods" not in data:
        raise InputError("missing required field: forecast_periods")
    raw = data["forecast_periods"]
    if not isinstance(raw, list) or not raw:
        raise InputError("forecast_periods must be a non-empty list of {period, forecast, actual}")
    periods, skipped = clean(raw, "period", "period")
    if not periods:
        raise InputError("no usable periods; " + "; ".join(skipped[:3]))

    findings, not_assessed = [], []
    m = mape(periods)
    b = bias_pct(periods)
    factor = sum(p["actual"] for p in periods) / sum(p["forecast"] for p in periods) if sum(p["forecast"] for p in periods) else None
    per = [{"period": p["name"], "forecast": p["forecast"], "actual": p["actual"],
            "error_pct": round((p["forecast"] - p["actual"]) / p["actual"] * 100, 1)} for p in periods]

    if len(periods) < 3:
        not_assessed.append(f"reliability: only {len(periods)} usable period(s); MAPE and bias are anecdotal below 3")
        findings.append({
            "rule": "history", "severity": "medium",
            "quote": f"only {len(periods)} usable period(s): " + ", ".join(f"{p['name']} forecast {money(p['forecast'])} vs actual {money(p['actual'])}" for p in periods[:3]),
            "threshold": "3+ periods for a MAPE/bias reading (internal heuristic); trend needs 4+",
            "fix": f"Add at least {3 - len(periods)} more closed period(s) of forecast and actual before treating this as a pass."})

    if m > MAPE_LIMIT:
        worst = max(per, key=lambda x: abs(x["error_pct"]))
        findings.append({
            "rule": "mape", "severity": "high" if m > 25 else "medium",
            "quote": f"MAPE {m:.1f}% over {len(periods)} periods; worst {worst['period']}: forecast {money(worst['forecast'])} vs actual {money(worst['actual'])} ({worst['error_pct']:+.1f}%)",
            "threshold": f"MAPE > {MAPE_LIMIT:.0f}% (internal heuristic)",
            "fix": f"Forecast from deal-level commit/best-case categories instead of a top-down number, and review {worst['period']} deal by deal to find which stage probabilities were wrong."})
    if abs(b) > BIAS_LIMIT:
        direction = "over" if b > 0 else "under"
        findings.append({
            "rule": "bias", "severity": "medium",
            "quote": f"net bias {b:+.1f}%: forecasts summed to {money(sum(p['forecast'] for p in periods))} against actuals of {money(sum(p['actual'] for p in periods))}",
            "threshold": f"|net bias| > {BIAS_LIMIT:.0f}% (internal heuristic)",
            "fix": f"Systematically {direction}-forecasting: multiply the next raw forecast by {factor:.2f} (sum actual / sum forecast over these periods) until the bias is under {BIAS_LIMIT:.0f}%."})

    trend = {"trend": "not assessed"}
    if len(periods) >= MIN_PERIODS_TREND:
        mid = len(periods) // 2
        early, recent = mape(periods[:mid]), mape(periods[mid:])
        trend = {"trend": "improving" if recent < early - 1 else "declining" if recent > early + 1 else "stable",
                 "early_mape": round(early, 1), "recent_mape": round(recent, 1)}
        if trend["trend"] == "declining":
            findings.append({
                "rule": "trend", "severity": "medium",
                "quote": f"MAPE rose from {early:.1f}% (first {mid} periods) to {recent:.1f}% (last {len(periods) - mid})",
                "threshold": "recent-half MAPE more than 1 point above early-half MAPE (internal heuristic)",
                "fix": "Compare the process between the two halves (new reps, new segment, stage-definition change) and lock the forecast call to one written definition of commit."})
    else:
        not_assessed.append(f"trend: needs {MIN_PERIODS_TREND}+ usable periods, have {len(periods)}")

    categories = {}
    cb = data.get("category_breakdowns")
    if cb is not None:
        if not isinstance(cb, dict):
            raise InputError("category_breakdowns must be an object of name -> list of {category, forecast, actual}")
        for name, entries in cb.items():
            if not isinstance(entries, list):
                skipped.append(f"category group {name!r}: not a list")
                continue
            rows, sk = clean(entries, f"{name} entry", "category")
            skipped += sk
            if not rows:
                not_assessed.append(f"category group {name!r}: no usable entries")
                continue
            ents = []
            for r in rows:
                e = (r["forecast"] - r["actual"]) / r["actual"] * 100
                ents.append({"category": r["name"], "forecast": r["forecast"], "actual": r["actual"], "error_pct": round(e, 1)})
                if abs(e) > ENTRY_LIMIT:
                    haircut = r["actual"] / r["forecast"] if r["forecast"] else None
                    findings.append({
                        "rule": "category_error", "severity": "medium",
                        "quote": f"{name} / {r['name']}: forecast {money(r['forecast'])} vs actual {money(r['actual'])} ({e:+.1f}%)",
                        "threshold": f"|error| > {ENTRY_LIMIT:.0f}% on one entry (internal heuristic)",
                        "fix": (f"Coach {r['name']} on commit discipline; until it improves, scale their forecast by {haircut:.2f} "
                                f"(actual/forecast) when rolling up." if haircut else f"Review {r['name']}'s forecast inputs.")})
            ents.sort(key=lambda x: -abs(x["error_pct"]))
            categories[name] = {"mape": round(mape(rows), 1), "entries": ents}

    if skipped:
        findings.append({
            "rule": "unreadable_rows", "severity": "medium",
            "quote": "; ".join(skipped[:3]) + (f" (+{len(skipped) - 3} more)" if len(skipped) > 3 else ""),
            "threshold": "every row needs numeric forecast and a non-zero numeric actual",
            "fix": "Correct these rows in the export; they were excluded from every figure."})

    sev = {"high": 0, "medium": 1}
    findings.sort(key=lambda f: sev[f["severity"]])
    return {
        "read": {"periods_in_file": len(raw), "periods_used": len(periods), "rows_skipped": len(skipped)},
        "mape_pct": round(m, 1), "net_bias_pct": round(b, 1),
        "calibration_factor": round(factor, 3) if factor else None,
        "periods": per, "trend": trend, "categories": categories,
        "findings": findings, "not_assessed": not_assessed,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render_text(r):
    L = [f"Read: {r['read']['periods_used']} of {r['read']['periods_in_file']} periods, {r['read']['rows_skipped']} row(s) skipped",
         f"MAPE {r['mape_pct']}% | net bias {r['net_bias_pct']:+}% | calibration factor {r['calibration_factor']}",
         f"Trend: {r['trend']['trend']}" + (f" ({r['trend']['early_mape']}% -> {r['trend']['recent_mape']}%)" if "early_mape" in r["trend"] else "")]
    for p in r["periods"]:
        L.append(f"  {p['period']:10s} forecast {money(p['forecast']):>9s}  actual {money(p['actual']):>9s}  {p['error_pct']:+6.1f}%")
    for name, c in r["categories"].items():
        L.append(f"{name}: MAPE {c['mape']}%")
        for e in c["entries"]:
            L.append(f"  {e['category']:20s} {e['error_pct']:+6.1f}%")
    if r["findings"]:
        L += ["", "Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['severity']}] {f['rule']}: {f['quote']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if r["not_assessed"]:
        L += ["", "Not assessed"] + [f"- {n}" for n in r["not_assessed"]]
    if r["next_actions"]:
        L += ["", "Next actions (ranked)"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Measure forecast accuracy (MAPE), bias and trend from forecast vs actual data.")
    p.add_argument("file", nargs="?", help="forecast JSON file (or use --input)")
    p.add_argument("--input", help="forecast JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.file
    if not path:
        print("BLOCKED: no input file given (positional or --input)", file=sys.stderr)
        return 2
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError) as e:
        print(f"BLOCKED: cannot read {path}: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"BLOCKED: {path} is not valid JSON: {e}", file=sys.stderr)
        return 2
    try:
        r = analyze(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
