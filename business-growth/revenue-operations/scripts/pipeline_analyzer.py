#!/usr/bin/env python3
"""Pipeline Analyzer - checks a sales pipeline export against coverage, aging and
concentration rules and says what to fix.

Reads a JSON file (deals, quota, stages). Nothing is assumed: a missing cycle
length, lost-deal data or as-of date means that check is reported as "not
assessed", never filled with a default.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 pipeline_analyzer.py pipeline.json
    python3 pipeline_analyzer.py --input pipeline.json --format json
"""

import argparse
import json
import sys
from datetime import date, datetime

# Internal heuristics (rules of thumb, not measured benchmarks).
COVERAGE_TARGET = 3.0          # open pipeline / quota
CONCENTRATION_HIGH = 40.0      # % of open pipeline in one deal
CONCENTRATION_MEDIUM = 25.0
AGING_FACTOR = 2.0             # age > factor x average cycle days


class InputError(Exception):
    pass


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def fmt_money(v):
    v = float(v)
    if abs(v) >= 1_000_000:
        return f"${v / 1_000_000:,.2f}M"
    if abs(v) >= 1_000:
        return f"${v / 1_000:,.1f}K"
    return f"${v:,.0f}"


def parse_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def validate(data):
    """Return (config, deals, notes). Raise InputError on unusable input."""
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with quota, stages, deals")
    missing = [k for k in ("quota", "stages", "deals") if k not in data]
    if missing:
        raise InputError("missing required field(s): " + ", ".join(missing))
    quota = data["quota"]
    if not is_num(quota) or quota <= 0:
        raise InputError(f"quota must be a number > 0, got {quota!r}")
    stages = data["stages"]
    if (not isinstance(stages, list) or len(stages) < 2
            or not all(isinstance(s, str) and s for s in stages)):
        raise InputError("stages must be a list of at least 2 stage names (first = earliest, last = won)")
    raw = data["deals"]
    if not isinstance(raw, list) or not raw:
        raise InputError("deals must be a non-empty list")

    won_stage = data.get("won_stage", stages[-1])
    lost_stages = data.get("lost_stages", [])
    if won_stage not in stages:
        raise InputError(f"won_stage {won_stage!r} is not in stages")
    if not isinstance(lost_stages, list):
        raise InputError("lost_stages must be a list of stage names")
    open_stages = [s for s in stages if s != won_stage and s not in lost_stages]
    if not open_stages:
        raise InputError("stages contain no open stage")

    cycle = data.get("average_cycle_days")
    if cycle is not None and (not is_num(cycle) or cycle <= 0):
        raise InputError(f"average_cycle_days must be a number > 0 when given, got {cycle!r}")
    as_of = None
    if data.get("as_of") is not None:
        try:
            as_of = parse_date(str(data["as_of"]))
        except ValueError:
            raise InputError(f"as_of must be YYYY-MM-DD, got {data['as_of']!r}")

    deals, skipped = [], []
    for i, d in enumerate(raw, 1):
        label = f"deal #{i}"
        if not isinstance(d, dict):
            skipped.append(f"{label}: not an object")
            continue
        name = str(d.get("name") or d.get("id") or label)
        label = f"{name} ({d.get('id', i)})"
        stage = d.get("stage")
        value = d.get("value")
        if stage not in stages and stage not in lost_stages:
            skipped.append(f"{label}: stage {stage!r} is not in stages")
            continue
        if not is_num(value) or value < 0:
            skipped.append(f"{label}: value {value!r} is not a number >= 0")
            continue
        age = d.get("age_days")
        if age is not None and (not is_num(age) or age < 0):
            skipped.append(f"{label}: age_days {age!r} is not a number >= 0")
            continue
        close = None
        if d.get("close_date") is not None:
            try:
                close = parse_date(str(d["close_date"]))
            except ValueError:
                skipped.append(f"{label}: close_date {d['close_date']!r} is not YYYY-MM-DD")
                continue
        deals.append({"id": d.get("id", i), "name": name, "stage": stage, "value": value,
                      "age_days": age, "close_date": close, "owner": d.get("owner")})
    if not deals:
        raise InputError("no usable deals; first problems: " + "; ".join(skipped[:3]))
    cfg = {"quota": quota, "stages": stages, "won_stage": won_stage,
           "lost_stages": lost_stages, "open_stages": open_stages,
           "cycle": cycle, "as_of": as_of, "total_rows": len(raw),
           "quarterly_quota": data.get("quarterly_quota")}
    if cfg["quarterly_quota"] is not None and (not is_num(cfg["quarterly_quota"]) or cfg["quarterly_quota"] <= 0):
        raise InputError("quarterly_quota must be a number > 0 when given")
    return cfg, deals, skipped


