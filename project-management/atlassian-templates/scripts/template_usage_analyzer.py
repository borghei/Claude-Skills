#!/usr/bin/env python3
"""Template Usage Analyzer - adoption, completeness and freshness per template.

Usage:
    template_usage_analyzer.py usage.json
    template_usage_analyzer.py --usage usage.json --format json
    template_usage_analyzer.py --example          # prints the input shape

Exit codes: 0 no findings, 1 at least one finding (unused, stale, ownerless or
incomplete template, or adoption below target), 2 unusable input (missing file,
invalid JSON, no templates, a template without a name, bad counts).

Heuristics (internal, not external benchmarks): adoption target 70% of new pages,
stale after 365 days, completeness score weights below. Fields a template does not
report are excluded from its completeness score and listed as "not reported" - they
are never counted as zero. Adoption is only computed when total_pages_created is given.
"""

import argparse
import json
import sys
from datetime import datetime

ADOPTION_TARGET = 70.0   # heuristic
STALE_DAYS = 365         # heuristic
FLAGS = [("has_instructions", 20, "add inline instructions"), ("has_example", 20, "add a completed example"),
         ("has_owner", 15, "assign an owner"), ("has_dynamic_content", 15, "add a macro or Jira query")]


class InputError(Exception):
    pass


def load_data(path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, "r", encoding="utf-8").read()
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text (binary input?)")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON ({exc})")
    if not isinstance(data, dict):
        raise InputError("usage data must be a JSON object with a 'templates' list")
    ts = data.get("templates")
    if not isinstance(ts, list) or not ts:
        raise InputError("no 'templates' found (a non-empty list is required); run --example")
    for i, t in enumerate(ts, 1):
        if not isinstance(t, dict) or not str(t.get("name", "")).strip():
            raise InputError(f"template {i} has no 'name'")
        u = t.get("uses_30d")
        if not isinstance(u, int) or isinstance(u, bool) or u < 0:
            raise InputError(f"template '{t['name']}' needs an integer uses_30d >= 0 (got {u!r})")
    tp = data.get("total_pages_created")
    if tp is not None:
        if not isinstance(tp, int) or isinstance(tp, bool) or tp < 0:
            raise InputError(f"total_pages_created must be an integer >= 0 (got {tp!r})")
        if sum(t["uses_30d"] for t in ts) > tp:
            raise InputError(f"templates report {sum(t['uses_30d'] for t in ts)} uses but total_pages_created is {tp}")
    return data


