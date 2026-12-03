#!/usr/bin/env python3
"""Parsing for issue_checker.py: turns an HTML or markdown newsletter issue into one Issue model.
Not a command; run issue_checker.py. Standard library only."""

import re
from html.parser import HTMLParser

VOID = {"img", "br", "hr", "meta", "link", "input", "col", "area", "base", "wbr", "source"}
SKIP_TEXT = {"script", "style", "head", "title", "noscript"}
CONTAINERS = {"section", "div", "td", "p", "a", "figure", "li", "th", "center"}

class Blocked(Exception):
    pass


# ------------------------------------------------------------------ HTML tree

class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []
        self.parent = parent
        self.text = ""

    def hidden(self):
        style = (self.attrs.get("style") or "").replace(" ", "").lower()
        cls = ((self.attrs.get("class") or "") + " " + (self.attrs.get("id") or "")).lower()
        return ("display:none" in style or "visibility:hidden" in style or "max-height:0" in style
                or "preheader" in cls or "preview-text" in cls or self.attrs.get("hidden") is not None)

    def visible_text(self):
        if self.tag in SKIP_TEXT or self.hidden():
            return ""
        parts = [self.text]
        for c in self.children:
            parts.append(c.visible_text())
        return " ".join(p for p in parts if p.strip())

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", [], None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.text += data


