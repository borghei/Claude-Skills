#!/usr/bin/env python3
"""Check one dbt model against documentation, test and layer conventions (internal heuristics).

Exit codes: 0 no findings, 1 findings, 2 unusable input. The 0-100 score is an internal
heuristic (each rule's penalty is shown); the findings are the real output.
"""
import argparse
import json
import re
import sys

from dbt_common import UsageError, find_model, load_manifest, strip_sql_comments


def check(manifest, name):
    node_id, node = find_model(manifest, name)
    fs, notes = [], []

    def add(pen, rule, quote, fix):
        fs.append({"penalty": pen, "rule": rule, "evidence": quote, "fix": fix})

    if not (node.get("description") or "").strip():
        add(20, "model-description", f"model '{name}' description is empty",
            f"add `description:` for `{name}` in its schema .yml")
    cols = node.get("columns") or {}
    if not cols:
        add(20, "columns-documented", "no columns declared in .yml",
            f"list the columns of `{name}` with descriptions in its schema .yml")
    else:
        und = [c for c, d in cols.items() if not (d.get("description") or "").strip()]
        if und:
            add(min(20, 5 * len(und)), "column-descriptions",
                f"{len(und)} of {len(cols)} columns without description: {', '.join(und[:5])}",
                "add `description:` to " + ", ".join(und[:3]) + (" ..." if len(und) > 3 else ""))
    code = node.get("raw_code") if node.get("raw_code") is not None else node.get("raw_sql")
    sql = strip_sql_comments(code or "")
    if code is None:
        notes.append("raw_code not in manifest: layer checks on SQL skipped (not scored)")
    if name.startswith("stg_") and code is not None:
        m = re.search(r"\bJOIN\b", sql, re.I)
        if m:
            add(30, "staging-no-join", _line(code, "join"),
                "move the join into an `int_` model; keep `stg_` one-to-one with its source")
        m = re.search(r"\bGROUP\s+BY\b", sql, re.I)
        if m:
            add(30, "staging-no-aggregation", _line(code, "group"),
                "move the aggregation into an `int_` or mart model")
    elif name.startswith(("dim_", "fct_")):
        srcs = [p for p in (node.get("depends_on") or {}).get("nodes", []) if p.startswith("source.")]
        if srcs:
            add(20, "mart-reads-staging", f"depends_on {srcs[0]}",
                "select from a `stg_` model via `ref()` instead of `source()`")
    else:
        notes.append("model name has no stg_/dim_/fct_ prefix: layer rules not applied")
    tests = [c for c in manifest.get("child_map", {}).get(node_id, []) if c.startswith("test.")]
    if not tests:
        add(30, "has-tests", "0 tests attached to the model",
            f"add `unique` + `not_null` on the primary key of `{name}` in its .yml")
    fs.sort(key=lambda f: -f["penalty"])
    return {"model": name, "score_heuristic": max(0, 100 - sum(f["penalty"] for f in fs)),
            "tests_found": len(tests), "findings": fs, "notes": notes,
            "next_actions": [f["fix"] for f in fs[:3]]}


def _line(code, kw):
    for ln in code.splitlines():
        if re.search(rf"\b{kw}\b", ln, re.I) and not ln.strip().startswith("--"):
            return ln.strip()
    return kw.upper()


def main(argv=None):
    p = argparse.ArgumentParser(description="Check a dbt model against documentation, test and layer conventions.")
    p.add_argument("--model", required=True, help="model to check")
    p.add_argument("--manifest", default="target/manifest.json", help="path to manifest.json")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        r = check(load_manifest(a.manifest), a.model)
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r["verdict"] = f"FIX {len(r['findings'])} issue(s)" if r["findings"] else "PASS"
    if a.format == "json" or a.json:
        print(json.dumps(r, indent=2))
    else:
        print(f"Model {r['model']}: read {r['tests_found']} tests; score {r['score_heuristic']}/100 (internal heuristic)")
        for f in r["findings"]:
            print(f"- [{f['rule']}] -{f['penalty']}: {f['evidence']}\n    Fix: {f['fix']}")
        for n in r["notes"]:
            print(f"Note: {n}")
        print(r["verdict"])
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
