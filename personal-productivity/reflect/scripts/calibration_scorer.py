#!/usr/bin/env python3
"""Score forecast calibration from a log of resolved predictions.

Computes the Brier score, its Murphy decomposition (reliability, resolution,
uncertainty), a bucketed calibration table, and a skill score against the
always-guess-the-base-rate baseline. Answers the only question that matters for
reflection: were you right as often as you thought you would be?
Deterministic: no clock reads, no network, no randomness.

Scoring internals live in the sibling module calibration_core.py.

Exit codes: 0 no findings, 1 findings (miscalibration, too few resolved, no skill), 2 unusable input.

Usage:
    python3 calibration_scorer.py --input assets/sample_predictions.json
    python3 calibration_scorer.py --input preds.json --buckets 5 --format json
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from calibration_core import (MEANINGFUL_GAP, MIN_BUCKET_N, MIN_TOTAL_N, calibration_table,
                              domain_breakdown, load_predictions, murphy_decomposition, normalise)


def build_findings(resolved: List[Dict[str, Any]], rows: List[Dict[str, Any]],
                   by_domain: List[Dict[str, Any]], skill: float, total: int) -> List[Dict[str, str]]:
    """Findings that quote the log and give a concrete corrected confidence.

    Thresholds (0.10 gap, 5 per bucket, 20 resolved) are this skill's own heuristics,
    not published constants.
    """
    out: List[Dict[str, str]] = []
    if total < MIN_TOTAL_N:
        out.append({
            "rule": "too-few-resolved",
            "evidence": f"{total} resolved predictions (heuristic minimum {MIN_TOTAL_N})",
            "fix": f"Keep logging until {MIN_TOTAL_N} predictions are resolved ({MIN_TOTAL_N - total} more); "
                   "do not change behaviour on this score yet."})
    for row in rows:
        if row["verdict"] in ("overconfident", "underconfident"):
            out.append({
                "rule": f"bucket-{row['verdict']}",
                "evidence": f"stated {row['range']} (mean {row['mean_confidence']:.0%}, n={row['n']}) "
                            f"but {row['observed_rate']:.0%} came true (gap {row['gap']:+.0%}, "
                            f"threshold +/-{MEANINGFUL_GAP:.0%} with n>={MIN_BUCKET_N})",
                "fix": f"Next time you would write {row['mean_confidence']:.0%} in this range, write "
                       f"{row['observed_rate']:.0%}."})
    for dom in by_domain:
        if dom["n"] >= MIN_BUCKET_N and abs(dom["gap"]) > MEANINGFUL_GAP:
            word = "overconfident" if dom["gap"] > 0 else "underconfident"
            out.append({
                "rule": f"domain-{word}",
                "evidence": f"domain '{dom['domain']}': n={dom['n']}, Brier {dom['brier']:.3f}, gap {dom['gap']:+.0%}",
                "fix": f"Shift every '{dom['domain']}' confidence by {-dom['gap']:+.0%} "
                       "(toward the observed hit rate) for one quarter, then re-score."})
    if total >= MIN_TOTAL_N and skill <= 0:
        worst = max(resolved, key=lambda p: p["brier"])
        out.append({
            "rule": "no-skill",
            "evidence": f"skill score {skill:+.2f} (at or below the always-say-the-base-rate baseline); "
                        f"worst call [{worst['id']}] {worst['confidence']:.0%} -> "
                        f"{'yes' if worst['outcome'] else 'no'}: {worst['statement']!r}",
            "fix": "Log predictions you could be wrong about, with a concrete date; "
                   "if it stays at or below zero next quarter, drop the confidence numbers toward the base rate."})
    return out


def analyse(raw: List[Dict[str, Any]], buckets: int) -> Dict[str, Any]:
    """Score the prediction log end to end."""
    resolved = [p for p in (normalise(r) for r in raw) if p is not None]
    if not resolved:
        raise ValueError("no resolved predictions found - every entry is still pending")
    total = len(resolved)
    brier = sum(p["brier"] for p in resolved) / total
    rows = calibration_table(resolved, buckets)
    reliability, resolution, uncertainty = murphy_decomposition(resolved)
    base_rate = sum(p["outcome"] for p in resolved) / total
    baseline = base_rate * (1 - base_rate)
    skill = (baseline - brier) / baseline if baseline else 0.0
    gap = sum(p["confidence"] for p in resolved) / total - base_rate
    by_domain = domain_breakdown(resolved)
    findings = build_findings(resolved, rows, by_domain, skill, total)

    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "read": {"entries": len(raw), "resolved": total, "pending": len(raw) - total},
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "resolved": total,
        "unresolved": len(raw) - total,
        # The four identity participants keep full precision so that
        # BS = REL - RES + UNC verifies exactly in the emitted JSON.
        "brier_score": brier,
        "reliability": reliability,
        "resolution": resolution,
        "uncertainty": uncertainty,
        "identity_residual": brier - (reliability - resolution + uncertainty),
        "base_rate": round(base_rate, 3),
        "mean_confidence": round(sum(p["confidence"] for p in resolved) / total, 3),
        "overall_gap": round(gap, 3),
        "skill_score": round(skill, 3),
        "calibration": rows,
        "by_domain": by_domain,
        "worst_calls": sorted(resolved, key=lambda p: -p["brier"])[:5],
    }


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the calibration report as text or JSON."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    read = report["read"]
    print(f"Read {read['entries']} predictions: {read['resolved']} resolved, {read['pending']} pending (pending are not scored)")
    print(f"Brier {report['brier_score']:.3f} (lower is better; 0.25 = always saying 50%) | "
          f"skill vs base rate {report['skill_score']:+.2f}")
    print(f"Mean confidence {report['mean_confidence']:.0%} vs actual hit rate "
          f"{report['base_rate']:.0%} — gap {report['overall_gap']:+.0%}")
    print(f"Decomposition: reliability {report['reliability']:.3f} (miscalibration, lower better) | "
          f"resolution {report['resolution']:.3f} (discrimination, higher better)")
    print("-" * 64)
    print(f"{'stated':<12}{'n':>4}{'said':>8}{'actual':>9}{'gap':>8}  verdict")
    for row in report["calibration"]:
        print(f"{row['range']:<12}{row['n']:>4}{row['mean_confidence']:>8.0%}"
              f"{row['observed_rate']:>9.0%}{row['gap']:>+8.0%}  {row['verdict']}")
    print("\nBy domain:")
    for row in report["by_domain"]:
        print(f"  {row['domain']:<18} n={row['n']:<4} brier={row['brier']:.3f}  gap={row['gap']:+.0%}")
    print("\nWorst calls:")
    for pred in report["worst_calls"]:
        said = "yes" if pred["confidence"] >= 0.5 else "no"
        happened = "yes" if pred["outcome"] else "no"
        print(f"  [{pred['id']}] {pred['confidence']:.0%} ({said}) -> {happened}: {pred['statement']}")
    if report["findings"]:
        print("\nFindings:")
        for n, f in enumerate(report["findings"], start=1):
            print(f"  {n}. [{f['rule']}] {f['evidence']}\n     Fix: {f['fix']}")
        print("\nNext actions:")
        for n, act in enumerate(report["next_actions"], start=1):
            print(f"  {n}. {act}")
    print(f"\n{report['verdict']}")


def residual_of(report: Dict[str, Any]) -> float:
    """Absolute departure from the identity BS = REL - RES + UNC."""
    return abs(report["brier_score"] - (report["reliability"]
               - report["resolution"] + report["uncertainty"]))


def selftest(sample: Path) -> int:
    """Verify scoring invariants against the shipped flawed log. Returns an exit code."""
    r = analyse(load_predictions(sample), 5)
    bs, rel, res, unc = (r["brier_score"], r["reliability"], r["resolution"], r["uncertainty"])
    at10 = analyse(load_predictions(sample), 10)
    perfect = analyse([{"id": "a", "confidence": 1.0, "outcome": True},
                       {"id": "b", "confidence": 0.0, "outcome": False}], 5)
    pct = analyse([{"id": "a", "confidence": 80, "outcome": True}], 5)
    # Confidences off the 5% grid: guards against any value feeding the identity being rounded.
    odd = analyse([{"id": "a", "confidence": 1 / 3, "outcome": True},
                   {"id": "b", "confidence": 1 / 3, "outcome": False},
                   {"id": "c", "confidence": 0.777, "outcome": True}], 5)

    checks: List[Tuple[str, bool, str]] = [
        ("Murphy identity BS = REL - RES + UNC", residual_of(r) < 1e-9, f"residual={residual_of(r):.2e}"),
        ("identity holds off the 5% grid", residual_of(odd) < 1e-9, f"residual={residual_of(odd):.2e}"),
        ("decomposition invariant to --buckets",
         abs(rel - at10["reliability"]) < 1e-12 and abs(res - at10["resolution"]) < 1e-12,
         f"rel {rel:.6f} vs {at10['reliability']:.6f}"),
        ("reliability non-negative", rel >= 0, f"rel={rel:.6f}"),
        ("resolution non-negative", res >= 0, f"res={res:.6f}"),
        ("Brier within [0,1]", 0.0 <= bs <= 1.0, f"brier={bs:.6f}"),
        ("uncertainty = p(1-p)", abs(unc - r["base_rate"] * (1 - r["base_rate"])) < 1e-3, ""),
        ("unresolved excluded from scoring", r["resolved"] == 27 and r["unresolved"] == 3,
         f"{r['resolved']} resolved / {r['unresolved']} pending"),
        ("calibration rows sum to resolved",
         sum(x["n"] for x in r["calibration"]) == r["resolved"], ""),
        ("skill score = (UNC - BS) / UNC",
         abs(r["skill_score"] - round((unc - bs) / unc, 3)) < 1e-9, ""),
        ("perfect forecaster scores 0",
         abs(perfect["brier_score"]) < 1e-12 and abs(perfect["reliability"]) < 1e-12, ""),
        ("percentage confidence normalised", abs(pct["brier_score"] - 0.04) < 1e-12,
         f"brier={pct['brier_score']:.6f}"),
    ]

    failed = [c for c in checks if not c[1]]
    for name, passed, detail in checks:
        print(f"  {'PASS' if passed else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    print(f"\n{len(checks) - len(failed)}/{len(checks)} invariants hold")
    if failed:
        sys.stdout.flush()  # keep the failure line ordered after the check list
        print(f"SELFTEST FAILED — {len(failed)} invariant(s) broken", file=sys.stderr)
        return 1
    print(f"Reference values: brier={bs:.6f} reliability={rel:.6f} "
          f"resolution={res:.6f} uncertainty={unc:.6f}")
    return 0


def main() -> None:
    """Parse arguments, score the prediction log, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Score prediction calibration with Brier score and a bucketed table.",
    )
    parser.add_argument("--input", help="Path to the JSON prediction log (required unless --selftest)")
    parser.add_argument("--selftest", action="store_true",
                        help="Verify scoring invariants against the shipped flawed log and exit")
    parser.add_argument("--buckets", type=int, default=10, help="Number of confidence buckets (default: 10)")
    parser.add_argument("--domain", help="Score only predictions in this domain")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    args = parser.parse_args()
    code = 0

    try:
        if args.selftest:
            sample = Path(__file__).resolve().parent.parent / "assets" / "flawed_predictions.json"
            if not sample.exists():
                raise FileNotFoundError(f"shipped sample missing: {sample}")
            sys.exit(selftest(sample))
        if not args.input:
            raise ValueError("--input is required (or pass --selftest)")
        path = Path(args.input)
        if not path.is_file():
            raise FileNotFoundError(f"prediction log not found: {path}")
        if not 2 <= args.buckets <= 20:
            raise ValueError("--buckets must be between 2 and 20")
        preds = load_predictions(path)
        if args.domain:
            preds = [p for p in preds if str(p.get("domain", "general")) == args.domain]
            if not preds:
                raise ValueError(f"no predictions found in domain {args.domain!r}")
        report = analyse(preds, args.buckets)
        output(report, args.format)
        code = 1 if report["findings"] else 0
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)
    sys.exit(code)


if __name__ == "__main__":
    main()
