#!/usr/bin/env python3
"""
Reasoning Loop Allocator - Spread reasoning effort across agent-loop phases.

Most agent budgets are wasted by spending the same high reasoning effort on every
turn. The cheap, robust pattern is to FRONT-LOAD reasoning at planning and at error
recovery, and run thin (none/low) effort on routine tool selection and observation.

This tool maps overall task difficulty + expected step count to a per-phase effort
plan, then enforces a total budget cap (a multiple of one no-thinking call) as a hard
stop so a stuck loop cannot run away.

Model-agnostic: effort levels are conceptual (none/low/medium/high), not API params.
Standard library only. No network, no LLM calls. Deterministic.

Author: borghei (AI Skills Library)
License: MIT + Commons Clause
"""

import argparse
import json
import math
import sys
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import List, Dict


EFFORT_ORDER = ["none", "low", "medium", "high"]

# Rough per-call output cost multiplier vs. a no-thinking call (mid-point of a range).
EFFORT_WEIGHT = {"none": 1.0, "low": 2.0, "medium": 5.0, "high": 15.0}

# Canonical agent-loop phases and the BASE effort each deserves at "medium"
# difficulty. Reasoning belongs at plan & recover, not at every act/observe.
PHASE_BASE = {
    "plan":     {"effort": "medium", "per_run": True,  "note": "Decompose once, up front — the highest-leverage place to think."},
    "act":      {"effort": "low",    "per_run": False, "note": "Tool selection is mostly routing; keep it cheap per step."},
    "observe":  {"effort": "none",   "per_run": False, "note": "Parsing tool output rarely needs deduction."},
    "recover":  {"effort": "high",   "per_run": False, "note": "Only when stuck: spend here to replan, not everywhere."},
    "finalize": {"effort": "medium", "per_run": True,  "note": "Synthesis of results benefits from a coherent pass."},
}

# Difficulty shifts every phase up or down the effort ladder.
DIFFICULTY_SHIFT = {"low": -1, "medium": 0, "high": +1}


def _shift(effort: str, delta: int, cap: str = "high") -> str:
    idx = EFFORT_ORDER.index(effort) + delta
    idx = max(0, min(idx, EFFORT_ORDER.index(cap)))
    return EFFORT_ORDER[idx]


@dataclass
class PhasePlan:
    phase: str
    effort: str
    invocations: int          # rough number of times this phase runs over the loop
    note: str


