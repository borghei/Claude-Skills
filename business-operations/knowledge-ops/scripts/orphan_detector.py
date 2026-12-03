#!/usr/bin/env python3
"""Detect orphan pages, dead links, and hub pages in a knowledge base link graph.

Usage:
    python3 orphan_detector.py kb.json [--hub-threshold 3] [--format text|json]

Input JSON shape:
    {"docs": [{"path": "...", "title": "...", "tier": "core",
               "views_90d": 320, "links_to": ["other/path.md"]}]}

Exit codes: 0 no orphans or dead links, 1 findings, 2 unusable input.
The 50-view line between "findability bug" and "bookmark-only" is an internal
heuristic; tune it with --high-traffic.
"""

import argparse
import difflib
import json
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

LOW_TRAFFIC = 1


class InputError(ValueError):
    """Unusable input (exit 2)."""


def build_graph(docs: List[Dict[str, Any]]) -> Dict[str, Any]:
    known: Set[str] = {str(d.get("path", "")) for d in docs if d.get("path")}
    outbound: Dict[str, List[str]] = {}
    inbound: Dict[str, List[str]] = defaultdict(list)
    dead: List[Dict[str, str]] = []

    for doc in docs:
        path = str(doc.get("path", ""))
        if not path:
            continue
        targets = doc.get("links_to") or []
        if not isinstance(targets, list):
            raise InputError(f"{path}: 'links_to' must be an array of paths")
        outbound[path] = [str(t) for t in targets]
        for target in outbound[path]:
            if target == path:
                continue
            if target in known:
                inbound[target].append(path)
            else:
                close = difflib.get_close_matches(target, sorted(known), n=1, cutoff=0.6)
                dead.append({"from": path, "to": target,
                             "fix": (f"Repoint to {close[0]!r}, or remove the link"
                                     if close else "Remove the link or restore the target page")})
    return {"known": known, "outbound": outbound, "inbound": dict(inbound), "dead": dead}


def triage_orphan(views: Optional[int], high: int) -> Dict[str, str]:
    if views is None:
        return {"diagnosis": "traffic unknown", "priority": "medium",
                "action": "export views_90d for this page before deciding; link it from a hub or delete it"}
    if views >= high:
        return {"diagnosis": "findability bug", "priority": "high",
                "action": "link from the correct hub now; people rely on a page the IA hides"}
    if views >= LOW_TRAFFIC:
        return {"diagnosis": "bookmark-only survivor", "priority": "medium",
                "action": "fold into a parent page, or link it from a hub"}
    return {"diagnosis": "dead weight", "priority": "low",
            "action": "delete; version history already preserves it"}


