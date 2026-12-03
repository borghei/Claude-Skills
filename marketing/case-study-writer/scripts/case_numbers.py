"""
Number extraction and tracing for the case-study tools (library, not a command).

Finds every numeric claim in a piece of text (38%, $1.2M, 3x, 1,200, "doubled") and traces it to
the metrics file: a before value, an after value, the change in points, the percentage change, the
ratio, a fact, or a number in a metric's period. Nothing is traced by default; a number that
matches nothing is reported untraced. Missing values stay missing, never zero.
"""

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from case_cli import InputError, load_json

MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
MASKS = [
    r"https?://\S+", r"\]\([^)]*\)", r"<!--.*?-->", r"\d{4}-\d{2}-\d{2}", r"\d{1,2}/\d{1,2}/\d{2,4}",
    MONTHS + r"\s+\d{1,2}(?!\d)(?:,\s*\d{4})?", r"\b24[/x]7\b", r"(?m)^\s*\d+[.)]\s",
]
NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?<![A-Za-z]-)(?P<cur>[$€£])?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<suf>\s?(?:%|percent\b)|\s?(?:times\b)|[x×](?![A-Za-z])|\s?(?:million|billion|thousand|bn)\b|[kKMBmb](?![A-Za-z0-9]))?")
WORD_RE = re.compile(r"\b(doubled|tripled|quadrupled|halved)\b", re.I)
WORD_RATIO = {"doubled": 2.0, "tripled": 3.0, "quadrupled": 4.0, "halved": 2.0}
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9, "bn": 1e9}


@dataclass
class Num:
    text: str
    value: float
    scaled: float
    kind: str  # pct | mult | money | scale | plain | word
    decimals: int
    start: int
    end: int

    @property
    def result_like(self) -> bool:
        return self.kind != "plain"


