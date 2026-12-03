#!/usr/bin/env python3
"""
Number-consistency checker: does every figure in the write-up trace back to the results file?

Extracts numbers, percentages, money and multiples from a markdown draft and matches each one to a
value in your CSV/JSON results (cells, totals, means, shares, changes between rows, ratios between
columns, group totals). It flags figures with no counterpart, percent used where the data shows
percentage points (and the reverse), a change reported in the wrong direction, a figure rounded
differently from the data, and "over 50%" style claims that the data does not support.

Usage:
    python3 number_checker.py results.csv draft.md
    python3 number_checker.py results.json draft.md --tolerance 0.5 --format json
    python3 number_checker.py results.csv draft.md --ignore 2.5,1000   # figures that come from elsewhere

Exit codes: 0 every figure traces to the data, 1 findings, 2 unusable input (BLOCKED line on stderr).
"""

import argparse
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

from figure_index import (ALLOWED, CHANGE, INTERNAL, Cand, affinity, build_candidates, display_match, extract,
                          find_matches, fmt, sentence_spans)
from story_core import Table, Unusable, clip, emit, finding, load_table, read_text, report, run

UP = re.compile(r"\b(up|rose|rise[sn]?|grew|grow(?:th|s)?|increas\w*|gain\w*|higher|climb\w*|jump\w*|lift\w*|improv\w*)\b", re.I)
DOWN = re.compile(r"\b(down|fell|fall(?:s|en)?|drop\w*|declin\w*|decreas\w*|lower|shr[au]nk|shrink\w*|dip\w*|reduc\w*)\b", re.I)
OVER = re.compile(r"(over|more than|above|exceed\w*|at least|greater than)\s+(about\s+|roughly\s+)?$", re.I)
UNDER = re.compile(r"(under|less than|below|fewer than|at most|up to)\s+(about\s+|roughly\s+)?$", re.I)
FROM_TO = re.compile(r"\b(rose|rise|rises|grew|climbed|increased|up|fell|dropped|declined|decreased|down|jumped|dipped)\b[^.!?]{0,12}?\bfrom\s+[$€£]?(\d[\d,]*\.?\d*)\s*(?:%|k|m)?[^.!?]{0,40}?\bto\s+[$€£]?(\d[\d,]*\.?\d*)", re.I)
MULT = re.compile(r"\b(doubled|tripled|quadrupled|halved)\b", re.I)
MULT_TARGET = {"doubled": 2.0, "tripled": 3.0, "quadrupled": 4.0, "halved": 0.5}


