#!/usr/bin/env python3
"""
search_strategy_builder.py - build Boolean search queries per database from a framed question.

Reads a JSON question (PICO / PEO / SPIDER concepts with synonyms), writes one query per database
with that database's field syntax, the filters to set by hand, and a PRISMA log template. It
checks the strategy and reports findings, each with a fix.

Usage:
    python3 search_strategy_builder.py question.json
    python3 search_strategy_builder.py --input question.json --format json

Input schema:
{
  "research_question": "Does X reduce Y in population Z?",
  "frame": "pico",                                   # pico | peo | spider
  "terms": {"population": ["adults with type 2 diabetes", "T2DM"],
            "intervention": ["intermittent fasting", "time-restricted eating"],
            "outcome": ["HbA1c", "glycemic control"]},
  "filters": {"year_min": 2018, "year_max": 2026, "languages": ["English"],
              "study_types": ["RCT"]},
  "databases": ["PubMed", "Scopus", "Web of Science"]
}

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
Query syntax is a heuristic starting point: test each query in its database before use.
"""

from __future__ import annotations

import sys
from datetime import date
from typing import Any

from pathlib import Path

from litreview_io import BadInput, emit, input_path, make_parser, parse_object, read_failed, run

# wrapper(group) puts a parenthesised OR-group into the database's title/abstract field syntax.
def _suffix(tag):
    return lambda g: f"{g}{tag}"
def _prefix(tag):
    return lambda g: f"{tag}{g}"

DATABASES = {
    "PubMed": _suffix("[Title/Abstract]"),
    "Web of Science": _prefix("TS="),
    "Scopus": lambda g: f"TITLE-ABS-KEY{g}",
    "Embase": _suffix(":ab,ti,kw"),
    "Google Scholar": lambda g: g,
    "IEEE Xplore": lambda g: g,
    "ACM Digital Library": _prefix("Abstract:"),
    "JSTOR": _prefix("ab:"),
    "PsycInfo": _suffix(".ti,ab,id"),
    "arXiv": _prefix("abs:"),
    "SSRN": lambda g: g,
}
FRAMES = {
    "pico": ["population", "intervention", "comparator", "outcome"],
    "peo": ["population", "exposure", "outcome"],
    "spider": ["sample", "phenomenon", "design", "evaluation", "research_type"],
}


def quote(t: str) -> str:
    t = t.strip()
    return f'"{t}"' if " " in t else t


def group(terms: list[str]) -> str:
    return "(" + " OR ".join(quote(t) for t in terms) + ")"


