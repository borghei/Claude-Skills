#!/usr/bin/env python3
"""Video Content Planner

Builds a publishing calendar from YOUR topics and content pillars, picking each
slot's topic so the pillar mix tracks the ratios you set, then checks the plan.

Input JSON: {"channel": str, "content_pillars": [{"name","ratio","format","avg_length_min"}],
             "topics": [{"title","pillar","priority","format","funnel_stage"}]}

Usage:
    python video_content_planner.py topics.json --weeks 4 --frequency 2 --start-date 2026-01-05
    python video_content_planner.py topics.json --platforms youtube --format json

Exit codes: 0 plan is complete and balanced, 1 findings (empty slots, off-ratio pillars,
unknown pillar, over-length), 2 unusable input.
"""
import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta

# Heuristics (internal rules of thumb, not platform-published rules).
PLATFORMS = {
    "youtube": {"max_min": 25, "days": ["Tuesday", "Thursday", "Saturday"]},
    "tiktok": {"max_min": 3, "days": ["Tuesday", "Wednesday", "Thursday", "Friday"]},
    "linkedin": {"max_min": 10, "days": ["Tuesday", "Wednesday", "Thursday"]},
    "instagram": {"max_min": 1.5, "days": ["Monday", "Wednesday", "Friday"]},
    "shorts": {"max_min": 1, "days": ["Monday", "Wednesday", "Friday", "Saturday"]},
}
FUNNEL = {"tofu": 0.50, "mofu": 0.30, "bofu": 0.20}  # heuristic target mix
PRIORITY = {"high": 3, "medium": 2, "low": 1}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
TOLERANCE = 0.10  # heuristic: pillar share may drift 10 points from its ratio
# Production lead times in days before publishing (heuristic, edit to your team's pace).
LEAD = {"script_due": 7, "film_date": 4, "edit_due": 2}


class Bad(Exception):
    pass


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise Bad(f"cannot read {path}: {e.strerror}")
    except ValueError:
        raise Bad(f"{path} is not valid JSON")
    if not isinstance(data, dict):
        raise Bad("top level must be a JSON object with content_pillars and topics")
    topics = data.get("topics")
    pillars = data.get("content_pillars")
    if not isinstance(topics, list) or not topics:
        raise Bad("no topics: add a non-empty 'topics' list")
    if not isinstance(pillars, list) or not pillars:
        raise Bad("no content_pillars: add a non-empty 'content_pillars' list")
    for t in topics:
        if not isinstance(t, dict) or not str(t.get("title", "")).strip():
            raise Bad("every topic needs a non-empty 'title'")
    for p in pillars:
        if not isinstance(p, dict) or not str(p.get("name", "")).strip():
            raise Bad("every pillar needs a non-empty 'name'")
        r = p.get("ratio")
        if r is not None and (isinstance(r, bool) or not isinstance(r, (int, float)) or r < 0):
            raise Bad(f"pillar {p['name']!r} has ratio {r!r}: must be a number >= 0 or omitted")
    return data


def funnel_stage(topic, pillar):
    """Return (stage, inferred). Explicit funnel_stage wins; otherwise keyword inference."""
    s = str(topic.get("funnel_stage", "")).lower()
    if s in FUNNEL:
        return s, False
    text = (str(topic.get("pillar", "")) + " " + str(topic.get("format", pillar.get("format", "")))).lower()
    if any(k in text for k in ("testimonial", "conversion", "pricing")):
        return "bofu", True
    if any(k in text for k in ("case study", "demo", "review", "comparison", "interview", "vlog")):
        return "mofu", True
    return "tofu", True


def pick_dates(week_start, freq, primary):
    days = PLATFORMS.get(primary, PLATFORMS["youtube"])["days"][:freq]
    dates = [week_start + timedelta(days=DAYS.index(d)) for d in days]
    d = 0
    while len(dates) < freq:  # more slots than preferred days: fill remaining days
        c = week_start + timedelta(days=d % 7)
        if c not in dates:
            dates.append(c)
        d += 1
        if d > 14:
            break
    return sorted(dates)


