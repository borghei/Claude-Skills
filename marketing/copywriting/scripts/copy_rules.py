#!/usr/bin/env python3
"""Shared rules for the copywriting tools: page parsing, CTA and line rewrites.

Imported by page_copy_auditor.py, cta_optimizer.py and headline_scorer.py.
Every rewrite is built from words found in the user's own copy; where a fact
only the user knows is needed (a number, a customer name), the rewrite says so
in [brackets] instead of inventing it.
"""

import re
from collections import Counter
from html import unescape
from html.parser import HTMLParser

STOPWORDS = set("""
a an the and or but if then so to of in on at by for with from into onto over under as is are was were be been
being am do does did done have has had having it its it's this that these those there here what which who whom
whose when where why how all any both each few more most other some such no nor not only own same than too very
can will just should could would may might must shall about above after again against before below between
during out off up down further once your you you're yours yourself we our ours us we're they them their i me my
he she his her him one every get gets got make makes made use uses used also than via per new now
""".split())

# Words that sound like copy but say nothing (internal heuristic list).
BUZZWORDS = [
    "innovative", "cutting-edge", "cutting edge", "best-in-class", "best in class", "world-class", "world class",
    "industry-leading", "industry leading", "state-of-the-art", "state of the art", "next-generation",
    "next generation", "next-gen", "revolutionary", "game-changing", "game-changer", "game changer",
    "seamless", "seamlessly", "robust", "synergy", "synergies", "holistic", "leverage", "leverages",
    "leveraging", "utilize", "utilizes", "empower", "empowers", "empowering", "unparalleled",
    "disruptive", "paradigm", "turnkey", "end-to-end", "one-stop", "best-of-breed", "mission-critical",
    "unlock your potential", "take it to the next level", "solutions",
]

# Labels that do not say what the visitor gets.
VAGUE_CTAS = {
    "learn more", "read more", "more info", "more information", "find out more", "discover more", "see more",
    "details", "click here", "here", "submit", "send", "continue", "go", "next", "enter", "ok", "okay",
    "get started", "start", "start now", "sign up", "signup", "sign up now", "register", "subscribe", "join",
    "join now", "contact us", "contact", "buy now", "buy", "try it", "try now", "try", "download", "request",
    "explore", "discover", "learn", "apply", "apply now", "go now", "view", "view more", "shop now", "order now",
}

ACTION_VERBS = set("""
start get create build try book see join claim unlock download access activate schedule reserve compare
calculate find check send grab watch request reconcile match automate track plan save cut ship launch hire
publish import export connect sync upgrade buy order shop talk call chat apply register subscribe sign
explore discover learn read view continue submit generate run test preview open close reduce grow boost
increase stop fix design write send
""".split())

RISK_REVERSAL = [
    (re.compile(r"cancel\s*(at\s*)?any\s*time"), "cancel anytime"),
    (re.compile(r"no\s+(credit\s+)?card(\s+(is\s+)?(required|needed))?"), "no card required"),
    (re.compile(r"money\s*back"), "money-back"),
    (re.compile(r"\bguarantee[ds]?\b"), "guarantee"),
    (re.compile(r"\b(full|\d+\s*days?)\s+refunds?\b|\brefund\s+(guarantee|policy|window)\b|\bno\s+questions\s+asked\b"), "refund"),
    (re.compile(r"\bfree\s+(\d+\s*days?\s+)?trial\b|\b\d+\s*days?\s+free\s+trial\b"), "free trial"),
    (re.compile(r"\brisk\s*free\b"), "risk-free"),
    (re.compile(r"\bno\s+(long\s*term\s+)?(contracts?|commitments?|obligations?|lock\s*in)\b"), "no commitment"),
    (re.compile(r"\bfree\s+(plan|forever|tier)\b"), "free plan"),
]

SOCIAL_PROOF = [
    (re.compile(r"\b(trusted|used|loved|chosen)\s+by\b"), "trusted by"),
    (re.compile(r"\b[\d,.]+\s*\+?\s*k?\s*(teams|companies|customers|users|businesses|brands|stores|clinics|agencies|developers|people)\b"), "customer count"),
    (re.compile(r"\b[1-5](\.\d)?\s*(/\s*5|out of 5|stars?)\b|★"), "rating"),
    (re.compile(r"[\"“][^\"”]{12,}[\"”]\s*[—–-]{1,2}\s*[A-Z]"), "attributed quote"),
    (re.compile(r"\b\d+\s*(reviews|ratings)\b"), "review count"),
]

