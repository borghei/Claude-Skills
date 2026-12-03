#!/usr/bin/env python3
"""
answer_adjacent_copy_linter.py — Lint ad copy written for placements next to AI answers
(ChatGPT Ads, Google ads in AI Overviews / AI Mode, ads in Microsoft Copilot).

Checks: platform length limits (hard limits = error, recommended ranges = warning),
claims that need substantiation, copy that impersonates or implies endorsement by the
assistant, restricted/sensitive categories per platform, pressure tactics, missing CTA,
landing URL hygiene (https, UTM), unverified price/discount claims, testimonial and
AI-media disclosure gaps, and editorial style (all caps, repeated punctuation).

Length and category facts reflect official platform help pages as of September 2026
(see references/platform-specs.md). Deterministic, standard library only.

Every finding quotes the offending copy and gives a concrete fix.

Exit codes:
    0  clean: no errors (warnings allowed unless --strict)
    1  findings: one or more errors (or warnings with --strict)
    2  unusable input: bad path, malformed JSON, missing or mistyped fields

Usage:
    python3 answer_adjacent_copy_linter.py assets/sample_ad_copy.json
    python3 answer_adjacent_copy_linter.py ads.json --format json --strict
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# (field, min, max, severity) — severity "error" = hard platform limit, "warning" = recommended range
LENGTHS = {
    "chatgpt": [("headline", 16, 24, "warning"), ("body", 32, 48, "warning")],   # OpenAI Help Center guidance
    "google": [("headline", 1, 30, "error"), ("body", 1, 90, "error")],         # RSA headline / description
    "microsoft": [("headline", 1, 30, "error"), ("body", 1, 90, "error")],      # RSA headline / description
}
CLAIM_RE = re.compile(r"(?:#1\b)|\b(best|number one|no\.? ?1|leading|top[- ]rated|cheapest|lowest price|fastest|"
                      r"guaranteed?|clinically (proven|tested)|doctor[- ]recommended|proven|100%|risk[- ]free|"
                      r"cures?|award[- ]winning|most (popular|trusted))\b", re.IGNORECASE)
IMPERSONATION_RE = re.compile(r"\b(chatgpt|gpt|copilot|gemini|ai mode|ai overview|the ai|this assistant)\b.{0,25}"
                              r"\b(recommends?|says|picks?|chose|choice|approved|verified|suggests?|ranks?)\b|"
                              r"\b(recommended|verified|approved|picked|ranked) by (chatgpt|copilot|gemini|ai)\b|"
                              r"\bas an ai\b|\bthe (best )?answer is\b|\bai[- ]verified\b", re.IGNORECASE)
CATEGORY_TERMS = {
    "gambling": r"\b(casino|betting|bet now|sportsbook|poker|slots)\b",
    "dating": r"\b(dating|singles near|hook ?up)\b",
    "alcohol": r"\b(beer|wine|vodka|whisk(e)?y|spirits|cocktail)\b",
    "drugs": r"\b(cbd|cannabis|thc|kratom)\b",
    "health_claims": r"\b(weight loss|lose \d+ ?(lbs|kg|pounds)|cure|treats?|symptoms?|supplement)\b",
    "finance": r"\b(loan|credit card|apr|mortgage|crypto|invest(ment)?s?|debt relief)\b",
    "legal": r"\b(lawyer|attorney|lawsuit|legal advice)\b",
    "political": r"\b(vote|election|candidate|ballot|campaign for)\b",
}
# Platform treatment of category hits (September 2026): chatgpt = not allowed / manual approval;
# google = not shown in AI Overviews (may still serve elsewhere); microsoft = Bing policy applies.
CATEGORY_SEVERITY = {
    "chatgpt": {"finance": "warning", "legal": "warning", "health_claims": "error", "_default": "error"},
    "google": {"_default": "warning"},
    "microsoft": {"political": "error", "_default": "warning"},
}
PRESSURE_RE = re.compile(r"\b(act now|hurry|last chance|only today|ends tonight|don'?t miss|limited time only|"
                         r"before it'?s too late)\b", re.IGNORECASE)
CTA_RE = re.compile(r"\b(shop|buy|compare|see|get|book|try|learn|explore|find|start|order|view|check)\b",
                    re.IGNORECASE)
PRICE_RE = re.compile(r"([$€£]\s?\d|\d+\s?%\s?off|\bfree shipping\b|\bsave \d)", re.IGNORECASE)
TESTIMONIAL_RE = re.compile(r"(customers say|reviewers say|\"[^\"]{8,}\"\s*[-—]\s*\w+|\d(\.\d)?\s?stars?)",
                            re.IGNORECASE)
CAPS_RE = re.compile(r"\b[A-Z]{4,}\b")
PUNCT_RE = re.compile(r"[!?]{2,}")


def issue(ad_id: str, sev: str, rule: str, msg: str, quote: str = "", fix: str = "") -> dict[str, str]:
    """Build one lint issue (quote = the offending copy, fix = what to do instead)."""
    return {"ad_id": ad_id, "severity": sev, "rule": rule, "message": msg, "quote": quote, "fix": fix}


def shorten(text: str, limit: int) -> str:
    """Cut text to at most `limit` chars on a word boundary."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0] or text[:limit]
    return cut.rstrip(" ,;:-")


