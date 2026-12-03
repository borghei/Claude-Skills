#!/usr/bin/env python3
"""Content Health Auditor - find stale, ownerless, orphaned and unlabelled Confluence pages.

Input: JSON export {"space": "...", "as_of": "YYYY-MM-DD", "pages": [{"title", "owner", "last_updated",
"labels", "has_parent", "views_30d", "word_count", "has_links"}, ...]}.
A field absent from the export is reported as not provided and never counted against a page;
an empty value (owner "", labels []) is a finding.

Usage:
    python3 content_health_auditor.py assets/sample_pages.json
    python3 content_health_auditor.py pages.json --format json
    python3 content_health_auditor.py --example     # input shape, DEMO DATA

Exit codes: 0 no findings, 1 findings, 2 unusable input.
Age is measured from "as_of", else the newest last_updated in the export (never today's date).
Thresholds (365 / 180 days, 50 words) are internal heuristics.
"""

import argparse
import sys
from datetime import datetime

from cx_common import InputError, finding, print_findings, run

STALE, AGING, SHORT = 365, 180, 50
FIELDS = ["owner", "last_updated", "labels", "has_parent", "views_30d", "word_count", "has_links"]


def parse(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%d")
    except ValueError:
        return None


def analyze(data, pages):
    findings, not_provided = [], []
    stamps = [d for d in (parse(p.get("last_updated")) for p in pages) if d]
    if data.get("as_of"):
        ref = parse(data["as_of"])
        if ref is None:
            raise InputError(f'"as_of" must be YYYY-MM-DD, got {data["as_of"]!r}')
        ref_src = "as_of"
    elif stamps:
        ref, ref_src = max(stamps), "newest last_updated"
    else:
        ref, ref_src = None, None
    for f in FIELDS:
        if not any(f in p for p in pages):
            not_provided.append(f)
    for p in pages:
        t = p["title"]
        if "last_updated" in p and ref:
            d = parse(p["last_updated"])
            if d is None:
                findings.append(finding("bad-date", f'"{t}": last_updated={p["last_updated"]!r}', "not a YYYY-MM-DD date",
                                        f'Set last_updated for "{t}" in YYYY-MM-DD form'))
            else:
                age = (ref - d).days
                if age > STALE:
                    findings.append(finding("stale", f'"{t}" last updated {p["last_updated"]} ({age} days before {ref:%Y-%m-%d})',
                                            "not touched in over a year", f'Review "{t}" now; archive it or update it and stamp a review date',
                                            f">{STALE} days, heuristic"))
                elif age > AGING:
                    findings.append(finding("aging", f'"{t}" last updated {p["last_updated"]} ({age} days before {ref:%Y-%m-%d})',
                                            "not touched in over six months", f'Schedule a review of "{t}" within the next quarter',
                                            f">{AGING} days, heuristic"))
        if "owner" in p and not str(p["owner"] or "").strip():
            findings.append(finding("no-owner", f'"{t}": owner={p["owner"]!r}', "nobody maintains this page",
                                    f'Assign a named owner to "{t}" (page properties or a contact line)'))
        if "labels" in p and not p["labels"]:
            findings.append(finding("no-labels", f'"{t}": labels=[]', "page cannot be found by label",
                                    f'Add 2-3 labels to "{t}" from your taxonomy (run label_taxonomy_analyzer.py)'))
        if p.get("has_parent") is False:
            findings.append(finding("orphaned", f'"{t}": has_parent=false', "page sits outside the tree",
                                    f'Move "{t}" under a parent page or archive it'))
        wc = p.get("word_count")
        if isinstance(wc, (int, float)) and not isinstance(wc, bool):
            if wc < SHORT:
                findings.append(finding("thin-content", f'"{t}": word_count={wc}', "too short to be useful",
                                        f'Expand "{t}" or merge it into its parent', f"<{SHORT} words, heuristic"))
            elif p.get("has_links") is False:
                findings.append(finding("no-links", f'"{t}": {wc} words, has_links=false', "isolated page",
                                        f'Link "{t}" to its parent topic and two related pages'))
        if p.get("views_30d") == 0 and not (isinstance(wc, (int, float)) and wc < SHORT):
            findings.append(finding("no-views", f'"{t}": views_30d=0', "nobody opened it in 30 days",
                                    f'Check whether "{t}" is still needed; archive it if not'))
    flagged = {f["input"].split('"')[1] for f in findings if f["input"].startswith('"')}
    return {"space": data.get("space", "(unnamed)"), "reference_date": ref.strftime("%Y-%m-%d") if ref else None,
            "reference_source": ref_src, "pages_read": len(pages), "pages_with_findings": len(flagged),
            "fields_not_provided": not_provided, "findings": findings}


def render(r):
    print(f"Content health: {r['space']}  |  pages read: {r['pages_read']}  |  pages with findings: {r['pages_with_findings']}")
    print(f"Reference date: {r['reference_date'] or 'none (no as_of and no valid dates; age checks skipped)'}"
          + (f" (from {r['reference_source']})" if r["reference_source"] else ""))
    if r["fields_not_provided"]:
        print("Not in export (checks skipped): " + ", ".join(r["fields_not_provided"]))
    print()
    print_findings(r)


EXAMPLE = {"_note": "DEMO DATA: input shape only", "space": "Engineering Team", "as_of": "2026-06-01", "pages": [
    {"title": "Onboarding Guide", "owner": "Alice", "last_updated": "2026-03-01", "labels": ["onboarding"],
     "has_parent": True, "views_30d": 45, "word_count": 500, "has_links": True}]}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Audit Confluence content health.")
    ap.add_argument("input", nargs="?", help="path to the JSON export, or - for stdin")
    ap.add_argument("--pages", dest="legacy", metavar="PATH", help="same as the positional input")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--example", action="store_true", help="print the input shape (DEMO DATA) and exit")
    args = ap.parse_args()
    as_json = args.json or args.format == "json"
    sys.exit(run(args.input or args.legacy, as_json, args.example, "--pages", EXAMPLE, analyze, render))
