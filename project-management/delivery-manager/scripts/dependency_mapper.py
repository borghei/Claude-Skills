#!/usr/bin/env python3
"""Dependency Mapper - Map and analyze cross-team/cross-service dependencies.

Reads dependency edges ({"from": dependent, "to": dependency}) and reports the delivery
order, circular dependencies, bottlenecks and high-risk or unowned dependencies. Every
finding quotes the edge from the input and gives a concrete fix.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python dependency_mapper.py deps.json
    python dependency_mapper.py --deps deps.json --format json
    python dependency_mapper.py --example
"""

import argparse
import json
import sys
from collections import defaultdict

RISKS = ("High", "Medium", "Low")
UNOWNED = ("", "unassigned", "tbd", "none", "unknown")


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_data(path: str) -> dict:
    """Load dependency data from a JSON file ('-' reads stdin)."""
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a 'dependencies' list")
    deps = data.get("dependencies")
    if not isinstance(deps, list) or not deps:
        raise InputError("no 'dependencies' list in the file; nothing to map (run with --example to see the shape)")
    if not all(isinstance(x, dict) for x in deps):
        raise InputError("'dependencies' must be a list of objects with 'from' and 'to'")
    return data


def build_graph(dependencies: list) -> tuple:
    """Build adjacency list and reverse adjacency list from dependencies."""
    graph = defaultdict(list)
    reverse_graph = defaultdict(list)
    all_nodes = set()

    for dep in dependencies:
        source = dep.get("from")
        target = dep.get("to")
        if isinstance(source, str) and isinstance(target, str) and source.strip() and target.strip():
            graph[source].append({
                "target": target,
                "type": dep.get("type", "depends_on"),
                "risk": dep.get("risk"),
                "description": dep.get("description", ""),
                "owner": dep.get("owner"),
            })
            reverse_graph[target].append(source)
            all_nodes.add(source)
            all_nodes.add(target)

    return graph, reverse_graph, all_nodes


def find_cycles(graph: dict, all_nodes: set) -> list:
    """Detect circular dependencies using DFS."""
    cycles = []
    visited = set()
    rec_stack = set()
    path = []

    def dfs(node):
        visited.add(node)
        rec_stack.add(node)
        path.append(node)

        for edge in graph.get(node, []):
            neighbor = edge["target"]
            if neighbor not in visited:
                dfs(neighbor)
            elif neighbor in rec_stack:
                # Found a cycle
                cycle_start = path.index(neighbor)
                cycle = path[cycle_start:] + [neighbor]
                cycles.append(cycle)

        path.pop()
        rec_stack.discard(node)

    for node in all_nodes:
        if node not in visited:
            dfs(node)

    return cycles


def topological_sort(graph: dict, all_nodes: set) -> list:
    """Topological sort (Kahn's algorithm). Returns empty if cycle exists."""
    in_degree = defaultdict(int)
    for node in all_nodes:
        if node not in in_degree:
            in_degree[node] = 0
    for node in graph:
        for edge in graph[node]:
            in_degree[edge["target"]] += 1

    queue = [n for n in all_nodes if in_degree[n] == 0]
    result = []

    while queue:
        queue.sort()  # Deterministic ordering
        node = queue.pop(0)
        result.append(node)
        for edge in graph.get(node, []):
            target = edge["target"]
            in_degree[target] -= 1
            if in_degree[target] == 0:
                queue.append(target)

    # Edges point from dependent to dependency ("A depends_on B"), so Kahn's order lists
    # dependents first; reverse it so every dependency is delivered before what needs it.
    return result[::-1] if len(result) == len(all_nodes) else []


def is_unowned(owner) -> bool:
    return not isinstance(owner, str) or owner.strip().lower() in UNOWNED