def analyse(docs: List[Dict[str, Any]], hub_threshold: int, high: int) -> Dict[str, Any]:
    if not docs:
        raise InputError("inventory contains no documents")
    for i, d in enumerate(docs):
        if not isinstance(d, dict):
            raise InputError(f"docs[{i}] must be an object, got {type(d).__name__}")
    if not any("links_to" in d for d in docs):
        raise InputError("no document has a 'links_to' field; the link graph cannot be built")
    graph = build_graph(docs)
    by_path = {str(d.get("path", "")): d for d in docs if d.get("path")}
    if not by_path:
        raise InputError("no document has a 'path'")
    skipped = len(docs) - len(by_path)

    orphans: List[Dict[str, Any]] = []
    hubs: List[Dict[str, Any]] = []
    leaves: List[str] = []
    no_links_field = sum(1 for d in by_path.values() if "links_to" not in d)

    for path, doc in sorted(by_path.items()):
        tier = str(doc.get("tier", "") or "reference").lower()
        views_raw = doc.get("views_90d")
        views = None if views_raw is None else int(views_raw)
        if views is not None and views < 0:
            raise InputError(f"{path}: views_90d must be >= 0, got {views}")
        if tier not in ("critical", "core", "reference", "archive"):
            raise InputError(f"{path}: unknown tier {tier!r}; use critical|core|reference|archive")
        in_count = len(graph["inbound"].get(path, []))
        out_count = len(graph["outbound"].get(path, []))
        if in_count == 0 and tier != "archive":
            entry = {"path": path, "title": doc.get("title", ""), "tier": tier,
                     "views_90d": views, "outbound_links": out_count}
            entry.update(triage_orphan(views, high))
            orphans.append(entry)
        if in_count >= hub_threshold:
            hubs.append({"path": path, "title": doc.get("title", ""), "tier": tier,
                         "inbound_links": in_count, "views_90d": views,
                         "note": "protect: assign a named owner and the Critical SLA"})
        if out_count == 0 and tier != "archive":
            leaves.append(path)

    orphans.sort(key=lambda o: ({"high": 0, "medium": 1, "low": 2}[o["priority"]],
                                -(o["views_90d"] or 0), o["path"]))
    hubs.sort(key=lambda h: (-h["inbound_links"], h["path"]))
    delete_candidates = [o["path"] for o in orphans if o["priority"] == "low"]
    connectivity = round(100.0 * sum(1 for p in by_path if graph["inbound"].get(p)) / len(by_path), 1)

    actions: List[str] = []
    if graph["dead"]:
        d = graph["dead"][0]
        actions.append(f"Fix {len(graph['dead'])} dead link(s), starting with {d['from']} -> {d['to']}: {d['fix']}")
    high_o = [o for o in orphans if o["priority"] == "high"]
    if high_o:
        actions.append(f"Link {len(high_o)} high-traffic orphan(s) from a hub, e.g. {high_o[0]['path']}")
    if delete_candidates:
        actions.append(f"Delete {len(delete_candidates)} zero-traffic orphan(s)")
    findings = len(orphans) + len(graph["dead"])
    return {
        "docs_read": len(by_path),
        "docs_skipped_no_path": skipped,
        "docs_without_links_field": no_links_field,
        "total_links": sum(len(v) for v in graph["outbound"].values()),
        "connectivity_pct": connectivity,
        "orphan_count": len(orphans),
        "dead_link_count": len(graph["dead"]),
        "hub_count": len(hubs),
        "leaf_count": len(leaves),
        "orphans": orphans,
        "dead_links": sorted(graph["dead"], key=lambda d: (d["from"], d["to"])),
        "hubs": hubs,
        "leaf_pages": sorted(leaves),
        "delete_candidates": delete_candidates,
        "delete_candidate_pct": round(100.0 * len(delete_candidates) / len(by_path), 1),
        "next_actions": actions[:3],
        "verdict": "PASS" if not findings else
                   f"FIX {findings} issues ({len(orphans)} orphans, {len(graph['dead'])} dead links)",
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return
    print("Link graph analysis")
    print(f"  read {result['docs_read']} docs, {result['total_links']} links, "
          f"connectivity {result['connectivity_pct']}%"
          + (f"; {result['docs_without_links_field']} docs had no links_to field (counted as no outbound links)"
             if result["docs_without_links_field"] else "")
          + (f"; {result['docs_skipped_no_path']} skipped (no path)" if result["docs_skipped_no_path"] else ""))
    print(f"  orphans={result['orphan_count']}  dead_links={result['dead_link_count']}  "
          f"hubs={result['hub_count']}  leaf_pages={result['leaf_count']}")
    if result["dead_links"]:
        print("\nDead links:")
        for l in result["dead_links"]:
            print(f"  {l['from']} -> {l['to']} (target does not exist)\n    fix: {l['fix']}")
    if result["orphans"]:
        print("\nOrphans (nothing links to these):")
        for o in result["orphans"]:
            v = o["views_90d"] if o["views_90d"] is not None else "unknown"
            print(f"  [{o['priority'].upper()}] {o['path']} ({o['tier']}, {v} views)")
            print(f"    {o['diagnosis']}; fix: {o['action']}")
    if result["hubs"]:
        print("\nHub pages:")
        for h in result["hubs"]:
            print(f"  {h['inbound_links']} inbound  {h['path']} - {h['note']}")
    print(f"\nDeletion candidates: {len(result['delete_candidates'])} pages "
          f"({result['delete_candidate_pct']}% of the KB)")
    for p in result["delete_candidates"]:
        print(f"  {p}")
    if result["next_actions"]:
        print("\nNext actions:")
        for n, a in enumerate(result["next_actions"], 1):
            print(f"  {n}. {a}")
    print(f"\n{result['verdict']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Detect orphan pages, dead links, and hubs in a knowledge base. "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON inventory (same as --input)")
    parser.add_argument("--input", help="JSON inventory with a 'docs' array including 'links_to'")
    parser.add_argument("--hub-threshold", type=int, default=3,
                        help="Inbound-link count at which a page counts as a hub (default: 3)")
    parser.add_argument("--high-traffic", type=int, default=50,
                        help="90-day views at which an orphan is a findability bug (default: 50, heuristic)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    src = args.input or args.input_pos

    try:
        if not src:
            raise InputError("an input inventory is required (positional or --input)")
        try:
            with open(src, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
        except FileNotFoundError:
            raise InputError(f"input file not found: {src}")
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
            raise InputError(f"{src} is not valid JSON ({exc})")
        if not isinstance(payload, dict) or not isinstance(payload.get("docs"), list):
            raise InputError("input JSON must be an object with a 'docs' array")
        try:
            result = analyse(payload["docs"], args.hub_threshold, args.high_traffic)
        except (TypeError, ValueError) as exc:
            if isinstance(exc, InputError):
                raise
            raise InputError(f"bad field value in inventory: {exc}")
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    output(result, fmt)
    sys.exit(0 if result["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
