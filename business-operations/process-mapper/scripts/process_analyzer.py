#!/usr/bin/env python3
"""Analyse a process definition for cycle time, value-added ratio and bottlenecks.

Computes touch time vs wait time, process cycle efficiency, first-pass yield,
expected rework cost per loop, and ranks steps by their contribution to lead
time. Every step must carry id, owner, value_type, process_time_min,
wait_time_min and rework_rate; missing fields are reported, never defaulted.

Usage:
    python3 process_analyzer.py assets/sample_process.json
    python3 process_analyzer.py --input assets/sample_process.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import sys
from typing import Any, Dict, List

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import (InputError, build_parser, finding, md_table, num, print_findings,  # noqa: E402
                    run, steps_of, text)

VALUE_TYPES = {"value_added", "business_value_added", "non_value_added"}

# All thresholds below are internal heuristics of this skill, not published benchmarks.
PCE_BANDS = [
    (0.05, "LOW", "under 5%: wait time dominates lead time"),
    (0.15, "BELOW AVERAGE", "5-15%: queues still control lead time"),
    (0.25, "AVERAGE", "15-25%: reasonable for a multi-team process with approvals"),
    (1.01, "HIGH", "25%+: strong flow; check the timestamps are real"),
]
BOTTLENECK_SHARE = 0.35   # one step holding this share of lead time is the constraint
REWORK_ALERT = 0.10       # rework rate at or above this
REWORK_TARGET = 0.10
QUEUE_RATIO_ALERT = 3.0   # wait / touch, strictly above
MIN_WAIT_MIN = 60.0       # waits shorter than this are not worth a finding
MAX_QUEUE_FINDINGS = 3
NVA_SHARE_ALERT = 0.25
FPY_ALERT = 0.75


def classify_pce(pce: float) -> Dict[str, str]:
    """Return the heuristic band for a process cycle efficiency."""
    for ceiling, label, note in PCE_BANDS:
        if pce < ceiling:
            return {"band": label, "interpretation": note + " (heuristic bands)"}
    return {"band": "INVALID", "interpretation": "PCE above 100%: the input data is wrong"}


def parse_steps(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate every step and return normalised records."""
    steps = steps_of(data)
    out = []
    for i, s in enumerate(steps):
        label = f"step '{s['id']}'"
        vt = text(s, "value_type", label)
        if vt not in VALUE_TYPES:
            raise InputError(f"{label} has value_type '{vt}'; expected one of {sorted(VALUE_TYPES)}")
        out.append({
            "id": s["id"], "name": s.get("name") or s["id"], "owner": text(s, "owner", label),
            "value_type": vt,
            "process_time_min": num(s, "process_time_min", label),
            "wait_time_min": num(s, "wait_time_min", label),
            "rework_rate": num(s, "rework_rate", label, hi=1.0, hi_exclusive=True),
            "rework_to": s.get("rework_to"),
            "automated": s.get("automated") if isinstance(s.get("automated"), bool) else None,
        })
    ids = {s["id"] for s in out}
    for i, s in enumerate(out):
        t = s["rework_to"]
        if s["rework_rate"] > 0 and t is not None and t not in ids:
            raise InputError(f"step '{s['id']}' has rework_to '{t}', which is not a step id")
    return out


