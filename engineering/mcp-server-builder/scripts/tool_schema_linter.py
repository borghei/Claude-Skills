#!/usr/bin/env python3
"""Flag interaction-design smells in MCP tool definitions.

Complements tool_linter.py (which checks naming, description quality, and schema
completeness). This linter focuses on how a tool behaves in a conversation:
chatty single-item tools that should accept batches, list/read tools missing
pagination, destructive tools lacking a confirmation or dry-run gate, and overly
broad inputs. Heuristics are name/description/schema based — treat findings as
prompts to review intent, not hard failures.

Usage:
    python tool_schema_linter.py tools.json
    python tool_schema_linter.py server_config.json --path tools --json
    python tool_schema_linter.py tools.json --strict
"""

import argparse
import json
import re
import sys

SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"

# Verbs whose plural-noun form implies the caller may act on many items.
BATCHABLE_VERBS = {
    "delete", "remove", "update", "create", "add", "fetch", "get", "send",
    "process", "import", "export", "sync", "tag", "label", "archive", "move",
}

# Verbs that return collections and therefore should paginate.
LIST_VERBS = {"list", "search", "query", "find", "scan"}

# Verbs that change or destroy state and should be gated.
DESTRUCTIVE_VERBS = {
    "delete", "remove", "drop", "destroy", "purge", "wipe", "truncate",
    "deploy", "send", "publish", "execute", "run", "restart", "stop",
    "terminate", "revoke", "reset", "overwrite", "merge", "cancel",
}

DESTRUCTIVE_DESC_RE = re.compile(
    r"\b(delete|remove|destroy|purge|wipe|drop|truncate|irreversibl|permanent|"
    r"cannot be undone|overwrit|send(s)? (an? )?(email|message|notification)|"
    r"charge|payment|deploy|terminate|revoke)\w*", re.IGNORECASE)

# Schema keys that suggest a confirmation / dry-run gate is present.
GATE_KEYS = {"confirm", "confirmation", "dry_run", "dryrun", "force",
             "acknowledge", "i_understand", "yes_really"}

# Schema keys that suggest pagination is present.
PAGE_KEYS = {"limit", "page", "page_size", "per_page", "cursor", "offset",
             "next_cursor", "page_token", "max_results", "top", "count"}

# Schema keys that suggest the input already accepts many items.
BATCH_KEYS = {"ids", "items", "records", "batch", "entries", "objects",
              "rows", "documents", "files", "keys", "targets"}

SINGULAR_ID_RE = re.compile(r"^[a-z]+_?id$|^id$|^[a-z]+_?name$")


def _verb(name: str) -> str:
    return name.split("_")[0] if name else ""


def _schema(tool: dict) -> dict:
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    return schema if isinstance(schema, dict) else {}


def _properties(tool: dict) -> dict:
    props = _schema(tool).get("properties", {})
    return props if isinstance(props, dict) else {}


def _has_array_input(tool: dict) -> bool:
    props = _properties(tool)
    if any(k.lower() in BATCH_KEYS for k in props):
        return True
    for prop_def in props.values():
        if isinstance(prop_def, dict) and prop_def.get("type") == "array":
            return True
    return False


def lint_batch(tool: dict) -> list[dict]:
    """Flag single-item tools whose operation is naturally repeated."""
    name = tool.get("name", "<unnamed>")
    verb = _verb(name)
    if verb not in BATCHABLE_VERBS:
        return []
    if _has_array_input(tool):
        return []
    props = _properties(tool)
    singular_id_props = [k for k in props if SINGULAR_ID_RE.match(k.lower())]
    if verb in {"create", "add", "import"}:
        # create/add take a parent scope (project_id), not the item acted on
        return []
    if not singular_id_props:
        return []
    return [{
        "rule": "batch-friendly",
        "severity": SEVERITY_WARNING,
        "message": (f"Tool '{name}' takes a single '{singular_id_props[0]}' — agents must call it "
                    f"once per item. Consider accepting an array (e.g. '{singular_id_props[0]}s') "
                    f"with per-item partial-failure results."),
    }]


def lint_pagination(tool: dict) -> list[dict]:
    """Flag list/search tools that return collections without pagination."""
    name = tool.get("name", "<unnamed>")
    if _verb(name) not in LIST_VERBS:
        return []
    props = _properties(tool)
    if any(k.lower() in PAGE_KEYS for k in props):
        return []
    return [{
        "rule": "list-pagination",
        "severity": SEVERITY_WARNING,
        "message": (f"Tool '{name}' returns a collection but exposes no pagination/limit param "
                    f"(limit, cursor, page_size...). Unbounded lists flood the context and risk "
                    f"truncation — add a capped page size and a cursor."),
    }]


