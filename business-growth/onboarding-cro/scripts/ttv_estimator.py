#!/usr/bin/env python3
"""Time-to-Value (TTV) Estimator

Sum the minutes a new user spends before first value, flag bottleneck steps and
deferrable steps, and project the time saved if you apply the listed strategy.

Input JSON:
  {"steps": [{"name": "Verify email", "estimated_minutes": 4,
              "bottleneck_type": "verification_required",   (optional)
              "can_be_deferred": true, "blocks_value": false, "required": true}]}
bottleneck_type values: setup_required, waiting_for_data, waiting_for_team,
integration_required, learning_curve, verification_required, configuration,
content_creation. Reduction percentages are internal heuristics (typical ranges), not
measured results: treat the projection as a target to test, not a forecast.
Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/ttv_estimator.py assets/sample_steps.json
    python3 scripts/ttv_estimator.py assets/flawed_steps.json --format json
"""
import argparse
import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from cro_io import InputError, HEURISTIC_NOTE, load_json, number  # noqa: E402

TTV_LIMIT_MINUTES = 15          # heuristic
STEP_FLAG_MINUTES = 2           # steps shorter than this are not worth a finding

STRATEGIES = {
    "setup_required": ("Required setup before use", "reduce required setup steps and use smart defaults", 40),
    "waiting_for_data": ("Waiting for data import/sync", "provide sample/demo data immediately", 50),
    "waiting_for_team": ("Waiting for team members to join", "enable solo value first, then team", 30),
    "integration_required": ("Integration with external tool required", "offer manual input as an alternative", 40),
    "learning_curve": ("Product too complex for quick win", "guide the first action with a template", 25),
    "verification_required": ("Email verification or approval needed", "defer verification until after first value", 50),
    "configuration": ("Settings/preferences configuration", "use smart defaults, allow customization later", 35),
    "content_creation": ("User must create content from scratch", "provide templates and pre-filled examples", 30),
}


def rating(m):
    limit = f"{TTV_LIMIT_MINUTES} min heuristic limit"
    return f"within the {limit}" if m <= TTV_LIMIT_MINUTES else f"over the {limit}"