def snippet(text: str, m: "re.Match[str]", pad: int = 25) -> str:
    """Quote the match with a little context."""
    a, b = max(0, m.start() - pad), min(len(text), m.end() + pad)
    return ("..." if a else "") + text[a:b] + ("..." if b < len(text) else "")


def field_of(ad: dict[str, Any], m_text: str) -> str:
    """Name the first field containing the matched text."""
    for f in ("headline", "body", "cta"):
        if m_text.lower() in str(ad.get(f, "")).lower():
            return f
    return "copy"


def lint_ad(ad: dict[str, Any], aid: str) -> list[dict[str, str]]:
    """Apply every rule to one ad."""
    plat = str(ad.get("platform", "")).lower()
    head, body, cta = str(ad.get("headline", "")), str(ad.get("body", "")), str(ad.get("cta", ""))
    text = f"{head} {body} {cta}"
    out: list[dict[str, str]] = []
    for field, lo, hi, sev in LENGTHS[plat]:
        val = str(ad.get(field, ""))
        n = len(val)
        if n < lo or n > hi:
            kind = "limit" if sev == "error" else "recommended"
            fix = (f"cut to <= {hi} chars, e.g. \"{shorten(val, hi)}\"" if n > hi
                   else f"write at least {lo} chars: state one checkable fact (spec, price, size)")
            out.append(issue(aid, sev, "length", f"{field} is {n} chars; {plat} {kind} range {lo}-{hi}", val, fix))
    substantiated = {str(s).lower() for s in ad.get("substantiated_claims", [])}
    seen: set[str] = set()
    for m in CLAIM_RE.finditer(text):
        key = m.group(0).lower()
        if key in seen or key in substantiated:
            continue
        seen.add(key)
        out.append(issue(aid, "error", "unsubstantiated-claim",
                         f"'{key}' in {field_of(ad, key)} needs evidence on file", snippet(text, m),
                         f"replace '{key}' with a checkable fact (a spec, a count, a dated price), or add it to "
                         "substantiated_claims only if you hold the evidence"))
    m = IMPERSONATION_RE.search(text)
    if m:
        out.append(issue(aid, "error", "assistant-endorsement",
                         "copy implies the AI assistant recommends or verified the product; ads are separate "
                         "from answers and must not borrow their authority", snippet(text, m),
                         "delete the assistant's name and lead with a fact the answer lacks, "
                         "e.g. 'Seam-sealed, wide sizes, 540 g'"))
    for cat, pat in CATEGORY_TERMS.items():
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            sev_map = CATEGORY_SEVERITY[plat]
            sev = sev_map.get(cat, sev_map["_default"])
            out.append(issue(aid, sev, f"category-{cat}",
                             f"copy touches '{cat}': restricted or not shown next to AI answers on {plat}",
                             snippet(text, m),
                             f"remove '{m.group(0)}' if the product does not need it, otherwise confirm "
                             f"eligibility in the {plat} policy and plan a classic-search fallback"))
    m = PRESSURE_RE.search(text)
    if m:
        out.append(issue(aid, "warning", "pressure-tactic",
                         "urgency phrasing reads as manipulative next to a neutral answer", snippet(text, m),
                         f"replace '{m.group(0)}' with a verifiable fact or a dated offer end ('until 31 Dec')"))
    if not CTA_RE.search(cta or body):
        out.append(issue(aid, "warning", "missing-cta", "no clear action verb", cta or body,
                         "set cta to a specific soft action such as 'Compare widths' or 'See sizes'"))
    url = str(ad.get("landing_url", ""))
    if not url.startswith("https://"):
        out.append(issue(aid, "error", "landing-url", "landing_url missing or not https", url,
                         "use an https:// landing URL" + (f", e.g. {'https://' + url.split('://', 1)[-1]}"
                                                          if url.startswith("http://") else "")))
    elif "utm_source=" not in url and not ad.get("uses_auto_tagging"):
        sep = "&" if "?" in url else "?"
        out.append(issue(aid, "warning", "utm", "no utm_source; GA4 will not separate this from organic "
                         "AI assistant referrals", url, f"append {sep}utm_source={plat}&utm_medium=cpc"))
    m = PRICE_RE.search(text)
    if m and not ad.get("price_matches_landing_and_feed"):
        out.append(issue(aid, "warning", "price-claim", "price or discount in copy is unconfirmed",
                         snippet(text, m), "confirm it matches landing page and product feed at serve time, "
                         "then set price_matches_landing_and_feed to true"))
    m = TESTIMONIAL_RE.search(text)
    if m and not ad.get("testimonial_verified"):
        out.append(issue(aid, "error", "testimonial", "testimonial or rating without a verified, disclosed "
                         "source (FTC 16 CFR Part 465 and 255)", snippet(text, m),
                         "remove the quote or rating, or set testimonial_verified to true once a "
                         "documented, disclosed source exists"))
    if ad.get("ai_generated_media") and not ad.get("ai_label"):
        out.append(issue(aid, "warning", "ai-media-label", "AI-generated image without an AI label",
                         "ai_generated_media=true", "set ai_label to true and enable the platform's AI label "
                         "where required (EU, India, New York audiences)"))
    m = CAPS_RE.search(text) or PUNCT_RE.search(text)
    if m:
        fixed = m.group(0).capitalize() if m.group(0).isalpha() else m.group(0)[0]
        out.append(issue(aid, "warning", "editorial-style", "all-caps word or repeated !/? is commonly "
                         "disapproved by ad editorial policies", snippet(text, m), f"rewrite as '{fixed}'"))
    return out


