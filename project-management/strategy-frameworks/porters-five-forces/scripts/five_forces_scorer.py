#!/usr/bin/env python3
"""
five_forces_scorer.py — Score Porter's Five Forces for an industry,
identify the dominant force, and surface strategy implications.

Stdlib only. JSON or markdown output.

Usage:
    python3 five_forces_scorer.py forces.json
    python3 five_forces_scorer.py --input forces.json --format json

Exit codes: 0 no fail findings, 1 at least one fail finding,
2 unusable input (missing file, invalid JSON, empty object, wrong shape).

Input schema:
{
  "industry": "Mid-market HR analytics B2B SaaS",
  "as_of": "2026-05-27",
  "horizon_years": 3,
  "forces": {
      "new_entrants": {
          "intensity": "high|medium|low",
          "factors": ["low capital", "no proprietary IP", ...],
          "evidence": "..."
      },
      "supplier_power": {...},
      "buyer_power": {...},
      "substitute_threat": {...},
      "competitive_rivalry": {...},
      "complementors": {...}    # optional 6th force
  },
  "strategy_implications": [
      {"force": "buyer_power", "move": "diversify segment", "priority": "high"}
  ]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


FORCE_NAMES = [
    "new_entrants", "supplier_power", "buyer_power",
    "substitute_threat", "competitive_rivalry",
]

INTENSITY_SCORE = {"low": 1, "medium": 2, "high": 3}


@dataclass
class Issue:
    severity: str
    force: str
    message: str
    fix: str = ""


def check_force(name: str, f: Any) -> tuple[list[Issue], int]:
    issues = []
    if f is None or f == {}:
        issues.append(Issue("fail", name, "force not scored",
            f'add "forces.{name}" with intensity low|medium|high, 2+ factors and evidence'))
        return issues, 0
    if not isinstance(f, dict):
        issues.append(Issue("fail", name, f"force must be an object (got {json.dumps(f)[:40]})",
            f'replace with {{"intensity": "...", "factors": [...], "evidence": "..."}}'))
        return issues, 0
    raw = f.get("intensity")
    intensity = raw.strip().lower() if isinstance(raw, str) else ""
    if intensity not in INTENSITY_SCORE:
        issues.append(Issue("fail", name,
            f"intensity must be low/medium/high (got {json.dumps(raw)})",
            f'set "intensity" to one of low, medium, high (rubric: references/five-forces-deep.md)'))
        return issues, 0
    factors = f.get("factors")
    factors = [x for x in factors if isinstance(x, str) and x.strip()] if isinstance(factors, list) else []
    if len(factors) < 2:
        quoted = f' (has: "{factors[0]}")' if factors else ""
        issues.append(Issue("warn", name,
            f"{len(factors)} supporting factor(s), need 2 or more{quoted}",
            "add a second concrete factor, e.g. a share, price, cost or contract term"))
    ev = f.get("evidence")
    if not (isinstance(ev, str) and ev.strip()):
        issues.append(Issue("warn", name, f"no evidence cited for rating '{intensity}'",
            'add "evidence": one dated, sourced fact (number, report, lost-deal count)'))
    return issues, INTENSITY_SCORE[intensity]


def check_industry_definition(industry: Any) -> list[Issue]:
    if not isinstance(industry, str) or not industry.strip():
        return [Issue("fail", "industry",
            "no industry defined; Five Forces needs a specific industry",
            'set "industry" to segment + buyer + geography, e.g. "mid-market HR analytics SaaS in North America"')]
    if len(industry.strip()) < 20:
        return [Issue("warn", "industry",
            f'industry "{industry}" is only {len(industry.strip())} chars (heuristic minimum 20)',
            f'name segment, buyer and geography instead of "{industry}"')]
    return []


def check_strategy_implications(implications: Any, high_forces: list[str]) -> list[Issue]:
    issues = []
    if not isinstance(implications, list) or not implications:
        target = high_forces[0] if high_forces else "the dominant force"
        return [Issue("warn", "strategy_implications",
            "no strategy implications; the analysis ends without a move",
            f'add {{"force": "{target}", "move": "<counter-move>", "priority": "high"}}')]
    rows = [i for i in implications if isinstance(i, dict)]
    high = [i for i in rows if str(i.get("priority") or "").lower() == "high"]
    if not high:
        issues.append(Issue("warn", "strategy_implications",
            f"0 of {len(rows)} moves marked high priority",
            "mark the 2-3 moves that counter the dominant forces as priority high"))
    elif len(high) > 5:
        issues.append(Issue("warn", "strategy_implications",
            f"{len(high)} high-priority moves (heuristic cap 5)",
            "keep 2-3 as high and demote the rest to medium"))
    covered = {str(i.get("force")) for i in high}
    for hf in high_forces:
        if hf not in covered:
            issues.append(Issue("warn", "strategy_implications",
                f"{hf} is rated high but no high-priority move targets it",
                f'add {{"force": "{hf}", "move": "<counter-move>", "priority": "high"}}'))
    return issues


def analyze(state: dict[str, Any]) -> dict[str, Any]:
    industry = state.get("industry", "")
    forces = state.get("forces")
    if not isinstance(forces, dict):
        forces = {}
    implications = state.get("strategy_implications") or []
    bad_impl = not isinstance(implications, list)
    if bad_impl:
        implications = []

    all_issues: list[Issue] = []
    all_issues.extend(check_industry_definition(industry))

    force_scores: dict[str, int] = {}
    force_intensities: dict[str, str] = {}
    for fname in FORCE_NAMES:
        issues, score = check_force(fname, forces.get(fname))
        all_issues.extend(issues)
        force_scores[fname] = score
        f = forces.get(fname)
        r = f.get("intensity") if isinstance(f, dict) else None
        force_intensities[fname] = r.strip().lower() if isinstance(r, str) and r.strip().lower() in INTENSITY_SCORE else "-"

    # Optional 6th force
    if forces.get("complementors"):
        issues, score = check_force("complementors", forces["complementors"])
        all_issues.extend(issues)
        force_scores["complementors"] = score
        c = forces["complementors"]
        r = c.get("intensity") if isinstance(c, dict) else None
        force_intensities["complementors"] = r.strip().lower() if isinstance(r, str) and r.strip().lower() in INTENSITY_SCORE else "-"

    high_forces = [f for f in force_scores if force_intensities.get(f) == "high"]
    if bad_impl:
        all_issues.append(Issue("fail", "strategy_implications",
            f"strategy_implications must be a list of moves (got {json.dumps(state.get('strategy_implications'))[:40]})",
            'replace with [{"force": "buyer_power", "move": "<counter-move>", "priority": "high"}]'))
    else:
        all_issues.extend(check_strategy_implications(implications, high_forces))
    if all(force_intensities.get(f) == "medium" for f in FORCE_NAMES):
        all_issues.append(Issue("warn", "forces",
            "all five forces rated medium (heuristic: usually means factors were not weighed)",
            "re-rate the force with the strongest evidence as high or low"))

    # Heuristic band (not a benchmark): sum of the five forces, low=1 medium=2 high=3.
    total = sum(force_scores.get(f, 0) for f in FORCE_NAMES)
    # Max would be 5×3 = 15. Lower = more attractive.
    unscored = [f for f in FORCE_NAMES if not force_scores.get(f)]
    if unscored:
        attractiveness = f"Not rated ({len(unscored)} of 5 forces unscored; no band shown)"
    elif total <= 7:
        attractiveness = "Attractive (heuristic: sum 5-7 of 15)"
    elif total <= 10:
        attractiveness = "Moderate (heuristic: sum 8-10 of 15)"
    else:
        attractiveness = "Unattractive (heuristic: sum 11-15 of 15)"

    # Dominant force(s)
    high_forces = [f for f in FORCE_NAMES if force_intensities.get(f) == "high"]
    medium_forces = [f for f in FORCE_NAMES if force_intensities.get(f) == "medium"]

    sev_counts = {"fail": 0, "warn": 0, "info": 0}
    for i in all_issues:
        sev_counts[i.severity] += 1

    return {
        "industry": industry,
        "as_of": state.get("as_of", ""),
        "horizon_years": state.get("horizon_years", 3),
        "force_intensities": force_intensities,
        "forces_read": sum(1 for f in FORCE_NAMES if force_scores.get(f)),
        "forces_expected": len(FORCE_NAMES),
        "total_intensity_score": total if not unscored else None,
        "max_score": 15,
        "attractiveness_verdict": attractiveness,
        "dominant_high_forces": high_forces,
        "medium_forces": medium_forces,
        "implication_count": len(implications),
        "severity_counts": sev_counts,
        "issues": [
            {"severity": i.severity, "force": i.force, "message": i.message, "fix": i.fix}
            for i in all_issues
        ],
        "next_actions": next_actions(all_issues),
        "verdict": verdict(sev_counts),
    }


def verdict(sc: dict[str, int]) -> str:
    if sc["fail"]:
        return f"FIX {sc['fail']} blocking issue(s), {sc['warn']} warning(s)"
    if sc["warn"]:
        return f"PASS with {sc['warn']} warning(s)"
    return "PASS"


def next_actions(issues: list[Issue]) -> list[str]:
    ranked = sorted(issues, key=lambda i: {"fail": 0, "warn": 1}.get(i.severity, 2))
    return [f"{i.force}: {i.fix}" for i in ranked if i.fix][:3]


def render_text(report: dict[str, Any]) -> str:
    L = [f"# Porter's Five Forces: {report.get('industry') or '(no industry)'}", ""]
    L.append(f"_as of {report['as_of'] or 'n/a'} | horizon: {report['horizon_years']} years | "
             f"read {report['forces_read']} of {report['forces_expected']} forces_")
    L.append("")
    tot = report["total_intensity_score"]
    L.append(f"## Attractiveness: **{report['attractiveness_verdict']}**")
    if tot is not None:
        L.append(f"_Heuristic sum: {tot}/{report['max_score']} (low 1, medium 2, high 3)_")
    L += ["", "| Force | Intensity |", "|-------|-----------|"]
    for f, i in report["force_intensities"].items():
        L.append(f"| {f} | {i} |")
    L.append("")
    if report["dominant_high_forces"]:
        L.append("**Dominant (high) forces:** " + ", ".join(report["dominant_high_forces"]))
        L.append("")
    L.append("## Findings")
    if not report["issues"]:
        L.append("_No findings._")
    else:
        L += ["| Severity | Where | Finding | Fix |", "|---|---|---|---|"]
        for i in sorted(report["issues"], key=lambda i: {"fail": 0, "warn": 1}.get(i["severity"], 2)):
            L.append(f"| {i['severity']} | {i['force']} | {i['message']} | {i['fix']} |")
    if report["next_actions"]:
        L += ["", "## Next actions"] + [f"{n}. {a}" for n, a in enumerate(report["next_actions"], 1)]
    L += ["", report["verdict"]]
    return "\n".join(L)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Score Porter's Five Forces from a JSON analysis. Exit 0 clean, 1 findings, 2 unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON of forces")
    p.add_argument("--input", help="JSON of forces (same as the positional INPUT)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Write to file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.input or args.input_pos
    if not path:
        print("error: give a JSON file (positional or --input); see --help", file=sys.stderr)
        return 2
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    try:
        state = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(state, dict):
        print("error: top level must be a JSON object (see the schema in --help)", file=sys.stderr)
        return 2
    if not any(state.get(k) for k in ("industry", "forces", "strategy_implications")):
        print("error: empty analysis: need at least industry and forces (see the schema in --help)",
              file=sys.stderr)
        return 2
    try:
        report = analyze(state)
    except (AttributeError, TypeError, KeyError, ValueError) as e:
        print(f"error: unexpected input shape ({type(e).__name__}: {e})", file=sys.stderr)
        return 2
    as_json = args.json or args.format == "json"
    out = json.dumps(report, indent=2, ensure_ascii=False) if as_json else render_text(report)
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            print(f"error: cannot write output: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if report["severity_counts"]["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