def parse_date(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%d")
    except ValueError:
        return None


def analyze_usage(data):
    ts = data["templates"]
    stamps = sorted(d for d in (parse_date(t.get("last_updated")) for t in ts) if d)
    as_of = parse_date(data.get("as_of")) if data.get("as_of") else None
    as_of = as_of or (stamps[-1] if stamps else datetime.now())
    total_pages = data.get("total_pages_created")
    rows, findings = [], []
    for t in ts:
        name, uses = t["name"], t["uses_30d"]
        earned = possible = 0
        missing, todo = [], []
        for key, pts, fix in FLAGS:
            if key not in t:
                missing.append(key)
                continue
            possible += pts
            if t[key]:
                earned += pts
            else:
                todo.append(fix)
        sc = t.get("section_count")
        if isinstance(sc, int) and not isinstance(sc, bool):
            possible += 15
            earned += 15 if sc >= 3 else (10 if sc >= 1 else 0)
            if sc < 3:
                todo.append(f"grow from {sc} to 3+ sections")
        else:
            missing.append("section_count")
        lu = t.get("last_updated")
        d = parse_date(lu) if lu else None
        days = (as_of - d).days if d else None
        if d:
            possible += 15
            earned += 15 if days <= 90 else 10 if days <= 180 else 5 if days <= 365 else 0
        else:
            missing.append("last_updated" if not lu else "last_updated (not YYYY-MM-DD)")
        score = round(earned / possible * 100) if possible else None
        rows.append({"name": name, "uses_30d": uses, "last_updated": lu, "days_since_update": days,
                     "completeness_score": score, "not_reported": missing})
        if uses == 0:
            findings.append((3, f"'{name}': uses_30d = 0.", f"Archive '{name}', or merge it into the most-used template of the same purpose."))
        if days is not None and days > STALE_DAYS:
            findings.append((2, f"'{name}': last_updated {lu} is {days} days before {as_of:%Y-%m-%d} (limit {STALE_DAYS}, heuristic).",
                             f"Review '{name}' and set last_updated, or retire it."))
        if todo:
            findings.append((2, f"'{name}': completeness {score}/100 (heuristic weights); gaps: {', '.join(todo)}.",
                             f"For '{name}': " + "; ".join(todo) + "."))
    rows.sort(key=lambda r: -r["uses_30d"])
    total_uses = sum(r["uses_30d"] for r in rows)
    adoption = None
    if total_pages:
        adoption = round(total_uses / total_pages * 100, 1)
        if adoption < ADOPTION_TARGET:
            top = rows[0]
            findings.append((4, f"Adoption {adoption}% ({total_uses} of {total_pages} new pages used a template; target {ADOPTION_TARGET:.0f}%, heuristic).",
                             f"Make '{top['name']}' ({top['uses_30d']} uses) the default for new pages and pin it in the space sidebar."))
    findings.sort(key=lambda f: -f[0])
    scored = [r["completeness_score"] for r in rows if r["completeness_score"] is not None]
    return {
        "organization": data.get("organization"), "analysis_date": f"{as_of:%Y-%m-%d}",
        "templates_read": len(rows), "total_pages_created": total_pages,
        "pages_from_templates": total_uses, "adoption_rate_pct": adoption,
        "adoption_note": None if total_pages else "total_pages_created not reported; adoption not computed",
        "avg_completeness_score": round(sum(scored) / len(scored)) if scored else None,
        "templates": rows,
        "findings": [{"finding": f, "fix": x} for _, f, x in findings],
        "next_actions": [x for _, _, x in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
    }


def print_report(r):
    print(f"Template usage: {r['organization'] or '(organization not given)'}  as of {r['analysis_date']}")
    print("=" * 70)
    ad = f"{r['adoption_rate_pct']:.0f}%" if r["adoption_rate_pct"] is not None else "not computed"
    print(f"Templates read: {r['templates_read']}   adoption: {ad}   avg completeness: {r['avg_completeness_score']}/100 (heuristic)")
    if r["adoption_note"]:
        print(f"Note: {r['adoption_note']}")
    print(f"\n  {'Template':<30} {'Uses':>5} {'Complete':>9}  {'Updated':<11} Not reported")
    for t in r["templates"]:
        sc = "n/a" if t["completeness_score"] is None else f"{t['completeness_score']}/100"
        print(f"  {t['name'][:30]:<30} {t['uses_30d']:>5} {sc:>9}  {str(t['last_updated'] or '-'):<11} {', '.join(t['not_reported']) or '-'}")
    if r["findings"]:
        print("\nFindings:")
        for i, f in enumerate(r["findings"], 1):
            print(f"  {i}. {f['finding']}\n     fix: {f['fix']}")
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def print_example():
    print(json.dumps({
        "organization": "Your Org", "as_of": "2026-03-21", "total_pages_created": 100,
        "templates": [{"name": "Meeting Notes", "uses_30d": 40, "last_updated": "2026-02-15",
                       "has_instructions": True, "has_example": True, "has_owner": True,
                       "section_count": 5, "has_dynamic_content": True}],
    }, indent=2))


def main():
    p = argparse.ArgumentParser(description="Analyze template adoption, completeness and freshness.")
    p.add_argument("input", nargs="?", help="usage JSON file ('-' for stdin)")
    p.add_argument("--usage", "--input", dest="usage", help="usage JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = p.parse_args()
    if a.example:
        print_example()
        return 0
    path = a.usage or a.input
    if not path:
        p.error("a usage file is required (positional or --usage)")
    r = analyze_usage(load_data(path))
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
