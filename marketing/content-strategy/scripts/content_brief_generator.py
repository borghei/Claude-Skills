#!/usr/bin/env python3
"""
Content Brief Generator

Builds a content brief for one target keyword: search-intent guess, funnel
stage, a working title and meta tags drawn from the keyword, section outline,
and a research checklist. Intent comes from signal words in the keyword; when
none match the brief says so instead of pretending.

Word counts and density figures are internal heuristics, not measurements of
what ranks. Validate them against the top results for the keyword.

Exit codes: 0 brief produced, 2 unusable input (empty or no-words keyword).

Usage:
    python3 content_brief_generator.py --keyword "cloud cost optimization" --audience "FinOps leads"
    python3 content_brief_generator.py "best CRM for startups" --funnel consideration --format json
"""

import argparse
import json
import re
import sys

INTENT_PATTERNS = {
    "informational": r"\b(what is|what are|how to|how do|why|guide|tutorial|explain|definition|overview|learn|examples?)\b",
    "commercial": r"\b(best|top|reviews?|comparison|compare|vs|versus|alternatives?|software|tools?|platforms?)\b",
    "transactional": r"\b(buy|price|pricing|discount|free trial|download|sign up|coupon)\b",
    "navigational": r"\b(login|log in|docs|documentation|support|contact)\b",
}

STRUCTURES = {
    "informational": ("Comprehensive guide", "1,500-2,500",
                      ["Definition and overview", "Why it matters", "Key components or steps",
                       "Best practices", "Common mistakes", "Tools and resources", "FAQ"]),
    "commercial": ("Comparison / buyer's guide", "2,000-3,000",
                   ["Overview of the category", "Key evaluation criteria", "Comparison table",
                    "Pros and cons of each option", "Best for specific use cases",
                    "Pricing comparison", "Recommendation and verdict"]),
    "transactional": ("Product-focused landing content", "800-1,500",
                      ["Problem statement", "Solution overview", "Key features and benefits",
                       "Proof (testimonials, case studies)", "Pricing and plans",
                       "Getting started steps", "FAQ"]),
    "navigational": ("Resource page", "500-1,000",
                     ["Direct answer or resource", "Quick navigation links", "Related resources"]),
}

FUNNEL = {
    "awareness": ("I have a problem or question but do not know the solutions yet",
                  "Educate and attract; establish expertise",
                  "Newsletter signup, related content, or resource download", "Educational, non-promotional"),
    "consideration": ("I know my options and am evaluating them",
                      "Build trust and differentiate",
                      "Demo request, free trial, or case study download", "Balanced, evidence-based"),
    "decision": ("I am ready to choose",
                 "Remove objections and drive conversion",
                 "Sign up, purchase, or contact sales", "Confident, specific, proof-heavy"),
}
DEFAULT_FUNNEL = {"informational": "awareness", "commercial": "consideration",
                  "transactional": "decision", "navigational": "awareness"}

LEAD_STRIP = re.compile(r"^(how to|what is|what are|why)\s+", re.I)


def classify_intent(keyword):
    kw = keyword.lower()
    hits = {i: re.findall(p, kw) for i, p in INTENT_PATTERNS.items()}
    best = max(hits, key=lambda i: len(hits[i]))
    if not hits[best]:
        return "informational", []
    return best, hits[best]


def slugify(text):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")


def trim_title(title, limit=60):
    if len(title) <= limit:
        return title
    return title[:limit].rsplit(" ", 1)[0]


