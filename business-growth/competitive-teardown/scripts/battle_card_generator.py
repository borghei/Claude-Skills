#!/usr/bin/env python3
"""Battle Card Generator.

Build a one-page sales battle card from a competitor profile. Everything on
the card comes from the profile; anything the profile leaves out is listed as
a finding to fill in, never replaced with generic filler.

Input JSON:
  {"competitor": {"name", "positioning", "strengths": [], "weaknesses":
      [{"area", "detail"}], "unique_features": [{"name", "counter"}],
      "market_share_growing", "recent_funding", "targeting_your_icp",
      "price_advantage", "feature_parity", "market_leader", "pricing": {}},
   "your_product": {"name", "positioning_vs", "advantages": [], "differentiators": [],
      "price_response", "market_response", "switcher_quotes": [], "pricing": {}}}

Threat score weights are an internal heuristic (growing share 2, ICP overlap 2,
feature parity 2, funding 1, price advantage 1), not a market benchmark.

Exit codes: 0 card complete, 1 card has gaps to fill, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import date

THREAT_FLAGS = [("market_share_growing", 2, "market share is growing"),
                ("targeting_your_icp", 2, "targets your ICP"),
                ("feature_parity", 2, "has feature parity"),
                ("recent_funding", 1, "raised recently"),
                ("price_advantage", 1, "undercuts on price")]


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


def _s(v):
    return str(v).strip() if v is not None else ""


def _list(v):
    return v if isinstance(v, list) else []


def _point(x):
    return _s(x.get("point")) if isinstance(x, dict) else _s(x)


def build(data):
    if not isinstance(data, dict) or not isinstance(data.get("competitor"), dict):
        raise InputError('expected {"competitor": {...}, "your_product": {...}}')
    comp = data["competitor"]
    mine = data.get("your_product") if isinstance(data.get("your_product"), dict) else {}
    cname = _s(comp.get("name"))
    if not cname:
        raise InputError("competitor.name is required")
    yname = _s(mine.get("name"))
    findings = []

    def gap(rule, where, fix):
        findings.append({"rule": rule, "where": where, "fix": fix})

    if not yname:
        gap("missing-field", "your_product.name", "Add your product's name.")
    their_pos = _s(comp.get("positioning"))
    our_pos = _s(mine.get("positioning_vs"))
    if not their_pos:
        gap("missing-field", "competitor.positioning", f"Quote {cname}'s own homepage headline or tagline.")
    if not our_pos:
        gap("missing-field", "your_product.positioning_vs",
            f"Write one sentence: for buyers comparing us with {cname}, we are better because ...")

    wins_them = [p for p in map(_point, _list(comp.get("strengths"))) if p][:5]
    wins_us = [p for p in map(_point, _list(mine.get("advantages"))) if p][:5]
    if not wins_them:
        gap("missing-field", "competitor.strengths", f"List where {cname} genuinely wins; reps lose credibility if the card hides it.")
    if not wins_us:
        gap("missing-field", "your_product.advantages", "List 2-5 advantages a buyer can verify.")

    landmines = []
    for i, w in enumerate(_list(comp.get("weaknesses"))[:5]):
        if not isinstance(w, dict) or not _s(w.get("area")):
            gap("malformed-entry", f"competitor.weaknesses[{i}]", "Use {\"area\": \"...\", \"detail\": \"...\"}.")
            continue
        area, detail = _s(w["area"]), _s(w.get("detail"))
        if not detail:
            gap("missing-field", f"competitor.weaknesses[{i}].detail",
                f"Say why {area} is a weak spot for {cname} (evidence: review, doc, incident).")
        landmines.append({"question": f"How does {cname} handle {area}?",
                          "why_it_works": detail or "(evidence needed)"})
    if not landmines:
        gap("missing-field", "competitor.weaknesses", f"Add at least one {{\"area\", \"detail\"}} weakness for {cname}; no landmine questions can be built without it.")

    objections = []
    if comp.get("price_advantage") is True:
        resp = _s(mine.get("price_response"))
        if not resp:
            gap("unanswered-objection", "your_product.price_response",
                f"Write the reply to \"{cname} is cheaper\" using your real total-cost figures.")
        objections.append({"objection": f"{cname} is cheaper", "response": resp or "(response needed)"})
    for i, feat in enumerate(_list(comp.get("unique_features"))[:3]):
        if not isinstance(feat, dict) or not _s(feat.get("name")):
            gap("malformed-entry", f"competitor.unique_features[{i}]", "Use {\"name\": \"...\", \"counter\": \"...\"}.")
            continue
        counter = _s(feat.get("counter"))
        if not counter:
            gap("unanswered-objection", f"competitor.unique_features[{i}].counter",
                f"Write the reply to \"{cname} has {_s(feat['name'])}\".")
        objections.append({"objection": f"{cname} has {_s(feat['name'])}", "response": counter or "(response needed)"})
    if comp.get("market_leader") is True:
        resp = _s(mine.get("market_response"))
        if not resp:
            gap("unanswered-objection", "your_product.market_response", f"Write the reply to \"Everyone uses {cname}\".")
        objections.append({"objection": f"Everyone uses {cname}", "response": resp or "(response needed)"})

    score, unanswered, reasons = 0, [], []
    for key, pts, label in THREAT_FLAGS:
        v = comp.get(key)
        if isinstance(v, bool):
            if v:
                score += pts
                reasons.append(f"{label} (+{pts})")
        else:
            unanswered.append(key)
    if unanswered:
        gap("unanswered-threat-flag", "competitor." + ", ".join(unanswered),
            "Set each to true or false so the threat level is based on answers, not guesses.")
    level = "CRITICAL" if score >= 6 else "HIGH" if score >= 4 else "MEDIUM" if score >= 2 else "LOW"
    if unanswered:
        level += " (provisional)"

    card = {
        "competitor_name": cname, "your_product_name": yname or None,
        "last_updated": date.today().isoformat(),
        "threat": {"level": level, "score": score, "max": 8, "reasons": reasons, "unanswered": unanswered},
        "positioning": {"theirs": their_pos or None, "ours": our_pos or None},
        "where_they_win": wins_them, "where_we_win": wins_us,
        "landmine_questions": landmines, "objection_handling": objections,
        "pricing": {"theirs": comp.get("pricing") or None, "ours": mine.get("pricing") or None},
        "customer_quotes": [q for q in _list(mine.get("switcher_quotes"))[:2]],
        "key_differentiators": [p for p in map(_point, _list(mine.get("differentiators"))) if p][:3],
        "findings": findings,
        "sample": data.get("sample") is True,
    }
    return card


def _quote(q):
    if isinstance(q, dict):
        return f"\"{_s(q.get('quote'))}\" -- {_s(q.get('attribution'))}"
    return f"\"{_s(q)}\""


def render(card, md):
    h = (lambda t: f"\n## {t}") if md else (lambda t: f"\n{t.upper()}:")
    b = "- " if md else "  - "
    L = (["SAMPLE DATA: fictional profile with placeholder text. Not real competitor facts or customer quotes."] if card.get("sample") else [])
    L += [f"# Battle Card: {card['competitor_name']}" if md else f"BATTLE CARD: {card['competitor_name']}",
         f"Last updated: {card['last_updated']}  |  Threat: {card['threat']['level']} ({card['threat']['score']}/8, internal heuristic)"]
    if card["threat"]["reasons"]:
        L.append("Because: " + "; ".join(card["threat"]["reasons"]))
    L.append(h("Positioning"))
    L.append(f"Theirs: {card['positioning']['theirs'] or '(missing)'}")
    L.append(f"Ours:   {card['positioning']['ours'] or '(missing)'}")
    for title, key in (("Where they win", "where_they_win"), ("Where we win", "where_we_win")):
        L.append(h(title))
        L.extend(b + x for x in card[key]) if card[key] else L.append("  (missing)")
    L.append(h("Landmine questions"))
    for lm in card["landmine_questions"]:
        L.append(f"{b}\"{lm['question']}\" -- why: {lm['why_it_works']}")
    if not card["landmine_questions"]:
        L.append("  (missing)")
    L.append(h("Objection handling"))
    for o in card["objection_handling"]:
        L.append(f"{b}\"{o['objection']}\" -> {o['response']}")
    if not card["objection_handling"]:
        L.append("  (none triggered by the profile)")
    if card["customer_quotes"]:
        L.append(h("Customer quotes"))
        L.extend(b + _quote(q) for q in card["customer_quotes"])
    if card["findings"]:
        L.append(h("To fill in before sharing"))
        for f in card["findings"]:
            L.append(f"{b}[{f['rule']}] {f['where']}: {f['fix']}")
    n = len(card["findings"])
    L.append("")
    L.append(f"FIX {n} gap{'s' if n != 1 else ''} before sharing" if n else "PASS: card is complete")
    return "\n".join(L)


def main():
    p = _Parser(description="Generate a sales battle card from a competitor profile.")
    p.add_argument("input", help="JSON file with competitor and your_product")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        card = build(load_json(a.input))
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.json or a.format == "json":
        print(json.dumps(card, indent=2))
    else:
        print(render(card, a.format == "markdown"))
    return 1 if card["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
