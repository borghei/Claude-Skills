#!/usr/bin/env python3
"""Score vendor candidates against weighted criteria with must-have gating.

Disqualifies candidates failing any must-have, computes weighted scores,
normalises cost into a value ratio, and runs a weight-sensitivity check so a
narrow win is not mistaken for a clear one.

Usage:
    python3 vendor_scorecard.py assets/sample_vendor_candidates.json
    python3 vendor_scorecard.py --input assets/sample_vendor_candidates.json --format json

Exit codes: 0 clear and stable winner, 1 findings (tie, weight-sensitive result, no
qualified vendor), 2 unusable input. A disqualification alone is reported, not a finding.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Score gap below this share of the leader's score is inside the noise floor of
# subjective scoring; treat the result as a tie and decide on other grounds.
TIE_THRESHOLD = 0.05
# Weight perturbation applied in the sensitivity check.
SENSITIVITY_SWING = 0.5


def validate(data: Dict[str, Any]) -> None:
    """Raise ValueError if criteria or vendor definitions are malformed."""
    criteria = data.get("criteria", [])
    vendors = data.get("vendors", [])
    if not criteria:
        raise ValueError("input JSON needs a non-empty 'criteria' array")
    if not vendors:
        raise ValueError("input JSON needs a non-empty 'vendors' array")

    for c in criteria:
        if not isinstance(c, dict) or not c.get("name") or "weight" not in c:
            raise ValueError("every criterion needs a 'name' and a 'weight'")
        if float(c["weight"]) < 0:
            raise ValueError(f"criterion '{c['name']}' has a negative weight")
    total_weight = sum(float(c["weight"]) for c in criteria)
    if total_weight <= 0:
        raise ValueError("criteria weights must sum to more than zero")

    names = [c.get("name") for c in criteria]
    if len(set(names)) != len(names):
        raise ValueError("criterion names must be unique")

    for v in vendors:
        if not isinstance(v, dict) or not v.get("name"):
            raise ValueError("every vendor needs a 'name'")
        scores = v.get("scores", {})
        missing = [n for n in names if n not in scores]
        if missing:
            raise ValueError(
                f"vendor '{v.get('name')}' is missing scores for: {', '.join(missing)}"
            )
        for n in names:
            s = float(scores[n])
            if not 0 <= s <= 10:
                raise ValueError(
                    f"vendor '{v.get('name')}' scored {s} on '{n}'; scores must be 0-10"
                )


def weighted_score(vendor: Dict[str, Any], criteria: List[Dict[str, Any]]) -> float:
    """Return a vendor's weighted score normalised to a 0-100 scale."""
    total_weight = sum(float(c.get("weight", 0)) for c in criteria)
    raw = sum(
        float(vendor["scores"][c["name"]]) * float(c.get("weight", 0)) for c in criteria
    )
    return raw / total_weight * 10.0


def disqualifications(vendor: Dict[str, Any], must_haves: List[str]) -> List[str]:
    """Return the must-have requirements this vendor fails."""
    met = vendor.get("meets_must_haves", {})
    return [m for m in must_haves if not met.get(m, False)]


