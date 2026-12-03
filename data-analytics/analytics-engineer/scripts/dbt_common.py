"""Shared helpers for the analytics-engineer tools (library module, not a command)."""
import json
import os
import re


class UsageError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_json(path, label):
    if not os.path.isfile(path):
        raise UsageError(f"{label} not found at {path} (run `dbt compile` or `dbt docs generate`)")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as exc:
        raise UsageError(f"{label} at {path} is not readable JSON: {exc}")
    if not isinstance(data, dict):
        raise UsageError(f"{label} at {path} must be a JSON object")
    return data


def load_manifest(path):
    m = load_json(path, "manifest")
    nodes = m.get("nodes")
    if not isinstance(nodes, dict) or not any(
        isinstance(n, dict) and n.get("resource_type") == "model" for n in nodes.values()
    ):
        raise UsageError(f"manifest at {path} has no model nodes (empty or not a dbt manifest.json)")
    return m


def find_model(manifest, name):
    for node_id, data in manifest.get("nodes", {}).items():
        if isinstance(data, dict) and data.get("name") == name and data.get("resource_type") == "model":
            return node_id, data
    names = sorted(
        d.get("name", "") for d in manifest["nodes"].values()
        if isinstance(d, dict) and d.get("resource_type") == "model"
    )
    raise UsageError(f"model '{name}' not found in manifest; models read: {', '.join(names[:8])}"
                     + (" ..." if len(names) > 8 else ""))


def strip_sql_comments(sql):
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)
