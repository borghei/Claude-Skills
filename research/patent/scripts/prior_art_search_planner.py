#!/usr/bin/env python3
"""
prior_art_search_planner.py - Build a prior-art search plan from an invention
description and check the description for gaps that make a search miss art.

Reads a JSON file (or stdin with "-"): novel elements, keyword synonym groups,
CPC/IPC classes, jurisdictions, planned filing date, non-patent sources.
Stdlib only, no network: it builds query strings, it does not run them.

Exit codes: 0 plan has no gaps, 1 plan built but has gaps to fix,
2 unusable input (missing/unreadable file, bad JSON, nothing to search on).

Usage:
    python3 prior_art_search_planner.py invention.json
    python3 prior_art_search_planner.py --input invention.json --format json

Input schema:
{
  "invention_title": "...",
  "novel_elements": ["element 1", "element 2"],
  "keywords": [["term1", "synonym1"], ["term2", "synonym2"]],
  "classifications": ["G06N3/04", "H04L63/02"],
  "jurisdictions": ["US", "EP", "JP", "CN"],
  "filing_deadline": "2026-08-15",
  "non_patent_search_areas": ["arxiv", "github"]
}
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from typing import Any

DATABASES = {
    "US": ["USPTO Patent Public Search", "Google Patents (US filter)"],
    "EP": ["EPO Espacenet", "Google Patents (EP filter)"],
    "JP": ["JPO J-PlatPat", "Espacenet (JP filter)"],
    "CN": ["CNIPA patent search", "Espacenet (CN filter)"],
    "WO": ["WIPO PATENTSCOPE"],
    "GB": ["UK IPO patent search", "Espacenet (GB filter)"],
    "KR": ["KIPRIS", "Espacenet (KR filter)"],
}
CPC_RE = re.compile(r"^[A-HY]\d{2}[A-Z]\d{1,4}/\d{2,}$")


class InputError(Exception):
    pass


def load_json(path: str) -> Any:
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as e:
        raise InputError(f"cannot read input: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError("input is not UTF-8 text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"invalid JSON: {e}")


def _strs(v: Any) -> list[str]:
    return [x.strip() for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []


def validate(spec: Any) -> None:
    if not isinstance(spec, dict):
        raise InputError("input must be a JSON object")
    groups = [g for g in spec.get("keywords") or [] if isinstance(g, list) and _strs(g)]
    if not (groups or _strs(spec.get("classifications"))):
        raise InputError("nothing to search on: give at least one keyword group or one CPC/IPC class")


def kw_query(groups: list[list[str]]) -> str:
    parts = []
    for g in groups:
        q = [f'"{s}"' if " " in s else s for s in g]
        parts.append("(" + " OR ".join(q) + ")" if len(q) > 1 else q[0])
    return " AND ".join(parts)


def build(spec: dict[str, Any]) -> dict[str, Any]:
    groups = [_strs(g) for g in spec.get("keywords") or [] if isinstance(g, list) and _strs(g)]
    classes = _strs(spec.get("classifications"))
    elements = _strs(spec.get("novel_elements"))
    jurs = [j.upper() for j in _strs(spec.get("jurisdictions"))]
    npl = _strs(spec.get("non_patent_search_areas"))
    deadline = spec.get("filing_deadline") if isinstance(spec.get("filing_deadline"), str) else ""
    try:
        dt.date.fromisoformat(deadline)
        deadline_ok = True
    except ValueError:
        deadline_ok = False

    kq = kw_query(groups)
    good = [c for c in classes if CPC_RE.match(c)]
    cq = "(" + " OR ".join(f'CPC="{c}"' for c in good) + ")" if good else ""
    queries = {"keyword": kq, "classification": cq, "combined": " AND ".join(q for q in (kq, cq) if q)}

    searches, seen = [], set()
    for j in jurs:
        for db in DATABASES.get(j, []):
            if db not in seen:
                seen.add(db)
                searches.append({"database": db, "for_jurisdiction": j})
    for db in ("Espacenet (worldwide)",):
        if db not in seen:
            searches.append({"database": db, "for_jurisdiction": "GLOBAL"})
    for s in searches:
        s["query"] = queries["combined"]
        s["publication_date_max"] = deadline if deadline_ok else ""

    findings = []
    haystack = " ".join(w.lower() for g in groups for w in g)
    for el in elements:
        toks = [t for t in re.findall(r"[a-z0-9]{4,}", el.lower())]
        if toks and not any(t[:5] in haystack for t in toks):
            findings.append({
                "rule": "every novel element needs a keyword group",
                "quote": f"novel element: \"{el}\"",
                "fix": f"add a synonym group for it to \"keywords\", e.g. [\"{max(toks, key=len)}\", \"<synonym>\", \"<foreign-term>\"]"})
    for g in groups:
        if len(g) == 1:
            findings.append({
                "rule": "a single-term keyword group misses synonyms (heuristic)",
                "quote": f"keywords: {g}",
                "fix": f"add at least two synonyms or alternate spellings next to \"{g[0]}\""})
    if not classes:
        findings.append({"rule": "keyword-only search misses art that uses other words",
                         "quote": "classifications: (none)",
                         "fix": "look up the nearest CPC classes (CPC scheme on EPO/USPTO sites) and add them, e.g. \"G06N3/04\""})
    for c in classes:
        if not CPC_RE.match(c):
            findings.append({"rule": "CPC/IPC format is section+class+subclass+group/subgroup",
                             "quote": f"classifications: \"{c}\"",
                             "fix": "write it like G06N3/04 (letter, 2 digits, letter, digits, slash, digits)"})
    if not npl:
        findings.append({"rule": "non-patent literature is a prior-art category and is not planned",
                         "quote": "non_patent_search_areas: (none)",
                         "fix": "add sources such as \"conference proceedings\", \"arxiv\", \"github\", \"product manuals\""})
    if not jurs:
        findings.append({"rule": "jurisdictions drive which databases are searched",
                         "quote": "jurisdictions: (none)",
                         "fix": "list target jurisdictions, e.g. [\"US\", \"EP\", \"JP\", \"CN\"]"})
    else:
        for j in jurs:
            if j not in DATABASES:
                findings.append({"rule": "unknown jurisdiction code has no database mapping",
                                 "quote": f"jurisdictions: \"{j}\"",
                                 "fix": f"use one of {sorted(DATABASES)} or search {j} manually via Espacenet"})
        if len(set(jurs)) == 1:
            findings.append({"rule": "single-jurisdiction search misses foreign art (heuristic)",
                             "quote": f"jurisdictions: {jurs}",
                             "fix": "add EP and WO at minimum; Espacenet worldwide is added to the plan automatically"})
    if not deadline:
        findings.append({"rule": "a filing date bounds the prior-art cut-off",
                         "quote": "filing_deadline: (none)",
                         "fix": "set filing_deadline as YYYY-MM-DD"})
    else:
        try:
            dt.date.fromisoformat(deadline)
        except ValueError:
            findings.append({"rule": "filing_deadline must be YYYY-MM-DD",
                             "quote": f"filing_deadline: \"{deadline}\"",
                             "fix": "rewrite as e.g. 2026-08-15"})
    if not elements:
        findings.append({"rule": "claims are searched element by element",
                         "quote": "novel_elements: (none)",
                         "fix": "list each novel claim element as one short phrase"})

    return {
        "invention_title": spec.get("invention_title") or "",
        "read": {"novel_elements": len(elements), "keyword_groups": len(groups),
                 "classifications": len(classes), "jurisdictions": len(jurs),
                 "non_patent_sources": len(npl)},
        "queries": queries,
        "patent_searches": searches,
        "non_patent_searches": npl,
        "citation_walking": ["From the top 3 hits per database, walk backward and forward citations",
                             "Record non-patent literature cited by those hits"],
        "search_log_columns": ["date_executed", "database", "query", "filters", "total_hits",
                               "relevant_hits", "notes_per_relevant_hit"],
        "findings": findings,
        "next_actions": list(dict.fromkeys(f["fix"] for f in findings))[:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} gap{'s' if len(findings) != 1 else ''}",
    }


def render_text(p: dict[str, Any]) -> str:
    L = [f"Prior-art search plan: {p['invention_title'] or '(untitled)'}",
         f"Read: {p['read']}", "", f"Combined query:\n  {p['queries']['combined']}", "", "Databases:"]
    for s in p["patent_searches"]:
        L.append(f"  - {s['database']} ({s['for_jurisdiction']}), published on or before {s['publication_date_max'] or 'n/a'}")
    L.append("Non-patent sources: " + (", ".join(p["non_patent_searches"]) or "none planned"))
    L.append("Log columns: " + ", ".join(p["search_log_columns"]))
    if p["findings"]:
        L += ["", "Gaps:"]
        for i, f in enumerate(p["findings"], 1):
            L += [f"  {i}. {f['quote']}", f"     rule: {f['rule']}", f"     fix: {f['fix']}"]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(p["next_actions"], 1)]
    L += ["", p["verdict"]]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build a prior-art search plan and flag gaps in the input.",
                                 epilog="Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.")
    ap.add_argument("path", nargs="?", help="invention JSON ('-' for stdin)")
    ap.add_argument("--input", dest="input", help="invention JSON (same as positional)")
    ap.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write the report to this file")
    a = ap.parse_args()
    path = a.input or a.path
    fmt = "json" if a.json else a.format
    try:
        if not path:
            raise InputError("no input: pass a JSON file path or --input")
        spec = load_json(path)
        validate(spec)
        plan = build(spec)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(plan, indent=2) if fmt == "json" else render_text(plan)
    if a.output:
        try:
            open(a.output, "w", encoding="utf-8").write(out + "\n")
        except OSError as e:
            print(f"error: cannot write output: {e.strerror or e}", file=sys.stderr)
            return 2
    else:
        print(out)
    return 1 if plan["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
