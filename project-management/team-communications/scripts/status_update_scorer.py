#!/usr/bin/env python3
"""Check a draft status update for the four load-bearing elements and for skim-readability.

Reads a JSON draft ({"title", "audience", "body"}) or a plain markdown/text draft and reports
findings that each quote the draft, name the rule and threshold, and give a rewrite or a line to add.
There is no 0-100 score: a single number cannot tell a weak update from a strong one reliably.

Usage:
    python3 status_update_scorer.py assets/sample_status_update.json
    python3 status_update_scorer.py --input draft.md --format json
    python3 status_update_scorer.py --text draft.md --audience exec

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

MIN_WORDS = 15  # below this the text is not a status update; refuse rather than score it

# Thresholds are internal heuristics for a skimmable update, not published benchmarks.
MAX_AVG_SENTENCE = 22
MAX_PARAGRAPH_WORDS = 80
MAX_TOTAL_WORDS = 400
MIN_NUMBERS = 3
MIN_HEADINGS = 3
MIN_BULLETS = 3

ELEMENT_CUES: Dict[str, List[str]] = {
    "progress": [r"\bshipped\b", r"\blanded\b", r"\bcompleted?\b", r"\bdelivered\b",
                 r"\bprogress\b", r"\bhighlights?\b", r"\bdone this week\b", r"\bmerged\b"],
    "risk": [r"\brisks?\b", r"\bblocked?\b", r"\bblockers?\b", r"\bat risk\b",
             r"\bslip(?:ping|page)?\b", r"\bconcerns?\b", r"\bthreat\b", r"\bdelay(?:ed|s)?\b"],
    "decision": [r"\bdecisions? needed\b", r"\bneed a decision\b", r"\bdecide\b",
                 r"\bapprov(?:e|al)\b", r"\bsign-?off\b", r"\btrade-?off\b",
                 r"\brecommend(?:ation)?\b", r"\bno decisions? needed\b"],
    "ask": [r"\basks?\b", r"\bwe need\b", r"\brequesting\b", r"\bhelp with\b",
            r"\bunblock\b", r"\bplease\b", r"\bby (?:mon|tue|wed|thu|fri)"],
}
ADD_LINES = {
    "progress": "Progress: <what shipped or moved this period, with a number, e.g. '3 of 5 migrations done'>.",
    "risk": "Risk: <top risk> - owner <name>, mitigation by <date>.",
    "decision": "Decision needed: <the choice> - approver <name>, by <date> (or: No decisions needed).",
    "ask": "Ask: <one specific request> from <person/team> by <day>.",
}
HEDGES = [r"somewhat", r"fairly", r"mostly", r"should be fine", r"hopefully", r"more or less",
          r"on track-?ish", r"we think", r"probably", r"kind of"]
JARGON = {
    r"synerg\w*": "working together (name who and on what)",
    r"leverag\w*": "use",
    r"circle back": "follow up on <date>",
    r"boil the ocean": "take on too much",
    r"north star": "goal",
    r"double down": "invest more in <named thing>",
    r"bandwidth": "time or capacity",
    r"low-hanging fruit": "quick win (name it)",
    r"paradigm": "approach",
}
STATUS_TOKENS = [r"\bgreen\b", r"\byellow\b", r"\bamber\b", r"\bred\b",
                 r"\bon track\b", r"\bat risk\b", r"\boff track\b"]


def _die(msg: str) -> None:
    """Unusable input: one line on stderr, exit 2."""
    print(msg, file=sys.stderr)
    sys.exit(2)


def read_draft(args: argparse.Namespace) -> Dict[str, Any]:
    """Load the draft from a JSON payload or a text/markdown file; exit 2 if unusable."""
    src = args.input or args.text or args.path
    if not src:
        _die("error: give a draft file path (positional, --input or --text; --text takes a file path, not inline text)")
    path = Path(src)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        _die(f"error: file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        _die(f"error: cannot read {path}: {exc}")
    as_json = bool(args.input or args.path) and path.suffix.lower() == ".json" or \
        (not args.text and raw.lstrip().startswith("{"))
    if as_json:
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            _die(f"error: {path} is not valid JSON ({exc.msg}, line {exc.lineno})")
        if not isinstance(doc, dict) or not isinstance(doc.get("body"), str):
            _die("error: status JSON needs a 'body' key holding the draft text")
        doc.setdefault("title", path.stem)
        doc.setdefault("audience", args.audience)
    else:
        doc = {"title": path.stem, "audience": args.audience, "body": raw}
    words = re.findall(r"[A-Za-z0-9']+", doc["body"])
    if len(words) < MIN_WORDS:
        _die(f"error: draft has {len(words)} words; need at least {MIN_WORDS} to be a status update")
    return doc


def split_sentences(body: str) -> List[str]:
    """Split prose into sentences, skipping headings and stripping bullet markers."""
    out: List[str] = []
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^(?:[-*+>]|\d+[.)])\s+", "", line)
        out.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+", line) if s.strip())
    return out


def _words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text))


def _clip(text: str, n: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "..."


def _split_long(sentence: str) -> str:
    """Suggest a split of a long sentence at the joint nearest its middle."""
    mid = len(sentence) / 2
    cands = [m.start() for m in re.finditer(r",\s+|\s+(?:and|but|which|so)\s+", sentence)]
    if not cands:
        return "split it into two sentences, one claim each"
    cut = min(cands, key=lambda i: abs(i - mid))
    left = sentence[:cut].rstrip(" ,") + "."
    right = re.sub(r"^[,\s]+(?:and|but|which|so)?\s*", "", sentence[cut:]).strip()
    return f'"{_clip(left, 80)}" / "{_clip(right[:1].upper() + right[1:], 80)}"'


def check(body: str) -> Dict[str, Any]:
    """Run every rule on the draft; return findings, metrics, element map and suggested additions."""
    low = body.lower()
    findings: List[Dict[str, str]] = []
    sents = split_sentences(body)

    elements = {k: any(re.search(p, low) for p in cues) for k, cues in ELEMENT_CUES.items()}
    first = _clip(sents[0]) if sents else ""
    for key, ok in elements.items():
        if not ok:
            findings.append({"rule": f"missing {key}", "quote": first, "threshold":
                             "every update carries progress, risk, decision and ask (heuristic)",
                             "fix": f"Add the line: {ADD_LINES[key]}"})

    opening = " ".join(sents[:2]).lower()
    if not any(re.search(p, opening) for p in STATUS_TOKENS):
        findings.append({"rule": "verdict not in lede", "quote": first,
                         "threshold": "overall status (green/yellow/red, on track/at risk) in the first two sentences",
                         "fix": f'Open with: "Status: <GREEN|YELLOW|RED>. {_clip(sents[0], 70) if sents else ""}"'})

    lens = [(_words(s), s) for s in sents]
    avg = round(sum(n for n, _ in lens) / len(lens), 1) if lens else 0.0
    if avg > MAX_AVG_SENTENCE:
        n, longest = max(lens)
        findings.append({"rule": "sentences too long", "quote": _clip(longest),
                         "threshold": f"average {avg} words per sentence; target <= {MAX_AVG_SENTENCE} (heuristic)",
                         "fix": f"Split the longest ({n} words): {_split_long(longest)}"})

    numbers = re.findall(r"\b\d+(?:[.,]\d+)?%?", body)
    if len(numbers) < MIN_NUMBERS:
        findings.append({"rule": "too few quantified claims", "quote": first,
                         "threshold": f"{len(numbers)} numbers found; want >= {MIN_NUMBERS} (heuristic)",
                         "fix": "Attach a number to progress (e.g. '4 of 6 tickets closed') and to the risk (days of slip)."})

    for pat in HEDGES:
        for m in re.finditer(pat, body, flags=re.IGNORECASE):
            sent = next((s for s in sents if m.group(0).lower() in s.lower()), m.group(0))
            fixed = re.sub(pat, "", sent, count=1, flags=re.IGNORECASE)
            fixed = re.sub(r"\s{2,}", " ", fixed).replace(" ,", ",").strip()
            findings.append({"rule": "hedge", "quote": _clip(sent),
                             "threshold": f"'{m.group(0)}' hides a position (heuristic word list)",
                             "fix": f'State the fact or the unknown plainly, e.g. "{_clip(fixed)}"'})
    for pat, repl in JARGON.items():
        for m in re.finditer(pat, body, flags=re.IGNORECASE):
            sent = next((s for s in sents if m.group(0).lower() in s.lower()), m.group(0))
            findings.append({"rule": "jargon", "quote": _clip(sent),
                             "threshold": f"'{m.group(0)}' (heuristic word list)",
                             "fix": f"Replace '{m.group(0)}' with: {repl}"})

    lines = [ln for ln in body.splitlines() if ln.strip()]
    headings = sum(1 for ln in lines if ln.lstrip().startswith("#"))
    bullets = sum(1 for ln in lines if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", ln))
    paras = [p for p in re.split(r"\n\s*\n", body)
             if p.strip() and not re.match(r"\s*(?:#|[-*+]\s|\d+[.)]\s)", p)]
    longest_p = max(paras, key=_words, default="")
    total = _words(body)
    if headings < MIN_HEADINGS:
        findings.append({"rule": "too few headings", "quote": first,
                         "threshold": f"{headings} headings; want >= {MIN_HEADINGS} (heuristic)",
                         "fix": "Add headings: '## Progress', '## Risks', '## Decisions and asks'."})
    if bullets < MIN_BULLETS:
        findings.append({"rule": "too few bullets", "quote": first,
                         "threshold": f"{bullets} bullets; want >= {MIN_BULLETS} (heuristic)",
                         "fix": "Turn each progress item and each risk into one '- ' bullet."})
    if _words(longest_p) > MAX_PARAGRAPH_WORDS:
        findings.append({"rule": "paragraph too long", "quote": _clip(longest_p),
                         "threshold": f"{_words(longest_p)} words; cap {MAX_PARAGRAPH_WORDS} (heuristic)",
                         "fix": "Break it into bullets, one claim per bullet."})
    if total > MAX_TOTAL_WORDS:
        findings.append({"rule": "update too long", "quote": first,
                         "threshold": f"{total} words; cap {MAX_TOTAL_WORDS} (heuristic)",
                         "fix": f"Cut {total - MAX_TOTAL_WORDS} words; move detail to a linked doc."})

    missing = [k for k, ok in elements.items() if not ok]
    return {
        "metrics": {"words": total, "sentences": len(sents), "avg_sentence_words": avg,
                    "quantified_claims": len(numbers), "headings": headings, "bullets": bullets,
                    "longest_paragraph_words": _words(longest_p)},
        "elements": elements,
        "findings": findings,
        "suggested_additions": [ADD_LINES[k] for k in missing],
    }


def render(report: Dict[str, Any]) -> str:
    """Human-readable report: verdict first, then findings and the paste-ready additions."""
    f = report["findings"]
    m = report["metrics"]
    out = [f"STATUS UPDATE CHECK - {report['title']} (audience: {report['audience']})",
           f"Read: {m['words']} words, {m['sentences']} sentences, {m['headings']} headings, "
           f"{m['bullets']} bullets, {m['quantified_claims']} numbers",
           "Elements: " + ", ".join(f"[{'x' if ok else ' '}] {k}" for k, ok in report["elements"].items()),
           report["verdict"], ""]
    for i, x in enumerate(f, 1):
        out += [f"{i}. {x['rule']}", f"   quote: {x['quote']}", f"   rule:  {x['threshold']}",
                f"   fix:   {x['fix']}"]
    if report["suggested_additions"]:
        out += ["", "PASTE-READY ADDITIONS", ""] + [f"- {a}" for a in report["suggested_additions"]]
    if f:
        out += ["", "NEXT ACTIONS"] + [f"  {i}. {x['fix']}" for i, x in enumerate(f[:3], 1)]
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Check a draft status update for completeness and skim-readability.")
    parser.add_argument("path", nargs="?", help="draft file: JSON ({title, audience, body}) or text/markdown")
    parser.add_argument("--input", help="JSON draft ({title, audience, body}) or text file")
    parser.add_argument("--text", help="alias for --input: path to a markdown/text draft file (not inline text)")
    parser.add_argument("--audience", choices=["exec", "team", "board", "customer"], default="exec",
                        help="reader the draft targets when none is in the file (default: exec)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args(argv)
    fmt = "json" if args.json else args.format
    doc = read_draft(args)
    res = check(doc["body"])
    n = len(res["findings"])
    report = {"title": str(doc.get("title", "untitled")), "audience": str(doc.get("audience", args.audience)),
              "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}", **res}
    print(json.dumps(report, indent=2) if fmt == "json" else render(report))
    sys.exit(0 if n == 0 else 1)


if __name__ == "__main__":
    main()
