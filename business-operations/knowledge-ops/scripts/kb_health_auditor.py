#!/usr/bin/env python3
"""Audit an internal knowledge base for staleness, ownership gaps, and duplication.

Usage:
    python3 kb_health_auditor.py kb.json --as-of 2026-07-21 [--format text|json]
    python3 kb_health_auditor.py --root ./docs --as-of 2026-07-21 [--format text|json]

Input JSON shape:
    {"docs": [{"path": "...", "title": "...", "owner": "...",
               "updated": "2026-06-30", "tier": "critical",
               "word_count": 1250, "views_90d": 940}]}

With --root, each markdown file's YAML frontmatter supplies owner, updated, and tier.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
SLA days and score weights are internal heuristics, not published benchmarks.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# tier -> (review SLA days, stale threshold days). Internal heuristic defaults.
TIER_SLA: Dict[str, Any] = {
    "critical": (90, 120),
    "core": (180, 270),
    "reference": (365, 540),
    "archive": (None, None),
}

THIN_WORD_COUNT = 250

# Whole-word tokens that mark an owner as a group rather than a person.
ALIAS_TOKENS = {"team", "group", "squad", "helpdesk", "support", "ops", "desk", "alias",
                "guild", "everyone", "all", "admins", "admin", "docs", "info", "help"}


class InputError(ValueError):
    """Unusable input (exit 2)."""


def looks_like_alias(owner: str) -> bool:
    tokens = set(re.split(r"[^a-z0-9]+", owner.lower()))
    return bool(tokens & ALIAS_TOKENS)


def parse_date(value: Any, field: str) -> date:
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise InputError(f"{field} must be an ISO date (YYYY-MM-DD), got: {value!r}")


def read_frontmatter(path: Path) -> Dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fields: Dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, _, val = line.partition(":")
            fields[key.strip().lower()] = val.strip().strip("\"'")
    return fields


def load_from_root(root: Path) -> List[Dict[str, Any]]:
    if not root.is_dir():
        raise InputError(f"--root is not a directory: {root}")
    docs: List[Dict[str, Any]] = []
    for path in sorted(root.rglob("*.md")):
        fm = read_frontmatter(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        doc = {
            "path": str(path.relative_to(root)),
            "title": fm.get("title") or path.stem.replace("-", " ").replace("_", " "),
            "owner": fm.get("owner", ""),
            "updated": fm.get("updated", ""),
            "word_count": len(text.split()),
        }
        if fm.get("tier"):
            doc["tier"] = fm["tier"].lower()
        docs.append(doc)
    if not docs:
        raise InputError(f"no markdown files found under {root}")
    return docs


def audit_doc(doc: Dict[str, Any], as_of: date) -> Dict[str, Any]:
    """Evaluate one document. Each issue is {rule, evidence, fix}."""
    path = str(doc.get("path", "(no path)"))
    raw_tier = str(doc.get("tier", "") or "").strip().lower()
    issues: List[Dict[str, str]] = []

    def add(rule: str, evidence: str, fix: str) -> None:
        issues.append({"rule": rule, "evidence": evidence, "fix": fix})

    if not raw_tier:
        tier = "reference"
        add("missing-tier", f"{path}: no tier set; treated as reference",
            f"Set tier: critical|core|reference|archive in {path}")
    elif raw_tier not in TIER_SLA:
        tier = "reference"
        add("unknown-tier", f"tier {raw_tier!r}; treated as reference",
            "Use one of critical, core, reference, archive")
    else:
        tier = raw_tier
    sla_days, stale_days = TIER_SLA[tier]
    owner = str(doc.get("owner", "") or "").strip()

    age: Optional[int] = None
    raw_updated = str(doc.get("updated", "") or "").strip()
    if not raw_updated:
        add("no-date", "updated is empty",
            "Backfill the last-updated date from version history")
    else:
        age = (as_of - parse_date(raw_updated, f"{path} updated")).days
        if age < 0:
            add("future-date", f"updated {raw_updated} is after as-of {as_of}",
                "Correct the date or the --as-of value")
        elif stale_days is not None:
            if age > stale_days:
                add("stale", f"{age}d old; {tier} stale threshold is {stale_days}d",
                    "Owner re-reads and re-dates it, or archive/delete it"
                    + (" (page the owner: critical tier)" if tier == "critical" else ""))
            elif age > sla_days:
                add("review-overdue", f"{age}d old; {tier} review SLA is {sla_days}d",
                    "Owner confirms it is still accurate and bumps the date")

    if not owner:
        add("no-owner", "owner is empty", "Assign a named person, not a team alias")
    elif looks_like_alias(owner):
        add("alias-owner", f"owner {owner!r} looks like a group alias",
            f"Replace {owner!r} with one named person (team goes in a fallback field)")

    wc = doc.get("word_count")
    if wc is None or wc == "":
        add("no-word-count", "word_count missing; thin-page check skipped",
            "Add word_count to the inventory export")
    elif tier != "archive":
        try:
            wc = int(wc)
        except (TypeError, ValueError):
            raise InputError(f"{path}: word_count must be an integer, got {wc!r}")
        if wc < THIN_WORD_COUNT:
            add("thin", f"{wc} words; threshold is {THIN_WORD_COUNT}",
                "Expand until it answers its own question, or merge into a parent page")

    names = {i["rule"] for i in issues}
    informational = {"no-word-count", "missing-tier", "unknown-tier"}
    real = [i for i in issues if i["rule"] not in informational]
    if tier == "critical" and ({"stale", "no-owner"} & names):
        severity = "critical"
    elif real and tier in ("critical", "core"):
        severity = "high"
    elif issues:
        severity = "medium"
    else:
        severity = "none"
    return {"path": path, "title": doc.get("title", ""), "tier": tier, "owner": owner,
            "age_days": age, "views_90d": doc.get("views_90d"),
            "issues": issues, "severity": severity}


def audit(docs: List[Dict[str, Any]], as_of: date) -> Dict[str, Any]:
    if not docs:
        raise InputError("inventory contains no documents")
    for i, d in enumerate(docs):
        if not isinstance(d, dict):
            raise InputError(f"docs[{i}] must be an object, got {type(d).__name__}")
    results = [audit_doc(d, as_of) for d in docs]
    scored = [r for r in results if r["tier"] != "archive"]
    total = len(scored) or 1

    def has(r: Dict[str, Any], rule: str) -> bool:
        return any(i["rule"] == rule for i in r["issues"])

    titles = Counter(str(d.get("title", "")).strip().lower() for d in docs
                     if str(d.get("title", "")).strip())
    dup_paths = {t: sorted(str(d.get("path", "")) for d in docs
                           if str(d.get("title", "")).strip().lower() == t)
                 for t, c in titles.items() if c > 1}

    stale = [r for r in scored if has(r, "stale")]
    overdue = [r for r in scored if has(r, "review-overdue")]
    unowned = [r for r in scored if has(r, "no-owner") or has(r, "alias-owner")]
    thin = [r for r in scored if has(r, "thin")]

    # Heuristic weights: staleness and ownership dominate; this is a trend
    # indicator, not a benchmark.
    score = 100.0
    score -= 45.0 * len(stale) / total
    score -= 15.0 * len(overdue) / total
    score -= 25.0 * len(unowned) / total
    score -= 8.0 * len(thin) / total
    score -= 7.0 * min(len(dup_paths) / total * 3, 1.0)
    score = round(max(score, 0.0), 1)
    band = ("healthy" if score >= 80 else "degrading" if score >= 60
            else "distrusted" if score >= 40 else "failed")

    findings = sorted([r for r in results if r["issues"]],
                      key=lambda r: ({"critical": 0, "high": 1, "medium": 2, "none": 3}[r["severity"]],
                                     -(r["views_90d"] or 0), r["path"]))
    actions: List[str] = []
    crit = [r for r in findings if r["severity"] == "critical"]
    if crit:
        actions.append(f"Page the owners of {len(crit)} critical-tier doc(s) first: "
                       + ", ".join(r["path"] for r in crit[:3]))
    if unowned:
        actions.append(f"Assign a named person to {len(unowned)} doc(s) with no/alias owner")
    if dup_paths:
        actions.append(f"Merge {len(dup_paths)} duplicate-title group(s) into the most-linked page")
    if not actions and stale:
        actions.append(f"Review or archive {len(stale)} stale doc(s)")
    return {
        "as_of": as_of.isoformat(),
        "docs_read": len(docs),
        "scored_docs": len(scored),
        "archived_docs": len(docs) - len(scored),
        "health_score": score,
        "band": band,
        "score_note": "heuristic weights; compare across runs with the same --as-of convention",
        "counts": {"stale": len(stale), "review_overdue": len(overdue),
                   "unowned_or_alias": len(unowned), "thin": len(thin),
                   "duplicate_titles": len(dup_paths)},
        "duplicate_titles": {t: {"paths": p, "fix": "Merge into the most-linked path; redirect the others"}
                             for t, p in dup_paths.items()},
        "findings": findings,
        "next_actions": actions[:3],
        "verdict": "PASS" if not findings and not dup_paths else
                   f"FIX {len(findings)} docs with issues, {len(dup_paths)} duplicate title group(s)",
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return
    print(f"KB health audit as of {result['as_of']}")
    print(f"  read {result['docs_read']} docs ({result['archived_docs']} archived, "
          f"{result['scored_docs']} scored)")
    c = result["counts"]
    print(f"  stale={c['stale']}  review_overdue={c['review_overdue']}  "
          f"unowned/alias={c['unowned_or_alias']}  thin={c['thin']}  "
          f"duplicate_titles={c['duplicate_titles']}")
    print(f"  health score {result['health_score']}/100 ({result['band']}; {result['score_note']})")
    for title, d in sorted(result["duplicate_titles"].items()):
        print(f"\nDuplicate title '{title}': {', '.join(d['paths'])}\n  fix: {d['fix']}")
    print(f"\nFindings ({len(result['findings'])} docs):")
    for f in result["findings"]:
        age = f"{f['age_days']}d" if f["age_days"] is not None else "unknown age"
        print(f"  [{f['severity'].upper()}] {f['path']}  ({f['tier']}, {age}, "
              f"{f['views_90d'] if f['views_90d'] is not None else 'views unknown'} views)")
        for i in f["issues"]:
            print(f"      - {i['rule']}: {i['evidence']}\n        fix: {i['fix']}")
    if result["next_actions"]:
        print("\nNext actions:")
        for n, a in enumerate(result["next_actions"], 1):
            print(f"  {n}. {a}")
    print(f"\n{result['verdict']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit a knowledge base for staleness, ownership gaps, and duplication. "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON inventory (same as --input)")
    parser.add_argument("--input", help="Path to a JSON inventory with a 'docs' array")
    parser.add_argument("--root", help="Directory of markdown files to scan for frontmatter")
    parser.add_argument("--as-of", required=True,
                        help="Audit date as YYYY-MM-DD; required so runs are reproducible")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    src = args.input or args.input_pos

    try:
        if bool(src) == bool(args.root):
            raise InputError("give exactly one of INPUT/--input or --root")
        as_of = parse_date(args.as_of, "--as-of")
        if args.root:
            docs = load_from_root(Path(args.root))
        else:
            try:
                with open(src, "r", encoding="utf-8") as fh:
                    payload = json.load(fh)
            except FileNotFoundError:
                raise InputError(f"input file not found: {src}")
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise InputError(f"{src} is not valid JSON ({exc})")
            if not isinstance(payload, dict) or not isinstance(payload.get("docs"), list):
                raise InputError("input JSON must be an object with a 'docs' array")
            docs = payload["docs"]
        result = audit(docs, as_of)
    except (InputError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    output(result, fmt)
    sys.exit(1 if result["verdict"] != "PASS" else 0)


if __name__ == "__main__":
    main()
