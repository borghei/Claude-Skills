"""Theme and phrase mining for review_miner.py (no CLI)."""

import re
from collections import Counter, defaultdict

from review_lexicon import BANDS, STOP, CATEGORY_USE


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\s{2,}|\n", text)
    return [s.strip() for s in parts if len(re.findall(r"[A-Za-z']+", s)) >= 3]


def key_text(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def cite(r):
    parts = [r["source"], f"{r['rating']:g}/5" if r["rating"] is not None else "no rating"]
    if r["date"]:
        parts.append(r["date"])
    return ", ".join(parts)


def clip(s, n=200):
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "..."


BAND_PRIORITY = {
    "pains": ("negative", "mixed", "unrated", "positive"),
    "outcomes": ("positive", "mixed", "unrated", "negative"),
    "objections": ("negative", "mixed", "unrated", "positive"),
}


NEGATED = re.compile(r"\b(not|isn'?t|wasn'?t|aren'?t|never|without|nothing|hardly)\s+(\w+\s+){0,2}$", re.I)
PRAISE = re.compile(r"\b(great|good|fair|reasonable|worth|value|affordable|cheap|fine)\b", re.I)


def _objection_hit(rx, s):
    """First match not negated ("not expensive") and not praise ("great pricing")."""
    for m in rx.finditer(s):
        starts_neg = m.group(0).lower().startswith(("not ", "no "))
        if not starts_neg and (NEGATED.search(s[:m.start()]) or re.match(r"\s*(not|never)\b", s[m.end():], re.I)):
            continue
        if PRAISE.search(s[max(0, m.start() - 25):m.end() + 25]) and not re.search(r"\bnot (a )?(great|good|worth|fair)", s, re.I) \
                and re.search(r"\b(great|good|fair|reasonable|worth|value|affordable)\s+(\w+\s+)?(pric\w+|value)|\b(pric\w+|cost)\s+(is|was)?\s*(fair|great|good|reasonable|worth)|\bfor the price\b", s, re.I):
            continue
        return m
    return None


def mine_themes(reviews, category, themes, min_theme):
    compiled = [(label, re.compile(rx, re.I)) for label, rx in themes]
    hits = defaultdict(dict)  # label -> review index -> (sentence)
    for i, r in enumerate(reviews):
        if category == "outcomes" and r["band"] == "negative":
            continue
        for s in sentences(r["text"]):
            for label, rx in compiled:
                m = rx.search(s) if category != "objections" else _objection_hit(rx, s)
                if m:
                    if label == "support that answers" and re.search(r"\b(never|slow|unresponsive|no reply|didn'?t|not)\b", s, re.I):
                        continue
                    cur = hits[label].get(i)
                    if cur is None or abs(len(s) - 90) < abs(len(cur) - 90):
                        hits[label][i] = s
    out = []
    for label, per in hits.items():
        split = Counter(reviews[i]["band"] for i in per)
        order = BAND_PRIORITY[category]
        idx = sorted(per, key=lambda i: (order.index(reviews[i]["band"]), abs(len(per[i]) - 90)))
        ev = [{"quote": clip(per[i]), "cite": cite(reviews[i]), "line": reviews[i]["line"]} for i in idx[:2]]
        out.append({
            "theme": label, "reviews": len(per),
            "by_band": {b: split.get(b, 0) for b in BANDS if split.get(b, 0)},
            "strength": "recurring" if len(per) >= min_theme else f"anecdote (under {min_theme} reviews)",
            "evidence": ev, "use_in_copy": CATEGORY_USE[category],
        })
    out.sort(key=lambda t: (-t["reviews"], t["theme"]))
    return out


def mine_phrases(reviews, min_phrase, brand_words):
    edge_stop = STOP - {"up", "out"}
    grams = defaultdict(lambda: {"idx": set(), "ex": {}})
    for i, r in enumerate(reviews):
        for s in sentences(r["text"]):
            toks = re.findall(r"[a-z0-9']+(?:-[a-z0-9']+)*", s.lower())
            for n in (4, 3, 2):
                for k in range(len(toks) - n + 1):
                    g = toks[k:k + n]
                    if g[0] in edge_stop or g[-1] in edge_stop or any(t.isdigit() for t in g):
                        continue
                    if any(b in g for b in brand_words):
                        continue
                    ph = " ".join(g)
                    grams[ph]["idx"].add(i)
                    grams[ph]["ex"].setdefault(i, s)
    cand = [(ph, d) for ph, d in grams.items() if len(d["idx"]) >= min_phrase]
    cand.sort(key=lambda x: (-len(x[0].split()), -len(x[1]["idx"]), x[0]))
    kept = []
    for ph, d in cand:
        n = len(d["idx"])
        if any(ph in k["phrase"] and n <= k["reviews"] * 1.25 for k in kept):
            continue
        split = Counter(reviews[i]["band"] for i in d["idx"])
        idx = min(d["idx"], key=lambda i: (BAND_PRIORITY["outcomes"].index(reviews[i]["band"]), len(d["ex"][i])))
        kept.append({
            "phrase": ph, "reviews": n,
            "by_band": {b: split.get(b, 0) for b in BANDS if split.get(b, 0)},
            "evidence": {"quote": clip(d["ex"][idx]), "cite": cite(reviews[idx]), "line": reviews[idx]["line"]},
        })
    kept.sort(key=lambda k: (-k["reviews"], -len(k["phrase"].split()), k["phrase"]))
    return kept[:10]