METRIC_RE = re.compile(
    r"(\$\s?\d[\d,.]*\s*(k|m|/\s*\w+)?|\d[\d,.]*\s*%|\d[\d,.]*\s*x\b|\bin\s+\d+\s*(seconds?|minutes?|hours?|days?|weeks?)"
    r"|\d[\d,.]*\s*(seconds?|minutes?|hours?|days?|weeks?|months?))", re.IGNORECASE)
PRICE_RE = re.compile(r"\$\s?\d[\d,.]*(\s*/\s*(mo|month|user|seat|year|yr))?", re.IGNORECASE)
TRIAL_DAYS_RE = re.compile(r"(\d+)\s*-?\s*days?\s+(free\s+)?trial|free\s+(\d+)\s*-?\s*days?\s+trial", re.IGNORECASE)
RARE_BIGRAMS = set("qw wq zx xz xc cv vb bv jk kj qe qr qt qy qs qd qf qg qh qj qk ql qz qx qc qv qb qn qm wx xw jq jx "
                   "jz vq vx vz zj fq gq gx hx kx kz mx px pq sx zq bq cx dx fx fz jv jw kq lq lx mq mz nq nx pz tq "
                   "tx vj vk vm vn vp vw wv wz xj xk xq xv yq zf zv sdf hj fj dj".split())


def gibberish_share(tokens: list) -> float:
    """Share of 3+ letter tokens that contain a letter pair English almost never uses."""
    toks = [t.lower() for t in tokens if len(t) >= 3]
    if not toks:
        return 0.0
    bad = sum(1 for t in toks if any(t[i:i + 2] in RARE_BIGRAMS for i in range(len(t) - 1))
              or not re.search(r"[aeiouy]", t))
    return bad / len(toks)


WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’-]*")


