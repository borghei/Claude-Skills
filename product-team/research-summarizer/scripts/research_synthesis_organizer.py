#!/usr/bin/env python3
"""
research_synthesis_organizer.py - cluster tagged research items into themes.

Reads a JSON file of items (source, segment, tags, quote). Themes come from the tags YOU
assigned; this tool does not read text for meaning. It counts distinct sources per tag,
cross-cuts by segment, and flags themes that rest on too little evidence. Confidence bands
(5+ sources high, 3-4 medium, fewer low) are internal heuristics, not a published standard.

Usage:
    python3 research_synthesis_organizer.py --input research_items.json
    python3 research_synthesis_organizer.py --input research_items.json --format json
    python3 research_synthesis_organizer.py --demo

Exit codes: 0 every theme is sound, 1 findings, 2 unusable input.

Input schema:
{"study_name": "...", "as_of": "2026-05-27",
 "items": [{"id": "I-001", "source": "interview-007", "segment": "smb",
            "tags": ["import-hidden"], "quote": "I looked everywhere for Import.",
            "observation": "...", "sentiment": "negative", "weight": 1}]}
Items without a source or without tags are reported, not silently counted.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DEMO = {"study_name": "DEMO DATA", "as_of": "DEMO DATA", "items": [
    {"id": f"D{n}", "source": f"interview-{n}", "segment": seg, "tags": ["import-hidden"],
     "quote": "DEMO: I could not find Import.", "sentiment": "negative"}
    for n, seg in ((1, "smb"), (2, "smb"), (3, "enterprise"))]}


class InputError(Exception):
    pass


def band(n: int) -> str:
    return "high" if n >= 5 else "medium" if n >= 3 else "low"


def load(args: argparse.Namespace) -> dict:
    if args.demo:
        return DEMO
    if not args.input:
        raise InputError("give --input FILE (or --demo)")
    try:
        st = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except OSError as e:
        raise InputError(f"cannot read {args.input}: {e.strerror or e}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError(f"{args.input} is not valid JSON: {e}")
    if not isinstance(st, dict) or not isinstance(st.get("items"), list) or not st["items"]:
        raise InputError("expected an object with a non-empty 'items' list")
    for n, i in enumerate(st["items"], 1):
        if not isinstance(i, dict):
            raise InputError(f"item #{n} is not an object")
        if "tags" in i and not isinstance(i["tags"], list):
            raise InputError(f"item #{n}: 'tags' must be a list")
    return st


def organize(st: dict[str, Any]) -> dict[str, Any]:
    items = st["items"]
    findings: list[dict] = []
    by_tag: dict[str, list[dict]] = defaultdict(list)
    no_src = [i for i in items if not str(i.get("source") or "").strip()]
    untagged = [i for i in items if not [t for t in i.get("tags", []) if str(t).strip()]]
    for i in items:
        for t in i.get("tags", []) or []:
            if str(t).strip():
                by_tag[str(t).strip().lower()].append(i)
    for i in no_src:
        findings.append({"rule": "item has no source", "quote": str(i.get("quote") or i.get("observation") or i.get("id", "")),
                         "fix": "add source (participant or ticket id); items without one are excluded from source counts"})
    for i in untagged:
        findings.append({"rule": "item has no tags", "quote": str(i.get("quote") or i.get("observation") or i.get("id", "")),
                         "fix": "assign at least one theme tag so it can be clustered"})
    clusters = []
    for tag, ti in by_tag.items():
        srcs = {str(i["source"]).strip() for i in ti if str(i.get("source") or "").strip()}
        segs = Counter(str(i.get("segment") or "").strip() for i in ti)
        missing_seg = segs.pop("", 0)
        sents = Counter(i.get("sentiment") or "not recorded" for i in ti)
        w = sum(i["weight"] if isinstance(i.get("weight"), (int, float)) and not isinstance(i.get("weight"), bool) else 1 for i in ti)
        quotes = [str(i.get("quote") or i.get("observation")) for i in ti if i.get("quote") or i.get("observation")][:3]
        flag = ""
        if len(srcs) < 3:
            n = len(srcs)
            flag = f"rests on {n} source{'s' if n != 1 else ''} (heuristic: under 3)"
            fix = f"collect {3 - n} more independent source(s) for '{tag}' or list it under open questions"
        elif len(segs) < 2:
            flag = "all evidence from one segment" if segs else "no segment recorded"
            fix = f"add a source from a second segment, or label '{tag}' as {next(iter(segs), 'segment-unknown')}-only"
        if flag:
            findings.append({"rule": f"theme '{tag}': {flag}", "quote": quotes[0] if quotes else tag, "fix": fix})
        clusters.append({"tag": tag, "item_count": w, "unique_source_count": len(srcs),
                         "segments": dict(segs), "items_without_segment": missing_seg,
                         "sentiments": dict(sents), "confidence": band(len(srcs)),
                         "quality_flag": flag, "sample_quotes": quotes})
    clusters.sort(key=lambda c: (c["unique_source_count"], c["item_count"]), reverse=True)
    sc = Counter(str(i.get("source")).strip() for i in items if str(i.get("source") or "").strip())
    if len(sc) >= 3:
        top, n = sc.most_common(1)[0]
        if n / len(items) > 0.4:
            findings.append({"rule": f"source '{top}' supplies {n} of {len(items)} items (heuristic: over 40%)",
                             "quote": top, "fix": f"cap or down-weight '{top}' so one voice does not set the themes"})
    return {"as_of": st.get("as_of", ""), "study_name": st.get("study_name", ""),
            "summary": {"total_items": len(items), "items_without_source": len(no_src),
                        "items_without_tags": len(untagged), "unique_sources": len(sc), "unique_tags": len(by_tag),
                        "segments_in_study": dict(Counter(str(i.get("segment") or "(none)") for i in items))},
            "theme_clusters": clusters, "findings": findings}


def render_text(r: dict) -> str:
    s = r["summary"]
    o = [f"Research synthesis - {r['study_name'] or '(unnamed)'}",
         f"Read {s['total_items']} items from {s['unique_sources']} sources; {s['unique_tags']} tags; "
         f"{s['items_without_source']} without source, {s['items_without_tags']} without tags.",
         "Segments: " + ", ".join(f"{k} ({v})" for k, v in s["segments_in_study"].items()), "",
         "Themes (by distinct sources):"]
    for c in r["theme_clusters"]:
        o.append(f"  {c['tag']}: {c['unique_source_count']} sources, {c['item_count']} items, "
                 f"{c['confidence']} confidence | segments " + ", ".join(f"{k} ({v})" for k, v in c["segments"].items()))
        o += [f"      \"{q}\"" for q in c["sample_quotes"]]
    if r["findings"]:
        o += ["", "Findings:"]
        o += [f"  - {f['rule']}\n      quote: \"{f['quote']}\"\n      fix: {f['fix']}" for f in r["findings"]]
    o += ["", f"FIX {len(r['findings'])} issues" if r["findings"] else "PASS: every theme has 3+ sources across 2+ segments"]
    return "\n".join(o)


def main() -> int:
    p = argparse.ArgumentParser(description="Cluster tagged research items into themes.",
                                epilog="Exit codes: 0 sound, 1 findings, 2 unusable input.")
    p.add_argument("--input", help="JSON file of research items")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    a = p.parse_args()
    try:
        r = organize(load(a))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
