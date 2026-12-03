#!/usr/bin/env python3
"""
Reasoning Budget Advisor - Recommend an extended-thinking effort level for a task.

Turns task signals (task type, error cost, step count, ambiguity, latency budget,
verifiability) into a deterministic recommendation:

    none | low | medium | high   -- a reasoning/thinking effort level, OR
    prompt-first                  -- fix the prompt/spec before spending reasoning, OR
    cheaper-model                 -- route to a smaller model + better prompt

It is model-agnostic: it never names API parameters, SDKs, or prices. Effort levels
map to a *rough* cost multiplier relative to a no-thinking call on the same model,
because thinking/reasoning tokens are billed and add latency.

Standard library only. No network, no LLM calls. Deterministic.

Author: borghei (AI Skills Library)
License: MIT + Commons Clause
"""

import argparse
import json
import sys
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import List, Dict


# --------------------------------------------------------------------------- #
# Heuristic tables (explicit and tunable)
# --------------------------------------------------------------------------- #

# How much extended thinking *tends* to help a task class, on a 0-5 scale.
# 0 = deterministic mapping (thinking wasted); 5 = deep multi-step deduction.
TASK_AFFINITY: Dict[str, int] = {
    "extraction": 0,
    "classification": 0,
    "rewrite": 1,
    "summarization": 1,
    "conversation": 1,
    "creative": 1,
    "retrieval-qa": 2,
    "code-gen": 3,
    "planning": 4,
    "code-debug": 4,
    "agent-orchestration": 4,
    "multi-step-reasoning": 5,
    "math": 5,
}

# Task classes that are usually a routing problem, not a thinking problem.
CHEAP_TASKS = {"extraction", "classification", "summarization", "rewrite"}

ERROR_COST_POINTS = {"low": 0, "medium": 1, "high": 2, "critical": 3}
AMBIGUITY_POINTS = {"low": 0, "medium": 1, "high": 2}

# Latency budgets cap the maximum effort we will recommend.
# realtime: user-facing, sub-second/very fast; interactive: a few seconds OK;
# batch: offline/async, latency largely irrelevant.
LATENCY_CAP = {"realtime": "low", "interactive": "medium", "batch": "high"}

EFFORT_ORDER = ["none", "low", "medium", "high"]

# Rough output-side cost multiplier vs. a no-thinking call on the SAME model.
# Ranges, not promises: thinking tokens vary widely by task and model.
COST_MULTIPLIER = {
    "none": (1.0, 1.0),
    "low": (1.5, 3.0),
    "medium": (3.0, 8.0),
    "high": (8.0, 25.0),
}


@dataclass
class Recommendation:
    recommendation: str            # none|low|medium|high|prompt-first|cheaper-model
    effort: str                    # the underlying effort level (none..high)
    value_score: int
    cost_multiplier_range: List[float]
    capped_by_latency: bool
    rationale: List[str] = field(default_factory=list)
    guardrails: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _cap_effort(effort: str, cap: str) -> str:
    """Return the lower of effort and cap in the effort ordering."""
    if EFFORT_ORDER.index(effort) <= EFFORT_ORDER.index(cap):
        return effort
    return cap


def score_to_effort(score: int) -> str:
    if score <= 1:
        return "none"
    if score <= 3:
        return "low"
    if score <= 6:
        return "medium"
    return "high"


