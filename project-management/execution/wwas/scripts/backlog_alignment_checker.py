#!/usr/bin/env python3
"""Backlog Alignment Checker - Check WWAS backlog items for strategic alignment.

Reads WWAS items and validates each Why statement against defined OKRs,
identifying orphaned items and strategic gaps.

Usage:
    python backlog_alignment_checker.py --backlog backlog.json
    python backlog_alignment_checker.py --backlog backlog.json --json
    python backlog_alignment_checker.py --example
"""

import argparse
import json
import re
import sys


def load_data(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (see --example)")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        fail(f"{path}: needs a non-empty items[] list (see --example)")
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            fail(f"{path}: items[{i}] must be an object")
        for key in ("title", "why", "what", "design_link", "okr_ref"):
            if key in it and not isinstance(it[key], str):
                fail(f"{path}: items[{i}].{key} must be a string")
        for key in ("acceptance_criteria", "dependencies"):
            v = it.get(key, [])
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                fail(f"{path}: items[{i}].{key} must be a list of strings")
        sp = it.get("story_points")
        if sp is not None and (isinstance(sp, bool) or not isinstance(sp, (int, float))):
            fail(f"{path}: items[{i}].story_points must be a number")
        it.setdefault("title", f"(untitled item {i + 1})")
        if not it["title"].strip():
            it["title"] = f"(untitled item {i + 1})"
    okrs = data.get("okrs")
    if not isinstance(okrs, list) or not okrs:
        fail(f"{path}: needs a non-empty okrs[] list with id, name, keywords (see --example)")
    for i, o in enumerate(okrs):
        if not isinstance(o, dict) or not isinstance(o.get("id"), str) or not o["id"].strip() \
                or not isinstance(o.get("name", ""), str) \
                or not isinstance(o.get("keywords", []), list) \
                or not all(isinstance(k, str) for k in o.get("keywords", [])):
            fail(f"{path}: okrs[{i}] needs a string id, a string name and a list-of-strings keywords")
    return data


def fail(msg: str) -> None:
    """Bad input: one line on stderr, exit 2."""
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


GENERIC_WORDS = {"reduce", "improve", "increase", "grow", "decrease", "boost", "monthly", "quarterly",
                 "annual", "customer", "customers", "users", "with", "from", "that", "this", "more", "less"}


def mentions(keyword: str, text: str) -> bool:
    """Whole-word match so 'API' does not match 'capital'."""
    return re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", text) is not None


def check_alignment(data: dict) -> dict:
    okrs = data.get("okrs", [])
    items = data.get("items", [])

    okr_keywords = {}
    for okr in okrs:
        okr_id = okr.get("id", "")
        okr_name = okr.get("name", "")
        keywords = okr.get("keywords", [])
        # Also extract words from the OKR name
        name_words = [w.lower() for w in re.findall(r'\w+', okr_name) if len(w) > 3 and w.lower() not in GENERIC_WORDS]
        okr_keywords[okr_id] = {
            "name": okr_name,
            "keywords": [k.lower() for k in keywords] + name_words,
        }

    results = []
    aligned = 0
    unaligned = 0
    okr_coverage = {okr_id: 0 for okr_id in okr_keywords}

    for item in items:
        title = item.get("title", "Untitled")
        why = item.get("why", "").lower()
        what = item.get("what", "")
        acceptance_criteria = item.get("acceptance_criteria", [])
        explicit_okr = item.get("okr_ref", "")
        bad_ref = bool(explicit_okr) and explicit_okr not in okr_keywords

        # Check explicit OKR reference
        matched_okrs = []
        if explicit_okr and explicit_okr in okr_keywords:
            matched_okrs.append(explicit_okr)

        # Check keyword matching
        for okr_id, okr_info in okr_keywords.items():
            if okr_id in matched_okrs:
                continue
            for kw in okr_info["keywords"]:
                if kw and mentions(kw, why):
                    matched_okrs.append(okr_id)
                    break

        is_aligned = len(matched_okrs) > 0

        # Quality checks on Why
        why_quality = "Good"
        why_issues = []
        if bad_ref:
            why_issues.append(f'okr_ref "{explicit_okr}" matches no okrs[].id ({", ".join(okr_keywords)}). Fix: use one of those ids')
        if not why or len(why) < 20:
            why_quality = "Missing"
            why_issues.append(f'Why "{why}" is missing or under 20 chars. Fix: "Supports <OKR>: <evidence with a number>"')
        elif any(phrase in why for phrase in ["customer asked", "best practice", "need this", "just because"]):
            why_quality = "Weak"
            why_issues.append(f'Why "{item.get("why", "")[:70]}" is generic rationale. Fix: name the OKR it moves and the evidence')

        # WWAS completeness
        has_why = len(why) >= 20
        has_what = len(what) >= 30
        has_ac = len(acceptance_criteria) >= 4
        completeness = sum([has_why, has_what, has_ac])

        if is_aligned:
            aligned += 1
            for okr_id in matched_okrs:
                okr_coverage[okr_id] = okr_coverage.get(okr_id, 0) + 1
        else:
            unaligned += 1

        results.append({
            "title": title,
            "is_aligned": is_aligned,
            "matched_okrs": [okr_keywords[oid]["name"] for oid in matched_okrs if oid in okr_keywords],
            "why_quality": why_quality,
            "why_issues": why_issues,
            "completeness": {
                "has_why": has_why,
                "has_what": has_what,
                "has_acceptance_criteria": has_ac,
                "score": f"{completeness}/3",
            },
        })

    # OKR coverage analysis
    uncovered_okrs = [okr_keywords[oid]["name"] for oid, count in okr_coverage.items() if count == 0]
    heavily_loaded = [(okr_keywords[oid]["name"], count) for oid, count in okr_coverage.items() if count > 5]

    alignment_rate = round(aligned / len(items) * 100, 1) if items else 0

    recs = []
    if unaligned > 0:
        orphans = [r["title"] for r in results if not r["is_aligned"]]
        recs.append(f"Unaligned: {', '.join(repr(t) for t in orphans[:3])}. Fix: add okr_ref to the item (or an OKR keyword to its Why), or drop it from the sprint.")
    if uncovered_okrs:
        recs.append(f"OKRs with no items: {', '.join(repr(o) for o in uncovered_okrs[:3])}. Fix: write at least one WWAS item per OKR, or confirm the OKR needs no backlog work this period.")
    if heavily_loaded:
        for name, count in heavily_loaded:
            recs.append(f"OKR '{name}' has {count} items (over 5, heuristic). Fix: check the OKR is not too broad; split it into key results.")
    weak_whys = [r for r in results if r["why_quality"] == "Weak"]
    if weak_whys:
        recs.append(f"{len(weak_whys)} item(s) with a generic Why: {', '.join(repr(r['title']) for r in weak_whys[:3])}. Fix: rewrite each with a metric or OKR.")

    return {
        "total_items": len(items),
        "aligned": aligned,
        "unaligned": unaligned,
        "alignment_rate_pct": alignment_rate,
        "okr_coverage": {okr_keywords[oid]["name"]: count for oid, count in okr_coverage.items()},
        "uncovered_okrs": uncovered_okrs,
        "items": results,
        "recommendations": recs[:3],
        "verdict": "PASS" if not (unaligned or uncovered_okrs or any(r["why_issues"] for r in results))
                   else f"FIX {unaligned} unaligned item(s), {len(uncovered_okrs)} OKR(s) without items",
    }


def print_report(result: dict) -> None:
    print(f"\nBacklog Alignment Check")
    print(f"Read: {result['total_items']} item(s)  |  Alignment: {result['alignment_rate_pct']:.0f}%")
    print("=" * 65)
    print(f"Aligned: {result['aligned']}  |  Unaligned: {result['unaligned']}")

    print(f"\nOKR Coverage:")
    for okr, count in result["okr_coverage"].items():
        bar = "#" * min(count, 20)
        indicator = " (NO ITEMS)" if count == 0 else ""
        print(f"  {okr[:35]:<35} {count:>3} items  {bar}{indicator}")

    print(f"\nItem Details:")
    for item in result["items"]:
        status = "OK" if item["is_aligned"] else "!!"
        okrs = ", ".join(item["matched_okrs"]) if item["matched_okrs"] else "NONE"
        print(f"  [{status}] {item['title'][:35]:<35} Why: {item['why_quality']:<8} OKRs: {okrs}")
        for issue in item["why_issues"]:
            print(f"       ! {issue}")

    if result["recommendations"]:
        print(f"\nNext actions:")
        for i, r in enumerate(result["recommendations"], 1):
            print(f"  {i}. {r}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    example = {
        "okrs": [
            {"id": "OKR-1", "name": "Reduce churn to <5% monthly", "keywords": ["churn", "retention", "activation"]},
            {"id": "OKR-2", "name": "Grow ARR to $10M", "keywords": ["revenue", "ARR", "enterprise", "upsell"]},
            {"id": "OKR-3", "name": "Improve developer experience", "keywords": ["developer", "DX", "API", "documentation"]},
        ],
        "items": [
            {
                "title": "Guided Onboarding Wizard",
                "why": "Our Q2 objective is to reduce churn. 60% of churned users never completed setup.",
                "what": "Add a step-by-step setup wizard for new users.",
                "acceptance_criteria": ["Wizard appears on first login", "Can be skipped", "Progress saved", "Completion confirmation shown"],
                "okr_ref": "OKR-1",
            },
            {
                "title": "Admin Dashboard Polish",
                "why": "Because the customer asked for it.",
                "what": "Clean up the admin dashboard UI.",
                "acceptance_criteria": ["Looks better"],
            },
            {
                "title": "API Rate Limit Docs",
                "why": "Developer support tickets about rate limits increased 40% last quarter, costing 10 hours/week.",
                "what": "Create comprehensive rate limit documentation with examples and troubleshooting guide.",
                "acceptance_criteria": ["Docs cover all endpoints", "Includes code examples", "FAQ section", "Linked from API portal"],
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Check WWAS backlog alignment with OKRs.")
    parser.add_argument("input", nargs="?", help="Path to backlog JSON file (same as --backlog)")
    parser.add_argument("--backlog", type=str, help="Path to backlog JSON file")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (--json is the same as --format json)")
    parser.add_argument("--example", action="store_true", help="Print example and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return
    path = args.backlog or args.input
    if not path:
        parser.error("a backlog JSON file is required (--backlog FILE or positional)")

    data = load_data(path)
    try:
        result = check_alignment(data)
    except (AttributeError, TypeError, KeyError, ValueError) as e:
        fail(f"unexpected input shape ({type(e).__name__}: {e}); run --example for the format")
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    sys.exit(0 if result["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
