#!/usr/bin/env python3
"""Competitive Matrix Builder - feature matrix, differentiators, vulnerabilities, battlecard.

Reads a JSON file naming our product, the competitors and categories of features
scored full/partial/limited/none (or 3/2/1/0). A missing or unreadable score is
reported as unscored and left out of the maths; it is never counted as "none".

Exit codes: 0 no material vulnerability and every cell scored, 1 findings,
2 unusable input.

Usage:
    python3 competitive_matrix_builder.py competitive_data.json
    python3 competitive_matrix_builder.py competitive_data.json --format json
"""

import argparse
import json
import sys
from typing import Any, Optional

from se_common import block, load_json_object, top3

FEATURE_SCORES: dict[str, int] = {"full": 3, "partial": 2, "limited": 1, "none": 0}
FEATURE_LABELS: dict[int, str] = {3: "Full", 2: "Partial", 1: "Limited", 0: "None"}
MATERIAL_GAP = 2  # internal heuristic: trailing by 2+ levels is a material vulnerability


def safe_divide(n: float, d: float, default: float = 0.0) -> float:
    return default if d == 0 else n / d


def normalize_score(v: Any) -> Optional[int]:
    """Return 0-3, or None when the value is not a valid score."""
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        return FEATURE_SCORES.get(v.strip().lower())
    if isinstance(v, int) and 0 <= v <= 3:
        return v
    return None


def load_competitive_data(path: str) -> dict[str, Any]:
    d = load_json_object(path)
    ours = d.get("our_product")
    if not isinstance(ours, str) or not ours.strip():
        block("'our_product' must be a non-empty string")
    comps = d.get("competitors")
    if (not isinstance(comps, list) or not comps
            or not all(isinstance(c, str) and c.strip() for c in comps)):
        block("'competitors' must be a non-empty array of names")
    if ours in comps or len(set(comps)) != len(comps):
        block("product names must be unique ('our_product' repeated among competitors, or duplicates)")
    cats = d.get("categories")
    if not isinstance(cats, list) or not cats:
        block("'categories' must be a non-empty array")
    n = 0
    for c in cats:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str):
            block("every category needs a 'name'")
        w = c.get("weight", 1.0)
        if isinstance(w, bool) or not isinstance(w, (int, float)) or w <= 0:
            block(f"category {c['name']!r}: weight must be a positive number, got {w!r}")
        feats = c.get("features")
        if not isinstance(feats, list) or not feats:
            block(f"category {c['name']!r} needs a non-empty 'features' array")
        for f in feats:
            if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not isinstance(f.get("scores"), dict):
                block(f"category {c['name']!r}: every feature needs 'name' and a 'scores' object")
            n += 1
    return d


def build_comparison_matrix(data: dict[str, Any]) -> dict[str, Any]:
    ours = data["our_product"]
    comps = data["competitors"]
    products = [ours] + comps
    matrix, summaries, unscored = [], {}, []
    for cat in data["categories"]:
        cname, weight = cat["name"], cat.get("weight", 1.0)
        per: dict[str, list[int]] = {p: [] for p in products}
        for feat in cat["features"]:
            scores: dict[str, Optional[int]] = {}
            for p in products:
                raw = feat["scores"].get(p)
                s = normalize_score(raw)
                scores[p] = s
                if s is None:
                    unscored.append({"category": cname, "feature": feat["name"], "product": p,
                                     "value": "missing" if p not in feat["scores"] else repr(raw)})
                else:
                    per[p].append(s)
            known = {p: s for p, s in scores.items() if s is not None}
            ours_s = scores[ours]
            comparable = ours_s is not None and len(known) >= 2
            mx = max(known.values()) if known else None
            leaders = [p for p, s in known.items() if s == mx] if known else []
            matrix.append({
                "category": cname, "feature": feat["name"], "scores": scores, "leaders": leaders,
                "our_score": ours_s, "max_score": mx,
                "we_lead": comparable and leaders == [ours],
                "we_trail": comparable and ours_s < mx,
            })
        summaries[cname] = {"weight": weight, "feature_count": len(cat["features"]), "product_scores": {
            p: {"total_score": sum(v), "max_possible": len(v) * 3, "scored": len(v),
                "percentage": round(safe_divide(sum(v), len(v) * 3) * 100, 1) if v else None}
            for p, v in per.items()}}
    return {"our_product": ours, "competitors": comps, "all_products": products, "matrix": matrix,
            "category_summaries": summaries, "unscored": unscored}


