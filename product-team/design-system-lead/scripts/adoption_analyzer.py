#!/usr/bin/env python3
"""
Design System Adoption Analyzer

Reads a CSV of products and their design-system metrics and reports component
coverage, token compliance, override rate and a health score per product, with a
quoted finding and a concrete fix for each gap.

Uses ONLY Python standard library.

Usage:
    python3 adoption_analyzer.py adoption.csv
    python3 adoption_analyzer.py adoption.csv --threshold 80 --format json
    python3 adoption_analyzer.py --demo

Exit codes: 0 every product meets the targets, 1 findings, 2 unusable input.
"""

import argparse
import csv
import io
import json
import sys
from typing import Dict, List, Optional, Tuple

REQUIRED = ["product", "total_components", "ds_components", "total_tokens",
            "ds_tokens", "custom_overrides", "a11y_score"]

# Targets are internal heuristics (the SKILL.md success criteria), not industry benchmarks.
TARGET_COVERAGE = 80.0
TARGET_COMPLIANCE = 90.0
TARGET_A11Y = 85.0
MAX_OVERRIDES = 10

DEMO_CSV = """product,total_components,ds_components,total_tokens,ds_tokens,custom_overrides,a11y_score,last_audit
Web App,120,98,450,420,12,92,2026-03-01
Marketing Site,45,30,200,140,25,78,2026-01-20
Admin Dashboard,65,60,250,245,3,95,2026-03-10
"""


class InputError(Exception):
    pass


def _int(value: str, col: str) -> int:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{col}={value!r} is not a whole number")
    if n < 0:
        raise ValueError(f"{col}={n} is negative")
    return n


def parse_rows(text: str) -> Tuple[List[Dict], List[Dict]]:
    """Return (valid rows, problems). Raises InputError when the file is unusable."""
    if not text.strip():
        raise InputError("input is empty")
    reader = csv.DictReader(io.StringIO(text))
    fields = [(f or "").strip() for f in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in fields]
    if missing:
        raise InputError("missing required column(s): " + ", ".join(missing))
    rows, problems = [], []
    for line, raw in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if k}
        if not any(row.values()):
            continue
        try:
            rec = {
                "line": line,
                "product": row["product"] or f"(row {line})",
                "total_components": _int(row["total_components"], "total_components"),
                "ds_components": _int(row["ds_components"], "ds_components"),
                "total_tokens": _int(row["total_tokens"], "total_tokens"),
                "ds_tokens": _int(row["ds_tokens"], "ds_tokens"),
                "custom_overrides": _int(row["custom_overrides"], "custom_overrides"),
                "a11y_score": float(row["a11y_score"]),
                "last_audit": row.get("last_audit") or None,
            }
            if not 0 <= rec["a11y_score"] <= 100:
                raise ValueError(f"a11y_score={rec['a11y_score']} is outside 0-100")
            if rec["ds_components"] > rec["total_components"]:
                raise ValueError(f"ds_components={rec['ds_components']} exceeds total_components={rec['total_components']}")
            if rec["ds_tokens"] > rec["total_tokens"]:
                raise ValueError(f"ds_tokens={rec['ds_tokens']} exceeds total_tokens={rec['total_tokens']}")
            if rec["total_components"] == 0 or rec["total_tokens"] == 0:
                raise ValueError("total_components and total_tokens must be above 0 to compute a rate")
        except ValueError as exc:
            problems.append({"line": line, "product": row.get("product", ""), "problem": str(exc),
                             "fix": f"correct line {line} of the CSV, then re-run"})
            continue
        rows.append(rec)
    if not rows:
        detail = problems[0]["problem"] if problems else "no data rows"
        raise InputError(f"no usable rows ({detail})")
    return rows, problems


