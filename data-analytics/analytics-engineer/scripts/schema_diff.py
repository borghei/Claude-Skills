#!/usr/bin/env python3
"""Compare two dbt catalog.json files and report schema drift.

Breaking drift (dropped model, dropped column, type change) exits 1. Added models/columns
alone are reported and exit 0. Unreadable or model-less catalogs exit 2.
"""
import argparse
import json
import sys

from dbt_common import UsageError, load_json


def build_schema_map(catalog, label):
    out = {}
    for node_id, data in (catalog.get("nodes") or {}).items():
        if node_id.startswith("model.") and isinstance(data, dict):
            name = (data.get("metadata") or {}).get("name") or node_id.split(".")[-1]
            out[name] = {
                c.lower(): str((d or {}).get("type") or "UNKNOWN").upper()
                for c, d in (data.get("columns") or {}).items()
            }
    if not out:
        raise UsageError(f"{label} catalog has no model.* nodes (empty or not a dbt catalog.json)")
    return out


def compare(src, tgt):
    res = {"new_models": sorted(set(tgt) - set(src)), "dropped_models": sorted(set(src) - set(tgt)),
           "modified_models": {}}
    for model in sorted(set(src) & set(tgt)):
        s, t = src[model], tgt[model]
        d = {
            "dropped_columns": sorted(set(s) - set(t)),
            "new_columns": sorted(set(t) - set(s)),
            "type_changes": [{"column": c, "old_type": s[c], "new_type": t[c]}
                             for c in sorted(set(s) & set(t)) if s[c] != t[c]],
        }
        if any(d.values()):
            res["modified_models"][model] = d
    return res


def findings(diff):
    out = []
    for m in diff["dropped_models"]:
        out.append({"model": m, "issue": f"model '{m}' exists in source but not in target",
                    "fix": f"restore models/{m}.sql, or deprecate it first and repoint downstream refs"})
    for m, d in diff["modified_models"].items():
        for c in d["dropped_columns"]:
            out.append({"model": m, "issue": f"column '{m}.{c}' dropped",
                        "fix": f"keep `{c}` (or alias it) until consumers migrate; check `impact_analyzer.py --model {m}`"})
        for tc in d["type_changes"]:
            out.append({"model": m, "issue": f"column '{m}.{tc['column']}' type {tc['old_type']} -> {tc['new_type']}",
                        "fix": f"cast back with `CAST({tc['column']} AS {tc['old_type']})` or version the model"})
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description="Compare two dbt catalog.json files to detect schema drift.")
    p.add_argument("--source", required=True, help="baseline catalog.json (e.g. prod)")
    p.add_argument("--target", required=True, help="candidate catalog.json (e.g. dev)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        src = build_schema_map(load_json(a.source, "source catalog"), "source")
        tgt = build_schema_map(load_json(a.target, "target catalog"), "target")
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    diff = compare(src, tgt)
    f = findings(diff)
    verdict = f"FIX {len(f)} breaking change(s)" if f else "PASS no breaking schema drift"
    if a.format == "json" or a.json:
        print(json.dumps({"read": {"source_models": len(src), "target_models": len(tgt)}, "diff": diff,
                          "findings": f, "verdict": verdict}, indent=2))
    else:
        print(f"Read: {len(src)} source models, {len(tgt)} target models")
        print(f"New models: {diff['new_models'] or 'none'}")
        for m, d in diff["modified_models"].items():
            if d["new_columns"]:
                print(f"  [+] {m}: new columns {d['new_columns']}")
        for x in f:
            print(f"BREAKING: {x['issue']}\n  Fix: {x['fix']}")
        print(verdict)
    return 1 if f else 0


if __name__ == "__main__":
    sys.exit(main())
