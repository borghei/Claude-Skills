"""CSV reading for review_miner.py: finds the columns, parses ratings and dates (no CLI)."""

import csv
import io
import re
from datetime import datetime
from pathlib import Path

from review_lexicon import ALIASES, G2_PREFIXES


class Unusable(Exception):
    pass


def norm_header(h):
    return re.sub(r"\s+", " ", (h or "").strip().lower().lstrip("﻿"))


def parse_rating(raw):
    """Return (value or None, note or None)."""
    s = (raw or "").strip()
    if not s:
        return None, "rating is empty"
    m = re.match(r"^(\d+(?:[.,]\d+)?)\s*(?:/\s*5|stars?|\*|★)?\s*(?:out of 5)?$", s, re.I)
    if not m:
        return None, f"rating '{s}' is not a number"
    v = float(m.group(1).replace(",", "."))
    if not 1 <= v <= 5:
        return None, f"rating {s} is outside the 1-5 scale"
    return v, None


def parse_date(raw):
    s = (raw or "").strip()
    if not s:
        return None
    s = s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", s) else s
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def band_of(rating):
    if rating is None:
        return "unrated"
    if rating >= 4:
        return "positive"
    if rating > 2:
        return "mixed"
    return "negative"


def read_reviews(path):
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise Unusable(f"cannot read {path}: {exc.strerror}")
    if not raw.strip():
        raise Unusable(f"{path} is empty")
    if b"\x00" in raw[:4096]:
        raise Unusable(f"{path} looks binary, expected a reviews CSV")
    text = raw.decode("utf-8-sig", errors="replace")
    if text.lstrip()[:1] in "{[":
        raise Unusable(f"{path} looks like JSON; export the reviews as CSV (columns: source, rating, date, text)")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    try:
        fieldnames = reader.fieldnames
    except csv.Error as exc:
        raise Unusable(f"{path} is not a readable CSV: {exc}")
    if not fieldnames:
        raise Unusable(f"{path} has no header row")
    heads = {norm_header(h): h for h in fieldnames if h is not None}
    cols = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in heads:
                cols[key] = heads[n]
                break
    if "text" in cols:
        text_cols = [cols["text"]]
    else:
        text_cols = [orig for n, orig in heads.items() if n.startswith(G2_PREFIXES)]
    if not text_cols:
        raise Unusable("no review text column found; header has: " + ", ".join(list(heads)[:8])
                       + " (expected text, review, body or comment)")
    rows, skipped = [], []
    try:
        for r in reader:
            body = " ".join((r.get(c) or "").strip() for c in text_cols).strip()
            line = reader.line_num
            if not body:
                skipped.append({"line": line, "why": "empty text"})
                continue
            rating, note = parse_rating(r.get(cols["rating"]) if "rating" in cols else "")
            rows.append({
                "line": line, "text": re.sub(r"\s+", " ", body),
                "source": ((r.get(cols["source"]) or "").strip() if "source" in cols else "") or "unknown",
                "rating": rating, "rating_note": note if "rating" in cols else "no rating column",
                "date": parse_date(r.get(cols["date"])) if "date" in cols else None,
                "band": band_of(rating),
            })
    except csv.Error as exc:
        raise Unusable(f"{path} is not a readable CSV: {exc}")
    if not rows:
        raise Unusable(f"{path} has a header but no review text in any row")
    return rows, skipped, {"has_rating_col": "rating" in cols, "has_source_col": "source" in cols,
                           "has_date_col": "date" in cols}
