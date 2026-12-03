#!/usr/bin/env python3
"""Creative fatigue detector.

Reads weekly ad performance rows and reports whether the creative is wearing out.

Usage:
    python3 creative_fatigue_detector.py campaign.json
    python3 creative_fatigue_detector.py campaign.json --format json

Input JSON:
    {"campaign": "Q1 Demo", "platform": "meta", "campaign_type": "conversion",
     "weekly_data": [{"week": "2026-01-06", "impressions": 50000, "clicks": 900,
                      "conversions": 28, "spend": 1400, "frequency": 1.5}, ...]}
    Required per row: week (YYYY-MM-DD), impressions (>0), clicks.
    Optional per row: conversions, spend (CPA needs both), frequency.
    campaign_type: conversion (default) | retargeting.

Exit codes: 0 no fatigue, 1 fatigue signals found, 2 unusable input (including fewer
than 4 weekly rows: too short to say anything about a trend).
All thresholds are internal heuristics (not platform rules); tune them to your account.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

# Internal heuristics, not published benchmarks.
CTR_DECLINE_HIGH = 20      # % drop first -> last week
CTR_DECLINE_MEDIUM = 10
CPA_INCREASE = 15          # % rise first -> last week
FREQ_LIMIT = {"conversion": 3.0, "retargeting": 5.0}
FREQ_WARN_RATIO = 0.7
DECLINE_STREAK = 3         # consecutive weekly CTR drops


class BadInput(Exception):
    pass


def num(row, key, idx, required=False):
    v = row.get(key)
    if v is None:
        if required:
            raise BadInput(f"weekly_data[{idx}] is missing required field '{key}'")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise BadInput(f"weekly_data[{idx}].{key} must be a non-negative number, got {v!r}")
    return float(v)


def load(path):
    try:
        data = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise BadInput(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as e:
        raise BadInput(f"cannot read {path}: {e}")
    except json.JSONDecodeError as e:
        raise BadInput(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("weekly_data"), list):
        raise BadInput("expected a JSON object with a 'weekly_data' list")
    ctype = data.get("campaign_type", "conversion")
    if ctype not in FREQ_LIMIT:
        raise BadInput(f"campaign_type must be one of {sorted(FREQ_LIMIT)}, got {ctype!r}")
    if len(data["weekly_data"]) < DECLINE_STREAK + 1:
        raise BadInput(f"need at least {DECLINE_STREAK + 1} weekly rows to judge a trend (got {len(data['weekly_data'])}); two weeks cannot show fatigue or its absence")
    rows = []
    for i, w in enumerate(data["weekly_data"]):
        if not isinstance(w, dict):
            raise BadInput(f"weekly_data[{i}] must be an object")
        try:
            d = date.fromisoformat(str(w.get("week")))
        except ValueError:
            raise BadInput(f"weekly_data[{i}].week must be YYYY-MM-DD, got {w.get('week')!r}")
        imp = num(w, "impressions", i, True)
        clicks = num(w, "clicks", i, True)
        if imp <= 0:
            raise BadInput(f"weekly_data[{i}].impressions must be > 0 (week {d})")
        if clicks > imp:
            raise BadInput(f"weekly_data[{i}] has more clicks ({clicks:g}) than impressions ({imp:g})")
        conv = num(w, "conversions", i)
        spend = num(w, "spend", i)
        freq = num(w, "frequency", i)
        rows.append({
            "week": d.isoformat(), "impressions": imp, "clicks": clicks,
            "ctr": round(clicks / imp * 100, 2),
            "cvr": round(conv / clicks * 100, 2) if conv is not None and clicks > 0 else None,
            "cpa": round(spend / conv, 2) if spend is not None and conv else None,
            "frequency": freq,
        })
    rows.sort(key=lambda r: r["week"])
    return data, rows


def pct(a, b):
    return (b - a) / a * 100 if a else None


def analyse(data, rows):
    ctype = data.get("campaign_type", "conversion")
    first, last = rows[0], rows[-1]
    findings = []
    sev_rank = {"medium": 1, "high": 2, "critical": 3}

    ctr_ch = pct(first["ctr"], last["ctr"])
    if ctr_ch is not None and ctr_ch < -CTR_DECLINE_HIGH:
        findings.append(("high", "CTR declining",
            f"CTR fell {abs(ctr_ch):.1f}% ({first['ctr']}% in {first['week']} -> {last['ctr']}% in {last['week']}); rule: drop over {CTR_DECLINE_HIGH}% (internal heuristic)",
            f"Launch 3-5 new variants this week that keep the current hook but change the image or first line; target a CTR back above {first['ctr'] * (1 - CTR_DECLINE_HIGH / 100):.2f}%."))
    elif ctr_ch is not None and ctr_ch < -CTR_DECLINE_MEDIUM:
        findings.append(("medium", "CTR softening",
            f"CTR fell {abs(ctr_ch):.1f}% ({first['ctr']}% -> {last['ctr']}%); rule: drop over {CTR_DECLINE_MEDIUM}% (internal heuristic)",
            "Queue 2 new angles now and run them next to the current ad before the drop passes 20%."))

    freqs = [r["frequency"] for r in rows if r["frequency"] is not None]
    if freqs:
        mx = max(freqs)
        lim = FREQ_LIMIT[ctype]
        wk = next(r["week"] for r in rows if r["frequency"] == mx)
        if mx > lim:
            findings.append(("high", "Frequency too high",
                f"frequency {mx:g} in {wk}; limit for {ctype} is {lim:g} (internal heuristic)",
                f"Cap frequency at {lim:g}: widen the audience or exclude people who saw the ad in the last 7 days."))
        elif mx > lim * FREQ_WARN_RATIO:
            findings.append(("medium", "Frequency approaching limit",
                f"frequency {mx:g} in {wk}; warning from {lim * FREQ_WARN_RATIO:.1f}, limit {lim:g} (internal heuristic)",
                f"Add a fresh audience or a second creative before frequency passes {lim:g}."))

    cpa_ch = pct(first["cpa"], last["cpa"]) if first["cpa"] and last["cpa"] else None
    if cpa_ch is not None and cpa_ch > CPA_INCREASE:
        findings.append(("high", "CPA increasing",
            f"CPA rose {cpa_ch:.1f}% ({first['cpa']:g} in {first['week']} -> {last['cpa']:g} in {last['week']}); rule: rise over {CPA_INCREASE}% (internal heuristic)",
            f"Pause the weakest variant and shift its budget to a new one; set a CPA alert at {first['cpa'] * (1 + CPA_INCREASE / 100):.2f}."))

    streak = 0
    for a, b in zip(rows, rows[1:]):
        streak = streak + 1 if b["ctr"] < a["ctr"] else 0
    if streak >= DECLINE_STREAK:
        findings.append(("critical", "Sustained decline",
            f"CTR fell {streak} weeks in a row, ending {last['week']} at {last['ctr']}%; rule: {DECLINE_STREAK}+ consecutive drops (internal heuristic)",
            "Replace the creative now rather than tuning it: new format (static -> video or carousel) and a new angle."))

    sev = max((f[0] for f in findings), key=lambda s: sev_rank[s], default="none")
    return findings, sev, {
        "ctr_change_pct": None if ctr_ch is None else round(ctr_ch, 1),
        "cpa_change_pct": None if cpa_ch is None else round(cpa_ch, 1),
        "max_frequency": max(freqs) if freqs else None,
        "ctr_decline_streak_weeks": streak,
    }


def main():
    p = argparse.ArgumentParser(description="Detect ad creative fatigue from weekly performance JSON.")
    p.add_argument("file", nargs="?", help="campaign JSON (or use --input)")
    p.add_argument("--input", dest="input_")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_ or a.file
    try:
        if not path:
            raise BadInput("no input file given (pass a campaign JSON file)")
        data, rows = load(path)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2

    findings, sev, trend = analyse(data, rows)
    missing = [k for k in ("conversions", "spend", "frequency") if all(r[{"conversions": "cvr", "spend": "cpa", "frequency": "frequency"}[k]] is None for r in rows)]
    actions = []
    for f in sorted(findings, key=lambda f: {"critical": 0, "high": 1, "medium": 2}[f[0]])[:3]:
        actions.append(f[3])
    verdict = "PASS: no fatigue signals" if not findings else f"FIX {len(findings)} signal{'s' if len(findings) != 1 else ''}: fatigue severity {sev}"
    out = {
        "verdict": verdict, "campaign": data.get("campaign", "(unnamed)"),
        "platform": data.get("platform", "(not given)"), "campaign_type": data.get("campaign_type", "conversion"),
        "read": {"weeks": len(rows), "first_week": rows[0]["week"], "last_week": rows[-1]["week"], "not_provided": missing},
        "severity": sev, "trend": trend,
        "findings": [{"severity": s, "signal": n, "evidence": e, "fix": fx} for s, n, e, fx in findings],
        "weekly": rows, "next_actions": actions,
    }
    if fmt == "json":
        print(json.dumps(out, indent=2))
    else:
        print(verdict)
        print(f"Campaign: {out['campaign']} ({out['platform']}, {out['campaign_type']}); read {len(rows)} weeks {rows[0]['week']} to {rows[-1]['week']}")
        if missing:
            print(f"Not provided, so not scored: {', '.join(missing)}")
        print(f"\n{'Week':<12}{'CTR%':>7}{'CVR%':>7}{'CPA':>9}{'Freq':>6}")
        for r in rows:
            f = lambda v, w, d=2: f"{v:>{w}.{d}f}" if v is not None else f"{'n/a':>{w}}"
            print(f"{r['week']:<12}{r['ctr']:>7.2f}{f(r['cvr'], 7)}{f(r['cpa'], 9)}{f(r['frequency'], 6, 1)}")
        for x in out["findings"]:
            print(f"\n[{x['severity']}] {x['signal']}\n  Found: {x['evidence']}\n  Fix: {x['fix']}")
        if actions:
            print("\nNext actions:")
            for i, t in enumerate(actions, 1):
                print(f"  {i}. {t}")
        print(f"\n{verdict}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
