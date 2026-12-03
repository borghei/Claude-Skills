#!/usr/bin/env python3
"""Decompose a capabilities JSON into a candidate ticket list with sizing checks.

Reads a JSON description of a PRD (see assets/sample_prd.json):
  {"epic_name": "...", "ship_target": "YYYY-MM-DD", "team": {"backend": 2},
   "user_capabilities": [{"id": "C-001", "story": "As a user, I can ...",
      "components_touched": ["backend", "frontend"], "estimated_days": 4,
      "feature_flag_required": true, "cross_team_dependencies": [],
      "telemetry_events_added": 2, "docs_required": true, "tests_required": true}],
   "technical_notes": [{"id": "T-001", "description": "...", "estimated_days": 1,
      "type": "scaffolding"}]}

It does not parse PRD prose and invents no estimates: effort is the `estimated_days` you
enter, split evenly across `components_touched`. Per-ticket bands follow the sizing table in
SKILL.md (heuristic): over 3 days is size L, over 5 is XL and must be split. Telemetry, docs
and flag tickets are added at 0.5 day each (a planning placeholder, shown as such).

Usage:
  python3 prd_to_tickets_decomposer.py --input prd.json
  python3 prd_to_tickets_decomposer.py prd.json --format json

Exit codes: 0 = no findings, 1 = at least one finding (oversized ticket, missing estimate,
tests not declared, cross-team dependency, ...), 2 = input missing, unreadable or not a PRD
with a non-empty "user_capabilities" list. Standard library only; no network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PLACEHOLDER_DAYS = 0.5
L_DAYS, XL_DAYS = 3, 5


def num(value: Any, where: str) -> float | None:
    """Return a number, None when absent; raise ValueError when present but not numeric."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where} must be a number, got {value!r}")
    return float(value)


def finding(ticket: str, rule: str, message: str, fix: str) -> dict[str, str]:
    return {"ticket": ticket, "rule": rule, "message": message, "fix": fix}


def decompose(prd: dict[str, Any]) -> dict[str, Any]:
    tickets: list[dict[str, Any]] = []
    findings: list[dict[str, str]] = []
    seen: set[str] = set()
    for n, t in enumerate(prd.get("technical_notes") or [], 1):
        if not isinstance(t, dict):
            raise ValueError(f"technical_notes[{n - 1}] must be an object")
        tid = str(t.get("id") or f"T-{n:03d}")
        days = num(t.get("estimated_days"), f"{tid}.estimated_days")
        tickets.append({"id": tid, "parent": "", "title": str(t.get("description", ""))[:80],
                        "component": "infra", "type": str(t.get("type", "scaffolding")),
                        "estimated_days": days, "flags": []})
        if days is None:
            findings.append(finding(tid, "no-estimate", f"technical note {tid} has no estimated_days",
                                    f'add "estimated_days" to {tid}'))
    caps = prd["user_capabilities"]
    for n, cap in enumerate(caps, 1):
        if not isinstance(cap, dict):
            raise ValueError(f"user_capabilities[{n - 1}] must be an object")
        cid = str(cap.get("id") or f"C-{n:03d}")
        if cid in seen:
            findings.append(finding(cid, "duplicate-id", f"capability id {cid} is used twice",
                                    "give each capability a unique id"))
        seen.add(cid)
        story = str(cap.get("story") or "").strip()
        comps = [str(c) for c in (cap.get("components_touched") or [])]
        days = num(cap.get("estimated_days"), f"{cid}.estimated_days")
        if not story:
            findings.append(finding(cid, "no-story", f"{cid} has no story text",
                                    f'add "story": "As a <user>, I can <behaviour>" to {cid}'))
        if not comps:
            findings.append(finding(cid, "no-components", f"{cid} lists no components_touched, so no tickets can be cut",
                                    f'add "components_touched": ["backend", "frontend"] (the layers {cid} crosses)'))
        if days is None:
            findings.append(finding(cid, "no-estimate", f"{cid} has no estimated_days",
                                    f'add "estimated_days" to {cid}; nothing is assumed'))
        share = days / len(comps) if (days is not None and comps) else None
        for i, comp in enumerate(comps, 1):
            tid = f"{cid}-{i:02d}-{comp[:3]}"
            flags = []
            if share is not None and share > XL_DAYS:
                flags.append(f"size:XL, {share:.1f} days")
                findings.append(finding(tid, "size-xl", f"{tid} is {share:.1f} days (limit {XL_DAYS})",
                                        f"split {cid} into thinner behaviours of at most {L_DAYS} days each"))
            elif share is not None and share > L_DAYS:
                flags.append(f"size:L, {share:.1f} days")
                findings.append(finding(tid, "size-l", f"{tid} is {share:.1f} days (limit {L_DAYS})",
                                        f"cut {cid} to a narrower first slice, or split the {comp} work"))
            if not cap.get("tests_required"):
                flags.append("tests not declared")
                findings.append(finding(tid, "no-tests", f"{cid} does not set tests_required",
                                        f'set "tests_required": true on {cid} and include tests in {tid}'))
            tickets.append({"id": tid, "parent": cid, "title": f"[{comp}] {story[:60]}", "component": comp,
                            "type": "story", "estimated_days": None if share is None else round(share, 1),
                            "flags": flags})
        extras = []
        ev = cap.get("telemetry_events_added") or 0
        if isinstance(ev, (int, float)) and ev > 0:
            extras.append(("tel", "telemetry", "telemetry", f"[telemetry] {int(ev)} events for {story[:40]}"))
        if cap.get("docs_required"):
            extras.append(("doc", "docs", "docs", f"[docs] User-facing docs for {story[:40]}"))
        if cap.get("feature_flag_required"):
            extras.append(("flag", "rollout", "rollout", f"[flag] Enable flag for {story[:40]}"))
        for k, (suffix, comp, typ, title) in enumerate(extras, len(comps) + 1):
            tickets.append({"id": f"{cid}-{k:02d}-{suffix}", "parent": cid, "title": title,
                            "component": comp, "type": typ, "estimated_days": PLACEHOLDER_DAYS,
                            "flags": ["0.5 day placeholder"]})
        for d in cap.get("cross_team_dependencies") or []:
            findings.append(finding(cid, "cross-team", f"{cid} depends on '{d}'",
                                    f"open a coordination ticket with '{d}' before sprint start"))
    order = {"scaffolding": 0, "story": 1, "telemetry": 2, "docs": 3, "rollout": 4}
    seq = sorted(tickets, key=lambda t: order.get(t["type"], 0 if t["parent"] == "" else 1))
    sequence = [{"step": i, "ticket": t["id"], "type": t["type"]} for i, t in enumerate(seq, 1)]
    est = [t["estimated_days"] for t in tickets if t["estimated_days"] is not None]
    return {"epic_name": prd.get("epic_name", ""), "ship_target": prd.get("ship_target", ""),
            "team": prd.get("team", {}),
            "read": {"capabilities": len(caps), "technical_notes": len(prd.get("technical_notes") or [])},
            "summary": {"total_tickets": len(tickets), "total_estimated_days": round(sum(est), 1),
                        "tickets_without_estimate": len(tickets) - len(est)},
            "tickets": tickets, "sequence": sequence, "findings": findings}


