#!/usr/bin/env python3
"""Find handoffs, ping-pong loops and system switches in a process definition.

Each owner change adds a queue; each system change adds re-keying and error
risk. Reads the same process JSON as process_analyzer.py. Steps need id, owner,
process_time_min, wait_time_min and rework_rate. 'system' and 'automated' are
optional; when absent they are reported as not recorded and not scored.

Usage:
    python3 handoff_analyzer.py assets/sample_process.json
    python3 handoff_analyzer.py --input assets/sample_process.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import os
import sys
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (InputError, build_parser, finding, md_table, num, print_findings,  # noqa: E402
                    run, steps_of, text)

# Internal heuristics of this skill, not published benchmarks.
HANDOFF_DENSITY_ALERT = 0.5
HANDOFF_WAIT_ALERT_MIN = 240.0
HIGH_RISK_SCORE = 6
HANDOFF_WAIT_SHARE_ALERT = 0.6


def parse(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate steps and return normalised records."""
    out = []
    for s in steps_of(data):
        label = f"step '{s['id']}'"
        out.append({
            "id": s["id"], "owner": text(s, "owner", label),
            "system": s.get("system") if isinstance(s.get("system"), str) and s.get("system") else None,
            "automated": s.get("automated") if isinstance(s.get("automated"), bool) else None,
            "process_time_min": num(s, "process_time_min", label),
            "wait_time_min": num(s, "wait_time_min", label),
            "rework_rate": num(s, "rework_rate", label, hi=1.0, hi_exclusive=True),
            "rework_to": s.get("rework_to"),
        })
    return out


