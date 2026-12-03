#!/usr/bin/env python3
"""
source_quality_scorer.py - triage literature sources on six quality checks plus relevance.

Each source is checked on: methodology described, sample adequate, peer review, data/code
available, recency, citation rate. A check is "met", "not met" or "not recorded". Missing
metadata is reported as not recorded, never counted as a failure or a pass. There is no
composite score: the decision follows the written rules below (an internal heuristic, not a
published instrument; it does not replace a formal risk-of-bias tool).

Decision rules, in order:
  retracted                                  -> exclude
  relevance low                              -> exclude (out of question scope)
  relevance or >= 4 checks not recorded      -> cannot decide: complete the metadata
  met share of recorded checks >= 0.67 and relevance high -> include (read in full)
  met share >= 0.5                           -> candidate (read in full to decide)
  otherwise                                  -> marginal (skim; exclude unless it adds something)

Usage:
    python3 source_quality_scorer.py sources.json
    python3 source_quality_scorer.py --input sources.json --format json --max-age 10

Input schema:
{
  "as_of": "2026-05-27",                 # optional, default today
  "research_question": "...",
  "sources": [{"id": "S-001", "title": "...", "year": 2023, "venue": "Journal",
               "peer_reviewed": true, "preprint": false, "retracted": false,
               "method_described": true, "sample_size_adequate": true,
               "data_or_code_available": false, "citation_count": 47,
               "study_type": "RCT", "relevance_to_question": "high"}]   # high|medium|low
}
Thresholds (heuristics): recent = age <= --max-age years (default 10); cited = >= 3 citations per
year since publication (raw counts differ by field, so treat as a weak signal).

Exit codes: 0 every source is include or candidate with complete metadata, 1 findings,
2 unusable input.
"""

from __future__ import annotations

import sys
from datetime import date
from typing import Any

from pathlib import Path

from litreview_io import BadInput, emit, input_path, make_parser, parse_object, read_failed, run

CHECKS = ["methodology", "sample", "peer_review", "reproducibility", "recency", "citation_rate"]
RELEVANCE = {"high", "medium", "low"}


def _bool(s: dict, key: str):
    v = s.get(key)
    if v is None:
        return None
    if not isinstance(v, bool):
        raise BadInput(f"source {s.get('id', '?')}: {key} must be true or false, got {v!r}")
    return v


def _int(s: dict, key: str):
    v = s.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise BadInput(f"source {s.get('id', '?')}: {key} must be a non-negative integer, got {v!r}")
    return v


def assess(s: dict[str, Any], year_now: int, max_age: int) -> dict[str, Any]:
    sid = s.get("id")
    title = s.get("title")
    if not sid or not isinstance(sid, str):
        raise BadInput("every source needs a string 'id'")
    label = f"{sid} {title!r}" if title else sid
    checks: dict[str, Any] = {}
    fixes: list[str] = []
    reasons: list[str] = []

    checks["methodology"] = _bool(s, "method_described")
    checks["sample"] = _bool(s, "sample_size_adequate")
    pr, pre = _bool(s, "peer_reviewed"), _bool(s, "preprint")
    checks["peer_review"] = True if pr else (False if (pr is False or pre) else None)
    checks["reproducibility"] = _bool(s, "data_or_code_available")
    year, cites = _int(s, "year"), _int(s, "citation_count")
    if year is not None and not 1500 <= year <= year_now + 1:
        raise BadInput(f"source {sid}: year {year} is not a plausible publication year")
    age = None if year is None else max(0, year_now - year)
    checks["recency"] = None if age is None else age <= max_age
    checks["citation_rate"] = None if (cites is None or age is None) else (cites / max(1, age) >= 3)
    rel = s.get("relevance_to_question")
    if rel is not None:
        rel = str(rel).lower()
        if rel not in RELEVANCE:
            raise BadInput(f"source {sid}: relevance_to_question must be high, medium or low, got {rel!r}")
    retracted = _bool(s, "retracted") or False

    for name, v in checks.items():
        if v is None:
            reasons.append(f"{name}: not recorded")
    unrec = [n for n, v in checks.items() if v is None]
    failed = [n for n, v in checks.items() if v is False]
    met = [n for n, v in checks.items() if v is True]
    recorded = len(met) + len(failed)

    if retracted:
        decision = "exclude"
        reasons.insert(0, "retracted")
        fixes.append("remove it from the review and cite the retraction notice in the exclusion log")
    elif rel == "low":
        decision = "exclude"
        reasons.insert(0, "relevance low")
        fixes.append("log it as excluded: 'outside the research question' with the title quoted")
    elif rel is None or len(unrec) >= 4 or recorded == 0:
        decision = "cannot decide"
        fixes.append("fill in: " + ", ".join((["relevance_to_question"] if rel is None else [])
                                             + [n for n in unrec]))
    else:
        share = len(met) / recorded
        if share >= 0.67 and rel == "high":
            decision = "include"
        elif share >= 0.5:
            decision = "candidate"
        else:
            decision = "marginal"
        if decision != "include":
            fixes.append("read the full text; " + (f"weak on: {', '.join(failed)}" if failed else "confirm relevance"))
    if unrec and decision in ("include", "candidate", "marginal"):
        fixes.append("record the missing metadata: " + ", ".join(unrec))
    return {
        "id": sid, "title": title or "", "decision": decision, "relevance": rel,
        "met": met, "not_met": failed, "not_recorded": unrec,
        "study_type": s.get("study_type"), "preprint": bool(pre),
        "reasons": reasons, "fix": "; ".join(fixes),
        "needs_action": decision in ("exclude", "cannot decide", "marginal") or bool(unrec),
        "label": label,
    }


