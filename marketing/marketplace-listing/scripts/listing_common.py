"""Shared helpers for listing_optimizer: text helpers, loading, parsing, finding records."""


import argparse
import json
import re
import sys
from pathlib import Path

REF_DIR = Path(__file__).resolve().parent.parent / "references"
HEURISTIC = "internal heuristic"
MAX_ACTIONS = 3
SPECIAL_CHARS = set("!$?{}^~#<>*;_")
STOP = {"a", "an", "and", "the", "of", "for", "with", "in", "on", "to", "by", "or", "&", "-", "|"}
KEYWORD_KEYS = ("backend_keywords", "search_terms", "tags", "keywords")
RANK = {"claim": 0, "over-limit": 1, "missing-field": 2, "keyword-coverage": 3,
        "title-formula": 4, "wasted-keyword": 5}


class InputError(Exception):
    """Unusable input; reported as one BLOCKED line and exit 2."""


# ---------------------------------------------------------------- text helpers

def tokens(text):
    return re.findall(r"[^\W_]+", str(text).lower())


def stem(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def stems(text):
    return [stem(t) for t in tokens(text)]


def nbytes(text):
    return len(str(text).encode("utf-8"))


def phrase_regex(phrase):
    return re.compile(r"(?<!\w)" + re.escape(phrase.lower()) + r"(?!\w)")


def quote(text, limit=70):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip(" .") + "..."


# ---------------------------------------------------------------- loading

def load_json(path, what):
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{what} not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc.__class__.__name__}")
    if not raw.strip():
        raise InputError(f"{what} is empty: {path}")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{what} is not valid JSON ({exc.msg} at line {exc.lineno}): {path}")


def load_limits(path, platform):
    data = load_json(path or REF_DIR / "platform-limits.json", "limits file")
    plats = data.get("platforms") if isinstance(data, dict) else None
    if not isinstance(plats, dict):
        raise InputError("limits file needs a top-level 'platforms' object")
    return plats


def merge_limits(base, override):
    out = {k: dict(v) for k, v in base.items()}
    for plat, vals in override.items():
        if not isinstance(vals, dict):
            raise InputError(f"limits for '{plat}' must be an object")
        out.setdefault(plat, {}).update(vals)
    return out


def load_claims(path):
    data = load_json(REF_DIR / "claims.json", "claims file")
    cats = dict(data["categories"])
    if path:
        extra = load_json(path, "claims file")
        extra = extra.get("categories") if isinstance(extra, dict) else None
        if not isinstance(extra, dict):
            raise InputError("claims file needs a top-level 'categories' object")
        for name, spec in extra.items():
            if not isinstance(spec, dict) or not isinstance(spec.get("phrases"), list):
                raise InputError(f"claims category '{name}' needs a 'phrases' list")
            cats[name] = {"why": spec.get("why", "custom claim list"), "phrases": spec["phrases"]}
    return cats


def as_list(value, name):
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p.strip() for p in re.split(r"[,\n]", value)]
        return [p for p in parts if p]
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return [x.strip() for x in value if x.strip()]
    raise InputError(f"'{name}' must be a list of strings")


def parse_listing(data, platform_arg, all_limits):
    if not isinstance(data, dict) or not data:
        raise InputError("listing must be a non-empty JSON object (got "
                         + ("an empty object" if data == {} else type(data).__name__) + ")")
    platform = str(platform_arg or data.get("platform") or "").strip().lower()
    if platform not in all_limits:
        raise InputError(f"platform must be one of {', '.join(sorted(all_limits))} (got '{platform or 'missing'}')")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise InputError("listing has no title text")
    listing = {"platform": platform, "title": title.strip()}
    brand = data.get("brand")
    listing["brand"] = brand.strip() if isinstance(brand, str) and brand.strip() else None
    bullets = data.get("bullets")
    if bullets is not None and not (isinstance(bullets, list) and all(isinstance(b, str) for b in bullets)):
        raise InputError("'bullets' must be a list of strings")
    listing["bullets"] = [b.strip() for b in bullets if b.strip()] if bullets else None
    desc = data.get("description")
    if desc is not None and not isinstance(desc, str):
        raise InputError("'description' must be text")
    listing["description"] = desc.strip() if desc and desc.strip() else None
    kw, kw_key = None, None
    for key in KEYWORD_KEYS:
        if data.get(key) not in (None, "", []):
            kw, kw_key = data[key], key
            break
    listing["keywords_raw"] = kw if isinstance(kw, str) else None
    listing["keywords"] = as_list(kw, kw_key) if kw is not None else None
    listing["keywords_key"] = kw_key
    img = data.get("images")
    if isinstance(img, bool) or (img is not None and not isinstance(img, (int, list))):
        raise InputError("'images' must be a count or a list")
    listing["images"] = len(img) if isinstance(img, list) else img
    price = data.get("price")
    if isinstance(price, str):
        try:
            price = float(price.replace(",", "").lstrip("$€£ "))
        except ValueError:
            pass
    listing["price"] = price
    attrs = data.get("attributes")
    if attrs is not None and not isinstance(attrs, dict):
        raise InputError("'attributes' must be an object")
    listing["attributes"] = attrs
    targets = as_list(data.get("target_keywords"), "target_keywords")
    listing["targets"] = targets or None
    for key in ("seo_title", "seo_description"):
        v = data.get(key)
        listing[key] = v.strip() if isinstance(v, str) and v.strip() else None
    return listing



def finding(rule, where, quote_, rule_text, fix, source=HEURISTIC):
    return {"rule": rule, "where": where, "quote": quote_, "rule_text": rule_text,
            "source": source, "fix": fix}


