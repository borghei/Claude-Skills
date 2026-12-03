#!/usr/bin/env python3
"""
source_triangulation_validator.py - check that each dossier claim is backed by
enough independent, reliable sources.

Reads a JSON file of claims with sources. Independence is computed from the
"independent_from" links you supply (sources linked to each other, in either
direction, count once). Reliability codes are the Admiralty-style A-F letters
from SKILL.md. Thresholds are the skill's own convention, not an external standard:
high-significance claims need 2+ independent sources, medium need 2 (warning).

Usage:
    python3 source_triangulation_validator.py --input assets/sample_claims.json
    python3 source_triangulation_validator.py --input assets/flawed_claims.json --format json

Input schema:
{
  "dossier_subject": "Acme Inc",
  "claims": [
    {"id": "C-001", "statement": "Acme raised a Series B in March 2026.",
     "significance": "high",                       # high | medium | low (default medium, reported)
     "sources": [
       {"name": "Form D filing", "type": "regulatory_filing", "reliability_code": "A",
        "independent_from": []},                   # names of sources this one is NOT independent of
       {"name": "Trade press article", "type": "news", "reliability_code": "B",
        "independent_from": ["Press release"]}]}
  ]
}

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

RANK = {"A": 5, "B": 4, "C": 3, "D": 2, "E": 1, "F": 0}
SIGNIFICANCE = ("high", "medium", "low")


def quote(text: str) -> str:
    t = " ".join(str(text).split())
    return '"' + (t if len(t) <= 90 else t[:87] + "...") + '"'


def independent_count(sources: list[dict[str, Any]]) -> int:
    """Union sources linked by independent_from (either direction); count groups."""
    names = [str(s.get("name", f"#{i}")) for i, s in enumerate(sources)]
    parent = list(range(len(sources)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, s in enumerate(sources):
        for other in s.get("independent_from") or []:
            for j, n in enumerate(names):
                if n == other and j != i:
                    parent[find(i)] = find(j)
    return len({find(i) for i in range(len(sources))})


def check_claim(c: dict[str, Any], idx: int) -> tuple[list[dict[str, str]], dict[str, Any]]:
    cid = str(c.get("id") or f"#{idx}")
    stmt = str(c.get("statement", "")).strip()
    sig_raw = c.get("significance")
    sig = str(sig_raw).lower() if sig_raw else "medium"
    sources = [s for s in (c.get("sources") or []) if isinstance(s, dict)]
    out: list[dict[str, str]] = []

    def add(sev: str, rule: str, fix: str) -> None:
        out.append({"severity": sev, "claim_id": cid, "quote": quote(stmt), "rule": rule, "fix": fix})

    if not stmt:
        add("fail", "claim has no statement", "fill in 'statement' or delete the entry")
    if sig not in SIGNIFICANCE:
        add("fail", f"significance {sig!r} is not high/medium/low", "set significance to high, medium or low")
        sig = "medium"
    elif not sig_raw:
        add("warn", "significance not set; assumed medium", "set significance explicitly (high, medium or low)")

    codes = []
    for s in sources:
        code = str(s.get("reliability_code") or "").upper()
        if code not in RANK:
            add("warn", f"source {s.get('name', '?')!r} has no valid reliability_code (A-F)",
                "rate it A-F, or F if the source cannot be judged")
        else:
            codes.append(code)
    indep = independent_count(sources) if sources else 0
    best = max(codes, key=lambda x: RANK[x]) if codes else None

    if not sources:
        add("fail", "no sources listed", "add a primary source, or remove the claim from the dossier")
    else:
        if indep < 2 and sig in ("high", "medium"):
            if len(sources) == 1:
                add("fail" if sig == "high" else "warn", f"one source for a {sig}-significance claim",
                    "find a second source that does not derive from the first")
            else:
                add("warn", f"{len(sources)} sources but only {indep} independent",
                    "find a source not derived from the same origin, or mark the claim single-source")
        if best is not None and sig == "high" and RANK[best] <= 2:
            add("fail" if RANK[best] <= 1 else "warn",
                f"high-significance claim rests on {best}-rated sources at best",
                "add an A or B source (filing, first-party document, established outlet)")
        if codes and all(x == "F" for x in codes):
            add("warn", "every source is rated F (cannot be judged)", "replace at least one with a source you can rate")
    summary = {"claim_id": cid, "statement": stmt, "significance": sig, "source_count": len(sources),
               "independent_source_count": indep, "best_reliability": best or "none"}
    return out, summary


def validate(state: Any) -> dict[str, Any]:
    claims = state.get("claims") if isinstance(state, dict) else state
    if not isinstance(claims, list) or not claims or not all(isinstance(c, dict) for c in claims):
        raise ValueError("expected a non-empty 'claims' list of objects")
    findings: list[dict[str, str]] = []
    summaries = []
    for i, c in enumerate(claims, 1):
        f, s = check_claim(c, i)
        findings += f
        summaries.append(s)
    subject = state.get("dossier_subject", "") if isinstance(state, dict) else ""
    return {"dossier_subject": subject, "claims_read": len(claims), "claim_summaries": summaries,
            "findings": findings, "verdict": "PASS" if not findings else f"FIX {len(findings)} issues"}


def render_text(r: dict[str, Any]) -> str:
    lines = [f"Source triangulation: {r['dossier_subject'] or '(no subject)'}",
             f"Read {r['claims_read']} claims", "",
             "claim | significance | sources | independent | best rating"]
    for c in r["claim_summaries"]:
        lines.append(f"{c['claim_id']} | {c['significance']} | {c['source_count']} | "
                     f"{c['independent_source_count']} | {c['best_reliability']}")
    lines.append("")
    order = {"fail": 0, "warn": 1}
    for f in sorted(r["findings"], key=lambda f: order.get(f["severity"], 2)):
        lines += [f"[{f['severity']}] {f['claim_id']}: {f['quote']}",
                  f"  rule: {f['rule']}", f"  fix:  {f['fix']}"]
    lines += ["", r["verdict"]]
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Validate source triangulation per claim",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON of claims (or use --input)")
    p.add_argument("--input", help="JSON of claims with sources")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    path = a.input or a.input_pos
    if not path:
        print("error: give an input JSON file", file=sys.stderr)
        return 2
    try:
        report = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (a.json or a.format == "json") else render_text(report)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
