#!/usr/bin/env python3
"""
pSEO Template Quality Scorer

Scores programmatic SEO page templates for content quality, uniqueness
potential, SEO compliance, and thin content risk. Evaluates template
structure and sample rendered pages.

Usage:
    python3 scripts/template_scorer.py template.html
    python3 scripts/template_scorer.py --template template.html --format json
    python3 scripts/template_scorer.py --pages page1.html page2.html page3.html --similarity-check
    python3 scripts/template_scorer.py --directory ./generated_pages/ --similarity-check

Checks and thresholds are this skill's internal heuristics: 500+ words, 30%+ unique words, exactly
one H1, title 30-60 characters, meta description 120-160 characters, schema markup, 3+ internal
links, breadcrumbs, and (templates only) 5+ template variables. Pages more than 80% similar
(Jaccard on word sets) are flagged. The score is the share of checks passed.

Exit codes: 0 every check passes, 1 findings, 2 unusable input (missing or empty file, binary
file, directory with no pages).
"""

import argparse
import json
import re
import sys
from pathlib import Path
from collections import Counter


def extract_text(html):
    """Extract visible text from HTML."""
    text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def count_unique_words(text):
    """Count unique words in text."""
    words = re.findall(r'\b[a-z]+\b', text.lower())
    return len(set(words))


def jaccard_similarity(text1, text2):
    """Calculate Jaccard similarity between two texts."""
    words1 = set(re.findall(r'\b[a-z]+\b', text1.lower()))
    words2 = set(re.findall(r'\b[a-z]+\b', text2.lower()))
    if not words1 or not words2:
        return 0.0
    intersection = words1 & words2
    union = words1 | words2
    return round(len(intersection) / len(union), 3)


MIN_WORDS = 500


class InputError(Exception):
    """Unusable input: exit 2."""


def read_page(fp):
    """Read one template or page, or raise InputError."""
    fp = Path(fp)
    if not fp.is_file():
        raise InputError(f"file not found: {fp}")
    try:
        raw = fp.read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read {fp}: {exc.strerror}")
    if b"\x00" in raw:
        raise InputError(f"{fp} is a binary file, not HTML or markdown")
    text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise InputError(f"{fp} is empty")
    return text


