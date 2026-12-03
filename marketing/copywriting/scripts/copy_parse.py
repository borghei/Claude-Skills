"""Page parsing for the copywriting tools: HTML or markdown into blocks and CTAs (no CLI)."""

import re
from html.parser import HTMLParser

from copy_data import *  # noqa: F401,F403


BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "figcaption", "td", "th", "dd", "dt",
              "label", "small", "title"}
SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head"}


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []        # (tag, text, line)
        self.ctas = []          # (text, line, kind)
        self.title = ""
        self._stack = []        # open block buffers: [tag, [text], line]
        self._skip = 0
        self._cta = None        # [text parts, line, kind]
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
            return
        if tag in SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in BLOCK_TAGS:
            self._stack.append([tag, [], self.getpos()[0]])
        if tag == "input" and a.get("type", "").lower() in ("submit", "button") and a.get("value"):
            self.ctas.append((clean(a["value"]), self.getpos()[0], "input"))
        elif tag == "button" or (tag == "a" and (re.search(r"btn|button|cta", a.get("class", ""), re.I)
                                                 or a.get("role") == "button")):
            self._cta = [[], self.getpos()[0], tag]
        elif tag == "a":
            self._cta = [[], self.getpos()[0], "link"]

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            return
        if tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag in ("a", "button") and self._cta is not None:
            text = clean(" ".join(self._cta[0]))
            kind = self._cta[2]
            # Plain links count as CTAs only when they read like one.
            if text and (kind != "link" or norm(text) in VAGUE_CTAS or len(words(text)) <= 6
                         and words(text) and words(text)[0].lower() in ACTION_VERBS):
                self.ctas.append((text, self._cta[1], "button" if kind != "link" else "link"))
            self._cta = None
        if tag in BLOCK_TAGS:
            for i in range(len(self._stack) - 1, -1, -1):
                if self._stack[i][0] == tag:
                    t, parts, line = self._stack.pop(i)
                    text = clean(" ".join(parts))
                    if text:
                        self.blocks.append((t, text, line))
                    break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip:
            return
        if self._cta is not None:
            self._cta[0].append(data)
        if self._stack:
            self._stack[-1][1].append(data)
        elif data.strip():
            self.blocks.append(("text", clean(data), self.getpos()[0]))


MD_LINK = re.compile(r"\[([^\]]+)\]\(([^)]*)\)")


def parse_page(raw: str) -> dict:
    """Return {'blocks': [(tag, text, line)], 'ctas': [(text, line, kind)], 'title': str, 'format': str}."""
    if re.search(r"<(html|body|p|h1|h2|div|section|button|a)\b", raw, re.I):
        p = _PageParser()
        p.feed(raw)
        p.close()
        return {"blocks": p.blocks, "ctas": p.ctas, "title": clean(p.title), "format": "html"}
    blocks, ctas = [], []
    body = re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.S)
    offset = raw.count("\n", 0, len(raw) - len(body))
    for n, line in enumerate(body.splitlines(), 1 + offset):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", s)
        cta_m = re.match(r"^(?:cta|button)\s*:\s*(.+)$", s, re.I) or re.match(r"^\[\s*([^\]]+?)\s*\]$", s)
        for lm in MD_LINK.finditer(s):
            ctas.append((clean(lm.group(1)), n, "link"))
        if cta_m:
            ctas.append((clean(cta_m.group(1)), n, "button"))
            continue
        text = clean(MD_LINK.sub(r"\1", re.sub(r"^[-*+]\s+|^\d+\.\s+|^>\s*", "", m.group(2) if m else s)))
        text = re.sub(r"[*_`]", "", text)
        if text:
            blocks.append((f"h{len(m.group(1))}" if m else "p", text, n))
    return {"blocks": blocks, "ctas": ctas, "title": "", "format": "text"}
