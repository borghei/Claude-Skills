#!/usr/bin/env python3
"""
Headline and finding checker: does the write-up lead with what the data says, and is it honest
about how much data there is?

Reads a markdown draft and (optionally) the results file behind it. Checks that the title states a
finding rather than a topic, that the opening paragraph carries the result, that small samples come
with a caveat, that causal wording is not used on observational data, and that "significant" is
backed by a test. Thresholds are internal heuristics; change them with the flags.

Usage:
    python3 finding_checker.py draft.md --data results.csv
    python3 finding_checker.py draft.md --data survey.csv --min-n 30 --design observational
    python3 finding_checker.py draft.md --n 14 --format json     # no results file, sample size given by hand

Exit codes: 0 clean, 1 findings, 2 unusable input (BLOCKED line on stderr).
"""

import argparse
import re
from typing import Any, Dict, List, Optional, Tuple

from story_core import Table, Unusable, clip, emit, finding, load_table, parse_num, read_text, report, run

INTERNAL = "internal heuristic"
TOPIC_WORDS = r"(overview|analysis|report|summary|update|results|review|findings|insights|dashboard|deep dive|readout|recap|metrics)"
DIRECTION = re.compile(r"\b(rose|rise[sn]?|fell|fall[s]?|grew|grow[s]?|growth|drop(?:ped|s)?|declin\w+|increas\w+|decreas\w+|higher|lower|"
                       r"more|less|fewer|doubled|tripled|halved|beat|beats|trail\w*|outperform\w*|lag\w*|flat|unchanged|"
                       r"up|down|versus|vs|than|climb\w*|improv\w*|worse|better|drives?|differ\w*)\b", re.I)
CAUSAL = re.compile(r"\b(caused?|causing|because of|due to|driven by|drove|drives|driving|led to|leads to|resulted in|results in|"
                    r"thanks to|as a result of|responsible for|the effect of|the impact of|boosted|triggered)\b", re.I)
DESIGN = re.compile(r"\b(randomi[sz]ed|a/b test|ab test|experiment|controlled trial|holdout|control group|treatment group)\b", re.I)
CAVEAT = re.compile(r"(small sample|limited sample|small n\b|low sample|few respondents|\bn\s*=\s*\d|margin of error|confidence interval|"
                    r"\bCI\b|uncertain|preliminary|directional|tentative|interpret with caution|treat with caution|noisy|"
                    r"may not generalize|cannot say|can't say|does not (?:show|prove)|do(?:es)? not establish|one store|one site)", re.I)
SIGNIF = re.compile(r"\bsignificant(?:ly)?\b", re.I)
TEST = re.compile(r"(\bp\s*[<=>≤]|p-value|confidence interval|\bCI\b|t-test|chi-square|z-test|mann-whitney|anova|standard error)", re.I)


def split_draft(draft: str) -> Tuple[Optional[Tuple[int, str]], List[Tuple[int, str]]]:
    """Return (title line, body paragraphs) where the title is the first H1."""
    title, paras, buf, start = None, [], [], 0
    for ln, raw in enumerate(draft.splitlines(), 1):
        if title is None and raw.startswith("# "):
            title = (ln, raw[2:].strip())
            continue
        if raw.strip() and not raw.lstrip().startswith(("#", "|", "---", "```")):
            start = start or ln
            buf.append(raw.strip())
        elif buf:
            paras.append((start, " ".join(buf)))
            buf, start = [], 0
    if buf:
        paras.append((start, " ".join(buf)))
    return title, paras


def suggest_title(t: Optional[Table]) -> str:
    """Build a paste-ready title from the first measure column (not the sample-size column)."""
    generic = "State the result with its number: '<metric> rose/fell X% from <start> to <end>'."
    if not t:
        return generic
    timed = bool(t.cols("time"))
    for c in (c for c in t.cols("numeric") if c != t.n_column()):
        vals = [(l, v) for l, v in zip(t.labels(), t.values(c)) if v is not None]
        if len(vals) >= 2 and vals[0][1]:
            (l0, a), (l1, b) = vals[0], vals[-1]
            name, pct = c.replace("_", " ").capitalize(), abs(b - a) / abs(a) * 100
            if b == a:
                return f"{name} was the same in {l0} and {l1}"
            if timed:
                return f"{name} {'rose' if b > a else 'fell'} {pct:.0f}% from {l0} to {l1}"
            return f"{name} is {pct:.0f}% {'higher' if b > a else 'lower'} in {l1} than in {l0}"
    return generic


def sample_size(t: Optional[Table], n_arg: Optional[int]) -> Tuple[Optional[int], str, List[Tuple[str, float]]]:
    """Return (n, how it was found, per-row n values)."""
    if n_arg is not None:
        return n_arg, "from --n", []
    if not t:
        return None, "unknown: no results file and no --n", []
    col = t.n_column()
    if col:
        rows = [(lab, v) for lab, v in zip(t.labels(), t.values(col)) if v is not None]
        if rows:
            return int(sum(v for _, v in rows)), f"sum of column '{col}'", rows
    return len(t.rows), "row count (assumes one row per observation; pass --n if rows are aggregates)", []


