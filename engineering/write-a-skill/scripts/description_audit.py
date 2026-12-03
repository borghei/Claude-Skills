#!/usr/bin/env python3
"""Audit skill descriptions for activation quality, token budget, and collisions.

Scores each description on budget, trigger presence, filler, and specificity, then
flags pairs of skills whose triggers overlap enough that an assistant would pick
the wrong one.

Usage:
  python3 description_audit.py --input assets/sample_descriptions.json
  python3 description_audit.py --input assets/sample_descriptions.json --format json
  python3 description_audit.py --domain engineering --min-score 70

Exit codes: 0 every description passes, 1 at least one below --min-score,
2 bad input (missing file or directory, invalid JSON, wrong shape).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

MAX_CHARS = 240
CHARS_PER_TOKEN = 4.0

FILLER_WORDS = (
    "comprehensive", "powerful", "robust", "seamless", "cutting-edge", "world-class",
    "best-in-class", "state-of-the-art", "advanced", "leverage", "utilize", "holistic",
    "revolutionary", "next-generation", "enterprise-grade",
)
STOPWORDS = {
    "the", "and", "for", "with", "use", "when", "a", "an", "of", "to", "or", "in", "on",
    "your", "you", "that", "this", "it", "is", "are", "from", "into", "by", "as", "at",
}


class InputError(Exception):
    """Bad input: missing file, invalid JSON or wrong shape (exit 2)."""


def estimate_tokens(text: str) -> int:
    """Estimate the resident token cost of a description (4 chars per token)."""
    return int(round(len(text) / CHARS_PER_TOKEN))


def trigger_terms(description: str) -> List[str]:
    """Extract the distinctive trigger words that drive skill discovery."""
    tail = description.lower()
    match = re.search(r"use when(.*)", tail, re.DOTALL)
    if match:
        tail = match.group(1)
    words = re.findall(r"[a-z][a-z0-9-]{2,}", tail)
    return sorted({w for w in words if w not in STOPWORDS})


def score_description(name: str, description: str) -> Dict[str, Any]:
    """Score one description and return its findings, score, and trigger terms."""
    description = " ".join(description.split())
    findings: List[str] = []
    score = 100

    chars = len(description)
    if chars > MAX_CHARS:
        over = chars - MAX_CHARS
        penalty = min(40, 10 + over // 10)
        score -= penalty
        findings.append(f"{chars} chars — {over} over the {MAX_CHARS}-char budget. Fix: cut from the end, "
                        f"which is now: \"...{description[-40:]}\"")
    elif chars < 60:
        score -= 15
        findings.append(f"{chars} chars (\"{description}\") — too thin to distinguish this skill from neighbours. "
                        "Fix: state what it produces, then add 'Use when <3 phrases a user would type>'")

    if "use when" not in description.lower():
        score -= 25
        findings.append("no 'Use when ...' clause — assistants have nothing to match against. "
                        "Fix: append 'Use when <phrase 1>, <phrase 2>, or <phrase 3>.'")

    triggers = trigger_terms(description)
    if len(triggers) < 5:
        score -= 15
        findings.append(f"only {len(triggers)} distinctive trigger terms ({', '.join(triggers) or 'none'}); "
                        "internal heuristic: aim for 6+. Fix: name the artifacts and verbs a user would type")

    hits = [w for w in FILLER_WORDS if w in description.lower()]
    if hits:
        score -= 5 * len(hits)
        findings.append(f"marketing filler: {', '.join(hits)}. Fix: delete these words; name the concrete output instead")

    readable = name.replace("-", " ").lower()
    if "-" in name and readable in description.lower():
        score -= 10
        findings.append(f"restates the skill name (\"{readable}\") — the name is already in context. Fix: delete it and start with the verb")

    if re.search(r"\b(pairs with|distinct from|see also|complements)\b", description.lower()):
        score -= 10
        findings.append("cross-skill routing prose (pairs with / distinct from / see also) belongs in the body. "
                        "Fix: move that sentence to SKILL.md")

    return {
        "name": name,
        "chars": chars,
        "tokens": estimate_tokens(description),
        "score": max(0, score),
        "triggers": triggers,
        "findings": findings,
    }


def find_collisions(scored: List[Dict[str, Any]], threshold: float) -> List[Dict[str, Any]]:
    """Flag skill pairs whose trigger vocabularies overlap above the threshold."""
    collisions: List[Dict[str, Any]] = []
    for i, left in enumerate(scored):
        for right in scored[i + 1:]:
            a, b = set(left["triggers"]), set(right["triggers"])
            if not a or not b:
                continue
            overlap = len(a & b) / len(a | b)
            if overlap >= threshold:
                collisions.append({
                    "skills": [left["name"], right["name"]],
                    "overlap": round(overlap, 2),
                    "shared_terms": sorted(a & b)[:8],
                })
    return sorted(collisions, key=lambda c: -c["overlap"])


def read_input(input_path: str) -> List[Tuple[str, str]]:
    """Load name/description pairs from a JSON file."""
    try:
        data = json.loads(Path(input_path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"input file not found: {input_path}")
    except json.JSONDecodeError as exc:
        raise InputError(f"input is not valid JSON ({input_path}): {exc}")
    records = data.get("skills") if isinstance(data, dict) else data
    if not isinstance(records, list):
        raise InputError("input must be a list of {name, description} objects")
    if not records:
        raise InputError("input has no records to audit (empty list)")
    pairs: List[Tuple[str, str]] = []
    for i, record in enumerate(records):
        if (not isinstance(record, dict) or not isinstance(record.get("name"), str) or not record["name"].strip()
                or not isinstance(record.get("description"), str)):
            raise InputError(f"record {i} needs a non-empty string 'name' and a string 'description'")
        pairs.append((record["name"], record["description"]))
    return pairs


def frontmatter_description(text: str) -> str:
    """Return the frontmatter description: folded/literal (>, >-, |, |-), quoted or plain."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), len(lines))
    for i in range(1, end):
        match = re.match(r"^description:[ \t]*(.*)$", lines[i])
        if not match:
            continue
        value = match.group(1).strip()
        block: List[str] = []
        for raw in lines[i + 1:end]:
            if raw.strip() and not raw[:1].isspace():
                break
            block.append(raw.strip())
        if re.fullmatch(r"[>|][+-]?", value):
            return " ".join(part for part in block if part)
        if value[:1] in ("'", '"') and value[-1:] == value[:1] and len(value) > 1:
            return value[1:-1].replace("''", "'") if value[0] == "'" else value[1:-1]
        return " ".join([value] + [part for part in block if part])
    return ""


