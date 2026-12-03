#!/usr/bin/env python3
"""stats_lib: distributions and CSV helpers for the data-scientist scripts.

Library module (not a command). Standard library only. The t and chi-square
tails use the regularized incomplete beta and gamma functions (continued
fractions as in Numerical Recipes, 3rd ed., 2007), not normal approximations,
so small samples get correct p-values.
"""

from __future__ import annotations

import csv
import io
import math
import os


class InputError(Exception):
    """Unusable input. Commands print it as one BLOCKED line and exit 2."""


# --------------------------------------------------------------------------- distributions

def norm_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def norm_ppf(p: float) -> float:
    if not 0.0 < p < 1.0:
        raise ValueError("probability must be in (0, 1)")
    lo, hi = -40.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _betacf(a: float, b: float, x: float) -> float:
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c if abs(1.0 + aa / c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c if abs(1.0 + aa / c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h


def betai(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbt = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbt) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbt) * _betacf(b, a, 1.0 - x) / b


def t_p_two_sided(t: float, df: float) -> float:
    return betai(df / 2.0, 0.5, df / (df + t * t))


def t_cdf(t: float, df: float) -> float:
    tail = 0.5 * t_p_two_sided(t, df)
    return 1.0 - tail if t > 0 else tail


def t_ppf(p: float, df: float) -> float:
    lo, hi = -1e4, 1e4
    for _ in range(300):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def gammainc_q(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x)."""
    if x <= 0:
        return 1.0
    gln = math.lgamma(a)
    if x < a + 1.0:
        ap, total, delta = a, 1.0 / a, 1.0 / a
        for _ in range(1000):
            ap += 1
            delta *= x / ap
            total += delta
            if abs(delta) < abs(total) * 1e-15:
                break
        return 1.0 - total * math.exp(-x + a * math.log(x) - gln)
    tiny = 1e-300
    b, c = x + 1.0 - a, 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = b + an / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - gln) * h


def chi2_sf(x: float, k: float) -> float:
    return gammainc_q(k / 2.0, x / 2.0)


def magnitude(value: float) -> str:
    """Cohen (1988) conventions for d and h: 0.2 small, 0.5 medium, 0.8 large."""
    v = abs(value)
    return "large" if v >= 0.8 else "medium" if v >= 0.5 else "small" if v >= 0.2 else "negligible"


def fmt_p(p: float) -> str:
    return "<0.0001" if p < 1e-4 else f"{p:.4f}"


# --------------------------------------------------------------------------- CSV helpers

def read_csv(path: str) -> tuple[list, list]:
    """Return (header, rows as dicts) or raise InputError."""
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            raw = handle.read()
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text") from None
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        reader = csv.DictReader(io.StringIO(raw))
        rows = [r for r in reader if any((v or "").strip() for v in r.values() if isinstance(v, str))]
    except csv.Error as exc:
        raise InputError(f"CSV parse error: {exc}") from None
    header = [h.strip() for h in (reader.fieldnames or [])]
    if not header or not rows:
        raise InputError(f"{path} has no data rows under a header")
    rows = [{(k or "").strip(): (v if isinstance(v, str) else "") for k, v in r.items()} for r in rows]
    return header, rows


def require_columns(header: list, *names: str) -> None:
    missing = [n for n in names if n and n not in header]
    if missing:
        raise InputError(f"column(s) {', '.join(repr(m) for m in missing)} not found; columns are: {', '.join(header)}")


def to_float(text: str):
    try:
        v = float(text.strip())
        return v if math.isfinite(v) else None
    except (ValueError, AttributeError):
        return None


BOOL_TRUE = {"1", "1.0", "true", "t", "yes", "y"}
BOOL_FALSE = {"0", "0.0", "false", "f", "no", "n"}


def to_binary(text: str):
    t = (text or "").strip().lower()
    return 1 if t in BOOL_TRUE else 0 if t in BOOL_FALSE else None