def score_template(content, is_template=True, min_words=MIN_WORDS):
    """Score a single template or page. Template-variable count is only checked for templates."""
    text = extract_text(content) if '<' in content else content
    word_count = len(text.split())
    unique_words = count_unique_words(text)

    checks = {}

    # Word count
    checks["word_count"] = {
        "value": word_count,
        "pass": word_count >= min_words,
        "detail": f"{word_count} words ({min_words}+ target, internal heuristic)",
    }

    # Unique word ratio
    if word_count > 0:
        unique_ratio = unique_words / word_count
        checks["unique_word_ratio"] = {
            "value": round(unique_ratio, 3),
            "pass": unique_ratio >= 0.3,
            "detail": f"{round(unique_ratio * 100, 1)}% unique words (30%+ target)",
        }

    # H1 presence
    h1_count = len(re.findall(r'<h1[^>]*>|^#\s+', content, re.IGNORECASE | re.MULTILINE))
    h1s = [extract_text(h) for h in re.findall(r'<h1[^>]*>(.*?)</h1>', content, re.IGNORECASE | re.DOTALL)]
    checks["h1_present"] = {
        "pass": h1_count == 1,
        "count": h1_count,
        "values": h1s,
        "detail": f"{h1_count} H1 tag(s) — should be exactly 1",
    }

    # Meta title
    title_match = re.search(r'<title[^>]*>(.*?)</title>', content, re.IGNORECASE | re.DOTALL)
    if title_match:
        title = title_match.group(1).strip()
        checks["meta_title"] = {
            "pass": 30 <= len(title) <= 60,
            "length": len(title),
            "value": title,
            "detail": f"Title: {len(title)} chars (target 30-60)",
        }
    else:
        checks["meta_title"] = {
            "pass": False,
            "detail": "No <title> tag found",
        }

    # Meta description
    desc_match = re.search(r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']', content, re.IGNORECASE)
    if desc_match:
        desc = desc_match.group(1).strip()
        checks["meta_description"] = {
            "pass": 120 <= len(desc) <= 160,
            "length": len(desc),
            "value": desc,
            "detail": f"Description: {len(desc)} chars (target 120-160)",
        }
    else:
        checks["meta_description"] = {
            "pass": False,
            "detail": "No meta description found",
        }

    # Schema markup
    has_schema = bool(re.search(r'application/ld\+json|schema\.org', content, re.IGNORECASE))
    checks["schema_markup"] = {
        "pass": has_schema,
        "detail": "Schema markup present" if has_schema else "No schema markup",
    }

    # Internal links
    links = re.findall(r'<a[^>]+href=["\']([^"\']+)["\']', content, re.IGNORECASE)
    internal = [l for l in links if l.startswith('/') or l.startswith('#')]
    checks["internal_links"] = {
        "pass": len(internal) >= 3,
        "count": len(internal),
        "values": internal[:10],
        "detail": f"{len(internal)} internal links (3+ required)",
    }

    # Conditional content markers (template variables)
    template_vars = len(re.findall(r'\{\{.*?\}\}|\{%.*?%\}|\$\{.*?\}|<%.*?%>', content))
    if is_template:
        checks["template_variables"] = {
            "value": template_vars,
            "pass": template_vars >= 5,
            "detail": f"{template_vars} template variables (5+ indicates good uniqueness potential)",
        }

    # Breadcrumbs
    has_breadcrumb = bool(re.search(r'breadcrumb|BreadcrumbList|aria-label=["\']breadcrumb', content, re.IGNORECASE))
    checks["breadcrumbs"] = {
        "pass": has_breadcrumb,
        "detail": "Breadcrumbs detected" if has_breadcrumb else "No breadcrumbs found",
    }

    # Calculate score
    passed = sum(1 for c in checks.values() if c.get("pass", False))
    score = round((passed / len(checks)) * 100, 1)

    return {
        "word_count": word_count,
        "unique_words": unique_words,
        "score": score,
        "checks": checks,
    }


def check_similarity(pages, contents=None):
    """Check content similarity across multiple pages."""
    texts = {}
    for fp in pages:
        content = contents[str(fp)] if contents else fp.read_text(encoding="utf-8", errors="replace")
        texts[str(fp)] = extract_text(content) if '<' in content else content

    pairs = []
    files = list(texts.keys())
    for i in range(len(files)):
        for j in range(i + 1, len(files)):
            sim = jaccard_similarity(texts[files[i]], texts[files[j]])
            pairs.append({
                "page_a": files[i],
                "page_b": files[j],
                "similarity": sim,
                "risk": "High" if sim > 0.8 else "Medium" if sim > 0.6 else "Low",
            })

    pairs.sort(key=lambda p: p["similarity"], reverse=True)
    avg_similarity = round(sum(p["similarity"] for p in pairs) / max(len(pairs), 1), 3)
    high_risk = sum(1 for p in pairs if p["risk"] == "High")

    return {
        "total_pairs": len(pairs),
        "average_similarity": avg_similarity,
        "high_risk_pairs": high_risk,
        "pairs": pairs[:20],  # Top 20 most similar
    }