def norm(text: str) -> str:
    """Lowercase, unify dashes, apostrophes and spaces so variants match."""
    t = unescape(text).replace(" ", " ").replace("’", "'")
    t = re.sub(r"[‐-―-]", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", unescape(text).replace(" ", " ")).strip()


def sentences(text: str) -> list:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", clean(text))
    return [p.strip() for p in parts if len(WORD_RE.findall(p)) >= 1]


def words(text: str) -> list:
    return WORD_RE.findall(text)


# ----------------------------------------------------------------- page parsing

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


# ----------------------------------------------------------------- context from the user's copy

def key_phrase(blocks: list) -> str:
    """The product phrase the page repeats most (a two-word phrase if one recurs)."""
    h1 = " ".join(t for tag, t, _ in blocks if tag == "h1").lower()
    bigrams, unigrams, original = Counter(), Counter(), {}
    buzz = {b for b in BUZZWORDS if " " not in b}
    for tag, text, _ in blocks:
        for sent in re.split(r"[.!?,;:()\n|—–]", text):
            toks = words(sent)
            for i, w in enumerate(toks):
                lw = w.lower().strip("'’")
                ok = lw not in STOPWORDS and lw not in buzz and len(lw) > 2 and lw not in ACTION_VERBS
                if ok:
                    unigrams[lw] += 1
                    original.setdefault(lw, w)
                if i + 1 < len(toks):
                    lw2 = toks[i + 1].lower().strip("'’")
                    if ok and lw2 not in STOPWORDS and lw2 not in buzz and len(lw2) > 2 and lw2 not in ACTION_VERBS:
                        k = f"{lw} {lw2}"
                        bigrams[k] += 1
                        original.setdefault(k, f"{w} {toks[i + 1]}")
    ranked = sorted(bigrams.items(), key=lambda kv: (-(kv[1] + (2 if kv[0] in h1 else 0)), kv[0]))
    if ranked and ranked[0][1] >= 2:
        return original[ranked[0][0]]
    ranked_u = sorted(unigrams.items(), key=lambda kv: (-(kv[1] + (2 if kv[0] in h1 else 0)), kv[0]))
    if ranked_u and ranked_u[0][1] >= 2:
        return original[ranked_u[0][0]]
    # Fall back to the first two content words of the headline
    for tag, text, _ in blocks:
        if tag == "h1":
            toks = [w for w in words(text) if w.lower() not in STOPWORDS and w.lower() not in buzz
                    and w.lower() not in ACTION_VERBS and len(w) > 2]
            if toks:
                if words(text)[0] == toks[0] and not toks[0].isupper():
                    toks[0] = toks[0].lower()  # capitalised only because it starts the headline
                return " ".join(toks[:2])
    return ""


def page_context(blocks: list, product: str = "", offer: str = "", brand: str = "") -> dict:
    full = " ".join(t for _, t, _ in blocks)
    n = norm(full)
    ctx = {"product": product or key_phrase(blocks), "offer": offer, "trial_days": "", "price": "", "metric": "",
           "brand": brand, "outcome": ""}
    if ctx["product"]:
        for pat in (r"\b([A-Za-z]+)\s+()" + re.escape(ctx["product"]), r"\b([A-Za-z]+)\s+(\w+\s+)" + re.escape(ctx["product"])):
            for m in re.finditer(pat, full, re.I):
                if m.group(1).lower() in ACTION_VERBS:
                    ctx["outcome"] = f"{m.group(1).capitalize()} {m.group(2)}{ctx['product']}"
                    break
            if ctx["outcome"]:
                break
    if not offer:
        if re.search(r"\btrial\b", n):
            ctx["offer"] = "trial"
        elif re.search(r"\bdemo\b", n):
            ctx["offer"] = "demo"
        else:
            m = re.search(r"\b(checklist|template|guide|ebook|e book|report|playbook|quote|consultation|audit)\b", n)
            ctx["offer"] = m.group(1).replace("e book", "ebook") if m else ""
    m = TRIAL_DAYS_RE.search(full)
    if m:
        ctx["trial_days"] = m.group(1) or m.group(3)
    m = PRICE_RE.search(full)
    if m:
        ctx["price"] = clean(m.group(0))
    m = METRIC_RE.search(full)
    if m:
        ctx["metric"] = clean(m.group(0))
    return ctx


# ----------------------------------------------------------------- CTA judgement and rewrite

def _offer_cta(ctx: dict, kind: str) -> str:
    product = ctx.get("product") or "[your product]"
    offer = ctx.get("offer", "")
    days = ctx.get("trial_days", "")
    if offer == "trial":
        return f"Start my free {days}-day trial" if days else "Start my free trial"
    if offer == "demo":
        return f"Book my {product} demo"
    if offer in ("checklist", "template", "guide", "ebook", "report", "playbook"):
        return f"Get the {product} {offer}" if product.lower() not in offer else f"Get the {offer}"
    if offer in ("quote", "consultation", "audit"):
        return f"Get my {product} {offer}"
    if kind == "buy" and ctx.get("price"):
        return f"Get {product} for {ctx['price']}"
    return f"Try {product} free" if kind == "signup" else f"Get my {product} plan"


def rewrite_cta(text: str, ctx: dict) -> str:
    n = norm(text).strip(" .!>→")
    product = ctx.get("product") or "[your product]"
    if n in ("learn more", "read more", "more info", "more information", "find out more", "discover more",
             "see more", "details", "explore", "discover", "learn", "view", "view more", "click here", "here"):
        return f"See how {ctx['brand']} handles {product}" if ctx.get("brand") else f"See {product} step by step"
    if n in ("contact us", "contact"):
        return f"Ask a {product} question" if ctx.get("offer") != "demo" else f"Book my {product} demo"
    if n in ("buy now", "buy", "shop now", "order now"):
        return _offer_cta(ctx, "buy") if ctx.get("price") else f"Get {product} now"
    if n in ("download",):
        return f"Download the {product} {ctx['offer']}" if ctx.get("offer") in ("checklist", "template", "guide",
                                                                                 "ebook", "report", "playbook") \
            else f"Download {product}"
    if n in ("sign up", "signup", "sign up now", "register", "join", "join now", "get started", "start", "start now",
             "try", "try it", "try now", "subscribe", "apply", "apply now"):
        return _offer_cta(ctx, "signup")
    return _offer_cta(ctx, "submit")


def judge_cta(text: str) -> list:
    """Reasons a CTA label is weak; empty list means it is specific."""
    n = norm(text).strip(" .!>→")
    toks = words(text)
    reasons = []
    if not toks:
        return ["empty label"]
    if n in VAGUE_CTAS:
        reasons.append("vague label: it names an action but not what the visitor gets")
    elif toks[0].lower() not in ACTION_VERBS:
        reasons.append(f"does not start with an action verb ('{toks[0]}')")
    elif len(toks) < 2:
        reasons.append("one word: add what the visitor gets")
    if len(toks) > 8:
        reasons.append(f"{len(toks)} words: a button label over 8 words is read as a sentence (internal heuristic)")
    return reasons


# ----------------------------------------------------------------- line rewrites

_REPLACE = [
    (r"\bin order to\b", "to"), (r"\butili[sz]e[sd]?\b", "use"), (r"\bleverag(e|es|ing)\b", "use"),
    (r"\bfacilitate[sd]?\b", "help"), (r"\bempower(s|ing)? you to\b", ""), (r"\bempower(s|ing)?\b", "help"),
    (r"\bunlock your potential\b", ""), (r"\btake it to the next level\b", ""),
    (r"\b(in )?a seamless way\b", ""), (r"\bseamless(ly)?\b", ""), (r"\bend-to-end\b", ""),
]
_DROP = [b for b in BUZZWORDS if b not in ("leverage", "leverages", "leveraging", "utilize", "utilizes", "empower",
                                          "empowers", "empowering", "seamless", "seamlessly", "solutions",
                                          "unlock your potential", "take it to the next level", "end-to-end")]


def _tidy(s: str) -> str:
    s = re.sub(r"\b(a|an|the)\s*,\s*", r"\1 ", s, flags=re.I)
    s = re.sub(r"\s*\bwith (a|an|the)\s+(experience|approach|way)\b", "", s, flags=re.I)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"\b(and|or|,)\s*(,|and|or)\b", r"\1", s)
    s = re.sub(r"\ban ([bcdfghjklmnpqrstvwxyz])", r"a \1", s, flags=re.I)
    s = re.sub(r"\ba ([aeiou])", r"an \1", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;")
    return s[:1].upper() + s[1:] if s else s


def rewrite_line(line: str, ctx: dict) -> str:
    """Strip buzzwords and turn company-first phrasing into reader-first phrasing."""
    s = clean(line)
    for pat, rep in _REPLACE:
        s = re.sub(pat, rep, s, flags=re.I)
    for b in sorted(_DROP, key=len, reverse=True):
        s = re.sub(r"\b" + re.escape(b) + r"\b", "", s, flags=re.I)
    product = ctx.get("product", "")
    if product and product.lower() not in s.lower():
        s = re.sub(r"\b(our |the )?(software |technology |digital )?solutions?\b", product, s, count=1, flags=re.I)
    else:
        s = re.sub(r"\b(software |technology |digital )?solutions?\b", "", s, flags=re.I)
    # Company-first openings -> reader-first
    s = re.sub(r"^(at \w+,?\s*)?we (help|enable|allow) (you|[\w\s-]{1,30}?) (to )?(?=\w)", "", s, flags=re.I)
    s = re.sub(r"^our (platform|product|tool|software|app|team|service) (helps you |lets you |enables you to |allows you to )",
               "", s, flags=re.I)
    m = re.match(r"^our (platform|product|tool|software|app|service) (\w+?)(e?s) ", s, re.I)
    if m:
        s = m.group(2) + ("e" if m.group(3) == "es" and m.group(2)[-1] not in "aeiou" and not m.group(2).endswith(("sh", "ch", "x", "ss")) else "") + s[m.end() - 1:]
    s = re.sub(r"^we (provide|offer|deliver|build|create|bring) (you )?", "", s, flags=re.I)
    s = re.sub(r"^we are (a |an |the )?", "", s, flags=re.I)
    m = re.match(r"^we (use|built|make|bring|apply|combine) [\w\s,-]+? to (.+)$", s, re.I)
    if m:
        s = m.group(2).rstrip(" .!") + (f" with {ctx['brand']}" if ctx.get("brand") else "") + "."
    s = re.sub(r"\bour customers\b", "you", s, flags=re.I)
    s = re.sub(r"\bwe('ll| will) help you\b", "you'll", s, flags=re.I)
    return _tidy(s)


def split_long(sentence: str):
    """Split a long sentence at the joint nearest its middle, or None."""
    joints = [m for m in re.finditer(r",\s+(and|but|so|which|because|while)\s+|;\s+|\s+—\s+|,\s+(?=\w+ing\b)", sentence)]
    if not joints:
        return None
    mid = len(sentence) / 2
    j = min(joints, key=lambda m: abs(m.start() - mid))
    head = sentence[:j.start()].rstrip(" ,;—") + "."
    tail = sentence[j.end():].strip()
    conj = (j.group(1) or "").lower() if j.groups() else ""
    if conj == "which":
        tail = "It " + tail
    elif conj in ("because",):
        tail = "That's because " + tail
    return f"{head} {tail[:1].upper()}{tail[1:]}"


def shorten(sentence: str, limit: int = 30) -> str:
    """Cut a long sentence to its main clause, or split it in two."""
    if len(words(sentence)) <= limit:
        return sentence
    split = split_long(sentence)
    if split and all(len(words(p)) <= limit for p in re.split(r"(?<=\.)\s+", split)):
        return split
    m = None
    for m in re.finditer(r"\s+(that|which|who|with|because|while|so that)\s+|,\s+", sentence):
        if len(words(sentence[:m.start()])) >= 4:
            break
    if m and len(words(sentence[:m.start()])) >= 4:
        return sentence[:m.start()].rstrip(" ,") + "."
    return sentence


def brand_from_title(title: str) -> str:
    parts = [p.strip() for p in re.split(r"\s[|\-–—:]\s", title) if p.strip()]
    short = [p for p in parts if 1 <= len(p.split()) <= 2]
    return short[0] if short else ""
