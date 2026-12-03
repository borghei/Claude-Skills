#!/usr/bin/env python3
"""
Content Calendar Planner

Turns a topic list into a dated publishing calendar. Each piece gets a brief,
draft and review date counted back from its publish date. Reports what it
read, which fields it had to infer (funnel, type, priority), and findings
about the plan itself: duplicate topics, topics that do not fit in the
window, a lopsided funnel mix, topics with no pillar.

Input: CSV/TSV with a header (topic|title|keyword, optional pillar, funnel,
type, priority, volume) or a plain text file with one topic per line.

Schedule rules (internal heuristics): weekly = 2 pieces per week (Mon, Thu),
biweekly = 1 piece every other week (Mon); first publish date is --start plus
--lead-days (default 14) so the first brief is due on the start date; every
4th week gets a refresh slot.

Exit codes: 0 plan with no findings, 1 plan with findings, 2 unusable input.

Usage:
    python3 content_calendar_planner.py topics.csv --start 2026-01-05
    python3 content_calendar_planner.py --topics topics.csv --weeks 8 --format json
"""

import argparse
import csv
import io
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

TOPIC_KEYS = ("topic", "title", "keyword")
FIELD_KEYS = {
    "pillar": ("pillar", "category"),
    "funnel": ("funnel", "stage"),
    "content_type": ("type", "format"),
    "priority": ("priority", "score"),
    "volume": ("volume",),
}
FUNNELS = ("awareness", "consideration", "decision")


def has(text, words):
    return any(re.search(r"\b" + re.escape(w) + r"\b", text) for w in words)


def parse_priority(v):
    v = v.strip()
    try:
        return int(v)
    except ValueError:
        return {"high": 3, "medium": 2, "low": 1}.get(v.lower())