def build(spec: dict[str, Any]) -> dict[str, Any]:
    question = spec.get("research_question")
    terms_raw = spec.get("terms")
    if not isinstance(terms_raw, dict) or not terms_raw:
        raise BadInput("'terms' is missing or empty: give at least one concept with search terms")
    terms: dict[str, list[str]] = {}
    findings: list[dict[str, str]] = []

    def add(rule, quoted, fix):
        findings.append({"rule": rule, "input": quoted, "fix": fix})

    for concept, lst in terms_raw.items():
        if not isinstance(lst, list) or not all(isinstance(t, str) for t in lst):
            raise BadInput(f"terms.{concept} must be a list of strings")
        clean = [t.strip() for t in lst if t.strip()]
        if not clean:
            add("empty-concept", f"terms.{concept} = {lst!r}",
                f"add synonyms for '{concept}' or delete the concept")
            continue
        terms[concept] = clean
    if not terms:
        raise BadInput("every concept in 'terms' is empty: nothing to search for")

    frame = str(spec.get("frame") or "pico").lower()
    if frame not in FRAMES:
        add("unknown-frame", f"frame = {frame!r}", "use one of: pico, peo, spider")
    else:
        for c in terms:
            if c not in FRAMES[frame]:
                add("concept-not-in-frame", f"terms.{c}",
                    f"{frame} concepts are {', '.join(FRAMES[frame])}; rename '{c}' or change frame")
    if not question or not isinstance(question, str):
        add("no-question", "research_question missing", "state the question in one sentence")
    if len(terms) < 2:
        only = next(iter(terms))
        add("single-concept", f"terms has only '{only}'",
            "add a second concept (e.g. outcome) so the AND narrows the result set (heuristic)")
    for c, lst in terms.items():
        if len(lst) == 1:
            add("single-synonym", f"terms.{c} = {lst}",
                f"add synonyms, spelling variants or acronyms for '{lst[0]}' (recall heuristic: >= 2 per concept)")
        dup = {t.lower() for t in lst if [x.lower() for x in lst].count(t.lower()) > 1}
        if dup:
            add("duplicate-term", f"terms.{c} repeats {sorted(dup)}", "remove the duplicate")

    dbs = spec.get("databases")
    if not isinstance(dbs, list) or not dbs or not all(isinstance(d, str) for d in dbs):
        add("no-databases", f"databases = {dbs!r}",
            "list at least two databases, e.g. [\"PubMed\", \"Scopus\"]")
        dbs = []
    elif len(dbs) < 2:
        add("one-database", f"databases = {dbs}",
            "search at least two databases to limit coverage bias (heuristic)")
    queries: dict[str, str] = {}
    for db in dbs:
        wrap = DATABASES.get(db)
        if wrap is None:
            add("unknown-database", f"databases includes {db!r}",
                f"no syntax known for it; use one of: {', '.join(DATABASES)} or write its query by hand")
            continue
        queries[db] = " AND ".join(wrap(group(t)) for t in terms.values())

    filters_raw = spec.get("filters") or {}
    if not isinstance(filters_raw, dict):
        raise BadInput("'filters' must be an object")
    filters: dict[str, str] = {}
    ymin, ymax = filters_raw.get("year_min"), filters_raw.get("year_max")
    for k, v in (("year_min", ymin), ("year_max", ymax)):
        if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
            raise BadInput(f"filters.{k} must be an integer year, got {v!r}")
    if ymin and ymax and ymin > ymax:
        add("year-range", f"year_min {ymin} > year_max {ymax}", "swap the two years")
    elif ymin or ymax:
        filters["date_range"] = f"{ymin or ''}-{ymax or ''}"
    if ymax and ymax > date.today().year:
        add("year-future", f"year_max = {ymax}", f"use {date.today().year} or earlier")
    for k in ("languages", "study_types"):
        v = filters_raw.get(k)
        if v:
            filters[k] = ", ".join(map(str, v))
    if not filters:
        add("no-filters", "filters empty",
            "record inclusion limits (years, language, study type) before searching, not after")

    return {
        "research_question": question or "",
        "frame": frame,
        "concepts": {c: len(t) for c, t in terms.items()},
        "queries": queries,
        "filters_to_set_in_each_database": filters,
        "prisma_log_template": ["records per database", "additional sources", "after deduplication",
                                "title/abstract screened", "excluded", "full text assessed",
                                "excluded with reasons", "included in synthesis"],
        "read": {"concepts": len(terms), "terms": sum(map(len, terms.values())),
                 "databases": len(dbs)},
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
        "next_actions": ["Run each query on the same day and record the date and hit count.",
                         "Deduplicate by DOI, then screen titles/abstracts against written criteria.",
                         "Fill the PRISMA log as you go."],
    }


def render(r: dict[str, Any]) -> str:
    L = [f"Search strategy: {r['research_question'] or '(no question)'}",
         f"Read: {r['read']['concepts']} concepts, {r['read']['terms']} terms, "
         f"{r['read']['databases']} databases (frame {r['frame']})", ""]
    for db, q in r["queries"].items():
        L += [f"[{db}]", f"  {q}"]
    if r["filters_to_set_in_each_database"]:
        L += ["", "Filters to set by hand (not encoded in the queries):"]
        L += [f"  {k}: {v}" for k, v in r["filters_to_set_in_each_database"].items()]
    L += ["", "PRISMA log fields: " + "; ".join(r["prisma_log_template"])]
    if r["findings"]:
        L += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. [{f['rule']}] {f['input']}", f"     Fix: {f['fix']}"]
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
    p = make_parser(__doc__, "Build a literature search strategy")
    args = p.parse_args()
    report = build(read_json(args))
    emit(args, report, render(report))
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(run(main))
