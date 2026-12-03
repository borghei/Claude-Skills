"""Title and wasted-keyword checks plus revised title/keyword field for listing_optimizer."""

import re

from listing_common import *  # noqa: F401,F403
from listing_common import HEURISTIC, SPECIAL_CHARS, STOP, finding, nbytes, phrase_regex, quote, stem, stems, tokens


def check_title(listing, lim, plat):
    out = []
    t = listing["title"]
    front = lim.get("title_front_chars", 80)
    bad = sorted({c for c in t if c in SPECIAL_CHARS})
    if bad:
        out.append(finding("title-formula", "title", f'special characters {" ".join(bad)} in "{quote(t)}"',
                           "titles with symbols are rejected or stripped; marketplace style guides restrict them (internal heuristic; check the current style guide)",
                           f"Remove {' '.join(bad)} from the title."))
    brand_st = set(stems(listing["brand"] or ""))
    caps = [w for w in re.findall(r"[^\W\d_]{4,}", t) if w.isupper() and not (stem(w.lower()) in brand_st)]
    if caps:
        out.append(finding("title-formula", "title", f'ALL CAPS words: {", ".join(caps)}',
                           "all-caps words read as shouting and are restricted by title style guides (internal heuristic)",
                           "Use Title Case: " + ", ".join(w.capitalize() for w in caps) + "."))
    counts = {}
    for w in stems(t):
        if w not in STOP and len(w) > 1:
            counts[w] = counts.get(w, 0) + 1
    rep = sorted(w for w, c in counts.items() if c > 2)
    if rep:
        out.append(finding("title-formula", "title", f'word repeated more than twice: {", ".join(rep)}',
                           "repeating a word in the title adds no ranking and looks like stuffing (internal heuristic)",
                           f"Keep each of {', '.join(rep)} once or twice."))
    brand = listing["brand"]
    if brand and plat == "amazon" and not t.lower().startswith(brand.lower()):
        out.append(finding("title-formula", "title", f'brand "{brand}" is not first in "{quote(t, 50)}"',
                           "Amazon titles conventionally lead with the brand (internal heuristic; confirm in the category style guide)",
                           f"Start the title with \"{brand}\"."))
    targets = listing["targets"]
    if targets:
        pst = stems(targets[0])
        head = set(stems(t[:front]))
        full = set(stems(t))
        if pst and all(w in full for w in pst) and not all(w in head for w in pst):
            out.append(finding("title-formula", "title", f'primary keyword "{targets[0]}" starts after character {front}',
                               f"the first {front} characters are what shoppers and the ranking see first (internal heuristic, configurable title_front_chars)",
                               f"Move \"{targets[0]}\" into the first {front} characters."))
    return out


def check_wasted(listing, lim, plat, texts):
    out = []
    kws = listing["keywords"]
    if not kws:
        return out
    seen, dup = set(), []
    for k in kws:
        key = " ".join(stems(k))
        if key in seen:
            dup.append(k)
        seen.add(key)
    for k in dup:
        out.append(finding("wasted-keyword", "keywords", f'"{k}" appears more than once',
                           "a repeated keyword uses space and adds no extra match (internal heuristic)",
                           f"Delete the repeat of \"{k}\"."))
    if "keywords_max_bytes" in lim:  # backend search terms: indexed words are one pool
        visible = set()
        for f, text in texts.items():
            if f != "keywords":
                visible.update(stems(text))
        words = [w for w in tokens(" ".join(kws)) if w not in STOP]
        seen_w, wasted_vis, wasted_rep = set(), [], []
        for w in words:
            s = stem(w)
            if s in visible:
                wasted_vis.append(w)
            elif s in seen_w:
                wasted_rep.append(w)
            seen_w.add(s)
        wasted_vis = sorted(set(wasted_vis))
        if wasted_vis:
            n = sum(nbytes(w) + 1 for w in wasted_vis)
            out.append(finding("wasted-keyword", "keywords",
                               f"already in your title, bullets or description: {', '.join(wasted_vis)} (about {n} bytes)",
                               "words already in visible fields are indexed there; repeating them in backend terms wastes bytes (internal heuristic; Amazon guidance says not to repeat)",
                               f"Delete {', '.join(wasted_vis)} from the backend field and spend the {n} bytes on terms not in your copy."))
        wasted_rep = sorted(set(wasted_rep))
        if wasted_rep and not dup:
            out.append(finding("wasted-keyword", "keywords", f"word repeated: {', '.join(wasted_rep)}",
                               "each word needs to appear once in backend terms (internal heuristic)",
                               f"Keep one copy of {', '.join(wasted_rep)}."))
        raw = listing["keywords_raw"] or ""
        if "," in raw or ";" in raw:
            out.append(finding("wasted-keyword", "keywords", f'separators in "{quote(raw)}"',
                               "commas and semicolons spend bytes; a space separates backend terms (internal heuristic)",
                               "Replace the commas with single spaces."))
    if "tags_max_count" in lim and "keywords_max_bytes" not in lim and plat == "etsy":
        free = lim["tags_max_count"] - len(kws)
        if free > 0:
            out.append(finding("wasted-keyword", "tags", f"{len(kws)} of {lim['tags_max_count']} tag slots used",
                               f"each unused slot is a search phrase you can match; {plat} allows {lim['tags_max_count']} (internal heuristic on use, limit from {lim['source']})",
                               f"Fill {free} more tag(s) with phrases from your uncovered target keywords."))
    return out