def lint(data: Any) -> dict[str, Any]:
    """Validate the input file and lint every ad."""
    ads = data.get("ads") if isinstance(data, dict) else data
    if not isinstance(ads, list) or not ads:
        raise ValueError("input must be a list of ads or an object with a non-empty 'ads' list")
    issues: list[dict[str, str]] = []
    ids: list[str] = []
    for n, ad in enumerate(ads, 1):
        if not isinstance(ad, dict):
            raise ValueError(f"ad #{n} is not an object")
        aid = str(ad.get("id") or f"ad-{n}")
        for f in ("platform", "headline", "body"):
            if not isinstance(ad.get(f), str) or not ad[f].strip():
                raise ValueError(f"ad {aid}: '{f}' is required and must be non-empty text")
        if str(ad["platform"]).lower() not in LENGTHS:
            raise ValueError(f"ad {aid}: platform must be one of {sorted(LENGTHS)}")
        for f in ("cta", "landing_url"):
            if f in ad and not isinstance(ad[f], str):
                raise ValueError(f"ad {aid}: '{f}' must be text")
        if not isinstance(ad.get("substantiated_claims", []), list):
            raise ValueError(f"ad {aid}: 'substantiated_claims' must be a list")
        if aid in ids:
            raise ValueError(f"duplicate ad id '{aid}'")
        ids.append(aid)
        issues += lint_ad(ad, aid)
    errors = sum(1 for i in issues if i["severity"] == "error")
    flagged = {i["ad_id"] for i in issues}
    return {"ads_checked": len(ads), "errors": errors, "warnings": len(issues) - errors,
            "clean_ads": [a for a in ids if a not in flagged], "issues": issues}


def render_text(res: dict[str, Any]) -> str:
    """Human-readable report grouped by ad."""
    lines = ["Answer-Adjacent Ad Copy Lint",
             f"Ads: {res['ads_checked']}  |  Errors: {res['errors']}  |  Warnings: {res['warnings']}  |  "
             f"Clean: {', '.join(res['clean_ads']) or 'none'}", ""]
    current = None
    for i in sorted(res["issues"], key=lambda x: (x["ad_id"], x["severity"] != "error")):
        if i["ad_id"] != current:
            current = i["ad_id"]
            lines.append(f"[{current}]")
        lines.append(f"  {i['severity'].upper():7} {i['rule']}: {i['message']}")
        if i["quote"]:
            lines.append(f"          quote: {i['quote']}")
        if i["fix"]:
            lines.append(f"          fix:   {i['fix']}")
    return "\n".join(lines)


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Lint ad copy for AI-assistant and AI-search placements. "
                                 "Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("ads", help="Path to ads JSON (list, or object with 'ads')")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    ap.add_argument("--strict", action="store_true", help="Treat warnings as findings (exit 1)")
    args = ap.parse_args()
    try:
        res = lint(json.loads(Path(args.ads).read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    failing = res["errors"] + (res["warnings"] if args.strict else 0)
    res["gate"] = {"strict": args.strict, "failing_issues": failing, "passed": failing == 0}
    as_json = args.json or args.format == "json"
    print(json.dumps(res, indent=2) if as_json else render_text(res))
    sys.exit(1 if failing else 0)


if __name__ == "__main__":
    main()
