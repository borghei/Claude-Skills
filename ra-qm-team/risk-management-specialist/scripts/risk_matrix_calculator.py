#!/usr/bin/env python3
"""
Risk Matrix Calculator

Evaluates a hazard register (CSV or JSON) against a 5x5 probability x severity
matrix (and optional FMEA RPN), or a single P/S or S/O/D rating from the
command line.

The matrix, the P/S wording and the RPN bands are an illustrative common-practice
template (internal heuristic). ISO 14971 does not prescribe them: replace them
with the acceptability criteria in your own Risk Management Plan.

Usage:
    python risk_matrix_calculator.py register.csv
    python risk_matrix_calculator.py register.json --format json
    python risk_matrix_calculator.py --probability 3 --severity 4
    python risk_matrix_calculator.py --fmea --severity 8 --occurrence 5 --detection 6

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import csv
import os
import sys
from typing import Tuple, Optional


# Standard 5x5 Risk Matrix per ISO 14971 common practice
PROBABILITY_LEVELS = {
    1: {"name": "Improbable", "description": "Very unlikely to occur", "frequency": "<10^-6"},
    2: {"name": "Remote", "description": "Unlikely to occur", "frequency": "10^-5 to 10^-6"},
    3: {"name": "Occasional", "description": "May occur", "frequency": "10^-4 to 10^-5"},
    4: {"name": "Probable", "description": "Likely to occur", "frequency": "10^-3 to 10^-4"},
    5: {"name": "Frequent", "description": "Expected to occur", "frequency": ">10^-3"}
}

SEVERITY_LEVELS = {
    1: {"name": "Negligible", "description": "Inconvenience or temporary discomfort", "harm": "No injury"},
    2: {"name": "Minor", "description": "Temporary injury not requiring intervention", "harm": "Temporary discomfort"},
    3: {"name": "Serious", "description": "Injury requiring professional intervention", "harm": "Reversible injury"},
    4: {"name": "Critical", "description": "Permanent impairment or life-threatening", "harm": "Permanent impairment"},
    5: {"name": "Catastrophic", "description": "Death", "harm": "Death"}
}

# Risk matrix: RISK_MATRIX[probability][severity] = risk_level
RISK_MATRIX = {
    1: {1: "Low", 2: "Low", 3: "Low", 4: "Medium", 5: "Medium"},
    2: {1: "Low", 2: "Low", 3: "Medium", 4: "Medium", 5: "High"},
    3: {1: "Low", 2: "Medium", 3: "Medium", 4: "High", 5: "High"},
    4: {1: "Medium", 2: "Medium", 3: "High", 4: "High", 5: "Unacceptable"},
    5: {1: "Medium", 2: "High", 3: "High", 4: "Unacceptable", 5: "Unacceptable"}
}

# Risk level definitions and required actions
RISK_ACTIONS = {
    "Low": {
        "acceptable": True,
        "action": "Document and accept. No further action required.",
        "color": "green"
    },
    "Medium": {
        "acceptable": "ALARP",
        "action": "Reduce risk if practicable. Document ALARP rationale if not reduced.",
        "color": "yellow"
    },
    "High": {
        "acceptable": "ALARP",
        "action": "Risk reduction required. Must demonstrate ALARP if residual risk remains high.",
        "color": "orange"
    },
    "Unacceptable": {
        "acceptable": False,
        "action": "Risk reduction mandatory. Design change required before proceeding.",
        "color": "red"
    }
}

# FMEA scales (1-10)
FMEA_SEVERITY = {
    1: "No effect",
    2: "Very minor effect",
    3: "Minor effect",
    4: "Very low effect",
    5: "Low effect",
    6: "Moderate effect",
    7: "High effect",
    8: "Very high effect",
    9: "Hazardous with warning",
    10: "Hazardous without warning"
}

FMEA_OCCURRENCE = {
    1: "Remote (<1 in 1,500,000)",
    2: "Very low (1 in 150,000)",
    3: "Low (1 in 15,000)",
    4: "Moderately low (1 in 2,000)",
    5: "Moderate (1 in 400)",
    6: "Moderately high (1 in 80)",
    7: "High (1 in 20)",
    8: "Very high (1 in 8)",
    9: "Extremely high (1 in 3)",
    10: "Almost certain (>1 in 2)"
}

FMEA_DETECTION = {
    1: "Almost certain detection",
    2: "Very high detection",
    3: "High detection",
    4: "Moderately high detection",
    5: "Moderate detection",
    6: "Low detection",
    7: "Very low detection",
    8: "Remote detection",
    9: "Very remote detection",
    10: "Cannot detect"
}


def calculate_risk_level(probability: int, severity: int) -> dict:
    """Calculate risk level from probability and severity ratings."""
    if probability < 1 or probability > 5:
        return {"error": f"Probability must be 1-5, got {probability}"}
    if severity < 1 or severity > 5:
        return {"error": f"Severity must be 1-5, got {severity}"}

    risk_level = RISK_MATRIX[probability][severity]
    risk_info = RISK_ACTIONS[risk_level]

    return {
        "probability": {
            "rating": probability,
            **PROBABILITY_LEVELS[probability]
        },
        "severity": {
            "rating": severity,
            **SEVERITY_LEVELS[severity]
        },
        "risk_level": risk_level,
        "acceptable": risk_info["acceptable"],
        "action_required": risk_info["action"],
        "risk_index": probability * severity
    }


def calculate_rpn(severity: int, occurrence: int, detection: int) -> dict:
    """Calculate FMEA Risk Priority Number."""
    if not all(1 <= x <= 10 for x in [severity, occurrence, detection]):
        return {"error": "All FMEA ratings must be 1-10"}

    rpn = severity * occurrence * detection

    # Priority bands are an internal heuristic, not a standard threshold
    if rpn > 200:
        priority = "Critical"
        action = "Immediate action required"
    elif rpn > 100:
        priority = "High"
        action = "Action plan required"
    elif rpn > 50:
        priority = "Medium"
        action = "Consider risk reduction"
    else:
        priority = "Low"
        action = "Monitor"

    return {
        "severity": {
            "rating": severity,
            "description": FMEA_SEVERITY[severity]
        },
        "occurrence": {
            "rating": occurrence,
            "description": FMEA_OCCURRENCE[occurrence]
        },
        "detection": {
            "rating": detection,
            "description": FMEA_DETECTION[detection]
        },
        "rpn": rpn,
        "priority": priority,
        "action_required": action,
        "max_rpn": 1000
    }


def display_risk_matrix():
    """Display the full risk matrix."""
    print("\n" + "=" * 70)
    print("ISO 14971 RISK MATRIX (5x5)")
    print("=" * 70)

    # Header
    print("\n" + " " * 15, end="")
    for s in range(1, 6):
        print(f"S{s:^10}", end="")
    print()

    print(" " * 15, end="")
    for s in range(1, 6):
        print(f"{SEVERITY_LEVELS[s]['name'][:10]:^10}", end="")
    print()

    print("-" * 70)

    # Matrix rows
    for p in range(5, 0, -1):
        print(f"P{p} {PROBABILITY_LEVELS[p]['name'][:10]:>10} |", end="")
        for s in range(1, 6):
            level = RISK_MATRIX[p][s]
            print(f"{level:^10}", end="")
        print()

    print("\n" + "-" * 70)
    print("Risk Levels: Low (Acceptable) | Medium (ALARP) | High (ALARP) | Unacceptable")
    print("=" * 70)


def display_criteria():
    """Display probability and severity criteria."""
    print("\n" + "=" * 70)
    print("PROBABILITY CRITERIA")
    print("=" * 70)
    for level, info in PROBABILITY_LEVELS.items():
        print(f"\nP{level}: {info['name']}")
        print(f"   Description: {info['description']}")
        print(f"   Frequency: {info['frequency']}")

    print("\n" + "=" * 70)
    print("SEVERITY CRITERIA")
    print("=" * 70)
    for level, info in SEVERITY_LEVELS.items():
        print(f"\nS{level}: {info['name']}")
        print(f"   Description: {info['description']}")
        print(f"   Harm: {info['harm']}")

    print("\n" + "=" * 70)
    print("RISK LEVEL ACTIONS")
    print("=" * 70)
    for level, info in RISK_ACTIONS.items():
        acceptable = "Yes" if info['acceptable'] == True else ("ALARP" if info['acceptable'] == "ALARP" else "No")
        print(f"\n{level}:")
        print(f"   Acceptable: {acceptable}")
        print(f"   Action: {info['action']}")


def format_result_text(result: dict, analysis_type: str) -> str:
    """Format result for text output."""
    lines = []
    lines.append("\n" + "=" * 50)

    if analysis_type == "risk":
        lines.append("RISK ASSESSMENT RESULT")
        lines.append("=" * 50)
        lines.append(f"\nProbability: P{result['probability']['rating']} - {result['probability']['name']}")
        lines.append(f"  {result['probability']['description']}")
        lines.append(f"\nSeverity: S{result['severity']['rating']} - {result['severity']['name']}")
        lines.append(f"  {result['severity']['description']}")
        lines.append(f"\n{'-' * 50}")
        lines.append(f"RISK LEVEL: {result['risk_level']}")
        lines.append(f"Risk Index: {result['risk_index']} (P × S)")
        lines.append(f"Acceptable: {result['acceptable']}")
        lines.append(f"\nAction Required:")
        lines.append(f"  {result['action_required']}")

    elif analysis_type == "fmea":
        lines.append("FMEA RPN CALCULATION")
        lines.append("=" * 50)
        lines.append(f"\nSeverity: {result['severity']['rating']}/10")
        lines.append(f"  {result['severity']['description']}")
        lines.append(f"\nOccurrence: {result['occurrence']['rating']}/10")
        lines.append(f"  {result['occurrence']['description']}")
        lines.append(f"\nDetection: {result['detection']['rating']}/10")
        lines.append(f"  {result['detection']['description']}")
        lines.append(f"\n{'-' * 50}")
        lines.append(f"RPN: {result['rpn']} / {result['max_rpn']}")
        lines.append(f"Priority: {result['priority']}")
        lines.append(f"\nAction Required:")
        lines.append(f"  {result['action_required']}")

    lines.append("=" * 50)
    return "\n".join(lines)



ALIASES = {
    "id": ("id", "hazard_id", "ref"),
    "hazard": ("hazard", "hazardous_situation", "description", "name"),
    "controls": ("controls", "control", "risk_control", "mitigation", "rationale"),
    "p": ("probability", "p"),
    "s": ("severity", "s"),
    "rp": ("residual_probability", "rp", "residual_p"),
    "rs": ("residual_severity", "rs", "residual_s"),
    "o": ("occurrence", "o"),
    "d": ("detection", "d"),
}


class InputError(Exception):
    pass


def _pick(row, key):
    low = {str(k).strip().lower(): v for k, v in row.items()}
    for name in ALIASES[key]:
        if name in low and str(low[name]).strip() != "":
            return str(low[name]).strip()
    return None


def _num(row, key, lo, hi, label, problems):
    raw = _pick(row, key)
    if raw is None:
        return None
    try:
        v = int(float(raw))
        if v != float(raw):
            raise ValueError
    except ValueError:
        problems.append(f"{label} '{raw}' is not a whole number")
        return None
    if not lo <= v <= hi:
        problems.append(f"{label} {v} is outside {lo}-{hi}")
        return None
    return v


def load_rows(path):
    if not os.path.isfile(path):
        raise InputError(f"cannot read '{path}': no such file")
    try:
        text = open(path, encoding="utf-8-sig").read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read '{path}': {e.__class__.__name__}")
    if not text.strip():
        raise InputError(f"'{path}' is empty")
    if path.lower().endswith(".json") or text.lstrip()[:1] in "[{":
        try:
            data = json.loads(text)
        except ValueError:
            raise InputError(f"'{path}' is not valid JSON")
        if isinstance(data, dict):
            data = data.get("hazards") or data.get("risks") or data.get("register")
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise InputError("JSON must be a list of hazard objects or {\"hazards\": [...]}")
        rows = data
    else:
        try:
            rows = list(csv.DictReader(text.splitlines()))
        except csv.Error:
            raise InputError(f"'{path}' is not valid CSV")
    if not rows:
        raise InputError(f"'{path}' has no hazard rows")
    known = {n for names in ALIASES.values() for n in names}
    if not any(str(k).strip().lower() in known for k in rows[0].keys()):
        raise InputError("no recognised columns (need probability and severity, or severity, occurrence and detection)")
    return rows


def evaluate_register(rows):
    """Return (items, findings, skipped) for a list of hazard rows."""
    items, findings, skipped = [], [], []
    for i, row in enumerate(rows, 1):
        ref = _pick(row, "id") or f"row {i}"
        name = _pick(row, "hazard") or ""
        controls = _pick(row, "controls")
        problems = []
        p = _num(row, "p", 1, 5, "probability", problems)
        fmea_row = _pick(row, "o") is not None and _pick(row, "d") is not None
        s5 = _num(row, "s", 1, 10 if fmea_row else 5, "severity", problems)
        o = _num(row, "o", 1, 10, "occurrence", problems)
        d = _num(row, "d", 1, 10, "detection", problems)
        rp = _num(row, "rp", 1, 5, "residual_probability", problems)
        rs = _num(row, "rs", 1, 5, "residual_severity", problems)
        quote = f"{ref}" + (f" ({name})" if name else "")
        for pr in problems:
            findings.append({"item": ref, "rule": "valid rating", "value": pr, "severity": "error",
                             "fix": "Correct the rating to a whole number on the stated scale."})
        if o is not None and d is not None and s5 is not None:
            # FMEA rows use severity on the 1-10 scale
            sv = s5
            r = calculate_rpn(sv, o, d)
            items.append({"item": ref, "hazard": name, "method": "fmea", "rpn": r["rpn"], "priority": r["priority"]})
            if r["priority"] in ("Critical", "High"):
                findings.append({"item": ref, "rule": "RPN > 100 (heuristic band)", "value": f"{quote}: S{sv} x O{o} x D{d} = RPN {r['rpn']}",
                                 "severity": "error",
                                 "fix": "Add a risk control that lowers occurrence or severity, then re-score; do not rely on detection alone."})
            continue
        if p is None or s5 is None:
            if not problems:
                skipped.append(ref)
                findings.append({"item": ref, "rule": "rating present", "value": f"{quote}: probability/severity missing",
                                 "severity": "error", "fix": "Estimate probability (1-5) and severity (1-5); missing data is not scored as zero."})
            continue
        init = calculate_risk_level(p, s5)
        final, basis = init, "initial"
        if rp is not None or rs is not None:
            final = calculate_risk_level(rp if rp is not None else p, rs if rs is not None else s5)
            basis = "residual"
        items.append({"item": ref, "hazard": name, "method": "matrix", "initial": init["risk_level"], "residual": final["risk_level"] if basis == "residual" else None,
                      "evaluated": final["risk_level"], "basis": basis})
        lvl = final["risk_level"]
        if lvl in ("High", "Unacceptable"):
            findings.append({"item": ref, "rule": f"{basis} risk {lvl}", "value": f"{quote}: P{rp or p} x S{rs or s5} = {lvl}",
                             "severity": "error",
                             "fix": "Add or strengthen a risk control (inherent safety first), record residual P/S, and re-evaluate"
                                    + ("; design change is mandatory" if lvl == "Unacceptable" else "; otherwise document a benefit-risk rationale")})
        elif lvl == "Medium" and not controls and basis == "initial":
            findings.append({"item": ref, "rule": "ALARP rationale missing", "value": f"{quote}: Medium risk, no control or rationale recorded",
                             "severity": "warning",
                             "fix": "Add a 'controls' entry: the measure applied, or why further reduction is not practicable (ALARP)."})
    return items, findings, skipped


def render_register(path, rows, items, findings, skipped):
    lines = [f"Read {len(rows)} hazard row(s) from {path}; scored {len(items)}, unscored {len(skipped)}."]
    counts = {}
    for it in items:
        k = it.get("evaluated") or it.get("priority")
        counts[k] = counts.get(k, 0) + 1
    if counts:
        lines.append("Levels: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for f in findings:
        lines.append(f"- [{f['item']}] {f['rule']}: {f['value']}\n    fix: {f['fix']}")
    lines.append("Matrix and RPN bands are an illustrative template (internal heuristic): align them with your Risk Management Plan.")
    n = len(findings)
    lines.append("PASS: no findings" if n == 0 else f"FIX {n} finding(s)")
    return "\n".join(lines)


def die(msg):
    print(f"BLOCKED: {msg}")
    sys.exit(2)


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate a hazard register (CSV/JSON) or one rating against a 5x5 risk matrix or FMEA RPN. "
                    "Exit 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="hazard register: .csv or .json with probability/severity (and optional residual_*, controls) or severity/occurrence/detection")
    parser.add_argument("-p", "--probability", type=int, help="Probability rating (1-5)")
    parser.add_argument("-s", "--severity", type=int, help="Severity rating (1-5 for risk, 1-10 for FMEA)")
    parser.add_argument("-o", "--occurrence", type=int, help="FMEA occurrence rating (1-10)")
    parser.add_argument("-d", "--detection", type=int, help="FMEA detection rating (1-10)")
    parser.add_argument("--fmea", action="store_true", help="Use FMEA RPN calculation")
    parser.add_argument("--format", dest="format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    parser.add_argument("--show-matrix", action="store_true", help="Display risk matrix")
    parser.add_argument("--list-criteria", action="store_true", help="Display probability and severity criteria")
    try:
        args = parser.parse_args()
    except SystemExit as e:
        sys.exit(0 if e.code == 0 else 2)

    if args.show_matrix:
        display_risk_matrix()
        return
    if args.list_criteria:
        display_criteria()
        return

    if args.input:
        try:
            rows = load_rows(args.input)
        except InputError as e:
            die(str(e))
        items, findings, skipped = evaluate_register(rows)
        if not items and not findings:
            die("no hazard rows could be read")
        if not items:
            die("no row had usable ratings: " + "; ".join(f["value"] for f in findings[:3]))
        if args.format == "json":
            print(json.dumps({"source": args.input, "rows_read": len(rows), "scored": len(items), "unscored": skipped,
                              "items": items, "findings": findings,
                              "verdict": "PASS" if not findings else f"FIX {len(findings)}"}, indent=2))
        else:
            print(render_register(args.input, rows, items, findings, skipped))
        sys.exit(1 if findings else 0)

    if args.fmea:
        if None in (args.severity, args.occurrence, args.detection):
            die("FMEA requires --severity, --occurrence and --detection (or pass a register file)")
        result = calculate_rpn(args.severity, args.occurrence, args.detection)
        kind = "fmea"
        if "error" in result:
            die(result["error"])
        bad = result["priority"] in ("Critical", "High")
    elif args.probability is not None or args.severity is not None:
        if args.probability is None or args.severity is None:
            die("risk calculation requires both --probability and --severity")
        result = calculate_risk_level(args.probability, args.severity)
        kind = "risk"
        if "error" in result:
            die(result["error"])
        bad = result.get("risk_level") in ("High", "Unacceptable")
    else:
        die("give a register file, or --probability and --severity, or --fmea (see --help)")
    if "error" in result:
        die(result["error"])
    result["verdict"] = f"FIX: {result.get('risk_level') or result['priority']} risk" if bad else "PASS"
    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_result_text(result, kind))
        print(result["verdict"])
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