def check(t: Table, draft: str, tol: float, ignore: List[float]) -> Tuple[List[Dict], List[Dict], int]:
    C, nums = build_candidates(t), extract(draft)
    if not nums:
        raise Unusable("the draft contains no figures to check (no numbers, percentages or amounts found)")
    findings, ledger = [], []
    for p in nums:
        where, q = f"draft line {p['line']}", clip(p["sentence"])
        if any(abs(p["value"] * p["scale"] - g) < 1e-9 for g in ignore):
            ledger.append({"line": p["line"], "figure": p["raw"], "status": "ignored (--ignore)", "source": "outside the data"})
            continue
        pre = OVER.search(p["before"]) or UNDER.search(p["before"])
        if pre and p["unit"] in ("pct", "num"):
            over = bool(OVER.search(p["before"]))
            pool = [c for c in C if c[1] in ALLOWED[p["unit"]] and affinity(p["sentence"], c[3])]
            tgt = p["value"] * p["scale"]
            near = min(pool, key=lambda c: abs(c[0] - tgt), default=None)
            if near and abs(near[0] - tgt) <= 0.1 * abs(tgt):
                strict = "at least" not in p["before"].lower() and "at most" not in p["before"].lower() and "up to" not in p["before"].lower()
                bad = (near[0] <= tgt if strict else near[0] < tgt) if over else (near[0] >= tgt if strict else near[0] > tgt)
                if bad:
                    findings.append(finding("threshold-claim", where, q, f"'{pre.group(1)} {p['raw']}' but the data says {fmt(near[0], p['unit'])} ({near[2]})",
                                            INTERNAL, f"Write the figure itself ({fmt(near[0], p['unit'])}) or flip the claim to '{'under' if over else 'over'} {p['raw']}'."))
                    ledger.append({"line": p["line"], "figure": p["raw"], "status": "contradicted", "source": near[2]})
                    continue
            ledger.append({"line": p["line"], "figure": p["raw"], "status": "bound (not matched to one value)", "source": near[2] if near else "no nearby value"})
            continue
        exact, nearm, nearest = find_matches(p, C, tol)
        hits = exact + nearm
        if p["unit"] == "pp" and not hits:
            alt = [c for c in C if c[1] == "pctchg" and display_match(abs(c[0]), p)]
            if alt:
                findings.append(finding("pct-vs-pp", where, q, f"'{p['raw']}' is used as percentage points, but {fmt(alt[0][0])}% is the relative change ({alt[0][2]})",
                                        INTERNAL, f"Say '{fmt(alt[0][0])}%' (relative change), or report the point difference between the two rates."))
                ledger.append({"line": p["line"], "figure": p["raw"], "status": "pp/percent confusion", "source": alt[0][2]})
                continue
        if not hits:
            note = f" nearest: {fmt(nearest[0], p['unit'])} ({nearest[2]})" if nearest else " no comparable value in the data"
            fix = (f"If you mean {nearest[2]}, write {fmt(nearest[0] if nearest[1] not in CHANGE else abs(nearest[0]), p['unit'])}; if it comes from outside this file, "
                   f"cite its source and pass it in --ignore.") if nearest else "Cite the source of this figure or remove it."
            findings.append(finding("unmatched-number", where, q, f"'{p['raw']}' matches no value in the data within {tol}%;{note}", INTERNAL, fix))
            ledger.append({"line": p["line"], "figure": p["raw"], "status": "unmatched", "source": nearest[2] if nearest else "-"})
            continue
        pref = [c for c in hits if affinity(p["sentence"], c[3])] or hits
        best = (exact and [c for c in pref if c in exact] or pref)[0]
        ctx = p["sentence"][max(0, p["pos"] - 70):p["pos"] + 70]
        up, down = bool(UP.search(ctx)), bool(DOWN.search(ctx))
        chg = [c for c in pref if c[1] in CHANGE]
        problem = None
        if p["unit"] == "pct" and (up or down) and any(c[1] == "ppdiff" for c in pref) and not any(c[1] == "pctchg" for c in pref):
            c = next(c for c in pref if c[1] == "ppdiff")
            problem = ("pct-vs-pp", f"'{p['raw']}' is a difference of {fmt(abs(c[0]))} percentage points ({c[2]}), not a relative change",
                       f"Write '{fmt(abs(c[0]))} percentage points' (or 'pp'); the relative change is a different figure.")
        elif chg and len(chg) == len(pref) and (up != down) and not any((c[0] > 0) == up for c in chg):
            c = chg[0]
            problem = ("direction-mismatch", f"the text says {'up' if up else 'down'} but the data moves {'down' if up else 'up'} ({c[2]}: {fmt(c[0])})",
                       f"Reverse the verb ('{'fell' if up else 'rose'}') or re-check which two periods are compared.")
        elif not exact and nearm:
            c = nearm[0]
            cv = abs(c[0]) if c[1] in CHANGE else c[0]
            correct = str(Decimal(repr(cv / p["scale"])).quantize(Decimal(1).scaleb(-p["decimals"]), ROUND_HALF_UP))
            problem = ("rounding-differs", f"'{p['raw']}' is within {tol}% of {fmt(cv, p['unit'])} ({c[2]}) but does not round to it at the precision shown",
                       f"Write {correct}{p['raw'][len(p['digits']):]} (the data rounded to {p['decimals']} decimals), or state fewer digits.")
        if problem:
            findings.append(finding(problem[0], where, q, problem[1], INTERNAL, problem[2]))
            ledger.append({"line": p["line"], "figure": p["raw"], "status": problem[0], "source": best[2]})
        else:
            ledger.append({"line": p["line"], "figure": p["raw"], "status": "matched", "source": best[2]})
    for ln, raw in enumerate(draft.splitlines(), 1):
        for a, b in sentence_spans(raw):
            sent = raw[a:b]
            for m in MULT.finditer(sent):
                target = MULT_TARGET[m.group(1).lower()]
                cols = {c[3] for c in C if c[1] == "multiple" and affinity(sent[:m.start()], c[3])}
                last = max(cols, key=lambda c: sent.lower().rfind(c.split("_")[0].lower()), default=None)
                pool = [c for c in C if c[1] == "multiple" and c[3] == last]
                if pool and not any(abs(c[0] / target - 1) <= 0.05 for c in pool):
                    near = min(pool, key=lambda c: abs(c[0] - target))
                    findings.append(finding("multiple-claim", f"draft line {ln}", clip(sent), f"'{m.group(1)}' needs a ratio near {target}x; the closest in the data is {near[0]:.2f}x ({near[2]})",
                                            INTERNAL, f"Replace '{m.group(1)}' with the actual change ({near[0]:.2f}x, or {fmt((near[0] - 1) * 100)}%)."))
            for m in FROM_TO.finditer(sent):
                v0, v1 = (float(m.group(i).replace(",", "")) for i in (2, 3))
                word = m.group(1)
                if v0 != v1 and (v1 < v0) == bool(UP.fullmatch(word)) and (UP.fullmatch(word) or DOWN.fullmatch(word)):
                    findings.append(finding("direction-mismatch", f"draft line {ln}", clip(sent), f"'{word} from {m.group(2)} to {m.group(3)}' describes a move the other way round",
                                            INTERNAL, f"Use '{'fell' if UP.fullmatch(word) else 'rose'}' or swap the two figures."))
    return findings, ledger, len(nums)


