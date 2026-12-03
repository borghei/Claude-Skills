"""
social_data.py - shared input loading and validation for the social-media-manager tools.

Library module (not a command). Imported by social_audit_scorer.py, content_calendar_generator.py
and growth_tracker.py.

Engagement rate definition used everywhere in this skill:
    engagement rate = engagements / reach        when every usable post has a reach value
    engagement rate = engagements / impressions  otherwise
The basis is always printed next to the number, because a rate by reach, by impressions and by
followers are three different numbers and cannot be compared with each other.
"""

from __future__ import annotations

import csv
import json
import statistics
from datetime import datetime
from pathlib import Path

PLATFORMS = ("linkedin", "twitter", "instagram")
PLATFORM_ALIASES = {"x": "twitter", "twitter/x": "twitter", "ig": "instagram", "li": "linkedin"}

# Internal heuristics, not published benchmarks. Each is labelled as such wherever it is shown.
HEURISTICS = {
    "linkedin": {"min_posts_month": 12, "er_floor": 2.0},
    "twitter": {"min_posts_month": 20, "er_floor": 0.7},
    "instagram": {"min_posts_month": 12, "er_floor": 1.5},
}
PROMO_CAP_PCT = 20  # internal heuristic: promotional share of posts
HEURISTIC_LABEL = "internal heuristic, not a published benchmark"

# Platform field limits (the platforms' own profile-field character limits).
BIO_LIMITS = {"linkedin": 220, "twitter": 160, "instagram": 150}

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
ENGAGEMENT_PARTS = ("likes", "comments", "shares", "saves", "reposts", "clicks")


class InputError(Exception):
    """Unusable input: the command prints the message on one line and exits 2."""


def normalise_platform(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError("missing 'platform' (one of linkedin, twitter, instagram)")
    p = value.strip().lower()
    p = PLATFORM_ALIASES.get(p, p)
    if p not in PLATFORMS:
        raise InputError(f"platform '{value}' is not supported (use linkedin, twitter or instagram)")
    return p


def read_json(path: str):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON (line {exc.lineno}: {exc.msg})")


def read_rows(path: str) -> list[dict]:
    """Rows from a .csv file or a JSON file holding a list (or {"posts": [...]}/{"weekly_data": [...]})."""
    if path.lower().endswith(".csv"):
        try:
            with open(path, newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))
        except FileNotFoundError:
            raise InputError(f"file not found: {path}")
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            raise InputError(f"cannot read {path}: {exc}")
        if not rows:
            raise InputError(f"{path} has no data rows")
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in rows]
    data = read_json(path)
    if isinstance(data, dict):
        for key in ("posts", "weekly_data", "rows"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list) or not data:
        raise InputError(f"{path}: expected a non-empty list of rows (or a CSV file)")
    if not all(isinstance(r, dict) for r in data):
        raise InputError(f"{path}: every row must be an object")
    return [{str(k).strip().lower(): v for k, v in r.items()} for r in data]


def to_number(value):
    """Float from a number or numeric string ('1,200', '3.5%'); None when absent; raises on junk."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(value)
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "").replace("%", "").strip())


def parse_when(value):
    """(date, hour or None) from 'YYYY-MM-DD', 'YYYY-MM-DD HH:MM' or ISO 'YYYY-MM-DDTHH:MM'."""
    s = str(value or "").strip().replace("T", " ")
    for fmt, has_time in (("%Y-%m-%d %H:%M:%S", True), ("%Y-%m-%d %H:%M", True), ("%Y-%m-%d", False)):
        try:
            dt = datetime.strptime(s[:19] if has_time else s[:10], fmt)
            return dt.date(), (dt.hour if has_time else None)
        except ValueError:
            continue
    return None, None


def load_posts(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Normalise post rows. Returns (usable posts, skipped-row notes)."""
    posts, skipped = [], []
    for i, r in enumerate(rows, 1):
        day, hour = parse_when(r.get("date") or r.get("published") or r.get("posted_at"))
        if day is None:
            skipped.append(f"row {i}: date '{r.get('date', '')}' is not YYYY-MM-DD")
            continue
        try:
            impressions = to_number(r.get("impressions"))
            reach = to_number(r.get("reach"))
            engagements = to_number(r.get("engagements"))
            if engagements is None:
                parts = [to_number(r.get(k)) for k in ENGAGEMENT_PARTS if k in r]
                parts = [p for p in parts if p is not None]
                engagements = sum(parts) if parts else None
        except ValueError:
            skipped.append(f"row {i} ({day}): a metric is not a number")
            continue
        if engagements is None or (impressions is None and reach is None):
            skipped.append(f"row {i} ({day}): needs engagements and impressions or reach")
            continue
        if (impressions is not None and impressions <= 0) and (reach is None or reach <= 0):
            skipped.append(f"row {i} ({day}): impressions/reach is 0")
            continue
        posts.append({
            "row": i, "date": day, "hour": hour, "weekday": WEEKDAYS[day.weekday()],
            "format": str(r.get("format") or "").strip().lower() or None,
            "pillar": str(r.get("pillar") or "").strip().lower().replace(" ", "_") or None,
            "impressions": impressions, "reach": reach, "engagements": engagements,
            "text": str(r.get("text") or r.get("topic") or r.get("hook") or "").strip(),
        })
    return posts, skipped


def rate_basis(posts: list[dict]) -> str:
    return "reach" if posts and all(p["reach"] for p in posts) else "impressions"


def add_rates(posts: list[dict]) -> str:
    """Attach 'er' (percent) to each post and return the basis used."""
    basis = rate_basis(posts)
    for p in posts:
        denom = p[basis] if p[basis] else (p["impressions"] or p["reach"])
        p["er"] = round(p["engagements"] / denom * 100, 2)
    return basis


def median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 2) if values else None


def group_rates(posts: list[dict], key: str) -> dict:
    groups: dict = {}
    for p in posts:
        k = p.get(key)
        if k is None:
            continue
        groups.setdefault(k, []).append(p["er"])
    return {k: {"posts": len(v), "median_er": median(v)} for k, v in groups.items()}


def verdict(findings: list) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def snippet(text: str, n: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 3].rstrip() + "..."
