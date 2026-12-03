#!/usr/bin/env python3
"""Context Completeness Checker - audit a marketing context document.

Reads a markdown (headed sections) or JSON (one key per section) context
document and reports which of the 12 context sections are missing, still
template placeholders, or too thin to use. Words inside [bracketed
placeholders] never count as content.

Usage:
    python3 context_completeness_checker.py context.md
    python3 context_completeness_checker.py context.json --format json

Exit codes: 0 every section present and substantive, 1 findings,
2 unusable input (missing, empty, unreadable, wrong shape).
"""

import argparse
import json
import re
import sys

# Minimum word counts are an internal heuristic (not an industry benchmark):
# enough room for the required fields listed, nothing more.
SECTIONS = {
    "product_overview": {"min_words": 50, "heading": r"product\s+overview|about\s+the\s+product|what\s+(?:it|we)\s+(?:is|do|are)",
        "fields": "description, category, product type, business model, pricing",
        "starter": "## Product Overview\n- One-line description: <what it is>\n- Category: <the shelf customers search>\n- Business model / pricing: <model, starting price>"},
    "target_audience": {"min_words": 75, "heading": r"target\s+audience|ideal\s+customer|icp\b",
        "fields": "company type, decision makers, primary use case, jobs to be done",
        "starter": "## Target Audience\n- Company type: <industry, size, stage>\n- Decision makers: <roles>\n- Jobs to be done: <3 jobs>"},
    "buyer_personas": {"min_words": 100, "heading": r"personas?\b|buyer\s+profiles?",
        "fields": "title, role in purchase, what they care about, language they use",
        "starter": "## Persona: <role>\n- Role in purchase: <champion / decision maker>\n- Cares about: <top 3>\n- Their words: \"<verbatim>\""},
    "problems_pain_points": {"min_words": 75, "heading": r"problems?|pain\s+points?|challenges?",
        "fields": "core challenge, why current solutions fail, cost of the problem",
        "starter": "## Problems & Pain Points\n- Core challenge: <before they find you>\n- Why alternatives fail: <specific>\n- Cost: <hours or money per week>"},
    "competitive_landscape": {"min_words": 75, "heading": r"competitive\s+landscape|competitors?|alternatives",
        "fields": "direct competitors, secondary competitors",
        "starter": "## Competitive Landscape\n| Competitor | Positioning | Weakness for our ICP |\n|---|---|---|"},
    "differentiation": {"min_words": 50, "heading": r"differentiat\w*|unique\s+(?:value|approach)",
        "fields": "key differentiators, how we solve it differently, why customers choose us",
        "starter": "## Differentiation\n1. <capability>: <what alternatives cannot do>\n- Why customers choose us: <from feedback>"},
    "objections": {"min_words": 50, "heading": r"objections?|anti.?personas?",
        "fields": "objection and response",
        "starter": "## Objections\n| Objection | Response |\n|---|---|\n| \"<quote>\" | <answer> |"},
    "customer_language": {"min_words": 50, "heading": r"customer\s+language|verbatim|voice\s+of\s+(?:the\s+)?customer",
        "fields": "how they describe the problem and the solution",
        "starter": "## Customer Language (Verbatim)\n- Problem: \"<exact quote>\"\n- Solution: \"<exact quote>\""},
    "brand_voice": {"min_words": 40, "heading": r"brand\s+voice|tone\s+(?:and|&)\s+voice",
        "fields": "tone, communication style, personality",
        "starter": "## Brand Voice\n- Tone: <...>\n- Style: <...>\n- Personality: <3 adjectives>"},
    "proof_points": {"min_words": 40, "heading": r"proof\s+points?|testimonials?|social\s+proof",
        "fields": "key metrics, testimonials",
        "starter": "## Proof Points\n- Metric: <number, source, year>\n- \"<quote>\" - <name>, <title>"},
    "content_seo_context": {"min_words": 30, "heading": r"content\s*(?:&|and)\s*seo|keywords?|seo",
        "fields": "target keywords",
        "starter": "## Content & SEO Context\n- Cluster 1: <keyword>, <keyword>"},
    "goals": {"min_words": 30, "heading": r"goals?|objectives?|kpis?",
        "fields": "primary goal, key conversion action",
        "starter": "## Goals\n- Primary goal: <measurable>\n- Conversion action: <what people do>"},
}
# Weights: internal heuristic, higher = more downstream skills read it first.
WEIGHT = {"product_overview": 10, "target_audience": 10, "problems_pain_points": 9, "differentiation": 9,
          "buyer_personas": 8, "competitive_landscape": 8, "customer_language": 8, "objections": 7,
          "brand_voice": 7, "proof_points": 7, "content_seo_context": 5, "goals": 5}