def advise(
    task_type: str,
    error_cost: str,
    steps: int,
    ambiguity: str,
    latency_budget: str,
    verifiable: bool,
) -> Recommendation:
    rationale: List[str] = []
    guardrails: List[str] = []
    warnings: List[str] = []

    affinity = TASK_AFFINITY[task_type]
    rationale.append(
        f"Task '{task_type}' has reasoning-affinity {affinity}/5 "
        f"(how much deduction the work inherently requires)."
    )

    score = affinity

    # Step count: more steps => more value from a coherent plan, but also more
    # runaway risk.
    if steps >= 5:
        score += 2
        rationale.append(f"{steps} expected steps add +2 (multi-step work rewards planning).")
    elif steps >= 3:
        score += 1
        rationale.append(f"{steps} expected steps add +1.")
    else:
        rationale.append(f"{steps} expected step(s): no step bonus.")

    # Error cost: expensive mistakes justify spending to get it right once.
    ec = ERROR_COST_POINTS[error_cost]
    if ec:
        score += ec
        rationale.append(f"Error cost '{error_cost}' adds +{ec} (expensive mistakes justify deliberation).")
    else:
        rationale.append("Error cost 'low': no bonus (cheap to be wrong / easy to retry).")

    # Verifiability: reasoning pays most when there's ground truth or a checker.
    # Without it, extra thinking risks confident elaboration with no payoff.
    if not verifiable:
        score = max(0, score - 1)
        rationale.append("Output not verifiable: -1 (no checker to convert reasoning into reliable gains).")
        warnings.append(
            "No ground truth / checker: high effort tends toward verbose over-elaboration, not better answers."
        )
    else:
        rationale.append("Output verifiable: reasoning can be validated, so it converts to real quality.")

    effort = score_to_effort(score)

    # Latency cap.
    cap = LATENCY_CAP[latency_budget]
    capped = EFFORT_ORDER.index(effort) > EFFORT_ORDER.index(cap)
    if capped:
        warnings.append(
            f"Latency budget '{latency_budget}' caps effort at '{cap}'. "
            f"Higher effort would blow the latency budget more than it helps."
        )
    effort = _cap_effort(effort, cap)

    # --- Decide the headline recommendation ---------------------------------- #
    recommendation = effort

    # Ambiguity gate: a vague request is a prompt problem first.
    amb = AMBIGUITY_POINTS[ambiguity]
    if ambiguity == "high":
        recommendation = "prompt-first"
        rationale.append(
            "Ambiguity is high: extra reasoning will confidently solve the wrong problem. "
            "Clarify the goal / add examples first, THEN re-evaluate effort."
        )
        guardrails.append("Resolve ambiguity (clarify spec, add 1-2 examples) before spending any reasoning budget.")
    elif amb:
        warnings.append("Medium ambiguity: confirm the goal; reasoning amplifies whatever target you give it.")

    # Cheaper-model gate: low-value, low-stakes, routing-style tasks.
    if (
        recommendation not in ("prompt-first",)
        and task_type in CHEAP_TASKS
        and effort in ("none", "low")
        and error_cost in ("low", "medium")
    ):
        recommendation = "cheaper-model"
        rationale.append(
            f"'{task_type}' is a deterministic mapping at low/medium stakes: a smaller/faster "
            "model with a sharper prompt usually beats spending reasoning here."
        )
        guardrails.append("Route to a cheaper model; invest the savings in prompt quality and a few-shot example.")

    # --- Guardrails by effort ------------------------------------------------ #
    if effort in ("medium", "high"):
        guardrails.append("Set a per-call thinking/effort cap so a single call cannot run unbounded.")
    if steps >= 5 and effort in ("medium", "high"):
        guardrails.append(
            "Loop risk: set a loop-level total budget (a multiple of one no-thinking call) as a hard stop."
        )
        warnings.append("High effort x many steps is the classic runaway-budget shape — cap the total, not just per call.")
    if effort != "none":
        guardrails.append("Escalate effort only on failure (retry one notch higher); never start high 'to be safe'.")

    lo, hi = COST_MULTIPLIER[effort]
    rationale.append(
        f"Effort '{effort}' implies roughly {lo:g}x-{hi:g}x the output cost & latency of a no-thinking call "
        f"on the same model (thinking tokens are billed). These are illustrative rule-of-thumb ranges: "
        f"measure real thinking-token use on a small eval before budgeting."
    )

    return Recommendation(
        recommendation=recommendation,
        effort=effort,
        value_score=score,
        cost_multiplier_range=[lo, hi],
        capped_by_latency=capped,
        rationale=rationale,
        guardrails=guardrails,
        warnings=warnings,
    )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def render_human(rec: Recommendation, read: Dict, fixes: List[str]) -> str:
    lo, hi = rec.cost_multiplier_range
    lines = ["Read: " + ", ".join(f"{k}={v}" for k, v in read.items()), ""]
    if rec.recommendation == "prompt-first":
        lines.append("BLOCKED: ambiguity is high; fix the prompt before spending reasoning "
                     f"(underlying effort if you proceed: {rec.effort})")
    elif rec.recommendation == "cheaper-model":
        lines.append(f"PASS: route '{read['task_type']}' to a cheaper model with a sharper prompt "
                     f"(underlying effort: {rec.effort})")
    else:
        lines.append(f"PASS: use {rec.recommendation.upper()} effort")
    lines.append(f"Value score: {rec.value_score} (internal heuristic: affinity + steps + error cost - unverifiable)")
    lines.append(f"Cost vs no-thinking call ({rec.effort}): ~{lo:g}x-{hi:g}x output cost and latency "
                 "(heuristic range, not a measurement; confirm on a 20-50 item eval)")
    if rec.capped_by_latency:
        lines.append("Effort was capped by the latency budget.")
    lines += ["", "Rationale:"] + [f"  - {r}" for r in rec.rationale]
    if rec.guardrails:
        lines += ["", "Guardrails:"] + [f"  * {g}" for g in rec.guardrails]
    if rec.warnings:
        lines += ["", "Warnings:"] + [f"  ! {w}" for w in rec.warnings]
    if fixes:
        lines += ["", "Fix:"] + [f"  {i}. {f}" for i, f in enumerate(fixes[:3], 1)]
    return "\n".join(lines)