def sensitivity_check(
    vendors: List[Dict[str, Any]], criteria: List[Dict[str, Any]], leader: str
) -> List[Dict[str, Any]]:
    """Re-score with each criterion's weight swung up and down; report leader flips."""
    flips: List[Dict[str, Any]] = []
    for target in criteria:
        for direction, factor in (("up", 1 + SENSITIVITY_SWING), ("down", 1 - SENSITIVITY_SWING)):
            adjusted = [
                {**c, "weight": float(c.get("weight", 0)) * (factor if c is target else 1.0)}
                for c in criteria
            ]
            ranked = sorted(
                vendors, key=lambda v: weighted_score(v, adjusted), reverse=True
            )
            if ranked and ranked[0]["name"] != leader:
                flips.append(
                    {
                        "criterion": target["name"],
                        "direction": direction,
                        "new_leader": ranked[0]["name"],
                    }
                )
    return flips


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Score all candidates, gate on must-haves, and test the result's stability."""
    validate(data)
    criteria = data.get("criteria", [])
    must_haves = data.get("must_haves", [])
    total_weight = sum(float(c.get("weight", 0)) for c in criteria)

    scored: List[Dict[str, Any]] = []
    for v in data["vendors"]:
        failures = disqualifications(v, must_haves)
        score = weighted_score(v, criteria)
        cost = float(v["annual_cost"]) if v.get("annual_cost") is not None else None
        scored.append(
            {
                "name": v.get("name", "unnamed"),
                "weighted_score": round(score, 2),
                "annual_cost": cost,
                "value_ratio": round(score / (cost / 100000), 2) if cost else None,
                "cost_missing": cost is None,
                "disqualified": bool(failures),
                "failed_must_haves": failures,
                "scores": {c["name"]: float(v["scores"][c["name"]]) for c in criteria},
                "notes": v.get("notes", ""),
            }
        )

    qualified = [s for s in scored if not s["disqualified"]]
    qualified.sort(key=lambda s: -s["weighted_score"])
    scored.sort(key=lambda s: (s["disqualified"], -s["weighted_score"]))

    findings: List[Dict[str, str]] = []
    notes: List[str] = []
    recommendation: Optional[Dict[str, Any]] = None
    flips: List[Dict[str, Any]] = []

    if not qualified:
        findings.append(finding(
            "must-haves",
            "Every candidate fails at least one must-have: " + "; ".join(
                f"{s['name']} ({', '.join(s['failed_must_haves'])})" for s in scored) + ".",
            "a candidate failing any must-have is eliminated",
            "Either move the preference-type must-haves into the weighted criteria, or widen the candidate list; then re-run."))
    else:
        leader = qualified[0]
        raw_vendors = [v for v in data["vendors"] if v.get("name") in {q["name"] for q in qualified}]
        flips = sensitivity_check(raw_vendors, criteria, leader["name"])

        if len(qualified) > 1:
            runner_up = qualified[1]
            gap = (leader["weighted_score"] - runner_up["weighted_score"]) / leader["weighted_score"] if leader["weighted_score"] else 0.0
            if gap < TIE_THRESHOLD:
                findings.append(finding(
                    f"{leader['name']} vs {runner_up['name']}",
                    f"{leader['name']} ({leader['weighted_score']:.1f}) and {runner_up['name']} ({runner_up['weighted_score']:.1f}) "
                    f"are separated by {gap:.1%}.",
                    f"score gap under {TIE_THRESHOLD:.0%} of the leader's score is inside the noise of subjective scoring (internal heuristic)",
                    "Treat it as a tie: decide on commercial terms, exit cost, or reference calls, and record which."))
            if runner_up["annual_cost"] and leader["annual_cost"] and leader["annual_cost"] > runner_up["annual_cost"] * 1.3:
                findings.append(finding(
                    leader["name"],
                    f"{leader['name']} costs {leader['annual_cost'] / runner_up['annual_cost']:.1f}x "
                    f"{runner_up['name']} ({leader['annual_cost']:,.0f} vs {runner_up['annual_cost']:,.0f}) for a {gap:.1%} score advantage.",
                    "cost premium above 30% for the leader (internal heuristic)",
                    f"Ask {leader['name']} to justify the premium in writing, or negotiate toward {runner_up['annual_cost']:,.0f}."))
        if flips:
            for crit in sorted({f["criterion"] for f in flips}):
                to = sorted({f["new_leader"] for f in flips if f["criterion"] == crit})
                findings.append(finding(
                    crit,
                    f"Moving the weight on '{crit}' by 50% makes {', '.join(to)} the leader instead of {leader['name']}.",
                    f"leader must survive a {SENSITIVITY_SWING:.0%} swing on each weight (internal heuristic)",
                    f"Take the '{crit}' weight back to the decision owner and re-confirm it before signing."))
        else:
            notes.append("Result is stable under a 50% swing on every criterion weight.")
        missing_cost = [s["name"] for s in qualified if s["cost_missing"]]
        if missing_cost:
            notes.append("No annual_cost given for: " + ", ".join(missing_cost) + ". Value ratio not computed.")

        recommendation = {
            "vendor": leader["name"],
            "weighted_score": leader["weighted_score"],
            "annual_cost": leader["annual_cost"],
            "stable": not flips,
        }

    for d in scored:
        if d["disqualified"]:
            notes.append(f"{d['name']} disqualified on: {', '.join(d['failed_must_haves'])} (no evidence of a pass counts as a fail).")

    return {
        "decision": data.get("decision", "vendor selection"),
        "criteria": [
            {"name": c["name"], "weight": float(c.get("weight", 0)),
             "weight_share": round(float(c.get("weight", 0)) / total_weight, 3)}
            for c in criteria
        ],
        "must_haves": must_haves,
        "vendors": scored,
        "qualified_count": len(qualified),
        "sensitivity_flips": flips,
        "recommendation": recommendation,
        "findings": findings,
        "notes": notes,
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the scorecard as JSON or a human-readable report."""
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    print(f"VENDOR SCORECARD — {result['decision']}")
    print("=" * 76)
    print("Criteria: " + ", ".join(f"{c['name']} ({c['weight_share']:.0%})" for c in result["criteria"]))
    if result["must_haves"]:
        print("Must-haves: " + ", ".join(result["must_haves"]))
    print()
    print(f"{'Vendor':<26}{'Score':>8}{'Annual cost':>14}{'Value':>9}  Status")
    print("-" * 76)
    for v in result["vendors"]:
        status = "DISQUALIFIED" if v["disqualified"] else "qualified"
        value = f"{v['value_ratio']:.1f}" if v["value_ratio"] is not None else "n/a"
        print(
            f"{v['name'][:25]:<26}{v['weighted_score']:>8.1f}{(format(v['annual_cost'], ',.0f') if v['annual_cost'] is not None else 'n/a'):>14}"
            f"{value:>9}  {status}"
        )
    print("-" * 76)
    print("Score is 0-100 weighted. Value = score per 100k of annual cost.")

    if result["recommendation"]:
        r = result["recommendation"]
        print()
        print("RECOMMENDATION")
        print(
            f"  {r['vendor']} — score {r['weighted_score']:.1f} at {format(r['annual_cost'], ',.0f') if r['annual_cost'] is not None else 'n/a'}/year "
            f"({'stable' if r['stable'] else 'weight-sensitive'} result)"
        )
    print_findings(result)


def run(parser_desc: str, sample: str, analyse_fn, output_fn) -> None:
    """Shared command line: positional or --input, --format/--json, exit 0/1/2."""
    parser = argparse.ArgumentParser(
        description=parser_desc,
        epilog="Exit codes: 0 clean, 1 findings to act on, 2 unusable input.",
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help=f"JSON file (see assets/{sample})")
    parser.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    path = args.input_opt or args.input_pos
    if not path:
        print("Error: no input file given (pass a JSON file path)", file=sys.stderr)
        sys.exit(2)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level of the JSON must be an object")
        result = analyse_fn(data)
    except FileNotFoundError:
        print(f"Error: input file not found: {path}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as exc:
        print(f"Error: {path} is not valid JSON ({exc})", file=sys.stderr)
        sys.exit(2)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        print(f"Error: unusable input in {path}: {exc}", file=sys.stderr)
        sys.exit(2)
    fmt = "json" if args.json else args.format
    output_fn(result, fmt)
    sys.exit(1 if result["findings"] else 0)


def finding(subject: str, issue: str, rule: str, fix: str) -> Dict[str, str]:
    """One grounded finding: what was read, which rule it broke, and the fix."""
    return {"subject": subject, "issue": issue, "rule": rule, "fix": fix}


def print_findings(result: Dict[str, Any]) -> None:
    """Print findings with their fixes and one verdict line."""
    findings = result["findings"]
    if findings:
        print()
        print("FINDINGS")
        for i, f in enumerate(findings, 1):
            print(f"  {i}. {f['issue']}")
            print(f"     Rule: {f['rule']}")
            print(f"     Fix:  {f['fix']}")
    for n in result.get("notes", []):
        print(f"  note: {n}")
    print()
    print(f"FIX {len(findings)} issue(s)" if findings else "PASS: no findings")


def main() -> None:
    run("Score vendor candidates against weighted criteria with must-have gating.",
        "sample_vendor_candidates.json", analyse, output)


if __name__ == "__main__":
    main()