def build(data, weeks, freq, platforms, start):
    pillars = data["content_pillars"]
    pmap = {p["name"].lower(): p for p in pillars}
    ratios = {}
    for p in pillars:
        r = p.get("ratio")
        ratios[p["name"]] = float(r) if isinstance(r, (int, float)) and r > 0 else None
    given = [r for r in ratios.values() if r]
    equal = 1 / len(pillars)
    targets = {n: (r if r else equal) for n, r in ratios.items()}
    remaining = list(enumerate(data["topics"]))
    used = defaultdict(int)
    entries, slot = [], 0
    for w in range(weeks):
        for date in pick_dates(start + timedelta(weeks=w), freq, platforms[0]):
            slot += 1
            best = None
            for i, t in remaining:
                pname = str(t.get("pillar", ""))
                real = pmap.get(pname.lower(), {}).get("name")
                deficit = targets.get(real, 0) * slot - used[real] if real else -99
                key = (deficit, PRIORITY.get(str(t.get("priority", "medium")).lower(), 2), -i)
                if best is None or key > best[0]:
                    best = (key, i, t)
            if best:
                _, i, t = best
                remaining = [(j, x) for j, x in remaining if j != i]
                pname = str(t.get("pillar", ""))
                pinfo = pmap.get(pname.lower(), {})
                real = pinfo.get("name")
                if real:
                    used[real] += 1
                stage, inferred = funnel_stage(t, pinfo)
                entry = {"week": w + 1, "publish_date": date.strftime("%Y-%m-%d"),
                         "publish_day": DAYS[date.weekday()], "title": t["title"].strip(),
                         "pillar": pname or None, "pillar_known": bool(real),
                         "format": t.get("format") or pinfo.get("format"),
                         "funnel_stage": stage, "funnel_inferred": inferred,
                         "est_length_min": pinfo.get("avg_length_min"), "empty": False}
            else:
                entry = {"week": w + 1, "publish_date": date.strftime("%Y-%m-%d"),
                         "publish_day": DAYS[date.weekday()], "title": None, "pillar": None,
                         "pillar_known": False, "format": None, "funnel_stage": None,
                         "funnel_inferred": False, "est_length_min": None, "empty": True}
            entry["production_schedule"] = {k: (date - timedelta(days=v)).strftime("%Y-%m-%d")
                                            for k, v in LEAD.items()}
            entries.append(entry)
    return entries, remaining, targets, bool(given), sum(given)


def analyse(entries, leftover, data, targets, platforms, any_ratio, ratio_sum, weeks, freq):
    findings = []
    planned = [e for e in entries if not e["empty"]]
    empty = [e for e in entries if e["empty"]]
    if empty:
        n = len(empty)
        findings.append({
            "rule": "every slot has a topic", "quote": f"{len(planned)} topics for {len(entries)} slots",
            "threshold": "slots == topics",
            "fix": f"Add {n} topic(s) to 'topics' (first empty slot {empty[0]['publish_date']}), "
                   f"or lower --frequency to {max(1, len(planned) // weeks)}."})
    if leftover:
        findings.append({
            "rule": "all topics scheduled", "quote": "; ".join(t["title"] for _, t in leftover[:3]),
            "threshold": f"{len(entries)} slots available",
            "fix": f"{len(leftover)} topic(s) did not fit: raise --weeks to "
                   f"{weeks + -(-len(leftover) // freq)} or --frequency."})
    for e in planned:
        if not e["pillar_known"]:
            names = ", ".join(p["name"] for p in data["content_pillars"])
            findings.append({
                "rule": "topic pillar exists in content_pillars", "quote": f"'{e['title']}' pillar={e['pillar']!r}",
                "threshold": "pillar name matches a defined pillar",
                "fix": f"Set pillar to one of: {names}."})
    if any_ratio and abs(ratio_sum - 1.0) > 0.01 and all(
            isinstance(p.get("ratio"), (int, float)) for p in data["content_pillars"]):
        findings.append({
            "rule": "pillar ratios sum to 1", "quote": f"ratios sum to {ratio_sum:.2f}",
            "threshold": "1.00 +/- 0.01",
            "fix": "Rescale ratios, e.g. divide each by " + f"{ratio_sum:.2f}."})
    missing = [p["name"] for p in data["content_pillars"] if not isinstance(p.get("ratio"), (int, float)) or p["ratio"] <= 0]
    if missing:
        findings.append({
            "rule": "each pillar has a ratio", "quote": ", ".join(missing),
            "threshold": "ratio > 0",
            "fix": f"Add a ratio to each; equal share ({100 / len(data['content_pillars']):.0f}%) was assumed."})
    counts = defaultdict(int)
    for e in planned:
        if e["pillar_known"]:
            counts[e["pillar"]] += 1
    known = sum(counts.values())
    balance = {}
    for p in data["content_pillars"]:
        name = p["name"]
        actual = counts.get(name.lower(), 0)
        actual = next((c for k, c in counts.items() if k.lower() == name.lower()), 0)
        share = actual / known if known else 0
        tgt = targets[name]
        balance[name] = {"target_pct": round(tgt * 100, 1), "actual_pct": round(share * 100, 1), "count": actual}
        if known and abs(share - tgt) > TOLERANCE:
            gap = tgt * known - actual
            verb = "Add" if gap > 0 else "Remove"
            findings.append({
                "rule": "pillar share within 10 points of ratio (heuristic)",
                "quote": f"{name}: {share*100:.0f}% planned vs {tgt*100:.0f}% target",
                "threshold": f"|actual - target| <= {int(TOLERANCE*100)} points",
                "fix": f"{verb} about {abs(round(gap))} {name} topic(s) in this plan."})
    for e in planned:
        mx = min(PLATFORMS[p]["max_min"] for p in platforms if p in PLATFORMS)
        if e["est_length_min"] and e["est_length_min"] > mx:
            findings.append({
                "rule": f"length within {'/'.join(platforms)} max (heuristic)",
                "quote": f"'{e['title']}' ~{e['est_length_min']} min", "threshold": f"<= {mx} min",
                "fix": f"Cut to {mx} min or a short-form edit; or drop the platform from --platforms."})
            break
    funnel = defaultdict(int)
    for e in planned:
        funnel[e["funnel_stage"]] += 1
    funnel_mix = {s: {"target_pct": round(r * 100), "actual_pct": round(funnel.get(s, 0) / known * 100) if known else 0}
                  for s, r in FUNNEL.items()}
    return findings, balance, funnel_mix


