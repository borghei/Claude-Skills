"""
Figure index for the data-storytelling checker. Not a command itself.

build_candidates() lists every value a draft could legitimately quote from a results table (cells,
totals, means, shares, changes between rows, ratios between columns, group totals); extract() finds
the figures in a markdown draft; find_matches() pairs the two at a stated tolerance.
"""

import re
import statistics
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

from story_core import Table

INTERNAL = "internal heuristic"
NUM_RE = re.compile(r"""(?<![\w.])(?P<sign>[-−+])?(?P<cur>[$€£])?
    (?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)
    (?P<suf>\s?(?:%|percentage\s+points?|percent\b|pp\b|ppt\b|pts?\b|points?\b|million\b|billion\b|thousand\b|[kKmMbB]\b|x\b|×))?""", re.X)
MASKS = [r"`[^`]*`", r"\]\([^)]*\)", r"https?://\S+", r"\b\d{4}[-/]\d{1,2}([-/]\d{1,2})?\b", r"\b[QqHh][1-4]\b",
         r"\bv\d+(\.\d+)*\b", r"\bp\s*[<=>≤]\s*\.?\d+(\.\d+)?", r"\b\d+(\.\d+)?%\s*(confidence|CI)\b",
         r"\balpha\s*=\s*\.?\d+(\.\d+)?", r"^\s*\d+[.)]\s"]
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}
ALLOWED = {"pct": {"pctchg", "share", "ratio100", "rate", "ppdiff"}, "pp": {"ppdiff", "diff"}, "mult": {"ratio", "multiple"},
           "num": {"raw", "sum", "mean", "median", "min", "max", "count", "diff", "ratio"}}
CHANGE = {"pctchg", "diff", "ppdiff"}
Cand = Tuple[float, str, str, Optional[str]]  # value, kind, description, column




def build_candidates(t: Table) -> List[Cand]:
    C: List[Cand] = [(float(len(t.rows)), "count", "row count", None)]
    labels, nums = t.labels(), t.cols("numeric")
    for c in nums:
        vals = t.values(c)
        pres = [(i, v) for i, v in enumerate(vals) if v is not None]
        if not pres:
            continue
        pv = [v for _, v in pres]
        rate = t.is_rate(c)
        k = 100.0 if rate and max(abs(v) for v in pv) <= 1.0 else 1.0
        kind = "rate" if rate else "raw"
        for i, v in pres:
            C.append((v * k, kind, f"{c} at {labels[i]}", c))
            if k != 1.0:
                C.append((v, "raw", f"{c} at {labels[i]}", c))
        for name, fn in (("mean", statistics.mean), ("median", statistics.median), ("min", min), ("max", max)):
            C.append((fn(pv) * k, "rate" if rate else name, f"{c} {name}", c))
        if not rate:
            C.append((sum(pv), "sum", f"{c} total", c))
            C.append((float(len(pv)), "count", f"{c} non-missing count", c))
        if all(v >= 0 for v in pv) and sum(pv) > 0 and not rate:
            C += [(v / sum(pv) * 100, "share", f"{c} share at {labels[i]}", c) for i, v in pres]
        idx = list(combinations(range(len(pres)), 2)) if len(pres) <= 40 else \
            [(i, i + 1) for i in range(len(pres) - 1)] + [(0, len(pres) - 1)]
        for a, b in idx:
            (ia, va), (ib, vb) = pres[a], pres[b]
            d = f"{c}, {labels[ia]} to {labels[ib]}"
            C.append(((vb - va) * k, "ppdiff" if rate else "diff", d, c))
            if va:
                C.append(((vb - va) / abs(va) * 100, "pctchg", d, c))
                if va > 0 and vb > 0:
                    C.append((vb / va, "multiple", d, c))
    plain = [c for c in nums if not t.is_rate(c)][:8]
    for a, b in combinations(plain, 2):
        for x, y in ((a, b), (b, a)):
            xs, ys = t.values(x), t.values(y)
            pairs = [(i, p / q) for i, (p, q) in enumerate(zip(xs, ys)) if p is not None and q]
            C += [(r, "ratio", f"{x} per {y} at {labels[i]}", x) for i, r in pairs]
            C += [(r * 100, "ratio100", f"{x} as % of {y} at {labels[i]}", x) for i, r in pairs]
            sx, sy = sum(p for p in xs if p is not None), sum(q for q in ys if q is not None)
            if sy:
                C += [(sx / sy, "ratio", f"{x} total per {y} total", x), (sx / sy * 100, "ratio100", f"{x} total as % of {y} total", x)]
    for g in t.cols("category"):
        keys = [r.get(g) for r in t.rows]
        distinct = sorted({str(k) for k in keys if k is not None})
        if not 2 <= len(distinct) <= 20 or len(distinct) == len(t.rows):
            continue
        C.append((float(len(distinct)), "count", f"distinct {g} values", g))
        C += [(sum(str(k) == d for k in keys) / len(keys) * 100, "share", f"share of rows with {g} = {d}", g) for d in distinct]
        for c in nums:
            vals = t.values(c)
            rate = t.is_rate(c)
            k = 100.0 if rate and max(abs(v) for v in vals if v is not None) <= 1.0 else 1.0
            tot = sum(v for v in vals if v is not None)
            for d in distinct:
                grp = [v for key, v in zip(keys, vals) if str(key) == d and v is not None]
                if not grp:
                    continue
                C.append((statistics.mean(grp) * k, "rate" if rate else "mean", f"{c} mean for {g} = {d}", c))
                if not rate:
                    C.append((sum(grp), "sum", f"{c} total for {g} = {d}", c))
                    if tot > 0 and min(v for v in vals if v is not None) >= 0:
                        C.append((sum(grp) / tot * 100, "share", f"{c} share for {g} = {d}", c))
    return C




