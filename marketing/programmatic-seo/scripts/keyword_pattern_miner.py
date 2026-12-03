#!/usr/bin/env python3
"""
Keyword Pattern Miner for Programmatic SEO

Analyzes keyword lists to discover repeating patterns suitable for
programmatic page generation. Identifies variable slots, estimates
page set size, classifies volume tiers, and scores pSEO opportunity.

Usage:
    python3 scripts/keyword_pattern_miner.py keywords.csv
    python3 scripts/keyword_pattern_miner.py --keywords keywords.csv --format json
    python3 scripts/keyword_pattern_miner.py keywords.csv --min-pattern 5 --top 10

Input: a CSV with a keyword column (keyword, query or term) and an optional volume column
(volume or search_volume), or a plain text file with one keyword per line. A missing or unreadable
volume is reported as missing, never counted as zero. The opportunity score and the volume tiers
(head 1000+, torso 100+, long tail 10+) are internal heuristics.

Exit codes: 0 patterns found from clean data, 1 findings (unreadable volumes, duplicate keywords,
no volume column, or no pattern meeting --min-pattern), 2 unusable input (missing, empty, or no
keywords).
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


class InputError(Exception):
    """Unusable input: exit 2."""


def load_keywords(filepath, problems=None, meta=None):
    """Load keywords from CSV or text file.

    problems: optional list that collects rows whose volume could not be read.
    meta: optional dict; gets 'has_volume_column' and 'rows'.
    Raises InputError when the file cannot be read.
    """
    problems = problems if problems is not None else []
    meta = meta if meta is not None else {}
    meta["has_volume_column"] = False
    keywords = []
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            sample = f.read(1024)
            f.seek(0)
            if ',' in sample or '\t' in sample:
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=',\t')
                except csv.Error:
                    dialect = csv.excel
                reader = csv.DictReader(f, dialect=dialect)
                meta["has_volume_column"] = any(k in (reader.fieldnames or []) for k in ['volume', 'Volume', 'search_volume'])
                for line_no, row in enumerate(reader, start=2):
                    entry = {}
                    for key in ['keyword', 'Keyword', 'query', 'Query', 'term']:
                        if key in row and row[key]:
                            entry["keyword"] = row[key].strip()
                            break
                    if "keyword" not in entry and row:
                        entry["keyword"] = list(row.values())[0].strip()
                    for key in ['volume', 'Volume', 'search_volume']:
                        if key in row and row[key]:
                            try:
                                entry["volume"] = int(str(row[key]).replace(',', '').strip())
                            except ValueError:
                                problems.append({"line": line_no, "keyword": entry.get("keyword", ""),
                                                 "value": row[key]})
                    if entry.get("keyword"):
                        keywords.append(entry)
            else:
                for line in f:
                    kw = line.strip()
                    if kw:
                        keywords.append({"keyword": kw})
    except FileNotFoundError:
        raise InputError(f"file not found: {filepath}")
    except UnicodeDecodeError:
        raise InputError(f"{filepath} is not UTF-8 text")
    except (OSError, csv.Error) as e:
        raise InputError(f"cannot read {filepath}: {e}")

    meta["rows"] = len(keywords)
    return keywords


def extract_patterns(keywords):
    """Discover repeating keyword patterns."""
    # Tokenize keywords and find common structures
    structures = defaultdict(list)

    for entry in keywords:
        kw = entry["keyword"].lower()
        words = kw.split()

        # Generate n-gram patterns with variable slots
        if len(words) >= 2:
            for i in range(len(words)):
                pattern_words = words[:]
                pattern_words[i] = "[VAR]"
                pattern = " ".join(pattern_words)
                structures[pattern].append(entry)

            # Two-variable patterns
            if len(words) >= 3:
                for i in range(len(words)):
                    for j in range(i + 1, len(words)):
                        pattern_words = words[:]
                        pattern_words[i] = "[VAR1]"
                        pattern_words[j] = "[VAR2]"
                        pattern = " ".join(pattern_words)
                        structures[pattern].append(entry)

    return structures


def analyze_patterns(structures, min_count=3):
    """Analyze and rank discovered patterns."""
    patterns = []

    for pattern, entries in structures.items():
        if len(entries) < min_count:
            continue

        # Extract unique variable values
        var_positions = [i for i, w in enumerate(pattern.split()) if w.startswith("[VAR")]
        variables = defaultdict(set)

        for entry in entries:
            words = entry["keyword"].lower().split()
            for pos in var_positions:
                if pos < len(words):
                    var_name = pattern.split()[pos]
                    variables[var_name].add(words[pos])

        # Calculate volume stats over keywords whose volume is known
        volumes = [e["volume"] for e in entries if e.get("volume") is not None]
        total_volume = sum(volumes)
        avg_volume = total_volume / len(volumes) if volumes else 0

        # Classify volume tiers
        tiers = {"head": 0, "torso": 0, "long_tail": 0, "zero": 0,
                 "missing": len(entries) - len(volumes)}
        for v in volumes:
            if v >= 1000:
                tiers["head"] += 1
            elif v >= 100:
                tiers["torso"] += 1
            elif v >= 10:
                tiers["long_tail"] += 1
            else:
                tiers["zero"] += 1

        # Unique pages possible
        if len(var_positions) == 1:
            var_key = list(variables.keys())[0]
            unique_values = len(variables[var_key])
            max_pages = unique_values
        elif len(var_positions) == 2:
            keys = list(variables.keys())
            max_pages = len(variables[keys[0]]) * len(variables[keys[1]])
        else:
            max_pages = len(entries)

        patterns.append({
            "pattern": pattern,
            "keyword_count": len(entries),
            "unique_pages": max_pages,
            "variables": {k: sorted(v)[:20] for k, v in variables.items()},
            "variable_count": len(var_positions),
            "total_volume": total_volume,
            "volume_known": len(volumes),
            "avg_volume": round(avg_volume),
            "volume_tiers": tiers,
            "sample_keywords": [e["keyword"] for e in entries[:5]],
        })

    # Sort by keyword count * volume
    patterns.sort(key=lambda p: (-(p["keyword_count"] * max(p["avg_volume"], 1)), p["pattern"]))
    return patterns


def score_opportunity(pattern):
    """Score pSEO opportunity for a pattern."""
    score = 0

    # Volume factor (0-30)
    if pattern["total_volume"] >= 50000:
        score += 30
    elif pattern["total_volume"] >= 10000:
        score += 25
    elif pattern["total_volume"] >= 5000:
        score += 20
    elif pattern["total_volume"] >= 1000:
        score += 15
    else:
        score += 5

    # Scale factor (0-25)
    pages = pattern["unique_pages"]
    if 50 <= pages <= 5000:
        score += 25
    elif pages > 5000:
        score += 15  # Very large sets need more infrastructure
    elif pages >= 20:
        score += 15
    else:
        score += 5

    # Volume distribution (0-25)
    tiers = pattern["volume_tiers"]
    total = sum(v for k, v in tiers.items() if k != "missing")
    if total > 0:
        head_pct = tiers["head"] / total
        torso_pct = tiers["torso"] / total
        if head_pct >= 0.05 and torso_pct >= 0.15:
            score += 25
        elif torso_pct >= 0.15:
            score += 20
        elif tiers["head"] >= 1:
            score += 15
        else:
            score += 5

    # Pattern simplicity (0-20)
    if pattern["variable_count"] == 1:
        score += 20
    elif pattern["variable_count"] == 2:
        score += 15
    else:
        score += 5

    return min(score, 100)


def build_findings(keywords, problems, meta, patterns, min_pattern):
    findings = []
    for p in problems:
        findings.append({
            "rule": "unreadable_volume", "quote": f"line {p['line']}: '{p['keyword']}' volume='{p['value']}'",
            "message": f"Volume '{p['value']}' for '{p['keyword']}' is not a number; it is left out of the totals.",
            "fix": f"Set line {p['line']} volume to a whole number (e.g. 1200), or leave it empty if unknown.",
        })
    if keywords and not meta.get("has_volume_column"):
        findings.append({
            "rule": "no_volume_column", "quote": "",
            "message": "No volume column, so every pattern's volume is unknown and scores rest on size alone.",
            "fix": "Export the list again with a 'volume' column (monthly searches) and re-run.",
        })
    counts = Counter(k["keyword"].strip().lower() for k in keywords)
    dups = [(k, n) for k, n in counts.items() if n > 1]
    if dups:
        findings.append({
            "rule": "duplicate_keywords", "quote": ", ".join(f"'{k}' x{n}" for k, n in dups[:5]),
            "message": f"{len(dups)} keyword(s) appear more than once and inflate pattern counts.",
            "fix": f"Delete the repeated rows ({sum(n - 1 for _, n in dups)} in total), keeping the one with the volume.",
        })
    if not patterns:
        findings.append({
            "rule": "no_pattern", "quote": f"{len(keywords)} keywords",
            "message": f"No pattern repeats in {min_pattern}+ keywords, so there is no page set to build yet.",
            "fix": (f"Re-run with --min-pattern {max(2, min_pattern - 1)}, or add more variations of your head term "
                    f"(e.g. '<term> for <audience>', '<term> in <city>')."),
        })
    return findings


def main():
    parser = argparse.ArgumentParser(
        description="Mine keyword patterns for programmatic SEO",
        epilog="Exit codes: 0 patterns from clean data, 1 findings, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="CSV or text file with keywords (or use --keywords)")
    parser.add_argument("--keywords", help="CSV file with keywords (same as the positional input)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--min-pattern", type=int, default=3, help="Minimum keywords per pattern (default: 3)")
    parser.add_argument("--top", type=int, default=20, help="Top N patterns to show (default: 20)")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    problems, meta = [], {}
    try:
        path = args.input or args.keywords
        if not path:
            raise InputError("give a keyword file (positional or --keywords)")
        if args.min_pattern < 2 or args.top < 1:
            raise InputError("--min-pattern must be 2 or more and --top 1 or more")
        fp = Path(path)
        if not fp.is_file():
            raise InputError(f"file not found: {fp}")
        keywords = load_keywords(fp, problems, meta)
        if not keywords:
            raise InputError(f"{fp} contains no keywords")
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    structures = extract_patterns(keywords)
    patterns = analyze_patterns(structures, args.min_pattern)

    # Score each pattern
    for p in patterns:
        p["opportunity_score"] = score_opportunity(p)

    # Re-sort by opportunity score (stable on pattern text)
    patterns.sort(key=lambda p: (-p["opportunity_score"], -p["keyword_count"], p["pattern"]))
    found = len(patterns)
    patterns = patterns[:args.top]
    findings = build_findings(keywords, problems, meta, patterns, args.min_pattern)
    actions = [f["fix"] for f in findings]
    for p in patterns:
        vol = f"{p['total_volume']:,} searches" if p["volume_known"] else "volume unknown"
        actions.append(f"Build a template for '{p['pattern']}': {p['unique_pages']} pages, {p['keyword_count']} "
                       f"keywords, {vol} (opportunity {p['opportunity_score']}/100).")
    n = len(findings)

    output = {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "parsed": {"file": str(fp), "keywords": len(keywords),
                   "with_volume": sum(1 for k in keywords if k.get("volume") is not None),
                   "unreadable_volumes": len(problems), "has_volume_column": meta.get("has_volume_column", False)},
        "total_keywords": len(keywords),
        "patterns_found": found,
        "score_note": "opportunity score 0-100 is an internal heuristic: volume 30, page count 25, "
                      "tier mix 25, simplicity 20",
        "top_patterns": patterns,
        "findings": findings,
        "next_actions": actions[:3],
    }

    if fmt == "json":
        print(json.dumps(output, indent=2))
    else:
        pr = output["parsed"]
        print(f"KEYWORD PATTERN MINING")
        print(f"Read: {fp}: {pr['keywords']} keywords, {pr['with_volume']} with volume, "
              f"{pr['unreadable_volumes']} unreadable volume(s)")
        print(f"  Patterns repeating in {args.min_pattern}+ keywords: {found} (showing {len(patterns)})")
        if patterns:
            print("\n| # | Pattern | Keywords | Pages | Volume | Head/Torso/Tail/Zero/Missing | Opportunity |")
            print("|---:|---|---:|---:|---:|---|---:|")
            for i, p in enumerate(patterns, 1):
                t = p["volume_tiers"]
                vol = f"{p['total_volume']:,}" if p["volume_known"] else "unknown"
                print(f"| {i} | {p['pattern']} | {p['keyword_count']} | {p['unique_pages']} | {vol} | "
                      f"{t['head']}/{t['torso']}/{t['long_tail']}/{t['zero']}/{t['missing']} | {p['opportunity_score']} |")
            print("\nOpportunity is an internal heuristic (volume 30, page count 25, tier mix 25, simplicity 20).")
        if findings:
            print("\nFindings")
            for i, f in enumerate(findings, 1):
                print(f"  {i}. [{f['rule']}] {f['message']}" + (f" ({f['quote']})" if f['quote'] else ""))
                print(f"     Fix: {f['fix']}")
        print("\nNext actions")
        for i, a in enumerate(output["next_actions"], 1):
            print(f"  {i}. {a}")
        print(f"\n{output['verdict']}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