def rework_cost(steps: List[Dict[str, Any]], index: int) -> float:
    """Expected minutes added per unit by rework looping back from this step."""
    step = steps[index]
    if step["rework_rate"] == 0:
        return 0.0
    idx = {s["id"]: i for i, s in enumerate(steps)}
    start = min(idx.get(step["rework_to"] or step["id"], index), index)
    loop = sum(s["process_time_min"] + s["wait_time_min"] for s in steps[start:index + 1])
    return step["rework_rate"] * loop


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Compute flow metrics, bottlenecks and rework exposure for a process."""
    steps = parse_steps(data)
    rows: List[Dict[str, Any]] = []
    for i, s in enumerate(steps):
        e = dict(s)
        e["elapsed_min"] = s["process_time_min"] + s["wait_time_min"]
        e["expected_rework_min"] = round(rework_cost(steps, i), 1)
        e["queue_ratio"] = round(s["wait_time_min"] / s["process_time_min"], 2) if s["process_time_min"] else None
        rows.append(e)

    touch = sum(e["process_time_min"] for e in rows)
    wait = sum(e["wait_time_min"] for e in rows)
    rework = sum(e["expected_rework_min"] for e in rows)
    lead = touch + wait
    if lead <= 0:
        raise InputError("every step has zero process and wait time; nothing to analyse")
    va = sum(e["process_time_min"] for e in rows if e["value_type"] == "value_added")
    nva = sum(e["process_time_min"] for e in rows if e["value_type"] == "non_value_added")
    pce = va / lead
    fpy = 1.0
    for e in rows:
        fpy *= 1 - e["rework_rate"]
        e["share_of_lead_time"] = round(e["elapsed_min"] / lead, 3)
    bottlenecks = [e for e in sorted(rows, key=lambda e: -e["elapsed_min"])
                   if e["share_of_lead_time"] >= BOTTLENECK_SHARE and len(rows) > 1
                   and e["wait_time_min"] >= MIN_WAIT_MIN]

    findings: List[Dict[str, Any]] = []
    for b in bottlenecks:
        target = b["process_time_min"] * QUEUE_RATIO_ALERT
        saved = max(b["wait_time_min"] - target, 0)
        findings.append(finding(
            "constraint",
            f"'{b['name']}' ({b['owner']}) holds {b['share_of_lead_time']:.0%} of lead time "
            f"({b['elapsed_min']:.0f} of {lead:.0f} min); wait {b['wait_time_min']:.0f} min, "
            f"threshold {BOTTLENECK_SHARE:.0%} (heuristic)",
            f"Cut the wait at '{b['name']}' from {b['wait_time_min']:.0f} to {target:.0f} min "
            f"(3x its {b['process_time_min']:.0f} min of work): name an SLA owner, or route standard cases past it. "
            f"Saves {saved:.0f} min of the {lead:.0f} min lead time.",
            saved))
    for e in sorted(rows, key=lambda x: -x["expected_rework_min"]):
        if e["rework_rate"] > REWORK_ALERT:
            loop = e["expected_rework_min"] / e["rework_rate"]
            gain = (e["rework_rate"] - REWORK_TARGET) * loop
            findings.append(finding(
                "rework",
                f"'{e['name']}' rework_rate {e['rework_rate']:.0%} (threshold above {REWORK_ALERT:.0%}, heuristic), "
                f"{e['expected_rework_min']:.0f} min expected per unit",
                f"Add the check that catches the failure before '{e['name']}' starts {("(at '" + e['rework_to'] + "') ") if e['rework_to'] else ''}and bring the rate "
                f"from {e['rework_rate']:.0%} to {REWORK_TARGET:.0%}: saves {gain:.0f} min per unit.",
                e["expected_rework_min"]))
    queued = sorted((e for e in rows if e["queue_ratio"] is not None and e["queue_ratio"] > QUEUE_RATIO_ALERT
                     and e["wait_time_min"] >= MIN_WAIT_MIN and e["id"] not in {b["id"] for b in bottlenecks}),
                    key=lambda x: -x["wait_time_min"])
    for e in queued[:MAX_QUEUE_FINDINGS]:
        target = e["process_time_min"] * QUEUE_RATIO_ALERT
        findings.append(finding(
            "queue",
            f"'{e['name']}' waits {e['wait_time_min']:.0f} min for {e['process_time_min']:.0f} min of work "
            f"({e['queue_ratio']:.0f}x; threshold {QUEUE_RATIO_ALERT:.0f}x, heuristic)",
            f"Set a response-time target of {target:.0f} min wait for '{e['name']}' and schedule the "
            f"{e['owner']} review daily instead of on demand.",
            e["wait_time_min"] - target))
    if len(queued) > MAX_QUEUE_FINDINGS:
        findings.append(finding(
            "queue-systemic",
            f"{len(queued)} of {len(rows)} steps wait over {QUEUE_RATIO_ALERT:.0f}x their work time",
            "Change the scheduling policy (fixed daily review slots, WIP limits) rather than each step.",
            sum(e["wait_time_min"] for e in queued[MAX_QUEUE_FINDINGS:])))
    nva_steps = [e for e in rows if e["value_type"] == "non_value_added"]
    if touch and nva / touch > NVA_SHARE_ALERT:
        names = ", ".join(f"'{e['name']}' ({e['process_time_min']:.0f} min)" for e in nva_steps)
        findings.append(finding(
            "non-value-added",
            f"{nva / touch:.0%} of touch time is non_value_added (threshold {NVA_SHARE_ALERT:.0%}, heuristic): {names}",
            f"Remove these steps before optimising or automating anything else: {names}.",
            nva))
    if fpy < FPY_ALERT:
        worst = max(rows, key=lambda e: e["rework_rate"])
        findings.append(finding(
            "first-pass-yield",
            f"first-pass yield {fpy:.0%} (threshold {FPY_ALERT:.0%}, heuristic): "
            f"about 1 unit in {max(round(1 / (1 - fpy)), 1)} is reworked somewhere",
            f"Start with '{worst['name']}' (rework {worst['rework_rate']:.0%}), the highest-rate step.",
            rework))

    demand = data.get("demand_per_month")
    monthly = None
    if demand is not None:
        if isinstance(demand, bool) or not isinstance(demand, (int, float)) or demand < 0:
            raise InputError("'demand_per_month' must be a non-negative number")
        monthly = {"units_per_month": float(demand),
                   "touch_hours_per_month": round(demand * touch / 60, 1),
                   "rework_hours_per_month": round(demand * rework / 60, 1),
                   "non_value_added_hours_per_month": round(demand * nva / 60, 1)}

    table = md_table(
        ["Step", "Owner", "Type", "Touch min", "Wait min", "Share of lead", "Rework"],
        [[e["name"], e["owner"], e["value_type"], f"{e['process_time_min']:.0f}",
          f"{e['wait_time_min']:.0f}", f"{e['share_of_lead_time']:.0%}", f"{e['rework_rate']:.0%}"]
         for e in rows])
    return {
        "process_name": data.get("process_name") or "unnamed process",
        "read": {"steps": len(rows), "demand_per_month": demand},
        "steps": rows,
        "metrics": {
            "total_touch_time_min": round(touch, 1), "total_wait_time_min": round(wait, 1),
            "lead_time_min": round(lead, 1), "lead_time_days_at_8h": round(lead / 480, 2),
            "value_added_time_min": round(va, 1), "process_cycle_efficiency": round(pce, 4),
            "first_pass_yield": round(fpy, 3), "expected_rework_min": round(rework, 1),
        },
        "pce_assessment": classify_pce(pce),
        "bottlenecks": [b["id"] for b in bottlenecks],
        "monthly_load": monthly,
        "artifact": table,
        "findings": findings,
    }


def render(r: Dict[str, Any]) -> None:
    """Print the report as markdown plus findings and verdict."""
    m = r["metrics"]
    print(f"# Process analysis: {r['process_name']}")
    print(f"Read {r['read']['steps']} steps.\n")
    print(r["artifact"])
    print("\n## Flow metrics")
    print(f"- Lead time: {m['lead_time_min']:.0f} min ({m['lead_time_days_at_8h']} working days at 8h)")
    print(f"- Touch {m['total_touch_time_min']:.0f} min, wait {m['total_wait_time_min']:.0f} min, "
          f"value-added {m['value_added_time_min']:.0f} min")
    print(f"- Process cycle efficiency: {m['process_cycle_efficiency']:.1%} "
          f"[{r['pce_assessment']['band']}] {r['pce_assessment']['interpretation']}")
    print(f"- First-pass yield: {m['first_pass_yield']:.1%}; expected rework {m['expected_rework_min']:.0f} min/unit")
    ml = r["monthly_load"]
    if ml:
        print(f"- At {ml['units_per_month']:.0f} units/month: touch {ml['touch_hours_per_month']:.0f} h, "
              f"rework {ml['rework_hours_per_month']:.0f} h, non-value-added {ml['non_value_added_hours_per_month']:.0f} h")
    print_findings(r["findings"])


def main() -> int:
    """Parse arguments and run."""
    args: argparse.Namespace = build_parser("Analyse a process for cycle time, value-added ratio and bottlenecks.",
                        "sample_process.json").parse_args()
    return run(analyse, render, args)


if __name__ == "__main__":
    sys.exit(main())