FIELDS = ["task_type", "error_cost", "steps", "ambiguity", "latency_budget", "verifiable"]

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
    """Read a JSON object from a file or '-' (stdin). Returns (dict, error)."""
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
        description="Recommend an extended-thinking effort level for an LLM task. Give the task signals as "
                    "flags, or as a JSON file (or '-' for stdin). Every signal is required: nothing is assumed.",
        epilog="Exit codes: 0 recommendation given, 1 blocked (prompt-first), 2 unusable input.",
    )
    p.add_argument("input", nargs="?", help="JSON file (or '-') with the fields below; flags override it.")
    p.add_argument("--task-type", choices=sorted(TASK_AFFINITY), help="What the model is actually doing.")
    p.add_argument("--error-cost", choices=sorted(ERROR_COST_POINTS), help="How expensive a wrong answer is.")
    p.add_argument("--steps", type=int, help="Expected number of reasoning/tool steps (1 to 500).")
    p.add_argument("--ambiguity", choices=sorted(AMBIGUITY_POINTS), help="How underspecified the request is.")
    p.add_argument("--latency-budget", choices=sorted(LATENCY_CAP),
                   help="realtime (caps low), interactive (caps medium), batch (no cap).")
    vg = p.add_mutually_exclusive_group()
    vg.add_argument("--verifiable", dest="verifiable", action="store_true", default=None,
                    help="Output has ground truth or a checker.")
    vg.add_argument("--not-verifiable", dest="verifiable", action="store_false",
                    help="Output has no checker / no ground truth.")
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
    for f in FIELDS:
        v = getattr(args, f)
        if v is not None:
            vals[f] = v
    missing = [f for f in FIELDS if f not in vals]
    if missing:
        return _fail("missing " + ", ".join("--" + m.replace("_", "-") for m in missing)
                     + " (all six signals are required; none are assumed)")
    choices = {"task_type": TASK_AFFINITY, "error_cost": ERROR_COST_POINTS,
               "ambiguity": AMBIGUITY_POINTS, "latency_budget": LATENCY_CAP}
    for f, allowed in choices.items():
        if vals[f] not in allowed:
            return _fail(f"{f}={vals[f]!r} is not one of {', '.join(sorted(allowed))}")
    if isinstance(vals["steps"], bool) or not isinstance(vals["steps"], int) or not 1 <= vals["steps"] <= MAX_STEPS:
        return _fail(f"steps={vals['steps']!r} must be an integer from 1 to {MAX_STEPS}")
    if not isinstance(vals["verifiable"], bool):
        return _fail(f"verifiable={vals['verifiable']!r} must be true or false")

    rec = advise(**{f: vals[f] for f in FIELDS})
    fixes: List[str] = []
    if rec.recommendation == "prompt-first":
        fixes = [
            "Rewrite the request to state the goal, constraints and output format in three sentences, "
            "and add 1-2 worked examples.",
            "Re-run with --ambiguity low (or medium) once the request is rewritten.",
        ]
    elif rec.recommendation == "cheaper-model":
        fixes = [f"Switch the '{vals['task_type']}' call to a smaller, faster model and add a few-shot example.",
                 "Run 20-50 items at the cheaper model; escalate to the next effort level only if checks fail."]
    elif rec.effort != "none":
        fixes = [f"Set the provider's '{rec.effort}' effort (or an equivalent thinking-token cap) on this call.",
                 "Escalate one notch only when a check fails."]
    if args.format == "json" or args.json:
        out = asdict(rec)
        out.update({"read": vals, "verdict": "BLOCKED" if rec.recommendation == "prompt-first" else "PASS",
                    "next_actions": fixes[:3]})
        print(json.dumps(out, indent=2))
    else:
        print(render_human(rec, {k: vals[k] for k in FIELDS}, fixes))
    return 1 if rec.recommendation == "prompt-first" else 0


if __name__ == "__main__":
    sys.exit(main())