def check(draft: str, t: Optional[Table], n_arg: Optional[int], min_n: int, design: str) -> Tuple[List[Dict[str, str]], Dict[str, Any]]:
    out: List[Dict[str, str]] = []
    title, paras = split_draft(draft)
    n, how, per_row = sample_size(t, n_arg)
    if title is None:
        out.append(finding("no-title", "draft", clip(draft.strip().splitlines()[0]), "the draft has no '# ' title, so there is no headline to state the finding",
                           INTERNAL, f"Add a first line '# {suggest_title(t)}'."))
    else:
        ln, text = title
        topic = re.fullmatch(rf"(.*\b)?{TOPIC_WORDS}\b.*", text, re.I) is not None
        if not re.search(r"\d", text) and not DIRECTION.search(text):
            out.append(finding("title-not-a-finding", f"draft line {ln}", text, "the title names a topic; it has no number and no direction or comparison word",
                               "internal heuristic (headline states the result)", f"Rewrite as the result, for example: '{suggest_title(t)}'."))
        elif topic and not re.search(r"\d", text):
            out.append(finding("title-not-a-finding", f"draft line {ln}", text, "the title leans on a generic label and carries no figure",
                               INTERNAL, f"Add the number: '{suggest_title(t)}'."))
    if paras:
        ln, first = paras[0]
        if not re.search(r"\d", first) and not DIRECTION.search(first):
            out.append(finding("buried-lede", f"draft line {ln}", clip(first), "the opening paragraph has no figure and no direction word; the result comes later or never",
                               INTERNAL, "Move the main result, with its number, into the first two sentences."))
    caveated = bool(CAVEAT.search(draft))
    if n is not None and n < min_n and not caveated:
        out.append(finding("small-n-no-caveat", "draft", f"n = {n} ({how})", f"sample is below {min_n} and the draft carries no caveat about it",
                           f"internal heuristic (default {min_n}; set --min-n for your field)",
                           f"Add one sentence near the result: 'Based on n = {n}; treat the size of the difference as indicative, not precise.'"))
    small = [(lab, int(v)) for lab, v in per_row if v < min_n and re.search(re.escape(lab), draft, re.I)]
    if small and not caveated:
        names = ", ".join(f"{lab} (n = {v})" for lab, v in small)
        out.append(finding("small-group-cited", "draft", names, f"these groups are quoted but each rests on fewer than {min_n} observations",
                           INTERNAL, "Mark each as 'based on N responses', or merge it into a larger group before comparing."))
    drafted_design = bool(DESIGN.search(draft))
    experimental = design == "experiment" or (design == "unknown" and drafted_design)
    if not experimental:
        basis = "the data is declared observational" if design == "observational" else "neither the draft nor --design says this was randomized"
        for ln, raw in enumerate(draft.splitlines(), 1):
            hits = list(CAUSAL.finditer(raw))
            if hits:
                m = hits[0]
                words = ", ".join(f"'{h.group(0)}'" for h in hits)
                out.append(finding("causal-language", f"draft line {ln}", "..." + raw[max(0, m.start() - 45):m.end() + 45].strip() + "...",
                                   f"{words} state a cause, and {basis}", "internal heuristic (correlation is not evidence of cause)",
                                   f"Replace {words} with 'was associated with' or 'coincided with'; or state the design (randomized test, control group) that supports it and pass --design experiment."))
    for ln, raw in enumerate(draft.splitlines(), 1):
        if SIGNIF.search(raw) and not TEST.search(draft):
            out.append(finding("significance-unsupported", f"draft line {ln}", clip(raw), "'significant' is used but the draft reports no test, p-value or interval",
                               INTERNAL, "Report the test and interval, or replace 'significant' with 'large' or 'clear'."))
            break
    facts = {"title": title[1] if title else None, "n": n, "n_source": how, "design": design + (" (draft mentions a randomized design)" if design == "unknown" and drafted_design else ""),
             "caveat_present": caveated, "suggested_title": suggest_title(t)}
    return out, facts


def main() -> int:
    ap = argparse.ArgumentParser(description="Check that a write-up's title states the finding, small samples are caveated and causal wording is earned.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("draft", help="the write-up (markdown or text)")
    ap.add_argument("--data", help="results file (CSV or JSON) the write-up is based on")
    ap.add_argument("--n", type=int, help="sample size, when the rows of the results file are aggregates")
    ap.add_argument("--min-n", type=int, default=30, help="below this n a caveat is required (internal heuristic, default 30)")
    ap.add_argument("--design", choices=["experiment", "observational", "unknown"], default="unknown",
                    help="how the data was produced; causal wording is allowed only for 'experiment'")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args()
    if a.min_n < 1 or (a.n is not None and a.n < 1):
        raise Unusable("--n and --min-n must be positive whole numbers")
    draft = read_text(a.draft, "draft")
    if len(re.findall(r"[A-Za-z]{2,}", draft)) < 8:
        raise Unusable(f"{a.draft} is too short to be a write-up (fewer than 8 words)")
    t = load_table(a.data) if a.data else None
    findings, facts = check(draft, t, a.n, a.min_n, a.design)
    kinds = {f["rule"] for f in findings}
    actions = []
    if "title-not-a-finding" in kinds or "no-title" in kinds or "buried-lede" in kinds:
        actions.append(f"Rewrite the headline and first paragraph around the result. Suggested: '{facts['suggested_title']}'.")
    if "causal-language" in kinds:
        actions.append("Swap each causal phrase for 'associated with', or state the design that earns it.")
    if kinds & {"small-n-no-caveat", "small-group-cited", "significance-unsupported"}:
        actions.append("State n beside each result and report the test or interval behind any 'significant'.")
    read = (f"{a.draft}: title {('\"' + facts['title'] + '\"') if facts['title'] else 'missing'}; n = {facts['n'] if facts['n'] is not None else 'unknown'} "
            f"({facts['n_source']}); design: {facts['design']}" + (f"; {t.summary()}" if t else ""))
    return emit(report("finding_checker", read, findings, actions, {"facts": facts}), a.format)


if __name__ == "__main__":
    run(main)
