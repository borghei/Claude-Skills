#!/usr/bin/env python3
"""
Audience Sizer

Sizes a paid-ads audience ONLY from numbers you supply, shows the arithmetic, and checks
whether your budget fits that audience. It never guesses a size from a text description:
with no platform estimate and no base population, the size is reported as UNKNOWN.

Two ways to give a size:
  1. platform_estimate   the number the ad platform's audience tool shows for your targeting
  2. base_population + filters   a base count you trust (e.g. a LinkedIn job-function count)
                                 and the share each filter keeps, as percentages you supply

Optional, to check budget fit: daily_budget and cpm (both yours), flight_days (default 30).

Input JSON (positional file or --input):
{
  "platform": "linkedin",
  "targeting": "Heads of procurement at mid-market dental labs, US",
  "platform_estimate": 38000,
  "base_population": 120000,
  "filters": [{"name": "dental labs", "pct": 40}, {"name": "200-1000 staff", "pct": 25}],
  "daily_budget": 150, "cpm": 45, "flight_days": 30
}

Usage:
    python3 audience_sizer.py assets/sample_audience.json
    python3 audience_sizer.py --platform linkedin --platform-estimate 38000 --daily-budget 150 --cpm 45
    python3 audience_sizer.py --base 120000 --filter "dental labs=40" --filter "200-1000 staff=25"
    python3 audience_sizer.py assets/flawed_audience.json --format json

Exit codes: 0 size known and budget fits, 1 findings (size unknown, saturation, spread too thin,
estimates disagree, below platform minimum), 2 unusable input.
"""

import argparse
import json
import math
import sys
from pathlib import Path

# Platform minimum audience sizes. Only values with a published source are kept.
PLATFORM_MINIMUMS = {
    "linkedin": (300, "LinkedIn Campaign Manager minimum audience to run a campaign: 300 members (LinkedIn Help, 2021)"),
}

# Budget-fit thresholds. These are internal heuristics, not platform rules.
SATURATION_WEEKLY_FREQ = 5.0   # heuristic: above ~5 impressions per person per week, fatigue sets in
THIN_WEEKLY_FREQ = 0.5         # heuristic: below 0.5 per person per week, most of the audience never sees the ad
TARGET_WEEKLY_FREQ = 2.0       # heuristic midpoint used to compute the fix values
DISAGREE_RATIO = 3.0           # heuristic: platform estimate and your own arithmetic differ by more than 3x


PLATFORM_TOOLS = {"linkedin": "LinkedIn Campaign Manager audience estimate", "meta": "Meta Ads Manager audience definition",
                  "google": "Google Ads audience size / Keyword Planner forecast", "tiktok": "TikTok Ads Manager estimated audience size",
                  "x": "X Ads audience estimate"}


class InputError(Exception):
    pass


def fmt(n: float) -> str:
    return f"{n:,.0f}"


def money(n: float) -> str:
    return f"${n:,.2f}"


def num(value, field, *, allow_none=True, positive=True):
    if value is None:
        if allow_none:
            return None
        raise InputError(f"missing required field '{field}'")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        try:
            value = float(str(value).replace(",", ""))
        except ValueError:
            raise InputError(f"'{field}' must be a number, got {value!r}")
    if math.isnan(value) or (positive and value <= 0) or (not positive and value < 0):
        raise InputError(f"'{field}' must be greater than 0, got {value!r}")
    return float(value)


