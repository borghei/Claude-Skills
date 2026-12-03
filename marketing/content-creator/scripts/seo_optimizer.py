#!/usr/bin/env python3
"""
SEO Content Optimizer

Checks one article or page for on-page SEO and writes the fixes. It reads the
real meta description (HTML <meta name="description">, or the markdown front
matter `description:`), counts its length in characters after decoding
entities, and checks title, headings, keyword placement, images and links.
Every finding quotes the input and gives the corrected value; the output ends
with a paste-ready meta block in the input's own format.

Usage:
    python3 seo_optimizer.py article.md "primary keyword"
    python3 seo_optimizer.py page.html --keyword "primary keyword" --secondary "a,b" --format json

Thresholds are heuristics, not published limits: Google truncates titles and
snippets by pixel width, which is roughly 50-60 characters for titles and
120-160 for descriptions on desktop.

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import content_parse as C  # noqa: E402

TITLE_MIN, TITLE_MAX = 30, 60
DESC_MIN, DESC_MAX = 70, 160
DESC_TARGET = 155
MIN_WORDS = 300
DENSITY_MAX = 3.0
NUMBER_WORDS = set("one two three four five six seven eight nine ten".split())
STOP = set("a an the and or but if to of in on at by for with from as is are was were be been it its this that these "
           "those you your we our they their i my he she his her not no can will just so than then there here what "
           "which who how all any each more most other some such only own same too very about into over also every when "
           "where while because after before them does have has had would could should need needs like much many "
           "never always nobody one two make made does done".split())


def kw_count(text: str, kw: str) -> int:
    return len(re.findall(r"\b" + re.escape(kw.lower()) + r"(e?s)?\b", text.lower()))


def trim(text: str, limit: int) -> str:
    """Cut at a sentence end, then a clause, then a word boundary, never mid-word."""
    text = C.clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit + 1]
    for pat in (r"[.!?](?=\s)", r"[,;:—–](?=\s)"):
        ends = [m.end() for m in re.finditer(pat, cut) if m.end() >= limit * 0.4]
        if ends:
            out = cut[:ends[-1]].rstrip(",;:—– ")
            return out if out.endswith((".", "!", "?")) else out + "."
    toks = cut[:cut.rstrip().rfind(" ")].rstrip(",;:—– ").split()
    while len(toks) > 3 and (toks[-1].lower().strip(",;:") in STOP or toks[-1].lower() in NUMBER_WORDS):
        toks.pop()
    return " ".join(toks).rstrip(",;:—– ") + "."


def build_description(doc: dict, kw: str) -> str:
    sents = [s for t, _ in doc["paragraphs"] for s in C.sentences(t) if len(C.words(s)) >= 4]
    if kw:
        with_kw = [s for s in sents if kw_count(s, kw)]
        if with_kw:
            first = with_kw[0]
            sents = [first] + [s for s in sents if s != first]
    out = ""
    for s in sents:
        if len(out) + len(s) + 1 <= DESC_TARGET:
            out = (out + " " + s).strip()
        elif not out:
            out = trim(s, DESC_TARGET)
        if len(out) >= DESC_MIN + 30:
            break
    return out


def doc_case(doc: dict, kw: str) -> str:
    """The keyword as the document writes it, capitalised to start a phrase."""
    if not kw:
        return ""
    m = re.search(r"\b" + re.escape(kw) + r"\b", doc["all_text"] + " " + " ".join(t["value"] for t in doc["titles"]), re.I)
    v = m.group(0) if m else kw
    return v[:1].upper() + v[1:]


def build_title(doc: dict, kw: str) -> str:
    h1 = next((h[1] for h in doc["headings"] if h[0] == 1), "")
    base = h1 or (doc["titles"][0]["value"] if doc["titles"] else "")
    if kw and base and not kw_count(base, kw):
        base = f"{doc_case(doc, kw)}: {base}"
    return trim(base, TITLE_MAX).rstrip(".") if base else ""


def fmt_tag(doc: dict, field: str, value: str, existing: dict = None) -> str:
    """The corrected line in the input's own format."""
    q = value.replace('"', "&quot;") if doc["format"] == "html" else value.replace('"', '\\"')
    if doc["format"] == "html":
        return f'<meta name="description" content="{q}">' if field == "description" else f"<title>{value}</title>"
    key = (existing or {}).get("key") or ("description" if field == "description" else "title")
    return f'{key}: "{q}"'


