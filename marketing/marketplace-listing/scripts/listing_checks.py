"""Limit, missing-field, claim and coverage checks for listing_optimizer."""

import re

from listing_common import *  # noqa: F401,F403
from listing_common import HEURISTIC, finding, nbytes, phrase_regex, quote, stems, tokens, stem


def field_texts(listing, lim):
    """Text of each indexed field, only for fields the user supplied."""
    attrs = listing["attributes"]
    mapping = {
        "title": listing["title"],
        "bullets": " ".join(listing["bullets"]) if listing["bullets"] else None,
        "description": listing["description"],
        "keywords": " ".join(listing["keywords"]) if listing["keywords"] else None,
        "attributes": " ".join(str(v) for v in attrs.values()) if attrs else None,
        "seo_title": listing["seo_title"],
        "seo_description": listing["seo_description"],
    }
    return {f: mapping[f] for f in lim["indexed_fields"] if mapping.get(f)}


def check_limits(listing, lim, plat):
    out = []
    src = lim["source"]
    t = listing["title"]
    if len(t) > lim["title_max"]:
        out.append(finding("over-limit", "title", f'{len(t)} chars: "{quote(t)}"',
                           f"{plat} title limit is {lim['title_max']} characters (source: {src}; check current guidelines)",
                           f"Cut {len(t) - lim['title_max']} characters; see the revised title below.", src))
    elif len(t) > lim.get("title_recommended", lim["title_max"]):
        out.append(finding("over-limit", "title", f'{len(t)} chars: "{quote(t)}"',
                           f"title longer than {lim['title_recommended']} characters is cut off or unreadable in results (configurable)",
                           f"Trim to {lim['title_recommended']} characters or fewer; see the revised title below."))
    bullets = listing["bullets"]
    if bullets is not None and "bullets_max_count" in lim:
        if len(bullets) > lim["bullets_max_count"]:
            out.append(finding("over-limit", "bullets", f"{len(bullets)} bullets",
                               f"{plat} allows {lim['bullets_max_count']} bullet points (source: {src}; check current guidelines)",
                               f"Merge or drop {len(bullets) - lim['bullets_max_count']} bullet(s).", src))
        elif len(bullets) < lim.get("bullets_recommended_count", 0):
            out.append(finding("missing-field", "bullets", f"{len(bullets)} bullets supplied",
                               f"{lim['bullets_recommended_count']} bullet slots exist; unused slots are unused search text",
                               f"Add {lim['bullets_recommended_count'] - len(bullets)} more benefit bullet(s) using your uncovered target keywords."))
        for i, b in enumerate(bullets, 1):
            if len(b) > lim.get("bullet_max", 10 ** 9):
                out.append(finding("over-limit", f"bullets[{i}]", f'{len(b)} chars: "{quote(b)}"',
                                   f"{plat} bullet limit is {lim['bullet_max']} characters (source: {src}; check current guidelines)",
                                   f"Shorten bullet {i} by {len(b) - lim['bullet_max']} characters.", src))
    d = listing["description"]
    if d and "description_max" in lim and len(d) > lim["description_max"]:
        out.append(finding("over-limit", "description", f"{len(d)} chars",
                           f"{plat} description limit is {lim['description_max']} characters (source: {src}; check current guidelines)",
                           f"Cut {len(d) - lim['description_max']} characters from the end.", src))
    for key in ("seo_title", "seo_description"):
        if listing[key] and len(listing[key]) > lim.get(key + "_max", 10 ** 9):
            out.append(finding("over-limit", key, f'{len(listing[key])} chars: "{quote(listing[key])}"',
                               f"{plat} {key.replace('_', ' ')} is cut off in search results past {lim[key + '_max']} characters (source: {src}; check current guidelines)",
                               f"Trim to {lim[key + '_max']} characters.", src))
    kws = listing["keywords"]
    if kws:
        if "keywords_max_bytes" in lim:
            raw = listing["keywords_raw"] or " ".join(kws)
            if nbytes(raw) > lim["keywords_max_bytes"]:
                out.append(finding("over-limit", "keywords", f"{nbytes(raw)} bytes: \"{quote(raw)}\"",
                                   f"{plat} {lim['keywords_field']} limit is {lim['keywords_max_bytes']} bytes, not characters (source: {src}; check current guidelines)",
                                   f"Cut {nbytes(raw) - lim['keywords_max_bytes']} bytes; see the revised keyword field below.", src))
        if "tags_max_count" in lim and len(kws) > lim["tags_max_count"]:
            out.append(finding("over-limit", "tags", f"{len(kws)} tags",
                               f"{plat} allows {lim['tags_max_count']} tags (source: {src}; check current guidelines)",
                               f"Drop {len(kws) - lim['tags_max_count']} tag(s); see the revised tags below.", src))
        for tag in kws if "tag_max" in lim else []:
            if len(tag) > lim["tag_max"]:
                out.append(finding("over-limit", "tags", f'{len(tag)} chars: "{tag}"',
                                   f"{plat} tag limit is {lim['tag_max']} characters (source: {src}; check current guidelines)",
                                   f"Shorten \"{tag}\" to {lim['tag_max']} characters or fewer.", src))
    imgs = listing["images"]
    if isinstance(imgs, int):
        if imgs < lim.get("images_min", 0):
            out.append(finding("missing-field", "images", f"{imgs} images",
                               f"fewer than {lim['images_min']} images (configurable minimum)",
                               f"Add {lim['images_min'] - imgs} more image(s): scale, in-use, detail, packaging."))
        if imgs > lim.get("images_max", 10 ** 9):
            out.append(finding("over-limit", "images", f"{imgs} images",
                               f"{plat} allows {lim['images_max']} images (source: {src}; check current guidelines)",
                               f"Remove {imgs - lim['images_max']} image(s).", src))
    return out


