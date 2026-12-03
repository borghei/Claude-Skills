#!/usr/bin/env python3
"""Competitive Landscape Mapper - compare your product with competitors.

Reads a JSON file with "our_product" and "competitors" (name, category,
target_audience, features, starting_price, currency, pricing_model, tier,
strengths, weaknesses, tagline, key_differentiator) and reports feature gaps,
unique features, price position and missing data. Feature names are compared
as exact lowercase strings, so use the same wording across players.

Usage:
    python3 competitive_landscape_mapper.py competitors.json
    python3 competitive_landscape_mapper.py competitors.json --format json
    python3 competitive_landscape_mapper.py --demo      # labelled DEMO DATA

Exit codes: 0 no gaps or missing data, 1 findings (features competitors have
that you lack, or data missing), 2 unusable input.
"""

import argparse
import json
import sys

TIERS = ("direct", "adjacent", "status_quo")
DEMO = {
    "our_product": {"name": "OurProduct", "category": "analytics platform", "target_audience": "product managers",
                    "features": ["funnel analysis", "cohort analysis", "custom events", "api access"],
                    "starting_price": 99, "currency": "USD", "pricing_model": "per_seat"},
    "competitors": [
        {"name": "CompetitorA", "tier": "direct", "category": "product analytics", "target_audience": "product teams",
         "features": ["funnel analysis", "cohort analysis", "experimentation"], "starting_price": 0,
         "currency": "USD", "pricing_model": "usage"},
        {"name": "Spreadsheets", "tier": "status_quo", "features": ["charts"]},
    ],
}


class InputError(Exception):
    pass


def norm(feats):
    return {str(f).strip().lower() for f in feats if str(f).strip()}


def analyze(data):
    if not isinstance(data, dict):
        raise InputError("expected a JSON object with our_product and competitors")
    us, comps = data.get("our_product"), data.get("competitors")
    if not isinstance(us, dict) or not us.get("name"):
        raise InputError("our_product must be an object with a name")
    if not isinstance(comps, list) or not comps or not all(isinstance(c, dict) and c.get("name") for c in comps):
        raise InputError("competitors must be a non-empty list of objects that each have a name")
    for p in [us] + comps:
        if not isinstance(p.get("features", []), list):
            raise InputError(f"features of {p['name']} must be a list")
    findings, missing = [], []
    ours = norm(us.get("features", []))
    if not ours:
        missing.append({"player": us["name"], "field": "features", "fix": f"List the features of {us['name']}; gaps cannot be computed without them."})
    gaps, tiers = [], {t: [] for t in TIERS}
    for c in comps:
        t = c.get("tier", "direct")
        if t not in TIERS:
            raise InputError(f"competitor {c['name']}: tier \"{t}\" must be one of {', '.join(TIERS)}")
        tiers[t].append(c["name"])
        f = norm(c.get("features", []))
        if not f:
            missing.append({"player": c["name"], "field": "features", "fix": f"List the features of {c['name']} (from its pricing or docs page)."})
        theirs_only = sorted(f - ours) if ours else []
        if theirs_only:
            gaps.append({"competitor": c["name"], "tier": t, "features_they_have": theirs_only})
        if c.get("starting_price") is None:
            missing.append({"player": c["name"], "field": "starting_price", "fix": f"Add starting_price for {c['name']} from its public pricing page, or confirm it is quote-only."})
    for g in gaps:
        findings.append({"rule": "feature gap", "competitor": g["competitor"],
                         "problem": f"{g['competitor']} offers {', '.join(g['features_they_have'])}; {us['name']} does not",
                         "fix": f"Either build/ship one of these, or add a messaging line explaining why {us['name']} skips them, aimed at buyers comparing against {g['competitor']}."})
    for m in missing:
        findings.append({"rule": "missing data", "competitor": m["player"], "problem": f"{m['player']}: no {m['field']}", "fix": m["fix"]})
    everyone = {p["name"]: norm(p.get("features", [])) for p in [us] + comps}
    unique = {n: sorted(f - set().union(*(v for k, v in everyone.items() if k != n))) for n, f in everyone.items()}
    cur = {str(p.get("currency", "unspecified")) for p in [us] + comps if p.get("starting_price") is not None}
    pricing = sorted(({"name": p["name"], "starting_price": p["starting_price"], "currency": p.get("currency", "unspecified"),
                       "pricing_model": p.get("pricing_model", "unknown")}
                      for p in [us] + comps if isinstance(p.get("starting_price"), (int, float))), key=lambda x: x["starting_price"])
    cats = sorted({str(p["category"]) for p in [us] + comps if p.get("category")})
    notes = []
    if len(cur) > 1:
        notes.append(f"Prices use mixed currencies ({', '.join(sorted(cur))}); do not compare them directly.")
    if unique.get(us["name"]):
        notes.append(f"{us['name']} is the only player with: {', '.join(unique[us['name']])}. Lead positioning with this.")
    actions = [f["fix"] for f in findings[:3]]
    return {"players": 1 + len(comps), "our_features": len(ours), "categories": cats, "tiers": tiers,
            "pricing": pricing, "feature_gaps": gaps, "unique_features": unique, "notes": notes,
            "findings": findings, "next_actions": actions,
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issues"}


def render(r, demo):
    L = (["DEMO DATA - not your market", ""] if demo else [])
    L.append(f"Read {r['players']} players ({r['our_features']} of our features); categories: {', '.join(r['categories']) or 'none given'}")
    for t, names in r["tiers"].items():
        if names:
            L.append(f"  {t}: {', '.join(names)}")
    if r["pricing"]:
        L += ["", "Starting prices (cheapest first):"] + [f"  {p['name']}: {p['starting_price']} {p['currency']} ({p['pricing_model']})" for p in r["pricing"]]
    for n in r["notes"]:
        L.append(f"Note: {n}")
    if r["findings"]:
        L += ["", "Findings:"]
        for f in r["findings"]:
            L += [f"- [{f['rule']}] {f['problem']}", f"  Fix: {f['fix']}"]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Map feature gaps, unique features and pricing between your product and competitors")
    ap.add_argument("input", nargs="?", help="JSON file with our_product and competitors")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    ap.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    a = ap.parse_args(argv)
    try:
        if a.demo:
            data = DEMO
        elif a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError) as e:
                raise InputError(f"cannot read {a.input}: {e}")
            if not text.strip():
                raise InputError(f"{a.input} is empty")
            try:
                data = json.loads(text)
            except ValueError as e:
                raise InputError(f"{a.input} is not valid JSON: {e}")
        else:
            raise InputError("need a competitors JSON file (or --demo)")
        rep = analyze(data)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rep["demo"] = a.demo
    print(json.dumps(rep, indent=2) if (a.format == "json" or a.json_alias) else render(rep, a.demo))
    return 0 if not rep["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
