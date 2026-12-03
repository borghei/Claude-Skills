"""
Normalisers for name, address, phone and website, so listings are compared on what they say and not
on how they are punctuated.

Not a command itself. Pure functions, standard library only. The abbreviation tables are plain
English/US street vocabulary; extend them for other markets.
"""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

STREET_ABBR = {
    "st": "street", "str": "street", "ave": "avenue", "av": "avenue", "rd": "road", "blvd": "boulevard",
    "dr": "drive", "ln": "lane", "ct": "court", "hwy": "highway", "pkwy": "parkway", "pl": "place",
    "sq": "square", "ter": "terrace", "cir": "circle", "plz": "plaza", "trl": "trail",
    "n": "north", "s": "south", "e": "east", "w": "west", "ne": "northeast", "nw": "northwest",
    "se": "southeast", "sw": "southwest", "mt": "mount", "ft": "fort",
}
SUFFIXES = set(STREET_ABBR.values()) - {"north", "south", "east", "west", "northeast", "northwest",
                                         "southeast", "southwest", "mount", "fort"}
SUITE_WORDS = r"(?:suite|ste|unit|apt|apartment|floor|fl|room|rm|bldg|building|office|ofc)"
SUITE_RE = re.compile(r"(?:\b" + SUITE_WORDS + r"\b\.?\s*#?\s*|#\s*)([a-z0-9][a-z0-9-]*)", re.I)
LEGAL_SUFFIXES = {"llc", "inc", "incorporated", "ltd", "limited", "co", "corp", "corporation", "pllc",
                  "llp", "lp", "pc", "gmbh", "plc"}


def _words(text: str) -> list:
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower().replace("&", " and ")).split()


def normalize_name(name: Any) -> str:
    words = [w for w in _words(str(name or "")) if w not in LEGAL_SUFFIXES]
    if words and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def compare_names(a: Any, b: Any) -> str:
    """'same', 'variant' (extra or misspelt words) or 'conflict' after normalisation."""
    na, nb = normalize_name(a), normalize_name(b)
    if na == nb:
        return "same"
    ta, tb = set(na.split()), set(nb.split())
    if ta and tb and (ta <= tb or tb <= ta):
        return "variant"
    return "variant" if SequenceMatcher(None, na, nb).ratio() >= 0.8 else "conflict"


def address_to_text(address: Any) -> str:
    """Accept a string or an object with line1/line2/city/region/postal_code and return one string."""
    if isinstance(address, dict):
        pick = lambda *keys: next((str(address[k]).strip() for k in keys if address.get(k)), "")
        tail = " ".join(x for x in (pick("region", "state"), pick("postal_code", "zip", "postcode")) if x)
        return ", ".join(x for x in (pick("line1", "street", "address"), pick("line2", "suite"), pick("city"), tail) if x)
    return str(address or "").strip()


def parse_address(address: Any) -> Dict[str, Optional[str]]:
    """Split an address into street key, suite, city and postal code (all normalised)."""
    text = address_to_text(address)
    suite = None
    m = SUITE_RE.search(text)
    if m:
        suite = m.group(1).lower().lstrip("0") or "0"
        text = text[:m.start()] + " " + text[m.end():]
    postal = None
    zips = re.findall(r"\b(\d{5})(?:-\d{4})?\b", text)
    if zips and (len(zips) > 1 or not re.match(r"\s*" + zips[-1] + r"\b", text)):
        postal = zips[-1]
    parts = [p for p in (x.strip() for x in text.split(",")) if p]
    expand = lambda ws: [STREET_ABBR.get(w, w) if i > 1 or (i == 1 and w in ("n", "s", "e", "w")) else w
                         for i, w in enumerate(ws)]
    if len(parts) >= 3:
        street, city_words = expand(_words(parts[0])), _words(parts[1])
    else:
        words = expand(_words(" ".join(parts)))
        cut = next((i for i, w in enumerate(words) if i >= 1 and w in SUFFIXES), len(words) - 1)
        street, rest = words[:cut + 1], [w for w in words[cut + 1:] if not re.fullmatch(r"\d{5}", w)]
        city_words = rest[:-1] if rest and len(rest[-1]) == 2 else rest
    return {"street": " ".join(street), "suite": suite, "city": " ".join(city_words) or None,
            "postal": postal, "text": " ".join(text.split())}


def same_city(a: Optional[str], b: Optional[str]) -> bool:
    """Cities match when equal or one is contained in the other ('portland' vs 'portland maine')."""
    if not a or not b:
        return True
    ta, tb = set(a.split()), set(b.split())
    return ta <= tb or tb <= ta


def normalize_phone(phone: Any) -> str:
    """Digits only, extension dropped, a leading 1/00/+ country code on an 11-digit number removed."""
    text = re.split(r"(?:ext\.?|extension|x)\s*\d+\s*$", str(phone or ""), flags=re.I)[0]
    digits = re.sub(r"\D", "", text)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def phones_match(a: Any, b: Any) -> bool:
    da, db = normalize_phone(a), normalize_phone(b)
    if da == db:
        return True
    short, long_ = sorted((da, db), key=len)
    return len(short) >= 9 and long_.endswith(short)


def normalize_website(url: Any) -> str:
    text = str(url or "").strip().lower()
    if not text:
        return ""
    parts = urlsplit(text if "//" in text else "//" + text)
    host = parts.netloc.split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def display_phone(phone: Any) -> str:
    d = normalize_phone(phone)
    return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else str(phone).strip()
