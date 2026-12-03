"""
Style rules for copy_audit.py: glossary terms, sentence/title case, final punctuation, and strings
likely to overflow after translation.

Not a command itself. The expansion table and slot budgets come from references/ux-writing-limits.json
(or --expansion-factor / --budget); they are planning figures, not measurements.
"""

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from uxw_cli import InputError, load_json
from uxw_extract import Entry
from uxw_rules import cap, mk

SMALL = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "at", "by", "from", "as", "but", "nor", "into", "up"}
CASE_KINDS = ("button", "link", "label", "heading")
LIMITS = Path(__file__).resolve().parent.parent / "references" / "ux-writing-limits.json"


def load_glossary(path: str) -> Tuple[List[Tuple[str, List[str]]], Dict[str, Any]]:
    data = load_json(path, "glossary")
    if not isinstance(data, dict):
        raise InputError(f"glossary {path} must be a JSON object of preferred term -> banned variants, got {type(data).__name__}")
    terms = []
    for key, val in data.items():
        if key.startswith("_"):
            continue
        avoid = val.get("avoid", []) if isinstance(val, dict) else val
        avoid = [avoid] if isinstance(avoid, str) else avoid
        if not isinstance(avoid, list) or not all(isinstance(a, str) for a in avoid):
            raise InputError(f"glossary {path}: '{key}' must map to a list of banned variants")
        terms.append((key, [a for a in avoid if a.strip()]))
    if not terms:
        raise InputError(f"glossary {path} has no terms")
    voice = data.get("_voice") if isinstance(data.get("_voice"), dict) else {}
    return terms, voice


def match_case(found: str, pref: str, suffix: str) -> str:
    words = found[: len(found) - len(suffix)].split()
    if len(words) > 1 and all(w[:1].isupper() for w in words):
        return " ".join(cap(w) for w in pref.split()) + suffix
    return (cap(pref) if found[:1].isupper() else pref) + suffix


def compile_terms(terms: List[Tuple[str, List[str]]]) -> list:
    return [(pref, v, re.compile(r"(?<![\w])%s(s|es)?(?![\w])" % re.escape(v), re.I))
            for pref, avoid in terms for v in avoid]


def apply_terms(text: str, pats: list) -> Tuple[str, List[Tuple[str, str]]]:
    hits = []
    for pref, variant, rx in pats:
        if rx.search(text):
            hits.append((pref, variant))
            text = rx.sub(lambda m, p=pref: match_case(m.group(0), p, m.group(1) or ""), text)
    return text, hits


def glossary_findings(entries: List[Entry], pats: list, gpath: str) -> List[Dict[str, Any]]:
    out = []
    for e in entries:
        rewrite, hits = apply_terms(e.text, pats)
        if hits:
            said = "; ".join(f'use "{p}", not "{v}"' for p, v in hits)
            out.append(mk("term-inconsistent", e, e.where, e.text, f"glossary {Path(gpath).name}: {said}",
                          f'Rewrite with the glossary terms: "{rewrite}"', rewrite, 3, heur=False))
    return out


def apply_to_rewrites(findings: List[Dict[str, Any]], pats: list) -> None:
    """Keep proposed rewrites consistent with the glossary (a rewrite must not reintroduce a banned term)."""
    for f in findings:
        old = f.get("rewrite")
        if old and f["rule"] != "term-inconsistent":
            new, hits = apply_terms(old, pats)
            if hits:
                f["fix"] = f["fix"].replace(old, new)
                f["rewrite"] = new


def case_of(text: str) -> Optional[str]:
    t = text.replace("{x}", " ").strip(" .:!?…")
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", t) if not (len(w) > 1 and w.isupper())]
    if len(words) < 2:
        return None
    rest = [w for w in words[1:] if w.lower() not in SMALL]
    if not rest:
        if len(words) == 2 and words[1].lower() in ("in", "up", "out", "on", "off"):
            return "title" if words[1][0].isupper() else "sentence"
        return None
    ups = [w[0].isupper() for w in rest]
    return "title" if all(ups) else "sentence" if not any(ups) else None


def convert(text: str, style: str, keep: set) -> str:
    def fix(m: "re.Match[str]") -> str:
        w, first = m.group(0), m.start() == 0
        if len(w) > 1 and w.isupper() or w in keep or any(c.isupper() for c in w[1:]):
            return w
        if style == "sentence":
            return w if first else w.lower()
        return w if (first and w[0].isupper()) else (w.lower() if w.lower() in SMALL and not first else cap(w))
    return re.sub(r"\{x\}|[A-Za-z][A-Za-z'’-]*", lambda m: m.group(0) if m.group(0) == "{x}" else fix(m), text)


