#!/usr/bin/env python3
"""Brand Architecture Analyzer - check a brand portfolio's naming against its audiences.

For each brand the tool measures audience overlap with the rest of the portfolio
(Jaccard similarity of the audience lists you supply), derives the architecture
role that overlap supports, and compares it with how the brand is named today.
A mismatch is a finding with a rewritten name. The portfolio-level model is the
role most brands support; mixed roles mean Hybrid. Thresholds are internal
heuristics, not external benchmarks, and there is no numeric score.

Input shape:
    {"parent_brand": "TechCorp",
     "brands": [{"name": "TechCorp Cloud", "category": "infrastructure",
                 "audiences": ["developers", "devops"]}, ...]}

Usage:
    python brand_architecture_analyzer.py portfolio.json [--format text|json]
    python brand_architecture_analyzer.py --demo

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

HIGH_OVERLAP = 0.6   # heuristic: audiences this alike support one master brand
LOW_OVERLAP = 0.2    # heuristic: audiences this different support independent brands

MODELS = {
    "branded_house": "Branded House: one master brand over every product (e.g. Google).",
    "endorsed": "Endorsed: own brand name with a visible parent line (e.g. Courtyard by Marriott).",
    "house_of_brands": "House of Brands: independent brands, parent not visible (e.g. Tide under P&G).",
    "hybrid": "Hybrid: different roles for different brands, governed by explicit rules (e.g. Amazon).",
}


class InputError(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError(f"invalid JSON in {path}: {e}")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}")


def validate(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    parent = data.get("parent_brand")
    if not isinstance(parent, str) or not parent.strip():
        raise InputError('"parent_brand" is required (the master brand name)')
    raw = data.get("brands")
    if not isinstance(raw, list) or len(raw) < 2:
        raise InputError('"brands" must list at least 2 brands')
    brands, names = [], set()
    for i, b in enumerate(raw):
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"].strip():
            raise InputError(f"brands[{i}] needs a name")
        aud = b.get("audiences")
        if not isinstance(aud, list) or not aud or not all(isinstance(x, str) and x.strip() for x in aud):
            raise InputError(f"brands[{i}] ({b['name']}) needs a non-empty list of audience strings")
        if b["name"] in names:
            raise InputError(f"duplicate brand name: {b['name']}")
        names.add(b["name"])
        brands.append({"name": b["name"], "category": str(b.get("category", "")).strip() or None,
                       "audiences": {x.strip().lower() for x in aud}})
    return parent.strip(), brands


def jaccard(a, b):
    return len(a & b) / len(a | b)


def current_style(name, parent):
    n, p = name.lower(), parent.lower()
    if n.startswith(p):
        return "branded_house"
    if f" by {p}" in n or f"a {p}" in n:
        return "endorsed"
    return "independent"


def strip_parent(name, parent):
    n = name
    if n.lower().startswith(parent.lower()):
        n = n[len(parent):].strip(" -:")
    return n or name


def analyze(data):
    parent, brands = validate(data)
    per, findings = [], []
    for b in brands:
        others = [o for o in brands if o is not b]
        ov = sum(jaccard(b["audiences"], o["audiences"]) for o in others) / len(others)
        role = "branded_house" if ov > HIGH_OVERLAP else ("independent" if ov < LOW_OVERLAP else "endorsed")
        cur = current_style(b["name"], parent)
        row = {"brand": b["name"], "category": b["category"], "audience_overlap": round(ov, 2),
               "supported_role": role, "current_naming": cur}
        per.append(row)
        if role == cur:
            continue
        core = strip_parent(b["name"], parent)
        target = {"branded_house": f"{parent} {core}", "endorsed": f"{core} by {parent}", "independent": core}[role]
        why = {"branded_house": f"shares most of its audience with the rest of the portfolio, so it should carry the {parent} name",
               "endorsed": f"overlaps the portfolio only partly, so it needs its own name with a visible {parent} endorsement",
               "independent": f"serves an audience almost unrelated to the others, so the {parent} name adds nothing and risks diluting it"}[role]
        findings.append({
            "rule": "naming_mismatch",
            "quote": f'"{b["name"]}" is named as {cur.replace("_", " ")} but audience overlap is {ov:.0%}',
            "threshold": f"overlap above {HIGH_OVERLAP:.0%} = branded house, below {LOW_OVERLAP:.0%} = independent, between = endorsed (internal heuristic)",
            "fix": f'Rename "{b["name"]}" to "{target}": it {why}.'})
    roles = {r["supported_role"] for r in per}
    if len(roles) == 1:
        rec = {"branded_house": "branded_house", "endorsed": "endorsed", "independent": "house_of_brands"}[roles.pop()]
    else:
        rec = "hybrid"
    cats = sorted({b["category"] for b in brands if b["category"]})
    auds = set().union(*(b["audiences"] for b in brands))
    if rec == "hybrid" and len(brands) >= 2:
        counts = {}
        for r in per:
            counts[r["supported_role"]] = counts.get(r["supported_role"], 0) + 1
        findings.append({
            "rule": "mixed_portfolio",
            "quote": "roles supported: " + ", ".join(f"{k} x{v}" for k, v in sorted(counts.items())),
            "threshold": "brands supporting different roles cannot share one rule",
            "fix": "Write a one-page naming rule (when a brand gets the parent name, an endorsement, or none) "
                   "and apply it to every new brand and acquisition."})
    return {
        "read": {"brands": len(brands), "parent_brand": parent, "categories": cats, "unique_audiences": len(auds),
                 "categories_missing": sum(1 for b in brands if not b["category"])},
        "recommended_model": rec, "model_note": MODELS[rec],
        "brands": per, "findings": findings,
    }


def next_actions(res):
    acts = []
    for f in sorted(res["findings"], key=lambda f: f["rule"] != "mixed_portfolio"):
        if f["fix"] not in acts:
            acts.append(f["fix"])
    return acts[:3]


def render_text(res):
    r = res["read"]
    L = [f"BRAND ARCHITECTURE: {r['parent_brand']} ({r['brands']} brands, {r['unique_audiences']} distinct audiences)",
         f"Model the audiences support: {res['model_note']}", ""]
    for b in res["brands"]:
        L.append(f"  {b['brand']:<28} overlap {b['audience_overlap']:>4.0%}  supports {b['supported_role']:<14} named {b['current_naming']}")
    L.append("")
    for i, f in enumerate(res["findings"], 1):
        L += [f"{i}. [{f['rule']}] {f['quote']}", f"   rule: {f['threshold']}", f"   fix:  {f['fix']}"]
    acts = next_actions(res)
    if acts:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    n = len(res["findings"])
    L += ["", f"FIX {n} issue{'s' if n != 1 else ''}" if n else "PASS: naming matches audience overlap"]
    return "\n".join(L)


def demo():
    return {"parent_brand": "TechCorp", "brands": [
        {"name": "TechCorp Analytics", "category": "analytics", "audiences": ["data_teams", "product_managers", "executives"]},
        {"name": "TechCorp Cloud", "category": "infrastructure", "audiences": ["developers", "devops", "ctos"]},
        {"name": "DataViz Pro", "category": "visualization", "audiences": ["data_teams", "analysts", "executives"]},
        {"name": "QuickDeploy", "category": "devtools", "audiences": ["developers", "devops"]}]}


def main(argv=None):
    p = argparse.ArgumentParser(description="Compare brand naming with audience overlap and recommend an architecture model.")
    p.add_argument("input", nargs="?", help="JSON file with parent_brand and brands")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA (labelled)")
    a = p.parse_args(argv)
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            data = demo()
        elif path:
            data = load(path)
        else:
            raise InputError("no input file given (pass a JSON file or --demo)")
        res = analyze(data)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    res["verdict"] = f"FIX {len(res['findings'])} issues" if code else "PASS"
    res["next_actions"] = next_actions(res)
    if a.demo:
        res["demo"] = True
    if fmt == "json":
        print(json.dumps(res, indent=2))
    else:
        if a.demo:
            print("DEMO DATA (not your portfolio)")
        print(render_text(res))
    return code


if __name__ == "__main__":
    sys.exit(main())