def parse_filters(raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise InputError("'filters' must be a list of {\"name\", \"pct\"} objects")
    out = []
    for i, f in enumerate(raw):
        if isinstance(f, str) and "=" in f:
            name, pct = f.rsplit("=", 1)
            f = {"name": name.strip(), "pct": pct.strip().rstrip("%")}
        if not isinstance(f, dict) or "pct" not in f:
            raise InputError(f"filter #{i + 1} needs a 'pct' (share of the audience it keeps, 0-100)")
        pct = num(f.get("pct"), f"filters[{i}].pct")
        if pct > 100:
            raise InputError(f"filter '{f.get('name', i + 1)}' keeps {pct}% - a share cannot exceed 100")
        out.append({"name": str(f.get("name") or f"filter {i + 1}"), "pct": pct})
    return out


def analyze(cfg: dict) -> dict:
    platform = str(cfg.get("platform") or "unspecified").lower()
    targeting = str(cfg.get("targeting") or "")
    estimate = num(cfg.get("platform_estimate"), "platform_estimate")
    base = num(cfg.get("base_population"), "base_population")
    filters = parse_filters(cfg.get("filters"))
    budget = num(cfg.get("daily_budget"), "daily_budget")
    cpm = num(cfg.get("cpm"), "cpm")
    days = num(cfg.get("flight_days"), "flight_days") or 30.0
    if filters and base is None:
        raise InputError("'filters' were given without 'base_population' - filters need a base to apply to")

    read = {
        "platform": platform, "targeting": targeting, "platform_estimate": estimate,
        "base_population": base, "filters": len(filters), "daily_budget": budget, "cpm": cpm,
        "flight_days": days,
    }
    steps, findings, missing = [], [], []

    computed = None
    if base is not None:
        computed = base
        steps.append(f"base population (yours) = {fmt(base)}")
        for f in filters:
            new = computed * f["pct"] / 100
            steps.append(f"{fmt(computed)} x {f['pct']:g}% ({f['name']}) = {fmt(new)}")
            computed = new
        if len(filters) > 1:
            steps.append("assumes the filters are independent; overlapping filters make the true size larger")
    if estimate is not None:
        steps.append(f"platform estimate (yours, from the {PLATFORM_TOOLS.get(platform, 'ad platform audience tool')}) = {fmt(estimate)}")

    if estimate is not None:
        size, size_source = estimate, "platform estimate"
    elif computed is not None:
        size, size_source = computed, "your base x your filters"
    else:
        size, size_source = None, "unknown"

    if size is None:
        missing.append("platform_estimate or base_population")
        findings.append({
            "rule": "size-unknown",
            "quote": targeting or "(no targeting text)",
            "message": "No audience number was supplied, so the size is UNKNOWN. A text description cannot be sized.",
            "fix": (f"Open the {PLATFORM_TOOLS.get(platform, 'ad platform audience estimate')} for this targeting "
                    "and re-run with --platform-estimate <number>, or give --base <count> plus --filter \"name=pct\"."),
        })

    if estimate is not None and computed is not None:
        hi, lo = max(estimate, computed), min(estimate, computed)
        ratio = hi / lo if lo else float("inf")
        if ratio > DISAGREE_RATIO:
            findings.append({
                "rule": "estimates-disagree",
                "quote": f"platform estimate {fmt(estimate)} vs your arithmetic {fmt(computed)}",
                "message": f"The two sizes differ by {ratio:.1f}x (heuristic threshold {DISAGREE_RATIO:g}x). One of the filter shares is wrong or the platform targeting is broader than intended.",
                "fix": ("Check each filter share against the platform tool by adding filters one at a time; "
                        "plan with the platform estimate (it is what the auction will use)."),
            })

    minimum = PLATFORM_MINIMUMS.get(platform)
    if size is not None and minimum and size < minimum[0]:
        findings.append({
            "rule": "below-platform-minimum",
            "quote": f"{fmt(size)} people",
            "message": f"Below the platform minimum of {fmt(minimum[0])}. Source: {minimum[1]}.",
            "fix": f"Remove the narrowest filter or widen the geography until the estimate is at least {fmt(minimum[0])}.",
        })

    budget_fit = None
    if size is not None and budget is not None and cpm is not None:
        daily_impr = budget / cpm * 1000
        weekly_freq = daily_impr * 7 / size
        flight_impr = daily_impr * days
        steps.append(f"daily impressions = {money(budget)} / {money(cpm)} CPM x 1000 = {fmt(daily_impr)}")
        steps.append(f"impressions per person per week = {fmt(daily_impr)} x 7 / {fmt(size)} = {weekly_freq:.2f}")
        steps.append(f"flight impressions = {fmt(daily_impr)} x {days:g} days = {fmt(flight_impr)}")
        budget_fit = {"daily_impressions": round(daily_impr), "weekly_frequency": round(weekly_freq, 2),
                      "flight_impressions": round(flight_impr)}
        fit_budget = TARGET_WEEKLY_FREQ * size / 7 * cpm / 1000
        fit_size = daily_impr * 7 / TARGET_WEEKLY_FREQ
        if weekly_freq > SATURATION_WEEKLY_FREQ:
            findings.append({
                "rule": "audience-too-small-for-budget",
                "quote": f"{money(budget)}/day at {money(cpm)} CPM into {fmt(size)} people",
                "message": f"{weekly_freq:.1f} impressions per person per week (heuristic ceiling {SATURATION_WEEKLY_FREQ:g}). The same people will see the ad until it fatigues.",
                "fix": f"Cut the daily budget to {money(fit_budget)} (= {TARGET_WEEKLY_FREQ:g} x {fmt(size)} / 7 x {money(cpm)} / 1000), or broaden the audience to about {fmt(fit_size)}.",
            })
        elif weekly_freq < THIN_WEEKLY_FREQ:
            findings.append({
                "rule": "budget-too-thin-for-audience",
                "quote": f"{money(budget)}/day at {money(cpm)} CPM into {fmt(size)} people",
                "message": f"{weekly_freq:.2f} impressions per person per week (heuristic floor {THIN_WEEKLY_FREQ:g}). Most of this audience will never see the ad.",
                "fix": f"Raise the daily budget to {money(fit_budget)}, or narrow the audience to about {fmt(fit_size)} (your highest-intent segment first).",
            })
    elif size is not None:
        for field, val in (("daily_budget", budget), ("cpm", cpm)):
            if val is None:
                missing.append(field)

    return {
        "read": read,
        "audience_size": None if size is None else round(size),
        "size_source": size_source,
        "arithmetic": steps,
        "budget_fit": budget_fit,
        "not_checked": [f"budget fit needs {m}" for m in missing if m in ("daily_budget", "cpm")],
        "missing": missing,
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render_text(r: dict) -> str:
    rd = r["read"]
    out = [r["verdict"], ""]
    out.append(f"Read: platform={rd['platform']}, targeting={rd['targeting']!r}, filters={rd['filters']}, "
               f"platform_estimate={'given' if rd['platform_estimate'] is not None else 'missing'}, "
               f"base={'given' if rd['base_population'] is not None else 'missing'}, "
               f"budget={'given' if rd['daily_budget'] is not None else 'missing'}, cpm={'given' if rd['cpm'] is not None else 'missing'}")
    size = "UNKNOWN" if r["audience_size"] is None else fmt(r["audience_size"])
    out.append(f"Audience size: {size} ({r['size_source']})")
    if r["arithmetic"]:
        out.append("")
        out.append("Arithmetic:")
        out += [f"  {s}" for s in r["arithmetic"]]
    for n in r["not_checked"]:
        out.append(f"Not checked: {n}")
    if r["findings"]:
        out.append("")
        out.append("Findings:")
        for i, f in enumerate(r["findings"], 1):
            out.append(f"  {i}. [{f['rule']}] \"{f['quote']}\"")
            out.append(f"     {f['message']}")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
        out.append("Next actions:")
        for f in r["findings"][:3]:
            out.append(f"  - {f['fix']}")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Size a paid-ads audience from numbers you supply and check budget fit.")
    p.add_argument("input", nargs="?", help="JSON file with the audience config")
    p.add_argument("--input", "--file", "-f", dest="input_flag", help="Same as the positional input (--file kept as an alias)")
    p.add_argument("--platform", "-p", help="linkedin, meta, google, tiktok, ... (label; LinkedIn adds its 300 minimum)")
    p.add_argument("--targeting", "-t", help="Targeting description (quoted in the output, never used to size)")
    p.add_argument("--platform-estimate", type=float, help="Audience size shown by the ad platform's estimate")
    p.add_argument("--base", type=float, help="Base population you trust")
    p.add_argument("--filter", action="append", default=[], metavar="NAME=PCT", help="Share a filter keeps, repeatable")
    p.add_argument("--daily-budget", type=float, help="Daily budget in your currency")
    p.add_argument("--cpm", type=float, help="Expected CPM (cost per 1000 impressions) from your account")
    p.add_argument("--flight-days", type=float, help="Campaign length in days (default 30)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    fmt_json = a.json or a.format == "json"

    path = a.input or a.input_flag
    try:
        cfg = {}
        if path:
            try:
                cfg = json.loads(Path(path).read_text(encoding="utf-8"))
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise InputError(f"{path} is not valid JSON ({e.__class__.__name__})")
            if not isinstance(cfg, dict):
                raise InputError(f"{path} must hold one JSON object")
        overrides = {"platform": a.platform, "targeting": a.targeting, "platform_estimate": a.platform_estimate,
                     "base_population": a.base, "daily_budget": a.daily_budget, "cpm": a.cpm, "flight_days": a.flight_days}
        cfg.update({k: v for k, v in overrides.items() if v is not None})
        if a.filter:
            cfg["filters"] = a.filter
        if not path and not any(v is not None for v in overrides.values()):
            raise InputError("no input: give a JSON file or flags such as --platform-estimate / --base (see --help)")
        result = analyze(cfg)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)

    print(json.dumps(result, indent=2) if fmt_json else render_text(result))
    sys.exit(0 if not result["findings"] else 1)


if __name__ == "__main__":
    main()