def load_topics(path):
    """Return (topics, notes). Raises ValueError on unreadable input."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError) as e:
        raise ValueError(f"cannot read {path} as text ({e.__class__.__name__})")
    try:
        rows = [r for r in csv.reader(io.StringIO(text), dialect=_dialect(text), strict=True) if any(c.strip() for c in r)]
    except csv.Error as e:
        first = (text.splitlines() or [""])[0].lower()
        if any(k in re.split(r"[,\t;]", first) for k in TOPIC_KEYS):
            raise ValueError(f"{path} looks like a CSV but is malformed ({e}); fix the quoting")
        rows = [[ln] for ln in text.splitlines() if ln.strip()]
    if not rows:
        return [], []
    header = [c.strip().lower() for c in rows[0]]
    notes = []
    topics = []
    if any(h in TOPIC_KEYS for h in header):
        col = {}
        for i, h in enumerate(header):
            for field, names in FIELD_KEYS.items():
                if h in names and field not in col:
                    col[field] = i
            if h in TOPIC_KEYS and "topic" not in col:
                col["topic"] = i
        for r in rows[1:]:
            get = lambda f: r[col[f]].strip() if f in col and col[f] < len(r) else ""
            if not get("topic"):
                notes.append(f"skipped a row with no topic: {','.join(r)[:60]}")
                continue
            if not re.search(r"\w", get("topic")):
                notes.append(f"skipped a topic with no words: {get('topic')[:60]}")
                continue
            t = {"topic": get("topic")}
            for f in ("pillar", "content_type"):
                if get(f):
                    t[f] = get(f)
            if get("funnel"):
                if get("funnel").lower() in FUNNELS:
                    t["funnel"] = get("funnel").lower()
                else:
                    notes.append(f"unknown funnel '{get('funnel')}' for '{t['topic']}'; inferred instead")
            if get("priority"):
                pr = parse_priority(get("priority"))
                if pr is None:
                    notes.append(f"unreadable priority '{get('priority')}' for '{t['topic']}'; treated as missing")
                else:
                    t["priority"] = pr
            if get("volume"):
                try:
                    t["volume"] = int(get("volume").replace(",", ""))
                except ValueError:
                    notes.append(f"unreadable volume '{get('volume')}' for '{t['topic']}'")
            topics.append(t)
    else:
        for line in text.splitlines():
            if line.strip():
                if not re.search(r"\w", line):
                    notes.append(f"skipped a topic with no words: {line.strip()[:60]}")
                    continue
                topics.append({"topic": line.strip()})
    return topics, notes


def _dialect(text):
    first = text.splitlines()[0] if text.splitlines() else ""
    return csv.excel_tab if "\t" in first else csv.excel


def classify_topic(t):
    """Fill funnel/type when missing. Records which fields were inferred."""
    low = t["topic"].lower()
    inferred = []
    if "funnel" not in t:
        if has(low, ["pricing", "demo", "getting started", "setup", "migration"]):
            t["funnel"] = "decision"
        elif has(low, ["vs", "versus", "compare", "comparison", "best", "review", "alternative", "alternatives", "case study"]):
            t["funnel"] = "consideration"
        else:
            t["funnel"] = "awareness"
        inferred.append("funnel")
    if "content_type" not in t:
        if has(low, ["how to", "guide", "tutorial"]):
            t["content_type"] = "guide"
        elif has(low, ["vs", "versus", "compare", "comparison", "best"]):
            t["content_type"] = "comparison"
        elif has(low, ["what is"]):
            t["content_type"] = "explainer"
        elif has(low, ["case study", "example", "examples"]):
            t["content_type"] = "case_study"
        else:
            t["content_type"] = "article"
        inferred.append("type")
    if "priority" not in t:
        t["priority"] = 2
        inferred.append("priority (set to 2 = medium)")
    t["inferred"] = inferred
    return t


def plan_calendar(topics, cadence, weeks, start, lead_days):
    ordered = sorted(topics, key=lambda t: -t["priority"])  # stable: ties keep file order
    per_week = 2 if cadence == "weekly" else 1
    first_pub = start + timedelta(days=lead_days)
    cal, idx = [], 0
    for w in range(weeks):
        if cadence == "biweekly" and w % 2 == 1:
            continue
        ws = first_pub + timedelta(weeks=w)
        content = []
        for slot in range(per_week):
            if idx >= len(ordered):
                break
            t = ordered[idx]
            pub = ws + timedelta(days=3 * slot)
            content.append({
                "topic": t["topic"], "publish_date": pub.isoformat(),
                "brief_due": (pub - timedelta(days=lead_days)).isoformat(),
                "draft_due": (pub - timedelta(days=lead_days - 5)).isoformat(),
                "review_due": (pub - timedelta(days=lead_days - 9)).isoformat(),
                "pillar": t.get("pillar", "UNASSIGNED"), "funnel": t["funnel"],
                "content_type": t["content_type"], "priority": t["priority"],
                "volume": t.get("volume"),
            })
            idx += 1
        if (w + 1) % 4 == 0:
            content.append({"topic": "REFRESH SLOT: pick the oldest top-traffic post and update it",
                            "publish_date": (ws + timedelta(days=4)).isoformat(),
                            "content_type": "refresh", "pillar": "-", "funnel": "-"})
        cal.append({"week": w + 1, "start_date": ws.isoformat(), "content": content})
    return cal, ordered[idx:]


def audit(topics, unscheduled, cadence, weeks):
    findings = []
    seen = {}
    for t in topics:
        k = re.sub(r"\W+", " ", t["topic"].lower()).strip()
        seen.setdefault(k, []).append(t["topic"])
    for k, v in seen.items():
        if len(v) > 1:
            findings.append({"rule": "duplicate_topic", "quote": v[0],
                             "threshold": "each topic once",
                             "fix": f"Merge the {len(v)} entries for \"{v[0]}\" or give each a distinct angle"})
    if unscheduled:
        names = "; ".join(t["topic"] for t in unscheduled[:3])
        findings.append({"rule": "over_capacity", "quote": f"{len(unscheduled)} topics unscheduled (e.g. {names})",
                         "threshold": "all topics fit the window",
                         "fix": f"Rerun with --weeks {weeks + max(1, len(unscheduled) // (2 if cadence == 'weekly' else 1))} or cut the lowest-priority topics"})
    n = len(topics)
    if n >= 5:
        for f in FUNNELS:
            share = sum(1 for t in topics if t["funnel"] == f) / n
            if share > 0.7:
                findings.append({"rule": "funnel_imbalance", "quote": f"{round(share * 100)}% of topics are {f}",
                                 "threshold": "no stage above 70% (heuristic)",
                                 "fix": "Add topics for the other stages, e.g. a comparison (consideration) or a pricing/setup page (decision)"})
    missing = [t["topic"] for t in topics if "pillar" not in t]
    if missing and len(missing) < n:
        findings.append({"rule": "pillar_missing", "quote": f"{len(missing)} of {n} topics have no pillar, e.g. \"{missing[0]}\"",
                         "threshold": "all topics carry a pillar, or none do",
                         "fix": f"Add a pillar for \"{missing[0]}\" in the pillar column"})
    return findings


def render_text(result):
    L = [f"Read {result['read']['topics']} topics; {result['read']['scheduled']} scheduled over {result['weeks']} weeks ({result['cadence']}).", ""]
    L.append("| Week | Publish | Brief | Draft | Review | Funnel | Type | Pillar | Topic |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for w in result["calendar"]:
        for c in w["content"]:
            L.append(f"| {w['week']} | {c['publish_date']} | {c.get('brief_due', '-')} | {c.get('draft_due', '-')} | "
                     f"{c.get('review_due', '-')} | {c['funnel']} | {c['content_type']} | {c['pillar']} | {c['topic']} |")
    if result["assumptions"]:
        L += ["", "Inferred (not in your file):"] + [f"- {a}" for a in result["assumptions"]]
    for n in result["notes"]:
        L.append(f"- note: {n}")
    if result["findings"]:
        L += ["", "Findings:"]
        for f in result["findings"]:
            L.append(f"- [{f['rule']}] {f['quote']} (needs: {f['threshold']})")
            L.append(f"    fix: {f['fix']}")
        L += ["", "Next actions:"] + [f"{i}. {f['fix']}" for i, f in enumerate(result["findings"][:3], 1)]
    L += ["", result["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Plan a content calendar from a topic list")
    p.add_argument("input", nargs="?", help="topics file (CSV/TSV with header, or one topic per line)")
    p.add_argument("--topics", help="topics file (same as positional)")
    p.add_argument("--cadence", choices=["weekly", "biweekly"], default="weekly")
    p.add_argument("--weeks", type=int, default=8, help="weeks to plan (default 8)")
    p.add_argument("--start", help="start date YYYY-MM-DD (default: today)")
    p.add_argument("--lead-days", type=int, default=14, help="days from brief to publish (default 14)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()

    def die(msg):
        print(f"ERROR: {msg}", file=sys.stderr)
        return 2

    path = a.topics or a.input
    if not path:
        return die("give a topics file")
    if not Path(path).is_file():
        return die(f"cannot read {path}")
    if a.weeks < 1 or a.lead_days < 10:
        return die("--weeks must be >= 1 and --lead-days >= 10")
    try:
        start = date.fromisoformat(a.start) if a.start else date.today()
    except ValueError:
        return die(f"--start '{a.start}' is not YYYY-MM-DD")
    try:
        topics, notes = load_topics(path)
    except ValueError as e:
        return die(str(e))
    if not topics:
        why = f" ({'; '.join(notes[:2])})" if notes else ""
        return die(f"no usable topics found in {path}; input contains no words{why}" if notes else f"no topics found in {path}")

    topics = [classify_topic(t) for t in topics]
    cal, left = plan_calendar(topics, a.cadence, a.weeks, start, a.lead_days)
    scheduled = len(topics) - len(left)
    findings = audit(topics, left, a.cadence, a.weeks)
    for f in findings:
        if f["rule"] == "over_capacity":
            f["threshold"] = f"all topics fit in {a.weeks} weeks at a {a.cadence} cadence"
    assumptions = []
    for field in ("funnel", "type", "priority (set to 2 = medium)"):
        c = sum(1 for t in topics if field in t["inferred"])
        if c:
            assumptions.append(f"{field} inferred for {c} of {len(topics)} topics")
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    result = {"verdict": verdict, "cadence": a.cadence, "weeks": a.weeks, "start": start.isoformat(),
              "read": {"topics": len(topics), "scheduled": scheduled, "unscheduled": len(left)},
              "assumptions": assumptions, "notes": notes, "findings": findings, "calendar": cal}
    print(json.dumps(result, indent=2) if (a.json or a.format == "json") else render_text(result))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