def mask(line: str) -> str:
    for pat in MASKS:
        line = re.sub(pat, lambda m: " " * len(m.group(0)), line)
    return line




def sentence_spans(line: str) -> List[Tuple[int, int]]:
    spans, start = [], 0
    for m in re.finditer(r"[.!?]+(?=\s|$)", line):
        spans.append((start, m.end()))
        start = m.end()
    return spans + ([(start, len(line))] if start < len(line) else []) or [(0, len(line))]




def extract(draft: str) -> List[Dict[str, Any]]:
    found = []
    for ln, raw in enumerate(draft.splitlines(), 1):
        line = mask(raw)
        spans = sentence_spans(line)
        for m in NUM_RE.finditer(line):
            text, suf = m.group("num"), (m.group("suf") or "").strip().lower()
            val = float(text.replace(",", ""))
            if not suf and not m.group("cur") and not m.group("sign") and (
                    (val == int(val) and val <= 10 and "," not in text and "." not in text) or
                    (re.fullmatch(r"(19|20)\d\d", text))):
                continue
            unit = "num"
            if suf in ("%", "percent"):
                unit = "pct"
            elif suf in ("pp", "ppt", "pt", "pts", "point", "points") or suf.startswith("percentage"):
                unit = "pp"
            elif suf in ("x", "×"):
                unit = "mult"
            elif re.match(r"\s*[-–]\s*\d[\d.,]*\s?%", line[m.end():]):
                unit = "pct"
            scale = SCALE.get(suf, 1.0)
            sign = -1.0 if m.group("sign") in ("-", "−") else 1.0
            s0, s1 = next(((a, b) for a, b in spans if a <= m.start() < b), spans[-1])
            found.append({"line": ln, "raw": m.group(0).strip(), "digits": text, "unit": unit, "scale": scale,
                          "value": val, "signed": sign * val, "explicit_sign": m.group("sign") is not None,
                          "decimals": len(text.split(".")[1]) if "." in text else 0,
                          "sentence": raw[s0:s1].strip() or raw.strip(), "pos": m.start() - s0,
                          "before": line[max(s0, m.start() - 24):m.start()]})
    return found




def fmt(v: float, unit: str = "num") -> str:
    s = f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 1e5 else f"{v:,.0f}"
    return s + ("%" if unit == "pct" else "")




def display_match(c: float, p: Dict[str, Any]) -> bool:
    q = Decimal(1).scaleb(-p["decimals"])
    scaled = Decimal(repr(abs(c) / p["scale"]))
    return scaled.quantize(q, ROUND_HALF_UP) == Decimal(p["digits"].replace(",", ""))




def affinity(sentence: str, col: Optional[str]) -> bool:
    if not col:
        return False
    low = sentence.lower()
    toks = [w.rstrip("s") for w in re.split(r"[_\s]+", col.lower()) if len(w) > 2]
    if not toks:
        return False
    if all(w in low for w in toks):
        return True
    generic = {"rate", "total", "count", "avg", "average", "num", "number", "pct", "percent", "value", "score"}
    return any(w in low for w in toks if w not in generic)




def find_matches(p: Dict[str, Any], C: List[Cand], tol: float) -> Tuple[List[Cand], List[Cand], Optional[Cand]]:
    pool = [c for c in C if c[1] in ALLOWED[p["unit"]]]
    target = p["value"] * p["scale"]
    exact, near = [], []
    for c in pool:
        cv = abs(c[0]) if c[1] in CHANGE else c[0]
        if display_match(cv, p):
            exact.append(c)
        elif cv and abs(cv - target) <= tol / 100 * abs(cv):
            near.append(c)
    def dist(c: Cand) -> float:
        return abs((abs(c[0]) if c[1] in CHANGE else c[0]) - target) / (abs(c[0]) or 1)
    close = [c for c in pool if affinity(p["sentence"], c[3])] or pool
    nearest = min(close, key=dist, default=None)
    return exact, near, (nearest if nearest and dist(nearest) <= 0.25 else None)
