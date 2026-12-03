#!/usr/bin/env python3
"""Route a free-text intent to the best-fit skill(s) in the library.

Scores every skill in the generated catalog (cli/skills.json) by term overlap
between the user's query and the skill's name, tags, domain, and description,
weighting exact name/tag matches highest. Standard library only; no network or
LLM calls — the ranking is deterministic.

Exit codes: 0 a strong match was found, 1 no strong match (weak or none),
2 unusable input (empty query, bad catalog, unknown domain, bad --top).
Scores are an internal heuristic (field weights below), not a benchmark.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# Tokens too common to carry routing signal.
STOPWORDS = {
    "a", "an", "the", "to", "for", "of", "and", "or", "in", "on", "with", "my",
    "me", "i", "we", "our", "this", "that", "it", "is", "are", "do", "does",
    "how", "what", "which", "need", "want", "help", "should", "use", "using",
    "new", "create", "make", "get", "find", "skill",
}

WEIGHTS = {"name": 5.0, "tags": 3.0, "domain": 2.0, "description": 1.0}
# A verbatim multi-word phrase match is far stronger signal than scattered tokens.
PHRASE_BONUS = 6.0
# A top score below this is reported as "no strong match" (internal heuristic:
# one verbatim phrase, or a name hit plus a tag hit).
STRONG = 6.0


def tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t and t not in STOPWORDS}


def normalize(text: str) -> str:
    """Lowercase and reduce to space-separated alphanumerics so phrase matching is
    robust to hyphen/slash/space differences (e.g. 'go-to-market' == 'go to market')."""
    return " ".join(re.split(r"[^a-z0-9]+", text.lower())).strip()


def query_phrases(query_text: str, max_n: int = 4) -> list[str]:
    """Contiguous 2..max_n word shingles of the raw query (stopwords kept, since
    they matter inside a phrase like 'go to market')."""
    words = [w for w in re.split(r"[^a-z0-9]+", query_text.lower()) if w]
    phrases = []
    for n in range(2, max_n + 1):
        for i in range(len(words) - n + 1):
            shingle = words[i:i + n]
            # A phrase must start and end on a content word: "a data" and
            # "respond to a" are noise, "go to market" is signal.
            if shingle[0] in STOPWORDS or shingle[-1] in STOPWORDS:
                continue
            phrases.append(" ".join(shingle))
    return phrases


def find_catalog(explicit: str | None) -> str:
    if explicit:
        return explicit
    here = os.path.dirname(os.path.abspath(__file__))
    # Walk up to a repo root that contains cli/skills.json.
    d = here
    for _ in range(8):
        cand = os.path.join(d, "cli", "skills.json")
        if os.path.isfile(cand):
            return cand
        d = os.path.dirname(d)
    return os.path.join(os.getcwd(), "cli", "skills.json")


def score_skill(query: set[str], phrases: list[str], skill: dict) -> tuple[float, list[str]]:
    fields = {
        "name": (skill.get("name") or "").replace("-", " "),
        "tags": " ".join(skill.get("tags") or []),
        "domain": (skill.get("domain") or "").replace("-", " "),
        "description": skill.get("description") or "",
    }
    total = 0.0
    hits: list[str] = []
    for field, text in fields.items():
        overlap = query & tokenize(text)
        if overlap:
            total += WEIGHTS[field] * len(overlap)
            hits.extend(sorted(overlap))
    # Phrase bonus: a verbatim multi-word phrase in name/tags/description is a strong hit.
    blob = normalize(" ".join(fields.values()))
    for ph in phrases:
        if ph in blob:
            total += PHRASE_BONUS * len(ph.split())
            hits.append(f'"{ph}"')
    # De-dup the reason terms, preserve a stable order.
    seen, reasons = set(), []
    for h in hits:
        if h not in seen:
            seen.add(h)
            reasons.append(h)
    return total, reasons


class InputError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    """Usage errors become one BLOCKED line, exit 2 (no multi-line usage dump)."""

    def error(self, message):
        print(f"BLOCKED: {message} (run with --help for usage).", file=sys.stderr)
        raise SystemExit(2)


def load_skills(catalog_path: str) -> list[dict]:
    try:
        with open(catalog_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read catalog '{catalog_path}': {e}")
    except json.JSONDecodeError as e:
        raise InputError(f"catalog '{catalog_path}' is not valid JSON: {e}")
    skills = data.get("skills") if isinstance(data, dict) else data
    if not isinstance(skills, list) or not skills:
        raise InputError(f"catalog '{catalog_path}' has no skills list "
                         "(expected {\"skills\": [...]}); regenerate with scripts/build_manifest.py")
    clean = []
    for i, s in enumerate(skills):
        if not isinstance(s, dict) or "name" not in s:
            continue
        for key, kind in (("name", str), ("domain", str), ("description", str),
                          ("path", str), ("tags", list)):
            v = s.get(key)
            if key == "name" and not (isinstance(v, str) and v):
                raise InputError(f"catalog '{catalog_path}': entry {i} has a non-string or empty name")
            if v is not None and not isinstance(v, kind):
                raise InputError(f"catalog '{catalog_path}': entry {i} ('{s['name']}') field "
                                 f"'{key}' must be a {kind.__name__}, got {type(v).__name__}")
        if any(not isinstance(t, str) for t in (s.get("tags") or [])):
            raise InputError(f"catalog '{catalog_path}': entry {i} ('{s['name']}') tags must all be strings")
        clean.append(s)
    skills = clean
    if not skills:
        raise InputError(f"catalog '{catalog_path}' has no skill entries with a name")
    return skills


def route(query_text: str, skills: list[dict], top: int, domain: str | None) -> list[dict]:
    query = tokenize(query_text)
    phrases = query_phrases(query_text)

    ranked = []
    for s in skills:
        if domain and s.get("domain") != domain:
            continue
        score, reasons = score_skill(query, phrases, s)
        if score > 0:
            ranked.append({
                "name": s.get("name"),
                "domain": s.get("domain"),
                "path": s.get("path"),
                "score": round(score, 1),
                "matched": reasons,
                "description": s.get("description") or "",
            })
    ranked.sort(key=lambda r: (-r["score"], r["name"] or ""))
    return ranked[:top]


def main(argv: list[str] | None = None) -> int:
    p = _Parser(
        description="Recommend the best-fit skill(s) for an intent. "
                    "Exit 0 strong match, 1 no strong match, 2 unusable input.")
    p.add_argument("query", nargs="*", help="The user's goal, in plain language (quoting is optional).")
    p.add_argument("--input", dest="input_file", help="Read the goal from a text file instead.")
    p.add_argument("--top", type=int, default=3, help="How many candidates to return (default: 3).")
    p.add_argument("--domain", help="Restrict matches to one domain (e.g. finance).")
    p.add_argument("--catalog", help="Path to skills.json (default: auto-discover cli/skills.json).")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", dest="format", action="store_const", const="json",
                   help="Alias for --format json.")
    args = p.parse_args(argv)

    def fail(msg: str) -> int:
        print(f"BLOCKED: {msg}", file=sys.stderr)
        return 2

    query_text = " ".join(args.query) if args.query else None
    if args.input_file:
        try:
            with open(args.input_file, encoding="utf-8") as fh:
                query_text = fh.read()
        except (OSError, UnicodeDecodeError) as e:
            return fail(f"cannot read --input file: {e}")
    if query_text is None or not tokenize(query_text):
        return fail("empty goal: give a request containing at least one content word "
                    "(not only words like 'the', 'a', 'help').")
    query_text = " ".join(query_text.split())
    if args.top < 1:
        return fail(f"--top must be 1 or more (got {args.top}).")

    catalog = find_catalog(args.catalog)
    if not os.path.isfile(catalog):
        return fail(f"catalog not found at '{catalog}'. Pass --catalog or run scripts/build_manifest.py.")
    try:
        skills = load_skills(catalog)
    except InputError as e:
        return fail(str(e))

    if args.domain:
        domains = sorted({s.get("domain") for s in skills if s.get("domain")})
        if args.domain not in domains:
            return fail(f"unknown domain '{args.domain}'. Domains in the catalog: {', '.join(domains)}.")

    results = route(query_text, skills, args.top, args.domain)
    strong = bool(results) and results[0]["score"] >= STRONG
    if strong:
        verdict = f"ROUTED: {results[0]['name']} ({len(results)} candidate(s))"
    elif results:
        verdict = "NO STRONG MATCH: only weak keyword hits"
    else:
        verdict = "NO STRONG MATCH: nothing in the catalog matched"
    fix = ""
    if strong:
        fix = f"Activate {results[0]['name']}: open {results[0]['path']}/SKILL.md and follow it."
    else:
        fix = ("Rephrase the goal with the outcome and the artifact you want "
               "(e.g. 'write a PRD for ...'), or restrict with --domain <domain>.")

    read = f"read {len(skills)} skills from {catalog}; query terms: {sorted(tokenize(query_text))}"

    if args.format == "json":
        print(json.dumps({"verdict": verdict, "strong": strong, "query": query_text,
                          "skills_read": len(skills), "results": results,
                          "next_action": fix}, indent=2))
        return 0 if strong else 1

    print(f"{verdict}\n")
    print(f"Goal: \"{query_text}\"")
    print(f"({read})\n")
    for i, r in enumerate(results, 1):
        print(f"{i}. {r['name']}  ({r['domain']})  score={r['score']} (heuristic)")
        print(f"   path: {r['path']}")
        print(f"   matched on: {', '.join(r['matched'])}")
        print()
    print(f"Next: {fix}")
    return 0 if strong else 1


if __name__ == "__main__":
    raise SystemExit(main())