def analyze(cfg, deals, skipped):
    findings, not_assessed = [], []
    open_deals = [d for d in deals if d["stage"] in cfg["open_stages"]]
    won = [d for d in deals if d["stage"] == cfg["won_stage"]]
    lost = [d for d in deals if d["stage"] in cfg["lost_stages"]]
    pipeline = sum(d["value"] for d in open_deals)
    quota = cfg["quota"]
    ratio = pipeline / quota

    # 1. Coverage
    gap = max(0.0, COVERAGE_TARGET * quota - pipeline)
    coverage = {"open_pipeline": pipeline, "quota": quota, "coverage_ratio": round(ratio, 2),
                "target": f"{COVERAGE_TARGET:.0f}x (internal heuristic)",
                "open_deals": len(open_deals), "won_deals": len(won), "lost_deals": len(lost)}
    if ratio < COVERAGE_TARGET:
        findings.append({
            "rule": "coverage", "severity": "high" if ratio < 2 else "medium",
            "quote": f"open pipeline {fmt_money(pipeline)} vs quota {fmt_money(quota)} = {ratio:.2f}x",
            "threshold": f"{COVERAGE_TARGET:.0f}x open pipeline / quota (internal heuristic; the right ratio is 1 / win rate)",
            "fix": f"Add {fmt_money(gap)} of qualified open pipeline to reach {COVERAGE_TARGET:.0f}x, "
                   + (f"about {max(1, round(gap / (pipeline / len(open_deals))))} deals at your current average open-deal size"
                    if open_deals and pipeline else "a number of deals (no open-deal value to size them; use your average won-deal size)")
                   + "; or re-base the quota if it is stale."})

    # 2. Concentration
    for d in sorted(open_deals, key=lambda x: -x["value"]):
        pct = d["value"] / pipeline * 100 if pipeline else 0
        if pct > CONCENTRATION_MEDIUM:
            high = pct > CONCENTRATION_HIGH
            findings.append({
                "rule": "concentration", "severity": "high" if high else "medium",
                "quote": f"{d['name']} ({d['id']}): {fmt_money(d['value'])} = {pct:.1f}% of open pipeline",
                "threshold": f">{CONCENTRATION_HIGH:.0f}% high, >{CONCENTRATION_MEDIUM:.0f}% medium (internal heuristic)",
                "fix": f"Build pipeline so no single deal exceeds {CONCENTRATION_MEDIUM:.0f}%: "
                       f"need {fmt_money(max(0, d['value'] / (CONCENTRATION_MEDIUM / 100) - pipeline))} "
                       f"more open pipeline excluding {d['name']}, and give this deal an exec sponsor and a mutual close plan."})

    # 3. Aging (needs a cycle length; derive from won deals only if not given)
    cycle, cycle_src = cfg["cycle"], "average_cycle_days in input"
    if cycle is None:
        ages = [d["age_days"] for d in won if d["age_days"] is not None]
        if ages:
            cycle, cycle_src = sum(ages) / len(ages), f"mean age of {len(ages)} won deal(s)"
    aging = {"cycle_days": round(cycle, 1) if cycle else None, "cycle_source": cycle_src if cycle else None}
    if cycle:
        limit = cycle * AGING_FACTOR
        aging["threshold_days"] = round(limit, 1)
        for d in sorted(open_deals, key=lambda x: -(x["age_days"] or 0)):
            if d["age_days"] is not None and d["age_days"] > limit:
                findings.append({
                    "rule": "aging", "severity": "medium",
                    "quote": f"{d['name']} ({d['id']}) in {d['stage']}: {d['age_days']} days old, {fmt_money(d['value'])}",
                    "threshold": f">{limit:.0f} days = {AGING_FACTOR:.0f}x the {cycle:.0f}-day cycle ({cycle_src}; internal heuristic)",
                    "fix": f"Next-step review this week: set a dated close plan for {d['name']} or move it to Closed Lost "
                           f"to remove {fmt_money(d['value'])} from the pipeline total."})
        missing_age = [d["name"] for d in open_deals if d["age_days"] is None]
        if missing_age:
            not_assessed.append(f"aging for {len(missing_age)} deal(s) without age_days: " + ", ".join(missing_age[:5]))
    else:
        not_assessed.append("aging: no average_cycle_days in input and no won deals with age_days to derive it from")

    # 4. Close dates (only with an as-of date, never the wall clock)
    if cfg["as_of"]:
        for d in open_deals:
            if d["close_date"] and d["close_date"] < cfg["as_of"]:
                late = (cfg["as_of"] - d["close_date"]).days
                findings.append({
                    "rule": "past_due_close_date", "severity": "medium",
                    "quote": f"{d['name']} ({d['id']}): close_date {d['close_date']} is {late} days before as_of {cfg['as_of']}, stage {d['stage']}",
                    "threshold": "open deal with a close date before the as-of date",
                    "fix": f"Re-date {d['name']} to a realistic close date or close it out; stale dates inflate period coverage."})
    else:
        not_assessed.append("past-due close dates: set as_of (YYYY-MM-DD) in the input to check them")

    # 5. Empty open stages
    empty = [s for s in cfg["open_stages"] if not any(d["stage"] == s for d in open_deals)]
    if empty:
        findings.append({
            "rule": "empty_stage", "severity": "medium",
            "quote": "no open deals in: " + ", ".join(empty),
            "threshold": "every open stage should hold at least one deal",
            "fix": f"Source or progress deals into {empty[0]}; a hole in the funnel predicts a revenue gap one cycle later."})

    # 6. Quarterly coverage (only with quarterly_quota)
    quarters = {}
    if cfg["quarterly_quota"]:
        for d in open_deals:
            if d["close_date"]:
                q = f"{d['close_date'].year}-Q{(d['close_date'].month - 1) // 3 + 1}"
                quarters[q] = quarters.get(q, 0) + d["value"]
        for q, v in sorted(quarters.items()):
            r = v / cfg["quarterly_quota"]
            if r < COVERAGE_TARGET:
                findings.append({
                    "rule": "quarter_coverage", "severity": "medium",
                    "quote": f"{q}: {fmt_money(v)} open vs quarterly_quota {fmt_money(cfg['quarterly_quota'])} = {r:.2f}x",
                    "threshold": f"{COVERAGE_TARGET:.0f}x (internal heuristic)",
                    "fix": f"Pull forward or source {fmt_money(COVERAGE_TARGET * cfg['quarterly_quota'] - v)} of pipeline closing in {q}."})
    else:
        not_assessed.append("per-quarter coverage: add quarterly_quota to the input")

    # 7. Velocity and win rate need lost deals; otherwise report as missing
    velocity = None
    closed = len(won) + len(lost)
    if cfg["lost_stages"] and closed:
        win_rate = len(won) / closed
        ages = [d["age_days"] for d in won + lost if d["age_days"] is not None]
        if ages and win_rate > 0:
            avg_cycle = sum(ages) / len(ages)
            avg_size = sum(d["value"] for d in won) / len(won)
            per_day = len(open_deals) * avg_size * win_rate / avg_cycle
            velocity = {"open_deals": len(open_deals), "avg_won_deal_size": round(avg_size, 2),
                        "win_rate_pct": round(win_rate * 100, 1), "avg_cycle_days": round(avg_cycle, 1),
                        "revenue_per_day": round(per_day, 2), "revenue_per_30_days": round(per_day * 30, 2)}
    if velocity is None:
        not_assessed.append("sales velocity and win rate: need lost_stages in the input and at least one won and one closed deal with age_days")

    # Stage reach counts (snapshot proxy: a deal at stage N is counted as having passed stages 0..N)
    order = {s: i for i, s in enumerate(cfg["stages"])}
    reach = {s: 0 for s in cfg["stages"]}
    for d in deals:
        if d["stage"] in order:
            for s in cfg["stages"][: order[d["stage"]] + 1]:
                reach[s] += 1
    conversions = []
    for a, b in zip(cfg["stages"], cfg["stages"][1:]):
        if a in cfg["lost_stages"] or b in cfg["lost_stages"]:
            continue
        conversions.append({"from": a, "to": b, "from_count": reach[a], "to_count": reach[b],
                            "rate_pct": round(reach[b] / reach[a] * 100, 1) if reach[a] else None})

    if skipped:
        findings.append({
            "rule": "unreadable_rows", "severity": "medium",
            "quote": "; ".join(skipped[:3]) + (f" (+{len(skipped) - 3} more)" if len(skipped) > 3 else ""),
            "threshold": "every deal needs a known stage and a numeric value",
            "fix": "Correct these rows in the export; they were excluded from every figure above."})

    rank = {"high": 0, "medium": 1}
    findings.sort(key=lambda f: rank[f["severity"]])
    actions = []
    for f in findings:
        if len(actions) < 3:
            actions.append(f["fix"])
    return {
        "read": {"deals_in_file": cfg["total_rows"], "deals_used": len(deals), "deals_skipped": len(skipped),
                 "open": len(open_deals), "won": len(won), "lost": len(lost)},
        "coverage": coverage, "aging": aging, "stage_reach": conversions, "velocity": velocity,
        "findings": findings, "not_assessed": not_assessed, "next_actions": actions,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render_text(r):
    L = [f"Pipeline read: {r['read']['deals_used']} of {r['read']['deals_in_file']} deals "
         f"({r['read']['open']} open, {r['read']['won']} won, {r['read']['lost']} lost)"]
    c = r["coverage"]
    L.append(f"Coverage: {fmt_money(c['open_pipeline'])} open / {fmt_money(c['quota'])} quota = {c['coverage_ratio']}x "
             f"(target {c['target']})")
    if r["velocity"]:
        v = r["velocity"]
        L.append(f"Velocity: {fmt_money(v['revenue_per_30_days'])} per 30 days at {v['win_rate_pct']}% win rate, "
                 f"{v['avg_cycle_days']}-day cycle")
    if r["stage_reach"]:
        L.append("Stage reach (snapshot proxy, not cohort conversion): " + "; ".join(
            f"{x['from']}->{x['to']} {x['to_count']}/{x['from_count']}" for x in r["stage_reach"]))
    if r["findings"]:
        L.append("")
        L.append("Findings")
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['severity']}] {f['rule']}: {f['quote']}",
                  f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
    if r["not_assessed"]:
        L.append("")
        L.append("Not assessed")
        L += [f"- {n}" for n in r["not_assessed"]]
    if r["next_actions"]:
        L.append("")
        L.append("Next actions (ranked)")
        L += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Check a sales pipeline export for coverage, aging and concentration problems.")
    p.add_argument("file", nargs="?", help="pipeline JSON file (or use --input)")
    p.add_argument("--input", help="pipeline JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--as-of", help="YYYY-MM-DD date for past-due close-date checks (overrides as_of in the file)")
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
        if a.as_of and isinstance(data, dict):
            data["as_of"] = a.as_of
        cfg, deals, skipped = validate(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    r = analyze(cfg, deals, skipped)
    print(json.dumps(r, indent=2, default=str) if (a.json or a.format == "json") else render_text(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
