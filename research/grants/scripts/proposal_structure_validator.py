#!/usr/bin/env python3
"""
proposal_structure_validator.py — Validate proposal structure against
funder-type expectations.

Reads a JSON of proposal section list with page counts; checks for missing
sections, page-limit violations, and funder-specific structural problems.

Section lists and page limits are general patterns per funder type; the
current solicitation always takes precedence.

Exit codes: 0 no fail/warn findings, 1 at least one fail or warn finding,
2 unusable input (missing, unreadable, not JSON, no sections).

Usage:
    python3 proposal_structure_validator.py proposal_structure.json \\
        --funder-type nih
    python3 proposal_structure_validator.py --input proposal_structure.json \\
        --funder-type nsf --format json

Funder types: nih, nsf, sbir, foundation, darpa, generic

Input schema:
{
  "proposal_title": "...",
  "sections": [
      {"name": "Specific Aims", "pages": 1, "drafted": true},
      {"name": "Research Strategy", "pages": 12, "drafted": false},
      ...
  ]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


FUNDER_EXPECTATIONS = {
    "nih": {
        "required": [
            "Specific Aims", "Research Strategy", "Bibliography",
            "Biosketches", "Budget", "Budget Justification",
        ],
        "recommended": ["Resources / Environment", "Letters of Support"],
        "page_limits": {
            "Specific Aims": 1,
            "Research Strategy": 12,  # R01; varies by mechanism
            "Biosketches": 5,
        },
        "notes": [
            "R01: 12 pages Research Strategy; R21/R03: 6 pages",
            "Specific Aims is THE most-important page",
            "Public Project Summary required separately",
        ],
    },
    "nsf": {
        "required": [
            "Project Summary", "Project Description", "References Cited",
            "Biographical Sketches", "Budget", "Budget Justification",
            "Current and Pending Support", "Data Management Plan",
        ],
        "recommended": ["Facilities, Equipment, and Other Resources",
                       "Postdoc Mentoring Plan"],
        "page_limits": {
            "Project Summary": 1,
            "Project Description": 15,
            "Biographical Sketches": 3,
            "Data Management Plan": 2,
            "Postdoc Mentoring Plan": 1,
        },
        "notes": [
            "Project Summary must include: Overview, Intellectual Merit, Broader Impacts",
            "Project Description must address Intellectual Merit + Broader Impacts",
            "Postdoc Mentoring Plan REQUIRED if postdocs in budget",
        ],
    },
    "sbir": {
        "required": [
            "Cover Sheet", "Project Summary", "Technical Narrative",
            "Commercialization Plan", "Key Personnel", "Budget",
            "Budget Justification",
        ],
        "recommended": ["Facilities", "Letters of Support"],
        "page_limits": {"Technical Narrative": 12, "Commercialization Plan": 12},
        "notes": [
            "Commercialization Plan is evaluated alongside the technical merit; do not leave it thin",
            "Check the solicitation for phase budget and duration limits",
        ],
    },
    "foundation": {
        "required": [
            "Cover Letter", "Executive Summary", "Problem Statement",
            "Project Description", "Goals and Measurable Outcomes",
            "Timeline", "Team", "Budget",
        ],
        "recommended": [
            "Sustainability Plan", "Logic Model / Theory of Change",
            "Letters of Support",
        ],
        "page_limits": {"Executive Summary": 1},
        "notes": [
            "Foundations love measurable outcomes + sustainability",
            "Indirect cost cap is often 10-15%",
        ],
    },
    "darpa": {
        "required": [
            "Title Page", "Executive Summary", "Heilmeier Catechism",
            "Technical Approach", "Schedule + Milestones",
            "Personnel + Capabilities", "Budget", "Budget Justification",
        ],
        "recommended": ["Statement of Work", "Risk Assessment"],
        "page_limits": {"Executive Summary": 2},
        "notes": [
            "Answer all 7 Heilmeier questions explicitly",
            "DARPA likes moonshots; incremental work is wrong-funder",
        ],
    },
    "generic": {
        "required": [
            "Summary", "Problem", "Approach", "Team", "Budget", "Timeline",
        ],
        "recommended": ["Outcomes", "Risks", "References"],
        "page_limits": {},
        "notes": [],
    },
}


class InputError(Exception):
    pass


def norm(s: str) -> str:
    return " ".join(str(s).lower().replace("/", " ").split())


def validate(structure: dict[str, Any], funder_type: str) -> dict[str, Any]:
    if not isinstance(structure, dict) or not isinstance(structure.get("sections"), list) or not structure["sections"]:
        raise InputError("input must be a JSON object with a non-empty \"sections\" list")
    secs = structure["sections"]
    for i, s in enumerate(secs):
        if not isinstance(s, dict) or not str(s.get("name", "")).strip():
            raise InputError(f"sections[{i}]: needs a non-empty \"name\"")
        pg = s.get("pages")
        if pg is not None and (isinstance(pg, bool) or not isinstance(pg, (int, float)) or pg < 0):
            raise InputError(f"sections[{i}] ({s['name']}): pages {pg!r} is not a number >= 0")
    spec = FUNDER_EXPECTATIONS[funder_type]
    have = {norm(s["name"]): s for s in secs}
    F: list[dict[str, str]] = []

    def add(sev, sec, quote, rule, fix):
        F.append({"severity": sev, "section": sec, "input": quote, "rule": rule, "fix": fix})

    for req in spec["required"]:
        if norm(req) not in have:
            add("fail", req, "sections: " + ", ".join(s["name"] for s in secs[:6]) + ("..." if len(secs) > 6 else ""),
                f"{funder_type} requires this section", f"Add a \"{req}\" section.")
    for rec in spec["recommended"]:
        if norm(rec) not in have:
            add("warn", rec, "(absent)", f"{funder_type} recommends this section", f"Add \"{rec}\" or confirm the call does not want it.")
    limits = {norm(k): (k, v) for k, v in spec["page_limits"].items()}
    for s in secs:
        hit = limits.get(norm(s["name"]))
        if not hit:
            continue
        name, lim = hit
        pages = s.get("pages")
        if pages is None:
            add("warn", s["name"], "pages: (not declared)", f"limit is {lim} page(s)", f"Declare the page count; cut to {lim} or fewer.")
        elif pages > lim:
            add("fail", s["name"], f"pages: {pages:g}", f"general limit {lim} page(s); check the solicitation",
                f"Cut {pages - lim:g} page(s) from {s['name']}.")
    names = [norm(s["name"]) for s in secs]
    for n in sorted({n for n in names if names.count(n) > 1}):
        add("warn", n, "listed more than once", "duplicate section", "Merge or rename the duplicate sections.")
    undrafted = [s["name"] for s in secs if s.get("drafted") is not True]
    if undrafted:
        add("info", "(all)", "not drafted: " + ", ".join(undrafted[:5]) + ("..." if len(undrafted) > 5 else ""),
            f"{len(undrafted)} of {len(secs)} sections not marked drafted", "Set drafted to true as each section is written.")
    sc = {k: sum(1 for f in F if f["severity"] == k) for k in ("fail", "warn", "info")}
    rank = {"fail": 0, "warn": 1, "info": 2}
    F.sort(key=lambda f: rank[f["severity"]])
    return {"proposal_title": structure.get("proposal_title", ""), "funder_type": funder_type,
            "read": {"sections": len(secs), "with_page_counts": sum(1 for s in secs if s.get("pages") is not None)},
            "issues": F, "severity_counts": sc, "funder_notes": spec["notes"],
            "next_actions": [f"{f['section']}: {f['fix']}" for f in F if f["severity"] != "info"][:3],
            "exit_code": 1 if sc["fail"] or sc["warn"] else 0}


def render_text(r: dict[str, Any]) -> str:
    sc = r["severity_counts"]
    L = [f"# Structure check ({r['funder_type']}): {r['proposal_title'] or '(untitled)'}",
         f"Read: {r['read']['sections']} sections, {r['read']['with_page_counts']} with page counts", ""]
    for f in r["issues"]:
        L.append(f"- [{f['severity']}] {f['section']}: {f['input']} ({f['rule']}) -> {f['fix']}")
    if r["funder_notes"]:
        L.append("\nFunder notes (general patterns; solicitation wins):")
        L += [f"- {n}" for n in r["funder_notes"]]
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append(f"\n{'PASS' if r['exit_code'] == 0 else 'FIX'}: fail {sc['fail']}, warn {sc['warn']}, info {sc['info']}")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Validate proposal structure against funder-type expectations",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("path", nargs="?", help="JSON file of proposal sections")
    p.add_argument("--input", dest="input_opt", help="same as the positional path")
    p.add_argument("--funder-type", choices=list(FUNDER_EXPECTATIONS), default="generic")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    path = a.input_opt or a.path
    if not path:
        print("error: no input file given", file=sys.stderr)
        return 2
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        r = validate(data, a.funder_type)
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: input is not valid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return r["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
