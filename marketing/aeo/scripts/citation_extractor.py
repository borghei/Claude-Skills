#!/usr/bin/env python3
"""
citation_extractor.py - find brand mentions and cited URLs in LLM answers you saved.

The FIRST brand in --brands is yours; the rest are competitors. The tool reports, per saved answer,
whether your brand appears, whether a URL on your domain is cited, how the sentence around the
mention reads (keyword heuristic, not real sentiment analysis) and how you compare with competitors.

Input (JSON list, or {"responses": [...]}), one object per answer:
    {"query": "best CRM for startups", "llm": "ChatGPT", "response": "text", "citations": ["https://..."]}
Plain text: answers separated by a line containing only ---.

Usage:
    python3 citation_extractor.py responses.json --brands "Acme,Globex,Initech"
    python3 citation_extractor.py --responses answers.txt --brands "Acme,Globex" --format json

Exit codes: 0 your brand is in every answer with no negative mention, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s)\]}>\"']+")
POSITIVE = {"best", "leading", "top", "excellent", "recommended", "favorite", "preferred", "outstanding",
            "superior", "trusted", "popular", "premier", "proven", "powerful", "robust", "reliable", "innovative"}
NEGATIVE = {"worst", "poor", "bad", "weak", "outdated", "deprecated", "lagging", "inferior", "failing", "questionable",
            "unreliable", "abandoned", "discontinued", "criticized", "controversial", "lawsuit", "scandal", "expensive", "slow"}
NEGATORS = {"not", "no", "never", "isn't", "wasn't", "aren't", "hardly"}


def sentence_around(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind("\n", 0, start), text.rfind("!", 0, start), text.rfind("?", 0, start))
    cands = [i for i in (text.find(".", end), text.find("\n", end), text.find("!", end), text.find("?", end)) if i != -1]
    right = min(cands) + 1 if cands else len(text)
    return text[left + 1:right].strip()


def classify(sentence: str) -> str:
    toks = re.findall(r"[a-z']+", sentence.lower())
    pos = neg = 0
    for i, t in enumerate(toks):
        negated = any(x in NEGATORS for x in toks[max(0, i - 2):i])
        if t in POSITIVE:
            neg, pos = (neg + 1, pos) if negated else (neg, pos + 1)
        elif t in NEGATIVE:
            pos, neg = (pos + 1, neg) if negated else (pos, neg + 1)
    return "positive" if pos > neg else "negative" if neg > pos else "neutral"


def slug(brand: str) -> str:
    return re.sub(r"[^a-z0-9]", "", brand.lower())


def has_own_url(urls: list[str], brand: str) -> bool:
    s = slug(brand)
    return any(s and s in slug(urlparse(u).netloc) for u in urls)


def load(path: Path) -> tuple[list[dict], list[str]]:
    text = path.read_text(encoding="utf-8")
    skipped: list[str] = []
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("responses", [data])
        if not isinstance(data, list):
            raise ValueError("JSON must be a list of response objects")
        items = []
        for i, r in enumerate(data):
            if isinstance(r, dict) and isinstance(r.get("response"), str) and r["response"].strip():
                items.append(r)
            else:
                skipped.append(f"item {i}: needs an object with a non-empty string \"response\"")
        return items, skipped
    blocks = [b.strip() for b in re.split(r"^\s*---\s*$", text, flags=re.MULTILINE) if b.strip()]
    return [{"query": f"answer {i + 1}", "llm": "unknown", "response": b, "citations": []} for i, b in enumerate(blocks)], skipped


def analyze(responses: list[dict], brands: list[str]) -> dict:
    mine = brands[0]
    mentions, per_response = [], []
    urls_all: set[str] = set()
    for r in responses:
        text = r["response"]
        cites = [c for c in (r.get("citations") or []) if isinstance(c, str)]
        urls = sorted(set(cites + URL_RE.findall(text)))
        urls_all.update(urls)
        found = {}
        for b in brands:
            ms = list(re.finditer(r"(?<!\w)" + re.escape(b) + r"(?!\w)", text, re.IGNORECASE))
            found[b] = len(ms)
            for m in ms:
                sent = sentence_around(text, m.start(), m.end())
                mentions.append({"query": r.get("query", "unknown"), "llm": r.get("llm", "unknown"), "brand": b,
                                 "sentence": sent[:240], "sentiment": classify(sent)})
        per_response.append({"query": r.get("query", "unknown"), "llm": r.get("llm", "unknown"), "counts": found,
                             "urls": urls, "own_url_cited": has_own_url(urls, mine)})
    counts = {b: sum(1 for p in per_response if p["counts"][b]) for b in brands}
    total = sum(sum(p["counts"].values()) for p in per_response)
    sov = {b: round(100 * sum(p["counts"][b] for p in per_response) / total, 1) if total else None for b in brands}
    sent = {b: {k: sum(1 for m in mentions if m["brand"] == b and m["sentiment"] == k) for k in ("positive", "neutral", "negative")} for b in brands}

    findings = []
    for p in per_response:
        if not p["counts"][mine]:
            rivals = [b for b in brands[1:] if p["counts"][b]]
            findings.append({"rule": "absent", "evidence": f'{p["llm"]} answer to "{p["query"]}" does not mention {mine}' + (f" (mentions {', '.join(rivals)})" if rivals else ""),
                             "fix": f'Publish or strengthen one page that answers "{p["query"]}" with a first-sentence definition, a comparison table and sourced figures, then re-ask.'})
        elif p["urls"] and not p["own_url_cited"]:
            findings.append({"rule": "mention-without-citation", "evidence": f'{p["llm"]} names {mine} for "{p["query"]}" but cites {len(p["urls"])} URL(s), none on a {mine} domain: {p["urls"][0]}',
                             "fix": f"Make the page that answers this query crawlable (no login, no PDF-only) and link it from the sources the answer already cites."})
    for m in mentions:
        if m["brand"] == mine and m["sentiment"] == "negative":
            findings.append({"rule": "negative-mention", "evidence": f'{m["llm"]} on "{m["query"]}": "{m["sentence"]}"',
                             "fix": "Find the page the claim comes from (check the answer's cited URLs) and publish a dated correction on your site."})
    lead = [b for b in brands[1:] if counts[b] > counts[mine]]
    if lead:
        findings.append({"rule": "competitor-ahead", "evidence": f'{lead[0]} appears in {counts[lead[0]]} of {len(responses)} answers, {mine} in {counts[mine]}',
                         "fix": f"List the queries where {lead[0]} appears and you do not (rule 'absent' above) and prioritise those pages."})
    return {"responses_read": len(responses), "brands": brands, "answers_with_brand": counts, "share_of_mentions_pct": sov,
            "sentiment": sent, "cited_urls": sorted(urls_all), "mentions": mentions, "findings": findings,
            "caveat": "Share of mentions from fewer than ~10 saved answers is anecdotal (heuristic). Sentiment is a keyword match on one sentence."}


def render(r: dict, skipped: list[str]) -> str:
    mine = r["brands"][0]
    n = r["responses_read"]
    out = ["# LLM citation report", "", f"Read {n} answer(s); tracking {', '.join(r['brands'])} (yours: {mine})."]
    for s in skipped:
        out.append(f"Skipped: {s}")
    out += ["", "| Brand | Answers mentioning | Share of mentions | + / 0 / - |", "|---|---|---|---|"]
    for b in r["brands"]:
        s = r["sentiment"][b]
        sov = r["share_of_mentions_pct"][b]
        out.append(f"| {b} | {r['answers_with_brand'][b]} of {n} | {'n/a' if sov is None else f'{sov}%'} | {s['positive']} / {s['neutral']} / {s['negative']} |")
    out += ["", f"_{r['caveat']}_", ""]
    if r["cited_urls"]:
        out += [f"Cited URLs ({len(r['cited_urls'])}): " + ", ".join(r["cited_urls"][:8]) + (" ..." if len(r["cited_urls"]) > 8 else ""), ""]
    if r["findings"]:
        out.append("## Findings")
        for f in r["findings"]:
            out += [f"- FIX {f['rule']}: {f['evidence']}", f"  Fix: {f['fix']}"]
        out += ["", "## Next actions"]
        order = {"negative-mention": 0, "absent": 1, "mention-without-citation": 2, "competitor-ahead": 3}
        seen = []
        for f in sorted(r["findings"], key=lambda f: order[f["rule"]]):
            if f["rule"] not in seen:
                seen.append(f["rule"])
        for i, rule in enumerate(seen[:3], 1):
            first = next(f for f in r["findings"] if f["rule"] == rule)
            out.append(f"{i}. {rule}: {first['fix']}")
        out += ["", f"FIX {len(r['findings'])} issue{'s' if len(r['findings']) != 1 else ''}"]
    else:
        out.append("PASS")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract brand mentions, cited URLs and share of mentions from saved LLM answers.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="JSON or text file of saved answers")
    ap.add_argument("--responses", help="legacy alias for the positional input")
    ap.add_argument("--brands", required=True, help="comma-separated; the first is your brand")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write output to this file")
    a = ap.parse_args()
    src = a.input or a.responses
    if not src:
        print("error: give the responses file", file=sys.stderr)
        return 2
    brands = list(dict.fromkeys(b.strip() for b in a.brands.split(",") if b.strip()))
    if not brands:
        print("error: --brands needs at least one name", file=sys.stderr)
        return 2
    try:
        responses, skipped = load(Path(src))
    except (OSError, UnicodeDecodeError, ValueError) as e:  # JSONDecodeError is a ValueError
        print(f"error: cannot read {src}: {e}", file=sys.stderr)
        return 2
    if not responses:
        print("error: no usable responses" + (f" ({'; '.join(skipped[:3])})" if skipped else ""), file=sys.stderr)
        return 2
    rep = analyze(responses, brands)
    rep["verdict"] = "PASS" if not rep["findings"] else f"FIX {len(rep['findings'])}"
    rep["skipped"] = skipped
    out = json.dumps(rep, indent=2) if (a.json or a.format == "json") else render(rep, skipped)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if not rep["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