def _trim(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    for sep in (" - ", " | ", ": "):
        if sep in cut:
            return cut.rsplit(sep, 1)[0].strip()
    return cut.rstrip(",;:- ")


def check_findings(name, content, result):
    """One finding per failed check, quoting the value and giving the fix (often paste-ready)."""
    c, out = result["checks"], []
    text = extract_text(content) if '<' in content else content
    h1 = (c["h1_present"].get("values") or [""])[0]

    def add(rule, quote, message, fix):
        out.append({"file": name, "rule": rule, "quote": quote, "message": message, "fix": fix})

    if not c["word_count"]["pass"]:
        need = c["word_count"]["detail"].split("(")[1].split("+")[0]
        add("word_count", f"{c['word_count']['value']} words", c["word_count"]["detail"],
            f"Add {int(need) - c['word_count']['value']} words of record-specific content (data table, local "
            f"details, FAQ answers drawn from the data source), not boilerplate.")
    if "unique_word_ratio" in c and not c["unique_word_ratio"]["pass"]:
        add("unique_word_ratio", f"{c['unique_word_ratio']['value']}", c["unique_word_ratio"]["detail"],
            "Cut repeated boilerplate sentences and add data-driven sentences that differ per page.")
    if not c["h1_present"]["pass"]:
        vals = c["h1_present"].get("values") or []
        add("h1_present", "; ".join(vals) or "none", c["h1_present"]["detail"],
            f"Keep one H1 (\"{vals[0]}\") and change the others to <h2>." if len(vals) > 1 else
            "Add one <h1> that names the page's keyword, e.g. <h1>{{ keyword }}</h1>.")
    mt = c["meta_title"]
    if not mt["pass"]:
        if mt.get("value"):
            fix = (f"Use: <title>{_trim(mt['value'], 60)}</title>" if mt["length"] > 60 else
                   f"Lengthen to 30-60 characters, e.g. <title>{_trim(mt['value'] + ' | ' + (h1 or 'Guide'), 60)}</title>")
            add("meta_title", mt["value"], mt["detail"], fix)
        else:
            add("meta_title", "no <title>", mt["detail"], f"Add <title>{_trim(h1 or text, 60)}</title> in <head>.")
    md = c["meta_description"]
    if not md["pass"]:
        paras = [extract_text(p) for p in re.findall(r'<p[^>]*>(.*?)</p>', content, re.IGNORECASE | re.DOTALL)]
        draft = _trim(" ".join(paras) if paras else text, 155)
        add("meta_description", md.get("value") or "no meta description", md["detail"],
            f"Use: <meta name=\"description\" content=\"{draft}\"> (edit to 120-160 characters).")
    if not c["schema_markup"]["pass"]:
        add("schema_markup", "none", c["schema_markup"]["detail"],
            'Add in <head>: <script type="application/ld+json">{"@context": "https://schema.org", '
            f'"@type": "WebPage", "name": "{_trim(h1 or "page title", 60)}"}}</script>, plus a BreadcrumbList.')
    il = c["internal_links"]
    if not il["pass"]:
        add("internal_links", ", ".join(il.get("values") or []) or "none", il["detail"],
            f"Add {3 - il['count']} more links to sibling and hub pages, e.g. <a href=\"/{{{{ category }}}}/\">All "
            f"{{{{ category }}}}</a> and two related {{{{ item }}}} pages.")
    if "template_variables" in c and not c["template_variables"]["pass"]:
        add("template_variables", f"{c['template_variables']['value']} variables", c["template_variables"]["detail"],
            f"Add {5 - c['template_variables']['value']} more data fields to the body (e.g. {{{{ price }}}}, "
            f"{{{{ rating }}}}, {{{{ updated }}}}) so pages differ beyond the keyword.")
    if not c["breadcrumbs"]["pass"]:
        add("breadcrumbs", "none", c["breadcrumbs"]["detail"],
            'Add <nav aria-label="breadcrumb"><a href="/">Home</a> / <a href="/{{ category }}/">{{ category }}</a>'
            " / {{ name }}</nav>.")
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Score pSEO templates and page quality",
        epilog="Exit codes: 0 every check passes, 1 findings, 2 unusable input."
    )
    parser.add_argument("inputs", nargs="*", help="one template, or several rendered pages (same as --template / --pages)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--template", help="Single template file to score")
    group.add_argument("--pages", nargs="+", help="Multiple rendered pages to score and compare")
    group.add_argument("--directory", help="Directory of generated pages")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--similarity-check", action="store_true", help="Check cross-page similarity")
    parser.add_argument("--min-words", type=int, default=MIN_WORDS,
                        help=f"word target per page (default {MIN_WORDS}, internal heuristic)")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    try:
        given = sum(bool(x) for x in (args.inputs, args.template, args.pages, args.directory))
        if given != 1:
            raise InputError("give one template, several pages (--pages), or --directory")
        if args.min_words < 1:
            raise InputError("--min-words must be 1 or more")
        template = args.template or (args.inputs[0] if len(args.inputs) == 1 else None)
        if template:
            mode, files = "template", [Path(template)]
        elif args.directory:
            d = Path(args.directory)
            if not d.is_dir():
                raise InputError(f"directory not found: {d}")
            files = sorted(d.glob("*.html")) + sorted(d.glob("*.htm")) + sorted(d.glob("*.md"))
            if not files:
                raise InputError(f"{d} has no .html, .htm or .md pages")
            mode = "pages"
        else:
            mode, files = "pages", [Path(p) for p in (args.pages or args.inputs)]
        contents = {str(fp): read_page(fp) for fp in files}
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    results, findings = [], []
    for fp in files:
        content = contents[str(fp)]
        result = score_template(content, is_template=(mode == "template"), min_words=args.min_words)
        result["file"] = str(fp)
        result["failed"] = [k for k, v in result["checks"].items() if not v.get("pass")]
        results.append(result)
        findings += check_findings(str(fp), content, result)

    similarity = None
    if args.similarity_check and len(files) >= 2:
        similarity = check_similarity(files, contents)
        for pair in similarity["pairs"]:
            if pair["risk"] == "High":
                findings.append({
                    "file": pair["page_b"], "rule": "near_duplicate",
                    "quote": f"{pair['page_a']} <-> {pair['page_b']}: {pair['similarity']}",
                    "message": f"Word-set similarity {pair['similarity']} is above 0.8 (internal heuristic).",
                    "fix": f"Add data-driven sections that only {pair['page_b']} can have (its own numbers, "
                           f"locations, reviews), or noindex it until it differs.",
                })

    counts = {}
    for f in findings:
        counts[f["rule"]] = counts.get(f["rule"], 0) + 1
    seen, actions = set(), []
    for f in sorted(findings, key=lambda f: -counts[f["rule"]]):
        if f["rule"] not in seen:
            seen.add(f["rule"])
            prefix = f"{counts[f['rule']]} file(s): " if counts[f["rule"]] > 1 else ""
            actions.append(f"{prefix}{f['fix']}")
    n = len(findings)
    output = {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "mode": mode,
        "parsed": {"files": [str(f) for f in files]},
        "score_note": "share of checks passed; checks and thresholds are internal heuristics",
        "total_pages": len(results),
        "average_score": round(sum(r["score"] for r in results) / len(results), 1),
        "average_word_count": round(sum(r["word_count"] for r in results) / len(results)),
        "thin_pages": sum(1 for r in results if r["word_count"] < args.min_words),
        "pages": results,
        "similarity": similarity,
        "findings": findings,
        "next_actions": actions[:3],
    }

    if fmt == "json":
        print(json.dumps(output, indent=2))
        return 1 if findings else 0

    print("pSEO TEMPLATE SCORE" if mode == "template" else f"pSEO PAGE SET: {len(results)} pages")
    for r in results:
        print(f"Read: {r['file']}: {r['word_count']} words, {r['unique_words']} unique; "
              f"{len(r['checks']) - len(r['failed'])}/{len(r['checks'])} checks pass "
              f"(score {r['score']}/100, internal heuristic)")
        for key, check in r["checks"].items():
            print(f"  [{'PASS' if check.get('pass') else 'FAIL'}] {key}: {check['detail']}")
    if similarity:
        print(f"\nSimilarity: average {similarity['average_similarity']}, "
              f"{similarity['high_risk_pairs']} pair(s) above 0.8")
    if findings:
        print("\nFindings")
        for i, f in enumerate(findings, 1):
            where = f"{f['file']}: " if len(files) > 1 else ""
            print(f"  {i}. [{f['rule']}] {where}{f['message']}")
            print(f"     Found: {f['quote']}")
            print(f"     Fix: {f['fix']}")
        print("\nNext actions")
        for i, a in enumerate(output["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{output['verdict']}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