def build_handoffs(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One record per owner change, scored for delay and failure risk."""
    res = []
    for prev, cur in zip(steps, steps[1:]):
        if prev["owner"] == cur["owner"]:
            continue
        wait = cur["wait_time_min"]
        switch = bool(prev["system"] and cur["system"] and prev["system"] != cur["system"])
        manual = cur["automated"] is False
        score, reasons = 0, []
        if wait >= 60:
            score += 3 if wait >= HANDOFF_WAIT_ALERT_MIN else 2
            reasons.append(f"{wait:.0f} min queue on receipt")
        elif wait > 0:
            score += 1
        if switch:
            score += 2
            reasons.append(f"system change {prev['system']} -> {cur['system']}")
        if manual:
            score += 1
            reasons.append("manual transfer")
        if cur["rework_rate"] >= 0.10:
            score += 2
            reasons.append(f"{cur['rework_rate']:.0%} rework on the receiving step")
        res.append({
            "from_step": prev["id"], "to_step": cur["id"],
            "from_owner": prev["owner"], "to_owner": cur["owner"], "wait_min": wait,
            "system_switch": switch, "manual_transfer": manual,
            "risk_score": score,
            "risk_band": "HIGH" if score >= HIGH_RISK_SCORE else ("MEDIUM" if score >= 3 else "LOW"),
            "reasons": reasons,
        })
    return res


def find_ping_pong(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Owners the work leaves and later returns to."""
    visits: Dict[str, List[int]] = {}
    last = None
    for i, s in enumerate(steps):
        if s["owner"] != last:
            visits.setdefault(s["owner"], []).append(i)
        last = s["owner"]
    res = [{"owner": o, "visit_count": len(ix), "step_ids": [steps[i]["id"] for i in ix]}
           for o, ix in visits.items() if len(ix) > 1]
    return sorted(res, key=lambda r: -r["visit_count"])


def find_rework_loops(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rework loops, flagged when they cross an owner boundary."""
    idx = {s["id"]: i for i, s in enumerate(steps)}
    loops = []
    for i, s in enumerate(steps):
        if s["rework_rate"] <= 0 or not s["rework_to"]:
            continue
        start = idx.get(s["rework_to"])
        if start is None:
            raise InputError(f"step '{s['id']}' has rework_to '{s['rework_to']}' which is not a step id")
        if start > i:
            raise InputError(f"step '{s['id']}' loops forward to '{s['rework_to']}'; rework must go backward")
        span = steps[start:i + 1]
        owners = sorted({x["owner"] for x in span})
        mins = sum(x["process_time_min"] + x["wait_time_min"] for x in span)
        loops.append({"detected_at_step": s["id"], "returns_to_step": s["rework_to"],
                      "steps_replayed": len(span), "owners_involved": owners,
                      "crosses_owner_boundary": len(owners) > 1, "rework_rate": s["rework_rate"],
                      "loop_minutes": round(mins, 1),
                      "expected_minutes_per_unit": round(s["rework_rate"] * mins, 1)})
    return sorted(loops, key=lambda x: -x["expected_minutes_per_unit"])


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Full handoff, ping-pong and loop analysis."""
    steps = parse(data)
    if not any(s["process_time_min"] or s["wait_time_min"] for s in steps):
        raise InputError("every step has zero process and wait time; nothing to analyse")
    handoffs = build_handoffs(steps)
    ping = find_ping_pong(steps)
    loops = find_rework_loops(steps)

    owners: Dict[str, Dict[str, float]] = {}
    for s in steps:
        b = owners.setdefault(s["owner"], {"steps": 0, "touch_min": 0.0, "wait_min": 0.0})
        b["steps"] += 1
        b["touch_min"] += s["process_time_min"]
        b["wait_min"] += s["wait_time_min"]
    hand_wait = sum(h["wait_min"] for h in handoffs)
    total_wait = sum(s["wait_time_min"] for s in steps)
    density = len(handoffs) / len(steps)
    share = hand_wait / total_wait if total_wait else None
    no_system = sum(1 for s in steps if s["system"] is None)
    no_auto = sum(1 for s in steps if s["automated"] is None)

    f: List[Dict[str, Any]] = []
    if density > HANDOFF_DENSITY_ALERT:
        f.append(finding(
            "handoff-density",
            f"{len(handoffs)} handoffs across {len(steps)} steps = {density:.2f} per step "
            f"(threshold {HANDOFF_DENSITY_ALERT}, heuristic)",
            "Give one owner end-to-end responsibility for the longest consecutive segment of steps "
            f"({', '.join(sorted(owners, key=lambda o: -owners[o]['steps'])[:2])} hold the most steps).",
            hand_wait))
    if share is not None and share > HANDOFF_WAIT_SHARE_ALERT:
        f.append(finding(
            "handoff-wait-share",
            f"{share:.0%} of wait time ({hand_wait:.0f} of {total_wait:.0f} min) sits at handoffs "
            f"(threshold {HANDOFF_WAIT_SHARE_ALERT:.0%}, heuristic)",
            "Agree a maximum acceptance time per handoff (start with half the current wait) and "
            "alert the receiving owner when it is breached.",
            hand_wait))
    for h in sorted(handoffs, key=lambda x: -x["wait_min"]):
        if h["risk_band"] == "HIGH":
            fixes = []
            if h["wait_min"] >= 60:
                fixes.append(f"set an acceptance SLA of {h['wait_min'] / 2:.0f} min for {h['to_owner']}")
            if h["system_switch"]:
                fixes.append("sync the two systems automatically instead of re-keying")
            if h["manual_transfer"]:
                fixes.append("trigger the receiving step automatically on completion")
            f.append(finding(
                "high-risk-handoff",
                f"{h['from_owner']} -> {h['to_owner']} ({h['from_step']} -> {h['to_step']}), "
                f"score {h['risk_score']} (threshold {HIGH_RISK_SCORE}): " + "; ".join(h["reasons"]),
                ("; ".join(fixes))[0].upper() + "; ".join(fixes)[1:] + ".", h["wait_min"]))
    for p in ping:
        if p["visit_count"] >= 3:
            f.append(finding(
                "ping-pong",
                f"{p['owner']} is visited {p['visit_count']} separate times (steps {', '.join(p['step_ids'])})",
                f"Merge the {p['owner']} steps into one pass or give {p['owner']} the segment end to end.",
                p["visit_count"] * 100))
    for lp in loops:
        if lp["crosses_owner_boundary"]:
            f.append(finding(
                "cross-team-rework",
                f"failure at '{lp['detected_at_step']}' ({lp['rework_rate']:.0%}) replays "
                f"{lp['steps_replayed']} steps across {', '.join(lp['owners_involved'])}: "
                f"{lp['expected_minutes_per_unit']:.0f} min per unit",
                f"Move the check that fails at '{lp['detected_at_step']}' to '{lp['returns_to_step']}' "
                "so the error is caught before the work crosses teams.",
                lp["expected_minutes_per_unit"]))
    sw = [h for h in handoffs if h["system_switch"]]
    if sw:
        f.append(finding(
            "system-switch",
            f"{len(sw)} handoff(s) change system: " + ", ".join(
                f"{h['from_step']}->{h['to_step']}" for h in sw),
            "Replace manual re-keying with an integration or one shared record at these handoffs.",
            sum(h["wait_min"] for h in sw) / 10))

    table = md_table(
        ["From", "To", "Steps", "Wait min", "System switch", "Score", "Band"],
        [[h["from_owner"], h["to_owner"], f"{h['from_step']}->{h['to_step']}", f"{h['wait_min']:.0f}",
          "yes" if h["system_switch"] else "no", h["risk_score"], h["risk_band"]] for h in handoffs])
    notes = []
    if no_system:
        notes.append(f"'system' not recorded on {no_system} of {len(steps)} steps; system switches there are not scored")
    if no_auto:
        notes.append(f"'automated' not recorded on {no_auto} of {len(steps)} steps; manual transfer is not scored there")
    return {
        "process_name": data.get("process_name") or "unnamed process",
        "read": {"steps": len(steps), "steps_without_system": no_system, "steps_without_automated_flag": no_auto},
        "notes": notes,
        "handoff_count": len(handoffs), "handoff_density_per_step": round(density, 2),
        "handoffs": handoffs,
        "wait_at_handoffs_min": round(hand_wait, 1), "total_wait_min": round(total_wait, 1),
        "handoff_wait_share": round(share, 4) if share is not None else None,
        "owner_load": {k: {"steps": int(v["steps"]), "touch_min": round(v["touch_min"], 1),
                           "wait_min": round(v["wait_min"], 1)} for k, v in sorted(owners.items())},
        "ping_pong": ping, "rework_loops": loops,
        "artifact": table, "findings": f,
    }


def render(r: Dict[str, Any]) -> None:
    """Print markdown report, findings and verdict."""
    print(f"# Handoff analysis: {r['process_name']}")
    share = f"{r['handoff_wait_share']:.0%}" if r["handoff_wait_share"] is not None else "n/a (no wait recorded)"
    print(f"Read {r['read']['steps']} steps: {r['handoff_count']} handoffs "
          f"({r['handoff_density_per_step']} per step), {share} of wait time at handoffs.")
    for n in r["notes"]:
        print(f"Note: {n}.")
    print()
    print(r["artifact"] if r["handoffs"] else "No owner changes: no handoffs.")
    print("\n## Owner load")
    for o, v in r["owner_load"].items():
        print(f"- {o}: {v['steps']} steps, {v['touch_min']:.0f} min touch, {v['wait_min']:.0f} min wait")
    if r["rework_loops"]:
        print("\n## Rework loops")
        for lp in r["rework_loops"]:
            print(f"- {lp['detected_at_step']} -> {lp['returns_to_step']}: {lp['rework_rate']:.0%} x "
                  f"{lp['loop_minutes']:.0f} min = {lp['expected_minutes_per_unit']:.0f} min/unit "
                  f"({'cross-team' if lp['crosses_owner_boundary'] else 'within-team'})")
    print_findings(r["findings"])


def main() -> int:
    """Parse arguments and run."""
    args: argparse.Namespace = build_parser("Find handoffs, ping-pong loops and system switches in a process.",
                        "sample_process.json").parse_args()
    return run(analyse, render, args)


if __name__ == "__main__":
    sys.exit(main())