def estimate(data):
    raw = data.get("steps")
    if not isinstance(raw, list) or not raw:
        raise InputError('"steps" must be a non-empty list')
    steps = []
    for i, s in enumerate(raw):
        if not isinstance(s, dict):
            raise InputError(f"step {i + 1} must be an object")
        name = s.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InputError(f"step {i + 1} is missing a \"name\"")
        if "estimated_minutes" not in s:
            raise InputError(f'step "{name}" is missing "estimated_minutes" (not defaulted to 0)')
        mins = number(s["estimated_minutes"], f'step "{name}" estimated_minutes')
        bt = s.get("bottleneck_type") or ""
        if bt and bt not in STRATEGIES:
            raise InputError(f'step "{name}" bottleneck_type {json.dumps(bt)} unknown; use one of: {", ".join(STRATEGIES)}')
        for flag in ("can_be_deferred", "blocks_value", "required"):
            if flag in s and not isinstance(s[flag], bool):
                raise InputError(f'step "{name}" {flag} must be true or false')
        steps.append({"name": name.strip(), "minutes": float(mins), "bottleneck": bt,
                      "required": s.get("required", True), "deferrable": s.get("can_be_deferred", False),
                      "blocks": s.get("blocks_value", True)})

    total = sum(s["minutes"] for s in steps)
    if total <= 0:
        raise InputError("all steps are 0 minutes; nothing to estimate")

    F, rows = [], []
    for s in steps:
        opt, note, saving = s["minutes"], "", 0.0
        if s["deferrable"] and not s["blocks"]:
            opt, saving, note = 0.0, s["minutes"], "defer to after first value"
            if s["minutes"] >= STEP_FLAG_MINUTES / 2:
                F.append({"rule": "deferrable", "quote": f'{s["name"]}: {s["minutes"]:g} min, can_be_deferred=true, blocks_value=false',
                          "message": f'"{s["name"]}" does not block value but sits in the path to it',
                          "fix": f'move "{s["name"]}" after the first value action (saves {s["minutes"]:g} min)'})
        elif s["bottleneck"]:
            label, strat, pct = STRATEGIES[s["bottleneck"]]
            saving = s["minutes"] * pct / 100
            opt = max(0.5, s["minutes"] - saving) if s["minutes"] > 0.5 else s["minutes"]
            saving = s["minutes"] - opt
            note = strat
            if s["minutes"] >= STEP_FLAG_MINUTES:
                F.append({"rule": "bottleneck", "quote": f'{s["name"]}: {s["minutes"]:g} min, {s["bottleneck"]}',
                          "message": f'"{s["name"]}" is a {label.lower()} step taking {s["minutes"]:g} min',
                          "fix": f'{strat} (heuristic target {s["minutes"]:g} -> {opt:.1f} min)'})
        elif s["deferrable"] and s["blocks"]:
            note = "marked deferrable but blocks value: decide which is true"
        rows.append({"name": s["name"], "minutes": s["minutes"], "optimized_minutes": round(opt, 1),
                     "saving_minutes": round(saving, 1), "bottleneck_type": s["bottleneck"], "note": note})

    if total > TTV_LIMIT_MINUTES:
        worst = max(steps, key=lambda s: s["minutes"])
        F.insert(0, {"rule": "ttv-total", "quote": f"total {total:g} min across {len(steps)} steps",
                     "message": f"time to first value is {total:g} min (heuristic limit {TTV_LIMIT_MINUTES})",
                     "fix": f'start with the longest step, "{worst["name"]}" ({worst["minutes"]:g} min): cut, prefill or defer it'})

    opt_total = sum(r["optimized_minutes"] for r in rows)
    rows_sorted = sorted(rows, key=lambda r: -r["saving_minutes"])
    return {
        "verdict": f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}" if F else "PASS",
        "read": {"steps": len(steps), "note": "minutes used exactly as given"},
        "current": {"total_minutes": round(total, 1), "band": rating(total),
                    "required_steps": sum(1 for s in steps if s["required"]),
                    "deferrable_steps": sum(1 for s in steps if s["deferrable"])},
        "projected": {"total_minutes": round(opt_total, 1), "saving_minutes": round(total - opt_total, 1),
                      "saving_pct": round((total - opt_total) / total * 100, 1), "band": rating(opt_total),
                      "basis": "heuristic typical reductions per bottleneck type; a target to test, not a forecast"},
        "steps": rows, "findings": F, "heuristic_note": HEURISTIC_NOTE,
        "next_actions": [f["fix"] for f in F[:3]],
    }


def render(r):
    c, p = r["current"], r["projected"]
    out = [f"VERDICT: {r['verdict']}",
           f"Read {r['read']['steps']} steps; current TTV {c['total_minutes']:g} min ({c['band']}); "
           f"projected {p['total_minutes']:g} min (-{p['saving_pct']:g}%, heuristic)", "",
           f"{'Step':<28}{'Now':>7}{'Target':>8}  Note"]
    for s in r["steps"]:
        out.append(f"{s['name']:<28}{s['minutes']:>6.1f}m{s['optimized_minutes']:>7.1f}m  {s['note'] or '-'}")
    if r["findings"]:
        out += ["", "Findings:"]
        for f in r["findings"]:
            out += [f"- [{f['rule']}] {f['message']}", f"    input: {f['quote']}", f"    fix: {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["heuristic_note"], "", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Estimate time-to-value and find onboarding bottlenecks.")
    p.add_argument("input", nargs="?", help="JSON file with onboarding steps and minutes")
    p.add_argument("--input", dest="input_opt", help="same as positional")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        path = a.input_opt or a.input
        if not path:
            raise InputError("no input file given (see assets/sample_steps.json)")
        result = estimate(load_json(path))
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if (a.json or a.format == "json") else render(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
