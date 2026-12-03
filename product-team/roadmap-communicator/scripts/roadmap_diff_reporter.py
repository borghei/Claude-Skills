#!/usr/bin/env python3
"""
roadmap_diff_reporter.py - diff two roadmap snapshots into a what-changed memo
and flag changes stakeholders must be told about.

Exit codes: 0 no flagged changes, 1 flagged changes, 2 unusable input.
Flagged: slipped dates, removed commit/plan items, confidence downgrades,
window moved later. Added, accelerated and upgraded items are reported, not flagged.

Usage:
    python3 roadmap_diff_reporter.py previous.json current.json
    python3 roadmap_diff_reporter.py --previous q1.json --current q2.json --format json

Same roadmap shape as roadmap_audience_translator.py. Items match on
"id" when present, otherwise on theme + name.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from roadmap_io import BANDS, InputError, WINDOWS, emit, load_roadmap, norm_band, parse_date

BAND_RANK = {b: k for k, b in enumerate(reversed(BANDS))}  # higher = firmer


def index(rm: dict[str, Any], label: str) -> dict[str, dict[str, Any]]:
    idx: dict[str, dict[str, Any]] = {}
    for t in rm["themes"]:
        for i in t.get("initiatives") or []:
            name = str(i.get("name") or "")
            key = str(i["id"]) if i.get("id") else f"{t.get('name','')}::{name}"
            if not name and not i.get("id"):
                raise InputError(f"{label}: an initiative under theme {t.get('name','')!r} has no name or id")
            if key in idx:
                raise InputError(f"{label}: duplicate initiative {key!r}; add a unique \"id\" to each")
            c = dict(i)
            c["_theme"] = t.get("name", "")
            idx[key] = c
    return idx


def diff(prev: dict[str, Any], curr: dict[str, Any]) -> dict[str, Any]:
    pi, ci = index(prev, "previous"), index(curr, "current")
    d: dict[str, list] = {k: [] for k in ("added", "removed", "slipped", "accelerated",
                                           "confidence_changed", "window_changed", "theme_moved")}
    flags: list[dict[str, str]] = []

    def flag(quote: str, rule: str, fix: str) -> None:
        flags.append({"quote": quote, "rule": rule, "fix": fix})

    for k in sorted(set(ci) - set(pi)):
        i = ci[k]
        d["added"].append({"theme": i["_theme"], "name": i.get("name", ""), "confidence": i.get("confidence", ""),
                           "ship_window": i.get("ship_window", ""), "target_date": i.get("target_date", "")})
    for k in sorted(set(pi) - set(ci)):
        i = pi[k]
        d["removed"].append({"theme": i["_theme"], "name": i.get("name", ""),
                             "previous_confidence": i.get("confidence", ""), "previous_target": i.get("target_date", "")})
        b = norm_band(i.get("confidence"))
        if b in ("commit", "plan"):
            flag(f'"{i.get("name","")}" removed (was {b}, target {i.get("target_date") or "none"})',
                 "Dropping a commit/plan item breaks something stakeholders were told",
                 f'Tell everyone who heard "{i.get("name","")}": "We removed it because <reason>; the replacement is <x>."')
    for k in sorted(set(pi) & set(ci)):
        p, c = pi[k], ci[k]
        nm = c.get("name", k)
        pd_, cd = parse_date(p.get("target_date")), parse_date(c.get("target_date"))
        for lab, v in (("previous", p.get("target_date")), ("current", c.get("target_date"))):
            if v and parse_date(v) is None:
                raise InputError(f'{lab}: target_date {v!r} for "{nm}" is not YYYY-MM-DD')
        if pd_ and cd and cd != pd_:
            rec = {"theme": c["_theme"], "name": nm, "from_date": p["target_date"], "to_date": c["target_date"],
                   "days": (cd - pd_).days}
            if cd > pd_:
                d["slipped"].append(rec)
                flag(f'"{nm}" slipped {p["target_date"]} -> {c["target_date"]} (+{rec["days"]} days)',
                     "A moved date must be communicated, not discovered",
                     f'Notify owners of "{nm}": "Moved from {p["target_date"]} to {c["target_date"]} because <reason>."')
            else:
                d["accelerated"].append(rec)
        pb, cb = norm_band(p.get("confidence")), norm_band(c.get("confidence"))
        if p.get("confidence") != c.get("confidence"):
            d["confidence_changed"].append({"theme": c["_theme"], "name": nm,
                                            "from_confidence": p.get("confidence", ""), "to_confidence": c.get("confidence", "")})
            if pb and cb and BAND_RANK[cb] < BAND_RANK[pb]:
                flag(f'"{nm}" confidence {pb} -> {cb}',
                     "A downgraded band must reach everyone who heard the earlier one",
                     f'Re-send "{nm}" to the audiences that saw "{pb}" with the wording for "{cb}".')
        if p.get("ship_window") != c.get("ship_window"):
            d["window_changed"].append({"theme": c["_theme"], "name": nm,
                                        "from_window": p.get("ship_window", ""), "to_window": c.get("ship_window", "")})
            pw, cw = p.get("ship_window"), c.get("ship_window")
            if pw in WINDOWS and cw in WINDOWS and WINDOWS.index(cw) > WINDOWS.index(pw):
                flag(f'"{nm}" window {pw} -> {cw}', "Moving an item later is a slip even without a date",
                     f'Tell stakeholders "{nm}" moved from {pw} to {cw}, with the reason.')
        if p["_theme"] != c["_theme"]:
            d["theme_moved"].append({"name": nm, "from_theme": p["_theme"], "to_theme": c["_theme"]})
    d["summary"] = {k: len(v) for k, v in d.items() if isinstance(v, list)}
    d["flags"] = flags
    d["previous_quarter"], d["current_quarter"] = prev.get("quarter", ""), curr.get("quarter", "")
    d["read"] = {"previous_initiatives": len(pi), "current_initiatives": len(ci)}
    return d


def memo(d: dict[str, Any]) -> str:
    L = [f"# Roadmap diff - {d['previous_quarter'] or 'previous'} -> {d['current_quarter'] or 'current'}", "", "## Summary"]
    L += [f"- {k.replace('_', ' ').capitalize()}: {v}" for k, v in d["summary"].items()]
    sections = [
        ("added", "Added", lambda i: f"- **{i['name']}** ({i['theme']}) - {i['confidence'] or 'unrated'}, {i['ship_window'] or 'no window'}, target {i['target_date'] or 'TBD'}"),
        ("removed", "Removed", lambda i: f"- {i['name']} ({i['theme']}) - was {i['previous_confidence'] or 'unrated'}, target {i['previous_target'] or 'none'}"),
        ("slipped", "Slipped (later than before)", lambda i: f"- {i['name']} ({i['theme']}): {i['from_date']} -> {i['to_date']} (+{i['days']} days)"),
        ("accelerated", "Accelerated", lambda i: f"- {i['name']} ({i['theme']}): {i['from_date']} -> {i['to_date']}"),
        ("confidence_changed", "Confidence changed", lambda i: f"- {i['name']} ({i['theme']}): {i['from_confidence'] or 'unrated'} -> {i['to_confidence'] or 'unrated'}"),
        ("window_changed", "Ship window changed", lambda i: f"- {i['name']} ({i['theme']}): {i['from_window'] or 'none'} -> {i['to_window'] or 'none'}"),
        ("theme_moved", "Moved theme", lambda i: f"- {i['name']}: {i['from_theme']} -> {i['to_theme']}"),
    ]
    for key, title, fmt in sections:
        if d[key]:
            L += ["", f"## {title}"] + [fmt(i) for i in d[key]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Diff two roadmap snapshots into a what-changed memo",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("previous_pos", nargs="?", metavar="previous")
    p.add_argument("current_pos", nargs="?", metavar="current")
    p.add_argument("--previous")
    p.add_argument("--current")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output")
    a = p.parse_args()
    pp, cp = a.previous or a.previous_pos, a.current or a.current_pos
    try:
        if not pp or not cp:
            raise InputError("need both a previous and a current roadmap")
        d = diff(load_roadmap(pp, "previous"), load_roadmap(cp, "current"))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    n = len(d["flags"])
    verdict = "PASS" if not n else f"FIX {n} change{'s' if n != 1 else ''} to communicate"
    if a.json or a.format == "json":
        out = json.dumps({"verdict": verdict, **d, "memo_markdown": memo(d)}, indent=2)
    else:
        L = [f"{verdict} - read {d['read']['previous_initiatives']} previous and {d['read']['current_initiatives']} current initiatives"]
        for k, x in enumerate(d["flags"], 1):
            L.append(f"\n{k}. {x['quote']}\n   rule: {x['rule']}\n   fix: {x['fix']}")
        L.append("\n---\n" + memo(d))
        out = "\n".join(L)
    emit(out, a.output)
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
