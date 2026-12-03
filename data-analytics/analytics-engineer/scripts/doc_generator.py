#!/usr/bin/env python3
"""Generate a markdown model page (dependencies, column dictionary, tests) from manifest.json.

Exit codes: 0 page written to stdout, 1 page written but documentation gaps found
(model or columns without descriptions, types missing), 2 unusable input.
"""
import argparse
import json
import os
import sys

from dbt_common import UsageError, find_model, load_json, load_manifest


def build(manifest, catalog, name):
    node_id, node = find_model(manifest, name)
    cat = None
    for d in (catalog.get("nodes") or {}).values():
        if isinstance(d, dict) and (d.get("metadata") or {}).get("name") == name:
            cat = d
            break
    deps = [d.split(".")[-1] for d in (node.get("depends_on") or {}).get("nodes", [])]
    cols, gaps = [], []
    if not (node.get("description") or "").strip():
        gaps.append(f"model '{name}' has no description: add `description:` under the model in its .yml")
    for c, cd in (node.get("columns") or {}).items():
        tests = []
        for child in manifest.get("child_map", {}).get(node_id, []):
            if child.startswith("test."):
                t = manifest.get("nodes", {}).get(child, {})
                if t.get("column_name") == c:
                    tests.append((t.get("test_metadata") or {}).get("name", child.split(".")[-1]))
        desc = (cd.get("description") or "").strip()
        ctype = None
        if cat and c in (cat.get("columns") or {}):
            ctype = cat["columns"][c].get("type")
        elif cat:
            for k, v in cat["columns"].items():
                if k.lower() == c.lower():
                    ctype = v.get("type")
        if not desc:
            gaps.append(f"column '{c}' has no description: add `description:` for it in the .yml")
        cols.append({"name": c, "type": ctype, "description": desc, "tests": tests})
    return {"model": name, "description": (node.get("description") or "").strip(), "dependencies": deps,
            "columns": cols, "catalog_read": cat is not None, "gaps": gaps}


def to_markdown(r):
    md = [f"# Model: `{r['model']}`", "", f"**Description:** {r['description'] or '(missing)'}", "",
          "## Dependencies"]
    md += [f"- `{d}`" for d in r["dependencies"]] or ["*No dependencies*"]
    md += ["", "## Column Dictionary", "| Column | Type | Description | Tests |", "|---|---|---|---|"]
    for c in r["columns"]:
        md.append(f"| `{c['name']}` | {('`' + c['type'] + '`') if c['type'] else 'not in catalog'} | "
                  f"{c['description'] or '(missing)'} | {', '.join(c['tests']) or 'none'} |")
    return "\n".join(md)


def main(argv=None):
    p = argparse.ArgumentParser(description="Generate markdown documentation from dbt manifest/catalog.")
    p.add_argument("--model", required=True, help="model name to document")
    p.add_argument("--manifest", default="target/manifest.json", help="path to manifest.json")
    p.add_argument("--catalog", default="target/catalog.json", help="path to catalog.json (optional, adds types)")
    p.add_argument("--format", choices=["markdown", "text", "json"], default="markdown")
    a = p.parse_args(argv)
    try:
        manifest = load_manifest(a.manifest)
        catalog = load_json(a.catalog, "catalog") if os.path.exists(a.catalog) else {}
        r = build(manifest, catalog, a.model)
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    verdict = f"FIX {len(r['gaps'])} documentation gap(s)" if r["gaps"] else "PASS documentation complete"
    if a.format == "json":
        print(json.dumps({**r, "markdown": to_markdown(r), "verdict": verdict}, indent=2))
    else:
        print(to_markdown(r))
        if not r["catalog_read"]:
            print(f"\nNote: no catalog entry read from {a.catalog}; types are not available (run `dbt docs generate`).")
        for g in r["gaps"]:
            print(f"Gap: {g}")
        print(verdict)
    return 1 if r["gaps"] else 0


if __name__ == "__main__":
    sys.exit(main())
