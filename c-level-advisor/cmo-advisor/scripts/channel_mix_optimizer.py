#!/usr/bin/env python3
"""Channel Mix Optimizer: reallocate a fixed budget across channels using a diminishing-returns model.

Each channel's response is modelled as value = observed_value * (spend / current_spend) ** b, where
b = 1 - saturation_pct/100 (your own estimate). Channels with no saturation_pct, or no current spend,
are held at current spend because their response curve is unknown. The budget is spent in small steps
on whichever channel gains most from the next step, honouring min_spend and max_spend.
The projection is a model of your inputs, not a forecast.

Exit codes: 0 allocation already within 10% of optimal, 1 moves recommended, 2 unusable input.
"""
import argparse
import json
import math
import sys

MOVE_THRESHOLD_PCT = 10.0  # heuristic: moves smaller than this are noise given attribution error
GOALS = {"roi": "revenue_attributed", "pipeline": "pipeline_generated", "volume": "customers_won"}
STEPS = 400


class BadInput(Exception):
    pass


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as e:
        raise BadInput(f"cannot read {path}: {e.strerror}")
    if not raw.strip():
        raise BadInput("input is empty")
    try:
        return json.loads(raw)
    except ValueError as e:
        raise BadInput(f"not valid JSON: {e}")


def num(v, label, required=True):
    if v is None:
        if required:
            raise BadInput(f"{label} is required")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        raise BadInput(f"{label} must be a finite non-negative number, got {v!r}")
    return float(v)


def money(v):
    return f"${v:,.0f}"


def optimise(data, goal_override=None, budget_override=None):
    if not isinstance(data, dict) or not isinstance(data.get("channels"), list) or not data["channels"]:
        raise BadInput("top level must be an object with a non-empty 'channels' list")
    goal = goal_override or data.get("optimization_goal") or "roi"
    if goal not in GOALS:
        raise BadInput(f"goal must be one of {sorted(GOALS)}, got {goal!r}")
    vkey = GOALS[goal]
    chans, notes = [], []
    for i, c in enumerate(data["channels"]):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip():
            raise BadInput(f"channels[{i}] needs a text 'name'")
        n = c["name"]
        ch = {"name": n, "cur": num(c.get("current_spend"), f"{n}.current_spend"),
              "value": num(c.get(vkey), f"{n}.{vkey} (needed for goal '{goal}')"),
              "customers": num(c.get("customers_won"), f"{n}.customers_won", False),
              "pipeline": num(c.get("pipeline_generated"), f"{n}.pipeline_generated", False),
              "revenue": num(c.get("revenue_attributed"), f"{n}.revenue_attributed", False),
              "min": num(c.get("min_spend"), f"{n}.min_spend", False) or 0.0,
              "max": num(c.get("max_spend"), f"{n}.max_spend", False),
              "sat": num(c.get("saturation_pct"), f"{n}.saturation_pct", False)}
        if ch["sat"] is not None and ch["sat"] > 100:
            raise BadInput(f"{n}.saturation_pct must be 0-100, got {ch['sat']:g}")
        if ch["max"] is not None and ch["max"] < ch["min"]:
            raise BadInput(f"{n}: max_spend {ch['max']:g} is below min_spend {ch['min']:g}")
        chans.append(ch)
    cur_total = sum(c["cur"] for c in chans)
    if budget_override is not None and not math.isfinite(budget_override):
        raise BadInput(f"--budget must be a finite number, got {budget_override!r}")
    budget = budget_override if budget_override is not None else num(data.get("total_budget"), "total_budget", False)
    if budget is None:
        budget = cur_total
        notes.append(f"No total_budget given: using the sum of current spend ({money(cur_total)}).")
    if budget <= 0:
        raise BadInput("budget must be greater than zero")
    if sum(c["min"] for c in chans) > budget:
        raise BadInput(f"budget {money(budget)} is below the sum of min_spend ({money(sum(c['min'] for c in chans))})")
    target_cac = num(data.get("target_cac"), "target_cac", False)

    # Allocation
    for c in chans:
        modelled = c["sat"] is not None and c["cur"] > 0
        c["modelled"] = modelled
        c["b"] = 1 - c["sat"] / 100 if modelled else None
        if modelled:
            c["alloc"] = c["min"]
        else:
            c["alloc"] = c["cur"]
            why = "no saturation_pct" if c["sat"] is None else "no current spend to scale from"
            notes.append(f"{c['name']}: {why}; response curve unknown, held at {money(c['alloc'])}.")
    left = budget - sum(c["alloc"] for c in chans)
    if left < -1e-6:
        raise BadInput(f"held channels plus minimums ({money(budget - left)}) exceed budget {money(budget)}")
    step = max(budget / STEPS, 1.0)

    def resp(c, s):
        return c["value"] * (s / c["cur"]) ** c["b"]

    while left > 1e-9:
        d = min(step, left)
        best, gain = None, 0.0
        for c in chans:
            if not c["modelled"] or (c["max"] is not None and c["alloc"] + d > c["max"] + 1e-9):
                continue
            g = resp(c, c["alloc"] + d) - resp(c, c["alloc"])
            if g > gain:
                best, gain = c, g
        if best is None:
            break
        best["alloc"] += d
        left -= d
    if left > 1.0:
        notes.append(f"{money(left)} could not be placed (max_spend reached or no channel with a positive response); it is left unallocated.")

    rows, moves = [], []
    for c in chans:
        scale = c["alloc"] / c["cur"] if c["cur"] > 0 else 1.0
        b = c["b"] if c["modelled"] else 1.0
        eff = scale ** b if c["cur"] > 0 else 1.0
        r = {"name": c["name"], "current_spend": c["cur"], "recommended_spend": round(c["alloc"]),
             "change": round(c["alloc"] - c["cur"]),
             "change_pct": (c["alloc"] - c["cur"]) / c["cur"] * 100 if c["cur"] > 0 else None,
             "modelled": c["modelled"],
             "projected_" + vkey: c["value"] * eff,
             "projected_customers": c["customers"] * eff if c["customers"] is not None else None}
        rows.append(r)
        if r["change_pct"] is not None and abs(r["change_pct"]) > MOVE_THRESHOLD_PCT and c["modelled"]:
            moves.append(r)
    cur_val = sum(c["value"] for c in chans)
    new_val = sum(r["projected_" + vkey] for r in rows)
    cust_known = all(c["customers"] is not None for c in chans)
    cur_c = sum(c["customers"] for c in chans) if cust_known else None
    new_c = sum(r["projected_customers"] for r in rows) if cust_known else None
    impact = {"metric": vkey, "current": cur_val, "projected": new_val,
              "change_pct": (new_val - cur_val) / cur_val * 100 if cur_val > 0 else None,
              "current_cac": cur_total / cur_c if cur_c else None,
              "projected_cac": sum(r["recommended_spend"] for r in rows) / new_c if new_c else None,
              "basis": "model of your inputs (diminishing returns from your saturation_pct), not a forecast"}
    findings = []
    for r in sorted(moves, key=lambda r: -abs(r["change"])):
        verb = "Raise" if r["change"] > 0 else "Cut"
        findings.append({"rule": "reallocate", "quote": f"{r['name']}: current {money(r['current_spend'])} ({r['change_pct']:+.0f}% to optimum)",
                         "threshold": f"|change| > {MOVE_THRESHOLD_PCT:.0f}% (heuristic noise floor)",
                         "fix": f"{verb} {r['name']} from {money(r['current_spend'])} to {money(r['recommended_spend'])}.",
                         "impact": abs(r["change"])})
    if target_cac and impact["projected_cac"] and impact["projected_cac"] > target_cac:
        findings.append({"rule": "cac-above-target", "quote": f"Projected blended CAC {money(impact['projected_cac'])} vs target {money(target_cac)}",
                         "threshold": "projected CAC > target_cac",
                         "fix": f"Reallocation alone does not reach the target; at {int(new_c)} projected customers the budget must fall to {money(target_cac * new_c)} or customers rise to {budget / target_cac:.0f}.",
                         "impact": 0})
    return {"goal": goal, "budget": budget, "read": {"channels": len(chans), "notes": notes},
            "allocation": rows, "projected_impact": impact, "findings": findings,
            "next_actions": [f["fix"] for f in findings[:3]]}


