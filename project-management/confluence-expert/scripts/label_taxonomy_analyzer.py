#!/usr/bin/env python3
"""Label Taxonomy Analyzer - find unlabelled pages, near-duplicate labels and single-use labels.

Input: JSON export {"space": "...", "pages": [{"title": "...", "labels": ["a", "b"]}, ...]}.
Pages with "labels": [] (or no "labels" key while other pages have it) count as unlabelled.
If no page has a "labels" key the export is unusable (exit 2).

Usage:
    python3 label_taxonomy_analyzer.py assets/sample_labels.json
    python3 label_taxonomy_analyzer.py labels.json --format json
    python3 label_taxonomy_analyzer.py --example     # input shape, DEMO DATA

Exit codes: 0 no findings, 1 findings, 2 unusable input.
Thresholds (90% coverage, half of labels single-use) are internal heuristics.
"""

import re
import argparse
import sys
from collections import Counter

from cx_common import InputError, finding, print_findings, run

COVERAGE = 90


def norm(label):
    return re.sub(r"[\s_]+", "-", label.strip().lower())


def analyze(data, pages):
    if not any("labels" in p for p in pages):
        raise InputError('no page has a "labels" key: nothing to analyse')
    counts, by_norm, unlabeled = Counter(), {}, []
    for p in pages:
        labs = p.get("labels", [])
        if not isinstance(labs, list) or not all(isinstance(x, str) for x in labs):
            raise InputError(f'"labels" of "{p["title"]}" must be a list of strings')
        labs = [x for x in labs if x.strip()]
        if not labs:
            unlabeled.append(p["title"])
        for x in set(labs):
            counts[x] += 1
            by_norm.setdefault(norm(x), set()).add(x)
    findings = []
    cov = round(100 * (len(pages) - len(unlabeled)) / len(pages), 1)
    if cov < COVERAGE:
        shown = ", ".join(f'"{t}"' for t in unlabeled[:5])
        findings.append(finding("low-coverage", f"{len(unlabeled)} of {len(pages)} pages unlabelled: {shown}{', ...' if len(unlabeled) > 5 else ''}",
                                f"label coverage is {cov}%", f"Add at least one label to each of the {len(unlabeled)} pages, starting with {shown.split(', ')[0]}",
                                f"{COVERAGE}%+ coverage, heuristic"))
    for key, variants in sorted(by_norm.items()):
        if len(variants) > 1:
            best = max(variants, key=lambda v: (counts[v], v == key))
            findings.append(finding("variant-labels", "variants " + ", ".join(f'"{v}" ({counts[v]})' for v in sorted(variants)),
                                    "the same label is spelled several ways and splits search results",
                                    f'Rename all of them to "{key}" (most used variant: "{best}")'))
    for x in sorted(counts):
        if norm(x) != x and len(by_norm[norm(x)]) == 1:
            findings.append(finding("label-format", f'"{x}"', "label has spaces, underscores or capitals", f'Rename "{x}" to "{norm(x)}"',
                                    "lowercase-hyphenated, house convention"))
    rare = sorted(x for x, c in counts.items() if c == 1)
    if len(counts) >= 6 and len(rare) * 2 > len(counts):
        findings.append(finding("single-use-labels", f"{len(rare)} of {len(counts)} labels used on one page: " + ", ".join(f'"{x}"' for x in rare[:6]),
                                "labels that mark one page do not group anything",
                                "Merge them into a curated list of 20-30 shared labels or delete them", "over half single-use, heuristic"))
    return {"space": data.get("space", "(unnamed)"), "pages_read": len(pages), "pages_unlabelled": len(unlabeled),
            "coverage_pct": cov, "unique_labels": len(counts), "label_uses": sum(counts.values()),
            "top_labels": [{"label": l, "pages": c} for l, c in counts.most_common(10)], "findings": findings}


def render(r):
    print(f"Label taxonomy: {r['space']}  |  pages read: {r['pages_read']}  |  unique labels: {r['unique_labels']}  |  coverage: {r['coverage_pct']}%")
    for t in r["top_labels"]:
        print(f"  {t['label']:<25} {t['pages']:>4} {'#' * min(t['pages'], 30)}")
    print()
    print_findings(r)


EXAMPLE = {"_note": "DEMO DATA: input shape only", "space": "Engineering Team", "pages": [
    {"title": "Onboarding Guide", "labels": ["onboarding", "guide"]}, {"title": "Quick Notes", "labels": []}]}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Analyze Confluence label taxonomy.")
    ap.add_argument("input", nargs="?", help="path to the JSON export, or - for stdin")
    ap.add_argument("--labels", dest="legacy", metavar="PATH", help="same as the positional input")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--example", action="store_true", help="print the input shape (DEMO DATA) and exit")
    args = ap.parse_args()
    as_json = args.json or args.format == "json"
    sys.exit(run(args.input or args.legacy, as_json, args.example, "--labels", EXAMPLE, analyze, render))