def case_findings(entries: List[Entry], forced: Optional[str], source: str,
                  terms: List[Tuple[str, List[str]]]) -> Tuple[List[Dict[str, Any]], str]:
    items = [(e, case_of(e.text)) for e in entries if e.kind in CASE_KINDS]
    items = [(e, c) for e, c in items if c]
    keep = {p for p, _ in terms if p[:1].isupper()}
    for e, c in items:
        if c == "sentence":
            keep |= {w for w in re.findall(r"(?<=\s)[A-Z][a-z]+", e.text)}
    counts = {"sentence": sum(1 for _, c in items if c == "sentence"), "title": sum(1 for _, c in items if c == "title")}
    total = len(items)
    if forced:
        expected, basis = forced, f"required by {source}"
    elif total >= 3 and max(counts.values()) / total >= 0.6 and counts["sentence"] != counts["title"]:
        expected = max(counts, key=counts.get)
        basis = f"majority style in this input ({counts[expected]} of {total} multi-word labels)"
    else:
        return [], f"sentence {counts['sentence']}, title {counts['title']}"
    out = []
    for e, c in items:
        if c == expected:
            continue
        rewrite = convert(e.text, expected, keep)
        out.append(mk("case-inconsistent", e, e.where, e.text,
                      f"{expected} case expected, {basis}", f'Change to {expected} case: "{rewrite}" (check proper nouns).',
                      rewrite, 1))
    return out, f"sentence {counts['sentence']}, title {counts['title']}; expected {expected}"


def punctuation_findings(entries: List[Entry]) -> List[Dict[str, Any]]:
    out = []
    for e in entries:
        if e.kind in ("button", "link", "label", "heading") and re.search(r"[^.]\.$", e.text) and len(e.text.split()) < 8:
            out.append(mk("punctuation-inconsistent", e, e.where, e.text,
                          "buttons, links, labels and headings carry no final period", f'Remove the period: "{e.text[:-1]}"',
                          e.text[:-1], 1))
    for kind in ("error", "empty"):
        sent = [(e, e.text.rstrip().endswith(".")) for e in entries
                if e.kind == kind and len(e.text.split()) >= 2 and not re.search(r"[?!…]$", e.text.rstrip())]
        dots = sum(1 for _, d in sent if d)
        if len(sent) < 3 or not 0 < dots < len(sent) or min(dots, len(sent) - dots) / len(sent) > 0.4:
            continue
        minority_dot = dots <= len(sent) - dots
        for e, d in sent:
            if d == minority_dot:
                rewrite = e.text.rstrip().rstrip(".") if d else e.text.rstrip() + "."
                style = "no final period" if minority_dot else "a final period"
                out.append(mk("punctuation-inconsistent", e, e.where, e.text,
                              f"{len(sent) - min(dots, len(sent) - dots)} of {len(sent)} {kind} messages use {style}",
                              f'Match the others: "{rewrite}"', rewrite, 1))
    return out


def load_limits(path: Optional[str]) -> Optional[Dict[str, Any]]:
    p = Path(path) if path else LIMITS
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        data["expansion"] = sorted(data["expansion"], key=lambda r: r["max_chars"])
        return data
    except (ValueError, KeyError, TypeError):
        raise InputError(f"{p} is not a valid limits file (needs 'expansion' and 'budgets')")


def factor_for(n: int, limits: Dict[str, Any], override: Optional[float]) -> float:
    if override:
        return override
    return next((r["factor"] for r in limits["expansion"] if n <= r["max_chars"]), limits["expansion"][-1]["factor"])


FILLER_RX = re.compile(r"\b(?:please|simply|just|kindly|now|your|the|a|an|our)\b\s*", re.I)


def overflow_findings(entries: List[Entry], limits: Dict[str, Any], budgets: Dict[str, int],
                      override: Optional[float]) -> List[Dict[str, Any]]:
    out = []
    for e in entries:
        budget = budgets.get(e.kind)
        if not budget:
            continue
        n = len(e.text.replace("{x}", "00"))
        proj = math.ceil(n * factor_for(n, limits, override))
        if proj <= budget:
            continue
        short = re.sub(r"\s+", " ", re.sub(r"\bin order to\b", "to", FILLER_RX.sub("", e.text), flags=re.I)).strip()
        short = cap(short)
        sn = len(short.replace("{x}", "00"))
        sproj = math.ceil(sn * factor_for(sn, limits, override))
        why = (f"{n} chars in the source exceeds the {budget}-char {e.kind} budget" if n > budget else
               f"{n} chars x {factor_for(n, limits, override)} expansion = ~{proj}, over the {e.kind} budget of {budget}")
        if short != e.text and sproj <= budget:
            fix, rewrite = f'Shorten to "{short}" ({sn} chars, ~{sproj} after translation).', short
        elif short != e.text:
            fix, rewrite = (f'Shorten to "{short}" ({sn} chars, ~{sproj} after translation, still over {budget}): also widen the slot to ~{sproj} or let it wrap.', short)
        else:
            fix, rewrite = (f"No filler to cut: widen the {e.kind} slot to ~{proj} chars, allow wrapping, or reword with fewer words.", None)
        out.append(mk("overflow-risk", e, e.where, e.text, f"{why} (planning ratios in references/ux-writing-limits.json; internal heuristic)",
                      fix, rewrite, 2, heur=False))
    return out
