#!/usr/bin/env python3
"""Comparison Page Planner

Turns your competitor list into a prioritised page plan (3 formats per
competitor: singular alternative, plural alternatives, you-vs-competitor)
with URL slugs and keywords. Priority comes only from fields you supply
(deal_frequency, threat_level, estimated_search_volume); missing fields are
reported as missing, never defaulted. The weights are an internal heuristic.

Exit codes: 0 = plan produced, 2 = unusable input.

Usage:
    python comparison_page_planner.py competitors.json --brand "Acme"
    python comparison_page_planner.py competitors.json --brand "Acme" --format json
"""
import argparse
import json
import re
import sys

FORMATS = [
    ("singular_alternative", "/alternatives/{c}", "{C} alternative", "switch"),
    ("plural_alternatives", "/alternatives/{c}-alternatives", "{C} alternatives", "research"),
    ("vs_page", "/vs/{c}", "{B} vs {C}", "compare"),
]
THREAT_POINTS = {"critical": 20, "high": 15, "medium": 8, "low": 2}  # heuristic weights
PHASE_SIZE = 3  # heuristic: three competitors per phase, four weeks each


def slugify(text):
    text = re.sub(r"[^\w\s-]", "", text.lower().strip())
    return re.sub(r"[-\s]+", "-", text).strip("-")


def plan(data, brand):
    comps = data.get("competitors") if isinstance(data, dict) else None
    if not isinstance(comps, list) or not comps:
        raise ValueError('expected {"competitors": [ {...}, ... ]} with at least one entry')
    rows, gaps = [], []
    for i, c in enumerate(comps):
        if not isinstance(c, dict) or not str(c.get("name", "")).strip():
            raise ValueError(f"competitors[{i}] has no 'name'")
        name = str(c["name"]).strip()
        if not slugify(name):
            raise ValueError(f"competitors[{i}] name {name!r} gives an empty URL slug")
        slug = slugify(name)
        df = c.get("deal_frequency")
        if df is not None and (isinstance(df, bool) or not isinstance(df, (int, float)) or df < 0):
            raise ValueError(f"{name}: deal_frequency must be a number >= 0")
        threat = c.get("threat_level")
        if threat is not None:
            threat = str(threat).lower()
            if threat not in THREAT_POINTS:
                raise ValueError(f"{name}: threat_level must be one of {sorted(THREAT_POINTS)}")
        sv = c.get("estimated_search_volume")
        if sv is not None and (not isinstance(sv, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in sv.values())):
            raise ValueError(f"{name}: estimated_search_volume must be an object of numbers, keyed by page format")
        score = (df or 0) * 3 + (THREAT_POINTS[threat] if threat else 0)
        pages = []
        for fmt, url, kw, intent in FORMATS:
            vol = (sv or {}).get(fmt)
            score += (vol or 0) / 100
            pages.append({"format": fmt, "url": url.format(c=slug), "primary_keyword": kw.format(C=name, B=brand),
                          "estimated_search_volume": vol, "intent": intent})
        missing = [k for k, v in (("deal_frequency", df), ("threat_level", threat), ("estimated_search_volume", sv)) if v is None]
        if missing:
            gaps.append(f"{name}: no {', '.join(missing)}")
        scored = len(missing) < 3
        rows.append({"competitor": name, "priority_score": round(score, 1) if scored else None, "deal_frequency": df,
                     "threat_level": threat, "missing_inputs": missing, "pages": pages})
    rows.sort(key=lambda r: (r["priority_score"] is None, -(r["priority_score"] or 0)))
    plan_rows = []
    for rank, r in enumerate(rows):
        phase = rank // PHASE_SIZE + 1
        r["phase"] = phase
        for pg in r["pages"]:
            plan_rows.append({"phase": phase, "competitor": r["competitor"], "format": pg["format"],
                              "url": pg["url"], "keyword": pg["primary_keyword"]})
    nxt = [f"Write the {rows[0]['competitor']} pages first (rank 1 of {len(rows)} by the heuristic score)."]
    if gaps:
        nxt.append("Fill the missing inputs listed under 'Data gaps' and re-run; rankings built on gaps are weak.")
    nxt.append("Add a hub page at /alternatives/ linking to every page in the plan.")
    return {"verdict": f"PLAN READY: {len(rows)} competitors, {len(plan_rows)} pages",
            "brand": brand, "heuristic": "score = 3*deal_frequency + threat points (critical 20, high 15, medium 8, low 2) + search volume/100; "
            f"{PHASE_SIZE} competitors per phase. Internal heuristic, not a forecast.",
            "competitors": rows, "execution_plan": plan_rows, "data_gaps": gaps, "next_actions": nxt[:3]}


def format_text(r):
    L = [r["verdict"], f"Read: {len(r['competitors'])} competitors for brand {r['brand']}", f"Scoring: {r['heuristic']}", ""]
    L.append("| Rank | Competitor | Score | Threat | Deals | Phase |")
    L.append("|---|---|---|---|---|---|")
    for i, c in enumerate(r["competitors"], 1):
        L.append(f"| {i} | {c['competitor']} | {'n/a' if c['priority_score'] is None else c['priority_score']} | {c['threat_level'] or 'missing'} | "
                 f"{'missing' if c['deal_frequency'] is None else c['deal_frequency']} | {c['phase']} |")
    L += ["", "| Phase | Competitor | Format | URL | Keyword |", "|---|---|---|---|---|"]
    for e in r["execution_plan"]:
        L.append(f"| {e['phase']} | {e['competitor']} | {e['format']} | {e['url']} | {e['keyword']} |")
    if r["data_gaps"]:
        L += ["", "Data gaps (reported as missing; a competitor with no inputs shows Score n/a and ranks last):"] + [f"  - {g}" for g in r["data_gaps"]]
    L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Generate a prioritised comparison page plan from competitor data.")
    ap.add_argument("input_file", nargs="?", help='JSON file: {"competitors": [{"name": ..., "deal_frequency": n, "threat_level": ..., "estimated_search_volume": {...}}]}')
    ap.add_argument("--input", dest="input_opt", help="same as the positional file")
    ap.add_argument("--brand", required=True, help="your brand name (used in '<brand> vs <competitor>' keywords)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input_file
    if not path:
        print("BLOCKED: no input file given", file=sys.stderr); return 2
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError) as e:
        print(f"BLOCKED: cannot read {path}: {e}", file=sys.stderr); return 2
    except json.JSONDecodeError as e:
        print(f"BLOCKED: invalid JSON in {path}: {e}", file=sys.stderr); return 2
    if not a.brand.strip():
        print("BLOCKED: --brand is empty", file=sys.stderr); return 2
    try:
        res = plan(data, a.brand.strip())
    except ValueError as e:
        print(f"BLOCKED: {e}", file=sys.stderr); return 2
    print(json.dumps(res, indent=2) if (a.format == "json" or a.json) else format_text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