def check_missing(listing, lim, plat):
    out, absent = [], []
    values = {"title": listing["title"], "bullets": listing["bullets"],
              "description": listing["description"], "keywords": listing["keywords"],
              "images": listing["images"], "price": listing["price"]}
    kw_name = lim.get("keywords_field", "keywords")
    for f in lim["required_fields"]:
        v = values.get(f)
        if f == "bullets" and v is not None:
            continue  # count is judged in check_limits
        if v is None:
            absent.append(f)
            name = kw_name if f == "keywords" else f
            out.append(finding("missing-field", name, f"'{name}' is not in your file",
                               f"{plat} listings need {name} (required_fields in the limits file)",
                               f"Add {name} to the listing file and run again."))
    p = listing["price"]
    if p is not None and (isinstance(p, bool) or not isinstance(p, (int, float)) or p <= 0):
        out.append(finding("missing-field", "price", f"price: {p!r}", "price must be a number above 0",
                           "Set price to the selling price as a plain number, e.g. 24.99."))
    attrs = listing["attributes"]
    if attrs is not None:
        for a in lim.get("required_attributes", []):
            v = attrs.get(a)
            if v is None or str(v).strip() == "":
                out.append(finding("missing-field", f"attributes.{a}", f"attributes has no '{a}'",
                                   f"{plat} listings are filtered and indexed by '{a}'; it is empty (required_attributes, configurable)",
                                   f"Add \"{a}\" to attributes with the real value, or remove it from required_attributes if it does not apply."))
    return out, absent


def check_claims(listing, categories):
    out = []
    places = [("title", listing["title"])]
    for i, b in enumerate(listing["bullets"] or [], 1):
        places.append((f"bullets[{i}]", b))
    if listing["description"]:
        places.append(("description", listing["description"]))
    if listing["keywords"]:
        places.append(("keywords", " ".join(listing["keywords"])))
    for key in ("seo_title", "seo_description"):
        if listing[key]:
            places.append((key, listing[key]))
    for where, text in places:
        low = text.lower()
        for cat, spec in categories.items():
            hits = []
            for ph in spec["phrases"]:
                if isinstance(ph, str) and ph.strip() and phrase_regex(ph).search(low):
                    hits.append(ph)
            hits = [h for h in hits if not any(h != o and h in o for o in hits)]  # keep longest
            for h in hits:
                m = phrase_regex(h).search(low)
                a, b = max(0, m.start() - 25), m.end() + 25
                ctx = ("..." if a else "") + " ".join(text[a:b].split()) + ("..." if b < len(text) else "")
                out.append(finding("claim", where, f'"{h}" in "{ctx}"',
                                   f"{cat} claim: {spec['why']} (internal heuristic list; check the marketplace's current claims policy)",
                                   f"Delete \"{h}\" or replace it with a measurable, provable fact (size, material, test result you hold)."))
    return out


def coverage(listing, texts):
    rows = []
    for kw in listing["targets"] or []:
        kst = stems(kw)
        if not kst:
            continue
        exact_in, words_in, partial = [], [], {}
        for f, text in texts.items():
            fst = stems(text)
            fset = set(fst)
            joined = " " + " ".join(fst) + " "
            if " " + " ".join(kst) + " " in joined:
                exact_in.append(f)
                words_in.append(f)
            elif all(w in fset for w in kst):
                words_in.append(f)
            else:
                got = [w for w in set(kst) if w in fset]
                if got:
                    partial[f] = sorted(got)
        rows.append({"keyword": kw, "exact_in": exact_in, "words_in": words_in,
                     "partial_in": partial, "covered": bool(words_in)})
    return rows


def check_coverage(listing, cov, lim, plat):
    out = []
    if not cov:
        return out
    fields = ", ".join(lim["indexed_fields"])
    for r in cov:
        if not r["covered"]:
            if r["partial_in"]:
                have = sorted({w for ws in r["partial_in"].values() for w in ws})
                note = f"only part of it appears ({', '.join(have)}), never all words in one field"
            else:
                note = "none of its words appear in any indexed field"
            out.append(finding("keyword-coverage", "target_keywords", f'"{r["keyword"]}": {note}',
                               f"{plat} indexes {fields}; a target keyword must have all its words in at least one indexed field",
                               f"Work \"{r['keyword']}\" into the title if it is a primary term, otherwise into a bullet, tag or description sentence."))
    primary = cov[0]
    if primary["covered"] and "title" not in primary["words_in"]:
        out.append(finding("keyword-coverage", "title", f'primary keyword "{primary["keyword"]}" is not in the title',
                           "the title is the field shoppers read first, so the primary keyword belongs there (internal heuristic, not a published ranking rule)",
                           f"Start the title with \"{primary['keyword']}\" (after the brand); see the revised title below."))
    return out
