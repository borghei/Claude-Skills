#!/usr/bin/env python3
"""Compare roadmap demand against effective capacity and find the cut line per discipline.

Inflates estimates by confidence band, reserves a buffer for unplanned work and
fills each discipline's capacity in strict priority order: the first item that
does not fit, and everything of lower priority in that discipline, is below the
cut line.

Usage:
    python3 commitment_gap.py --input assets/sample_commitments.json
    python3 commitment_gap.py assets/flawed_commitments.json --buffer-pct 25 --format json

Exit codes: 0 plan fits, 1 findings (overload, committed work below the line, missing data),
2 unusable input.
"""

import argparse
import json
from typing import Any, Dict, List, Optional

from planning_io import InputError, load_json_object, need, need_list, number, run, verdict

# Internal heuristics: multipliers applied to raw estimates by confidence. Recalibrate against
# your own actual/estimate history after two quarters.
CONFIDENCE_INFLATION: Dict[str, float] = {"high": 1.15, "medium": 1.40, "low": 1.90}
# Heuristic default for the unplanned-work reserve; set it from trailing actuals.
DEFAULT_BUFFER_PCT = 20.0
RED_RATIO = 1.10
AMBER_RATIO = 1.00


def read_commitment(raw: Dict[str, Any], i: int) -> Dict[str, Any]:
    """Validate one commitment; missing confidence or priority is kept as None and flagged."""
    where = f"commitments[{i}]"
    name = need(raw, "name", where)
    if not isinstance(name, str) or not name.strip():
        raise InputError(f"{where}: 'name' must be a non-empty string")
    where = f"{where} '{name}'"
    discipline = need(raw, "discipline", where)
    if not isinstance(discipline, str) or not discipline.strip():
        raise InputError(f"{where}: 'discipline' must be a non-empty string")
    conf = raw.get("confidence")
    if conf is not None and (not isinstance(conf, str) or conf.lower() not in CONFIDENCE_INFLATION):
        raise InputError(f"{where}: confidence {json.dumps(conf)} not one of {', '.join(CONFIDENCE_INFLATION)}")
    prio = raw.get("priority")
    return {
        "name": name, "discipline": discipline,
        "estimate_hours": number(need(raw, "estimate_hours", where), f"{where} estimate_hours", 0, low_open=True),
        "confidence": conf.lower() if conf else None,
        "priority": int(number(prio, f"{where} priority", 1)) if prio is not None else None,
        "committed": bool(raw.get("committed", False)),
    }