def read_domain(domain_path: str) -> List[Tuple[str, str]]:
    """Extract name/description pairs from every SKILL.md under a domain directory (recursive)."""
    root = Path(domain_path)
    if not root.is_dir():
        raise InputError(f"not a directory: {domain_path}")
    pairs: List[Tuple[str, str]] = []
    for doc in sorted(root.rglob("SKILL.md")):
        if doc.parent == root:
            continue
        text = doc.read_text(encoding="utf-8", errors="replace")
        pairs.append((doc.parent.relative_to(root).as_posix(), frontmatter_description(text)))
    if not pairs:
        raise InputError(f"no SKILL.md found under {domain_path}")
    return pairs


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the audit report as text or JSON."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    verdict = "PASS" if not report["failing"] else f"FIX {report['failing']} of {len(report['skills'])} descriptions"
    print(f"{verdict} (bar: {report['min_score']}/100, internal heuristic score)")
    print(f"Audited {len(report['skills'])} descriptions — {report['failing']} below the bar")
    print(f"Resident cost: {report['total_tokens']} tokens across all descriptions\n")
    for item in report["skills"]:
        flag = "OK  " if item["score"] >= report["min_score"] else "FAIL"
        print(f"{flag} {item['score']:3}/100  {item['name']}  ({item['chars']} chars, ~{item['tokens']} tok)")
        for finding in item["findings"]:
            print(f"       - {finding}")
    if report["collisions"]:
        print("\nTrigger collisions (assistants may activate the wrong skill):")
        for collision in report["collisions"]:
            skills = " <-> ".join(collision["skills"])
            print(f"  {collision['overlap']:.2f}  {skills}  shared: {', '.join(collision['shared_terms'])}")


def main() -> None:
    """Parse arguments, audit every description, and exit non-zero on failures."""
    parser = argparse.ArgumentParser(description="Audit skill descriptions for activation quality.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", help="JSON file of {name, description} records")
    source.add_argument("--domain", help="domain directory to scan for */SKILL.md descriptions")
    parser.add_argument("--min-score", type=int, default=70, help="passing score per description (default: 70)")
    parser.add_argument("--collision-threshold", type=float, default=0.5,
                        help="Jaccard overlap at which two skills are flagged as colliding (default: 0.5)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="alias for --format json")
    args = parser.parse_args()
    if not 0 <= args.min_score <= 100 or not 0 < args.collision_threshold <= 1:
        print("error: --min-score must be 0-100 and --collision-threshold in (0, 1]", file=sys.stderr)
        sys.exit(2)
    try:
        pairs = read_input(args.input) if args.input else read_domain(args.domain)
        scored = [score_description(name, desc) for name, desc in pairs]
        report = {
            "min_score": args.min_score,
            "total_tokens": sum(item["tokens"] for item in scored),
            "failing": sum(1 for item in scored if item["score"] < args.min_score),
            "skills": sorted(scored, key=lambda item: item["score"]),
            "collisions": find_collisions(scored, args.collision_threshold),
        }
        output(report, args.format)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    except OSError as exc:
        print(f"error: could not read descriptions: {exc}", file=sys.stderr)
        sys.exit(2)
    sys.exit(1 if report["failing"] else 0)


if __name__ == "__main__":
    main()
