#!/usr/bin/env python3
"""
claim_landscape_mapper.py - Cluster a user-supplied list of patents by owner,
classification, year and claim type, and flag records that cannot be trusted.

Reads a JSON file (or stdin with "-"). Stdlib only, no network. It maps only
the patents you give it: "crowded" and "thin" are counts within YOUR list, and
reflect how the list was collected, not the whole patent universe.

Exit codes: 0 data clean, 1 data-quality findings (bad dates, missing fields,
duplicates, active status past the 20-year term), 2 unusable input.

Usage:
    python3 claim_landscape_mapper.py patents.json
    python3 claim_landscape_mapper.py --input patents.json --format json --crowded-threshold 4

Input schema:
{
  "landscape_name": "...",
  "as_of": "2026-05-27",
  "patents": [{
      "id": "US11111111B1", "title": "...", "assignee": "Acme Inc",
      "filing_date": "2023-04-15", "primary_classification": "G06N3/04",
      "claim_type": "method",     # method|system|apparatus|composition|use|combination
      "status": "active"          # active|expired|pending|abandoned
  }]
}
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import Counter, defaultdict
from typing import Any

STATUSES = {"active", "expired", "pending", "abandoned"}
CLAIM_TYPES = {"method", "system", "apparatus", "composition", "use", "combination"}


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


def pdate(v: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None


def s(p: dict[str, Any], k: str) -> str:
    v = p.get(k)
    return v.strip() if isinstance(v, str) else ""


def check_records(patents: list[dict[str, Any]], as_of: dt.date | None) -> list[dict[str, str]]:
    F: list[dict[str, str]] = []
    ids = Counter(s(p, "id") for p in patents if s(p, "id"))
    seen_ids: set[str] = set()
    for p in patents:
        pid = s(p, "id") or "(no id)"
        q = f"{pid}"
        repeat = pid in seen_ids
        seen_ids.add(pid)
        if not s(p, "id"):
            F.append({"rule": "every patent needs an id", "quote": f"record: {json.dumps(p)[:80]}",
                      "fix": "add the publication number, e.g. \"US11111111B1\""})
        elif ids[pid] > 1:
            F.append({"rule": "duplicate id inflates counts", "quote": f"id: \"{pid}\" appears {ids[pid]} times",
                      "fix": "keep one record per patent (merge family members under one id or give each its own number)"})
            ids[pid] = 0
        fd_raw = p.get("filing_date")
        fd = pdate(fd_raw)
        if fd_raw in (None, ""):
            F.append({"rule": "filing_date is needed for year and term analysis", "quote": f"{q}: filing_date missing",
                      "fix": "add filing_date as YYYY-MM-DD"})
        elif fd is None:
            F.append({"rule": "filing_date must be YYYY-MM-DD", "quote": f"{q}: filing_date \"{fd_raw}\"",
                      "fix": "rewrite as YYYY-MM-DD"})
        elif as_of and fd > as_of:
            F.append({"rule": "filing_date after as_of", "quote": f"{q}: filing_date {fd_raw} > as_of {as_of}",
                      "fix": "correct the date or move as_of forward"})
        if not s(p, "primary_classification"):
            F.append({"rule": "primary_classification drives clusters", "quote": f"{q}: primary_classification missing",
                      "fix": "add the first-listed CPC class, e.g. \"G06N3/04\""})
        if not s(p, "assignee"):
            F.append({"rule": "assignee drives owner clusters", "quote": f"{q}: assignee missing",
                      "fix": "add the assignee name from the bibliographic record"})
        st = s(p, "status").lower()
        if not st:
            F.append({"rule": "status separates live from dead patents", "quote": f"{q}: status missing",
                      "fix": "set status to one of active, expired, pending, abandoned"})
        elif st not in STATUSES:
            F.append({"rule": "status must be active|expired|pending|abandoned", "quote": f"{q}: status \"{p.get('status')}\"",
                      "fix": "use one of active, expired, pending, abandoned"})
        ct = s(p, "claim_type").lower()
        if ct and ct not in CLAIM_TYPES:
            F.append({"rule": "claim_type must be one of the known types", "quote": f"{q}: claim_type \"{p.get('claim_type')}\"",
                      "fix": f"use one of {sorted(CLAIM_TYPES)}"})
        if st == "active" and fd and as_of and not repeat:
            try:
                end = fd.replace(year=fd.year + 20)
            except ValueError:
                end = fd.replace(year=fd.year + 20, day=28)
            if end < as_of:
                F.append({"rule": "utility patents run 20 years from filing (heuristic: ignores term adjustment and disclaimers)",
                          "quote": f"{q}: status active, filed {fd}, 20 years ended {end}, as_of {as_of}",
                          "fix": "check the legal status in the register and set status to expired if so"})
    return F


def clusters(patents: list[dict[str, Any]], threshold: int) -> dict[str, Any]:
    def val(p: dict[str, Any], k: str) -> str:
        return s(p, k) or "(missing)"
    cls = Counter(val(p, "primary_classification") for p in patents)
    cells: dict[tuple[str, str], int] = defaultdict(int)
    for p in patents:
        cells[(val(p, "primary_classification"), val(p, "assignee"))] += 1
    years = Counter((s(p, "filing_date")[:4] if pdate(p.get("filing_date")) else "(missing)") for p in patents)
    owners = Counter(val(p, "assignee") for p in patents)
    st = Counter(val(p, "status").lower() for p in patents)
    n = len(patents)
    return {
        "by_status": dict(st),
        "by_year": dict(sorted(years.items())),
        "by_claim_type": dict(Counter(val(p, "claim_type").lower() for p in patents)),
        "top_assignees": [{"assignee": a, "patent_count": c, "share_pct": round(100 * c / n, 1)}
                          for a, c in owners.most_common(10)],
        "heatmap": [{"classification": c, "assignee": a, "count": k} for (c, a), k in sorted(cells.items())],
        "crowded_classes": [{"classification": c, "patent_count": k} for c, k in cls.most_common()
                            if k >= threshold and c != "(missing)"],
        "thin_classes": [{"classification": c, "patent_count": k} for c, k in sorted(cls.items())
                         if k <= 2 and c != "(missing)"],
    }


def build(state: Any, threshold: int) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise InputError("input must be a JSON object with a \"patents\" list")
    pats = state.get("patents")
    if not isinstance(pats, list) or not pats:
        raise InputError("\"patents\" must be a non-empty list")
    bad = [i for i, p in enumerate(pats) if not isinstance(p, dict)]
    if bad:
        raise InputError(f"patents[{bad[0]}] is not an object")
    as_of_raw = state.get("as_of")
    as_of = pdate(as_of_raw)
    findings: list[dict[str, str]] = []
    if not as_of:
        findings.append({"rule": "as_of dates the landscape and sets the term check",
                         "quote": f"as_of: {as_of_raw!r}" if as_of_raw else "as_of: missing",
                         "fix": "set as_of to the date the records were pulled, YYYY-MM-DD"})
    findings += check_records(pats, as_of)
    c = clusters(pats, threshold)
    n = len(pats)
    top = c["top_assignees"][0]
    notes = [f"Counts cover only the {n} patents supplied. \"Crowded\" means >= {threshold} in your list; "
             "\"thin\" means <= 2. Both are heuristics about the list, not proof of white space or of freedom to operate."]
    if top["share_pct"] >= 40 and top["assignee"] != "(missing)":
        notes.append(f"{top['assignee']} holds {top['share_pct']}% of the list; check whether the list is biased toward it.")
    return {
        "landscape_name": state.get("landscape_name") or "",
        "as_of": as_of_raw or "",
        "read": {"patents": n, "with_filing_date": sum(1 for p in pats if pdate(p.get("filing_date"))),
                 "with_classification": sum(1 for p in pats if s(p, "primary_classification")),
                 "with_assignee": sum(1 for p in pats if s(p, "assignee"))},
        **c,
        "notes": notes,
        "findings": findings,
        "next_actions": list(dict.fromkeys(f["fix"] for f in findings))[:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} data issue{'s' if len(findings) != 1 else ''}",
    }


def render_text(r: dict[str, Any]) -> str:
    L = [f"Patent landscape: {r['landscape_name'] or '(unnamed)'} (as of {r['as_of'] or 'unknown'})",
         f"Read: {r['read']}", f"Status: {r['by_status']}", "Filings by year: " + ", ".join(f"{y}:{k}" for y, k in r["by_year"].items()),
         "Claim types: " + str(r["by_claim_type"]), "", "Top assignees:"]
    L += [f"  - {a['assignee']}: {a['patent_count']} ({a['share_pct']}%)" for a in r["top_assignees"]]
    L.append("Crowded classes (in this list): " + (", ".join(f"{c['classification']} ({c['patent_count']})" for c in r["crowded_classes"]) or "none"))
    L.append("Thin classes (in this list): " + (", ".join(f"{c['classification']} ({c['patent_count']})" for c in r["thin_classes"]) or "none"))
    L += [""] + [f"Note: {n}" for n in r["notes"]]
    if r["findings"]:
        L += ["", "Data issues:"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. {f['quote']}", f"     rule: {f['rule']}", f"     fix: {f['fix']}"]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Map a supplied patent list by owner, class, year and claim type.",
                                 epilog="Exit codes: 0 clean, 1 data-quality findings, 2 unusable input.")
    ap.add_argument("path", nargs="?", help="patents JSON ('-' for stdin)")
    ap.add_argument("--input", dest="input", help="patents JSON (same as positional)")
    ap.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--crowded-threshold", type=int, default=5, help="patents per class to call it crowded (default 5)")
    ap.add_argument("--output", help="write the report to this file")
    a = ap.parse_args()
    path = a.input or a.path
    fmt = "json" if a.json else a.format
    try:
        if not path:
            raise InputError("no input: pass a JSON file path or --input")
        if a.crowded_threshold < 1:
            raise InputError("--crowded-threshold must be >= 1")
        rep = build(load_json(path), a.crowded_threshold)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(rep, indent=2) if fmt == "json" else render_text(rep)
    if a.output:
        try:
            open(a.output, "w", encoding="utf-8").write(out + "\n")
        except OSError as e:
            print(f"error: cannot write output: {e.strerror or e}", file=sys.stderr)
            return 2
    else:
        print(out)
    return 1 if rep["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
