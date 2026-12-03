#!/usr/bin/env python3
"""
survey_results.py - analyse a survey export you supply (Typeform / Google Forms style CSV).

Reports response counts, completion and item non-response, rating-scale distributions with
top-box shares and Wilson 95% intervals, cross-tabs for one segment column with small-cell
warnings, and open-text theme counts from a keyword list you can edit. Small n is flagged
everywhere it applies, never hidden.

Usage:
    python3 survey_results.py responses.csv
    python3 survey_results.py responses.csv --questions questions.json --segment plan
    python3 survey_results.py responses.csv --questions q.json --themes my_themes.json --format json

Exit codes: 0 clean, 1 findings to act on, 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

import survey_core as core
from survey_core import Finding, ci_text, pct
from survey_items import kind, parse_likert, resolve, summarise
from survey_segments import crosstab, load_themes, open_themes

DEFAULT_THEMES = Path(__file__).resolve().parent.parent / "references" / "themes.json"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Analyse a survey responses CSV: counts, completion, non-response, rating scales with Wilson "
                    "intervals, a segment cross-tab and open-text themes.",
        epilog="Exit codes: 0 clean, 1 findings to act on, 2 unusable input.")
    p.add_argument("input", help="responses CSV, one row per respondent and one column per question")
    p.add_argument("--questions", help="questions JSON (id, text, type likert|single|multi|numeric|open, scale); "
                                       "without it, types are inferred and labelled as such")
    p.add_argument("--segment", help="column to cross-tab by (e.g. plan, region)")
    p.add_argument("--themes", help="theme keyword JSON (default: references/themes.json)")
    p.add_argument("--min-n", type=int, default=30, help="answers below this are flagged as small n (default 30)")
    p.add_argument("--top-n", type=int, default=2, help="top-box width: 2 means the top two scale points (default 2)")
    p.add_argument("--item-nonresponse", type=float, default=0.20,
                   help="flag a required question left blank by more than this share (default 0.20)")
    p.add_argument("--completion", type=float, default=0.70,
                   help="flag a completion rate below this share (default 0.70)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    return p


def main() -> int:
    a = build_parser().parse_args()
    if a.min_n < 1 or a.top_n < 1 or not (0 < a.item_nonresponse < 1) or not (0 < a.completion <= 1):
        raise core.InputError("--min-n and --top-n must be at least 1; --item-nonresponse in (0,1); --completion in (0,1]")
    header, rows, ragged = core.load_csv(a.input)
    declared = core.load_questions(a.questions) if a.questions else None
    qs, notes, findings = resolve(header, rows, declared)
    if not qs:
        raise core.InputError(f"no analysable question columns in {a.input}"
                              + (": none of the question ids match a column header" if declared else ""))
    seg = None
    if a.segment:
        if a.segment not in header:
            raise core.InputError(f"--segment '{a.segment}' is not a column; columns are: {', '.join(header)}")
        seg = header.index(a.segment)
    cols = [q["col"] for q in qs]
    empty = [i for i, r in enumerate(rows) if not any(kind(r[c]) == "value" for c in cols)]
    kept = [i for i in range(len(rows)) if i not in set(empty)]
    keep = [rows[i] for i in kept]
    if not keep:
        raise core.InputError(f"every row in {a.input} is blank on all {len(qs)} question columns")
    total = len(keep)
    read = [f"Read {a.input}: {len(rows)} rows, {len(header)} columns, {len(qs)} questions "
            f"({', '.join(f'{k} {v}' for k, v in Counter(q['type'] for q in qs).items())}); "
            + (f"questions from {a.questions}" if declared else "types inferred, no questions file")]
    read += [f"Note: {n}" for n in notes if not n.startswith("no questions file")] + [n for n in notes if n.startswith("no questions file")]
    if ragged:
        read.append(f"Note: {ragged} rows had a different number of fields than the header and were padded or cut")
    if empty:
        read.append(f"Excluded {len(empty)} blank rows (no answer to any question), e.g. data row {empty[0] + 1}")
        findings.append(Finding("blank-responses", f"row {empty[0] + 1}", f"{len(empty)} respondents answered no question at all",
                                "internal heuristic: a row with no answers is a page view, not a response",
                                f"Drop the {len(empty)} blank rows from the export (first at data row {empty[0] + 1}); counts below already exclude them.", 3))
    seen: Dict[tuple, int] = {}
    dups = []
    for i, r in enumerate(keep):
        if tuple(r) in seen:
            dups.append((kept[seen[tuple(r)]] + 1, kept[i] + 1))
        seen.setdefault(tuple(r), i)
    if dups:
        findings.append(Finding("duplicate-rows", f"data rows {dups[0][0]} and {dups[0][1]}", f"{len(dups)} rows repeat an earlier row in every column",
                                "internal heuristic: identical full rows are usually a double submission",
                                f"Remove the later copies (first: row {dups[0][1]}) or confirm they are different people.", 2))

    # completion and item non-response
    req = [q for q in qs if q.get("required", True) is not False]
    state = Counter()
    for r in keep:
        miss = sum(1 for q in req if kind(r[q["col"]]) == "missing")
        state["complete" if miss == 0 else "partial"] += 1
    comp = state["complete"] / total
    nr = {q["id"]: sum(1 for r in keep if kind(r[q["col"]]) == "missing") for q in qs}
    sections: List = [("Response counts and completion", [
        f"Respondents analysed: {total} (blank rows excluded: {len(empty)})",
        f"Completed every required question: {ci_text(state['complete'], total)}; partial: {state['partial']}",
        "Item non-response (share of respondents who left the question blank; 'N/A' answers are not counted as blank):"]
        + [f"  {q['id']}: {nr[q['id']]} blank ({pct(nr[q['id']] / total)})" + ("" if q in req else " [optional]") for q in qs])]
    if comp < a.completion:
        worst = max(req, key=lambda q: nr[q["id"]])
        findings.append(Finding("low-completion", "all required questions", f"only {state['complete']} of {total} respondents ({pct(comp)}) answered every required question",
                                f"internal heuristic: completion below {pct(a.completion)} suggests drop-off (change with --completion)",
                                f"Look at {worst['id']} (blank for {nr[worst['id']]} respondents) and shorten or reorder around it.", 2))
    high = [q for q in req if nr[q["id"]] / total > a.item_nonresponse]
    if high:
        q = max(high, key=lambda q: nr[q["id"]])
        findings.append(Finding("high-item-nonresponse", ", ".join(x["id"] for x in high[:4]),
                                f"{q['id']} \"{q['text'][:60]}\" is blank for {nr[q['id']]} of {total} ({pct(nr[q['id']] / total)}); "
                                f"{len(high)} question(s) are over {pct(a.item_nonresponse)}",
                                f"internal heuristic: more than {pct(a.item_nonresponse)} blank means the answers may not represent everyone (change with --item-nonresponse)",
                                f"Check whether {q['id']} is skippable, confusing or sensitive; report its results only with the {pct(nr[q['id']] / total)} blank rate beside them.", 2))

    # per-question results
    items: List[Dict[str, Any]] = []
    res_lines: List[str] = []
    theme_data = None
    themes = None
    for q in qs:
        vals = [r[q["col"]] for r in keep]
        if q["type"] == "open":
            themes = themes or load_themes(a.themes or str(DEFAULT_THEMES))
            info, lines, f = open_themes(q, vals, themes, a.min_n)
        else:
            info, lines, f = summarise(q, vals, total, a.min_n, a.top_n)
        items.append(info)
        res_lines += lines + [""]
        findings += f
    sections.append(("Question results (95% Wilson intervals; [SMALL] marks n below --min-n)", res_lines[:-1]))

    lik = [q for q in qs if q["type"] == "likert"]
    if len(lik) >= 4:
        flat = []
        for i, r in enumerate(keep):
            vals = [parse_likert(q, [r[q["col"]]]) for q in lik if kind(r[q["col"]]) == "value"]
            nums = [v[0][0] for v in vals if v[0]]
            if len(nums) >= 4 and len(set(nums)) == 1:
                flat.append(kept[i] + 1)
        if flat and len(flat) / total > 0.10:
            findings.append(Finding("straightlining", f"data rows {', '.join(map(str, flat[:3]))}", f"{len(flat)} respondents ({pct(len(flat) / total)}) gave the identical answer to all rating items they answered",
                                    "internal heuristic: more than 10% identical rating patterns suggests satisfying rather than answering",
                                    "Report the results with and without these rows; add one reverse-worded item next time to catch it.", 3))
    seg_data = None
    if seg is not None:
        seg_data, lines, f = crosstab(header, keep, seg, qs, a.min_n, a.top_n)
        sections.append((f"Cross-tab by '{a.segment}'", lines))
        findings += f

    table = ["| Question | n | Top-box | 95% CI |", "|---|---|---|---|"]
    for it in items:
        if it["type"] == "likert" and it.get("ci"):
            table.append(f"| {it['id']} | {it['n']}{' (small n)' if it['n'] < a.min_n else ''} | {pct(it['top_box'] / it['n'])} | {pct(it['ci'][0])} to {pct(it['ci'][1])} |")
    data = {"respondents": total, "blank_excluded": len(empty), "completion": round(comp, 4), "item_nonresponse": nr,
            "items": items, "segment": seg_data, "min_n": a.min_n}
    report = core.build_report("survey_results", read, findings, sections, data,
                               (f"Paste-ready table (top-{a.top_n}-box, likert items)", table) if len(table) > 2 else None)
    return core.emit(report, a.format)


if __name__ == "__main__":
    core.run(main)
