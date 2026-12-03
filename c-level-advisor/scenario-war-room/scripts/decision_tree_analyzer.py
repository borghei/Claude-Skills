#!/usr/bin/env python3
"""Decision Tree Analyzer - expected value of strategic options.

Each option is 'name:probability_of_success:upside:downside'. Probability is a fraction
from 0 to 1 or a percentage with a % sign ('60%'); a bare number above 1 is rejected as ambiguous. Money is dollars ('2000000', '2m', '$500k').
Downside is the loss if the option fails (negative or positive number, stored as a loss).

Exit codes: 0 = a clear, robust leader; 1 = findings (every option has non-positive expected
value, or the leader is fragile); 2 = unusable input.

Usage:
    python3 decision_tree_analyzer.py --decision "Enter Japan" --option "Direct:0.6:2m:-500k" --option "Partner:0.75:1m:-200k"
    python3 decision_tree_analyzer.py --decision "Enter Japan" --option "Direct:0.6:2m:-500k" --option "Wait:1:0:0" --format json
"""
import argparse
import json
import re
import sys

FRAGILE_MARGIN_POINTS = 10  # heuristic: leader flips if its probability moves by fewer points


class InputError(Exception):
    pass


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def parse_money(text, label):
    t = text.strip().lower().replace(",", "").replace("$", "")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)([km]?)", t)
    if not m:
        raise InputError(f"{label}: cannot read '{text}' as dollars (use 500000, 500k or 2m; percentages need an ARR and are not supported here)")
    return float(m.group(1)) * {"": 1, "k": 1e3, "m": 1e6}[m.group(2)]


def parse_probability(text, label):
    t = text.strip()
    try:
        v = float(t[:-1]) / 100 if t.endswith("%") else float(t)
        if not t.endswith("%") and v > 1:
            raise InputError(f"{label}: probability '{text}' is ambiguous; a bare number is a fraction from 0 to 1, so write {v:g}% for percent")
    except ValueError:
        raise InputError(f"{label}: cannot read '{text}' as a probability (use 0.6 or 60%)")
    if not 0 <= v <= 1:
        raise InputError(f"{label}: probability '{text}' is outside 0-100%")
    return v


def parse_option(s):
    parts = s.split(":")
    if len(parts) != 4 or not parts[0].strip():
        raise InputError(f"option '{s}' must be 'name:probability:upside:downside'")
    name = parts[0].strip()
    p = parse_probability(parts[1], f"option '{name}'")
    up = parse_money(parts[2], f"option '{name}' upside")
    down = -abs(parse_money(parts[3], f"option '{name}' downside"))
    if up < 0:
        raise InputError(f"option '{name}': upside {parts[2]} is negative; upside is the gain if it succeeds")
    return {"name": name, "p": p, "upside": up, "downside": down}


def analyze(decision, options):
    rows = []
    for o in options:
        ev = o["p"] * o["upside"] + (1 - o["p"]) * o["downside"]
        rows.append({
            "name": o["name"], "probability_success": round(o["p"], 4),
            "upside": round(o["upside"]), "downside": round(o["downside"]),
            "expected_value": round(ev), "_ev": ev,
            "expected_upside": round(o["p"] * o["upside"]),
            "expected_downside": round((1 - o["p"]) * o["downside"]),
            "risk_reward_ratio": round(o["upside"] / abs(o["downside"]), 2) if o["downside"] else None,
            "max_regret": round(abs(o["downside"])),
        })
    rows.sort(key=lambda r: -r["_ev"])
    best = rows[0]
    lowest = min(rows, key=lambda r: r["max_regret"])
    top = max(rows, key=lambda r: r["upside"])
    findings = []
    sens = None
    if len(rows) > 1:
        second = rows[1]
        a, b = options_by_name(options, best["name"]), options_by_name(options, second["name"])
        if a["upside"] != a["downside"]:
            be = (second["_ev"] - a["downside"]) / (a["upside"] - a["downside"])
            if 0 <= be <= 1:
                margin = round((a["p"] - be) * 100, 1)
                sens = {"leader": best["name"], "runner_up": second["name"],
                        "current_probability": round(a["p"], 4), "breakeven_probability": round(be, 4),
                        "margin_points": margin}
                if margin < FRAGILE_MARGIN_POINTS:
                    findings.append({
                        "rule": f"leader fragile (margin under {FRAGILE_MARGIN_POINTS} points, internal heuristic)",
                        "quote": f"'{best['name']}' success probability {a['p']*100:.0f}%",
                        "fix": f"Stress-test the {a['p']*100:.0f}% estimate; below {be*100:.0f}% '{second['name']}' wins. Gather evidence on that one number before committing."})
    if best["_ev"] <= 0:
        findings.append({
            "rule": "no option has positive expected value",
            "quote": f"best option '{best['name']}' EV ${best['expected_value']:,}",
            "fix": "Re-check the probabilities and payoffs, or add an option that raises success odds or caps the downside."})
    for r in rows:
        r.pop("_ev")
    return {
        "decision": decision, "options_read": len(rows), "options": rows,
        "recommendation": {
            "best_expected_value": {"option": best["name"], "ev": best["expected_value"]},
            "lowest_regret": {"option": lowest["name"], "max_regret": lowest["max_regret"]},
            "highest_upside": {"option": top["name"], "upside": top["upside"]}},
        "sensitivity": sens, "findings": findings,
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
    }


def options_by_name(options, name):
    return next(o for o in options if o["name"] == name)


def render(r):
    out = [f"DECISION: {r['decision']}  ({r['options_read']} options read)", ""]
    for i, o in enumerate(r["options"], 1):
        rr = f"{o['risk_reward_ratio']}x" if o["risk_reward_ratio"] is not None else "n/a (no downside)"
        out.append(f"{i}. {o['name']}: P(success) {o['probability_success']*100:.0f}%  upside ${o['upside']:,}  "
                   f"downside -${abs(o['downside']):,}  EV ${o['expected_value']:,}  risk/reward {rr}")
    rec = r["recommendation"]
    out += ["", f"Best EV: {rec['best_expected_value']['option']} (${rec['best_expected_value']['ev']:,})",
            f"Lowest regret: {rec['lowest_regret']['option']} (max loss ${rec['lowest_regret']['max_regret']:,})",
            f"Highest upside: {rec['highest_upside']['option']} (${rec['highest_upside']['upside']:,})"]
    s = r["sensitivity"]
    if s:
        out.append(f"Sensitivity: '{s['runner_up']}' overtakes '{s['leader']}' if the success probability of '{s['leader']}' falls from "
                   f"{s['current_probability']*100:.0f}% to {s['breakeven_probability']*100:.0f}% ({s['margin_points']} points of margin)")
    for f in r["findings"]:
        out += ["", f"FINDING: {f['rule']}", f"  input: {f['quote']}", f"  fix: {f['fix']}"]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main():
    ap = OneLineParser(description="Expected value of strategic options.")
    ap.add_argument("--decision", required=True)
    ap.add_argument("--option", action="append", required=True, help="'name:probability:upside:downside' (repeat, 2+ needed)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        if not a.decision.strip():
            raise InputError("--decision must not be empty")
        if len(a.option) < 2:
            raise InputError("need at least 2 --option values to compare")
        opts = [parse_option(o) for o in a.option]
        names = [o["name"].lower() for o in opts]
        if len(set(names)) != len(names):
            raise InputError("option names must be unique")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = analyze(a.decision, opts)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
