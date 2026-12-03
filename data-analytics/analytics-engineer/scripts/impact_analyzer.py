#!/usr/bin/env python3
"""Trace everything downstream of a dbt model (models, tests, exposures) from manifest.json.

Exit codes: 0 no downstream exposure, 1 the change reaches dashboards/apps (exposures),
2 unusable input.
"""
import argparse
import json
import sys
from collections import deque

from dbt_common import UsageError, find_model, load_manifest


def analyze(manifest, model_name):
    node_id, _ = find_model(manifest, model_name)
    child_map = manifest.get("child_map", {})
    nodes = manifest.get("nodes", {})
    exposures_meta = manifest.get("exposures", {})
    queue, visited = deque([node_id]), {node_id}
    models, tests, exposures, other = set(), set(), set(), set()
    while queue:
        cur = queue.popleft()
        for child in child_map.get(cur, []):
            if child in visited:
                continue
            visited.add(child)
            queue.append(child)
            kind = child.split(".")[0]
            if kind == "model":
                models.add(nodes.get(child, {}).get("name", child))
            elif kind == "test":
                tests.add(child)
            elif kind == "exposure":
                exposures.add(exposures_meta.get(child, {}).get("name", child))
            else:
                other.add(child)
    return {
        "model": model_name,
        "child_map_present": bool(child_map),
        "downstream_nodes": len(visited) - 1,
        "downstream_models": sorted(models),
        "downstream_tests": len(tests),
        "downstream_exposures": sorted(exposures),
        "downstream_other": sorted(other),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="Analyze downstream impact of a dbt model.")
    p.add_argument("--model", required=True, help="dbt model name, e.g. fct_orders")
    p.add_argument("--manifest", default="target/manifest.json", help="path to manifest.json")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        manifest = load_manifest(a.manifest)
        r = analyze(manifest, a.model)
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not r["child_map_present"]:
        print("error: manifest has no child_map, downstream impact cannot be computed", file=sys.stderr)
        return 2
    exposed = bool(r["downstream_exposures"])
    r["verdict"] = (f"FIX {len(r['downstream_exposures'])} exposure(s) affected" if exposed else "PASS no exposure downstream")
    r["fix"] = ([f"Notify the owners of {e} and run `dbt build --select {a.model}+` before merging"
                 for e in r["downstream_exposures"]][:3] if exposed else [])
    if a.format == "json" or a.json:
        print(json.dumps(r, indent=2))
    else:
        print(f"Read: manifest {a.manifest}; child_map entries traversed from '{a.model}'")
        print(f"Downstream nodes: {r['downstream_nodes']}  tests: {r['downstream_tests']}")
        print(f"Downstream models ({len(r['downstream_models'])}):")
        for m in r["downstream_models"]:
            print(f"  - {m}")
        print(f"Downstream exposures ({len(r['downstream_exposures'])}):")
        for e in r["downstream_exposures"]:
            print(f"  - {e}")
        for f in r["fix"]:
            print(f"Fix: {f}")
        print(r["verdict"])
    return 1 if exposed else 0


if __name__ == "__main__":
    sys.exit(main())