def render_text(rep: dict[str, Any], md: bool) -> str:
    s, r = rep["summary"], rep["read"]
    lines = [("# Ticket decomposition: " if md else "Ticket decomposition: ") + (rep["epic_name"] or "(unnamed)"),
             f"Read {r['capabilities']} capabilities and {r['technical_notes']} technical notes; "
             f"{s['total_tickets']} tickets, {s['total_estimated_days']} estimated days "
             f"({s['tickets_without_estimate']} without an estimate)"]
    for t in rep["tickets"]:
        d = "?" if t["estimated_days"] is None else t["estimated_days"]
        lines.append(f"  {t['id']:<14} {t['type']:<10} {d:>4}d  {t['title']}"
                     + (f"  [{'; '.join(t['flags'])}]" if t["flags"] else ""))
    lines.append("Build order: " + ", ".join(x["ticket"] for x in rep["sequence"]))
    for f in rep["findings"]:
        lines.append(f"  FINDING {f['ticket']} ({f['rule']}): {f['message']}\n          fix: {f['fix']}")
    n = len(rep["findings"])
    lines.append(f"FIX {n} findings" if n else f"PASS: {s['total_tickets']} tickets, no findings")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Decompose a capabilities JSON into tickets")
    p.add_argument("input_pos", nargs="?", help="PRD JSON")
    p.add_argument("--input", help="PRD JSON")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    a = p.parse_args()
    src = a.input or a.input_pos
    if not src:
        print("error: give a PRD JSON file (positional or --input)", file=sys.stderr)
        return 2
    try:
        prd = json.loads(Path(src).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: cannot read {src}: {e}", file=sys.stderr)
        return 2
    caps = prd.get("user_capabilities") if isinstance(prd, dict) else None
    if not isinstance(caps, list) or not caps:
        print(f"error: {src} needs an object with a non-empty 'user_capabilities' list", file=sys.stderr)
        return 2
    try:
        rep = decompose(prd)
    except ValueError as e:
        print(f"error: {src}: {e}", file=sys.stderr)
        return 2
    fmt = "json" if a.json else a.format
    out = json.dumps(rep, indent=2) if fmt == "json" else render_text(rep, fmt == "markdown")
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
    else:
        print(out)
    return 1 if rep["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
