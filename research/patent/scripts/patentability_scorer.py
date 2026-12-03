#!/usr/bin/env python3
"""
patentability_scorer.py - Check an invention against the patentability
criteria (novelty, non-obviousness, utility, subject-matter eligibility,
enablement) using the prior art and judgments YOU supply.

There is deliberately no numeric score: with a handful of yes/no inputs a
percentage would be false precision. The output is a per-criterion status
(OK / RISK / FAIL / NOT ASSESSED) with the quoted input behind it and a fix.
Novelty and combination checks are mechanical (which declared elements each
reference discloses); the rest echo your own judgments. Not a legal opinion.

Exit codes: 0 every criterion OK, 1 at least one RISK/FAIL/NOT ASSESSED,
2 unusable input.

Usage:
    python3 patentability_scorer.py invention.json
    python3 patentability_scorer.py --input invention.json --format json

Input schema:
{
  "invention_title": "...",
  "novel_elements": ["element 1", "element 2"],
  "closest_prior_art": [{"reference": "Smith 2018",
      "discloses_elements": ["element 1"], "publication_date": "2018-03-15"}],
  "filing_jurisdiction": "US",
  "filing_date": "2026-08-15",                  # optional; refs after it are not prior art
  "subject_matter_category": "software",        # method|system|composition|software|diagnostic|business|other
  "would_be_obvious_to_skilled_artisan": false, # true|false
  "useful_for_stated_purpose": true,
  "specification_enables_construction": true,
  "commercial_success_evidence": "low",         # low|medium|high (optional)
  "long_felt_need_evidence": "low"
}
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from typing import Any

CATEGORIES = {"method", "system", "composition", "software", "diagnostic", "business", "other"}
LEVELS = {"low", "medium", "high"}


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


def norm(x: str) -> str:
    return " ".join(x.lower().split())


def pdate(v: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None


def item(criterion: str, status: str, rule: str, quote: str, fix: str = "") -> dict[str, str]:
    return {"criterion": criterion, "status": status, "rule": rule, "quote": quote, "fix": fix}


def assess(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise InputError("input must be a JSON object")
    elems_raw = state.get("novel_elements")
    if not isinstance(elems_raw, list) or not [e for e in elems_raw if isinstance(e, str) and e.strip()]:
        raise InputError("\"novel_elements\" must list at least one claim element (nothing to assess)")
    elements = {norm(e): e.strip() for e in elems_raw if isinstance(e, str) and e.strip()}
    refs_raw = state.get("closest_prior_art")
    if refs_raw is None:
        refs_raw = []
    if not isinstance(refs_raw, list) or any(not isinstance(r, dict) for r in refs_raw):
        raise InputError("\"closest_prior_art\" must be a list of objects")
    jur = (state.get("filing_jurisdiction") or "").upper() if isinstance(state.get("filing_jurisdiction"), str) else ""
    filing = pdate(state.get("filing_date"))
    R: list[dict[str, str]] = []

    # Novelty (mechanical)
    usable: list[tuple[str, set[str]]] = []
    for r in refs_raw:
        name = str(r.get("reference") or "(unnamed reference)")
        disc_raw = r.get("discloses_elements")
        disc = {norm(d) for d in disc_raw if isinstance(d, str)} if isinstance(disc_raw, list) else set()
        for d in sorted(disc - set(elements)):
            R.append(item("novelty", "RISK", "a disclosed element should match a declared novel element",
                          f"{name} discloses \"{d}\", which matches no novel_elements entry",
                          "fix the spelling to match a novel element exactly, or add the element if it is part of the claim"))
        pub_raw = r.get("publication_date")
        pub = pdate(pub_raw)
        if pub_raw and pub is None:
            R.append(item("novelty", "RISK", "publication_date must be YYYY-MM-DD", f"{name}: publication_date \"{pub_raw}\"",
                          "rewrite as YYYY-MM-DD"))
        if filing and pub and pub > filing:
            R.append(item("novelty", "RISK", "a reference published after the filing date is not prior art",
                          f"{name}: published {pub_raw}, filing_date {state.get('filing_date')}",
                          "drop it from the comparison unless an earlier priority-date disclosure exists"))
            continue
        usable.append((name, disc & set(elements)))

    covered_union: set[str] = set()
    for _, d in usable:
        covered_union |= d
    anticipating = [n for n, d in usable if d == set(elements)]
    if not usable:
        R.append(item("novelty", "NOT ASSESSED", "novelty needs the closest prior art",
                      "closest_prior_art: none usable",
                      "run the prior-art search (prior_art_search_planner.py) and list the closest references with the elements each discloses"))
    elif anticipating:
        R.append(item("novelty", "FAIL", "one reference disclosing every claimed element anticipates the claim (35 USC 102 / Art. 54 EPC)",
                      f"{anticipating[0]} discloses all {len(elements)} declared elements",
                      "narrow the claim with an element that reference lacks, or drop the filing"))
    else:
        missing = [elements[k] for k in elements if k not in covered_union]
        if missing:
            R.append(item("novelty", "OK", "at least one declared element is absent from every supplied reference",
                          "not in any reference: " + "; ".join(f"\"{m}\"" for m in missing)))
        else:
            R.append(item("novelty", "OK", "no single reference discloses all elements",
                          f"{len(usable)} reference(s) each cover only part of the {len(elements)} elements"))

    # Obviousness
    obv = state.get("would_be_obvious_to_skilled_artisan")
    combo = len(usable) >= 2 and not anticipating and covered_union == set(elements)
    long_felt = str(state.get("long_felt_need_evidence") or "").lower()
    comm = str(state.get("commercial_success_evidence") or "").lower()
    for k, v in (("long_felt_need_evidence", long_felt), ("commercial_success_evidence", comm)):
        if v and v not in LEVELS:
            R.append(item("non-obviousness", "RISK", f"{k} must be low|medium|high", f"{k}: \"{v}\"", "use low, medium or high"))
    secondary = [n for n, v in (("long-felt need", long_felt), ("commercial success", comm)) if v in ("medium", "high")]
    if obv is not True and obv is not False:
        R.append(item("non-obviousness", "NOT ASSESSED", "the obviousness judgment is yours to supply",
                      "would_be_obvious_to_skilled_artisan: " + ("missing" if obv is None else repr(obv)),
                      "set it to true or false after comparing the references (35 USC 103 / inventive step, Art. 56 EPC)"))
    elif obv:
        R.append(item("non-obviousness", "FAIL", "declared obvious to a skilled person",
                      "would_be_obvious_to_skilled_artisan: true",
                      "add a technical feature that is not in the references, or document secondary considerations ("
                      + (", ".join(secondary) if secondary else "none supplied") + ")"))
    elif combo:
        names = [n for n, d in usable if d]
        R.append(item("non-obviousness", "RISK", "elements split across references invite a combination rejection",
                      f"declared non-obvious, yet {', '.join(names)} together disclose all {len(elements)} elements",
                      "write down why a skilled person would not combine them (teaching away, unexpected result, no motivation)"))
    else:
        R.append(item("non-obviousness", "OK", "declared non-obvious and no combination of supplied references covers all elements",
                      "would_be_obvious_to_skilled_artisan: false" + (f"; supported by {', '.join(secondary)}" if secondary else "")))

    # Utility
    u = state.get("useful_for_stated_purpose")
    if u is True:
        R.append(item("utility", "OK", "utility declared", "useful_for_stated_purpose: true"))
    elif u is False:
        R.append(item("utility", "FAIL", "no stated utility fails 35 USC 101 / industrial applicability",
                      "useful_for_stated_purpose: false", "state a specific, credible use in the specification"))
    else:
        R.append(item("utility", "NOT ASSESSED", "utility judgment missing", "useful_for_stated_purpose: " + ("missing" if u is None else repr(u)),
                      "set it to true or false"))

    # Subject matter
    cat_raw = state.get("subject_matter_category")
    cat = cat_raw.lower() if isinstance(cat_raw, str) else ""
    if not cat:
        R.append(item("subject matter", "NOT ASSESSED", "category missing", "subject_matter_category: missing",
                      f"set it to one of {sorted(CATEGORIES)}"))
    elif cat not in CATEGORIES:
        R.append(item("subject matter", "NOT ASSESSED", "unknown category", f"subject_matter_category: \"{cat_raw}\"",
                      f"use one of {sorted(CATEGORIES)}"))
    elif cat == "software":
        if jur in ("", "US"):
            R.append(item("subject matter", "RISK", "software claims face abstract-idea scrutiny in the US (Alice, 2014)",
                          f"category software, jurisdiction {jur or 'US (default)'}",
                          "claim a specific technical improvement (latency, memory, accuracy) and tie it to the claim language"))
        else:
            R.append(item("subject matter", "RISK", "EPC-style systems require technical character (Art. 52 EPC)",
                          f"category software, jurisdiction {jur}",
                          "frame the claim around the technical effect and the technical means that produce it"))
    elif cat == "diagnostic":
        R.append(item("subject matter", "RISK", "diagnostic methods based on natural correlations are often ineligible in the US (Mayo, 2012)",
                      f"category diagnostic, jurisdiction {jur or 'US (default)'}",
                      "add a concrete treatment or other application step beyond the correlation"))
    elif cat == "business":
        R.append(item("subject matter", "RISK", "business methods are often ineligible in the US (Bilski 2010, Alice 2014)",
                      f"category business, jurisdiction {jur or 'US (default)'}",
                      "recast the claim around a technical implementation, or consider trade secret instead"))
    else:
        R.append(item("subject matter", "OK", "category not on the usual ineligibility list", f"category {cat}"))

    # Enablement
    en = state.get("specification_enables_construction")
    if en is True:
        R.append(item("enablement", "OK", "specification declared to enable (35 USC 112)", "specification_enables_construction: true"))
    elif en is False:
        R.append(item("enablement", "FAIL", "a skilled person cannot make and use the invention from the specification",
                      "specification_enables_construction: false", "add implementation detail and at least one worked embodiment"))
    else:
        R.append(item("enablement", "NOT ASSESSED", "enablement judgment missing", "specification_enables_construction: " + ("missing" if en is None else repr(en)),
                      "set it to true or false"))

    problems = [x for x in R if x["status"] != "OK"]
    order = {"FAIL": 0, "NOT ASSESSED": 1, "RISK": 2}
    ranked = sorted(problems, key=lambda x: order[x["status"]])
    return {
        "invention_title": state.get("invention_title") or "",
        "filing_jurisdiction": jur or "(not set; US assumed for subject-matter notes)",
        "read": {"novel_elements": len(elements), "prior_art_references": len(refs_raw), "usable_references": len(usable)},
        "criteria": R,
        "findings": problems,
        "next_actions": [f"{x['criterion']}: {x['fix']}" for x in ranked[:3]],
        "verdict": "PASS" if not problems else f"FIX {len(problems)} issue{'s' if len(problems) != 1 else ''}",
        "disclaimer": "Research aid, not a legal opinion. Judgments marked as yours are echoed, not verified.",
    }


def render_text(r: dict[str, Any]) -> str:
    L = [f"Patentability check: {r['invention_title'] or '(untitled)'}", f"Jurisdiction: {r['filing_jurisdiction']}",
         f"Read: {r['read']}", ""]
    for x in r["criteria"]:
        L.append(f"[{x['status']}] {x['criterion']}: {x['quote']}")
        L.append(f"    rule: {x['rule']}")
        if x["fix"]:
            L.append(f"    fix: {x['fix']}")
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["disclaimer"], r["verdict"]]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Check an invention against patentability criteria (no numeric score).",
                                 epilog="Exit codes: 0 all criteria OK, 1 issues found, 2 unusable input.")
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
        rep = assess(load_json(path))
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