def mask(text: str) -> str:
    """Blank out URLs, dates, comments and list markers so their digits are not read as claims."""
    for pattern in MASKS:
        text = re.sub(pattern, lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    return text


def extract_numbers(text: str) -> List[Num]:
    text = mask(text)
    found: List[Num] = []
    for m in NUM_RE.finditer(text):
        raw, suf = m.group("num"), (m.group("suf") or "").strip().lower()
        if (m.group("suf") or "") in ("m", "b") and not m.group("cur"):
            continue  # 5m, 3b without a currency sign: metres, minutes, not millions
        if not suf and m.end() < len(text) and text[m.end()].isalpha():
            continue  # 3rd, 10am, 5km
        value = float(raw.replace(",", ""))
        if not suf and not m.group("cur") and "," not in raw and "." not in raw and 1900 <= value <= 2100:
            continue  # a year
        scale = SCALE.get(suf, 1.0)
        kind = ("pct" if suf in ("%", "percent") else "mult" if suf in ("x", "×", "times")
                else "scale" if scale != 1.0 else "money" if m.group("cur") else "plain")
        found.append(Num(m.group(0).strip(), value, value * scale, kind,
                         len(raw.split(".")[1]) if "." in raw else 0, m.start(), m.end()))
    for m in WORD_RE.finditer(text):
        found.append(Num(m.group(0), WORD_RATIO[m.group(1).lower()], WORD_RATIO[m.group(1).lower()],
                         "word", 1, m.start(), m.end()))
    return sorted(found, key=lambda n: n.start)


def value_of(raw: Any) -> Optional[float]:
    """A metric value as a float: None when blank, ValueError when present but unreadable."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        raise ValueError(f"not a number: {raw!r}")
    if isinstance(raw, (int, float)):
        return float(raw)
    nums = extract_numbers(str(raw).strip())
    if len(nums) != 1:
        # a lone year such as "2026" is skipped by extract_numbers; accept a plain numeric string
        try:
            return float(str(raw).replace(",", "").strip())
        except ValueError:
            raise ValueError(f"not a single number: {raw!r}")
    return nums[0].scaled if nums[0].kind != "pct" else nums[0].value


class Metric:
    def __init__(self, index: int, entry: Dict[str, Any]):
        self.index = index
        self.name = str(entry.get("metric") or "").strip()
        self.unit = str(entry.get("unit") or "").strip()
        self.period = str(entry.get("period") or "").strip()
        self.source = str(entry.get("source") or "").strip()
        self.raw = {"before": entry.get("before"), "after": entry.get("after")}
        self.unreadable: List[str] = []
        self.before = self._read("before")
        self.after = self._read("after")

    def _read(self, field: str) -> Optional[float]:
        try:
            return value_of(self.raw[field])
        except ValueError:
            self.unreadable.append(f"{field} (read as {self.raw[field]!r}, not a number)")
            return None

    @property
    def label(self) -> str:
        return self.name or f"metrics[{self.index}]"

    @property
    def delta(self) -> Optional[float]:
        return None if self.before is None or self.after is None else self.after - self.before

    @property
    def pct(self) -> Optional[float]:
        if self.delta is None or not self.before:
            return None
        return self.delta / abs(self.before) * 100

    @property
    def ratio(self) -> Optional[float]:
        if not self.before or not self.after or self.before < 0 or self.after < 0:
            return None
        return max(self.before, self.after) / min(self.before, self.after)

    def gaps(self) -> List[Tuple[str, str]]:
        """(rule, what is missing) for this metric, reported as missing and never scored as zero."""
        out = []
        if not self.name:
            out.append(("metric-unnamed", "metric name"))
        if self.before is None and not any(u.startswith("before") for u in self.unreadable):
            out.append(("metric-no-baseline", "before (the baseline)"))
        if self.after is None and not any(u.startswith("after") for u in self.unreadable):
            out.append(("metric-no-result", "after"))
        if not self.period:
            out.append(("metric-no-period", "period (the timeframe)"))
        if not self.source:
            out.append(("metric-no-source", "source"))
        if not self.unit:
            out.append(("metric-no-unit", "unit"))
        out += [("metric-unreadable", u) for u in self.unreadable]
        return out


def load_metrics(path: str) -> Tuple[List[Metric], List[Dict[str, Any]]]:
    """Return (metrics, facts) from a metrics JSON file: a list, or {"metrics": [...], "facts": [...]}."""
    data = load_json(path, "metrics")
    facts: List[Dict[str, Any]] = []
    if isinstance(data, dict):
        entries, facts = data.get("metrics"), data.get("facts") or []
        if not isinstance(entries, list):
            raise InputError(f"metrics file {path} needs a \"metrics\" list (or be a JSON list of metrics)")
    elif isinstance(data, list):
        entries = data
    else:
        raise InputError(f"metrics file {path} must be a JSON list or object, got {type(data).__name__}")
    if not entries:
        raise InputError(f"metrics file {path} has no metrics")
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise InputError(f"metrics file {path}: entry {i} is not an object")
    if not isinstance(facts, list) or any(not isinstance(f, dict) for f in facts):
        raise InputError(f"metrics file {path}: \"facts\" must be a list of objects")
    metrics = [Metric(i, e) for i, e in enumerate(entries)]
    if not any(m.name for m in metrics):
        raise InputError(f"metrics file {path}: no entry has a \"metric\" name")
    return metrics, facts


def _close(a: float, b: Optional[float], tol: float) -> bool:
    return b is not None and abs(a - b) <= tol + 1e-9


def candidates(n: Num, m: Metric) -> List[Tuple[str, Optional[float]]]:
    """What a number of this kind could legitimately be for metric m."""
    pct_unit = m.unit.lower() in ("", "%", "percent", "percentage", "pct", "pp", "points")
    if n.kind == "pct":
        out = [("percentage change", abs(m.pct) if m.pct is not None else None)]
        if pct_unit:
            out += [("before", m.before), ("after", m.after),
                    ("change in points", abs(m.delta) if m.delta is not None else None)]
        return out
    if n.kind == "mult":
        return [("ratio", m.ratio)]
    if n.kind == "word":
        return [("ratio", m.ratio)]
    return [("before", m.before), ("after", m.after),
            ("change", abs(m.delta) if m.delta is not None else None)]


def trace(n: Num, metrics: List[Metric], facts: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Trace one number to the metrics file; None means untraced."""
    tol = 0.5 * 10 ** -n.decimals
    if n.kind == "word":
        tol = 0.1
    for m in metrics:
        for what, cand in candidates(n, m):
            if cand is None:
                continue
            scale = (n.scaled / n.value) if n.value else 1.0
            for target, t in ((n.value, tol), (n.scaled, tol * scale)):
                if _close(target, cand, t) or (n.kind == "pct" and _close(target, abs(cand), t)):
                    return {"metric": m.label, "what": what, "index": m.index}
    for f in facts:
        try:
            fv = value_of(f.get("value"))
        except ValueError:
            continue
        if fv is not None and (_close(n.value, fv, tol) or _close(n.scaled, fv, tol * max(1.0, n.scaled / (n.value or 1)))):
            return {"metric": str(f.get("label") or "fact"), "what": "fact", "index": None}
    for m in metrics:
        for p in extract_numbers(m.period):
            if _close(n.value, p.value, tol):
                return {"metric": m.label, "what": "period", "index": m.index}
    return None


def closest(n: Num, metrics: List[Metric]) -> Optional[str]:
    """Nearest value in the metrics file within 25%, to name in a fix."""
    best: Optional[Tuple[float, str]] = None
    for m in metrics:
        for what, cand in candidates(n, m):
            if cand is None or not n.value:
                continue
            gap = abs(cand - n.value) / abs(n.value)
            if gap <= 0.25 and (best is None or gap < best[0]):
                best = (gap, f"'{m.label}' {what} = {cand:g}")
    return best[1] if best else None