def analyze_dependencies(data: dict, bottleneck_fan_in: int = 3) -> dict:
    """Analyze dependencies and produce the report."""
    project = data.get("project") or "(unnamed project)"
    dependencies = data["dependencies"]

    graph, reverse_graph, all_nodes = build_graph(dependencies)
    skipped = [i for i, dep in enumerate(dependencies, 1)
               if not (isinstance(dep.get("from"), str) and isinstance(dep.get("to"), str)
                       and dep["from"].strip() and dep["to"].strip())]
    if not all_nodes:
        raise InputError("no dependency has both a 'from' and a 'to' name")

    findings = []
    for i in skipped:
        findings.append({
            "rule": "edge needs both 'from' and 'to'",
            "input": f"dependencies[{i}] = {json.dumps(dependencies[i - 1])}",
            "fix": 'Rewrite it as {"from": "<dependent>", "to": "<what it needs first>"}.',
        })

    node_metrics = {}
    for node in sorted(all_nodes):
        fan_out = len(graph.get(node, []))
        fan_in = len(set(reverse_graph.get(node, [])))
        node_metrics[node] = {
            "fan_out": fan_out,
            "fan_in": fan_in,
            "is_bottleneck": fan_in >= bottleneck_fan_in,
            "is_hub": fan_out >= bottleneck_fan_in,
        }

    # Cycles (self-dependencies included)
    cycles = []
    seen_cycles = set()
    for c in find_cycles(graph, all_nodes):
        key = frozenset(c)
        if key not in seen_cycles:
            seen_cycles.add(key)
            cycles.append(c)
    for c in cycles:
        findings.append({
            "rule": "circular dependency: none of these can be delivered first",
            "input": " -> ".join(c),
            "fix": (f"'{c[0]}' depends on itself: delete that edge or correct the name of the component it really needs." if len(c) == 2 else f"Cut the edge '{c[-2]} -> {c[-1]}': extract what '{c[-1]}' gives '{c[-2]}' into a shared contract or interface that ships first, or merge the two into one delivery."),
        })
    execution_order = [] if cycles else topological_sort(graph, all_nodes)

    # Duplicate edges
    seen = {}
    for i, dep in enumerate(dependencies, 1):
        if i in skipped:
            continue
        k = (dep["from"], dep["to"])
        if k in seen:
            findings.append({
                "rule": "duplicate edge",
                "input": f"dependencies[{i}] repeats dependencies[{seen[k]}]: {dep['from']} -> {dep['to']}",
                "fix": f"Delete dependencies[{i}] or merge its description into dependencies[{seen[k]}].",
            })
        else:
            seen[k] = i

    # Risk rating and ownership, per edge
    risk_counts = {"High": 0, "Medium": 0, "Low": 0, "Not rated": 0}
    high_risk_deps = []
    for i, dep in enumerate(dependencies, 1):
        if i in skipped:
            continue
        edge = f"{dep['from']} -> {dep['to']}"
        risk = dep.get("risk")
        if risk in RISKS:
            risk_counts[risk] += 1
        else:
            risk_counts["Not rated"] += 1
            findings.append({
                "rule": "every dependency needs a risk of High, Medium or Low (no default is assumed)",
                "input": f"{edge}: risk = {json.dumps(risk)}",
                "fix": f'Set "risk" on this edge to High, Medium or Low.',
            })
        if risk == "High":
            high_risk_deps.append({"from": dep["from"], "to": dep["to"],
                                   "description": dep.get("description", ""), "owner": dep.get("owner")})
        if risk == "High" and is_unowned(dep.get("owner")):
            findings.append({
                "rule": "a High-risk dependency needs a named owner",
                "input": f"{edge}: risk High, owner = {json.dumps(dep.get('owner'))}",
                "fix": f'Set "owner" on {edge} to the person who answers for it, before the first delivery date.',
            })

    # Bottlenecks (internal heuristic: fan-in of 3 or more)
    bottlenecks = []
    for node, m in node_metrics.items():
        if m["is_bottleneck"]:
            dependents = sorted(set(reverse_graph[node]))
            bottlenecks.append({"node": node, "fan_in": m["fan_in"], "fan_out": m["fan_out"], "dependents": dependents})
            findings.append({
                "rule": f"bottleneck (internal heuristic): {m['fan_in']} components wait on it, threshold {bottleneck_fan_in}",
                "input": f"{node} is needed by {', '.join(dependents)}",
                "fix": f"Deliver '{node}' first, give it one dated exit criterion, and let {dependents[0]} and the others start against a stub until it lands.",
            })

    next_actions = [f["fix"] for f in findings[:3]]
    if findings:
        verdict = f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    else:
        verdict = "PASS: no cycles, no bottlenecks, every dependency rated, every High-risk dependency owned"
    return {
        "verdict": verdict,
        "project": project,
        "read": {"edges": len(dependencies), "edges_used": len(dependencies) - len(skipped),
                 "edges_skipped": len(skipped), "components": len(all_nodes)},
        "risk_distribution": risk_counts,
        "execution_order": execution_order,
        "execution_order_note": ("unavailable: circular dependencies" if cycles else "each dependency before what needs it"),
        "cycles": [" -> ".join(c) for c in cycles],
        "bottlenecks": bottlenecks,
        "high_risk_dependencies": high_risk_deps,
        "node_metrics": node_metrics,
        "findings": findings,
        "next_actions": next_actions,
    }


