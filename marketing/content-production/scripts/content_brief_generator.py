#!/usr/bin/env python3
"""Content brief generator: turns a keyword (and optional audience) into a brief.

Usage:
    python3 scripts/content_brief_generator.py --keyword "cloud cost optimization" --audience "CTOs"
    python3 scripts/content_brief_generator.py "best CRM" --type comparison --format json

Exit codes: 0 brief written, 2 unusable input (empty or non-text keyword).
Word counts and timeline are internal heuristics for planning, not measured
ranking requirements: check the top results for your keyword before fixing a length.
Fields the tool cannot know (volume, competitors, audience) are listed under
"open_inputs" instead of being invented.
"""
import argparse
import datetime
import json
import re
import sys


def classify_intent(keyword):
    """Return (intent, signal). Transactional is checked first, then commercial, then informational."""
    kw = keyword.lower()
    for intent, pat in (
        ("transactional", r'\b(buy|price|pricing|discount|free trial|sign up|download|coupon)\b'),
        ("commercial", r'\b(best|top|reviews?|vs|compare|comparison|alternatives?|tools?|software)\b'),
        ("informational", r'\b(what is|what are|how to|how do|guide|tutorial|explain|learn|overview|examples?)\b'),
    ):
        m = re.search(pat, kw)
        if m:
            return intent, m.group(0)
    return "informational", None


def slugify(keyword):
    stop = {"a", "an", "the", "of", "to", "for", "and", "in", "on", "is", "what"}
    toks = [t for t in re.findall(r"[a-z0-9]+", keyword.lower()) if t not in stop]
    return "/" + "-".join(toks)


def title_candidates(keyword, content_type):
    kw = keyword.strip()
    t = kw[:1].upper() + kw[1:]
    year = datetime.date.today().year
    opts = {
        "guide": [f"{t}: A Practical Guide", f"{t}: What Works in {year}"],
        "comparison": [f"{t}: Compared Side by Side", f"{t}: How to Choose in {year}"],
        "listicle": [f"{t}: 10 Options Worth Your Time", f"{t}: The Short List"],
        "how_to": [f"How to Do {t}, Step by Step", f"{t}: A Step-by-Step Walkthrough"],
    }[content_type]
    return [{"title": o, "chars": len(o), "within_60": len(o) <= 60} for o in opts]


FORMAT_SPECS = {
    "guide": {
        "name": "Comprehensive Guide",
        "word_count": "1,800-2,500",
        "h2_count": "5-7",
        "sections": [
            "What is [topic] (definition)",
            "Why [topic] matters",
            "How to [topic] (step-by-step)",
            "Best practices",
            "Common mistakes to avoid",
            "Tools and resources",
            "FAQ",
        ],
    },
    "comparison": {
        "name": "Comparison / Buyer's Guide",
        "word_count": "2,000-3,000",
        "h2_count": "6-8",
        "sections": [
            "Overview of options",
            "Evaluation criteria",
            "Detailed comparison (table)",
            "Pros and cons per option",
            "Best for [use case 1]",
            "Best for [use case 2]",
            "Pricing comparison",
            "Our recommendation",
        ],
    },
    "listicle": {
        "name": "List Article",
        "word_count": "1,500-2,000",
        "h2_count": "7-12",
        "sections": [
            "Introduction (why this list matters)",
            "[Item 1] — description + use case",
            "[Item 2] — description + use case",
            "[Item N] — description + use case",
            "How to choose the right one",
            "FAQ",
        ],
    },
    "how_to": {
        "name": "How-To Tutorial",
        "word_count": "1,200-2,000",
        "h2_count": "5-8",
        "sections": [
            "What you need before starting",
            "Step 1: [action]",
            "Step 2: [action]",
            "Step N: [action]",
            "Common issues and fixes",
            "Next steps",
        ],
    },
}