# ---------------------------------------------------------------- revision

def clean_claims(text, categories):
    for spec in categories.values():
        for ph in spec["phrases"]:
            if isinstance(ph, str) and ph.strip():
                text = re.sub(r"(?<!\w)" + re.escape(ph) + r"(?!\w)", " ", text, flags=re.I)
    return text


def display_case(phrase):
    """Title-case a phrase the user typed in lowercase; leave mixed-case phrases alone."""
    if phrase != phrase.lower():
        return phrase
    return " ".join(w if w in STOP and i else w.capitalize() for i, w in enumerate(phrase.split()))


def revise_title(listing, lim, categories, rebuild):
    """Rebuild the title from brand, target keywords and clean parts of the original title."""
    if not rebuild:
        return listing["title"], [], False
    limit = min(lim["title_max"], lim.get("title_recommended", lim["title_max"]))
    sep = lim.get("title_separator", " - ")
    parts, seen, left_out = [], set(), []

    def add(piece):
        sts = stems(piece)
        if not [s for s in sts if s not in seen]:
            return
        if len(sep.join(parts + [piece])) > limit:
            left_out.append(piece)
            return
        parts.append(piece)
        seen.update(sts)

    brand = listing["brand"]
    if brand:
        add(brand)
    targets = listing["targets"] or []
    if targets:
        add(display_case(targets[0]))
    for seg in [s.strip() for s in re.split(r"\s[-\u2013\u2014|]\s|[,|:;/]", listing["title"]) if s.strip()]:
        raw_n = len(seg.split())
        seg = "".join(c for c in clean_claims(seg, categories) if c not in SPECIAL_CHARS)
        kept, local = [], {w.lower() for part in parts for w in part.split()}
        for w in seg.split():
            if not stems(w) or w.lower() in local:
                continue
            if w.isupper() and len(w) > 3 and not (brand and w.lower() in brand.lower()):
                w = w.capitalize()
            kept.append(w)
            local.add(w.lower())
        while kept and kept[0].lower() in STOP:
            kept.pop(0)
        while kept and kept[-1].lower() in STOP:
            kept.pop()
        nonstop = [w for w in kept if w.lower() not in STOP]
        if kept and (len(kept) == raw_n or (len(nonstop) >= 2 and len(kept) * 2 >= raw_n)):
            add(" ".join(kept))
    for kw in targets[1:]:
        add(display_case(kw))
    return sep.join(parts), left_out, True


def revise_keywords(listing, lim, plat, revised_title, categories):
    kws = listing["keywords"] or []
    targets = listing["targets"] or []
    notes = []
    if "keywords_max_bytes" in lim:
        visible = set(stems(revised_title))
        for key in ("bullets", "description"):
            v = listing[key]
            if v:
                visible.update(stems(" ".join(v) if isinstance(v, list) else v))
        cands = [w for kw in targets for w in tokens(kw)] + [w for k in kws for w in tokens(k)]
        out, used, size = [], set(), 0
        for w in cands:
            s = stem(w)
            if w in STOP or s in visible or s in used or clean_claims(w, categories).strip() == "":
                continue
            add = nbytes(w) + (1 if out else 0)
            if size + add > lim["keywords_max_bytes"]:
                notes.append(f"stopped at {size} of {lim['keywords_max_bytes']} bytes; \"{w}\" and later terms did not fit")
                break
            out.append(w)
            used.add(s)
            size += add
        text = " ".join(out)
        if not out:
            notes.append("every term you supplied already appears in the visible fields; add new search terms from your research")
        return {"field": lim["keywords_field"], "value": text, "size": f"{nbytes(text)}/{lim['keywords_max_bytes']} bytes", "notes": notes}
    out, used = [], set()
    tag_max, count_max = lim.get("tag_max", 10 ** 9), lim.get("tags_max_count", 10 ** 9)
    for t in [k for k in targets] + kws:
        key = " ".join(stems(t))
        if not key or key in used:
            continue
        if len(t) > tag_max:
            notes.append(f"\"{t}\" is {len(t)} chars, over the {tag_max} limit; shorten it by hand")
            continue
        if clean_claims(t, categories).strip() == "":
            continue
        if len(out) >= count_max:
            notes.append(f"more terms than the {count_max} tag limit; dropped \"{t}\" and later ones")
            break
        out.append(t.lower() if plat == "etsy" else t)
        used.add(key)
    text = ", ".join(out)
    return {"field": lim["keywords_field"], "value": text, "size": f"{len(out)}/{count_max} tags", "notes": notes}
