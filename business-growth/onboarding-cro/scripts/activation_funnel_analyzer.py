#!/usr/bin/env python3
"""Activation Funnel Analyzer

Find the biggest drop-off in an onboarding funnel and what fixing it would add.

Input JSON: {"steps": [{"name": "Signup", "users": 1000}, ...]}   (in funnel order)
Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/activation_funnel_analyzer.py assets/sample_funnel.json
    python3 scripts/activation_funnel_analyzer.py assets/flawed_funnel.json --format json
    python3 scripts/activation_funnel_analyzer.py funnel.json --improve-pct 30
"""
import argparse
import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from cro_io import InputError, load_json, number  # noqa: E402

# Internal heuristics (not published benchmarks).
STEP_DROP_THRESHOLD_PCT = 30.0
MIN_STEP_USERS = 30  # below this a step's percentage is too noisy to judge

FIX_HINTS = [
    (("verify", "confirm", "email"), "defer verification until after the first value action"),
    (("invite", "team", "teammate"), "move the invite step after the user's first solo result"),
    (("import", "connect", "integrat", "sync"), "offer sample data or manual entry so the step is optional"),
    (("activat", "aha"), "state the one action that completes activation, show progress toward it, and cut anything between the user and that action"),
    (("setup", "set up", "config", "profile", "onboard"), "pre-fill defaults and cut required fields"),
]


def _hint(name):
    low = name.lower()
    for keys, text in FIX_HINTS:
        if any(k in low for k in keys):
            return text
    return "add an empty-state prompt with one obvious next action and a template or sample content"


def analyze_funnel(data, improve_pct=20.0):
    raw = data.get("steps")
    if not isinstance(raw, list) or len(raw) < 2:
        raise InputError('"steps" must be a list of at least 2 steps')
    steps = []
    for i, s in enumerate(raw):
        if not isinstance(s, dict):
            raise InputError(f"step {i + 1} must be an object with name and users")
        if "users" not in s:
            raise InputError(f"step {i + 1} is missing \"users\"")
        name = s.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InputError(f"step {i + 1} is missing a \"name\"")
        steps.append({"name": name.strip(), "users": number(s["users"], f'step {i + 1} users')})
    total = steps[0]["users"]
    if total <= 0:
        raise InputError("first step must have users > 0")

    findings, rows = [], []
    for i, s in enumerate(steps):
        prev = steps[i - 1]["users"] if i else s["users"]
        drop = prev - s["users"]
        drop_pct = (drop / prev * 100) if prev > 0 and i else 0.0
        rows.append({"step": i + 1, "name": s["name"], "users": s["users"],
                     "pct_of_entry": round(s["users"] / total * 100, 1),
                     "drop_from_previous": drop, "drop_pct": round(drop_pct, 1)})
        if i and s["users"] > prev:
            findings.append({
                "rule": "data-order", "quote": f'{steps[i-1]["name"]}={prev} -> {s["name"]}={s["users"]}',
                "message": f'"{s["name"]}" has more users than the step before it; a funnel cannot grow',
                "fix": "check the event definitions or list steps in the order users reach them"})
        elif i and prev >= MIN_STEP_USERS and drop_pct > STEP_DROP_THRESHOLD_PCT:
            findings.append({
                "rule": "step-drop", "quote": f'{steps[i-1]["name"]}={prev} -> {s["name"]}={s["users"]} ({drop_pct:.1f}% drop)',
                "message": f'"{s["name"]}" loses {drop_pct:.1f}% of users (heuristic threshold {STEP_DROP_THRESHOLD_PCT:.0f}%)',
                "fix": _hint(s["name"])})
        elif i and prev < MIN_STEP_USERS and prev > 0 and drop_pct > STEP_DROP_THRESHOLD_PCT:
            pass  # too few users to judge; reported in notes below

    notes = []
    small = [r["name"] for r in rows[1:] if steps[r["step"] - 2]["users"] < MIN_STEP_USERS]
    if small:
        notes.append(f"steps after fewer than {MIN_STEP_USERS} users are not judged (too noisy): {', '.join(small)}")

    final = steps[-1]["users"]
    overall = final / total * 100
    # Bottleneck = largest relative drop among steps with enough users.
    cand = [r for r in rows[1:] if steps[r["step"] - 2]["users"] >= MIN_STEP_USERS and r["drop_pct"] > 0]
    bottleneck = max(cand, key=lambda r: r["drop_pct"]) if cand else None

    # What-if: recover improve_pct of each step's lost users, flow through later steps' real conversion.
    impact = []
    for i in range(1, len(steps)):
        lost = steps[i - 1]["users"] - steps[i]["users"]
        if lost <= 0:
            continue
        recovered = lost * improve_pct / 100.0
        tail = 1.0
        for j in range(i + 1, len(steps)):
            tail *= (steps[j]["users"] / steps[j - 1]["users"]) if steps[j - 1]["users"] > 0 else 0
        impact.append({"step": steps[i]["name"], "users_lost": lost,
                       "recovered_at_improvement": round(recovered, 1),
                       "extra_activations": round(recovered * tail, 1)})
    impact.sort(key=lambda x: x["extra_activations"], reverse=True)

    actions = []
    if bottleneck and findings:
        actions.append(f'Fix "{bottleneck["name"]}" first ({bottleneck["drop_pct"]}% drop): '
                       f'{_hint(bottleneck["name"])}.')
    if findings and impact and impact[0]["extra_activations"] > 0:
        actions.append(f'Highest payoff if improved {improve_pct:g}%: "{impact[0]["step"]}" '
                       f'(+{impact[0]["extra_activations"]} activated users on this cohort; a what-if, not a forecast).')
    actions = actions[:3]

    return {
        "verdict": f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}" if findings else "PASS",
        "read": {"steps": len(steps), "entry_users": total, "note": "counts used as given"},
        "summary": {"entry_users": total, "final_users": final,
                    "overall_rate_pct": round(overall, 1),
                    "biggest_bottleneck": bottleneck["name"] if bottleneck else None},
        "funnel_steps": rows, "findings": findings, "notes": notes,
        "what_if": {"improvement_pct": improve_pct, "assumption": "user-chosen what-if via --improve-pct", "by_step": impact},
        "next_actions": actions,
    }