def compute_competitive_scores(cmp: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out = {}
    for p in cmp["all_products"]:
        wt = wm = ut = um = 0.0
        for cd in cmp["category_summaries"].values():
            ps = cd["product_scores"][p]
            wt += ps["total_score"] * cd["weight"]
            wm += ps["max_possible"] * cd["weight"]
            ut += ps["total_score"]
            um += ps["max_possible"]
        out[p] = {"weighted_score": round(safe_divide(wt, wm) * 100, 1) if wm else None,
                  "unweighted_score": round(safe_divide(ut, um) * 100, 1) if um else None,
                  "cells_scored": int(um // 3)}
    return out


def identify_differentiators(cmp: dict[str, Any]) -> list[dict[str, Any]]:
    res = []
    for e in cmp["matrix"]:
        if e["we_lead"] and e["our_score"] >= 2:
            best = max(e["scores"][c] for c in cmp["competitors"] if e["scores"][c] is not None)
            res.append({"feature": e["feature"], "category": e["category"], "our_score": e["our_score"],
                        "our_label": FEATURE_LABELS[e["our_score"]], "best_competitor_score": best,
                        "gap": e["our_score"] - best})
    res.sort(key=lambda d: d["gap"], reverse=True)
    return res


def identify_vulnerabilities(cmp: dict[str, Any]) -> list[dict[str, Any]]:
    res = []
    for e in cmp["matrix"]:
        if e["we_trail"]:
            lead = {p: e["scores"][p] for p in cmp["competitors"] if e["scores"][p] == e["max_score"]}
            gap = e["max_score"] - e["our_score"]
            names = ", ".join(lead)
            if e["our_score"] == 0:
                fix = (f"Do not demo '{e['feature']}'. If the buyer requires it, answer 'not supported today' "
                       f"and name the workaround or roadmap date before {names} raises it.")
            else:
                fix = (f"Prepare a one-line honest answer for '{e['feature']}': what {ours_label(e)} covers, "
                       f"what it does not, versus {names} at {FEATURE_LABELS[e['max_score']]}. Bring evidence of the covered part.")
            res.append({"feature": e["feature"], "category": e["category"], "our_score": e["our_score"],
                        "our_label": FEATURE_LABELS[e["our_score"]], "leading_competitors": lead, "gap": gap,
                        "material": gap >= MATERIAL_GAP,
                        "rule": f"we score {FEATURE_LABELS[e['our_score']]}, a competitor scores "
                                f"{FEATURE_LABELS[e['max_score']]} (gap {gap}; material at {MATERIAL_GAP}+, internal heuristic)",
                        "fix": fix})
    res.sort(key=lambda v: v["gap"], reverse=True)
    return res


def ours_label(e: dict[str, Any]) -> str:
    return f"our {FEATURE_LABELS[e['our_score']].lower()} support"


def generate_win_themes(diffs: list[dict[str, Any]], scores: dict[str, dict[str, Any]], ours: str) -> list[str]:
    themes = []
    cats = []
    for d in diffs:
        if d["category"] not in cats:
            cats.append(d["category"])
    for c in cats[:3]:
        names = [d["feature"] for d in diffs if d["category"] == c][:3]
        themes.append(f"Lead in {c}: {', '.join(names)} (self-scored; back each with a demo or reference)")
    mine = scores[ours]["weighted_score"]
    rivals = [(p, s["weighted_score"]) for p, s in scores.items() if p != ours and s["weighted_score"] is not None]
    if mine is not None and rivals:
        name, best = max(rivals, key=lambda x: x[1])
        if mine > best:
            themes.append(f"Highest weighted score on this feature set: {mine:.1f}% vs {name} {best:.1f}% (self-scored)")
    return themes


def battlecard(cmp: dict[str, Any], diffs: list[dict[str, Any]], vulns: list[dict[str, Any]]) -> str:
    L = [f"## Battlecard: {cmp['our_product']} vs {', '.join(cmp['competitors'])}", "", "### Where we win"]
    L += [f"- {d['feature']} ({d['category']}): {d['our_label']} vs best competitor "
          f"{FEATURE_LABELS[d['best_competitor_score']]}" for d in diffs] or ["- none on this data"]
    L += ["", "### Where we are exposed"]
    L += [f"- {v['feature']} ({v['category']}): {v['our_label']} vs "
          + ", ".join(f"{p} {FEATURE_LABELS[s]}" for p, s in v["leading_competitors"].items())
          + f". {v['fix']}" for v in vulns] or ["- none on this data"]
    return "\n".join(L)


def analyze_competitive(data: dict[str, Any]) -> dict[str, Any]:
    cmp = build_comparison_matrix(data)
    scores = compute_competitive_scores(cmp)
    if all(s["weighted_score"] is None for s in scores.values()):
        block("no feature cell holds a valid score (use full/partial/limited/none or 3/2/1/0)")
    diffs = identify_differentiators(cmp)
    vulns = identify_vulnerabilities(cmp)
    themes = generate_win_themes(diffs, scores, cmp["our_product"])
    findings = []
    for u in cmp["unscored"]:
        findings.append({"rule": "unscored cell", "quote": f"{u['category']} / {u['feature']} / {u['product']}: {u['value']}",
                         "severity": "high",
                         "fix": f"Set a score (full|partial|limited|none) for {u['product']} on '{u['feature']}'; excluded until then."})
    for v in vulns:
        if v["material"]:
            findings.append({"rule": v["rule"], "quote": f"{v['feature']} [{v['category']}]",
                             "severity": "high", "fix": v["fix"]})
    actions = []
    mat = [v["feature"] for v in vulns if v["material"]]
    if mat:
        actions.append("Prepare counter-positioning for: " + ", ".join(mat[:4]))
    if cmp["unscored"]:
        actions.append(f"Fill the {len(cmp['unscored'])} unscored cell(s); scores that are guessed are worse than blank.")
    if not diffs:
        actions.append("Find at least one feature where we lead before building a pitch; none found on this data.")
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
        "analysis_info": {"our_product": cmp["our_product"], "competitors": cmp["competitors"],
                          "total_features": len(cmp["matrix"]), "total_categories": len(cmp["category_summaries"]),
                          "unscored_cells": len(cmp["unscored"]),
                          "note": "scores are the user's own assessment; the tool does not verify them"},
        "competitive_scores": scores, "category_breakdown": cmp["category_summaries"],
        "comparison_matrix": cmp["matrix"], "differentiators": diffs, "vulnerabilities": vulns,
        "win_themes": themes, "findings": findings, "next_actions": top3(actions),
        "battlecard_markdown": battlecard(cmp, diffs, vulns),
    }


def _lab(s: Optional[int]) -> str:
    return "?" if s is None else FEATURE_LABELS[s]


def format_text(res: dict[str, Any]) -> str:
    info = res["analysis_info"]
    prods = [info["our_product"]] + info["competitors"]
    L = [f"{res['verdict']}: {info['total_features']} features, {info['unscored_cells']} unscored cell(s), "
         f"{sum(1 for v in res['vulnerabilities'] if v['material'])} material vulnerabilit(ies)", "",
         "# Competitive matrix", f"- Ours: {info['our_product']}", f"- Competitors: {', '.join(info['competitors'])}",
         f"- Note: {info['note']}", "", "## Scores"]
    L.append(f"{'Product':<26}{'Weighted':>9}{'Plain':>8}{'Cells':>7}")
    for p, s in sorted(res["competitive_scores"].items(), key=lambda x: -(x[1]["weighted_score"] or -1)):
        w = "n/a" if s["weighted_score"] is None else f"{s['weighted_score']:.1f}%"
        u = "n/a" if s["unweighted_score"] is None else f"{s['unweighted_score']:.1f}%"
        L.append(f"{p[:25]:<26}{w:>9}{u:>8}{s['cells_scored']:>7}{'  <- us' if p == info['our_product'] else ''}")
    L += ["", "## Matrix (* we lead, ! we trail)", f"{'Feature':<30}" + "".join(f"{p[:10]:>11}" for p in prods)]
    cur = ""
    for e in res["comparison_matrix"]:
        if e["category"] != cur:
            cur = e["category"]
            L.append(f"[{cur}] weight {res['category_breakdown'][cur]['weight']}x")
        mark = " *" if e["we_lead"] else (" !" if e["we_trail"] else "")
        L.append(f"  {e['feature'][:28]:<28}" + "".join(f"{_lab(e['scores'][p]):>11}" for p in prods) + mark)
    if res["findings"]:
        L += ["", "## Findings"]
        for i, f in enumerate(res["findings"], 1):
            L += [f"{i}. [{f['severity']}] {f['quote']}", f"   Rule: {f['rule']}", f"   Fix: {f['fix']}"]
    if res["win_themes"]:
        L += ["", "## Win themes"] + [f"{i}. {t}" for i, t in enumerate(res["win_themes"], 1)]
    if res["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", res["battlecard_markdown"]]
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(
        description="Build a competitive feature matrix, differentiators, vulnerabilities and a battlecard.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=("Scores: full 3, partial 2, limited 1, none 0 (labels or integers).\n"
                "A missing or invalid score is reported as unscored, not counted as none.\n"
                "Exit codes: 0 clean, 1 findings, 2 unusable input.\n"
                "Example: python3 competitive_matrix_builder.py assets/sample_competitive_data.json"))
    p.add_argument("input", nargs="?", help="JSON file with our_product, competitors, categories")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text", dest="fmt")
    p.add_argument("--json", action="store_const", const="json", dest="fmt", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        block("no input file given (see --help)")
    res = analyze_competitive(load_competitive_data(path))
    print(json.dumps(res, indent=2) if a.fmt == "json" else format_text(res))
    sys.exit(0 if res["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