def render(res):
    im = res["projected_impact"]
    out = [f"CHANNEL MIX ({res['goal']}): budget {money(res['budget'])}, {res['read']['channels']} channels read", ""]
    out += ["| Channel | Current | Recommended | Change |", "|---|---|---|---|"]
    for r in res["allocation"]:
        ch = "held" if not r["modelled"] else f"{r['change']:+,.0f}"
        out.append(f"| {r['name']} | {money(r['current_spend'])} | {money(r['recommended_spend'])} | {ch} |")
    cp = "n/a" if im["change_pct"] is None else f"{im['change_pct']:+.1f}%"
    out += ["", f"Modelled {im['metric']}: {cp}. CAC {money(im['current_cac']) if im['current_cac'] else 'n/a'} -> "
            f"{money(im['projected_cac']) if im['projected_cac'] else 'n/a'}. Basis: {im['basis']}."]
    for n in res["read"]["notes"]:
        out.append(f"Note: {n}")
    if res["findings"]:
        out += ["", "FINDINGS"]
        for i, f in enumerate(res["findings"], 1):
            out += [f"{i}. [{f['rule']}] {f['quote']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
        out += ["", f"FIX {len(res['findings'])} issue(s)"]
    else:
        out += ["", "PASS: current allocation is within the noise floor of the modelled optimum"]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Reallocate a marketing budget across channels from a JSON file.",
                                 epilog="Exit codes: 0 near-optimal, 1 moves recommended, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    ap.add_argument("--input", "-i", dest="input_opt", help="same as the positional argument")
    ap.add_argument("--goal", choices=sorted(GOALS), help="overrides optimization_goal in the file (default roi)")
    ap.add_argument("--budget", type=float, help="overrides total_budget in the file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise BadInput("no input file given (pass a JSON file or - for stdin)")
        res = optimise(load(path), a.goal, a.budget)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.json or a.format == "json" else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
