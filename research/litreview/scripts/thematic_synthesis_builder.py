#!/usr/bin/env python3
"""
thematic_synthesis_builder.py - build a theme-by-source evidence table and flag weak themes.

Reads sources tagged with themes, a stance per theme (supports, disconfirms, partial) and a
quality rating (high, medium, low). Classifies every theme with the rules below. The rules are an
internal heuristic for triage, not a published standard; they count sources, they do not weigh effect sizes.

  gap          no source addresses the theme
  strong       >= 3 supporting sources, >= 2 of them high quality, <= 1 disconfirming
  moderate     >= 2 supporting, >= 1 high quality, <= 1 disconfirming
  contested    both supporting and disconfirming sources
  disconfirmed only disconfirming sources
  anecdotal    one supporting source, or only partial / low-quality support

Usage:
    python3 thematic_synthesis_builder.py tagged_sources.json
    python3 thematic_synthesis_builder.py --input tagged_sources.json --format json

Input schema:
{
  "review_name": "X on Y in Z",
  "themes": ["theme1", "theme2"],
  "sources": [{"id": "S-001", "citation": "Smith et al. 2023", "quality": "high",
               "theme_findings": [{"theme": "theme1", "stance": "supports", "note": "..."}]}]
}

Exit codes: 0 every theme is strong or moderate, 1 findings (gaps, contested, weak, or data
problems), 2 unusable input.
"""

from __future__ import annotations

import sys
from typing import Any

from pathlib import Path

from litreview_io import BadInput, emit, input_path, make_parser, parse_object, read_failed, run

STANCES = {"supports", "disconfirms", "partial"}
QUALITIES = {"high", "medium", "low"}
FIX = {
    "gap": "search for studies on this theme or state it as a gap in the review",
    "anecdotal": "find at least one more independent source before presenting it as a finding",
    "moderate": "add one more high-quality supporting source to call it strong",
    "contested": "write up both sides and explain the difference (population, method, date)",
    "disconfirmed": "revisit the theme: the evidence points against it",
}


def classify(sup: list[str], dis: list[str], partial: int) -> str:
    if not sup and not dis and not partial:
        return "gap"
    if len(sup) >= 3 and sup.count("high") >= 2 and len(dis) <= 1:
        return "strong"
    if len(sup) >= 2 and sup.count("high") >= 1 and len(dis) <= 1:
        return "moderate"
    if sup and dis:
        return "contested"
    if dis:
        return "disconfirmed"
    return "anecdotal"


def build(state: dict[str, Any]) -> dict[str, Any]:
    sources = state.get("sources")
    if not isinstance(sources, list) or not sources:
        raise BadInput("'sources' is missing or empty: add at least one tagged source")
    themes_in = state.get("themes") or []
    if not isinstance(themes_in, list):
        raise BadInput("'themes' must be a list of strings")
    problems: list[dict[str, str]] = []
    themes = list(dict.fromkeys(str(t) for t in themes_in))
    for s in sources:
        if not isinstance(s, dict) or not s.get("id"):
            raise BadInput("every source must be an object with an 'id'")
        tfs = s.get("theme_findings") or []
        if not isinstance(tfs, list) or not all(isinstance(t, dict) for t in tfs):
            raise BadInput(f"source {s['id']}: theme_findings must be a list of objects")
    declared = bool(themes)
    if not declared:
        for s in sources:
            for tf in s.get("theme_findings") or []:
                t = str(tf.get("theme", "")).strip()
                if t and t not in themes:
                    themes.append(t)
    if not themes:
        raise BadInput("no themes: declare 'themes' or tag sources with theme_findings")

    sup = {t: [] for t in themes}
    dis = {t: [] for t in themes}
    part = {t: 0 for t in themes}
    detail: dict[str, list[dict[str, str]]] = {t: [] for t in themes}
    rated = 0
    for s in sources:
        sid, cit = s["id"], s.get("citation") or s["id"]
        q = s.get("quality")
        q = str(q).lower() if q is not None else None
        rated_ok = q in QUALITIES
        if not rated_ok:
            problems.append({"rule": "quality-missing", "input": f"{cit}: quality = {s.get('quality')!r}",
                             "fix": "set quality to high, medium or low; this source is left out of the counts"})
        else:
            rated += 1
        for tf in s.get("theme_findings") or []:
            t, st = str(tf.get("theme", "")), str(tf.get("stance", "")).lower()
            if t not in sup:
                problems.append({"rule": "unknown-theme", "input": f"{cit}: theme {t!r}",
                                 "fix": "add it to 'themes' or correct the spelling; the finding is not counted"})
                continue
            if st not in STANCES:
                problems.append({"rule": "bad-stance", "input": f"{cit}: stance {tf.get('stance')!r} on {t!r}",
                                 "fix": "use supports, disconfirms or partial; the finding is not counted"})
                continue
            if not rated_ok:
                continue
            if st == "supports":
                sup[t].append(q)
            elif st == "disconfirms":
                dis[t].append(q)
            else:
                part[t] += 1
            detail[t].append({"source": cit, "quality": q, "stance": st, "note": tf.get("note", "")})

    rows = []
    for t in themes:
        c = classify(sup[t], dis[t], part[t])
        rows.append({"theme": t, "classification": c,
                     "supports": {k: sup[t].count(k) for k in ("high", "medium", "low")},
                     "disconfirms": {k: dis[t].count(k) for k in ("high", "medium", "low")},
                     "partial": part[t], "sources_addressing": len(detail[t]),
                     "not_addressed": rated - len({d["source"] for d in detail[t]}),
                     "fix": FIX.get(c, ""), "detail": detail[t]})
    findings = [{"rule": r["classification"], "input": f"theme {r['theme']!r}: "
                 f"{sum(r['supports'].values())} supporting, {sum(r['disconfirms'].values())} disconfirming, "
                 f"{r['partial']} partial", "fix": r["fix"]}
                for r in rows if r["classification"] not in ("strong", "moderate")] + problems
    return {
        "review_name": state.get("review_name", ""),
        "read": {"sources": len(sources), "rated_sources": rated, "themes": len(themes),
                 "themes_declared": declared},
        "themes": rows,
        "gaps": [r["theme"] for r in rows if r["classification"] == "gap"],
        "contested": [r["theme"] for r in rows if r["classification"] == "contested"],
        "well_supported": [r["theme"] for r in rows if r["classification"] == "strong"],
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
        "next_actions": [a for a in (
            "Search for evidence on the gap themes." if any(r["classification"] == "gap" for r in rows) else "",
            "Write the contested themes as two-sided discussions." if any(r["classification"] == "contested" for r in rows) else "",
            "Correct the tagging problems listed above and re-run." if problems else "") if a][:3],
    }


def render(r: dict[str, Any]) -> str:
    L = [f"Thematic synthesis: {r['review_name'] or '(unnamed)'}",
         f"Read: {r['read']['sources']} sources ({r['read']['rated_sources']} rated), {r['read']['themes']} themes", ""]
    for t in r["themes"]:
        s, d = t["supports"], t["disconfirms"]
        L.append(f"{t['theme'][:40]:40} {t['classification']:13} supports H/M/L {s['high']}/{s['medium']}/{s['low']}"
                 f"  disconfirms {d['high']}/{d['medium']}/{d['low']}  partial {t['partial']}")
    if r["findings"]:
        L += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. [{f['rule']}] {f['input']}", f"     Fix: {f['fix']}"]
    if r["next_actions"]:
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
    p = make_parser(__doc__, "Build a thematic synthesis evidence table")
    args = p.parse_args()
    report = build(read_json(args))
    emit(args, report, render(report))
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(run(main))