def lint_destructive_gate(tool: dict) -> list[dict]:
    """Flag destructive/irreversible tools lacking a confirm or dry-run param."""
    name = tool.get("name", "<unnamed>")
    desc = tool.get("description", "") or ""
    verb = _verb(name)
    is_destructive = verb in DESTRUCTIVE_VERBS or bool(DESTRUCTIVE_DESC_RE.search(desc))
    if not is_destructive:
        return []
    props = _properties(tool)
    if any(k.lower() in GATE_KEYS for k in props):
        return []
    return [{
        "rule": "destructive-gate",
        "severity": SEVERITY_WARNING,
        "message": (f"Tool '{name}' appears destructive/irreversible but has no confirmation or "
                    f"dry-run param (confirm, dry_run...). Add an explicit gate so the action is "
                    f"committed deliberately, and default to the safe path."),
    }]


def lint_broad_input(tool: dict) -> list[dict]:
    """Flag overly broad / underspecified inputs that invite misuse."""
    issues = []
    name = tool.get("name", "<unnamed>")
    schema = _schema(tool)
    props = _properties(tool)

    # Free-form object/string passthroughs with no constraints.
    for prop_name, prop_def in props.items():
        if not isinstance(prop_def, dict):
            continue
        ptype = prop_def.get("type")
        constrained = any(k in prop_def for k in
                          ("enum", "pattern", "format", "properties", "items", "maxLength"))
        if ptype in ("object", None) and not constrained and "$ref" not in prop_def:
            issues.append({
                "rule": "broad-input",
                "severity": SEVERITY_INFO,
                "message": (f"Tool '{name}' property '{prop_name}' is an unconstrained "
                            f"object/any — narrow it with properties, enum, or pattern so the "
                            f"agent knows what is valid."),
            })

    # additionalProperties left open on the root schema.
    if schema.get("additionalProperties") is True:
        issues.append({
            "rule": "broad-input",
            "severity": SEVERITY_INFO,
            "message": (f"Tool '{name}' sets additionalProperties: true — the input is open-ended. "
                        f"Close it to keep calls predictable."),
        })

    # Everything optional on a tool that clearly needs an argument.
    if props and not schema.get("required"):
        issues.append({
            "rule": "broad-input",
            "severity": SEVERITY_INFO,
            "message": (f"Tool '{name}' marks no property as required — if the action needs an "
                        f"input, mark it required so the agent supplies it."),
        })

    return issues


def lint_tool(tool: dict) -> list[dict]:
    issues = []
    issues.extend(lint_batch(tool))
    issues.extend(lint_pagination(tool))
    issues.extend(lint_destructive_gate(tool))
    issues.extend(lint_broad_input(tool))
    return issues


def _first_prop(tool: dict) -> str:
    props = _properties(tool)
    return next(iter(props), "id")


def fix_for(issue: dict, tool: dict) -> str:
    """Concrete corrective edit for one finding (names the tool and the property to add)."""
    name = tool.get("name", "<unnamed>")
    rule = issue["rule"]
    msg = issue["message"]
    if rule == "list-pagination":
        return (f"In '{name}'.inputSchema.properties add "
                f'"limit": {{"type": "integer", "maximum": 100, "default": 25}} and '
                f'"cursor": {{"type": "string"}}; say in the description that it returns next_cursor.')
    if rule == "destructive-gate":
        return (f"In '{name}'.inputSchema.properties add "
                f'"confirm": {{"type": "boolean", "default": false}} (or "dry_run" defaulting to true) '
                f"and state in the description that the action cannot be undone.")
    if rule == "batch-friendly":
        m = re.search(r"takes a single '([^']+)'", msg)
        p = m.group(1) if m else _first_prop(tool)
        return (f"Replace '{p}' with \"{p}s\": {{\"type\": \"array\", \"items\": {{\"type\": \"string\"}}, "
                f"\"maxItems\": 100}} and return per-item results.")
    if "additionalProperties" in msg:
        return f"Set \"additionalProperties\": false on '{name}'.inputSchema."
    if "marks no property as required" in msg:
        return f"Add \"required\": [\"{_first_prop(tool)}\"] (list every input the call cannot work without) to '{name}'.inputSchema."
    m = re.search(r"property '([^']+)'", msg)
    p = m.group(1) if m else _first_prop(tool)
    return f"Give '{name}'.{p} a concrete \"type\" plus \"enum\", \"pattern\" or nested \"properties\"."


