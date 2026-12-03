"""
Opening-hours parsing and comparison for the local SEO tools.

Not a command itself. Reads hours written as "mon-fri 09:00-17:00; sat 10am-2pm; sun closed" or as
a JSON object {"mon": "09:00-17:00", "sun": "closed"} (a value may be a list of ranges). A day that
is not mentioned is missing, which is different from closed. Unreadable text is returned as an
error, never guessed.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_ALIASES = {"mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1, "wed": 2, "weds": 2,
               "wednesday": 2, "thu": 3, "thur": 3, "thurs": 3, "thursday": 3, "fri": 4,
               "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6}
Range = Tuple[int, int]


def _minutes(token: str, default_pm: Optional[bool] = None) -> Optional[Tuple[int, bool]]:
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?\s*(am|pm|a|p)?", token.strip().lower())
    if not m:
        return None
    hour, minute, mer = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if hour > 24 or minute > 59:
        return None
    if mer:
        if hour > 12:
            return None
        hour = hour % 12 + (12 if mer.startswith("p") else 0)
    return hour * 60 + minute, bool(mer)


def parse_ranges(text: str) -> List[Range]:
    """'09:00-17:00 & 18:00-21:00', '9-5', 'closed', '24 hours' -> list of (open, close) minutes."""
    t = text.strip().lower()
    if re.fullmatch(r"(closed|off|none|-)", t):
        return []
    if re.fullmatch(r"(open\s*)?(24\s*h(ours?|rs)?|all day|24/7)", t):
        return [(0, 1440)]
    t = re.sub(r"(\d)\s+(am|pm|a|p)\b", r"\1\2", t)
    out: List[Range] = []
    for chunk in re.split(r"\s*(?:&|,|\band\b)\s*", t):
        m = re.fullmatch(r"(\S+?)\s*(?:-|–|\bto\b)\s*(\S+)", chunk.strip())
        if not m:
            raise ValueError(f"cannot read time range {chunk!r}")
        a, b = _minutes(m.group(1)), _minutes(m.group(2))
        if a is None or b is None:
            raise ValueError(f"cannot read time range {chunk!r}")
        start, end = a[0], b[0]
        if not a[1] and not b[1] and end <= start and end <= 12 * 60 and start < 12 * 60:
            end += 12 * 60
        elif end <= start and (a[1] or b[1]) and end == 0:
            end = 1440  # "10pm-12am" closes at midnight
        out.append((start, end))
    return out


def _day_list(expr: str) -> List[int]:
    days: List[int] = []
    for part in re.split(r"\s*(?:,|&|\band\b)\s*", expr.strip().lower()):
        bits = re.split(r"\s*(?:-|–|\bto\b)\s*", part)
        if len(bits) == 1 and bits[0] in DAY_ALIASES:
            days.append(DAY_ALIASES[bits[0]])
        elif len(bits) == 2 and bits[0] in DAY_ALIASES and bits[1] in DAY_ALIASES:
            i, j = DAY_ALIASES[bits[0]], DAY_ALIASES[bits[1]]
            while True:
                days.append(i)
                if i == j:
                    break
                i = (i + 1) % 7
        else:
            raise ValueError(f"cannot read day {part!r}")
    return days


def parse_hours(value: Any) -> Tuple[Dict[int, List[Range]], List[str]]:
    """Return ({day_index: ranges}, errors). Days absent from the input are absent from the dict."""
    hours: Dict[int, List[Range]] = {}
    errors: List[str] = []
    segments: List[Tuple[str, str]] = []
    if isinstance(value, dict):
        for k, v in value.items():
            segments.append((str(k), " & ".join(map(str, v)) if isinstance(v, list) else str(v)))
    else:
        for seg in re.split(r"[;|\n]+", str(value or "")):
            if not seg.strip():
                continue
            m = re.match(r"\s*([A-Za-z][A-Za-z ,&\-–]*?)\s*:?\s+((?:closed|off|24|open|\d).*)$", seg.strip(), re.I)
            if not m:
                errors.append(f"cannot read hours segment {seg.strip()!r}")
                continue
            segments.append((m.group(1), m.group(2)))
    for days_expr, times in segments:
        try:
            ranges = parse_ranges(times)
            for d in _day_list(days_expr):
                hours.setdefault(d, [])
                hours[d] = sorted(hours[d] + ranges)
        except ValueError as exc:
            errors.append(f"{days_expr}: {exc}")
    return hours, errors


def fmt_ranges(ranges: List[Range]) -> str:
    if not ranges:
        return "closed"
    f = lambda m: f"{m // 60 % 24:02d}:{m % 60:02d}"
    return " & ".join("24 hours" if (a, b) == (0, 1440) else f"{f(a)}-{f(b)}" for a, b in ranges)


def overlaps(ranges: List[Range]) -> bool:
    spans = sorted(ranges)
    return any(spans[i][1] > spans[i + 1][0] for i in range(len(spans) - 1))


def diff_hours(a: Dict[int, List[Range]], b: Dict[int, List[Range]]) -> List[str]:
    """Days both sources state that differ, as 'mon: 09:00-17:00 vs 09:00-18:00'."""
    return [f"{DAYS[d]}: {fmt_ranges(a[d])} vs {fmt_ranges(b[d])}"
            for d in range(7) if d in a and d in b and a[d] != b[d]]
