"""
Segment cross-tabs and open-text theme counts for survey_results.py.

Not a command itself. Cross-tabs report every group's size and interval and warn on small groups
and small cells; theme counts use keyword lists the user can edit (references/themes.json).
"""

import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

from survey_core import InputError, Finding, ci_text, load_json, pct, wilson
from survey_items import kind, parse_likert

CELL_MIN = 5
MAX_GROUPS = 12
STOP = set("this that with have from they them were been very just like your would about there their what when which "
           "also because more than some into only really much other could should still even over then these those "
           "them does doesnt dont cant its it's i'm ive and the for not but you are was can too get got one".split())


def crosstab(header: List[str], rows: List[List[str]], seg: int, questions: List[Dict[str, Any]],
             min_n: int, topn: int) -> Tuple[Dict[str, Any], List[str], List[Finding]]:
    name = header[seg]
    findings: List[Finding] = []
    groups: Dict[str, List[int]] = {}
    for i, r in enumerate(rows):
        if kind(r[seg]) == "value":
            groups.setdefault(r[seg], []).append(i)
    blank = sum(1 for r in rows if kind(r[seg]) != "value")
    lines = [f"Segment '{name}': " + ", ".join(f"{g} n={len(ix)}" for g, ix in sorted(groups.items()))
             + (f"; {blank} respondents have no value and are left out" if blank else "")]
    data: Dict[str, Any] = {"segment": name, "groups": {g: len(ix) for g, ix in groups.items()}, "no_value": blank, "questions": {}}
    if len(groups) < 2 or len(groups) > MAX_GROUPS:
        why = "has fewer than 2 distinct values" if len(groups) < 2 else f"has {len(groups)} distinct values"
        findings.append(Finding("bad-segment", name, f"segment column '{name}' {why}",
                                f"a segment needs 2 to {MAX_GROUPS} groups (internal heuristic)",
                                "Pick a categorical column such as plan, region or age band, or bucket this one before exporting.", 2))
        return data, lines, findings
    tiny = [f"{g} (n={len(ix)})" for g, ix in sorted(groups.items()) if len(ix) < min_n]
    if tiny:
        findings.append(Finding("small-segment", name, "groups below the minimum size: " + ", ".join(tiny),
                                f"internal heuristic: fewer than {min_n} respondents per group gives intervals too wide to compare",
                                "Treat these groups as indicative only, or merge them into a larger group before comparing.", 1))
    for q in questions:
        if q["col"] == seg:
            continue
        qid, rec = q["id"], {}
        if q["type"] == "likert":
            sc = q.get("scale_norm") or {"min": 1, "max": 5, "labels": None}
            cut = sc["max"] - topn + 1
            lines.append(f'{qid} top-{topn}-box by {name} ("{q["text"]}")')
            stats = []
            for g, ix in sorted(groups.items()):
                ok, _ = parse_likert(dict(q, scale_norm=sc), [rows[i][q["col"]] for i in ix if kind(rows[i][q["col"]]) == "value"])
                k = sum(1 for v in ok if v >= cut)
                stats.append((g, k, len(ok), wilson(k, len(ok))))
                flag = " [SMALL]" if len(ok) < min_n else ""
                lines.append(f"  {g}: {ci_text(k, len(ok))}{flag}")
                rec[g] = {"top_box": k, "n": len(ok)}
            live = [s for s in stats if s[2] > 0]
            if len(live) >= 2:
                hi = max(live, key=lambda s: s[1] / s[2])
                lo = min(live, key=lambda s: s[1] / s[2])
                if hi[3][0] > lo[3][1]:
                    lines.append(f"  {hi[0]} vs {lo[0]}: intervals do not overlap ({pct(hi[1] / hi[2])} vs {pct(lo[1] / lo[2])}); a gap worth reporting, not proof of cause")
                else:
                    lines.append(f"  {hi[0]} vs {lo[0]}: intervals overlap; do not report this as a difference")
        elif q["type"] == "single":
            opts = sorted({rows[i][q["col"]] for i in range(len(rows)) if kind(rows[i][q["col"]]) == "value"})
            if len(opts) > MAX_GROUPS:
                lines.append(f"{qid}: {len(opts)} distinct answers, cross-tab skipped")
                continue
            lines.append(f'{qid} by {name} ("{q["text"]}"): count (row share of the group)')
            small_cells = []
            for g, ix in sorted(groups.items()):
                vals = Counter(rows[i][q["col"]] for i in ix if kind(rows[i][q["col"]]) == "value")
                tot = sum(vals.values())
                lines.append(f"  {g} (n={tot}): " + "; ".join(f"{o} {vals.get(o, 0)} ({pct(vals.get(o, 0) / tot) if tot else 'n/a'})" for o in opts))
                rec[g] = dict(vals)
                small_cells += [f"{g} x {o} = {vals.get(o, 0)}" for o in opts if vals.get(o, 0) < CELL_MIN]
            if small_cells:
                findings.append(Finding("small-cell", qid, f"{len(small_cells)} cells under {CELL_MIN}: " + ", ".join(small_cells[:4]) + (" ..." if len(small_cells) > 4 else ""),
                                        f"internal heuristic: a cell with fewer than {CELL_MIN} respondents is too thin to read as a pattern",
                                        "Merge sparse options or segments, or report these cells as counts without percentages.", 1))
        elif q["type"] == "numeric":
            lines.append(f'{qid} mean by {name} ("{q["text"]}")')
            for g, ix in sorted(groups.items()):
                nums = []
                for i in ix:
                    try:
                        nums.append(float(rows[i][q["col"]].replace(",", "")))
                    except ValueError:
                        pass
                lines.append(f"  {g}: n={len(nums)}" + (f", mean {sum(nums) / len(nums):.2f}" if nums else ", no values") + (" [SMALL]" if len(nums) < min_n else ""))
                rec[g] = {"n": len(nums)}
        else:
            continue
        data["questions"][qid] = rec
    return data, lines, findings