def alt_from_src(src: str) -> str:
    stem = Path(src.split("?")[0]).stem
    stem = re.sub(r"[-_]+", " ", re.sub(r"(@\dx|\d{2,}x\d{2,}|v\d+|final|copy|img|image|photo|screenshot)", " ", stem, flags=re.I))
    stem = re.sub(r"\b\d+\b", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return (stem[:1].upper() + stem[1:]) if stem else "[describe what the image shows]"


def analyse(doc: dict, kw: str, secondary: list) -> dict:
    F = []

    def add(rule, severity, quote, problem, fix, line=0, value=None):
        F.append({"rule": rule, "severity": severity, "line": line, "quote": quote, "problem": problem, "fix": fix,
                  "value": value})

    body_words = len(C.words(doc["body"]))
    h1s = [h for h in doc["headings"] if h[0] == 1]
    h2s = [h for h in doc["headings"] if h[0] == 2]

    # --- meta description: read the real one, then propose ONE value that meets every rule
    descs = doc["descriptions"]
    kw_doc = doc_case(doc, kw)

    def desc_ok(v):
        return DESC_MIN <= len(v) <= DESC_MAX and (not kw or kw_count(v, kw))

    def best_desc(existing):
        body = build_description(doc, kw)
        cands = []
        if existing:
            cands += [trim(existing, DESC_TARGET), trim(f"{kw_doc}: {existing}", DESC_TARGET) if kw else ""]
        cands += [body, trim(f"{kw_doc}: {body}", DESC_TARGET) if kw and not kw_count(body, kw) else ""]
        cands = [c for c in cands if c]
        return next((c for c in cands if desc_ok(c)), max(cands, key=lambda c: (bool(not kw or kw_count(c, kw)), len(c) <= DESC_MAX, len(c))) if cands else "")

    proposed_desc = best_desc("")
    if not descs:
        where = "<head>" if doc["format"] == "html" else "the front matter"
        add("meta-description-missing", "high", "(no meta description found)",
            "no <meta name=\"description\"> or front-matter description; search engines will pick a snippet themselves",
            f"Add to {where} ({len(proposed_desc)} chars): {fmt_tag(doc, 'description', proposed_desc)}", value=proposed_desc)
    else:
        d = descs[0]
        n = len(d["value"])
        if len(descs) > 1:
            add("meta-description-duplicate", "high", " | ".join(x["raw"] for x in descs),
                f"{len(descs)} meta descriptions; search engines use one", f"Delete all but one: keep {descs[0]['raw']}",
                descs[1]["line"])
        problems = []
        if n == 0:
            problems.append("empty")
        elif n > DESC_MAX:
            problems.append(f"{n} characters; over {DESC_MAX} it is usually cut off in results (heuristic, pixel-based)")
        elif n < DESC_MIN:
            problems.append(f"{n} characters; under {DESC_MIN} it rarely says enough to earn the click (heuristic)")
        if kw and n and not kw_count(d["value"], kw):
            problems.append(f"does not contain the keyword '{kw}'")
        if problems:
            fixed = best_desc(d["value"])
            add("meta-description", "high" if n == 0 else "medium", d["raw"] if doc["format"] == "html" else d["value"],
                "; ".join(problems),
                f"Replace with ({len(fixed)} chars): {fmt_tag(doc, 'description', fixed, d)}", d["line"], fixed)

    # --- title: one finding, one value
    titles = doc["titles"]
    proposed_title = build_title(doc, kw)
    if not titles:
        add("title-missing", "high", "(no <title> or front-matter title)", "the page has no title",
            f"Add: {fmt_tag(doc, 'title', proposed_title or '[Keyword]: [what the reader gets]')}", value=proposed_title)
    else:
        t = titles[0]
        n = len(t["value"])
        problems = []
        if n > TITLE_MAX:
            problems.append(f"{n} characters; over {TITLE_MAX} is usually cut off (heuristic)")
        elif n < TITLE_MIN:
            problems.append(f"{n} characters; under {TITLE_MIN} wastes the most-read line (heuristic)")
        if kw and not kw_count(t["value"], kw):
            problems.append(f"does not contain the keyword '{kw}'")
        if problems:
            subs = [h[1] for h in doc["headings"] if h[1] != (h1s[0][1] if h1s else "")]
            cands = [trim(t["value"], TITLE_MAX).rstrip("."), proposed_title,
                     trim(f"{proposed_title}: {subs[0]}", TITLE_MAX).rstrip(".") if subs and proposed_title else "",
                     trim(f"{kw_doc}: {t['value']}", TITLE_MAX).rstrip(".") if kw else ""]
            fixed = next((c for c in cands if c and len(c) <= TITLE_MAX and (not kw or kw_count(c, kw))
                          and len(c) >= TITLE_MIN), next((c for c in cands if c and len(c) <= TITLE_MAX
                                                         and (not kw or kw_count(c, kw))), proposed_title or cands[0]))
            add("title", "medium", t["value"], "; ".join(problems),
                f"Replace with ({len(fixed)} chars): {fmt_tag(doc, 'title', fixed, t)}", t["line"], fixed)

    # --- headings
    if not h1s:
        add("h1-missing", "high", "(no H1)", "no top-level heading",
            ("Add: <h1>" if doc["format"] == "html" else "Add as the first line: # ") +
            (titles[0]["value"] if titles else (kw or "[headline]")) + ("</h1>" if doc["format"] == "html" else ""))
    elif len(h1s) > 1:
        for h in h1s[1:]:
            add("h1-duplicate", "medium", h[1], f"{len(h1s)} H1 headings; keep one",
                f"Demote to H2: " + (f"<h2>{h[1]}</h2>" if doc["format"] == "html" else f"## {h[1]}"), h[2])

    # --- keyword placement
    words = C.words(doc["body"])
    kw_info = None
    if kw:
        count = kw_count(doc["all_text"], kw)
        density = round(count * len(kw.split()) / max(body_words, 1) * 100, 2)
        first100 = " ".join(words[:100])
        kw_info = {"keyword": kw, "count": count, "density_pct": density,
                   "in_first_100_words": bool(kw_count(first100, kw)),
                   "in_h1": any(kw_count(h[1], kw) for h in h1s), "in_h2": any(kw_count(h[1], kw) for h in h2s)}
        if count == 0:
            add("keyword-absent", "high", f"'{kw}' x0", "the keyword never appears in the text",
                f"Use '{kw}' in the H1 and the first paragraph; first paragraph now starts: "
                f"\"{' '.join(words[:12])}...\"")
        else:
            if density > DENSITY_MAX and count >= 3:
                target = max(1, int(body_words * 0.015 / len(kw.split())))
                add("keyword-stuffing", "medium", f"'{kw}' x{count} in {body_words} words ({density}%)",
                    f"over {DENSITY_MAX}% reads as stuffing (heuristic)",
                    f"Cut to about {target} use{'s' if target != 1 else ''}; replace the rest with related terms: {', '.join(related(doc, kw)[:4]) or 'synonyms'}")
            if not kw_info["in_first_100_words"]:
                add("keyword-late", "medium", f"\"{' '.join(words[:15])}...\"", "the keyword is not in the first 100 words",
                    f"Put '{kw}' in the first sentence of the opening paragraph")
            if h1s and not kw_info["in_h1"]:
                add("keyword-not-in-h1", "medium", h1s[0][1], f"the H1 does not contain '{kw}'",
                    f"Rewrite the H1 to include it, e.g. \"{build_title(doc, kw)}\"", h1s[0][2])
        for s in secondary:
            if not kw_count(doc["all_text"], s):
                add("secondary-absent", "low", f"'{s}' x0", "secondary keyword never used",
                    f"Cover '{s}' in an H2 section or a sentence in the body")

    # --- length, paragraphs, images, links
    if body_words < MIN_WORDS:
        add("thin-content", "medium", f"{body_words} words", f"under {MIN_WORDS} words of body text (heuristic for articles)",
            f"Add about {MIN_WORDS - body_words} words: answer the next question a reader of "
            f"'{(h1s[0][1] if h1s else kw) or 'this page'}' would ask")
    for text, line in doc["paragraphs"]:
        n = len(C.words(text))
        if n > 150:
            add("paragraph-long", "low", " ".join(C.words(text)[:14]) + "...", f"{n}-word paragraph",
                "Split it into paragraphs of 40-80 words at the topic changes", line)
    for img in doc["images"]:
        if img["alt"] is None:
            alt = alt_from_src(img["src"])
            fixed = (re.sub(r"<img\b", f'<img alt="{alt}"', img["raw"], count=1) if doc["format"] == "html"
                     else f"![{alt}]({img['src']})")
            add("image-alt-missing", "medium", img["raw"], "image has no alt text",
                f"{fixed}  (check the alt describes the image)", img["line"])
    internal = [l for l in doc["links"] if l["href"].startswith(("/", "./", "../")) or
                (l["href"] and not re.match(r"^[a-z]+:", l["href"]) and not l["href"].startswith("#"))]
    if body_words >= 150 and not internal:
        terms = (secondary[:1] or related(doc, kw)[:1] or ["a related topic"])
        add("no-internal-links", "low", f"{len(doc['links'])} links, 0 internal", "no links to your other pages",
            f"Link a mention of '{terms[0]}' to your page on it: [{terms[0]}](/your-page-on-{re.sub(r'[^a-z0-9]+', '-', terms[0].lower()).strip('-')})")

    order = {"high": 0, "medium": 1, "low": 2}
    F.sort(key=lambda f: order[f["severity"]])
    tfix = [f["value"] for f in F if f["rule"].startswith("title") and f["value"]]
    dfix = [f["value"] for f in F if f["rule"].startswith("meta-description") and f["value"]]
    final_title = tfix[-1] if tfix else (titles[0]["value"] if titles else proposed_title)
    final_desc = dfix[-1] if dfix else (descs[0]["value"] if descs else proposed_desc)
    slug = re.sub(r"[^a-z0-9]+", "-", (kw or final_title).lower()).strip("-")[:60]
    artifact = {"title": final_title, "meta_description": final_desc, "description_chars": len(final_desc),
                "slug": slug}
    return {"read": {"format": doc["format"], "body_words": body_words, "headings": len(doc["headings"]),
                     "h1": len(h1s), "paragraphs": len(doc["paragraphs"]), "images": len(doc["images"]),
                     "links": len(doc["links"]), "internal_links": len(internal),
                     "title": titles[0]["value"] if titles else None,
                     "meta_description": descs[0]["value"] if descs else None,
                     "meta_description_chars": len(descs[0]["value"]) if descs else None,
                     "keyword": kw or None},
            "keyword": kw_info, "findings": F, "artifact": artifact,
            "next_actions": next_actions(F),
            "verdict": "PASS" if not F else f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}"}


def related(doc, kw):
    from collections import Counter
    kwset = set((kw or "").lower().split())
    c = Counter(w.lower() for w in C.words(doc["body"]) if w.lower() not in STOP and w.lower() not in kwset
                and len(w) > 3 and w.isalpha())
    return [w for w, n in c.most_common(10) if n > 1]


def next_actions(F):
    seen, out = set(), []
    for f in F:
        key = f["rule"].split("-")[0]
        if key in seen:
            continue
        seen.add(key)
        out.append(f"{f['rule']}: {f['fix'][:140]}")
        if len(out) == 3:
            break
    return out


def render_artifact(doc, a):
    if doc["format"] == "html":
        return [f"<title>{a['title']}</title>",
                f'<meta name="description" content="{a["meta_description"].replace(chr(34), "&quot;")}">']
    return ["---", f'title: "{a["title"]}"', f'description: "{a["meta_description"]}"', f"slug: {a['slug']}", "---"]


def main():
    ap = argparse.ArgumentParser(description="Check one article or page for on-page SEO and write the fixes.")
    ap.add_argument("file", help="Markdown (with optional front matter), HTML or text file")
    ap.add_argument("keyword_pos", nargs="?", metavar="KEYWORD", help="Primary keyword (or use --keyword)")
    ap.add_argument("secondary_pos", nargs="?", metavar="SECONDARY", help="Comma-separated secondary keywords")
    ap.add_argument("--keyword", "-k", default=None, help="Primary keyword")
    ap.add_argument("--secondary", "-s", default=None, help="Comma-separated secondary keywords")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    try:
        data = Path(args.file).read_bytes()
    except OSError as exc:
        print(f"BLOCKED: cannot read {args.file}: {exc.strerror}", file=sys.stderr)
        return 2
    if b"\x00" in data[:4096]:
        print(f"BLOCKED: {args.file} is binary, not content", file=sys.stderr)
        return 2
    doc = C.parse(data.decode("utf-8", errors="replace"))
    n = len(C.words(doc["all_text"]))
    if n < 30 or C.gibberish_share(C.words(doc["all_text"])) >= 0.5:
        why = f"has {n} words of text" if n < 30 else "is mostly non-words"
        print(f"BLOCKED: {args.file} {why}; need an article or page with 30+ real words", file=sys.stderr)
        return 2
    kw = (args.keyword or args.keyword_pos or "").strip()
    secondary = [s.strip() for s in (args.secondary or args.secondary_pos or "").split(",") if s.strip()]
    r = analyse(doc, kw, secondary)
    if args.json or args.format == "json":
        r["artifact"]["paste"] = "\n".join(render_artifact(doc, r["artifact"]))
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 1 if r["findings"] else 0
    rd = r["read"]
    L = [r["verdict"],
         f"Read {args.file} ({rd['format']}): {rd['body_words']} body words, {rd['headings']} headings ({rd['h1']} H1), "
         f"{rd['images']} images, {rd['links']} links ({rd['internal_links']} internal)",
         f"Title: {repr(rd['title']) if rd['title'] else 'none'}"
         + (f" ({len(rd['title'])} chars)" if rd["title"] else ""),
         f"Meta description: {repr(rd['meta_description']) if rd['meta_description'] is not None else 'none'}"
         + (f" ({rd['meta_description_chars']} chars)" if rd["meta_description"] is not None else "")]
    if r["keyword"]:
        k = r["keyword"]
        L.append(f"Keyword '{k['keyword']}': {k['count']} uses, {k['density_pct']}% density, first 100 words: "
                 f"{'yes' if k['in_first_100_words'] else 'no'}, H1: {'yes' if k['in_h1'] else 'no'}")
    else:
        L.append("Keyword: not given (pass one to check placement)")
    L.append("")
    if r["findings"]:
        L.append("Findings")
        for i, f in enumerate(r["findings"], 1):
            L.append(f"{i}. [{f['severity']}] {f['rule']}" + (f" (line {f['line']})" if f["line"] else ""))
            L.append(f"   Quote: {f['quote']}")
            L.append(f"   Why:   {f['problem']}")
            L.append(f"   Fix:   {f['fix']}")
        L.append("")
    L.append("Paste-ready meta")
    L += ["  " + x for x in render_artifact(doc, r["artifact"])]
    if r["next_actions"]:
        L += ["", "Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    print("\n".join(L))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
