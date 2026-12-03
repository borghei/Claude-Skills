#!/usr/bin/env python3
"""
Extraction Aggregator

Merges extraction-result JSON files (one per reviewing agent or per document)
into one comparison matrix, and checks the extractions themselves: conflicts,
NOT FOUND cells, LOW confidence, values without a citation, bad confidence labels.

Usage:
    python extraction_aggregator.py --results a.json b.json
    python extraction_aggregator.py --results-dir ./results/ --format json
    python extraction_aggregator.py --results-dir ./results/ --format markdown --output matrix.md

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

# Expected input:
# {"agent_id": "agent_1", "documents": [{"filename": "a.pdf", "extractions":
#   {"Column": {"value": "...", "citation": "p.3, s.2.1", "confidence": "HIGH"}}}]}
# A single {"filename": ..., "extractions": ...} object is also accepted.

LEVELS = {"HIGH": 3, "MEDIUM": 2, "LOW": 1, "NOT_FOUND": 0}
NOT_FOUND = "NOT FOUND"


def load_results(file_paths: Optional[List[str]], results_dir: Optional[str]
                 ) -> Tuple[List[Dict[str, Any]], List[str], int]:
    """Return (results, load_errors, files_attempted)."""
    results: List[Dict[str, Any]] = []
    errors: List[str] = []
    paths: List[str] = list(file_paths or [])
    if results_dir:
        if os.path.isdir(results_dir):
            paths += sorted(glob.glob(os.path.join(results_dir, "*.json")))
        else:
            errors.append(f"Directory not found: {results_dir}")
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            errors.append(f"Cannot read {path}: {e}")
            continue
        if not isinstance(data, dict):
            errors.append(f"Unexpected format (not an object): {path}")
        elif isinstance(data.get("documents"), list):
            data.setdefault("agent_id", os.path.basename(path))
            results.append(data)
        elif "filename" in data and isinstance(data.get("extractions"), dict):
            results.append({"agent_id": os.path.basename(path), "documents": [data]})
        else:
            errors.append(f"Unexpected format (need 'documents' or 'filename'+'extractions'): {path}")
    return results, errors, len(paths)


def aggregate_results(results: List[Dict[str, Any]],
                      column_filter: Optional[List[str]] = None) -> Dict[str, Any]:
    doc_data: Dict[str, Dict[str, Dict[str, Any]]] = {}
    columns: List[str] = []
    conflicts: List[Dict[str, Any]] = []
    findings: List[Dict[str, str]] = []
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "NOT_FOUND": 0}
    total_extractions = 0

    def add(rule, doc, col, quote, fix):
        findings.append({"rule": rule, "document": doc, "column": col,
                         "quote": quote, "fix": fix})

    for result in results:
        agent = str(result.get("agent_id", "unknown"))
        for doc in result.get("documents", []):
            if not isinstance(doc, dict) or not doc.get("filename"):
                add("missing-filename", "?", "", json.dumps(doc)[:80],
                    f"Give every document in agent '{agent}' a 'filename'.")
                continue
            fn = str(doc["filename"])
            doc_data.setdefault(fn, {})
            for col, ex in (doc.get("extractions") or {}).items():
                if column_filter and col not in column_filter:
                    continue
                if col not in columns:
                    columns.append(col)
                if not isinstance(ex, dict) or "value" not in ex:
                    add("malformed-cell", fn, col, json.dumps(ex)[:80],
                        f"Rewrite as {{\"value\": ..., \"citation\": ..., \"confidence\": \"HIGH|MEDIUM|LOW\"}} "
                        f"(agent '{agent}').")
                    continue
                total_extractions += 1
                value = ex["value"]
                is_nf = value is None or str(value).strip().upper() == NOT_FOUND or str(value).strip() == ""
                value = NOT_FOUND if is_nf else value
                citation = str(ex.get("citation") or "").strip()
                raw_conf = str(ex.get("confidence", "")).strip().upper().replace(" ", "_")
                if is_nf:
                    conf = "NOT_FOUND"
                elif raw_conf in LEVELS and raw_conf != "NOT_FOUND":
                    conf = raw_conf
                else:
                    add("bad-confidence", fn, col, f"confidence={ex.get('confidence')!r}",
                        "Set confidence to HIGH, MEDIUM or LOW (treated as LOW until fixed).")
                    conf = "LOW"
                counts[conf] += 1
                if not is_nf and not citation:
                    add("missing-citation", fn, col, f"value={str(value)[:60]!r}",
                        "Add a page or section citation (e.g. \"p.3, s.2.1\"), or mark the cell NOT FOUND.")
                cell = {"value": value, "citation": citation, "confidence": conf,
                        "agent_id": agent, "conflict": False}
                cur = doc_data[fn].get(col)
                if cur is None or cur["value"] == NOT_FOUND:
                    doc_data[fn][col] = cell
                elif value != NOT_FOUND and str(cur["value"]).strip() != str(value).strip():
                    conflicts.append({"document": fn, "column": col,
                                      "existing_value": cur["value"], "new_value": value,
                                      "existing_agent": cur["agent_id"], "new_agent": agent})
                    keep = cell if LEVELS[conf] > LEVELS[cur["confidence"]] else cur
                    keep["conflict"] = True
                    doc_data[fn][col] = keep
    if column_filter:
        columns = [c for c in column_filter if c in columns]

    matrix: List[Dict[str, Any]] = []
    not_found = 0
    for fn in sorted(doc_data):
        row = {"document": fn, "columns": {}}
        for col in columns:
            cell = doc_data[fn].get(col) or {"value": NOT_FOUND, "citation": "",
                                             "confidence": "NOT_FOUND", "conflict": False}
            row["columns"][col] = cell
            if cell["value"] == NOT_FOUND:
                not_found += 1
                add("not-found", fn, col, "NOT FOUND",
                    f"Re-read {fn} for '{col}' with column guidance, or confirm it is absent and record that.")
            elif cell["confidence"] == "LOW":
                add("low-confidence", fn, col, f"value={str(cell['value'])[:60]!r}",
                    "Check the source passage by hand and upgrade to HIGH/MEDIUM or replace the value.")
        matrix.append(row)
    for c in conflicts:
        add("conflict", c["document"], c["column"],
            f"{c['existing_value']!r} ({c['existing_agent']}) vs {c['new_value']!r} ({c['new_agent']})",
            "Open the source, decide which value is right, and delete the other extraction.")

    coverage = {}
    for col in columns:
        found = sum(1 for r in matrix if r["columns"][col]["value"] != NOT_FOUND)
        coverage[col] = {"found": found, "total": len(matrix),
                         "coverage_pct": round(100 * found / len(matrix), 1) if matrix else None}
    cells = len(matrix) * len(columns)
    return {
        "documents_read": len(matrix),
        "columns": columns,
        "cells": cells,
        "extractions_read": total_extractions,
        "not_found_count": not_found,
        "not_found_pct": round(100 * not_found / cells, 1) if cells else None,
        "confidence_distribution": counts,
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
        "coverage": coverage,
        "findings": findings,
        "matrix": matrix,
    }


def esc(v: Any) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ")


def format_markdown(r: Dict[str, Any]) -> str:
    L = ["# Document Review Matrix", "",
         f"{r['documents_read']} documents, {len(r['columns'])} columns", ""]
    cols = r["columns"]
    if not cols or not r["matrix"]:
        return "\n".join(L + ["*No data.*"])
    L.append("| Document | " + " | ".join(esc(c) for c in cols) + " |")
    L.append("|---|" + "---|" * len(cols))
    for row in r["matrix"]:
        cells = []
        for c in cols:
            x = row["columns"][c]
            if x["value"] == NOT_FOUND:
                cells.append("*Not found*")
            else:
                t = esc(x["value"]) + (f" [{esc(x['citation'])}]" if x["citation"] else " [no citation]")
                if x["confidence"] == "LOW":
                    t += " (LOW)"
                if x["conflict"]:
                    t += " (CONFLICT)"
                cells.append(t)
        L.append(f"| {esc(row['document'])} | " + " | ".join(cells) + " |")
    L += ["", "## Column coverage", "", "| Column | Found | Total |", "|---|---|---|"]
    for c, cv in r["coverage"].items():
        L.append(f"| {esc(c)} | {cv['found']} | {cv['total']} |")
    L += ["", verdict(r)]
    return "\n".join(L)


def verdict(r: Dict[str, Any]) -> str:
    n = len(r["findings"])
    return f"FIX {n} issue(s)" if n else "PASS: every cell filled, cited and conflict-free"


def format_text(r: Dict[str, Any]) -> str:
    d = r["confidence_distribution"]
    L = [f"Read: {r['documents_read']} documents, {len(r['columns'])} columns, "
         f"{r['extractions_read']} extractions ({r['cells']} cells)",
         f"Not found: {r['not_found_count']} of {r['cells']} cells ({r['not_found_pct']}%)",
         f"Confidence (as reported by the extractor, not verified): HIGH {d['HIGH']}, "
         f"MEDIUM {d['MEDIUM']}, LOW {d['LOW']}", ""]
    for f in r["findings"]:
        L.append(f"[{f['rule']}] {f['document']} / {f['column']}: {f['quote']}\n    Fix: {f['fix']}")
    L.append("")
    L.append(verdict(r))
    L.append("Use --format markdown for the paste-ready matrix.")
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(
        description="Aggregate extraction results into one comparison matrix and check them. "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("--results", nargs="+", default=None, help="Extraction result JSON files")
    p.add_argument("--results-dir", default=None, help="Directory of extraction result JSON files")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--columns", default=None, help="Comma-separated columns to include")
    p.add_argument("--output", default=None, help="Write output to this file")
    args = p.parse_args()
    if not args.results and not args.results_dir:
        print("Error: give --results FILE... or --results-dir DIR", file=sys.stderr)
        sys.exit(2)

    results, errors, attempted = load_results(args.results, args.results_dir)
    for e in errors:
        print(f"Warning: {e}", file=sys.stderr)
    if not results:
        print(f"Error: no usable extraction results ({attempted} file(s) tried).", file=sys.stderr)
        sys.exit(2)
    cf = [c.strip() for c in args.columns.split(",") if c.strip()] if args.columns else None
    agg = aggregate_results(results, cf)
    if not agg["documents_read"] or not agg["columns"]:
        print("Error: results contain no documents or no extraction columns.", file=sys.stderr)
        sys.exit(2)
    for e in errors:
        agg["findings"].append({"rule": "unreadable-file", "document": "", "column": "",
                                "quote": e, "fix": "Fix or remove that file and re-run."})
    fmt = "json" if args.json else args.format
    out = (json.dumps(agg, indent=2) if fmt == "json"
           else format_markdown(agg) if fmt == "markdown" else format_text(agg))
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out + "\n")
        except OSError as e:
            print(f"Error: cannot write {args.output}: {e}", file=sys.stderr)
            sys.exit(2)
        print(f"Wrote {args.output} ({agg['documents_read']} documents, {len(agg['columns'])} columns); "
              f"{verdict(agg)}")
    else:
        print(out)
    sys.exit(1 if agg["findings"] else 0)


if __name__ == "__main__":
    main()