@dataclass
class LoopPlan:
    difficulty: str
    steps: int
    realtime: bool
    effort_cap: str
    phases: List[PhasePlan] = field(default_factory=list)
    projected_cost_multiplier: float = 0.0
    max_budget_multiplier: float = 0.0
    within_budget: bool = True
    guardrails: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def build_plan(difficulty: str, steps: int, max_budget_multiplier: float, realtime: bool) -> LoopPlan:
    delta = DIFFICULTY_SHIFT[difficulty]
    # Realtime loops cap effort at "medium" everywhere to protect latency.
    cap = "medium" if realtime else "high"

    guardrails: List[str] = []
    warnings: List[str] = []
    phases: List[PhasePlan] = []
    projected = 0.0

    # Assume recovery fires on a fraction of steps (stuck turns). Conservative: ~1/3.
    recover_invocations = max(1, steps // 3) if steps >= 3 else 0

    for name, base in PHASE_BASE.items():
        effort = _shift(base["effort"], delta, cap=cap)

        if name in ("plan", "finalize"):
            invocations = 1
        elif name == "recover":
            invocations = recover_invocations
        else:  # act / observe run roughly once per step
            invocations = steps

        if invocations == 0:
            continue

        projected += EFFORT_WEIGHT[effort] * invocations
        phases.append(PhasePlan(phase=name, effort=effort, invocations=invocations, note=base["note"]))

    within = projected <= max_budget_multiplier

    # Guardrails
    guardrails.append(
        f"Hard stop: cap total loop spend at ~{max_budget_multiplier:g}x one no-thinking call; abort/escalate to a human past it."
    )
    guardrails.append("Front-load reasoning at PLAN; keep ACT/OBSERVE thin; reserve HIGH effort for RECOVER only.")
    guardrails.append("Trigger RECOVER's higher effort on failure signals (errors, loops, low confidence) — not on a timer.")

    if realtime:
        warnings.append("Realtime loop: effort capped at 'medium' per phase to protect latency.")
    if not within:
        warnings.append(
            f"Projected ~{projected:g}x exceeds the {max_budget_multiplier:g}x cap. "
            "Reduce steps, lower per-phase effort, or split the task."
        )
    if steps >= 8 and difficulty == "high":
        warnings.append("Long, hard loop: highest runaway risk — verify the total cap is wired as a real circuit breaker.")

    return LoopPlan(
        difficulty=difficulty,
        steps=steps,
        realtime=realtime,
        effort_cap=cap,
        phases=phases,
        projected_cost_multiplier=round(projected, 1),
        max_budget_multiplier=max_budget_multiplier,
        within_budget=within,
        guardrails=guardrails,
        warnings=warnings,
    )


def max_steps_within(difficulty: str, budget: float, realtime: bool) -> int:
    """Largest step count whose projected spend fits the budget (0 if none)."""
    best = 0
    for n in range(1, 501):
        if build_plan(difficulty, n, budget, realtime).within_budget:
            best = n
    return best


def render_human(plan: LoopPlan, fixes: List[str]) -> str:
    lines = [f"Read: difficulty={plan.difficulty}, steps={plan.steps}, "
             f"max_budget_multiplier={plan.max_budget_multiplier:g}, realtime={plan.realtime}", ""]
    if plan.within_budget:
        lines.append(f"PASS: projected ~{plan.projected_cost_multiplier:g}x is within the "
                     f"{plan.max_budget_multiplier:g}x cap")
    else:
        lines.append(f"FIX 1 issue: projected ~{plan.projected_cost_multiplier:g}x exceeds the "
                     f"{plan.max_budget_multiplier:g}x cap")
    lines.append(f"Per-phase effort cap: {plan.effort_cap}. Multipliers are heuristic weights "
                 "(none 1, low 2, medium 5, high 15), not measurements.")
    lines += ["", f"{'Phase':<10} {'Effort':<8} {'Runs':<6} Note", f"{'-'*10} {'-'*8} {'-'*6} {'-'*30}"]
    for ph in plan.phases:
        lines.append(f"{ph.phase:<10} {ph.effort:<8} {ph.invocations:<6} {ph.note}")
    lines += ["", "Guardrails:"] + [f"  * {g}" for g in plan.guardrails]
    if plan.warnings:
        lines += ["", "Warnings:"] + [f"  ! {w}" for w in plan.warnings]
    if fixes:
        lines += ["", "Fix:"] + [f"  {i}. {f}" for i, f in enumerate(fixes[:3], 1)]
    return "\n".join(lines)


FIELDS = ["difficulty", "steps", "max_budget_multiplier"]

class _OneLineParser(argparse.ArgumentParser):
    """argparse that reports a bad argument as one line, exit 2, no usage block."""
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        raise SystemExit(2)


MAX_STEPS = 500  # above this a loop is not a plan; also the allocator's search limit


def _fail(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 2


def load_input(path: str):
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"cannot read {path}: {exc}"
    if not text.strip():
        return None, f"{path} is empty; expected a JSON object with {', '.join(FIELDS)}"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"{path} is not valid JSON: {exc}"
    if not isinstance(data, dict):
        return None, f"{path} must hold a JSON object, got {type(data).__name__}"
    return {k.replace("-", "_"): v for k, v in data.items()}, None


def main(argv=None) -> int:
    p = _OneLineParser(
        description="Allocate reasoning effort across the phases of an agent loop, under a total budget cap. "
                    "Give the signals as flags, or as a JSON file (or '-' for stdin). Nothing is assumed.",
        epilog="Exit codes: 0 plan fits the budget, 1 plan exceeds the budget, 2 unusable input.",
    )
    p.add_argument("input", nargs="?", help="JSON file (or '-') with difficulty, steps, max_budget_multiplier, "
                   "optional realtime; flags override it.")
    p.add_argument("--difficulty", choices=sorted(DIFFICULTY_SHIFT),
                   help="Overall task difficulty; shifts every phase up/down the effort ladder.")
    p.add_argument("--steps", type=int, help="Expected number of loop steps (1 to 500).")
    p.add_argument("--max-budget-multiplier", type=float,
                   help="Hard cap on total loop spend, as a multiple of one no-thinking call (>= 1).")
    p.add_argument("--realtime", action="store_true", default=None,
                   help="Latency-tight loop: cap per-phase effort at 'medium'.")
    p.add_argument("--format", choices=["text", "json"], default="text", help="Output format.")
    p.add_argument("--json", action="store_true", help="Alias for --format json.")
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2

    vals: Dict = {}
    if args.input:
        vals, err = load_input(args.input)
        if err:
            return _fail(err)
    for f in FIELDS + ["realtime"]:
        v = getattr(args, f)
        if v is not None:
            vals[f] = v
    missing = [f for f in FIELDS if f not in vals]
    if missing:
        return _fail("missing " + ", ".join("--" + m.replace("_", "-") for m in missing)
                     + " (required; none are assumed)")
    vals.setdefault("realtime", False)  # a switch: absent means not realtime
    if vals["difficulty"] not in DIFFICULTY_SHIFT:
        return _fail(f"difficulty={vals['difficulty']!r} is not one of {', '.join(sorted(DIFFICULTY_SHIFT))}")
    st, bm = vals["steps"], vals["max_budget_multiplier"]
    if isinstance(st, bool) or not isinstance(st, int) or not 1 <= st <= MAX_STEPS:
        return _fail(f"steps={st!r} must be an integer from 1 to {MAX_STEPS}")
    if isinstance(bm, bool) or not isinstance(bm, (int, float)) or not math.isfinite(bm) or bm < 1:
        return _fail(f"max_budget_multiplier={bm!r} must be a finite number >= 1")
    if not isinstance(vals["realtime"], bool):
        return _fail(f"realtime={vals['realtime']!r} must be true or false")

    plan = build_plan(vals["difficulty"], st, float(bm), vals["realtime"])
    fixes: List[str] = []
    if not plan.within_budget:
        n = max_steps_within(vals["difficulty"], float(bm), vals["realtime"])
        if n:
            fixes.append(f"Cut the loop to at most {n} steps (largest that fits {bm:g}x), or split the task into "
                         f"two loops of about {max(1, st // 2)} steps.")
        else:
            fixes.append(f"No step count fits {bm:g}x at difficulty '{vals['difficulty']}'; "
                         f"raise --max-budget-multiplier to at least {plan.projected_cost_multiplier:g}"
                         " for the planned loop or lower --difficulty.")
        if vals["difficulty"] != "low":
            lower = "medium" if vals["difficulty"] == "high" else "low"
            fixes.append(f"Or re-run with --difficulty {lower} if the task is easier than assumed.")
        fixes.append(f"Or raise --max-budget-multiplier to {plan.projected_cost_multiplier:g} if that spend is acceptable.")
    if args.format == "json" or args.json:
        out = asdict(plan)
        out.update({"read": vals, "verdict": "PASS" if plan.within_budget else "FIX",
                    "next_actions": fixes[:3]})
        print(json.dumps(out, indent=2))
    else:
        print(render_human(plan, fixes))
    return 0 if plan.within_budget else 1


if __name__ == "__main__":
    sys.exit(main())
