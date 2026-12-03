"""
Question resolution and per-question summaries for survey_results.py.

Not a command itself. Matches questions to CSV columns (or infers types when no questions file is
given and says so), then summarises likert, single, multi and numeric items with Wilson intervals.
Open-text and segment work lives in survey_segments.py.
"""

import statistics
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from survey_core import (MISSING, NOT_APPLICABLE, TYPES, Finding, ci_text, pct, wilson)

META = ("timestamp", "submitted", "submit date", "start date", "response id", "respondent", "token",
        "email", "network id", "landed", "ip address", "user agent", "name")
SMALL_RULE = "internal heuristic: an interval from fewer than {n} answers is too wide to compare groups"


def kind(v: str) -> str:
    low = v.strip().lower()
    return "missing" if low in MISSING else ("na" if low in NOT_APPLICABLE else "value")


def to_number(v: str) -> Optional[float]:
    try:
        return float(v.replace(",", "")) if v.replace(",", "").strip() else None
    except ValueError:
        return None


def infer_question(col: str, vals: List[str]) -> Optional[Dict[str, Any]]:
    present = [v for v in vals if kind(v) == "value"]
    name = col.lower().replace("_", " ").replace("-", " ").strip()
    if name == "id" or name.endswith(" id") or any(m in name for m in META) or not present:
        return None
    nums = [to_number(v) for v in present]
    base = {"id": col, "text": col, "type": "", "options": None, "scale_norm": None, "inferred": True}
    if all(n is not None for n in nums):
        lo, hi = min(nums), max(nums)
        if all(n == int(n) for n in nums) and lo >= 0 and hi <= 10 and hi - lo >= 2 and len(set(nums)) <= 11:
            top = 5 if hi <= 5 else 7 if hi <= 7 else 10
            return dict(base, type="likert", scale_norm={"min": 0 if lo == 0 else 1, "max": top, "labels": None})
        return dict(base, type="numeric")
    distinct = len(set(present))
    if sum(len(v) for v in present) / len(present) > 30 or distinct > 0.6 * len(present) and len(present) > 20:
        return dict(base, type="open")
    return dict(base, type="single") if distinct <= 12 else None


def resolve(header: List[str], rows: List[List[str]], questions: Optional[List[Dict[str, Any]]]
            ) -> Tuple[List[Dict[str, Any]], List[str], List[Finding]]:
    """Return (questions with column index, notes for the Read block, findings)."""
    lowered = {h.lower(): i for i, h in enumerate(header)}
    notes: List[str] = []
    findings: List[Finding] = []
    out: List[Dict[str, Any]] = []
    if questions is None:
        for i, h in enumerate(header):
            q = infer_question(h, [r[i] for r in rows])
            if q:
                out.append(dict(q, col=i))
        notes.append("no questions file: types inferred from the data (check them): "
                     + ", ".join(f"{q['id']}={q['type']}" for q in out))
        return out, notes, findings
    for q in questions:
        qid = str(q.get("id", f"Q{q['_index']}")).strip()
        col = lowered.get(qid.lower(), lowered.get(str(q.get("text", "")).strip().lower()))
        if col is None:
            findings.append(Finding("question-not-in-file", qid,
                                    f"question id '{qid}' matches no CSV column (columns: {', '.join(header[:6])}...)",
                                    "each question id must equal a column header in the responses file",
                                    f"Rename the id to the exact column header or fix the header in the export.", 3))
            continue
        if q.get("type") not in TYPES:
            notes.append(f"skipped {qid}: type {q.get('type')!r} is not one of {', '.join(TYPES)}")
            continue
        out.append(dict(q, id=qid, col=col, text=q.get("text") or header[col], inferred=False))
    return out, notes, findings


def parse_likert(q: Dict[str, Any], vals: List[str]) -> Tuple[List[int], List[str]]:
    sc = q["scale_norm"]
    labels = [str(x).strip().lower() for x in sc["labels"]] if sc and sc.get("labels") else []
    ok, bad = [], []
    for v in vals:
        n = to_number(v)
        if n is None and v.strip().lower() in labels:
            n = sc["min"] + labels.index(v.strip().lower())
        if n is not None and n == int(n) and sc["min"] <= n <= sc["max"]:
            ok.append(int(n))
        else:
            bad.append(v)
    return ok, bad