def load_themes(path: str) -> Dict[str, List[str]]:
    raw = load_json(path, "themes JSON")
    themes = raw.get("themes") if isinstance(raw, dict) else None
    if not isinstance(themes, dict) or not themes:
        raise InputError(f"{path} must be an object with a non-empty 'themes' object of name -> keyword list")
    for k, v in themes.items():
        if not isinstance(v, list) or not v or not all(isinstance(w, str) and w.strip() for w in v):
            raise InputError(f"{path}: theme '{k}' needs a non-empty list of keyword strings")
    return {k: [w.strip().lower() for w in v] for k, v in themes.items()}


def open_themes(q: Dict[str, Any], vals: List[str], themes: Dict[str, List[str]], min_n: int
                ) -> Tuple[Dict[str, Any], List[str], List[Finding]]:
    qid = q["id"]
    texts = [v for v in vals if kind(v) == "value"]
    n = len(texts)
    pats = {t: re.compile("|".join(r"\b" + re.escape(w) for w in ws), re.I) for t, ws in themes.items()}
    hits = {t: [x for x in texts if p.search(x)] for t, p in pats.items()}
    matched = {x for h in hits.values() for x in h}
    unmatched = [x for x in texts if x not in matched]
    flag = f" [SMALL n={n}]" if n < min_n else ""
    lines = [f'{qid} [open] "{q["text"]}": {n} answers{flag}; a response can count under several themes']
    for t, h in sorted(hits.items(), key=lambda kv: -len(kv[1])):
        quote = (h[0][:80] + ("..." if len(h[0]) > 80 else "")) if h else ""
        lines.append(f"  {t}: {ci_text(len(h), n)}" + (f'  e.g. "{quote}"' if quote else ""))
    words = Counter(w for x in unmatched for w in set(re.findall(r"[a-z']{4,}", x.lower())) if w not in STOP)
    sugg = [w for w, c in words.most_common(8) if c >= 2]
    lines.append(f"  no theme: {len(unmatched)} of {n}" + (f"; frequent words in them (candidates for themes.json): {', '.join(sugg)}" if sugg else ""))
    findings: List[Finding] = []
    if n and len(unmatched) > n / 2:
        findings.append(Finding("themes-low-coverage", qid, f"{len(unmatched)} of {n} answers match no theme, e.g. \"{unmatched[0][:70]}\"",
                                "internal heuristic: a theme list that misses over half the answers is not describing them",
                                "Add keywords from the candidate words above to your themes file and re-run with --themes.", 4))
    if n < min_n:
        findings.append(Finding("small-n", qid, f"only {n} open-text answers; theme shares are wide",
                                f"internal heuristic: fewer than {min_n} answers cannot support theme percentages",
                                "Read every answer by hand and quote them instead of reporting percentages.", 1))
    return {"id": qid, "type": "open", "n": n, "themes": {t: len(h) for t, h in hits.items()}, "no_theme": len(unmatched)}, lines, findings