def build(state: dict[str, Any], max_age: int) -> dict[str, Any]:
    srcs = state.get("sources")
    if not isinstance(srcs, list) or not srcs:
        raise BadInput("'sources' is missing or empty: add at least one source")
    if not all(isinstance(s, dict) for s in srcs):
        raise BadInput("every entry in 'sources' must be an object")
    as_of = state.get("as_of")
    try:
        year_now = int(str(as_of)[:4]) if as_of else date.today().year
    except ValueError:
        raise BadInput(f"as_of must start with a year, got {as_of!r}")
    ids = [s.get("id") for s in srcs]
    results = [assess(s, year_now, max_age) for s in srcs]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    counts: dict[str, int] = {}
    for r in results:
        counts[r["decision"]] = counts.get(r["decision"], 0) + 1
    findings = []
    for r in results:
        if r["needs_action"]:
            findings.append({"source": r["id"], "quote": r["label"], "decision": r["decision"],
                             "issue": "; ".join(r["reasons"]) or "weak on " + ", ".join(r["not_met"]),
                             "fix": r["fix"]})
    for d in dupes:
        findings.append({"source": d, "quote": d, "decision": "duplicate id",
                         "issue": "id used more than once", "fix": "give each source a unique id"})
    return {
        "as_of": str(as_of) if as_of else f"{year_now} (today)",
        "research_question": state.get("research_question", ""),
        "thresholds": {"max_age_years": max_age, "min_citations_per_year": 3,
                       "note": "internal heuristics, not a published instrument"},
        "read": {"sources": len(srcs)},
        "decision_counts": counts,
        "sources": results,
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} source(s)",
        "next_actions": _next(counts),
    }


def _next(counts: dict[str, int]) -> list[str]:
    a = []
    if counts.get("cannot decide"):
        a.append("Complete the missing metadata for the 'cannot decide' sources, then re-run.")
    if counts.get("include") or counts.get("candidate"):
        a.append("Read the include and candidate sources in full.")
    if counts.get("exclude") or counts.get("marginal"):
        a.append("Write the exclusion reasons into the PRISMA log.")
    return a[:3]


def render(r: dict[str, Any]) -> str:
    L = [f"Source triage as of {r['as_of']}: {r['read']['sources']} sources read",
         "Decisions: " + ", ".join(f"{k} {v}" for k, v in sorted(r["decision_counts"].items())), ""]
    for s in r["sources"]:
        L.append(f"{s['id']}  {s['decision'].upper():13} met {len(s['met'])}/"
                 f"{len(s['met']) + len(s['not_met'])} recorded, {len(s['not_recorded'])} not recorded"
                 f"  {s['title'][:60]}")
    if r["findings"]:
        L += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. {f['quote']} -> {f['decision']}: {f['issue']}", f"     Fix: {f['fix']}"]
    L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def read_json(args) -> dict[str, Any]:
    path = input_path(args)
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise read_failed(path, e)
    return parse_object(raw, path)


def main() -> int:
    p = make_parser(__doc__, "Triage literature sources on quality and relevance")
    p.add_argument("--max-age", type=int, default=10, help="years counted as recent (default 10)")
    args = p.parse_args()
    if args.max_age < 0:
        raise BadInput("--max-age must be >= 0")
    report = build(read_json(args), args.max_age)
    emit(args, report, render(report))
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(run(main))
