#!/usr/bin/env python3
"""Feature Matrix Builder.

Build a feature comparison matrix and per-category coverage from the
analyst's own data. A cell the input does not state is reported as
unspecified (not scored as missing); an unrecognised coverage word is a
finding, not a silent zero.

Input JSON:
  {"products": [{"name": "A", "features": {"Category": {"Feature": "full"}}}],
   "categories": [{"name": "Category", "features": [{"name": "Feature"}]}]}

Coverage scale (internal heuristic, not an industry standard):
  full=5 partial=3 basic=2 planned=1 missing=0

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

COVERAGE = {"full": 5, "partial": 3, "basic": 2, "planned": 1, "missing": 0}


class InputError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        print(f"ERROR: {message}", file=sys.stderr)
        sys.exit(2)


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON ({e})")


def build(data):
    if not isinstance(data, dict):
        raise InputError("top level must be an object with \"products\" and \"categories\"")
    products, cats = data.get("products"), data.get("categories")
    if not isinstance(products, list) or not products:
        raise InputError("\"products\" must be a non-empty list")
    if not isinstance(cats, list) or not cats:
        raise InputError("\"categories\" must be a non-empty list")
    names = []
    for i, p in enumerate(products):
        if not isinstance(p, dict) or not str(p.get("name", "")).strip():
            raise InputError(f"products[{i}] needs a non-empty \"name\"")
        n = str(p["name"]).strip()
        if n in names:
            raise InputError(f"duplicate product name '{n}'")
        names.append(n)
    findings = []
    matrix = []
    totals = {n: [0, 0, 0] for n in names}  # score, max, unspecified
    cat_scores = {n: {} for n in names}
    n_features = 0
    for ci, cat in enumerate(cats):
        if not isinstance(cat, dict) or not str(cat.get("name", "")).strip() or not isinstance(cat.get("features"), list):
            raise InputError(f"categories[{ci}] needs \"name\" and a \"features\" list")
        cname = str(cat["name"]).strip()
        rows = []
        for fi, feat in enumerate(cat["features"]):
            if not isinstance(feat, dict) or not str(feat.get("name", "")).strip():
                raise InputError(f"categories[{ci}].features[{fi}] needs a non-empty \"name\"")
            fname = str(feat["name"]).strip()
            n_features += 1
            row = {"feature": fname, "category": cname, "cells": {}}
            for pi, p in enumerate(products):
                pn = names[pi]
                pf = p.get("features")
                val = pf.get(cname, {}).get(fname) if isinstance(pf, dict) and isinstance(pf.get(cname), dict) else None
                if val is None:
                    row["cells"][pn] = {"coverage": "unspecified", "score": None}
                    totals[pn][2] += 1
                    findings.append({
                        "rule": "unspecified-cell", "product": pn, "where": f"{cname} / {fname}",
                        "quote": f"{pn} has no entry for \"{fname}\"",
                        "fix": f"Set features[\"{cname}\"][\"{fname}\"] for {pn} to one of: {', '.join(COVERAGE)}."})
                    continue
                cov = str(val).strip().lower()
                if cov not in COVERAGE:
                    row["cells"][pn] = {"coverage": "invalid", "score": None}
                    totals[pn][2] += 1
                    findings.append({
                        "rule": "unknown-coverage", "product": pn, "where": f"{cname} / {fname}",
                        "quote": f"{pn}: \"{val}\"",
                        "fix": f"Replace \"{val}\" with one of: {', '.join(COVERAGE)}."})
                    continue
                row["cells"][pn] = {"coverage": cov, "score": COVERAGE[cov]}
                totals[pn][0] += COVERAGE[cov]
                totals[pn][1] += 5
            rows.append(row)
        matrix.append({"category": cname, "features": rows})
        for pn in names:
            sc = [r["cells"][pn]["score"] for r in rows if r["cells"][pn]["score"] is not None]
            cat_scores[pn][cname] = {
                "score": sum(sc), "max": 5 * len(sc), "specified": len(sc), "of": len(rows),
                "percentage": round(sum(sc) / (5 * len(sc)) * 100, 1) if sc else None}
    if n_features == 0:
        raise InputError("no features listed in any category")
    overall = {}
    for pn in names:
        s, m, u = totals[pn]
        overall[pn] = {"score": s, "max": m, "unspecified": u,
                       "coverage_pct": round(s / m * 100, 1) if m else None}
    diff = {n: [] for n in names}
    gaps = {n: [] for n in names}
    for cd in matrix:
        for r in cd["features"]:
            cv = {n: r["cells"][n]["coverage"] for n in names}
            full = [n for n in names if cv[n] == "full"]
            if len(full) == 1 and len(names) > 1:
                diff[full[0]].append(f"{r['category']}: {r['feature']}")
            for n in names:
                if cv[n] == "missing" and any(cv[o] in ("full", "partial") for o in names if o != n):
                    gaps[n].append(f"{r['category']}: {r['feature']}")
    actions = []
    for n in names:
        if gaps[n]:
            actions.append((len(gaps[n]), f"{n}: {len(gaps[n])} feature(s) missing that a rival offers; start with {gaps[n][0]}."))
    actions.sort(key=lambda a: -a[0])
    return {"products": names, "features_read": n_features, "matrix": matrix,
            "category_scores": cat_scores, "overall": overall,
            "differentiators": diff, "gaps": gaps, "findings": findings,
            "next_actions": [a[1] for a in actions[:3]],
            "scale_note": "coverage points full=5 partial=3 basic=2 planned=1 missing=0 are an internal heuristic"}


def render_text(r):
    names = r["products"]
    L = ["FEATURE COMPARISON MATRIX",
         f"Read: {len(names)} products, {r['features_read']} features ({r['scale_note']})", ""]
    L.append("Coverage of specified cells:")
    for n in names:
        o = r["overall"][n]
        pct = f"{o['coverage_pct']:.1f}%" if o["coverage_pct"] is not None else "n/a"
        L.append(f"  {n:<24} {o['score']}/{o['max']}  {pct}  ({o['unspecified']} unspecified)")
    for cd in r["matrix"]:
        L.append(f"\n{cd['category']}")
        L.append("  " + f"{'Feature':<28}" + "".join(f"{n[:12]:>13}" for n in names))
        for row in cd["features"]:
            L.append("  " + f"{row['feature'][:27]:<28}" + "".join(f"{row['cells'][n]['coverage']:>13}" for n in names))
    L.append("\nDifferentiators (only one product has full):")
    any_d = False
    for n in names:
        for d in r["differentiators"][n][:5]:
            L.append(f"  + {n}: {d}")
            any_d = True
    if not any_d:
        L.append("  none")
    L.append("\nGaps (missing where a rival has full/partial):")
    any_g = False
    for n in names:
        for g in r["gaps"][n][:5]:
            L.append(f"  - {n}: {g}")
            any_g = True
    if not any_g:
        L.append("  none")
    if r["findings"]:
        L.append("\nFindings:")
        for f in r["findings"][:20]:
            L.append(f"  [{f['rule']}] {f['where']}: {f['quote']}")
            L.append(f"      Fix: {f['fix']}")
        if len(r["findings"]) > 20:
            L.append(f"  ... {len(r['findings']) - 20} more (use --format json)")
    if r["next_actions"]:
        L.append("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"  {i}. {a}")
    n = len(r["findings"])
    L.append("")
    L.append(f"FIX {n} issue{'s' if n != 1 else ''}" if n else "PASS: every cell is specified and recognised")
    return "\n".join(L)


def main():
    p = _Parser(description="Build a feature comparison matrix from your own feature data.")
    p.add_argument("input", help="JSON file with products and categories")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        result = build(load_json(a.input))
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if (a.json or a.format == "json") else render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
