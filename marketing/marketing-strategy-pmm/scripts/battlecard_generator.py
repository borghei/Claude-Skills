#!/usr/bin/env python3
"""Battlecard Generator - build a sales battlecard from your competitor and product data.

Reads JSON ({"competitor": {...}, "our_product": {...}}), builds the card from what is
there, and flags sections that are missing or unsupported. Nothing is invented: a field
you did not supply is reported as missing, not filled with "Unknown" or template text.

Usage:
    python battlecard_generator.py data.json
    python battlecard_generator.py data.json --format json
    python battlecard_generator.py --demo            (labelled DEMO DATA)

Exit codes: 0 card is complete, 1 findings (gaps to fill), 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

PLACEHOLDER_MARKERS = ("[", "tbd", "todo", "lorem", "xxx")


class InputError(Exception):
    pass


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        return json.loads(raw)
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON ({e})")


def strs(d, key):
    v = d.get(key, [])
    if v in (None, ""):
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise InputError(f"'{key}' must be a list of strings")
    return [x.strip() for x in v if x.strip()]


def price(d, key, who):
    v = d.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise InputError(f"{who}.{key} must be a non-negative number, got {v!r}")
    return v


def build_card(data, as_of=None):
    if not isinstance(data, dict) or not data:
        raise InputError("input must be a non-empty JSON object")
    comp = data.get("competitor", data if "name" in data else None)
    if not isinstance(comp, dict) or not str(comp.get("name", "")).strip():
        raise InputError("missing competitor.name")
    ours = data.get("our_product") or {}
    if not isinstance(ours, dict):
        raise InputError("'our_product' must be an object")
    name = comp["name"].strip()
    our_name = str(ours.get("name", "")).strip()

    our_f, their_f = strs(ours, "features"), strs(comp, "features")
    ol, tl = {f.lower(): f for f in our_f}, {f.lower(): f for f in their_f}
    comparison = [{"feature": (ol.get(k) or tl.get(k)), "we_have": k in ol, "they_have": k in tl}
                  for k in sorted(set(ol) | set(tl))]
    advantages = [{"advantage": ol[k], "evidence": f"In the supplied feature lists {our_name or 'we'} offer {ol[k]}; {name} does not list it"}
                  for k in sorted(set(ol) - set(tl))]
    gaps = [tl[k] for k in sorted(set(tl) - set(ol))]
    weaknesses, strengths = strs(comp, "weaknesses"), strs(comp, "strengths")
    win, lose = strs(comp, "when_we_win"), strs(comp, "when_we_lose")

    objs_in = comp.get("common_objections", [])
    if not isinstance(objs_in, list):
        raise InputError("'common_objections' must be a list")
    objections = []
    for o in objs_in:
        if not isinstance(o, dict):
            raise InputError("each common_objections entry must be an object")
        objections.append({k: str(o.get(k, "")).strip() for k in ("objection", "response", "proof_point")})

    their_p, our_p = price(comp, "starting_price", "competitor"), price(ours, "starting_price", "our_product")
    price_pos = None
    if their_p is not None and our_p is not None:
        if our_p < their_p:
            price_pos = f"We start lower ({our_p:g} vs {their_p:g}, {100 * (their_p - our_p) / their_p:.0f}% below)"
        elif our_p > their_p:
            just = str(ours.get("value_justification", "")).strip()
            price_pos = f"We start higher ({our_p:g} vs {their_p:g}); justification: {just or 'NOT SUPPLIED'}"
        else:
            price_pos = f"Price parity at {our_p:g}; compete on fit"

    # Discovery questions built only from supplied data
    questions = strs(comp, "discovery_questions")
    if not questions:
        for adv in advantages[:2]:
            questions.append(f"How important is {adv['advantage']} in your evaluation?")
        for w in weaknesses[:2]:
            questions.append(f"How has {name} handled {w.lower()} for you or your peers?")

    landmines = [f"Ask about {w.lower()}: the supplied data lists it as a {name} weakness." for w in weaknesses]

    card = {
        "competitor": name, "our_product": our_name or None,
        "overview": {k: comp.get(src) for k, src in
                     (("founded", "founded"), ("funding", "funding"), ("size", "employees"), ("headquarters", "headquarters"), ("website", "website"))
                     if comp.get(src)},
        "positioning": {"their_claim": comp.get("tagline"), "their_category": comp.get("category"),
                        "their_target": comp.get("target_audience"), "reality": comp.get("positioning_reality")},
        "strengths": strengths, "weaknesses": weaknesses, "our_advantages": advantages,
        "their_unique_features": gaps, "feature_comparison": comparison,
        "when_we_win": win, "when_we_lose": lose,
        "pricing": {"their_pricing": comp.get("pricing"), "our_pricing": ours.get("pricing"), "price_positioning": price_pos},
        "objection_handling": objections, "discovery_questions": questions, "landmines": landmines,
        "last_verified": comp.get("last_verified"),
    }

    findings = []

    def add(rule, quote, fix):
        findings.append({"rule": rule, "input": quote, "fix": fix})

    if not our_name:
        add("missing our_product.name", "(not supplied)", 'Add "our_product": {"name": ..., "features": [...]} so the comparison has two sides.')
    if not our_f:
        add("no features for our product", "our_product.features empty", f"List the features {our_name or 'we'} ship so the comparison and advantages can be built.")
    if not their_f:
        add("no features for competitor", "competitor.features empty", f"List {name}'s features from their pricing or docs page.")
    if not strengths:
        add("missing strengths", "competitor.strengths empty", f"Add 2-4 things {name} does well; reps lose credibility if the card only lists weaknesses.")
    if not weaknesses:
        add("missing weaknesses", "competitor.weaknesses empty", f"Add weaknesses with a source (review site, lost-deal note) so landmines can be generated.")
    if not win or not lose:
        add("missing when_we_win / when_we_lose", f"win={len(win)} items, lose={len(lose)} items", "List the deal conditions in which you win and lose, taken from closed deals (see win_loss_analyzer.py).")
    if not str(comp.get("positioning_reality") or "").strip():
        add("missing positioning_reality", f'tagline="{comp.get("tagline", "")}"', "Write one sentence on how their claim differs from what customers experience.")
    if not objections:
        add("no objection handling", "competitor.common_objections empty", "Add the 2-3 objections reps hear most, each with a response and proof point.")
    for o in objections:
        if not o["objection"] or not o["response"]:
            add("incomplete objection", json.dumps(o), "Give both an objection and a response.")
        elif not o["proof_point"]:
            add("objection has no proof point", f'objection="{o["objection"]}"', "Add a measurable proof point (customer metric, benchmark, reference) or drop the claim.")
        elif any(m in o["response"].lower() for m in PLACEHOLDER_MARKERS):
            add("placeholder in response", f'response="{o["response"]}"', "Replace the bracketed or TBD text with the real answer.")
    if their_p is None or our_p is None:
        add("price comparison impossible", f"competitor.starting_price={their_p}, our_product.starting_price={our_p}", "Add numeric starting_price (same currency and billing period) to both sides.")
    if not comp.get("last_verified"):
        add("no last_verified date", "(not supplied)", 'Add "last_verified": "YYYY-MM-DD", the day someone checked pricing and features against the competitor\'s site.')
    elif as_of:
        try:
            age = (datetime.strptime(as_of, "%Y-%m-%d") - datetime.strptime(str(comp["last_verified"]), "%Y-%m-%d")).days
        except ValueError:
            raise InputError("last_verified and --as-of must be YYYY-MM-DD")
        if age > 90:
            add("stale battlecard", f"last_verified={comp['last_verified']} ({age} days before {as_of})", "Re-verify pricing and features and update last_verified (90 days is an internal heuristic).")
    for k in ("strengths", "weaknesses", "when_we_win", "when_we_lose"):
        for item in card[k]:
            if any(m in item.lower() for m in ("tbd", "todo", "lorem")):
                add("placeholder text", f'{k}: "{item}"', "Replace with real content.")

    card["findings"] = findings
    card["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    card["next_actions"] = [f["fix"] for f in findings[:3]]
    card["read"] = {"our_features": len(our_f), "their_features": len(their_f), "objections": len(objections)}
    card["artifact_markdown"] = to_markdown(card)
    return card


def to_markdown(c):
    L = [f"# Battlecard: {c['competitor']}" + (f" vs {c['our_product']}" if c["our_product"] else "")]
    if c["last_verified"]:
        L.append(f"Last verified: {c['last_verified']}")
    if c["overview"]:
        L += ["", "**Company:** " + " | ".join(f"{k}: {v}" for k, v in c["overview"].items())]
    p = c["positioning"]
    if p["their_claim"] or p["reality"]:
        L += ["", "## Positioning"]
        if p["their_claim"]:
            L.append(f'- They say: "{p["their_claim"]}"')
        if p["reality"]:
            L.append(f"- Reality: {p['reality']}")
    for title, key in (("Strengths", "strengths"), ("Weaknesses", "weaknesses"), ("When we win", "when_we_win"), ("When we lose", "when_we_lose")):
        if c[key]:
            L += ["", f"## {title}"] + [f"- {x}" for x in c[key]]
    if c["our_advantages"]:
        L += ["", "## Our advantages"] + [f"- {a['advantage']}: {a['evidence']}" for a in c["our_advantages"]]
    if c["their_unique_features"]:
        L += ["", "## Their features we lack"] + [f"- {x}" for x in c["their_unique_features"]]
    if c["feature_comparison"]:
        L += ["", "## Feature comparison", "", "| Feature | Us | Them |", "|---|---|---|"]
        L += [f"| {f['feature']} | {'Yes' if f['we_have'] else 'No'} | {'Yes' if f['they_have'] else 'No'} |" for f in c["feature_comparison"]]
    if c["pricing"]["price_positioning"]:
        L += ["", "## Pricing", f"- {c['pricing']['price_positioning']}"]
    if c["objection_handling"]:
        L += ["", "## Objection handling"]
        for o in c["objection_handling"]:
            L += [f'- Q: "{o["objection"]}"', f"  - A: {o['response']}"] + ([f"  - Proof: {o['proof_point']}"] if o["proof_point"] else [])
    if c["discovery_questions"]:
        L += ["", "## Discovery questions"] + [f"- {q}" for q in c["discovery_questions"]]
    if c["landmines"]:
        L += ["", "## Landmines"] + [f"- {x}" for x in c["landmines"]]
    return "\n".join(L)


def render_text(c, demo):
    out = (["DEMO DATA - not your competitor", ""] if demo else []) + [c["artifact_markdown"], ""]
    out.append(f"Read: {c['read']['our_features']} of our features, {c['read']['their_features']} of theirs, {c['read']['objections']} objections.")
    if c["findings"]:
        out += ["", "## Findings"]
        for i, f in enumerate(c["findings"], 1):
            out.append(f"{i}. {f['rule']}: {f['input']}\n   Fix: {f['fix']}")
        out += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(c["next_actions"], 1)]
    out += ["", c["verdict"]]
    return "\n".join(out)


def demo_data():
    return {
        "competitor": {
            "name": "CompetitorX", "founded": "2019", "tagline": "The all-in-one analytics platform",
            "category": "product analytics", "positioning_reality": "Strong for large enterprises; setup is heavy",
            "strengths": ["Enterprise SSO", "Deep warehouse integration"], "weaknesses": ["Complex onboarding", "Slow support"],
            "features": ["funnel analysis", "cohort analysis", "a/b testing", "enterprise sso"],
            "starting_price": 499, "pricing": "499/mo starter", "last_verified": "2026-11-01",
            "when_we_win": ["No dedicated analytics engineer"], "when_we_lose": ["Large enterprise with analytics team"],
            "common_objections": [{"objection": "CompetitorX has more features", "response": "True, and our users self-serve without engineering.", "proof_point": "Median time to first insight: 90 seconds (our onboarding logs, Q3)"}],
        },
        "our_product": {"name": "FlowMetrics", "features": ["funnel analysis", "cohort analysis", "no-code queries"], "starting_price": 99, "pricing": "99/mo starter"},
    }


def main():
    ap = argparse.ArgumentParser(description="Build a competitive battlecard from your data (exit 0 complete, 1 findings, 2 bad input)")
    ap.add_argument("input", nargs="?", help="JSON file with competitor and our_product")
    ap.add_argument("--input", dest="input_opt", help="same as positional")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    ap.add_argument("--as-of", help="YYYY-MM-DD; flag cards whose last_verified is over 90 days older")
    ap.add_argument("--demo", action="store_true", help="use built-in DEMO DATA")
    a = ap.parse_args()
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            data = demo_data()
        elif path:
            data = load_json(path)
        else:
            raise InputError("no input: pass a JSON file (see assets/sample_battlecard.json) or --demo")
        card = build_card(data, a.as_of)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.demo:
        card["demo"] = True
    print(json.dumps(card, indent=2) if fmt == "json" else render_text(card, a.demo))
    return 1 if card["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