def generate_brief(keyword, audience=None, funnel=None):
    intent, signals = classify_intent(keyword)
    stage = funnel or DEFAULT_FUNNEL[intent]
    fmt, words, sections = STRUCTURES[intent]
    mindset, goal, cta, tone = FUNNEL[stage]
    core = LEAD_STRIP.sub("", keyword.strip())
    cap = core[:1].upper() + core[1:]

    titles = {
        "informational": [f"{cap}: A Practical Guide", f"How to Approach {core} Step by Step"],
        "commercial": [f"{cap}: Compared" if re.match(r"(best|top)\b", core, re.I) else f"Best {core}: Compared",
                       f"{cap}: How to Choose"],
        "transactional": [f"{cap}: Pricing and Plans", f"Get Started with {core}"],
        "navigational": [f"{cap}: Resources and Links", f"{cap} Help"],
    }[intent]
    titles = [trim_title(t) for t in titles]
    first = titles[0]

    secondary = [f"{core} examples", f"{core} checklist", f"{core} mistakes", f"{core} template"]
    brief = {
        "keyword": keyword,
        "intent": intent,
        "intent_basis": (f"signal words in keyword: {', '.join(sorted(set(signals)))}" if signals
                         else "no signal words matched; defaulted to informational. Check the live results page."),
        "funnel_stage": stage,
        "funnel_basis": "set by --funnel" if funnel else "default for the intent",
        "audience": {
            "profile": audience or "NOT PROVIDED: rerun with --audience \"<role, seniority, industry>\"",
            "reader_mindset": mindset,
        },
        "content_spec": {
            "format": fmt,
            "target_word_count": f"{words} (heuristic; set from the top results for this keyword)",
            "tone": tone,
            "cta": cta,
            "goal": goal,
        },
        "draft_titles": titles,
        "meta": {
            "title": first,
            "title_chars": len(first),
            "description_to_write": "Write 140-160 characters: keyword, the reader's outcome, one proof point.",
            "url_slug": slugify(core),
        },
        "outline": sections,
        "secondary_keyword_candidates": secondary,
        "secondary_keyword_note": "Template-derived candidates, not search data. Verify volume in a keyword tool.",
        "checklist": [
            f"Primary keyword \"{keyword}\" in the H1, first 100 words and at least two H2s",
            "Every image has descriptive alt text",
            "Heading levels do not skip (H1 > H2 > H3)",
            "3+ internal links and 2+ links to primary sources (heuristic)",
        ],
        "research_steps": [
            f"Open the top 5 results for \"{keyword}\"; record format, word count, what each misses",
            "Pick the gap you will fill and name it in the intro",
            "Collect two proof points (data, quote or example) you can cite",
        ],
    }
    return brief


def render_text(b):
    out = [f"# Content brief: {b['keyword']}", "",
           f"- Intent: {b['intent']} ({b['intent_basis']})",
           f"- Funnel: {b['funnel_stage']} ({b['funnel_basis']})",
           f"- Format: {b['content_spec']['format']}, {b['content_spec']['target_word_count']}",
           f"- Tone: {b['content_spec']['tone']}",
           f"- CTA: {b['content_spec']['cta']}",
           f"- Audience: {b['audience']['profile']}",
           f"- Reader mindset: {b['audience']['reader_mindset']}", "",
           "## Draft titles"]
    out += [f"- {t} ({len(t)} chars)" for t in b["draft_titles"]]
    out += ["", f"URL slug: /{b['meta']['url_slug']}", f"Meta description: {b['meta']['description_to_write']}",
            "", "## Outline"]
    out += [f"{i}. {s}" for i, s in enumerate(b["outline"], 1)]
    out += ["", "## Secondary keyword candidates (" + b["secondary_keyword_note"] + ")"]
    out += [f"- {k}" for k in b["secondary_keyword_candidates"]]
    out += ["", "## Checklist"] + [f"- [ ] {c}" for c in b["checklist"]]
    out += ["", "## Research steps"] + [f"{i}. {s}" for i, s in enumerate(b["research_steps"], 1)]
    out += ["", "PASS: brief generated" + ("" if b["audience"]["profile"][:3] != "NOT" else " (audience missing)")]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Generate a content brief from a target keyword")
    p.add_argument("input", nargs="?", help="target keyword (same as --keyword)")
    p.add_argument("--keyword", help="target keyword")
    p.add_argument("--audience", help="target audience description")
    p.add_argument("--funnel", choices=list(FUNNEL))
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    kw = (a.keyword or a.input or "").strip()
    if not kw:
        print("ERROR: give a keyword (--keyword \"...\")", file=sys.stderr)
        return 2
    if not re.search(r"[^\W\d_]{2}", kw):
        print(f"ERROR: \"{kw}\" has no words to build a brief from", file=sys.stderr)
        return 2
    b = generate_brief(kw, a.audience, a.funnel)
    if a.json or a.format == "json":
        print(json.dumps(b, indent=2))
    else:
        print(render_text(b))
    return 0


if __name__ == "__main__":
    sys.exit(main())