def analyze_product(p: Dict) -> Dict:
    coverage = round(p["ds_components"] / p["total_components"] * 100, 1)
    compliance = round(p["ds_tokens"] / p["total_tokens"] * 100, 1)
    override_rate = round(p["custom_overrides"] / p["total_components"] * 100, 1)
    # Heuristic weights (internal): coverage 30, compliance 30, a11y 20, overrides 20.
    health = round(coverage * 0.30 + compliance * 0.30 + p["a11y_score"] * 0.20
                   + max(0.0, 100 - override_rate * 5) * 0.20, 1)
    findings = []
    where = f"line {p['line']} ({p['product']})"
    if coverage < TARGET_COVERAGE:
        gap = p["total_components"] - p["ds_components"]
        need = int(-(-TARGET_COVERAGE * p["total_components"] // 100)) - p["ds_components"]
        findings.append({
            "rule": "component-coverage", "where": where,
            "quote": f"ds_components={p['ds_components']} of total_components={p['total_components']} ({coverage}%)",
            "threshold": f">= {TARGET_COVERAGE:.0f}% (internal target)",
            "fix": f"migrate at least {need} of the {gap} custom components to reach {TARGET_COVERAGE:.0f}%"})
    if compliance < TARGET_COMPLIANCE:
        gap = p["total_tokens"] - p["ds_tokens"]
        need = int(-(-TARGET_COMPLIANCE * p["total_tokens"] // 100)) - p["ds_tokens"]
        findings.append({
            "rule": "token-compliance", "where": where,
            "quote": f"ds_tokens={p['ds_tokens']} of total_tokens={p['total_tokens']} ({compliance}%)",
            "threshold": f">= {TARGET_COMPLIANCE:.0f}% (internal target)",
            "fix": f"replace at least {need} of the {gap} hardcoded style values with tokens (add a lint rule for raw hex/px values)"})
    if p["custom_overrides"] > MAX_OVERRIDES:
        findings.append({
            "rule": "custom-overrides", "where": where,
            "quote": f"custom_overrides={p['custom_overrides']} ({override_rate}% of components)",
            "threshold": f"<= {MAX_OVERRIDES} (internal target)",
            "fix": f"review the {p['custom_overrides']} overrides; file an RFC for any used in 2+ places, delete the rest"})
    if p["a11y_score"] < TARGET_A11Y:
        findings.append({
            "rule": "a11y-score", "where": where,
            "quote": f"a11y_score={p['a11y_score']:g}",
            "threshold": f">= {TARGET_A11Y:.0f} (internal target)",
            "fix": f"raise the score by {TARGET_A11Y - p['a11y_score']:.0f} points: fix the audit's top failures at the component level in the DS"})
    return {"product": p["product"], "line": p["line"], "component_coverage": coverage,
            "token_compliance": compliance, "override_rate": override_rate,
            "a11y_score": p["a11y_score"], "health_score": health,
            "last_audit": p["last_audit"], "findings": findings}


def build_report(rows: List[Dict], problems: List[Dict], threshold: int) -> Dict:
    products = [analyze_product(r) for r in rows]
    n = len(products)
    avg = lambda k: round(sum(p[k] for p in products) / n, 1)
    findings = [f for p in products for f in p["findings"]]
    for p in products:
        if p["health_score"] < threshold:
            findings.append({
                "rule": "health-threshold", "where": f"line {p['line']} ({p['product']})",
                "quote": f"health_score={p['health_score']}",
                "threshold": f">= {threshold} (--threshold)",
                "fix": "clear the findings listed for this product; the score rises with each one"})
    for pr in problems:
        findings.append({"rule": "bad-row", "where": f"line {pr['line']} ({pr['product']})",
                         "quote": pr["problem"], "threshold": "valid numeric row", "fix": pr["fix"]})
    worst = sorted(products, key=lambda p: p["health_score"])[:3]
    actions = [f"{p['product']}: {p['findings'][0]['fix']}" for p in worst if p["findings"]][:3]
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {
        "verdict": verdict,
        "read": {"products": n, "rows_skipped": len(problems)},
        "summary": {"avg_component_coverage": avg("component_coverage"),
                    "avg_token_compliance": avg("token_compliance"),
                    "avg_a11y_score": avg("a11y_score"), "avg_health_score": avg("health_score"),
                    "total_custom_overrides": sum(r["custom_overrides"] for r in rows),
                    "score_note": "health_score weights (30/30/20/20) are an internal heuristic"},
        "products": products, "findings": findings, "next_actions": actions,
    }


def format_text(rep: Dict, threshold: int) -> str:
    s, out = rep["summary"], []
    out.append("DESIGN SYSTEM ADOPTION REPORT")
    out.append(f"Read {rep['read']['products']} product row(s); skipped {rep['read']['rows_skipped']}.")
    out.append(f"Averages: coverage {s['avg_component_coverage']}%, tokens {s['avg_token_compliance']}%, "
               f"a11y {s['avg_a11y_score']}, health {s['avg_health_score']} (heuristic weights), "
               f"overrides {s['total_custom_overrides']}")
    out.append("")
    out.append(f"{'Product':<20} {'Coverage':>9} {'Tokens':>8} {'A11y':>6} {'Health':>7}")
    for p in sorted(rep["products"], key=lambda x: -x["health_score"]):
        flag = " *" if p["health_score"] < threshold else ""
        out.append(f"{p['product']:<20} {p['component_coverage']:>8}% {p['token_compliance']:>7}% "
                   f"{p['a11y_score']:>6g} {p['health_score']:>7}{flag}")
    if rep["findings"]:
        out.append("")
        out.append("Findings")
        for f in rep["findings"]:
            out.append(f"- [{f['rule']}] {f['where']}: {f['quote']} (need {f['threshold']})")
            out.append(f"  fix: {f['fix']}")
    if rep["next_actions"]:
        out.append("")
        out.append("Next actions")
        for i, a in enumerate(rep["next_actions"], 1):
            out.append(f"{i}. {a}")
    out.append("")
    out.append(rep["verdict"])
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Analyze design system adoption from a CSV of per-product metrics.",
        epilog="CSV columns: product,total_components,ds_components,total_tokens,ds_tokens,"
               "custom_overrides,a11y_score[,last_audit]. Exit: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="CSV file with adoption data ('-' for stdin)")
    ap.add_argument("--input", dest="input_opt", help="CSV file (alternative to the positional)")
    ap.add_argument("--threshold", "-t", type=int, default=75, help="health score below this is flagged (default 75)")
    ap.add_argument("--format", "-f", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--demo", action="store_true", help="run on built-in example data (labelled DEMO DATA)")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input_opt or args.input
    try:
        if args.demo:
            text = DEMO_CSV
        elif not path:
            raise InputError("no input: pass a CSV file (or --demo)")
        elif path == "-":
            text = sys.stdin.read()
        else:
            try:
                with open(path, newline="", encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError) as exc:
                raise InputError(f"cannot read {path}: {exc.__class__.__name__}")
        rows, problems = parse_rows(text)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    rep = build_report(rows, problems, args.threshold)
    if args.demo:
        rep["demo"] = True
    if fmt == "json":
        print(json.dumps(rep, indent=2))
    else:
        if args.demo:
            print("DEMO DATA (built-in example, not your products)\n")
        print(format_text(rep, args.threshold))
    return 0 if not rep["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