def check_shapes(tools: list, strict_props: bool = False) -> None:
    """Raise ValueError (-> exit 2) when a tool has fields of the wrong JSON type."""
    for i, t in enumerate(tools):
        if "name" in t and not isinstance(t["name"], str):
            raise ValueError(f"Tool [{i}] 'name' is {type(t['name']).__name__}, expected a string")
        if t.get("description") is not None and not isinstance(t["description"], str):
            raise ValueError(f"Tool [{i}] 'description' is {type(t['description']).__name__}, expected a string")
        schema = t.get("inputSchema", t.get("input_schema"))
        if schema is None:
            continue
        if not isinstance(schema, dict):
            if strict_props:
                raise ValueError(f"Tool [{i}] 'inputSchema' is {type(schema).__name__}, expected an object")
            continue
        props = schema.get("properties")
        if props is not None and not isinstance(props, dict):
            raise ValueError(f"Tool [{i}] inputSchema.properties is {type(props).__name__}, expected an object")
        if "required" in schema and not isinstance(schema["required"], list):
            raise ValueError(f"Tool [{i}] inputSchema.required is {type(schema['required']).__name__}, expected an array")
        if strict_props and props:
            for k, v in props.items():
                if not isinstance(v, dict):
                    raise ValueError(f"Tool [{i}] property '{k}' is {type(v).__name__}, expected an object")


def load_tools(file_path: str, json_path):
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if json_path:
        for key in json_path.split("."):
            if isinstance(data, dict) and key in data:
                data = data[key]
            elif isinstance(data, list):
                try:
                    data = data[int(key)]
                except (ValueError, IndexError):
                    raise ValueError(f"Cannot traverse path '{json_path}' — key '{key}' not found")
            else:
                raise ValueError(f"Cannot traverse path '{json_path}' — key '{key}' not found")

    if not json_path and isinstance(data, dict) and isinstance(data.get("tools"), list):
        data = data["tools"]  # converter output and scaffolder configs wrap tools in {"tools": [...]}
    if isinstance(data, dict) and "name" in data:
        check_shapes([data], True)
        return [data]
    if isinstance(data, list):
        if not data:
            raise ValueError("No tool definitions found: the tools array is empty")
        bad = [i for i, t in enumerate(data) if not isinstance(t, dict)]
        if bad:
            raise ValueError(f"Tool [{bad[0]}] is {type(data[bad[0]]).__name__}, expected an object")
        check_shapes(data, True)
        return data
    raise ValueError(f"Expected a tool object or array of tools, got {type(data).__name__}")


def main():
    parser = argparse.ArgumentParser(
        description="Flag interaction-design smells (batch, pagination, destructive gate, "
                    "broad input) in MCP tool definitions.",
        epilog="Example: %(prog)s tools.json --strict",
    )
    parser.add_argument("file", help="JSON file containing MCP tool definitions")
    parser.add_argument("--path", default=None,
                        help="Dot-separated path to the tools array within the JSON (e.g. 'tools')")
    parser.add_argument("--strict", action="store_true",
                        help="Exit non-zero if any warnings are found (not just on hard failures)")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_true",
                        help="Alias for --format json")
    args = parser.parse_args()
    args.json = args.json or args.format == "json"

    try:
        tools = load_tools(args.file, args.path)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        if args.json:
            json.dump({"error": str(e)}, sys.stdout, indent=2)
            print()
        else:
            print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)  # unusable input

    all_results = []
    total_warnings = 0
    total_info = 0

    for tool in tools:
        issues = lint_tool(tool)
        for i in issues:
            i["fix"] = fix_for(i, tool)
        warnings = [i for i in issues if i["severity"] == SEVERITY_WARNING]
        infos = [i for i in issues if i["severity"] == SEVERITY_INFO]
        total_warnings += len(warnings)
        total_info += len(infos)
        all_results.append({
            "tool": tool.get("name", "<unnamed>"),
            "issues": issues,
            "counts": {"warnings": len(warnings), "info": len(infos)},
        })

    clean = total_warnings == 0 and (not args.strict or total_info == 0)
    output = {
        "tools_checked": len(tools),
        "total_warnings": total_warnings,
        "total_info": total_info,
        "clean": clean,
        "results": all_results,
    }

    if args.json:
        json.dump(output, sys.stdout, indent=2)
        print()
    else:
        for result in all_results:
            print(f"\n{result['tool']}")
            if not result["issues"]:
                print("  No design smells found.")
            for issue in result["issues"]:
                prefix = {"warning": "W", "info": "I"}.get(issue["severity"], "?")
                print(f"  {prefix} [{issue['rule']}] {issue['message']}")
                print(f"      fix: {issue['fix']}")
        print(f"\n{'=' * 60}")
        print(f"Tools read: {len(tools)}  Warnings: {total_warnings}  Info: {total_info}")
        print("(heuristics: name, description and schema based; review intent, not hard rules)")
        if clean:
            print(f"PASS {len(tools)} tools, no interaction smells")
        else:
            print(f"FIX {total_warnings} warnings, {total_info} info across {len(tools)} tools")

    # Warnings drive the exit code; --strict also fails on info.
    failed = total_warnings > 0 or (args.strict and total_info > 0)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