class InputError(Exception):
    pass


def words(text):
    text = re.sub(r"\[[^\]\n]*\]", " ", text)  # unfilled [placeholders]
    text = re.sub(r"[#|*>`_-]+", " ", text)
    return len(re.findall(r"[A-Za-z0-9][\w'.%$-]*", text))


def parse_markdown(text):
    """Return {section: (heading_text, body_text)} using headings only."""
    blocks = []  # (level, title, body_lines)
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            blocks.append([len(m.group(1)), m.group(2).strip(), []])
        elif blocks:
            blocks[-1][2].append(line)
    if not blocks:
        raise InputError("no markdown headings found; context sections need '## Heading' lines")
    found = {}
    for i, (level, title, body) in enumerate(blocks):
        for sec, cfg in SECTIONS.items():
            if sec in found or not re.search(cfg["heading"], title, re.I):
                continue
            chunks = list(body)
            for lvl2, _t2, body2 in blocks[i + 1:]:  # include deeper subsections
                if lvl2 <= level:
                    break
                chunks += body2
            found[sec] = (title, "\n".join(chunks))
    return found


def parse_json(text):
    try:
        data = json.loads(text)
    except ValueError as e:
        raise InputError(f"invalid JSON: {e}")
    if not isinstance(data, dict) or not data:
        raise InputError("JSON context must be a non-empty object with one key per section")
    found = {}
    for k, v in data.items():
        key = re.sub(r"[\s&-]+", "_", str(k).strip().lower())
        for sec in SECTIONS:
            if key in (sec, sec.replace("_", "")):
                found[sec] = (str(k), json.dumps(v) if not isinstance(v, str) else v)
    return found


def analyze(found):
    results = {}
    for sec, cfg in SECTIONS.items():
        if sec not in found:
            results[sec] = {"status": "missing", "words": 0, "min_words": cfg["min_words"]}
            continue
        n = words(re.sub(r'[{}\[\]":,]', " ", found[sec][1]) if found[sec][1].lstrip().startswith(("{", "[")) else found[sec][1])
        status = "ok" if n >= cfg["min_words"] else ("placeholder" if n == 0 else "thin")
        results[sec] = {"status": status, "words": n, "min_words": cfg["min_words"], "heading": found[sec][0]}
    return results


def build(results, source):
    findings = []
    for sec, r in results.items():
        if r["status"] == "ok":
            continue
        cfg = SECTIONS[sec]
        if r["status"] == "missing":
            msg = f"section absent; no heading matches /{cfg['heading']}/"
        elif r["status"] == "placeholder":
            msg = f"heading \"{r['heading']}\" has no content outside [placeholders]"
        else:
            msg = f"heading \"{r['heading']}\" has {r['words']} words, minimum {cfg['min_words']} (internal heuristic)"
        findings.append({"section": sec, "status": r["status"], "weight": WEIGHT[sec], "problem": msg,
                         "fix": f"Add {cfg['fields']} using real customer or product facts. Starter:\n{cfg['starter']}"})
    findings.sort(key=lambda f: -f["weight"])
    ok = [s for s, r in results.items() if r["status"] == "ok"]
    return {"source": source, "sections_checked": len(results), "sections_ok": len(ok),
            "verdict": "PASS" if not findings else f"FIX {len(findings)} sections",
            "sections": results, "findings": findings,
            "next_actions": [f"Fill {f['section'].replace('_', ' ')}: {f['problem']}" for f in findings[:3]]}


def render(rep):
    L = [f"Read {rep['source']}: {rep['sections_ok']}/{rep['sections_checked']} sections substantive", ""]
    for sec, r in rep["sections"].items():
        tag = {"ok": "OK", "thin": "THIN", "missing": "MISSING", "placeholder": "EMPTY"}[r["status"]]
        L.append(f"  [{tag:<7}] {sec} ({r['words']}/{r['min_words']} words)")
    if rep["findings"]:
        L += ["", "Findings (highest weight first):"]
        for f in rep["findings"]:
            L += [f"- {f['section']}: {f['problem']}", "  Fix: " + f["fix"].replace("\n", "\n       ")]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    L += ["", rep["verdict"]]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description="Audit a marketing context document (.md or .json) for missing, empty or thin sections")
    p.add_argument("input", help="context file (.md or .json)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        try:
            with open(a.input, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise InputError(f"cannot read {a.input}: {e}")
        if not text.strip():
            raise InputError(f"{a.input} is empty")
        found = parse_json(text) if a.input.lower().endswith(".json") else parse_markdown(text)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rep = build(analyze(found), a.input)
    print(json.dumps(rep, indent=2) if (a.format == "json" or a.json_alias) else render(rep))
    return 0 if not rep["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
