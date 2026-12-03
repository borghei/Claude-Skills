#!/usr/bin/env python3
"""Parse a content file (markdown with front matter, HTML, or plain text).

Imported by seo_optimizer.py and brand_voice_analyzer.py. Returns the parts an
SEO or voice check needs, with line numbers so findings can point at them.
"""

import re
from html import unescape
from html.parser import HTMLParser

WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
RARE_BIGRAMS = set("qw wq zx xz xc cv vb bv jk kj qe qr qt qy qs qd qf qg qh qj qk ql qz qx qc qv qb qn qm wx xw jq jx "
                   "jz vq vx vz zj fq gq gx hx kx kz mx px pq sx zq bq cx dx fx fz jv jw kq lq lx mq mz nq nx pz tq "
                   "tx vj vk vm vn vp vw wv wz xj xk xq xv yq zf zv hj fj dj".split())


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", unescape(text or "").replace(" ", " ")).strip()


def words(text: str) -> list:
    return WORD_RE.findall(text)


def gibberish_share(tokens: list) -> float:
    toks = [t.lower() for t in tokens if len(t) >= 3 and t.isalpha()]
    if not toks:
        return 0.0
    bad = sum(1 for t in toks if any(t[i:i + 2] in RARE_BIGRAMS for i in range(len(t) - 1))
              or not re.search(r"[aeiouy]", t))
    return bad / len(toks)


def sentences(text: str) -> list:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])", clean(text))
    return [p.strip() for p in parts if words(p)]


# ------------------------------------------------------------------ front matter

def parse_front_matter(raw: str):
    """Return (dict of key -> (value, line_no, raw_line), body, body_start_line)."""
    m = re.match(r"\A(?:﻿)?---\s*\n(.*?)\n---\s*(\n|\Z)", raw, re.S)
    if not m:
        return {}, raw, 1
    fm, lines = {}, m.group(1).split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        km = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if km:
            key, val = km.group(1).lower(), km.group(2).strip()
            raw_line, start = line, i + 2
            if val in (">", "|", ">-", "|-", ">+", "|+"):
                parts = []
                while i + 1 < len(lines) and (lines[i + 1].startswith((" ", "\t")) or not lines[i + 1].strip()):
                    i += 1
                    parts.append(lines[i].strip())
                    raw_line += "\n" + lines[i]
                val = " ".join(p for p in parts if p)
            elif len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1].replace('\\"', '"')
            fm[key] = (val, start, raw_line)
        i += 1
    body = raw[m.end():]
    return fm, body, raw.count("\n", 0, m.end()) + 1


# ------------------------------------------------------------------ HTML

class _Html(HTMLParser):
    BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "td", "th", "figcaption", "dd", "dt"}
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self, raw_lines):
        super().__init__(convert_charrefs=True)
        self.raw_lines = raw_lines
        self.titles, self.metas, self.headings, self.paragraphs = [], [], [], []
        self.links, self.images = [], []
        self._title = None
        self._stack = []
        self._skip = 0
        self._a = None

    def _raw_tag(self):
        line, col = self.getpos()
        return self.get_starttag_text() or "", line

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._title = [[], self.getpos()[0]]
        elif tag in self.SKIP:
            self._skip += 1
        elif tag == "meta":
            raw, line = self._raw_tag()
            self.metas.append({"name": (a.get("name") or a.get("property") or "").lower(),
                               "content": clean(a.get("content", "")), "raw": raw, "line": line})
        elif tag == "img":
            raw, line = self._raw_tag()
            self.images.append({"src": a.get("src", ""), "alt": a.get("alt"), "raw": raw, "line": line})
        elif tag == "a" and not self._skip:
            self._a = {"href": a.get("href", ""), "text": [], "line": self.getpos()[0]}
        if tag in self.BLOCK and not self._skip:
            self._stack.append([tag, [], self.getpos()[0]])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title" and self._title is not None:
            self.titles.append((clean("".join(self._title[0])), self._title[1]))
            self._title = None
        elif tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "a" and self._a is not None:
            self.links.append({"href": self._a["href"], "text": clean(" ".join(self._a["text"])), "line": self._a["line"]})
            self._a = None
        if tag in self.BLOCK:
            for i in range(len(self._stack) - 1, -1, -1):
                if self._stack[i][0] == tag:
                    t, parts, line = self._stack.pop(i)
                    text = clean(" ".join(parts))
                    if text:
                        if t[0] == "h" and t[1:].isdigit():
                            self.headings.append((int(t[1]), text, line))
                        else:
                            self.paragraphs.append((text, line))
                    break

    def handle_data(self, data):
        if self._title is not None:
            self._title[0].append(data)
            return
        if self._skip:
            return
        if self._a is not None:
            self._a["text"].append(data)
        if self._stack:
            self._stack[-1][1].append(data)
        elif data.strip() and len(words(data)) > 3:
            self.paragraphs.append((clean(data), self.getpos()[0]))