def render(res, fmt):
    entries, findings = res["calendar"], res["findings"]
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' * (len(findings) != 1)}"
    res["verdict"] = verdict
    if fmt == "json":
        print(json.dumps(res, indent=2))
        return
    print(f"# Video calendar: {res['channel']}")
    print(f"Read {res['read']['topics']} topics, {res['read']['pillars']} pillars; "
          f"{res['read']['slots']} slots ({res['read']['weeks']} weeks x {res['read']['frequency']}/week, "
          f"platforms: {', '.join(res['read']['platforms'])}).")
    print("Publish days and production lead times (script -7d, film -4d, edit -2d) are heuristics.\n")
    print("| Publish | Title | Pillar | Format | Funnel | ~Min | Script | Film | Edit |")
    print("|---|---|---|---|---|---|---|---|---|")
    for e in entries:
        s = e["production_schedule"]
        f = (e["funnel_stage"] or "-") + ("*" if e["funnel_inferred"] else "")
        print(f"| {e['publish_date']} {e['publish_day'][:3]} | {e['title'] or '(EMPTY SLOT)'} | {e['pillar'] or '-'} | "
              f"{e['format'] or '-'} | {f} | {e['est_length_min'] or '-'} | {s['script_due']} | {s['film_date']} | {s['edit_due']} |")
    print("\n(* funnel stage inferred from pillar/format keywords; set funnel_stage to override)\n")
    print("Pillar mix:")
    for n, b in res["pillar_balance"].items():
        print(f"  {n}: {b['actual_pct']}% planned vs {b['target_pct']}% target ({b['count']} videos)")
    print("\nFunnel mix (heuristic 50/30/20 target): " + ", ".join(
        f"{k} {v['actual_pct']}% (target {v['target_pct']}%)" for k, v in res["funnel_mix"].items()))
    for i, f in enumerate(findings, 1):
        print(f"\n[{i}] {f['rule']}\n    found: {f['quote']}\n    threshold: {f['threshold']}\n    fix: {f['fix']}")
    if findings:
        print("\nNext actions:")
        for i, f in enumerate(findings[:3], 1):
            print(f"  {i}. {f['fix']}")
    print(f"\n{verdict}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Plan a video calendar from topics and content pillars")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--input", dest="input")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--weeks", type=int, default=4)
    ap.add_argument("--frequency", type=int, default=2, help="videos per week (1-7)")
    ap.add_argument("--platforms", default="youtube")
    ap.add_argument("--start-date", help="YYYY-MM-DD, first week start (default: next Monday)")
    a = ap.parse_args(argv)
    path = a.input or a.file
    fmt = "json" if a.json else a.format
    try:
        if not path:
            raise Bad("no input file given")
        if a.weeks < 1 or not 1 <= a.frequency <= 7:
            raise Bad("--weeks must be >= 1 and --frequency between 1 and 7")
        platforms = [p.strip().lower() for p in a.platforms.split(",") if p.strip()]
        bad = [p for p in platforms if p not in PLATFORMS]
        if not platforms or bad:
            raise Bad(f"unknown platform {bad or ''}; choose from {', '.join(PLATFORMS)}")
        if a.start_date:
            try:
                start = datetime.strptime(a.start_date, "%Y-%m-%d")
            except ValueError:
                raise Bad("--start-date must be YYYY-MM-DD")
        else:
            t = datetime.now()
            start = t + timedelta(days=(7 - t.weekday()) % 7 or 7)
        data = load(path)
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    entries, left, targets, any_ratio, rsum = build(data, a.weeks, a.frequency, platforms, start)
    findings, balance, funnel = analyse(entries, left, data, targets, platforms, any_ratio, rsum, a.weeks, a.frequency)
    res = {"channel": data.get("channel") or "(unnamed channel)",
           "read": {"topics": len(data["topics"]), "pillars": len(data["content_pillars"]),
                    "slots": len(entries), "weeks": a.weeks, "frequency": a.frequency, "platforms": platforms},
           "calendar": entries, "pillar_balance": balance, "funnel_mix": funnel, "findings": findings}
    render(res, fmt)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
