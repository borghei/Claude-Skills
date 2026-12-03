#!/usr/bin/env python3
"""Competitor Data Tracker

Checks a directory of per-competitor JSON profiles for missing required
fields, missing or unparseable last_verified dates, and staleness.
The stale threshold is your choice (--stale-days, default 90 is an internal
heuristic; pricing is worth checking monthly per SKILL.md).

Exit codes: 0 = every profile complete and fresh, 1 = findings,
2 = unusable input (missing directory, no JSON files).

Usage:
    python competitor_data_tracker.py competitor_profiles/
    python competitor_data_tracker.py competitor_profiles/ --stale-days 30 --format json
    python competitor_data_tracker.py competitor_profiles/ --today 2026-12-03
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta

REQUIRED = ["name", "website", "positioning", "pricing", "features", "strengths", "weaknesses",
            "best_for", "not_ideal_for", "last_verified"]
RECOMMENDED = ["common_complaints", "migration_notes", "target_audience", "primary_differentiator"]
EXAMPLES = {"name": '"Acme"', "website": '"https://acme.example"', "positioning": '"<their tagline>"',
            "pricing": '{"entry": "$X/mo", "source": "<pricing page URL>"}', "features": '{"<category>": "<rating and notes>"}',
            "strengths": '["<strength with evidence>"]', "weaknesses": '["<weakness with source>"]',
            "best_for": '"<ideal customer>"', "not_ideal_for": '"<poor fit>"', "last_verified": '"YYYY-MM-DD"'}


def track(directory, stale_days, today):
    files = sorted(f for f in os.listdir(directory) if f.endswith(".json"))
    if not files:
        raise ValueError(f"no .json profiles in {directory}")
    cutoff = today - timedelta(days=stale_days)
    profiles = []
    for fn in files:
        p = {"file": fn, "problems": []}
        try:
            with open(os.path.join(directory, fn), "r", encoding="utf-8") as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                raise ValueError("top level is not an object")
        except (OSError, ValueError) as e:
            p.update(competitor=fn, status="UNREADABLE", completeness_pct=None, days_since_verified=None)
            p["problems"].append({"issue": f"unreadable: {e}", "fix": f"Fix the JSON in {fn}; it must be an object with the fields {', '.join(REQUIRED)}."})
            profiles.append(p); continue
        p["competitor"] = str(d.get("name") or fn[:-5])
        missing = [k for k in REQUIRED if not d.get(k)]
        missing_rec = [k for k in RECOMMENDED if not d.get(k)]
        days = None
        lv = d.get("last_verified")
        if lv:
            try:
                dt = datetime.strptime(str(lv), "%Y-%m-%d")
                days = (today - dt).days
                if days < 0:
                    p["problems"].append({"issue": f'last_verified "{lv}" is in the future',
                                          "fix": f'Set last_verified to the real check date (today is {today:%Y-%m-%d}).'})
                elif dt < cutoff:
                    p["problems"].append({"issue": f'last_verified "{lv}" is {days} days old (limit {stale_days})',
                                          "fix": f'Re-check pricing and features against the public pages, then set "last_verified": "{today:%Y-%m-%d}".'})
            except ValueError:
                p["problems"].append({"issue": f'last_verified "{lv}" is not YYYY-MM-DD',
                                      "fix": 'Use the format "YYYY-MM-DD", e.g. "' + today.strftime("%Y-%m-%d") + '".'})
        for k in missing:
            if k == "last_verified" and lv:
                continue
            p["problems"].append({"issue": f"missing required field '{k}'", "fix": f'Add "{k}": {EXAMPLES[k]} to {fn}.'})
        total = len(REQUIRED) + len(RECOMMENDED)
        p["completeness_pct"] = round((total - len(missing) - len(missing_rec)) / total * 100, 1)
        p["days_since_verified"] = days
        p["missing_recommended"] = missing_rec
        p["status"] = "OK" if not p["problems"] else ("INCOMPLETE" if missing else "STALE")
        profiles.append(p)
    bad = [p for p in profiles if p["problems"]]
    n = sum(len(p["problems"]) for p in profiles)
    verdict = "PASS" if not bad else f"FIX {n} issue{'s' if n != 1 else ''} in {len(bad)} of {len(profiles)} profiles"
    nxt = []
    for p in sorted(bad, key=lambda p: -len(p["problems"]))[:3]:
        nxt.append(f"{p['competitor']}: {p['problems'][0]['fix']}")
    return {"verdict": verdict, "directory": directory, "today": today.strftime("%Y-%m-%d"), "stale_days": stale_days,
            "read": {"profiles": len(profiles), "unreadable": sum(1 for p in profiles if p["status"] == "UNREADABLE")},
            "profiles": profiles, "next_actions": nxt}


def format_text(r):
    L = [r["verdict"], f"Read: {r['read']['profiles']} profiles in {r['directory']} ({r['read']['unreadable']} unreadable); "
         f"as of {r['today']}, stale after {r['stale_days']} days", ""]
    L.append(f"{'Competitor':<22}{'Status':<12}{'Filled':>8}{'Days':>7}")
    for p in r["profiles"]:
        c = "-" if p["completeness_pct"] is None else f"{p['completeness_pct']:.0f}%"
        d = "-" if p["days_since_verified"] is None else str(p["days_since_verified"])
        L.append(f"{p['competitor'][:21]:<22}{p['status']:<12}{c:>8}{d:>7}")
    for p in r["profiles"]:
        for x in p["problems"]:
            L += ["", f"{p['file']}: {x['issue']}", f"  Fix: {x['fix']}"]
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Check competitor profile JSON files for completeness and staleness.")
    ap.add_argument("directory", nargs="?", help="directory of competitor profile .json files")
    ap.add_argument("--input", dest="input_opt", help="same as the positional directory")
    ap.add_argument("--stale-days", type=int, default=90, help="days before a profile is stale (default 90, heuristic)")
    ap.add_argument("--today", help="override today's date, YYYY-MM-DD (for reproducible runs)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    d = a.input_opt or a.directory
    if not d:
        print("BLOCKED: no directory given", file=sys.stderr); return 2
    if not os.path.isdir(d):
        print(f"BLOCKED: not a directory: {d}", file=sys.stderr); return 2
    if a.stale_days < 0:
        print("BLOCKED: --stale-days must be >= 0", file=sys.stderr); return 2
    try:
        today = datetime.strptime(a.today, "%Y-%m-%d") if a.today else datetime.now()
    except ValueError:
        print("BLOCKED: --today must be YYYY-MM-DD", file=sys.stderr); return 2
    try:
        res = track(d, a.stale_days, today)
    except (ValueError, OSError) as e:
        print(f"BLOCKED: {e}", file=sys.stderr); return 2
    print(json.dumps(res, indent=2) if (a.format == "json" or a.json) else format_text(res))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