def analyse(data: Dict[str, Any], buffer_arg: Optional[float]) -> Dict[str, Any]:
    """Fill capacity in priority order and report the gap and fixes per discipline."""
    cap_raw = need(data, "capacity", "input")
    if not isinstance(cap_raw, dict) or not cap_raw:
        raise InputError("'capacity' must be an object of {discipline: effective_hours}")
    capacity = {d: number(h, f"capacity.{d}", 0) for d, h in cap_raw.items()}
    items = [read_commitment(r, i) for i, r in enumerate(need_list(data, "commitments"))]

    if buffer_arg is not None:
        buffer_pct, buffer_src = buffer_arg, "--buffer-pct"
    elif "buffer_pct" in data:
        buffer_pct, buffer_src = number(data["buffer_pct"], "buffer_pct", 0, 99), "input file"
    else:
        buffer_pct, buffer_src = DEFAULT_BUFFER_PCT, "default heuristic, set it from trailing unplanned hours"

    available = {d: h * (1 - buffer_pct / 100.0) for d, h in capacity.items()}
    for it in items:
        # Unknown confidence is treated as the worst band and flagged below.
        it["adjusted"] = it["estimate_hours"] * CONFIDENCE_INFLATION[it["confidence"] or "low"]

    ordered = sorted(items, key=lambda c: (c["priority"] if c["priority"] is not None else 10**6, -c["adjusted"]))
    remaining = dict(available)
    cut: Dict[str, bool] = {}
    scheduled: List[Dict[str, Any]] = []
    for it in ordered:
        d = it["discipline"]
        if d not in remaining:
            verdict_ = "no-capacity-pool"
        elif cut.get(d):
            verdict_ = "below-cut-line"
        elif it["adjusted"] <= remaining[d]:
            remaining[d] -= it["adjusted"]
            verdict_ = "fits"
        else:
            cut[d] = True
            verdict_ = "below-cut-line"
        scheduled.append({**it, "verdict": verdict_, "fits": verdict_ == "fits"})

    by_discipline: Dict[str, Dict[str, Any]] = {}
    for d, cap in capacity.items():
        demand = sum(s["adjusted"] for s in scheduled if s["discipline"] == d)
        avail = available[d]
        ratio = demand / avail if avail else (float("inf") if demand else 0.0)
        status = "RED" if ratio >= RED_RATIO else "AMBER" if ratio >= AMBER_RATIO else "GREEN"
        by_discipline[d] = {
            "effective_hours": round(cap, 1), "available_after_buffer": round(avail, 1),
            "adjusted_demand": round(demand, 1), "gap_hours": round(avail - demand, 1),
            "load_ratio": round(ratio, 3) if ratio != float("inf") else None, "status": status,
        }

    findings: List[Dict[str, str]] = []
    for d, b in sorted(by_discipline.items()):
        below = [s for s in scheduled if s["discipline"] == d and not s["fits"]]
        load = "no capacity" if b["load_ratio"] is None else f"{b['load_ratio']:.0%}"
        if b["status"] in ("RED", "AMBER"):
            names = ", ".join(f"'{s['name']}' ({s['adjusted']:.0f}h)" for s in below)
            findings.append({
                "rule": f"overload-{b['status'].lower()}",
                "quote": f"{d}: demand {b['adjusted_demand']:.0f}h vs {b['available_after_buffer']:.0f}h available ({load})",
                "threshold": f"{'110%' if b['status'] == 'RED' else '100%'} of capacity after the {buffer_pct:.0f}% buffer (internal heuristic)",
                "fix": f"Move below the line: {names}. That frees {sum(s['adjusted'] for s in below):.0f}h."
                       if below else f"Cut {abs(b['gap_hours']):.0f}h from {d} or add capacity.",
            })
    for s in scheduled:
        if s["committed"] and not s["fits"]:
            findings.append({
                "rule": "committed-below-cut-line",
                "quote": f"'{s['name']}' ({s['discipline']}, priority {s['priority']}): {s['adjusted']:.0f}h, committed",
                "threshold": "externally committed work that does not fit",
                "fix": f"Renegotiate '{s['name']}' now: de-scope it to fit or raise {s['discipline']} capacity by {s['adjusted']:.0f}h.",
            })
    for s in scheduled:
        if s["verdict"] == "no-capacity-pool":
            findings.append({
                "rule": "no-capacity-pool", "quote": f"'{s['name']}' needs discipline '{s['discipline']}'",
                "threshold": "every commitment needs a declared capacity pool",
                "fix": f"Add \"{s['discipline']}\": <effective hours> to capacity (capacity_model.py prints the pools) or fix the discipline name.",
            })
        if s["confidence"] is None:
            findings.append({
                "rule": "missing-confidence", "quote": f"'{s['name']}': no confidence band",
                "threshold": "estimates need a band; treated as low (1.90x) here",
                "fix": f"Set \"confidence\": \"high\", \"medium\" or \"low\" on '{s['name']}'.",
            })
        if s["priority"] is None:
            findings.append({
                "rule": "missing-priority", "quote": f"'{s['name']}': no priority",
                "threshold": "an unranked item is placed last",
                "fix": f"Set \"priority\": <1..n> on '{s['name']}' so the cut line reflects your intent.",
            })

    rank = {"committed-below-cut-line": 0, "overload-red": 1, "overload-amber": 2, "no-capacity-pool": 3}
    findings.sort(key=lambda f: rank.get(f["rule"], 9))
    return {
        "quarter": data.get("quarter", "unspecified"),
        "buffer_pct": buffer_pct, "buffer_source": buffer_src,
        "read": {"commitments": len(items), "disciplines": len(capacity)},
        "by_discipline": by_discipline, "commitments": [
            {k: (round(v, 1) if isinstance(v, float) else v) for k, v in s.items() if k != "fits"} for s in scheduled],
        "summary": {
            "total_adjusted_demand": round(sum(s["adjusted"] for s in scheduled), 1),
            "total_available": round(sum(available.values()), 1),
            "items_fitting": sum(s["fits"] for s in scheduled),
            "items_below_cut_line": sum(not s["fits"] for s in scheduled),
        },
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render_text(r: Dict[str, Any]) -> str:
    """Human-readable report ending in the verdict line."""
    out = [f"CAPACITY vs COMMITMENT: {r['quarter']}", "=" * 78,
           f"Read {r['read']['commitments']} commitments, {r['read']['disciplines']} capacity pools | "
           f"buffer {r['buffer_pct']:.0f}% ({r['buffer_source']})", "",
           f"{'Discipline':<16}{'Available':>11}{'Demand':>11}{'Gap':>10}{'Load':>8}  Status", "-" * 78]
    for d, b in sorted(r["by_discipline"].items()):
        load = "n/a" if b["load_ratio"] is None else f"{b['load_ratio']:.0%}"
        out.append(f"{d[:15]:<16}{b['available_after_buffer']:>11.0f}{b['adjusted_demand']:>11.0f}{b['gap_hours']:>10.0f}{load:>8}  {b['status']}")
    out += ["-" * 78, "", "COMMITMENTS BY PRIORITY (adjusted = raw x confidence multiplier)"]
    for s in r["commitments"]:
        flag = "*" if s["committed"] else " "
        prio = "-" if s["priority"] is None else s["priority"]
        out.append(f"  {prio!s:>3}{flag} {s['name'][:32]:<33}{s['discipline'][:11]:<12}{s['estimate_hours']:>6.0f}h -> "
                   f"{s['adjusted']:>6.0f}h  {s['verdict']}")
    out.append("\n  * = externally committed")
    if r["findings"]:
        out += ["", "FINDINGS"]
        for f in r["findings"]:
            out += [f"  [{f['rule']}] {f['quote']}", f"      rule: {f['threshold']}", f"      fix: {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", verdict(len(r["findings"]))]
    return "\n".join(out)


def main() -> int:
    """Parse arguments, run the gap analysis, print the report, return the exit code."""
    p = argparse.ArgumentParser(description="Compare roadmap commitments against effective capacity and find the cut line.")
    p.add_argument("path", nargs="?", help="commitments JSON file (positional form of --input)")
    p.add_argument("--input", help="commitments JSON file (see assets/sample_commitments.json)")
    p.add_argument("--buffer-pct", type=float, default=None,
                   help=f"percent of capacity reserved for unplanned work (overrides the file; default {DEFAULT_BUFFER_PCT:g})")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.path
    if not path:
        raise InputError("no input file; pass a commitments JSON path or --input")
    if a.buffer_pct is not None and not 0 <= a.buffer_pct < 100:
        raise InputError("--buffer-pct must be between 0 and 99")
    result = analyse(load_json_object(path), a.buffer_pct)
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    run(main)