def is_html(raw: str) -> bool:
    return bool(re.search(r"<(html|head|body|p|h[1-6]|div|article|section|meta|title)\b", raw, re.I))


def parse(raw: str) -> dict:
    """Parse a content file into the parts the tools check."""
    doc = {"format": "text", "front_matter": {}, "titles": [], "descriptions": [], "headings": [],
           "paragraphs": [], "links": [], "images": [], "body": ""}
    if is_html(raw):
        p = _Html(raw.splitlines())
        p.feed(raw)
        p.close()
        doc["format"] = "html"
        doc["titles"] = [{"value": t, "line": ln, "raw": f"<title>{t}</title>"} for t, ln in p.titles]
        doc["descriptions"] = [{"value": m["content"], "line": m["line"], "raw": m["raw"]}
                               for m in p.metas if m["name"] == "description"]
        doc["headings"] = p.headings
        doc["paragraphs"] = p.paragraphs
        doc["links"] = p.links
        doc["images"] = p.images
    else:
        fm, body, start = parse_front_matter(raw)
        doc["format"] = "markdown" if (fm or re.search(r"^#{1,6}\s", raw, re.M)) else "text"
        doc["front_matter"] = {k: v[0] for k, v in fm.items()}
        for key in ("title", "meta_title", "seo_title"):
            if key in fm:
                doc["titles"].append({"value": clean(fm[key][0]), "line": fm[key][1], "raw": fm[key][2], "key": key})
        for key in ("description", "meta_description", "metadescription", "excerpt", "summary"):
            if key in fm:
                doc["descriptions"].append({"value": clean(fm[key][0]), "line": fm[key][1], "raw": fm[key][2],
                                            "key": key})
                break
        para, para_line, in_code = [], 0, False
        for n, line in enumerate(body.splitlines(), start):
            s = line.strip()
            if s.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            hm = re.match(r"^(#{1,6})\s+(.*?)\s*#*$", s)
            for im in re.finditer(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)", s):
                doc["images"].append({"src": im.group(2), "alt": im.group(1) if im.group(1) else None,
                                      "raw": im.group(0), "line": n})
            for lm in re.finditer(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)[^)]*\)", s):
                doc["links"].append({"href": lm.group(2), "text": lm.group(1), "line": n})
            if hm:
                if para:
                    doc["paragraphs"].append((clean(" ".join(para)), para_line))
                    para = []
                doc["headings"].append((len(hm.group(1)), _md_text(hm.group(2)), n))
            elif not s:
                if para:
                    doc["paragraphs"].append((clean(" ".join(para)), para_line))
                    para = []
            else:
                if not para:
                    para_line = n
                para.append(_md_text(re.sub(r"^([-*+]|\d+\.)\s+|^>\s*", "", s)))
        if para:
            doc["paragraphs"].append((clean(" ".join(para)), para_line))
    doc["body"] = " ".join(t for t, _ in doc["paragraphs"])
    doc["all_text"] = " ".join([h[1] for h in doc["headings"]] + [doc["body"]])
    return doc


def _md_text(s: str) -> str:
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    return re.sub(r"[*_`]", "", s).strip()
