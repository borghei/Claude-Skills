"""
Markup extractor for the ux-writing tools: HTML, JSX/TSX/JS and Vue templates. Finds buttons, links,
labels, headings, placeholders, error and empty-state text with file:line, plus inputs for the
placeholder-as-label check. Static strings only: JSX expressions and Vue bindings are dynamic.

Not a command itself; uxw_extract.extract() calls extract_markup().
"""

import bisect
import re
from typing import Dict, List, Optional, Set, Tuple

from uxw_model import Doc, Entry, Group, EMPTY_TEXT, clean, has_words

BLOCK = {"p", "div", "li", "ul", "ol", "section", "article", "td", "tr", "table", "blockquote", "pre"}
VOID = {"input", "br", "img", "hr", "meta", "link", "source", "area", "col", "embed", "param", "track", "wbr"}
TAG = re.compile(r'<!--.*?-->|<(/?)([A-Za-z][\w.:-]*)((?:[^<>"\'{]|"[^"]*"|\'[^\']*\'|'
                 r'\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})*)>', re.S)
ERR_CLS = re.compile(r"error|invalid|danger|alert|warning|failure", re.I)
OK_CLS = re.compile(r"success|info", re.I)
EMPTY_CLS = re.compile(r"empty|no-?results|zero-state|blank-slate", re.I)
EMPTY_TEXT = re.compile(r"^(?:no [\w ,-]{1,40}(?: yet| found| available| here| to show| to display| to see)"
                        r"|no (?:results|data|items|matches)\b[\w ]*|nothing (?:here|to \w+)(?: yet)?"
                        r"|you (?:have|don['’]t have|haven['’]t) [\w ]{0,30}(?:yet|no \w+))\W*$", re.I)
CODE_CALL = re.compile(r"""\b(?:toast\.error|setError|showError|alert|notify\.error|message\.error|addError|"""
                       r"""setErrorMessage|error|errorMessage|errorText|helperText)\s*(?:\(\s*|[:=]\s*)"""
                       r"""(["'`])((?:\\.|(?!\1)[^\n\\])+)\1""")
INPUT_TAGS = {"input", "textarea", "select", "textfield", "textinput", "inputtext", "textarea"}
SKIP_TYPES = {"hidden", "submit", "button", "reset", "image", "checkbox", "radio", "range", "file", "color"}


def parse_attrs(s: str) -> Dict[str, Optional[str]]:
    """Attribute map; None marks a dynamic value (JSX expression or Vue binding)."""
    out: Dict[str, Optional[str]] = {}
    i, n = 0, len(s)
    while i < n:
        m = re.compile(r"[^\s=/>]+").match(s, i)
        if not m:
            i += 1
            continue
        name, i = m.group(0), m.end()
        while i < n and s[i].isspace():
            i += 1
        if i >= n or s[i] != "=":
            out[name.lstrip(":@")] = "" if not name[0] in ":@" else None
            continue
        i += 1
        while i < n and s[i].isspace():
            i += 1
        val: Optional[str] = None
        if i < n and s[i] in "\"'":
            j = s.find(s[i], i + 1)
            j = n if j < 0 else j
            val = s[i + 1:j]
            i = j + 1
            if name[0] in ":@" or name.startswith("v-"):
                val = None
        elif i < n and s[i] == "{":
            depth, j = 0, i
            while j < n:
                depth += (s[j] == "{") - (s[j] == "}")
                j += 1
                if depth == 0:
                    break
            inner = s[i + 1:j - 1].strip()
            lit = re.fullmatch(r"""(["'`])((?:(?!\1).)*)\1""", inner)
            val = lit.group(2) if lit and "${" not in inner else None
            i = j
        else:
            m2 = re.compile(r"[^\s>]+").match(s, i)
            val = m2.group(0) if m2 else ""
            i = m2.end() if m2 else i
        out[name.lstrip(":@")] = val
    return out


def ukind_of(tag: str, attrs: Dict[str, Optional[str]]) -> Optional[str]:
    t, cls = tag.lower(), (attrs.get("class") or attrs.get("className") or "")
    if t.endswith("button") or attrs.get("role") == "button" or (
            t in ("a", "link", "navlink", "router-link", "routerlink", "nuxt-link") and re.search(r"\bbtn|button", cls)):
        return "button"
    if t in ("a", "link", "navlink", "router-link", "routerlink", "nuxt-link"):
        return "link"
    if t in ("label", "legend", "formlabel"):
        return "label"
    if re.fullmatch(r"h[1-6]", t):
        return "heading"
    return None