def render(r):
    out = [f"VERDICT: {r['verdict']}",
           f"Read {r['read']['steps']} steps; entry {r['read']['entry_users']:g} users; "
           f"final {r['summary']['final_users']:g} ({r['summary']['overall_rate_pct']}% of entry)", ""]
    out.append(f"{'Step':<26}{'Users':>9}{'% entry':>9}{'Drop%':>8}")
    for s in r["funnel_steps"]:
        out.append(f"{s['name']:<26}{s['users']:>9g}{s['pct_of_entry']:>8.1f}%{s['drop_pct']:>7.1f}%")
    if r["findings"]:
        out += ["", "Findings:"]
        for f in r["findings"]:
            out += [f"- [{f['rule']}] {f['message']}", f"    input: {f['quote']}", f"    fix: {f['fix']}"]
    for n in r["notes"]:
        out.append(f"note: {n}")
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append("")
    out.append(r["verdict"])
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Find the biggest onboarding funnel drop-off and what fixing it adds.")
    p.add_argument("input", nargs="?", help='JSON file: {"steps":[{"name":..,"users":..}]}')
    p.add_argument("--input", dest="input_opt", help="same as positional")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--improve-pct", type=float, default=20.0, help="what-if improvement per step (default 20)")
    a = p.parse_args()
    try:
        path = a.input_opt or a.input
        if not path:
            raise InputError("no input file given (see assets/sample_funnel.json)")
        if not 0 < a.improve_pct <= 100:
            raise InputError("--improve-pct must be in (0, 100]")
        result = analyze_funnel(load_json(path), a.improve_pct)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if (a.json or a.format == "json") else render(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