def norm_ws(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


# ------------------------------------------------------------------ parsed issue model

class Issue:
    def __init__(self):
        self.kind = ""
        self.subject = None
        self.subject_from = ""
        self.preheader = None
        self.links = []        # dict(text, href, button, has_img_only)
        self.images = []       # dict(src, alt, linked)
        self.image_blocks = [] # dict(alt, linked, src)
        self.text = ""
        self.ctas = []


def parse_html(raw):
    tb = TreeBuilder()
    tb.feed(raw)
    tb.close()
    root = tb.root
    iss = Issue()
    iss.kind = "HTML"
    for n in root.walk():
        if n.tag == "meta":
            nm = (n.attrs.get("name") or n.attrs.get("property") or "").lower()
            if nm == "subject" and n.attrs.get("content"):
                iss.subject, iss.subject_from = norm_ws(n.attrs["content"]), "meta subject"
            if nm in ("preheader", "preview", "x-preheader") and n.attrs.get("content"):
                iss.preheader = norm_ws(n.attrs["content"])
        if n.tag == "title" and iss.subject is None:
            t = norm_ws(n.text)
            if t:
                iss.subject, iss.subject_from = t, "HTML <title>"
    if iss.preheader is None:
        for n in root.walk():
            cls = ((n.attrs.get("class") or "") + " " + (n.attrs.get("id") or "")).lower()
            if "preheader" in cls or "preview-text" in cls:
                t = norm_ws(" ".join(c.text for c in n.walk()))
                if t:
                    iss.preheader = t
                    break
    if iss.preheader is None:
        # fallback: the first short hidden element inside <body> (inline display:none, max-height:0, hidden)
        in_body = False
        for n in root.walk():
            if n.tag == "body":
                in_body = True
            if in_body and n.tag in ("div", "span", "p", "td") and n.hidden():
                t = norm_ws(" ".join(c.text for c in n.walk()))
                if t and len(t) <= 300:
                    iss.preheader = t
                    break
    body_nodes = [n for n in root.walk() if n.tag not in SKIP_TEXT]
    iss.text = norm_ws(root.visible_text())

    for n in root.walk():
        if n.tag == "img":
            linked = False
            p = n.parent
            while p is not None:
                if p.tag == "a":
                    linked = True
                    break
                p = p.parent
            w = (n.attrs.get("width") or "").strip()
            h = (n.attrs.get("height") or "").strip()
            if w in ("1", "0") or h in ("1", "0"):
                continue  # tracking pixel
            iss.images.append({"src": n.attrs.get("src") or "", "alt": n.attrs.get("alt"), "linked": linked})
        if n.tag == "a":
            href = (n.attrs.get("href") or "").strip()
            text = norm_ws(n.visible_text())
            imgs = [c for c in n.walk() if c.tag == "img"]
            alt = norm_ws(" ".join((i.attrs.get("alt") or "") for i in imgs))
            iss.links.append({"text": text or alt, "href": href, "text_only": text,
                              "button": _is_button(n, text), "img_only": bool(imgs) and not text,
                              "hidden": n.hidden()})

    # image-only blocks: containers whose subtree has an image and no visible text; keep outermost
    cand = []
    for n in body_nodes:
        if n.tag in CONTAINERS and not n.hidden():
            imgs = [c for c in n.walk() if c.tag == "img" and not _pixel(c)]
            if imgs and not norm_ws(n.visible_text()):
                cand.append((n, imgs))
    cand_ids = {id(n) for n, _ in cand}
    for n, imgs in cand:
        p, nested = n.parent, False
        while p is not None:
            if id(p) in cand_ids:
                nested = True
                break
            p = p.parent
        if nested:
            continue
        linked = n.tag == "a" or any(c.tag == "a" for c in n.walk()) or _ancestor_tag(n, "a")
        alts = [norm_ws(i.attrs.get("alt") or "") for i in imgs]
        iss.image_blocks.append({"alt": " ".join(a for a in alts if a), "linked": linked,
                                 "src": imgs[0].attrs.get("src") or ""})
    return iss


def _pixel(n):
    w = (n.attrs.get("width") or "").strip()
    h = (n.attrs.get("height") or "").strip()
    return w in ("1", "0") or h in ("1", "0")


def _ancestor_tag(n, tag):
    p = n.parent
    while p is not None:
        if p.tag == tag:
            return True
        p = p.parent
    return False


def _is_button(a, text):
    cls = ((a.attrs.get("class") or "") + " " + (a.attrs.get("id") or "")).lower()
    style = (a.attrs.get("style") or "").replace(" ", "").lower()
    if re.search(r"btn|button|cta", cls) or (a.attrs.get("role") or "").lower() == "button":
        return True
    if "background" in style and "padding" in style:
        return True
    if "display:inline-block" in style and "padding" in style:
        return True
    p = a.parent
    for _ in range(2):
        if p is None:
            break
        st = (p.attrs.get("style") or "").replace(" ", "").lower()
        if p.tag in ("td", "div", "table") and (p.attrs.get("bgcolor") or "background" in st):
            if norm_ws(p.visible_text()) == text and text:
                return True
        p = p.parent
    return False


# ------------------------------------------------------------------ markdown

MD_IMG = re.compile(r"!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
MD_LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
MD_AUTO = re.compile(r"<(https?://[^>\s]+)>")
MD_BARE = re.compile(r"(?<![\(\"<\[])\bhttps?://[^\s)>\]]+")


def parse_md(raw):
    iss = Issue()
    iss.kind = "markdown"
    lines = raw.splitlines()
    body = lines
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                for fm in lines[1:i]:
                    m = re.match(r"\s*(subject|preheader|preview)\s*:\s*(.*)$", fm, re.I)
                    if m:
                        val = m.group(2).strip().strip("\"'")
                        if m.group(1).lower() == "subject":
                            iss.subject, iss.subject_from = val, "front matter"
                        else:
                            iss.preheader = val
                body = lines[i + 1:]
                break
    text_lines = []
    for ln in body:
        s = ln.strip()
        if not s:
            continue
        imgs = MD_IMG.findall(s)
        for alt, src in imgs:
            iss.images.append({"src": src, "alt": alt, "linked": bool(re.search(r"\[\s*!\[", s))})
        # image-only line, optionally wrapped in a link or emphasis
        rest = MD_IMG.sub("", s)
        rest_links = re.sub(r"\[\s*\]\([^)]*\)", "", rest)
        if imgs and not re.sub(r"[\s*_>\[\]()]", "", rest_links):
            linked = bool(re.search(r"\[\s*!\[.*\]\(\s*[^)\s]+\s*\)", s)) or bool(re.search(r"\]\(\s*https?://", rest))
            iss.image_blocks.append({"alt": " ".join(a for a, _ in imgs if a.strip()), "linked": linked,
                                     "src": imgs[0][1]})
        stripped = MD_IMG.sub(lambda m: m.group(1), s)
        found = []
        for m in MD_LINK.finditer(s):
            found.append((m.group(1).strip(), m.group(2).strip()))
        # image wrapped in a link: [![alt](img)](url)
        for m in re.finditer(r"\[\s*!\[([^\]]*)\]\([^)]*\)\s*\]\(\s*([^)\s]+)\s*\)", s):
            found.append((m.group(1).strip(), m.group(2).strip()))
        for m in MD_AUTO.finditer(s):
            found.append((m.group(1), m.group(1)))
        for m in MD_BARE.finditer(MD_LINK.sub("", MD_IMG.sub("", s))):
            found.append((m.group(0), m.group(0)))
        seen = set()
        for text, href in found:
            key = (text, href)
            if key in seen:
                continue
            seen.add(key)
            iss.links.append({"text": text, "href": href, "text_only": text, "button": False,
                              "img_only": False, "hidden": False})
        # standalone call-to-action line: the whole line is one link (bold/arrow allowed), not a list item
        if not re.match(r"[-*+]\s|\d+[.)]\s", s):
            core = re.sub(r"^[*_>\s]+|[*_\s]+$", "", s)
            m = re.fullmatch(r"\[([^\]]+)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)\s*[→>»›]*", core)
            if m and not core.startswith("!"):
                for l in iss.links:
                    if l["href"] == m.group(2).strip() and l["text"] == m.group(1).strip():
                        l["button"] = True
                        break
        text_lines.append(MD_LINK.sub(lambda m: m.group(1), stripped))
    iss.text = norm_ws(re.sub(r"[#>*_`|-]+", " ", "\n".join(text_lines)))
    return iss