def extract_markup(src: str, name: str, fmt: str, doc: Doc) -> None:
    nl = [i for i, c in enumerate(src) if c == "\n"]
    line_of = lambda p: bisect.bisect_left(nl, p) + 1
    root = Group()
    stack: List[Group] = [root]
    chunks: List[Tuple[int, str]] = [(0, src)] if fmt in ("jsx", "tsx") else []
    pos = 0
    ntags = 0
    while True:
        m = TAG.search(src, pos)
        end = m.start() if m else len(src)
        seg = src[pos:end]
        text = clean(seg)
        if text and has_words(text) and not re.search(r";|=>|&&|\|\||^[})\]]|[({]$", text):
            top = stack[-1]
            lines_at = line_of(pos + len(seg) - len(seg.lstrip()))
            add_text(doc, name, stack, text, lines_at)
        if not m:
            break
        pos = m.end()
        if not m.group(2):
            continue
        ntags += 1
        closing, tag, attr_s = m.group(1), m.group(2), m.group(3)
        low = tag.lower()
        if closing:
            for k in range(len(stack) - 1, 0, -1):
                if stack[k].tag == tag:
                    del stack[k:]
                    break
            continue
        self_close = attr_s.rstrip().endswith("/") or low in VOID
        attrs = parse_attrs(attr_s.rstrip("/ \n\t"))
        if low in ("script", "style") and not self_close:
            close = re.compile(r"</%s\s*>" % low, re.I).search(src, pos)
            stop = close.start() if close else len(src)
            if low == "script":
                chunks.append((pos, src[pos:stop]))
            pos = close.end() if close else len(src)
            continue
        handle_open(doc, name, stack, tag, low, attrs, line_of(m.start()), self_close)
    doc.tags = ntags
    seen: Set[int] = set()
    for off, chunk in chunks:
        for c in CODE_CALL.finditer(chunk):
            if off + c.start() in seen:
                continue
            seen.add(off + c.start())
            t = clean(c.group(2))
            if has_words(t):
                doc.entries.append(Entry(name, line_of(off + c.start(2)), t, "error", group=Group([t])))


def add_text(doc: Doc, name: str, stack: List[Group], text: str, line: int) -> None:
    kind: Optional[str] = None
    err_g = next((g for g in reversed(stack) if g.err), None)
    emp_g = next((g for g in reversed(stack) if g.empty), None)
    idx = next((i for i in range(len(stack) - 1, 0, -1) if stack[i].ukind), 0)
    uk = stack[idx] if idx else None
    if uk and uk.ukind in ("button", "link") and any(g.tag.lower() in BLOCK for g in stack[idx + 1:]):
        uk = None  # a card wrapped in a link: its paragraphs are body text, not the link label
    if uk and uk.ukind in ("button", "link", "label"):
        kind = uk.ukind
    elif err_g:
        kind = "error"
    elif emp_g:
        kind = "empty"
    elif uk:
        kind = "heading"
    else:
        kind = "text"
    group = err_g if kind == "error" else None
    if kind in ("text", "heading") and EMPTY_TEXT.match(text):
        kind = "empty"
    if kind == "empty":
        group = emp_g or (stack[-2] if len(stack) >= 2 else stack[-1])
    ctx = ""
    if kind == "button":
        ctx = next((" ".join(g.ctx[-3:]) for g in reversed(stack[:-1]) if g.ctx), "")
    href = next((g.href for g in reversed(stack) if getattr(g, "href", "")), "") if kind == "link" else ""
    danger = kind == "button" and any(g.danger for g in stack)
    doc.dynamic += "{x}" in text
    for g in stack:
        g.texts.append(text)
        if kind not in ("button", "link"):
            g.ctx.append(text)
    entry = Entry(name, line, text, kind, ctx=ctx, href=href, group=group, danger=danger)
    entry.head = doc.last_heading
    if kind == "heading":
        doc.last_heading = text
    doc.entries.append(entry)


def handle_open(doc: Doc, name: str, stack: List[Group], tag: str, low: str,
                attrs: Dict[str, Optional[str]], line: int, self_close: bool) -> None:
    cls = " ".join(str(attrs.get(k) or "") for k in ("class", "className", "id", "role", "data-testid", "aria-live"))
    g = Group()
    g.tag, g.ukind = tag, ukind_of(tag, attrs)
    g.err = bool(ERR_CLS.search(cls)) and not OK_CLS.search(cls) and g.ukind != "button"
    g.empty = bool(EMPTY_CLS.search(cls))
    g.danger = bool(re.search(r"danger|destructive|delete", str(attrs.get("class") or attrs.get("className") or ""), re.I))
    g.href = attrs.get("href") or attrs.get("to") or ""  # type: ignore[attr-defined]
    typ = (attrs.get("type") or "").lower()
    doc.dynamic += sum(1 for k in ("placeholder", "aria-label", "title", "label") if k in attrs and attrs[k] is None)
    is_action = g.ukind in ("button", "link") or (low == "input" and typ in ("submit", "button"))
    if is_action:
        for s in stack:
            s.actions += 1
    if low in ("label", "formlabel"):
        target = attrs.get("for") or attrs.get("htmlFor")
        if target:
            doc.label_for.add(target)
    if low == "input" and typ in ("submit", "button") and attrs.get("value"):
        doc.entries.append(Entry(name, line, clean(attrs["value"] or ""), "button", ctx="", danger=False))
    if low in INPUT_TAGS and typ not in SKIP_TYPES:
        ph = attrs.get("placeholder")
        if ph is not None or "placeholder" in attrs:
            labelled = any(attrs.get(k) is not None or k in attrs for k in
                           ("aria-label", "aria-labelledby", "ariaLabel", "title", "label"))
            wrapped = any(s.ukind == "label" and s.tag.lower() == "label" for s in stack)
            doc.inputs.append({"line": line, "id": attrs.get("id"), "name": attrs.get("name"), "ph": ph or "",
                               "labelled": labelled, "wrapped": wrapped, "key": ""})
            if ph:
                doc.entries.append(Entry(name, line, clean(ph), "placeholder"))
    if not self_close:
        stack.append(g)
