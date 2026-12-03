#!/usr/bin/env python3
"""
SEO Content Quality Checker

Checks the visible content of an article (markdown with front matter, or a
saved HTML page) for the content-side SEO problems: keyword placement and
stuffing, H1 count and skipped heading levels, thin text, wall-of-text
paragraphs, missing byline/date, statistics with no source link, AI filler
words and hedging phrases. HTML is parsed: markup, scripts and JSON-LD are not
counted as words, and author/date are read from meta tags, JSON-LD or the
visible byline.

Each finding quotes the text and gives the fix (rewritten sentence, demoted
heading, or the exact line to add). There is no 0-100 grade: the old weighted
score did not separate good pages from bad ones, so findings are reported
instead. Thresholds are internal heuristics unless a source is named.

Usage:
    python3 content_scorer.py article.md --keyword "stripe payouts"
    python3 content_scorer.py page.html --keyword "stripe payouts" --format json

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

FILLER = {"delve into": "look at", "delves into": "looks at", "delve": "look at", "delves": "looks at", "tapestry": "mix", "testament": "proof", "embark": "start",
          "leverage": "use", "leverages": "uses", "leveraging": "using", "utilize": "use", "utilizes": "uses",
          "utilizing": "using", "seamless": "", "seamlessly": "", "robust": "", "holistic": "", "game-changer": "change",
          "game-changing": "", "paradigm": "model", "synergy": "fit", "cutting-edge": "", "transformative": "",
          "unlock": "get", "elevate": "improve", "supercharge": "speed up", "ever-evolving": "changing",
          "fast-paced": "", "furthermore": "also", "moreover": "also", "pivotal": "key", "crucial": "key"}
HEDGES = ["it's important to note that", "it is important to note that", "it's worth mentioning that",
          "it is worth mentioning that", "it's worth noting that", "it is worth noting that", "one might argue that",
          "it goes without saying that", "needless to say,", "in today's fast-paced world,", "at the end of the day,",
          "in conclusion,"]
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
RARE = set("qw wq zx xz xc cv vb bv jk kj qe qr qt qy qs qd qf qg qh qj qk ql qz qx qc qv qb qn qm wx xw jq jx jz vq "
           "vx vz zj fq gq gx hx kx kz mx px pq sx zq bq cx dx fx fz jv jw kq lq lx mq mz nq nx pz tq tx".split())


def words(t):
    return WORD.findall(t)


def clean(t):
    return re.sub(r"\s+", " ", unescape(t or "").replace(" ", " ")).strip()


def sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", clean(t)) if words(s)]


class Html(HTMLParser):
    BLOCK = {"p", "li", "blockquote", "td", "th", "figcaption", "dd", "dt"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.headings, self.paras, self.links, self.meta, self.ld = [], [], [], {}, []
        self.time = False
        self._stack, self._skip, self._ld, self._h = [], 0, None, None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        line = self.getpos()[0]
        if tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._ld = []
        elif tag in ("script", "style", "noscript", "template", "head", "nav", "footer"):
            self._skip += 1
        elif tag == "meta":
            k = (a.get("name") or a.get("property") or "").lower()
            if k:
                self.meta[k] = a.get("content", "")
        elif tag == "time":
            self.time = True
        elif tag == "a":
            self.links.append(a.get("href", ""))
        elif re.fullmatch(r"h[1-6]", tag) and not self._skip:
            self._h = [int(tag[1]), [], line]
        elif tag in self.BLOCK and not self._skip:
            self._stack.append([[], line])

    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None:
            self.ld.append("".join(self._ld))
            self._ld = None
        elif tag in ("script", "style", "noscript", "template", "head", "nav", "footer"):
            self._skip = max(0, self._skip - 1)
        elif self._h and tag == f"h{self._h[0]}":
            self.headings.append((self._h[0], clean(" ".join(self._h[1])), self._h[2]))
            self._h = None
        elif tag in self.BLOCK and self._stack:
            parts, line = self._stack.pop()
            if clean(" ".join(parts)):
                self.paras.append((clean(" ".join(parts)), line))

    def handle_data(self, data):
        if self._ld is not None:
            self._ld.append(data)
        elif self._skip:
            return
        elif self._h:
            self._h[1].append(data)
        elif self._stack:
            self._stack[-1][0].append(data)


def parse(raw):
    doc = {"format": "markdown", "headings": [], "paras": [], "links": [], "author": "", "date": ""}
    if re.search(r"<(html|body|p|h[1-6]|article|div)\b", raw, re.I):
        p = Html()
        p.feed(raw)
        p.close()
        doc.update(format="html", headings=p.headings, paras=p.paras, links=p.links)
        doc["author"] = p.meta.get("author", "")
        doc["date"] = p.meta.get("article:published_time", "") or p.meta.get("article:modified_time", "") or \
            ("<time>" if p.time else "")
        for block in p.ld:
            try:
                data = json.loads(block)
            except json.JSONDecodeError:
                continue
            for it in (data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []):
                if isinstance(it, dict):
                    au = it.get("author")
                    au = au[0] if isinstance(au, list) and au else au
                    if isinstance(au, dict):
                        au = au.get("name", "")
                    doc["author"] = doc["author"] or (au if isinstance(au, str) else "")
                    doc["date"] = doc["date"] or it.get("datePublished", "") or it.get("dateModified", "")
    else:
        m = re.match(r"\A---\s*\n(.*?)\n---\s*\n", raw, re.S)
        start = 1
        if m:
            fm = m.group(1)
            am = re.search(r"^(author|authors|byline)\s*:\s*\"?([^\"\n]+)", fm, re.M | re.I)
            dm = re.search(r"^(date|published|updated|last_modified|lastmod)\s*:\s*\"?([^\"\n]+)", fm, re.M | re.I)
            doc["author"] = am.group(2).strip() if am else ""
            doc["date"] = dm.group(2).strip() if dm else ""
            start = raw.count("\n", 0, m.end()) + 1
            raw = raw[m.end():]
        para, pl, code = [], 0, False
        for n, line in enumerate(raw.splitlines(), start):
            s = line.strip()
            if s.startswith("```"):
                code = not code
                continue
            if code:
                continue
            doc["links"] += re.findall(r"(?<!!)\[[^\]]+\]\(([^)\s]+)", s)
            hm = re.match(r"^(#{1,6})\s+(.*?)\s*#*$", s)
            if hm or not s or re.match(r"^\|", s):
                if para:
                    doc["paras"].append((clean(" ".join(para)), pl))
                    para = []
                if hm:
                    doc["headings"].append((len(hm.group(1)), re.sub(r"[*_`]", "", hm.group(2)), n))
                continue
            if not para:
                pl = n
            para.append(re.sub(r"!\[[^\]]*\]\([^)]*\)", "", re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1",
                                                                   re.sub(r"^([-*+]|\d+\.)\s+|^>\s*", "", s))))
        if para:
            doc["paras"].append((clean(" ".join(para)), pl))
    text = " ".join(t for t, _ in doc["paras"])
    if not doc["author"]:
        m = re.search(r"\b(?:by|written by|author:)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'-]+)+)", text)
        doc["author"] = m.group(1) if m else ""
    if not doc["date"]:
        m = re.search(r"\b(published|updated|last updated)\b[^.]{0,30}\b(20\d\d|19\d\d)\b", text, re.I)
        doc["date"] = m.group(0) if m else ""
    doc["text"] = text
    return doc


def kw_count(text, kw):
    return len(re.findall(r"\b" + re.escape(kw.lower()) + r"(e?s)?\b", text.lower()))


def analyse(doc, kw, min_words):
    F, passed = [], []

    def add(rule, line, quote, problem, fix):
        F.append({"rule": rule, "line": line, "quote": quote, "problem": problem, "fix": fix})

    html = doc["format"] == "html"
    h = lambda lvl, t: f"<h{lvl}>{t}</h{lvl}>" if html else f"{'#' * lvl} {t}"
    text = doc["text"]
    wc = len(words(text))
    h1s = [x for x in doc["headings"] if x[0] == 1]

    # keyword
    if kw:
        all_text = " ".join(x[1] for x in doc["headings"]) + " " + text
        n = kw_count(all_text, kw)
        density = round(n * len(kw.split()) / max(wc, 1) * 100, 2)
        first = " ".join(words(text)[:100])
        if n == 0:
            add("keyword-absent", 0, f"'{kw}' x0", "the target keyword never appears",
                f"Use '{kw}' in the H1 and in the first sentence: \"{sentences(text)[0][:100] if sentences(text) else ''}\"")
        else:
            if not kw_count(first, kw):
                add("keyword-late", doc["paras"][0][1] if doc["paras"] else 0, f"\"{text[:90].rstrip()}...\"",
                    "keyword not in the first 100 words", f"Work '{kw}' into the opening sentence")
            else:
                passed.append("keyword in first 100 words")
            if h1s and not any(kw_count(x[1], kw) for x in h1s):
                add("keyword-not-in-h1", h1s[0][2], h(1, h1s[0][1]), f"H1 lacks '{kw}'",
                    h(1, f"{kw[:1].upper()}{kw[1:]}: {h1s[0][1]}"))
            if density > 3 and n >= 3:
                add("keyword-stuffing", 0, f"'{kw}' x{n} in {wc} words ({density}%)", "over 3% density with 3+ uses "
                    "reads as stuffing (internal heuristic)",
                    f"Cut to about {max(1, int(wc * 0.015 / len(kw.split())))} uses; use pronouns or related terms elsewhere")
            else:
                passed.append(f"keyword density {density}%")

    # headings
    if not h1s:
        add("h1-missing", 0, "(no H1)", "no H1 heading",
            h(1, doc["headings"][0][1] if doc["headings"] else (kw or "[main heading]")))
    elif len(h1s) > 1:
        for x in h1s[1:]:
            add("h1-duplicate", x[2], h(1, x[1]), f"{len(h1s)} H1 headings; keep one", h(2, x[1]))
    else:
        passed.append("one H1")
    prev = 0
    for lvl, t, line in doc["headings"]:
        if prev and lvl > prev + 1:
            add("heading-skip", line, h(lvl, t), f"jumps from H{prev} to H{lvl}", h(prev + 1, t))
        prev = lvl

    # length and paragraphs
    if wc < min_words:
        add("thin-content", 0, f"{wc} words", f"under {min_words} words of body text (internal heuristic; set --min-words)",
            f"Add about {min_words - wc} words answering the questions a reader of "
            f"'{h1s[0][1] if h1s else kw or 'this page'}' asks next")
    else:
        passed.append(f"{wc} words")
    for t, line in doc["paras"]:
        n = len(words(t))
        if n > 150:
            ss = sentences(t)
            mid = len(ss) // 2
            add("paragraph-long", line, " ".join(words(t)[:14]) + "...", f"{n}-word paragraph (over 150, internal heuristic)",
                f"Break after \"{ss[mid - 1][-60:]}\"" if mid else "Split it at the topic change")

    # E-E-A-T signals
    if doc["author"]:
        passed.append(f"author: {doc['author']}")
    else:
        add("author-missing", 0, "(no byline, meta author or JSON-LD author)", "no visible or structured author",
            ('<meta name="author" content="[Full Name]"> and a visible "By [Full Name], [role]" under the H1'
             if html else 'author: "[Full Name]" in the front matter and "By [Full Name], [role]" under the H1'))
    if doc["date"]:
        passed.append(f"date: {doc['date']}")
    else:
        add("date-missing", 0, "(no published/updated date)", "readers and engines cannot tell how current it is",
            ('<meta property="article:published_time" content="[YYYY-MM-DD]"> and a visible "Updated [date]"'
             if html else 'date: [YYYY-MM-DD] in the front matter and a visible "Updated [date]"'))
    external = [l for l in doc["links"] if re.match(r"https?://", l)]
    stats = [(s, line) for t, line in doc["paras"] for s in sentences(t)
             if re.search(r"\d+(\.\d+)?\s*%|\b\d{2,}(,\d{3})*\s+(people|users|companies|teams|respondents|percent)\b"
                          r"|\b(study|survey|research|report)\s+(found|shows|showed)\b", s, re.I)]
    if stats and not external:
        for s, line in stats[:3]:
            add("unsourced-stat", line, s, "a statistic or study with no source link anywhere on the page",
                (f'Link the source: ... <a href="[source URL]">[publisher, year]</a>' if html
                 else "Link the source: ... ([publisher, year]([source URL]))"))
    elif external:
        passed.append(f"{len(external)} external link(s)")

    # AI filler and hedging: one finding per sentence, one rewrite that fixes both
    filler_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(FILLER, key=len, reverse=True)) + r")\b", re.I)
    all_sents = [(s_, line) for t, line in doc["paras"] for s_ in sentences(t)]
    n_fill = sum(len(filler_re.findall(s_)) for s_, _ in all_sents)
    per_k = round(n_fill / max(wc, 1) * 1000, 1)
    flag_filler = per_k >= 3
    if not flag_filler:
        passed.append(f"filler words {per_k}/1000")
    for s_, line in all_sents:
        why, rew = [], s_
        hp = next((x for x in HEDGES if x in s_.lower()), None)
        if hp:
            i = rew.lower().index(hp)
            rew = (rew[:i] + rew[i + len(hp):]).strip()
            why.append(f"hedge phrase '{hp.rstrip(',')}' delays the point")
        ws = sorted({m.group(1).lower() for m in filler_re.finditer(s_)}) if flag_filler else []
        if ws:
            def sub(m):
                rep = FILLER[m.group(1).lower()]
                return rep if rep else "\x00"
            rew = filler_re.sub(sub, rew)
            rew = re.sub(r"\x00,?\s*", "", rew)
            why.append(f"filler: {', '.join(ws)} ({per_k} per 1,000 words; 3+ reads as generated, internal heuristic)")
        if why:
            rew = re.sub(r"\s{2,}", " ", re.sub(r"\s+([,.])", r"\1", rew)).strip(" ,")
            add("hedging+filler" if hp and ws else "hedging" if hp else "ai-filler", line, s_, "; ".join(why),
                f"\"{rew[:1].upper() + rew[1:]}\"")
    return F, passed, wc


def main():
    ap = argparse.ArgumentParser(description="Check article content for SEO and quality problems, with a fix for each.")
    ap.add_argument("file", help="Markdown (front matter allowed) or saved HTML file")
    ap.add_argument("--keyword", "-k", default="", help="Target keyword to check placement and density")
    ap.add_argument("--min-words", type=int, default=300, help="Thin-content threshold in body words (default 300)")
    ap.add_argument("--verbose", action="store_true", help="Also list the checks that passed")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()
    try:
        data = Path(args.file).read_bytes()
    except OSError as exc:
        print(f"BLOCKED: cannot read {args.file}: {exc.strerror}", file=sys.stderr)
        return 2
    if b"\x00" in data[:4096]:
        print(f"BLOCKED: {args.file} is binary", file=sys.stderr)
        return 2
    doc = parse(data.decode("utf-8", errors="replace"))
    toks = [w.lower() for w in words(doc["text"]) if len(w) >= 3 and w.isalpha()]
    junk = sum(1 for w in toks if any(w[i:i + 2] in RARE for i in range(len(w) - 1)) or not re.search(r"[aeiouy]", w))
    if len(words(doc["text"])) < 30 or (toks and junk / len(toks) >= 0.5):
        print(f"BLOCKED: {args.file} has no readable article text (under 30 words, or mostly non-words)", file=sys.stderr)
        return 2
    F, passed, wc = analyse(doc, args.keyword.strip(), args.min_words)
    verdict = "PASS" if not F else f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}"
    seen, nxt = set(), []
    for f in F:
        if f["rule"] not in seen and len(nxt) < 3:
            seen.add(f["rule"])
            nxt.append(f"{f['rule']}: {f['fix'][:140]}")
    report = {"verdict": verdict, "read": {"file": args.file, "format": doc["format"], "body_words": wc,
                                          "headings": len(doc["headings"]), "paragraphs": len(doc["paras"]),
                                          "links": len(doc["links"]), "author": doc["author"] or None,
                                          "date": doc["date"] or None, "keyword": args.keyword or None},
              "findings": F, "passed": passed, "next_actions": nxt}
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if F else 0
    rd = report["read"]
    L = [verdict, f"Read {args.file} ({rd['format']}): {wc} body words, {rd['headings']} headings, {rd['paragraphs']} "
                  f"paragraphs, {rd['links']} links; author: {rd['author'] or 'none'}; date: {rd['date'] or 'none'}; "
                  f"keyword: {rd['keyword'] or 'not given'}", ""]
    for i, f in enumerate(F, 1):
        L.append(f"{i}. {f['rule']}" + (f" (line {f['line']})" if f["line"] else ""))
        L.append(f"   Quote: {f['quote']}")
        L.append(f"   Why:   {f['problem']}")
        L.append(f"   Fix:   {f['fix']}")
    if args.verbose and passed:
        L += ["", "Passed"] + [f"  + {p}" for p in passed]
    if nxt:
        L += ["", "Next actions"] + [f"{i}. {a}" for i, a in enumerate(nxt, 1)]
    print("\n".join(L).rstrip())
    return 1 if F else 0


if __name__ == "__main__":
    sys.exit(main())