def sections(rep: Dict[str, Any]) -> List[str]:
    out = ["", f"Claim ledger (paste-ready, {len(rep['ledger'])} figures):", "", "| Line | Figure | Status | Traced to |", "|---|---|---|---|"]
    out += [f"| {r['line']} | {r['figure']} | {r['status']} | {r['source']} |" for r in rep["ledger"][:40]]
    return out + (["| ... | | | (full list: --format json) |"] if len(rep["ledger"]) > 40 else [])


def main() -> int:
    ap = argparse.ArgumentParser(description="Check that every figure in a markdown write-up traces to a CSV/JSON results file.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("data", help="results file (CSV or JSON)")
    ap.add_argument("draft", help="the write-up (markdown or text)")
    ap.add_argument("--tolerance", type=float, default=1.0, help="relative tolerance in percent for a figure that does not round exactly (default 1.0)")
    ap.add_argument("--ignore", default="", help="comma-separated figures that come from outside the data (e.g. 2.5,1000)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args()
    if a.tolerance < 0:
        raise Unusable("--tolerance must be zero or more")
    try:
        ignore = [float(x) for x in a.ignore.split(",") if x.strip()]
    except ValueError:
        raise Unusable("--ignore must be a comma-separated list of numbers")
    t, draft = load_table(a.data), read_text(a.draft, "draft")
    findings, ledger, n = check(t, draft, a.tolerance, ignore)
    bad = {f["rule"] for f in findings}
    actions = []
    if "pct-vs-pp" in bad or "direction-mismatch" in bad or "threshold-claim" in bad:
        actions.append("Fix the claims that say the opposite of the data (percent vs points, direction, over/under) first; readers act on these.")
    if "unmatched-number" in bad:
        actions.append("For each unmatched figure, correct it to the nearest data value or cite its outside source (then pass it in --ignore).")
    if findings:
        actions.append("Re-run this check after editing; keep the claim ledger as the appendix that shows where each figure comes from.")
    matched = sum(r["status"] == "matched" for r in ledger)
    read = f"{t.summary()}; draft {a.draft}: {n} figure(s) found, {matched} matched, tolerance {a.tolerance}%"
    rep = report("number_checker", read, findings, actions, {"ledger": ledger})
    return emit(rep, a.format, sections)


if __name__ == "__main__":
    run(main)