def generate_brief(keyword, audience=None, content_type=None):
    intent, signal = classify_intent(keyword)
    if content_type is None:
        content_type = {"informational": "guide", "commercial": "comparison", "transactional": "how_to"}[intent]
    spec = FORMAT_SPECS[content_type]
    kw = keyword.strip()
    year = datetime.date.today().year
    sections = [s.replace("[topic]", kw) for s in spec["sections"]]
    open_inputs = ["search volume and difficulty (needs a keyword tool)",
                   "top 5 ranking URLs and their gaps (needs a SERP check)",
                   "unique angle / core thesis (needs the author)",
                   "CTA (needs the business goal)"]
    if not audience:
        open_inputs.insert(0, "audience: role, seniority, awareness level (pass --audience)")
    return {
        "keyword": kw,
        "intent": intent,
        "intent_basis": f"keyword contains '{signal}'" if signal else "no intent word in keyword; defaulted to informational, confirm against the SERP",
        "audience": audience or "MISSING",
        "format": spec["name"],
        "target_word_count": spec["word_count"] + " (heuristic: confirm against top results)",
        "title_candidates": title_candidates(kw, content_type),
        "structure": {"target_h2_count": spec["h2_count"], "sections": sections},
        "seo": {
            "primary_keyword": kw,
            "secondary_keyword_candidates": [f"{kw} best practices", f"how to {kw}", f"{kw} examples", f"{kw} {year}"],
            "url_slug": slugify(kw),
            "meta_title": f"{kw[:1].upper() + kw[1:]}: <benefit> (under 60 chars)",
            "meta_description": "150-160 chars: keyword, one concrete benefit, a reason to click",
            "internal_links": "2-4 to related pages",
            "external_links": "1-3 to primary sources",
            "schema": "Article",
        },
        "competitive_research": {
            "task": f"Open the top 5 results for '{kw}' and record the rows below",
            "record_per_competitor": ["URL, format, word count", "angle", "what they cover well", "what they miss"],
        },
        "timeline_days_from_start_heuristic": {"brief_review": 0, "research_and_outline": 2, "first_draft": 5,
                                                "editorial_review": 7, "revisions": 8, "seo_pass": 9, "publish": 11},
        "open_inputs": open_inputs,
        "next_actions": [f"Check the SERP for '{kw}' and confirm the {intent} intent",
                         "Fill the open inputs, starting with the angle",
                         "Pick a title candidate and draft the H2s above"],
    }


def render_text(b):
    L = [f"# Content brief: {b['keyword']}", "",
         f"- Intent: {b['intent']} ({b['intent_basis']})",
         f"- Format: {b['format']}, {b['target_word_count']}",
         f"- Audience: {b['audience']}", "", "## Title candidates"]
    L += [f"- {t['title']} ({t['chars']} chars{'' if t['within_60'] else ', over 60'})" for t in b["title_candidates"]]
    L += ["", f"## Structure ({b['structure']['target_h2_count']} H2s)"]
    L += [f"{i}. {s}" for i, s in enumerate(b["structure"]["sections"], 1)]
    s = b["seo"]
    L += ["", "## SEO", f"- URL: {s['url_slug']}", f"- Meta title: {s['meta_title']}",
          f"- Meta description: {s['meta_description']}", f"- Secondary keywords: {', '.join(s['secondary_keyword_candidates'])}",
          f"- Links: internal {s['internal_links']}; external {s['external_links']}", "", "## Open inputs (not invented)"]
    L += [f"- {o}" for o in b["open_inputs"]]
    L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(b["next_actions"], 1)]
    L += ["", f"DONE: brief written, {len(b['open_inputs'])} inputs still open"]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Generate a content brief (exit 0 ok, 2 bad input)")
    p.add_argument("keyword_pos", nargs="?", metavar="keyword", help="Target keyword (or use --keyword)")
    p.add_argument("--keyword")
    p.add_argument("--audience", help="Target audience")
    p.add_argument("--type", choices=list(FORMAT_SPECS), help="Content type (default: from intent)")
    p.add_argument("--format", default="text", help="text|json (a content type here is accepted for backward compatibility)")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    out_fmt, ctype = ("json" if a.json else "text"), a.type
    if a.format in FORMAT_SPECS:
        ctype = ctype or a.format
    elif a.format in ("text", "json"):
        out_fmt = "json" if a.json else a.format
    else:
        print(f"ERROR: --format must be text or json, got '{a.format}'", file=sys.stderr)
        sys.exit(2)
    kw = (a.keyword or a.keyword_pos or "").strip()
    if len(re.findall(r"[A-Za-z]{2,}", kw)) < 1:
        print("ERROR: keyword missing or contains no words (pass --keyword \"your topic\")", file=sys.stderr)
        sys.exit(2)
    brief = generate_brief(kw, a.audience, ctype)
    print(json.dumps(brief, indent=2) if out_fmt == "json" else render_text(brief))


if __name__ == "__main__":
    main()
