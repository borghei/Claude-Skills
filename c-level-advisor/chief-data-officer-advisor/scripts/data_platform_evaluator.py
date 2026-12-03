#!/usr/bin/env python3
"""
data_platform_evaluator.py — Score and compare data platform options against
a weighted criteria set (TCO, time-to-value, openness, governance fit,
AI readiness, vendor risk, ecosystem).

Reads a JSON with candidate options and per-option 1-5 scores that YOU supply.
The tool weights and ranks your judgments; it does not test or price vendors.
Every option needs all seven scores, annual_tco_usd and migration_cost_usd:
a missing score is an error (it is never defaulted, because a missing
vendor_risk of 0 would read as "no risk"). At least two options are required.
Weights default to the built-in set (an internal heuristic) and are normalized.
A winner within 0.05 of the runner-up, or with a criterion scored <=2
(vendor_risk >=4), is reported as a finding with a concrete test to run.

Stdlib only.

Usage:
    python3 data_platform_evaluator.py platform_eval.json
    python3 data_platform_evaluator.py --input platform_eval.json --format json

Exit codes: 0 clear winner with no weak criterion, 1 findings, 2 unusable input.

Input schema:
{
  "scope": "Replace legacy data warehouse — FY27",
  "evaluator": "Data platform working group",
  "weights": {                          # optional, defaults shown
      "tco": 0.20,
      "time_to_value": 0.15,
      "openness": 0.10,
      "governance_fit": 0.15,
      "ai_readiness": 0.15,
      "vendor_risk": 0.10,
      "ecosystem": 0.15
  },
  "options": [
      {
          "name": "Snowflake-anchored",
          "annual_tco_usd": 1400000,
          "migration_cost_usd": 800000,
          "scores": {              # 1-5; vendor_risk: higher = MORE risk (penalty)
              "tco": 3,
              "time_to_value": 5,
              "openness": 3,
              "governance_fit": 5,
              "ai_readiness": 4,
              "vendor_risk": 3,
              "ecosystem": 5
          },
          "notes": "Strong SQL ergonomics; weaker for ML training workloads."
      }
  ]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_WEIGHTS = {
    "tco": 0.20,
    "time_to_value": 0.15,
    "openness": 0.10,
    "governance_fit": 0.15,
    "ai_readiness": 0.15,
    "vendor_risk": 0.10,
    "ecosystem": 0.15,
}

PENALTY_CRITERIA = {"vendor_risk"}  # higher input value = larger penalty


@dataclass
class Option:
    name: str
    annual_tco_usd: float
    migration_cost_usd: float
    scores: dict[str, float]
    notes: str = ""
    weighted_score: float = 0.0
    per_criterion: dict[str, float] = field(default_factory=dict)


class InputError(Exception):
    pass


def normalize_weights(weights: Any) -> dict[str, float]:
    if weights is None:
        return dict(DEFAULT_WEIGHTS)
    if not isinstance(weights, dict):
        raise InputError("'weights' must be an object")
    w = dict(DEFAULT_WEIGHTS)
    for k, v in weights.items():
        if k not in DEFAULT_WEIGHTS:
            raise InputError(f"unknown weight '{k}'; valid: {', '.join(DEFAULT_WEIGHTS)}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise InputError(f"weights.{k} must be a non-negative number, got {json.dumps(v)}")
        w[k] = float(v)
    total = sum(w.values())
    if total <= 0:
        raise InputError("weights sum to zero")
    return {k: v / total for k, v in w.items()}


def num(label: str, v: Any, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{label} must be a number, got {json.dumps(v)}")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise InputError(f"{label} must be between {lo} and {hi}, got {v}")
    return float(v)


def parse_options(raw: Any) -> list[Option]:
    if not isinstance(raw, list) or len(raw) < 2:
        raise InputError("'options' must be a list of at least 2 candidates")
    opts, seen = [], set()
    for i, r in enumerate(raw):
        if not isinstance(r, dict) or not str(r.get("name", "")).strip():
            raise InputError(f"options[{i}] needs a non-empty 'name'")
        name = str(r["name"]).strip()
        if name in seen:
            raise InputError(f"duplicate option name '{name}'")
        seen.add(name)
        sc = r.get("scores")
        if not isinstance(sc, dict):
            raise InputError(f"{name}: missing 'scores' object")
        scores = {}
        for crit in DEFAULT_WEIGHTS:
            if crit not in sc:
                raise InputError(f"{name}: missing score '{crit}' (1-5); scores are never defaulted")
            scores[crit] = num(f"{name}.scores.{crit}", sc[crit], 1, 5)
        for k in ("annual_tco_usd", "migration_cost_usd"):
            if k not in r:
                raise InputError(f"{name}: missing '{k}'")
        opts.append(Option(name=name, annual_tco_usd=num(f"{name}.annual_tco_usd", r["annual_tco_usd"], 0),
                           migration_cost_usd=num(f"{name}.migration_cost_usd", r["migration_cost_usd"], 0),
                           scores=scores, notes=str(r.get("notes", ""))))
    return opts


def score_option(opt: Option, weights: dict[str, float]) -> Option:
    total, per = 0.0, {}
    for crit, w in weights.items():
        n = opt.scores[crit] / 5.0
        c = w * ((1.0 - n) if crit in PENALTY_CRITERIA else n)
        per[crit] = round(c, 4)
        total += c
    opt.weighted_score = round(total, 4)
    opt.per_criterion = per
    return opt


def total_3yr_cost(opt: Option) -> float:
    return opt.migration_cost_usd + opt.annual_tco_usd * 3.0


def evaluate(raw: dict) -> dict:
    weights = normalize_weights(raw.get("weights"))
    opts = [score_option(o, weights) for o in parse_options(raw.get("options"))]
    opts.sort(key=lambda o: -o.weighted_score)
    top, runner = opts[0], opts[1]
    gap = round(top.weighted_score - runner.weighted_score, 4)
    findings = []
    if gap < 0.05:
        findings.append({
            "finding": f"{top.name} ({top.weighted_score:.3f}) leads {runner.name} ({runner.weighted_score:.3f}) by only {gap:.3f}; threshold 0.05 (internal heuristic)",
            "fix": f"run a 30-day proof of the same workload on {top.name} and {runner.name} and re-score from measured results"})
    for crit, v in top.scores.items():
        weak = v >= 4 if crit in PENALTY_CRITERIA else v <= 2
        if weak:
            findings.append({
                "finding": f"winner {top.name} scores {crit} = {v:g}/5" + (" (higher = more risk)" if crit in PENALTY_CRITERIA else ""),
                "fix": f"before signing, get a written mitigation for {crit} (contract term, exit plan or a proof) and record it in the ADR"})
    cheapest = min(opts, key=total_3yr_cost)
    if cheapest.name != top.name:
        d = total_3yr_cost(top) - total_3yr_cost(cheapest)
        findings.append({
            "finding": f"{top.name} costs ${d:,.0f} more over 3 years than the cheapest option {cheapest.name} (migration + 3 x annual TCO)",
            "fix": f"put the ${d:,.0f} premium in the CFO submission with the criteria that justify it"})
    return {
        "scope": raw.get("scope", ""), "evaluator": raw.get("evaluator", ""),
        "read": {"options": len(opts), "criteria": list(weights)},
        "weights": {k: round(v, 4) for k, v in weights.items()},
        "options": [{"name": o.name, "annual_tco_usd": o.annual_tco_usd, "migration_cost_usd": o.migration_cost_usd,
                     "three_yr_cost_usd": total_3yr_cost(o), "scores": o.scores, "per_criterion": o.per_criterion,
                     "weighted_score": o.weighted_score, "notes": o.notes} for o in opts],
        "winner": top.name, "winner_score": top.weighted_score, "gap_to_runner_up": gap,
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": f"FIX {len(findings)} finding(s): lead is {top.name}" if findings else f"PASS: {top.name} leads by {gap:.3f}",
    }


def render_text(rep: dict) -> str:
    L = [f"# Data platform evaluation - {rep['scope'] or '(no scope given)'}",
         f"evaluator: {rep['evaluator'] or 'not given'} | read {rep['read']['options']} options x {len(rep['read']['criteria'])} criteria",
         "", "| Criterion | Weight |", "|---|---|"]
    L += [f"| {k} | {v:.0%} |" for k, v in rep["weights"].items()]
    crits = list(rep["weights"])
    L += ["", "| Option | " + " | ".join(crits) + " | Weighted | 3-yr cost |", "|---|" + "---|" * len(crits) + "---|---|"]
    for o in rep["options"]:
        L.append(f"| {o['name']} | " + " | ".join(f"{o['per_criterion'][k]:.3f}" for k in crits)
                 + f" | {o['weighted_score']:.3f} | ${o['three_yr_cost_usd']:,.0f} |")
    L += ["", "(vendor_risk is a penalty: a higher input score lowers the contribution.)"]
    if rep["findings"]:
        L += ["", "## Findings"]
        for f in rep["findings"]:
            L.append(f"- {f['finding']}. Fix: {f['fix']}")
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    L += ["", rep["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Rank data platform options against weighted criteria using your 1-5 scores (stdlib only).",
                                epilog="Exit codes: 0 clear winner, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report here instead of stdout")
    a = p.parse_args()
    src = a.input_opt or a.input
    if not src:
        print("error: no input file given (pass a path, --input PATH or - for stdin)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise InputError(f"top level must be a JSON object, got {type(raw).__name__}")
        rep = evaluate(raw)
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(rep, indent=2) if (a.json or a.format == "json") else render_text(rep)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if rep["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