def print_report(result: dict) -> None:
    """Print human-readable dependency report."""
    r = result["read"]
    print(f"Dependency Map: {result['project']}")
    print(f"Read: {r['edges_used']} of {r['edges']} edges, {r['components']} components")
    print("=" * 60)
    rd = result["risk_distribution"]
    print(f"Risk: High={rd['High']}, Medium={rd['Medium']}, Low={rd['Low']}, Not rated={rd['Not rated']}")
    if result["execution_order"]:
        print("\nDelivery order (each dependency before what needs it):")
        for i, node in enumerate(result["execution_order"], 1):
            m = result["node_metrics"][node]
            flag = "  [BOTTLENECK]" if m["is_bottleneck"] else ""
            print(f"  {i}. {node}  (needed by {m['fan_in']}, needs {m['fan_out']}){flag}")
    else:
        print(f"\nDelivery order: {result['execution_order_note']}")
    if result["findings"]:
        print("\nFindings:")
        for i, f in enumerate(result["findings"], 1):
            print(f"  {i}. {f['input']}")
            print(f"     Rule: {f['rule']}")
            print(f"     Fix:  {f['fix']}")
        print("\nNext actions (ranked):")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    """Print example dependency data JSON."""
    example = {
        "project": "Platform Migration",
        "dependencies": [
            {"from": "Auth Service", "to": "User Database", "type": "depends_on", "risk": "High", "owner": "Alice", "description": "Auth requires user DB schema migration first"},
            {"from": "API Gateway", "to": "Auth Service", "type": "depends_on", "risk": "Medium", "owner": "Bob", "description": "Gateway needs auth endpoints available"},
            {"from": "Web App", "to": "API Gateway", "type": "depends_on", "risk": "Low", "owner": "Carol", "description": "Frontend depends on gateway routes"},
            {"from": "Mobile App", "to": "API Gateway", "type": "depends_on", "risk": "Low", "owner": "Dave", "description": "Mobile depends on gateway routes"},
            {"from": "Analytics", "to": "User Database", "type": "depends_on", "risk": "Medium", "owner": "Unassigned", "description": "Analytics reads from user DB"},
            {"from": "Analytics", "to": "API Gateway", "type": "depends_on", "risk": "High", "owner": "Unassigned", "description": "Analytics collects API usage data"},
        ],
    }
    print(json.dumps(example, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Map and analyze cross-team/cross-service dependencies. "
                    "Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="Dependencies JSON file ('-' for stdin); same as --deps")
    parser.add_argument("--deps", "--input", dest="deps", help="Dependencies JSON file")
    parser.add_argument("--bottleneck-fan-in", type=int, default=3,
                        help="Components waiting on one node before it is flagged (internal heuristic, default 3)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--example", action="store_true", help="Print the input shape (not analysed) and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    path = args.deps or args.input
    if not path:
        print("error: give a dependencies JSON file (use --example to see the shape)", file=sys.stderr)
        return 2
    if args.bottleneck_fan_in < 2:
        print("error: --bottleneck-fan-in must be at least 2", file=sys.stderr)
        return 2

    result = analyze_dependencies(load_data(path), args.bottleneck_fan_in)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