def summarise(q: Dict[str, Any], vals: List[str], total: int, min_n: int, topn: int
              ) -> Tuple[Dict[str, Any], List[str], List[Finding]]:
    qid, typ = q["id"], q["type"]
    kinds = [kind(v) for v in vals]
    given = [v for v, k in zip(vals, kinds) if k == "value"]
    na = kinds.count("na")
    info: Dict[str, Any] = {"id": qid, "type": typ, "answered": len(given), "missing": kinds.count("missing"), "not_applicable": na}
    findings: List[Finding] = []
    lines = [f'{qid} [{typ}] "{q["text"]}"']
    def small(n: int) -> str:
        return f" [SMALL n={n}]" if n < min_n else ""
    if typ == "likert":
        sc = q.get("scale_norm") or {"min": 1, "max": 5, "labels": None}
        q = dict(q, scale_norm=sc)
        ok, bad = parse_likert(q, given)
        cut = sc["max"] - topn + 1
        top = sum(1 for v in ok if v >= cut)
        counts = Counter(ok)
        info.update(n=len(ok), mean=round(sum(ok) / len(ok), 2) if ok else None, top_box=top, top_n=topn,
                    distribution={str(v): counts.get(v, 0) for v in range(sc["min"], sc["max"] + 1)},
                    ci=wilson(top, len(ok)))
        lines.append(f"  n={len(ok)}{small(len(ok))}, not applicable={na}, mean {info['mean'] if ok else 'n/a'}; "
                     f"top-{topn}-box ({cut}-{sc['max']}): {ci_text(top, len(ok))}")
        lines.append("  " + "  ".join(f"{v}:{c} ({pct(c / len(ok))})" for v, c in sorted(counts.items())) if ok else "  no valid answers")
        if bad:
            findings.append(Finding("unreadable-values", qid, f"{len(bad)} answers are not on the {sc['min']}-{sc['max']} scale, e.g. {bad[0]!r}",
                                    "likert answers must be integers within the declared scale or one of its labels",
                                    f"Fix the scale in the questions file, or clean {bad[0]!r} in the export; these answers were left out of n.", 2))
        n_used = len(ok)
    elif typ == "numeric":
        nums = [to_number(v) for v in given]
        ok = [n for n in nums if n is not None]
        bad = [v for v, n in zip(given, nums) if n is None]
        n_used = len(ok)
        info.update(n=n_used)
        if ok:
            info.update(min=min(ok), median=statistics.median(ok), mean=round(statistics.fmean(ok), 2), max=max(ok))
            lines.append(f"  n={n_used}{small(n_used)}: min {min(ok):g}, median {statistics.median(ok):g}, mean {statistics.fmean(ok):.2f}, max {max(ok):g}")
        sc = q.get("scale_norm")
        if sc and ok and (min(ok) < sc["min"] or max(ok) > sc["max"]):
            out = next(n for n in ok if n < sc["min"] or n > sc["max"])
            findings.append(Finding("out-of-range", qid, f"value {out:g} lies outside the declared {sc['min']}-{sc['max']} range",
                                    "answers must fall inside the scale in the questions file", "Check the entry for a typo or widen the declared range.", 3))
        if bad:
            findings.append(Finding("unreadable-values", qid, f"{len(bad)} answers are not numbers, e.g. {bad[0]!r}",
                                    "numeric questions need numeric answers", f"Clean {bad[0]!r} in the export; these answers were left out of n.", 2))
    else:  # single or multi
        sep = q.get("separator") or (";" if any(";" in v for v in given) else ",")
        picks = [[p.strip() for p in v.split(sep) if p.strip()] if typ == "multi" else [v] for v in given]
        counts = Counter(p for ps in picks for p in set(ps))
        n_used = len(given)
        declared = q.get("options") if isinstance(q.get("options"), list) else None
        info.update(n=n_used, counts=dict(counts.most_common()))
        lines.append(f"  n={n_used}{small(n_used)}, not applicable={na}" + ("; share of respondents, may sum above 100%" if typ == "multi" else ""))
        names = list(declared or []) + [o for o in counts if o not in (declared or [])]
        for o in sorted(names, key=lambda o: -counts.get(o, 0)):
            lines.append(f"  {o}: {ci_text(counts.get(o, 0), n_used)}")
        extra = [o for o in counts if declared and o not in declared and not any(d.lower().startswith("other") for d in declared)]
        if extra:
            findings.append(Finding("undeclared-answer", qid, f"answers not in the declared options: {', '.join(repr(e) for e in extra[:3])}",
                                    "every answer should match a declared option (or the question needs an Other option)",
                                    "Add these to the options list in the questions file, or recode them in the export.", 4))
    if n_used < min_n:
        findings.append(Finding("small-n", qid, f"only {n_used} usable answers (of {total} respondents); intervals above are wide",
                                SMALL_RULE.format(n=min_n),
                                "Report this item as indicative only, collect more responses, or merge it into a larger group.", 1))
    return info, lines, findings
